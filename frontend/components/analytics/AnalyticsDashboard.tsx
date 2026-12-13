"use client";

import { useAnalytics } from "../../hooks/useAnalytics";
import MetricCard from "./MetricCard";
import ChartCard from "./ChartCard";
import FunnelView from "./FunnelView";
import ScoreDistribution from "./ScoreDistribution";
import TrendChart from "./TrendChart";

/**
 * AnalyticsDashboard — the Enterprise Analytics Dashboard (Phase 8).
 *
 * Renders all 13 metric groups from the backend /api/analytics/overview
 * endpoint using the existing DashboardShell design language (slate/indigo,
 * glassy rounded-3xl cards, pure CSS/SVG bars — no chart library).
 */
export default function AnalyticsDashboard() {
  const { data, loading, error, refresh } = useAnalytics();

  if (loading && !data) {
    return (
      <div className="rounded-[2rem] border border-white/10 bg-slate-900/80 p-10 text-center shadow-glow backdrop-blur-xl">
        <div className="mx-auto h-8 w-8 animate-spin rounded-full border-2 border-indigo-400 border-t-transparent" />
        <p className="mt-4 text-sm text-slate-400">Loading analytics…</p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="rounded-[2rem] border border-red-500/20 bg-red-500/5 p-10 text-center shadow-glow backdrop-blur-xl">
        <p className="text-sm text-red-300">Analytics unavailable: {error}</p>
        <button
          onClick={() => void refresh()}
          className="mt-4 rounded-3xl border border-white/10 bg-slate-900/80 px-4 py-2 text-sm text-slate-200 transition hover:border-indigo-400/40 hover:text-white"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const {
    kpis,
    hiring_funnel,
    candidate_pipeline,
    resume_processing,
    ai_score_distribution,
    semantic_ranking,
    recruiter_activity,
    interview_scheduling,
    voice_ai_usage,
    rag_query_stats,
    mcp_tool_usage,
    time_to_hire,
    department_wise_hiring,
    hiring_trends,
  } = data;

  return (
    <div className="space-y-6">
      {/* Top KPI row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {kpis.map((kpi) => (
          <MetricCard key={kpi.label} label={kpi.label} value={kpi.value} delta={kpi.delta} />
        ))}
      </div>

      {/* Hiring funnel + resume processing */}
      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard eyebrow="Pipeline" title="Hiring funnel" badge="Live">
          <FunnelView stages={hiring_funnel} />
        </ChartCard>

        <ChartCard eyebrow="Documents" title="Resume processing">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              { label: "Applicants", value: resume_processing.applicants },
              { label: "Parsed", value: resume_processing.parsed },
              { label: "Matched", value: resume_processing.matched },
              { label: "Failed", value: resume_processing.failed },
            ].map((item) => (
              <div key={item.label} className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
                <p className="text-2xl font-semibold text-white">{item.value}</p>
                <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">{item.label}</p>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* AI score distribution + semantic ranking */}
      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard eyebrow="AI scoring" title="AI score distribution">
          <ScoreDistribution buckets={ai_score_distribution} />
        </ChartCard>

        <ChartCard eyebrow="Semantic ranking" title="Semantic ranking stats">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              { label: "Candidates", value: semantic_ranking.total_candidates },
              { label: "Eligible", value: semantic_ranking.eligible_count },
              { label: "Avg score", value: `${semantic_ranking.average_score}%` },
              { label: "Avg semantic", value: `${semantic_ranking.average_semantic_score}%` },
            ].map((item) => (
              <div key={item.label} className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
                <p className="text-2xl font-semibold text-white">{item.value}</p>
                <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">{item.label}</p>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* Candidate pipeline + recruiter activity */}
      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard eyebrow="Pipeline" title="Candidate pipeline">
          <div className="space-y-3">
            {candidate_pipeline.length === 0 && (
              <p className="text-sm text-slate-500">No pipeline activity recorded yet.</p>
            )}
            {candidate_pipeline.map((row, index) => (
              <div key={index} className="flex items-center justify-between rounded-3xl border border-slate-800/90 bg-slate-950/70 px-4 py-3">
                <div>
                  <p className="font-medium text-white">{row.role}</p>
                  <p className="text-xs text-slate-500 capitalize">{row.status}</p>
                </div>
                <span className="rounded-full bg-indigo-500/10 px-3 py-1 text-sm font-semibold text-indigo-200">
                  {row.count}
                </span>
              </div>
            ))}
          </div>
        </ChartCard>

        <ChartCard eyebrow="People" title="Recruiter activity">
          <div className="space-y-3">
            {recruiter_activity.length === 0 && (
              <p className="text-sm text-slate-500">No recruiter activity recorded yet.</p>
            )}
            {recruiter_activity.map((row, index) => (
              <div key={index} className="flex items-center justify-between rounded-3xl border border-slate-800/90 bg-slate-950/70 px-4 py-3">
                <div>
                  <p className="font-medium text-white">{row.recruiter}</p>
                  <p className="text-xs text-slate-500 capitalize">{row.action}</p>
                </div>
                <span className="rounded-full bg-emerald-500/10 px-3 py-1 text-sm font-semibold text-emerald-200">
                  {row.count}
                </span>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* Interview scheduling + voice AI */}
      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard eyebrow="Scheduling" title="Interview scheduling">
          <div className="grid grid-cols-2 gap-4">
            <div className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
              <p className="text-3xl font-semibold text-white">{interview_scheduling.total_scheduled}</p>
              <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">Scheduled</p>
            </div>
            <div className="rounded-3xl border border-white/5 bg-white/5 p-4">
              {Object.entries(interview_scheduling.scheduled_by_mode).map(([mode, count]) => (
                <div key={mode} className="flex items-center justify-between text-sm">
                  <span className="capitalize text-slate-400">{mode}</span>
                  <span className="font-semibold text-white">{count}</span>
                </div>
              ))}
            </div>
          </div>
        </ChartCard>

        <ChartCard eyebrow="Voice AI" title="Voice AI usage">
          <div className="grid grid-cols-3 gap-4">
            {[
              { label: "Sessions", value: voice_ai_usage.total_sessions },
              { label: "Utterances", value: voice_ai_usage.total_utterances },
              { label: "States", value: Object.keys(voice_ai_usage.state_counts).length },
            ].map((item) => (
              <div key={item.label} className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
                <p className="text-2xl font-semibold text-white">{item.value}</p>
                <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">{item.label}</p>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* RAG + MCP */}
      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard eyebrow="Knowledge" title="RAG query stats">
          <div className="grid grid-cols-2 gap-4">
            <div className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
              <p className="text-3xl font-semibold text-white">{rag_query_stats.total_queries}</p>
              <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">Total queries</p>
            </div>
            <div className="rounded-3xl border border-white/5 bg-white/5 p-4">
              {rag_query_stats.knowledge_bases.map((kb) => (
                <div key={kb.slug} className="flex items-center justify-between text-sm">
                  <span className="text-slate-400">{kb.label}</span>
                  <span className="font-semibold text-white">{kb.documents} docs</span>
                </div>
              ))}
            </div>
          </div>
        </ChartCard>

        <ChartCard eyebrow="Tooling" title="MCP tool usage">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {[
              { label: "Calls", value: mcp_tool_usage.total_calls },
              { label: "Failures", value: mcp_tool_usage.failures },
              { label: "Fallbacks", value: mcp_tool_usage.fallbacks },
              { label: "Tools", value: Object.keys(mcp_tool_usage.by_tool).length },
            ].map((item) => (
              <div key={item.label} className="rounded-3xl border border-white/5 bg-white/5 p-4 text-center">
                <p className="text-2xl font-semibold text-white">{item.value}</p>
                <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-400">{item.label}</p>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      {/* Time-to-hire + department + trends */}
      <div className="grid gap-6 lg:grid-cols-3">
        <ChartCard eyebrow="KPI" title="Time-to-hire">
          <div className="rounded-3xl border border-white/5 bg-white/5 p-5 text-center">
            <p className="text-4xl font-semibold text-white">{time_to_hire.average_days}d</p>
            <p className="mt-2 text-xs uppercase tracking-[0.2em] text-slate-400">Average days</p>
            <p className="mt-3 text-sm text-slate-400">
              {time_to_hire.total_completed} workflows · {time_to_hire.total_hires} hires
            </p>
          </div>
        </ChartCard>

        <ChartCard eyebrow="Structure" title="Department-wise hiring">
          <div className="space-y-3">
            {department_wise_hiring.length === 0 && (
              <p className="text-sm text-slate-500">No department data yet.</p>
            )}
            {department_wise_hiring.map((row, index) => (
              <div key={index} className="flex items-center justify-between rounded-3xl border border-slate-800/90 bg-slate-950/70 px-4 py-3">
                <span className="font-medium text-white">{row.department}</span>
                <span className="text-sm text-slate-400">
                  {row.openings} openings · {row.hires} hires
                </span>
              </div>
            ))}
          </div>
        </ChartCard>

        <ChartCard eyebrow="Trends" title="Hiring trends" badge="12 slots">
          <TrendChart trends={hiring_trends} />
        </ChartCard>
      </div>
    </div>
  );
}
