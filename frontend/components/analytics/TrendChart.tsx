"use client";

import type { AnalyticsOverview } from "../../hooks/useAnalytics";

/**
 * TrendChart — renders hiring trends as a grouped CSS bar chart (hires vs.
 * openings) across time slots. Pure CSS, no chart library.
 */
export default function TrendChart({ trends }: { trends: AnalyticsOverview["hiring_trends"] }) {
  const max = Math.max(1, ...trends.flatMap((t) => [t.hires, t.openings]));

  return (
    <div className="flex h-48 items-end gap-2">
      {trends.map((trend, index) => (
        <div key={trend.period} className="flex flex-1 flex-col items-center gap-2">
          <div className="flex h-full w-full items-end justify-center gap-1">
            <div
              className="w-3 rounded-t bg-indigo-500/80"
              style={{ height: `${Math.max((trend.hires / max) * 100, 2)}%` }}
              title={`Hires: ${trend.hires}`}
            />
            <div
              className="w-3 rounded-t bg-emerald-400/70"
              style={{ height: `${Math.max((trend.openings / max) * 100, 2)}%` }}
              title={`Openings: ${trend.openings}`}
            />
          </div>
          <span className="text-[10px] uppercase tracking-[0.15em] text-slate-500">
            {index + 1}
          </span>
        </div>
      ))}
    </div>
  );
}
