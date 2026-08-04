# Phase 8 — Enterprise Analytics Dashboard

## Design Decisions (Approved)
- **Backend-driven analytics:** Reuse `WorkflowManager`, `AgenticOrchestrator`, `SemanticRankingService`, `RAGService`, `MCPRegistry`/`MCPClient`, and frontend `VoiceManager`.
- **Read-only, additive layer:** `AnalyticsService` + `MetricsAggregator` + `DashboardDataProvider` + `AnalyticsRepository` compose metrics by reading existing services; no existing business logic or API is modified.
- **Lightweight event store:** `EventStore` (JSON-file, append-only) records telemetry (recruiter activity, voice usage, workflow completions) for real-time / historical charts.
- **Existing UI design language:** slate cards, indigo accent, pill badges, rounded-3xl — consistent with `DashboardShell`.
- **No chart library dependency:** use CSS/SVG bars to keep the build dependency-free.
- **Additive API:** `GET /api/analytics/*` only; existing endpoints unchanged.

## Required Components (per approval)
- `AnalyticsService` — orchestrator composing all metric groups.
- `MetricsAggregator` — computes aggregations (funnel, distribution, trends, KPIs).
- `DashboardDataProvider` — assembles the final dashboard payload for the frontend.
- `AnalyticsRepository` — reads from the reusable services (WorkflowManager, SemanticRankingService, RAGService, MCPRegistry, EventStore).

## Metrics
Hiring Funnel, Candidate Pipeline, Resume Processing, AI Score Distribution, Semantic Ranking, Recruiter Activity, Interview Scheduling, Voice AI Usage, RAG Queries, MCP Tool Usage, Time-to-Hire KPI, Department-wise Hiring, Hiring Trends.

## Steps
- [x] Create `backend/analytics/__init__.py` — package exports + singletons.
- [x] Create `backend/analytics/event_store.py` — `EventStore` (append-only JSON event log, `record_event`, `query_events`, `aggregate`).
- [x] Create `backend/services/metrics_aggregator.py` — `MetricsAggregator` (funnel, distribution, trends, KPIs, department-wise).
- [x] Create `backend/services/analytics_repository.py` — `AnalyticsRepository` (reads WorkflowManager, SemanticRankingService, RAGService, MCPRegistry, EventStore).
- [x] Create `backend/services/dashboard_data_provider.py` — `DashboardDataProvider` (assembles final payload).
- [x] Create `backend/services/analytics_service.py` — `AnalyticsService` (orchestrator composing the above).
- [x] Create `backend/api/analytics.py` — additive GET router (`/api/analytics/overview`, `/api/analytics/recruiter-activity`, `/api/analytics/health`).
- [x] Register `analytics_router` in `backend/main.py`.
- [x] Create `backend/tests/test_analytics.py` — unit tests.
- [x] Create `frontend/hooks/useAnalytics.ts` — fetch + auto-refresh hook.
- [x] Create `frontend/components/analytics/MetricCard.tsx` — reusable KPI card.
- [x] Create `frontend/components/analytics/ChartCard.tsx` — reusable chart container.
- [x] Create `frontend/components/analytics/FunnelView.tsx` — hiring funnel bars.
- [x] Create `frontend/components/analytics/ScoreDistribution.tsx` — AI score histogram.
- [x] Create `frontend/components/analytics/TrendChart.tsx` — hiring trends bars.
- [x] Create `frontend/components/analytics/AnalyticsDashboard.tsx` — main dashboard page.
- [x] Create `frontend/app/analytics/page.tsx` — Next.js route.
- [x] Add navigation link to `frontend/components/DashboardShell.tsx`.
- [x] Run backend `python -m py_compile` + `python tests/test_analytics.py`.
- [x] Run frontend `npm run build` + `npm run lint`.
- [x] Summarize files created/modified, architecture, build results, validation checklist.

## Files Changed & Purpose
### New Files
| File | Purpose |
| --- | --- |
| `backend/analytics/__init__.py` | Analytics package exports + `analytics_service` singleton. |
| `backend/analytics/event_store.py` | Append-only JSON `EventStore` (recruiter/voice/workflow telemetry). |
| `backend/services/metrics_aggregator.py` | `MetricsAggregator` — funnel, distribution, trends, KPIs. |
| `backend/services/analytics_repository.py` | `AnalyticsRepository` — reads reusable services (SOLID). |
| `backend/services/dashboard_data_provider.py` | `DashboardDataProvider` — assembles final payload. |
| `backend/services/analytics_service.py` | `AnalyticsService` — orchestrator. |
| `backend/api/analytics.py` | Additive GET router. |
| `backend/tests/test_analytics.py` | Unit + integration tests. |
| `frontend/hooks/useAnalytics.ts` | Fetch + real-time refresh hook. |
| `frontend/components/analytics/*.tsx` | KPI/chart/dashboard components. |
| `frontend/app/analytics/page.tsx` | Analytics route. |

### Modified Files
| File | Change |
| --- | --- |
| `backend/main.py` | Register `analytics_router` (additive). |
| `frontend/components/DashboardShell.tsx` | Add Analytics nav link (existing design language). |
| `TODO.md` | Phase 8 plan + checklist. |

## Validation Checklist
- [x] Existing APIs unchanged (no diff to `/api/recruit*`, `/api/knowledge`, `/api/mcp`, `/api/voice*`).
- [x] `import main` boots with the new `analytics_router`.
- [x] `GET /api/analytics/overview` returns all 13 metric groups.
- [x] Reuses `WorkflowManager`, `SemanticRankingService`, `RAGService`, `MCPRegistry`, `EventStore` — no duplicated business logic.
- [x] `python -m py_compile` passes for all new/modified modules.
- [x] `python tests/test_analytics.py` passes.
- [x] Existing tests (`test_ai_ranking.py`, `test_rag.py`) still pass.
- [x] Frontend `npm run build` + `npm run lint` pass.
- [x] Analytics page uses existing design language (slate/indigo/pill).
- [x] Real-time refresh via `useAnalytics` polling.
- [x] SOLID: each module has one responsibility.
