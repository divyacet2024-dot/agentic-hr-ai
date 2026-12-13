from __future__ import annotations

import json
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from services.applicant_tracking_service import ApplicantTrackingService, IMPORT_SOURCES
from services.applicant_import_parser import MAX_BYTES, ImportValidationError

router = APIRouter(tags=["Applicant tracking"])


def _service() -> ApplicantTrackingService:
    try:
        return ApplicantTrackingService(get_session_factory())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc


class ConnectorToggle(BaseModel):
    enabled: bool


@router.get("/api/stats/applicants", dependencies=[Depends(require_permissions(["analytics.view"]))])
def applicant_stats(role: str | None = None, source: str | None = None,
                    from_date: date | None = Query(default=None, alias="from"), to: date | None = None):
    if from_date and to and from_date > to:
        raise HTTPException(status_code=422, detail={"code": "invalid_date_range"})
    try:
        return _service().stats(role=role, source=source, from_date=from_date, to_date=to)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc


@router.get("/api/applicants/connectors", dependencies=[Depends(require_permissions(["candidate_profiles.view"]))])
def connector_status():
    return {"connectors": _service().connector_status()}


@router.put("/api/applicants/connectors/{source_id}", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
def set_connector(source_id: str, payload: ConnectorToggle):
    try:
        return _service().set_connector_enabled(source_id, payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": str(exc)}) from exc


@router.post("/api/applicants/sync", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
def sync_applicants(user: User = Depends(get_current_user)):
    return {"results": _service().sync_enabled(actor_id=user.user_id)}


@router.post("/api/applicants/import", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
async def import_applicants(
    source: str = Form(...),
    file: UploadFile = File(...),
    mapping: str | None = Form(default=None),
    user: User = Depends(get_current_user),
):
    if source not in IMPORT_SOURCES:
        raise HTTPException(status_code=422, detail={"code": "unsupported_file_import_source"})
    content = await file.read(MAX_BYTES + 1)
    try:
        column_mapping: dict[str, str] = json.loads(mapping) if mapping else {}
        if not isinstance(column_mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in column_mapping.items()):
            raise ValueError("invalid_mapping")
        return _service().import_file(source=source, filename=file.filename or "", content_type=file.content_type or "",
                                      content=content, mapping=column_mapping, actor_id=user.user_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc
    except (ValueError, ImportValidationError) as exc:
        raise HTTPException(status_code=422, detail={"code": getattr(exc, "code", str(exc))}) from exc


