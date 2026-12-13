"""Protected APIs for saved requirements and persisted candidate-profile search."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field

from auth import auth_service, get_current_user, require_permissions
from auth.models import User
from auth.role_manager import role_manager
from database import get_session_factory
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_search_service import CandidateSearchService
from services.candidate_shortlist_repository import CandidateShortlistRepository
from services.candidate_shortlist_service import CandidateShortlistService
from services.candidate_recruitment_repository import CandidateRecruitmentRepository
from connectors.audit_logger import connector_audit_logger
from services.interview_service import InterviewServiceError, validate_report_recipients
from services.career_intake_service import CareerIntakeService, MAX_RESUME_BYTES
from services.career_mailbox_service import CareerMailboxService

router = APIRouter(prefix="/api/candidate-profiles", tags=["Candidate Profiles"])


class RequirementPayload(BaseModel):
    job_role: Optional[str] = None
    job_description: Optional[str] = None
    is_public: bool = False
    required_skills: Optional[list[str]] = None
    minimum_experience_years: Optional[float] = None
    location: Optional[str] = None
    education: Optional[str] = None
    minimum_cgpa: Optional[float] = None
    requested_count: Optional[int] = None
    hiring_manager_id: Optional[str] = None
    report_recipients: list[str] = Field(default_factory=list)
    interview_question_count: int = 6
    timezone: Optional[str] = None
    working_hours_start: str = "10:00"
    working_hours_end: str = "18:00"


class InterviewSettingsPayload(BaseModel):
    hiring_manager_id: Optional[str] = None
    report_recipients: list[str] = Field(default_factory=list)
    interview_question_count: int = 6
    timezone: Optional[str] = None
    working_hours_start: str = "10:00"
    working_hours_end: str = "18:00"
    is_public: Optional[bool] = None
    job_description: Optional[str] = None


class SearchPayload(BaseModel):
    requirement_id: Optional[str] = None
    requirement: Optional[RequirementPayload] = None


class ShortlistPayload(BaseModel):
    requirement_id: str
    candidate_profile_id: str
    decision_note: Optional[str] = None


RESUME_UPLOAD_FOLDER = Path(__file__).resolve().parent.parent / "resumes" / "uploads"


def get_services():
    try:
        session_factory = get_session_factory()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail={"code": "persistence_not_configured"}) from exc
    requirements = CandidateRequirementService(session_factory)
    profiles = CandidateProfileRepository(session_factory)
    shortlist_repository = CandidateShortlistRepository(session_factory)
    shortlist = CandidateShortlistService(requirements, profiles, shortlist_repository)
    recruitments = CandidateRecruitmentRepository(session_factory)
    return requirements, profiles, CandidateSearchService(profiles), shortlist_repository, shortlist, recruitments


def get_career_intake_service() -> CareerIntakeService:
    try:
        return CareerIntakeService(get_session_factory())
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "persistence_not_configured"},
        ) from exc


def _requirement_response(record) -> Dict[str, Any]:
    return {
        "requirement_id": record.requirement_id, "job_role": record.job_role,
        "job_description": record.job_description, "is_public": record.is_public,
        "required_skills": list(record.required_skills or []),
        "minimum_experience_years": record.minimum_experience_years, "location": record.location,
        "education": record.education, "minimum_cgpa": record.minimum_cgpa,
        "requested_count": record.requested_count, "status": record.status,
        "hiring_manager_id": record.hiring_manager_id,
        "report_recipients": list(record.report_recipients or []),
        "interview_question_count": record.interview_question_count,
        "timezone": record.timezone,
        "working_hours_start": record.working_hours_start,
        "working_hours_end": record.working_hours_end,
        "created_at": record.created_at, "updated_at": record.updated_at,
    }


@router.post("/requirements", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
async def create_requirement(payload: RequirementPayload, user: User = Depends(get_current_user)):
    requirements, _, _, _, _, _ = get_services()
    try:
        settings = payload.model_dump(exclude_unset=True)
        manager_id = settings.get("hiring_manager_id")
        if manager_id and not role_manager.has_permission(
            auth_service.get_user(manager_id).role if auth_service.get_user(manager_id) else "",
            "candidate_profiles.manage",
        ):
            raise InterviewServiceError("hiring_manager_must_be_authorized_hr")
        settings["report_recipients"] = validate_report_recipients(
            settings.get("report_recipients") or [],
            manager_id=manager_id,
            creator_id=user.user_id,
        )
        record = requirements.create(
            settings, created_by=user.user_id, created_by_email=user.email
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": str(exc)}) from exc
    return {"requirement": _requirement_response(record)}


@router.get(
    "/requirements",
    dependencies=[Depends(require_permissions(["candidate_profiles.view"]))],
)
async def list_requirements(user: User = Depends(get_current_user)):
    requirements, _, _, _, _, _ = get_services()
    owner_id = user.user_id if user.role == "recruiter" else None
    return {"requirements": [_requirement_response(item) for item in requirements.list_active(owner_id=owner_id)]}


@router.get(
    "/requirements/{requirement_id}",
    dependencies=[Depends(require_permissions(["candidate_profiles.view"]))],
)
async def get_requirement(requirement_id: str, user: User = Depends(get_current_user)):
    requirements, _, _, _, _, _ = get_services()
    owner_id = user.user_id if user.role == "recruiter" else None
    record = requirements.get(requirement_id, owner_id=owner_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    return {"requirement": _requirement_response(record)}


@router.put(
    "/requirements/{requirement_id}/interview-settings",
    dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))],
)
async def update_interview_settings(
    requirement_id: str,
    payload: InterviewSettingsPayload,
    user: User = Depends(get_current_user),
):
    requirements, _, _, _, _, _ = get_services()
    settings = payload.model_dump()
    manager_id = settings.get("hiring_manager_id")
    manager = auth_service.get_user(manager_id) if manager_id else None
    if manager_id and (
        manager is None or not manager.is_active or manager.role not in {"admin", "hr_manager"}
    ):
        raise HTTPException(status_code=422, detail={"code": "hiring_manager_must_be_authorized_hr"})
    try:
        settings["report_recipients"] = validate_report_recipients(
            settings.get("report_recipients") or [],
            manager_id=manager_id,
            creator_id=user.user_id,
        )
        record = requirements.update_interview_settings(requirement_id, settings)
    except ValueError as exc:
        code = str(exc)
        http_status = 404 if code == "requirement_not_found" else 422
        raise HTTPException(status_code=http_status, detail={"code": code}) from exc
    return {"requirement": _requirement_response(record)}


@router.post("/search", dependencies=[Depends(require_permissions(["candidate_profiles.view"]))])
async def search_candidates(payload: SearchPayload, user: User = Depends(get_current_user)):
    requirements, _, search, shortlist_repository, _, recruitment_repository = get_services()
    try:
        owner_id = user.user_id if user.role == "recruiter" else None
        if payload.requirement_id:
            record = requirements.get(payload.requirement_id, owner_id=owner_id)
            if record is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "requirement_not_found"})
            requirement = requirements.normalize_record(record)
        elif payload.requirement is not None:
            requirement = requirements.validate(payload.requirement.model_dump())
        else:
            raise ValueError("requirement is required")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "invalid_requirement"}) from exc
    result = search.search(requirement)
    shortlisted_ids = shortlist_repository.shortlisted_profile_ids(payload.requirement_id) if payload.requirement_id else set()
    for candidate in result["ranked_candidates"]:
        candidate["shortlisted"] = candidate["candidate_id"] in shortlisted_ids
    if payload.requirement_id:
        statuses = recruitment_repository.status_by_profile_ids(
            payload.requirement_id, [candidate["candidate_id"] for candidate in result["ranked_candidates"]]
        )
        for candidate in result["ranked_candidates"]:
            candidate["recruitment_status"] = statuses.get(candidate["candidate_id"])
    return result


@router.post("/shortlists", dependencies=[Depends(require_permissions(["candidate_profiles.shortlist"]))])
async def add_shortlist(payload: ShortlistPayload, user: User = Depends(get_current_user)):
    requirements, _, _, _, shortlist, _ = get_services()
    owner_id = user.user_id if user.role == "recruiter" else None
    if requirements.get(payload.requirement_id, owner_id=owner_id) is None:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    try:
        entry = shortlist.add(payload.requirement_id, payload.candidate_profile_id,
                              created_by=user.user_id, decision_note=payload.decision_note)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "invalid_shortlist_request"}) from exc
    return {"shortlist": entry}


@router.delete("/shortlists/{requirement_id}/{candidate_profile_id}", dependencies=[Depends(require_permissions(["candidate_profiles.shortlist"]))])
async def remove_shortlist(requirement_id: str, candidate_profile_id: str, user: User = Depends(get_current_user)):
    requirements, _, _, _, shortlist, _ = get_services()
    owner_id = user.user_id if user.role == "recruiter" else None
    if requirements.get(requirement_id, owner_id=owner_id) is None:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    try:
        entry = shortlist.remove(requirement_id, candidate_profile_id, actor_id=user.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "invalid_shortlist_request"}) from exc
    return {"shortlist": entry}


@router.get("/requirements/{requirement_id}/shortlist", dependencies=[Depends(require_permissions(["candidate_profiles.shortlist"]))])
async def get_shortlist(requirement_id: str, user: User = Depends(get_current_user)):
    requirements, _, _, _, shortlist, _ = get_services()
    owner_id = user.user_id if user.role == "recruiter" else None
    if requirements.get(requirement_id, owner_id=owner_id) is None:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    try:
        return {"requirement_id": requirement_id, "shortlist": shortlist.get_by_requirement(requirement_id)}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "requirement_not_found"}) from exc


@router.post("/import-existing-resumes", dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))])
async def import_existing_resumes(
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
):
    """Persist profiles from the already-approved resume upload directory only."""
    try:
        intake = get_career_intake_service()
        paths = intake.parser_service._iter_resume_files(RESUME_UPLOAD_FOLDER)
    except (OSError, NotADirectoryError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "resume_folder_unavailable"},
        ) from exc
    processed = duplicates = failed = queued = 0
    for path in paths:
        try:
            result = intake.enqueue(
                filename=path.name,
                content_type={
                    ".pdf": "application/pdf",
                    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                }.get(path.suffix.lower(), ""),
                content=path.read_bytes(),
                source="hr_bulk_upload",
                created_by=user.user_id,
            )
        except (OSError, ValueError):
            failed += 1
            continue
        processed += 1
        if result["duplicate"]:
            duplicates += 1
        else:
            queued += 1
            background_tasks.add_task(intake.process_application, result["application_id"])
    connector_audit_logger.log_candidate_profile_import(
        actor_id=user.user_id, source="hr_bulk_upload", total_files=len(paths),
        processed=processed, created=queued, updated=0,
        duplicates=duplicates, failed=failed,
        outcome="success" if failed == 0 else "partial",
        error_code="resume_intake_failed" if failed else None,
    )
    return {
        "total_files": len(paths), "processed": processed,
        "created": queued, "updated": 0, "duplicates": duplicates,
        "failed": failed,
    }


@router.post(
    "/bulk-upload",
    dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))],
    status_code=status.HTTP_202_ACCEPTED,
)
async def bulk_upload_resumes(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    requirement_id: Optional[str] = Form(default=None),
    user: User = Depends(get_current_user),
):
    if not files or len(files) > 50:
        raise HTTPException(status_code=422, detail={"code": "resume_batch_size_invalid"})
    intake = get_career_intake_service()
    queued = []
    for file in files:
        content = await file.read(MAX_RESUME_BYTES + 1)
        try:
            result = intake.enqueue(
                filename=file.filename or "",
                content_type=file.content_type or "",
                content=content,
                source="hr_bulk_upload",
                requirement_id=requirement_id,
                created_by=user.user_id,
            )
        except ValueError as exc:
            queued.append({"filename": file.filename, "status": "failed", "error_code": str(exc)})
            continue
        queued.append({"filename": file.filename, **result})
        if not result["duplicate"]:
            background_tasks.add_task(intake.process_application, result["application_id"])
    return {
        "total_uploaded": len(files),
        "queued": sum(1 for item in queued if item.get("status") == "queued"),
        "duplicates": sum(1 for item in queued if item.get("duplicate")),
        "failed": sum(1 for item in queued if item.get("status") == "failed"),
        "applications": queued,
    }


@router.get(
    "/applications",
    dependencies=[Depends(require_permissions(["candidate_profiles.view"]))],
)
async def list_applications(requirement_id: Optional[str] = Query(default=None)):
    return {"applications": get_career_intake_service().list_applications(requirement_id)}


@router.post(
    "/careers-mailbox/poll",
    dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))],
)
async def poll_careers_mailbox():
    intake = get_career_intake_service()
    try:
        return await asyncio.to_thread(CareerMailboxService(intake).poll)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "careers_mailbox_not_configured"},
        ) from exc


@router.post(
    "/requirements/{requirement_id}/screen",
    dependencies=[Depends(require_permissions(["candidate_profiles.view"]))],
)
async def screen_requirement_applicants(requirement_id: str):
    try:
        return get_career_intake_service().screen_requirement(requirement_id)
    except ValueError as exc:
        code = str(exc)
        http_status = 404 if code == "requirement_not_found" else 422
        raise HTTPException(status_code=http_status, detail={"code": code}) from exc


@router.get("/{candidate_id}", dependencies=[Depends(require_permissions(["candidate_profiles.view"]))])
async def get_candidate(candidate_id: str, user: User = Depends(get_current_user)):
    _, profiles, _, _, _, _ = get_services()
    profile = profiles.get(candidate_id)
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "candidate_not_found"})
    return {
        "candidate": {
            "candidate_id": profile.profile_id, "name": profile.name, "email": profile.email,
            "phone": profile.phone, "skills": list(profile.skills or []),
            "education": list(profile.education or []), "projects": list(profile.projects or []),
            "experience": list(profile.experience or []), "cgpa": profile.cgpa,
            "location": profile.location, "source": profile.source,
            "extraction_status": profile.extraction_status, "profile_status": profile.profile_status,
        }
    }
