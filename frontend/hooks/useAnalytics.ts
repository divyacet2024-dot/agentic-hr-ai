"use client";

/**
 * useAnalytics.ts
 * React hook that fetches the analytics overview payload from the backend.
 *
 * Reuses the existing API_BASE_URL convention used by ConversationDashboard
 * and WorkflowManager. Polls every `intervalMs` for a lightweight real-time
 * feel (read-only GET endpoint).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { authenticatedFetch } from "@/services/authenticatedFetch";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface Kpi {
  label: string;
  value: string | number;
  delta: string;
}

export interface FunnelStage {
  stage: string;
  value: number;
}

export interface Bucket {
  bucket: string;
  low: number;
  high: number;
  count: number;
}

export interface AnalyticsOverview {
  generated_at: number;
  hiring_funnel: FunnelStage[];
  candidate_pipeline: { role: string; status: string; count: number }[];
  resume_processing: { applicants: number; parsed: number; failed: number; matched: number };
  ai_score_distribution: Bucket[];
  semantic_ranking: {
    total_candidates: number;
    eligible_count: number;
    average_score: number;
    average_semantic_score: number;
  };
  recruiter_activity: { recruiter: string; action: string; count: number }[];
  interview_scheduling: {
    total_scheduled: number;
    scheduled_by_mode: Record<string, number>;
    scheduled_by_role: Record<string, number>;
  };
  voice_ai_usage: {
    total_sessions: number;
    total_utterances: number;
    state_counts: Record<string, number>;
  };
  rag_query_stats: {
    total_queries: number;
    queries_by_kb: Record<string, number>;
    knowledge_bases: { slug: string; label: string; documents: number; chunks: number }[];
  };
  mcp_tool_usage: {
    total_calls: number;
    by_server: Record<string, number>;
    by_tool: Record<string, number>;
    failures: number;
    fallbacks: number;
  };
  time_to_hire: { average_days: number; total_completed: number; total_hires: number };
  department_wise_hiring: { department: string; openings: number; hires: number }[];
  hiring_trends: { period: string | number; label: string; hires: number; openings: number }[];
  kpis: Kpi[];
}

export type AnalyticsState = {
  data: AnalyticsOverview | null;
  loading: boolean;
  error: string | null;
};

export function useAnalytics(intervalMs = 15_000) {
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const [state, setState] = useState<AnalyticsState>({
    data: null,
    loading: true,
    error: null,
  });
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setState({ data: null, loading: false, error: "Sign in to view analytics." });
      return;
    }

    try {
      const response = await authenticatedFetch(`${API_BASE_URL}/api/analytics/overview`);
      if (!response.ok) {
        throw new Error(`Analytics request failed (${response.status})`);
      }
      const data = (await response.json()) as AnalyticsOverview;
      setState({ data, loading: false, error: null });
    } catch (err) {
      setState((prev) => ({
        data: prev.data,
        loading: false,
        error: err instanceof Error ? err.message : "Unknown analytics error",
      }));
    }
  }, [authLoading, isAuthenticated]);

  useEffect(() => {
    if (authLoading) return;
    if (!isAuthenticated) {
      setState({ data: null, loading: false, error: "Sign in to view analytics." });
      return;
    }

    void refresh();
    timerRef.current = setInterval(() => void refresh(), intervalMs);
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [authLoading, isAuthenticated, refresh, intervalMs]);

  return { ...state, refresh };
}
