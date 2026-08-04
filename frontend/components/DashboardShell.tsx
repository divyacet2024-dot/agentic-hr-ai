import Link from 'next/link';

const kpis = [
  { label: 'Candidates processed', value: '324', delta: '+18%' },
  { label: 'Shortlisted', value: '86', delta: '+14%' },
  { label: 'Interview-ready', value: '47', delta: '+22%' },
  { label: 'AI insights applied', value: '92%', delta: '+6%' },
];

const workflows = [
  { title: 'Resume parsing', description: 'Extract candidate profiles from uploaded resumes.' },
  { title: 'Match scoring', description: 'Rank best-fit candidates against roles.' },
  { title: 'Hiring intelligence', description: 'Surface explainable candidate recommendations.' },
  { title: 'Interview planning', description: 'Build smart interview shortlists.' },
];

const chatMessages = [
  { speaker: 'AI', text: 'RecruitAI found 86 strong fits. Review the shortlist or explore candidate insights.' },
  { speaker: 'You', text: 'Show me the top 5 candidates for engineering leadership.' },
];

export default function DashboardShell() {
  return (
    <div className="min-h-screen bg-slate-950/90 px-4 py-6 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-6">
        <header className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
          <div className="flex flex-col gap-6 xl:flex-row xl:items-center xl:justify-between">
            <div>
              <p className="text-sm uppercase tracking-[0.24em] text-indigo-300/80">RecruitAI OS</p>
              <h1 className="mt-3 text-4xl font-semibold text-white md:text-5xl">Talent intelligence for modern hiring</h1>
              <p className="mt-3 max-w-2xl text-base leading-8 text-slate-300">
                A polished dashboard shell optimized for recruiter workflows, candidate visibility, and AI-driven hiring decisions.
              </p>
            </div>
<div className="flex items-center gap-3">
              <Link
                href="/analytics"
                className="inline-flex items-center gap-3 rounded-3xl border border-white/10 bg-slate-950/70 px-5 py-4 text-sm text-slate-200 shadow-inner transition hover:border-indigo-400/40 hover:text-white"
              >
                <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-indigo-500/15 text-indigo-300">📊</span>
                Analytics
              </Link>
              <div className="inline-flex items-center gap-3 rounded-3xl border border-white/10 bg-slate-950/70 px-5 py-4 text-sm text-slate-200 shadow-inner">
                <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl bg-indigo-500/15 text-indigo-300">HR</span>
                Active workspace
              </div>
            </div>
          </div>
        </header>

        <main className="grid gap-6 xl:grid-cols-[320px_minmax(0,1fr)_420px]">
          <section className="space-y-6">
            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <div className="mb-5 flex items-start justify-between gap-4">
                <div>
                  <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Overview</p>
                  <h2 className="mt-2 text-2xl font-semibold text-white">Recruitment funnel</h2>
                </div>
                <button className="rounded-3xl border border-white/10 bg-slate-950/80 px-4 py-2 text-sm text-slate-200 transition hover:border-indigo-400/40 hover:text-white">
                  Refresh
                </button>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                {kpis.map((kpi) => (
                  <div key={kpi.label} className="rounded-3xl border border-white/5 bg-white/5 p-5 backdrop-blur-xl">
                    <p className="text-sm text-slate-400">{kpi.label}</p>
                    <div className="mt-3 flex items-end gap-3">
                      <p className="text-3xl font-semibold text-white">{kpi.value}</p>
                      <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
                        {kpi.delta}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <div className="mb-5 flex items-center justify-between gap-4">
                <div>
                  <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Workflow</p>
                  <h2 className="mt-2 text-2xl font-semibold text-white">AI job orchestration</h2>
                </div>
                <span className="rounded-full bg-indigo-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-indigo-200">
                  Visual only
                </span>
              </div>
              <div className="space-y-4">
                {workflows.map((workflow) => (
                  <div key={workflow.title} className="rounded-3xl border border-slate-800/90 bg-slate-950/70 p-5 transition hover:-translate-y-0.5 hover:border-indigo-500/20 hover:bg-slate-900/80">
                    <h3 className="text-lg font-semibold text-white">{workflow.title}</h3>
                    <p className="mt-2 text-sm leading-6 text-slate-400">{workflow.description}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          <section className="space-y-6">
            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <div className="mb-5 flex items-center justify-between gap-4">
                <div>
                  <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Candidate pipeline</p>
                  <h2 className="mt-2 text-2xl font-semibold text-white">Shortlist preview</h2>
                </div>
                <button className="rounded-3xl border border-white/10 bg-indigo-500/10 px-4 py-2 text-sm text-indigo-200 transition hover:bg-indigo-500/20">
                  View all
                </button>
              </div>
              <div className="space-y-4">
                {['Aaliya K.', 'Marcus D.', 'Priya S.'].map((name, index) => (
                  <div key={name} className="rounded-3xl border border-slate-800/90 bg-slate-950/70 p-5">
                    <div className="flex items-center justify-between gap-4">
                      <div>
                        <p className="font-semibold text-white">{name}</p>
                        <p className="mt-1 text-sm text-slate-400">Senior Product Growth</p>
                      </div>
                      <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-emerald-200">
                        {index === 0 ? 'Lead' : 'Strong fit'}
                      </span>
                    </div>
                    <div className="mt-4 grid gap-3 sm:grid-cols-3">
                      <div className="rounded-2xl bg-slate-950/80 p-3 text-xs text-slate-400">AI Match: 97%</div>
                      <div className="rounded-2xl bg-slate-950/80 p-3 text-xs text-slate-400">Experience: 10 yrs</div>
                      <div className="rounded-2xl bg-slate-950/80 p-3 text-xs text-slate-400">Skills: Leadership, Strategy, AI</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <div className="mb-5 flex items-center justify-between gap-4">
                <div>
                  <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">AI assistant</p>
                  <h2 className="mt-2 text-2xl font-semibold text-white">Recruiter chat</h2>
                </div>
                <span className="rounded-full bg-white/5 px-3 py-1 text-xs uppercase tracking-[0.2em] text-slate-300">
                  Shell mode
                </span>
              </div>
              <div className="space-y-4">
                {chatMessages.map((message) => (
                  <div key={message.text} className={`rounded-3xl p-5 ${message.speaker === 'AI' ? 'bg-indigo-500/10 border border-indigo-500/10' : 'bg-slate-950/70 border border-slate-800/90'}`}>
                    <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{message.speaker}</p>
                    <p className="mt-2 text-sm leading-7 text-slate-200">{message.text}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          <aside className="space-y-6">
            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <h2 className="text-xl font-semibold text-white">System status</h2>
              <div className="mt-5 space-y-4 text-sm text-slate-300">
                <div className="flex items-center justify-between gap-4 rounded-3xl border border-slate-800/90 bg-slate-950/75 px-4 py-4">
                  <span>API health</span>
                  <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-emerald-200">Online</span>
                </div>
                <div className="flex items-center justify-between gap-4 rounded-3xl border border-slate-800/90 bg-slate-950/75 px-4 py-4">
                  <span>Data sync</span>
                  <span className="rounded-full bg-indigo-500/10 px-3 py-1 text-indigo-200">Ready</span>
                </div>
                <div className="rounded-3xl border border-slate-800/90 bg-slate-950/75 px-4 py-4">
                  <p className="text-sm text-slate-400">Next upload window</p>
                  <p className="mt-2 text-lg font-semibold text-white">Today, 11:30 AM</p>
                </div>
              </div>
            </div>

            <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
              <h2 className="text-xl font-semibold text-white">Recent activity</h2>
              <ul className="mt-5 space-y-4 text-sm text-slate-300">
                {[
                  'Uploaded 56 resumes in batch import',
                  'Generated candidate insights for Q3 hiring plan',
                  'Updated role model for Data Science',
                ].map((item) => (
                  <li key={item} className="rounded-3xl border border-slate-800/90 bg-slate-950/75 px-4 py-4">{item}</li>
                ))}
              </ul>
            </div>
          </aside>
        </main>
      </div>
    </div>
  );
}
