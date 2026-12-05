import NextAuth from "next-auth";
import Google from "next-auth/providers/google";
import type { AppUser } from "@/lib/types";

const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const SEVEN_DAYS = 7 * 24 * 60 * 60;

export const { handlers, auth, signIn, signOut } = NextAuth({
  trustHost: true,
  session: { strategy: "jwt", maxAge: SEVEN_DAYS - 3600 }, // expire just before the backend JWT
  providers: [
    Google({
      clientId: process.env.AUTH_GOOGLE_ID,
      clientSecret: process.env.AUTH_GOOGLE_SECRET,
      authorization: {
        params: {
          scope: "openid email profile https://www.googleapis.com/auth/calendar.events",
          access_type: "offline",
          prompt: "consent",
        },
      },
    }),
  ],
  callbacks: {
    async jwt({ token, account }) {
      // Runs with `account` only on sign-in: exchange Google tokens for a backend session.
      if (account?.id_token) {
        try {
          const res = await fetch(`${API_URL}/auth/google`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id_token: account.id_token, refresh_token: account.refresh_token ?? null }),
            cache: "no-store",
          });
          if (res.ok) {
            const data = (await res.json()) as { token: string; user: AppUser };
            token.backendToken = data.token;
            token.appUser = data.user;
            delete token.authError;
          } else {
            token.authError = `backend_${res.status}`;
          }
        } catch {
          token.authError = "backend_unreachable";
        }
      }
      return token;
    },
    async session({ session, token }) {
      session.backendToken = token.backendToken as string | undefined;
      session.appUser = token.appUser as AppUser | undefined;
      session.authError = token.authError as string | undefined;
      return session;
    },
  },
});
