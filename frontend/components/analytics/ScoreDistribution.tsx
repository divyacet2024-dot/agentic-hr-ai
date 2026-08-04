"use client";

import type { Bucket } from "../../hooks/useAnalytics";

/**
 * ScoreDistribution — renders the AI score distribution as vertical CSS bars.
 */
export default function ScoreDistribution({ buckets }: { buckets: Bucket[] }) {
  const max = Math.max(1, ...buckets.map((b) => b.count));

  return (
    <div className="flex h-40 items-end gap-3">
      {buckets.map((bucket) => {
        const pct = Math.round((bucket.count / max) * 100);
        return (
          <div key={bucket.bucket} className="flex flex-1 flex-col items-center gap-2">
            <span className="text-xs font-semibold text-slate-300">{bucket.count}</span>
            <div
              className="w-full rounded-t-xl bg-gradient-to-t from-indigo-600/70 to-indigo-400/70"
              style={{ height: `${Math.max(pct, 2)}%` }}
            />
            <span className="text-[10px] uppercase tracking-[0.15em] text-slate-500">
              {bucket.bucket}
            </span>
          </div>
        );
      })}
    </div>
  );
}
