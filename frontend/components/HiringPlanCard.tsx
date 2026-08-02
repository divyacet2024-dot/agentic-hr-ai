type HiringPlan = {
  role: string;
  experience: string;
  location: string;
  cgpa: string;
  openings: string;
  workMode: string;
};

export default function HiringPlanCard({ plan }: { plan: HiringPlan }) {
  return (
    <div className="rounded-[2rem] border border-indigo-500/20 bg-indigo-500/5 p-6 shadow-glow backdrop-blur-xl">
      <div className="mb-4 flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.2em] text-indigo-200/80">Hiring plan</p>
          <h3 className="mt-2 text-2xl font-semibold text-white">Ready for confirmation</h3>
        </div>
        <span className="rounded-3xl bg-white/5 px-4 py-2 text-xs uppercase tracking-[0.2em] text-slate-300">Review only</span>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {Object.entries(plan).map(([label, value]) => (
          <div key={label} className="rounded-3xl border border-white/10 bg-slate-950/70 px-4 py-4">
            <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{label.replace(/([A-Z])/g, ' $1')}</p>
            <p className="mt-2 text-lg font-semibold text-white">{value || 'Not specified'}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
