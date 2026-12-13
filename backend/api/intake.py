"""Company webhook intake and owned API-key lifecycle."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, UploadFile, status
from starlette.datastructures import UploadFile as StarletteUploadFile

from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from models.hiring_requirement import HiringRequirement
from services.career_intake_service import CareerIntakeService, MAX_RESUME_BYTES
from services.workflow_service import WorkflowService

router = APIRouter(prefix="/api/intake", tags=["Candidate Intake"])


def _workflow() -> WorkflowService:
    try:
        return WorkflowService(get_session_factory())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc


@router.get("/api-keys", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
def list_api_keys(user: User = Depends(get_current_user)):
    return {"keys": _workflow().list_keys(user.user_id)}


@router.post("/api-keys", status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
def rotate_api_key(user: User = Depends(get_current_user)):
    # The secret is returned once. Subsequent reads expose only prefix and metadata.
    return {"key": _workflow().rotate_key(user.user_id)}


@router.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
async def receive_application(
    request: Request,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    if not x_api_key:
        raise HTTPException(status_code=401, detail={"code": "intake_api_key_required"})
    workflow = _workflow()
    owner_id = workflow.authenticate_key(x_api_key)
    if owner_id is None:
        raise HTTPException(status_code=401, detail={"code": "invalid_intake_api_key"})
    try:
        intake = CareerIntakeService(get_session_factory())
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            raw = await request.body()
            if len(raw) > 1024 * 1024:
                raise HTTPException(status_code=413, detail={"code": "webhook_payload_too_large"})
            try:
                payload = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise HTTPException(status_code=422, detail={"code": "invalid_json"}) from exc
            if not isinstance(payload, dict):
                raise HTTPException(status_code=422, detail={"code": "invalid_payload"})
            requirement_id = payload.get("requirement_id")
            source = str(payload.get("source") or "careers_page")
            try:
                source = CareerIntakeService._normalize_source(source)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
            if source == "other" and payload.get("source") == "demo":
                raise HTTPException(status_code=422, detail={"code": "invalid_application_source"})
            if requirement_id:
                _authorize_public_requirement(requirement_id, owner_id)
            application = intake.record_imported_applicant(
                source=source,
                source_reference=payload.get("source_reference"),
                applicant_id=payload.get("applicant_id"),
                applicant_name=payload.get("applicant_name") or payload.get("candidate_name"),
                applicant_email=payload.get("applicant_email") or payload.get("email"),
                job_role=payload.get("job_role"),
                requirement_id=requirement_id,
                status=str(payload.get("status") or "applied"),
                created_by=owner_id,
            )
            return {**application, "duplicate": application["duplicate"]}

        form = await request.form()
        file = form.get("file")
        if not isinstance(file, StarletteUploadFile):
            raise HTTPException(status_code=422, detail={"code": "resume_file_required"})
        requirement_id = str(form.get("requirement_id") or "") or None
        if not requirement_id:
            raise HTTPException(status_code=422, detail={"code": "requirement_id_required"})
        _authorize_public_requirement(requirement_id, owner_id)
        applicant_name = str(form.get("applicant_name") or "") or None
        applicant_email = str(form.get("applicant_email") or "") or None
        consent_for_ai = str(form.get("consent_for_ai") or "false").casefold() == "true"
        content = await file.read(MAX_RESUME_BYTES + 1)
        application = intake.enqueue(
            filename=file.filename or "", content_type=file.content_type or "",
            content=content, source="careers_page", source_reference=form.get("source_reference"),
            job_role=str(form.get("job_role") or "") or None, requirement_id=requirement_id,
            applicant_name=applicant_name, applicant_email=applicant_email,
            consent_for_ai=consent_for_ai, public_application=True, created_by=owner_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc

    if not application["duplicate"] and application.get("status") == "queued":
        background_tasks.add_task(intake.process_application, application["application_id"])
    return {
        "application_id": application["application_id"],
        "status": application["status"],
        "duplicate": application["duplicate"],
    }


def _authorize_public_requirement(requirement_id: str | None, owner_id: str) -> None:
    if not requirement_id:
        raise HTTPException(status_code=422, detail={"code": "requirement_id_required"})
    with get_session_factory()() as session:
        requirement = session.get(HiringRequirement, requirement_id)
        if requirement is None or requirement.status != "active" or not requirement.is_public:
            raise HTTPException(status_code=404, detail={"code": "public_job_not_found"})
        if owner_id not in {requirement.created_by, requirement.hiring_manager_id}:
            raise HTTPException(status_code=403, detail={"code": "intake_key_not_authorized_for_job"})
