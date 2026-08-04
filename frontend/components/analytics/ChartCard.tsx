"use client";

import type { ReactNode } from "react";

/**
 * ChartCard — a glassy container card used to frame each analytics chart,
 * matching the DashboardShell design language.
 */
export default function ChartCard({
  eyebrow,
  title,
  subtitle,
  badge,
  children,
}: {
  eyebrow: string;
  title: string;
  subtitle?: string;
  badge?: string;
  children: ReactNode;
}) {
  return (
    <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-6 shadow-glow backdrop-blur-xl">
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.2em] text-indigo-300/80">{eyebrow}</p>
          <h2 className="mt-2 text-2xl font-semibold text-white">{title}</h2>
          {subtitle && <p className="mt-2 text-sm leading-6 text-slate-400">{subtitle}</p>}
        </div>
        {badge && (
          <span className="rounded-full bg-indigo-500/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-indigo-200">
            {badge}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}
