"""Enterprise Integration API endpoints (Phase 10).

Additive, auth-guarded router exposing the connector framework:
  - GET  /api/integrations/connectors : list registered connectors
  - GET  /api/integrations/capabilities : list known capabilities
  - POST /api/integrations/plan       : Planner Agent auto-selection plan
  - GET  /api/integrations/health     : connector health + audit summary
  - POST /api/integrations/execute    : execute a connector operation

These endpoints are additive; they do NOT change any existing API contract.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from auth import require_permissions
from connectors import integration_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/integrations", tags=["Enterprise Integrations"])


class PlanRequest(BaseModel):
    """Request payload for the Planner Agent connector-selection plan."""

    capabilities: Optional[list] = Field(default=None, description="Explicit required capabilities.")
    intent: str = Field(default="", description="Natural-language intent for capability inference.")


class ExecuteRequest(BaseModel):
    """Request payload for executing a connector operation."""

    connector: str = Field(..., min_length=1)
    operation: str = Field(..., min_length=1)
    params: Dict[str, Any] = Field(default_factory=dict)


@router.get("/connectors", response_model=None)
async def list_connectors():
    """Return the catalog of registered connectors."""
    try:
        return {
            "status": "success",
            "connectors": integration_manager.list_connectors(),
        }
    except Exception as exc:
        logger.exception("List connectors failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to list connectors.", "details": str(exc)},
        )


@router.get("/capabilities", response_model=None)
async def list_capabilities():
    """Return all known integration capabilities."""
    try:
        return {
            "status": "success",
            "capabilities": integration_manager.list_capabilities(),
        }
    except Exception as exc:
        logger.exception("List capabilities failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to list capabilities.", "details": str(exc)},
        )


@router.post("/plan", response_model=None)
async def plan_connectors(request: PlanRequest):
    """Return an auto-selection plan for the required capabilities/intent."""
    try:
        from connectors import connector_planner

        plan = connector_planner.plan(request.model_dump())
        return {"status": "success", "plan": plan}
    except Exception as exc:
        logger.exception("Integration plan failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Failed to build integration plan.", "details": str(exc)},
        )


@router.get("/health", response_model=None, dependencies=[Depends(require_permissions(["integrations.view"]))])
async def integration_health():
    """Return connector health + audit summary (auth-guarded)."""
    try:
        return {"status": "success", "health": integration_manager.health()}
    except Exception as exc:
        logger.exception("Integration health failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Integration health check failed.", "details": str(exc)},
        )


@router.post("/execute", response_model=None, dependencies=[Depends(require_permissions(["integrations.execute"]))])
async def execute_connector(request: ExecuteRequest):
    """Execute a connector operation (auth-guarded)."""
    try:
        response = integration_manager.execute(request.connector, request.operation, request.params)
        return {"status": "success", "response": response.to_dict()}
    except Exception as exc:
        logger.exception("Connector execution failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"status": "error", "message": "Connector execution failed.", "details": str(exc)},
        )
