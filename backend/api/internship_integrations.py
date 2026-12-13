"""HR-protected status and synchronization endpoints for internship sources."""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from services.internship.internship_integration_orchestrator import InternshipIntegrationOrchestrator
from services.internship_applicant_repository import InternshipApplicantRepository

router = APIRouter(prefix="/api/internship-integrations", tags=["Internship Integrations"])


class SyncRequest(BaseModel):
    """Generic selection of registered sources and/or declared capabilities."""
    source_ids: Optional[List[str]] = Field(default=None, max_length=50)
    capabilities: Optional[List[str]] = Field(default=None, max_length=20)


def get_orchestrator() -> InternshipIntegrationOrchestrator:
    """Build lazily so source status works even without database configuration."""
    try:
        return InternshipIntegrationOrchestrator(
            persistence_repository=InternshipApplicantRepository(get_session_factory()), persistence_enabled=True,
        )
    except RuntimeError:
        return InternshipIntegrationOrchestrator()


@router.get("/sources", dependencies=[Depends(require_permissions(["internship_integrations.view"]))])
async def list_sources(user: User = Depends(get_current_user),
                       service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    return {"sources": [item.to_dict() for item in service.list_sources()]}


@router.get("/health", dependencies=[Depends(require_permissions(["internship_integrations.view"]))])
async def integration_health(user: User = Depends(get_current_user),
                             service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    return {"sources": service.health()}


@router.get("/sources/{source_id}", dependencies=[Depends(require_permissions(["internship_integrations.view"]))])
async def source_status(source_id: str, user: User = Depends(get_current_user),
                        service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    result = service.get_source_status(source_id)
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "unknown_source"})
    return {"source": result}


@router.post("/sync/{source}", dependencies=[Depends(require_permissions(["internship_integrations.sync"]))])
async def sync_source(source: str, user: User = Depends(get_current_user),
                      service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    return {"result": service.sync_applicants(source, actor_id=user.user_id).to_dict()}


@router.post("/sync-all", dependencies=[Depends(require_permissions(["internship_integrations.sync"]))])
async def sync_all(user: User = Depends(get_current_user),
                   service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    return {"results": [item.to_dict() for item in service.sync_all_configured_sources(actor_id=user.user_id)]}


@router.post("/sync", dependencies=[Depends(require_permissions(["internship_integrations.sync"]))])
async def sync_requested(request: SyncRequest, user: User = Depends(get_current_user),
                         service: InternshipIntegrationOrchestrator = Depends(get_orchestrator)):
    unknown = [source for source in request.source_ids or [] if service.get_source(source) is None]
    if unknown:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "unknown_source"})
    return service.sync_sources(
        source_ids=request.source_ids, capabilities=request.capabilities, actor_id=user.user_id,
    )
