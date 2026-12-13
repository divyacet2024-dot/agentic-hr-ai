"""HR-controlled, persistent recruitment pipeline APIs."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from services.candidate_profile_repository import CandidateProfileRepository
from services.candidate_recruitment_repository import CandidateRecruitmentRepository
from services.candidate_recruitment_service import CandidateRecruitmentService
from services.candidate_requirement_service import CandidateRequirementService
from services.candidate_shortlist_repository import CandidateShortlistRepository

router = APIRouter(prefix="/api/candidate-recruitment", tags=["Candidate Recruitment"])

class AddPayload(BaseModel):
    requirement_id: str
    candidate_profile_id: str

class SchedulePayload(BaseModel):
    scheduled_at: datetime

class NotesPayload(BaseModel):
    interview_notes: Optional[str] = None

class DecisionPayload(BaseModel):
    decision_note: Optional[str] = None


def _visible_requirement(service: CandidateRecruitmentService, requirement_id: str, user: User):
    requirement = service.requirements.get(requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    if user.role == "recruiter" and user.user_id not in {requirement.created_by, requirement.hiring_manager_id}:
        raise HTTPException(status_code=404, detail={"code": "requirement_not_found"})
    return requirement

def get_recruitment_service() -> CandidateRecruitmentService:
    try: factory = get_session_factory()
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail={"code": "persistence_not_configured"}) from exc
    return CandidateRecruitmentService(CandidateRequirementService(factory), CandidateProfileRepository(factory),
        CandidateShortlistRepository(factory), CandidateRecruitmentRepository(factory))

def _error(exc: ValueError) -> HTTPException:
    code = str(exc)
    status_code = status.HTTP_404_NOT_FOUND if code in {"recruitment_not_found", "requirement_not_found", "candidate_profile_not_found"} else status.HTTP_422_UNPROCESSABLE_ENTITY
    return HTTPException(status_code=status_code, detail={"code": code})

@router.post("", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def add_candidate(payload: AddPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        _visible_requirement(service, payload.requirement_id, user)
        return {"recruitment": service.add(payload.requirement_id, payload.candidate_profile_id, actor_id=user.user_id)}
    except ValueError as exc: raise _error(exc) from exc

@router.get("/requirements/{requirement_id}", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def get_pipeline(requirement_id: str, pipeline_status: Optional[str] = Query(default=None, alias="status"),
                       user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        _visible_requirement(service, requirement_id, user)
        return {"requirement_id": requirement_id, "candidates": service.get_by_requirement(requirement_id, pipeline_status)}
    except ValueError as exc: raise _error(exc) from exc

@router.get("/{recruitment_id}", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def get_recruitment(recruitment_id: str, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": recruitment}
    except ValueError as exc: raise _error(exc) from exc

async def _transition(recruitment_id: str, target: str, user: User, service: CandidateRecruitmentService, **kwargs):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.transition(recruitment_id, target, actor_id=user.user_id, **kwargs)}
    except ValueError as exc:
        raise _error(exc) from exc

@router.post("/{recruitment_id}/waiting-list", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def waiting_list(recruitment_id: str, payload: DecisionPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.move_to_waiting_list(recruitment_id, actor_id=user.user_id, decision_note=payload.decision_note)}
    except ValueError as exc:
        raise _error(exc) from exc

@router.post("/{recruitment_id}/restore-shortlist", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def restore_shortlist(recruitment_id: str, payload: DecisionPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.restore_from_waiting_list(recruitment_id, actor_id=user.user_id, decision_note=payload.decision_note)}
    except ValueError as exc:
        raise _error(exc) from exc

@router.post("/{recruitment_id}/interview-pending", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def interview_pending(recruitment_id: str, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.move_to_interview_pending(recruitment_id, actor_id=user.user_id)}
    except ValueError as exc: raise _error(exc) from exc

@router.post("/{recruitment_id}/schedule", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def schedule(recruitment_id: str, payload: SchedulePayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.schedule_interview(recruitment_id, payload.scheduled_at, actor_id=user.user_id)}
    except ValueError as exc: raise _error(exc) from exc

@router.post("/{recruitment_id}/complete", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def complete(recruitment_id: str, payload: NotesPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.complete_interview(recruitment_id, actor_id=user.user_id, interview_notes=payload.interview_notes)}
    except ValueError as exc: raise _error(exc) from exc

@router.post("/{recruitment_id}/select", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def select_candidate(recruitment_id: str, payload: DecisionPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.select(recruitment_id, actor_id=user.user_id, decision_note=payload.decision_note)}
    except ValueError as exc: raise _error(exc) from exc

@router.post("/{recruitment_id}/reject", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def reject_candidate(recruitment_id: str, payload: DecisionPayload, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.reject(recruitment_id, actor_id=user.user_id, decision_note=payload.decision_note)}
    except ValueError as exc: raise _error(exc) from exc

@router.post("/{recruitment_id}/withdraw", dependencies=[Depends(require_permissions(["candidate_profiles.recruitment"]))])
async def withdraw_candidate(recruitment_id: str, user: User = Depends(get_current_user), service: CandidateRecruitmentService = Depends(get_recruitment_service)):
    try:
        recruitment = service.get(recruitment_id)
        _visible_requirement(service, recruitment["requirement_id"], user)
        return {"recruitment": service.withdraw(recruitment_id, actor_id=user.user_id)}
    except ValueError as exc: raise _error(exc) from exc
