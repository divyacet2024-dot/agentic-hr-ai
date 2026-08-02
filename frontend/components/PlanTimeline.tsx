type PlanStep = {
  title: string;
  description: string;
};

const planSteps: PlanStep[] = [
  {
    title: 'Understanding Requirements',
    description: 'Capture role and hiring constraints before planning.',
  },
  {
    title: 'Collect Missing Information',
    description: 'Ask one follow-up question at a time.',
  },
  {
    title: 'Create Hiring Plan',
    description: 'Assemble the hiring brief and next actions.',
  },
  {
    title: 'Waiting for Confirmation',
    description: 'Hold until recruiter confirms the plan.',
  },
];

export default function PlanTimeline({ currentStep }: { currentStep: number }) {
  return (
    <div className="space-y-4">
      <div className="rounded-3xl border border-slate-800/90 bg-slate-950/80 p-5">
        <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">Planning workflow</p>
        <p className="mt-2 text-base leading-7 text-slate-300">Hiring request detected. These steps show progress through the recruitment plan.</p>
      </div>

      <div className="space-y-3">
        {planSteps.map((step, index) => {
          const completed = index < currentStep;
          const active = index === currentStep;
          return (
            <div
              key={step.title}
              className={`group overflow-hidden rounded-3xl border p-5 transition ${
                completed
                  ? 'border-emerald-500/30 bg-emerald-500/10'
                  : active
                  ? 'border-indigo-500/30 bg-indigo-500/10 shadow-[0_0_0_1px_rgba(99,102,241,0.2)]'
                  : 'border-white/10 bg-slate-950/75'
              }`}
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-sm font-semibold text-white">{step.title}</p>
                  <p className="mt-2 text-sm leading-6 text-slate-400">{step.description}</p>
                </div>
                <div className={`flex h-10 w-10 items-center justify-center rounded-2xl text-sm font-semibold ${
                  completed ? 'bg-emerald-500 text-slate-950' : active ? 'bg-indigo-500 text-white' : 'bg-slate-800 text-slate-400'
                }`}>
                  {index + 1}
                </div>
              </div>
              {active && (
                <div className="mt-4 h-2 overflow-hidden rounded-full bg-slate-900">
                  <div className="h-full w-full animate-pulse bg-gradient-to-r from-indigo-500 via-sky-400 to-emerald-400" />
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
