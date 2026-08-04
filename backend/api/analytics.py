"""Analytics API endpoints (Phase 8 — Enterprise Analytics Dashboard).

Additive, read-only router exposing analytics data to the frontend dashboard:
  - GET /api/analytics/overview          : full dashboard payload (all 13 metrics)
  - GET /api/analytics/recruiter-activity : recruiter activity + voice AI usage
  - GET /api/analytics/health            : analytics data-source health

These endpoints do NOT change any existing API contract; they are additive.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from analytics import analytics_service
except Exception:  # pragma: no cover - defensive
    analytics_service = None

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/overview", response_model=None)
async def analytics_overview():
    """Return the full analytics dashboard payload.

    Includes hiring funnel, candidate pipeline, resume processing, AI score
    distribution, semantic ranking, recruiter activity, interview scheduling,
    voice AI usage, RAG queries, MCP tool usage, time-to-hire, department-wise
    hiring, and hiring trends.
    """
    try:
        if analytics_service is None:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "error", "message": "Analytics service is not available."},
            )
        return analytics_service.get_overview()
    except Exception as exc:
        logger.exception("Analytics overview failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Analytics overview failed.", "details": str(exc)},
        )


@router.get("/recruiter-activity", response_model=None)
async def analytics_recruiter_activity():
    """Return recruiter activity + voice AI usage summary."""
    try:
        if analytics_service is None:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "error", "message": "Analytics service is not available."},
            )
        return analytics_service.get_recruiter_activity()
    except Exception as exc:
        logger.exception("Analytics recruiter activity failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Recruiter activity failed.", "details": str(exc)},
        )


@router.get("/health", response_model=None)
async def analytics_health():
    """Return health of the analytics data sources."""
    try:
        if analytics_service is None:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "error", "message": "Analytics service is not available."},
            )
        return analytics_service.get_health()
    except Exception as exc:
        logger.exception("Analytics health check failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Analytics health check failed.", "details": str(exc)},
        )
