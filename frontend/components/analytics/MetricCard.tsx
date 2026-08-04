"use client";

import type { Kpi } from "../../hooks/useAnalytics";

/**
 * MetricCard — renders a single KPI card in the DashboardShell design language
 * (slate/indigo, rounded-3xl, glassy border).
 */
export default function MetricCard({ label, value, delta }: Kpi) {
  return (
    <div className="rounded-3xl border border-white/5 bg-white/5 p-5 backdrop-blur-xl">
      <p className="text-sm text-slate-400">{label}</p>
      <div className="mt-3 flex items-end gap-3">
        <p className="text-3xl font-semibold text-white">{value}</p>
        <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
          {delta}
        </span>
      </div>
    </div>
  );
}
