import type { Metadata } from "next";
import Link from "next/link";
import AnalyticsDashboard from "../../components/analytics/AnalyticsDashboard";

export const metadata: Metadata = {
  title: "Analytics · RecruitAI OS",
  description: "Enterprise analytics dashboard for HR recruiters",
};

export default function AnalyticsPage() {
  return (
    <div className="min-h-screen bg-slate-950/90 px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-6">
        <header className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
          <div className="flex flex-col gap-6 xl:flex-row xl:items-center xl:justify-between">
            <div>
              <p className="text-sm uppercase tracking-[0.24em] text-indigo-300/80">RecruitAI OS</p>
              <h1 className="mt-3 text-4xl font-semibold text-white md:text-5xl">
                Enterprise Analytics
              </h1>
              <p className="mt-3 max-w-2xl text-base leading-8 text-slate-300">
                A real-time analytics dashboard reusing the existing recruitment,
                RAG, MCP, semantic-ranking, and voice services — no business logic duplicated.
              </p>
            </div>
            <Link
              href="/"
              className="inline-flex items-center gap-3 rounded-3xl border border-white/10 bg-slate-950/70 px-5 py-4 text-sm text-slate-200 shadow-inner transition hover:border-indigo-400/40 hover:text-white"
            >
              <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-indigo-500/15 text-indigo-300">
                ←
              </span>
              Back to workspace
            </Link>
          </div>
        </header>

        <AnalyticsDashboard />
      </div>
    </div>
  );
}
