"use client";

import type { FunnelStage } from "../../hooks/useAnalytics";

/**
 * FunnelView — renders the hiring funnel as a horizontal bar list using pure
 * CSS/SVG bars (no chart library dependency), matching the slate/indigo design.
 */
export default function FunnelView({ stages }: { stages: FunnelStage[] }) {
  const max = Math.max(1, ...stages.map((s) => s.value));

  return (
    <div className="space-y-3">
      {stages.map((stage) => {
        const pct = Math.round((stage.value / max) * 100);
        return (
          <div key={stage.stage} className="flex items-center gap-4">
            <div className="w-28 shrink-0 text-right text-sm text-slate-400 capitalize">
              {stage.stage}
            </div>
            <div className="relative h-7 flex-1 overflow-hidden rounded-full bg-slate-950/70">
              <div
                className="flex h-full items-center rounded-full bg-gradient-to-r from-indigo-500/70 to-indigo-400/70 px-3 transition-all"
                style={{ width: `${Math.max(pct, 4)}%` }}
              >
                <span className="text-xs font-semibold text-white">{stage.value}</span>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
