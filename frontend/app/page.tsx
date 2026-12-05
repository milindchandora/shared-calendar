import { auth, signIn } from "@/auth";
import CalendarApp from "@/components/CalendarApp";

export default async function Home() {
  const session = await auth();

  if (session?.backendToken && session.appUser) {
    return <CalendarApp token={session.backendToken} me={session.appUser} />;
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-indigo-50 to-slate-100 p-6">
      <div className="w-full max-w-md rounded-2xl bg-white p-8 text-center shadow-xl">
        <div className="text-4xl">📅</div>
        <h1 className="mt-3 text-2xl font-semibold text-slate-900">Team Shared Calendar</h1>
        <p className="mt-2 text-sm text-slate-600">
          One shared Google Calendar for the team. Bookings are checked for clashes across everyone, with free
          alternatives suggested automatically.
        </p>
        {session?.authError && (
          <p className="mt-4 rounded-md bg-red-50 p-2 text-sm text-red-700">
            Sign-in could not reach the calendar service ({session.authError}). Please try again.
          </p>
        )}
        <form
          action={async () => {
            "use server";
            await signIn("google", { redirectTo: "/" });
          }}
        >
          <button
            type="submit"
            className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-3 font-medium text-slate-800 shadow-sm hover:bg-slate-50"
          >
            <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
              <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
              <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
              <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
              <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
            </svg>
            Sign in with Google
          </button>
        </form>
        <p className="mt-4 text-xs text-slate-400">
          Access is limited to approved test users. We request calendar event access so your bookings are created as you.
        </p>
      </div>
    </main>
  );
}
