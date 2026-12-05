import type { AppUser } from "@/lib/types";

declare module "next-auth" {
  interface Session {
    backendToken?: string;
    appUser?: AppUser;
    authError?: string;
  }
}
