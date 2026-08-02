import Link from 'next/link';

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[radial-gradient(circle_at_top,_rgba(79,70,229,0.35),_transparent_35%),radial-gradient(circle_at_bottom_right,_rgba(14,165,233,0.14),_transparent_30%),#020617] px-6 py-12">
      <div className="w-full max-w-xl rounded-[2rem] border border-white/10 bg-white/5 p-10 shadow-glow backdrop-blur-xl sm:p-12">
        <div className="mb-10 space-y-3 text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl border border-white/10 bg-white/5 text-2xl text-indigo-200 shadow-inner">
            AI
          </div>
          <h1 className="text-4xl font-semibold tracking-tight text-white">RecruitAI OS</h1>
          <p className="mx-auto max-w-2xl text-sm leading-7 text-slate-300 sm:text-base">
            Enterprise recruitment intelligence for recruiters, sourcers, and hiring managers.
          </p>
        </div>

        <form className="space-y-6">
          <div className="grid gap-4">
            <label className="space-y-2 text-sm text-slate-300">
              <span>Email</span>
              <input
                type="email"
                placeholder="you@company.com"
                className="w-full rounded-3xl border border-slate-700 bg-slate-950/70 px-4 py-3 text-white placeholder:text-slate-500 ring-offset-2 transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </label>
            <label className="space-y-2 text-sm text-slate-300">
              <span>Password</span>
              <input
                type="password"
                placeholder="Enter your password"
                className="w-full rounded-3xl border border-slate-700 bg-slate-950/70 px-4 py-3 text-white placeholder:text-slate-500 ring-offset-2 transition focus:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </label>
          </div>

          <button
            type="submit"
            className="inline-flex w-full items-center justify-center rounded-3xl bg-indigo-500 px-5 py-3 text-sm font-semibold text-white transition hover:bg-indigo-400"
          >
            Sign in
          </button>
        </form>

        <div className="mt-8 text-center text-sm text-slate-500">
          <p>Use existing APIs on the backend. This is a frontend shell only.</p>
          <Link href="/" className="font-medium text-indigo-300 hover:text-white">
            Continue to dashboard
          </Link>
        </div>
      </div>
    </main>
  );
}
