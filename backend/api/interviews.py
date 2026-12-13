"""HR interview management and token-protected candidate screening endpoints."""
from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

from auth import auth_service, get_current_user, require_roles
from auth.models import User
from database import get_session_factory
from services.calendar_provider import CalendarProviderError, GoogleCalendarProvider
from services.hr_assistant_service import GeminiChatClient, LLMUnavailableError, OpenAIChatClient
from services.interview_service import (
    InterviewAIError,
    InterviewService,
    InterviewServiceError,
)

router = APIRouter(prefix="/api/interviews", tags=["Interviews"])
HR_ROLES = ["admin", "hr_manager"]


class CreateInterviewPayload(BaseModel):
    requirement_id: str = Field(min_length=1, max_length=36)
    candidate_profile_id: str = Field(min_length=1, max_length=36)
    scheduled_at: datetime
    question_count: int | None = Field(default=None, ge=3, le=12)


class QuestionsPayload(BaseModel):
    questions: list[dict[str, Any]]


class ConsentPayload(BaseModel):
    accepted: bool


class AnswerPayload(BaseModel):
    question_id: str = Field(min_length=1, max_length=80)
    answer: str = Field(default="", max_length=5000)
    timed_out: bool = False


class EvaluationDecisionPayload(BaseModel):
    decision: Literal["approve", "reject", "another_round"]
    note: str | None = Field(default=None, max_length=2000)


def _service() -> InterviewService:
    try:
        factory = get_session_factory()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "persistence_not_configured"},
        ) from exc
    llm = None
    try:
        if os.getenv("OPENAI_API_KEY", "").strip():
            llm = OpenAIChatClient()
        elif os.getenv("GEMINI_API_KEY", "").strip():
            llm = GeminiChatClient()
    except LLMUnavailableError:
        pass
    return InterviewService(factory, llm=llm)


def _raise_service_error(exc: Exception) -> None:
    code = str(exc)
    if code in {"interview_not_found", "requirement_not_found", "candidate_profile_not_found"}:
        status_code = status.HTTP_404_NOT_FOUND
    elif code == "interview_link_expired":
        status_code = status.HTTP_410_GONE
    elif code in {
        "interview_not_awaiting_approval", "questions_are_locked", "consent_is_no_longer_pending",
        "interview_not_available", "interview_not_in_progress", "question_out_of_sequence",
        "candidate_consent_required", "question_time_expired", "question_time_not_expired",
        "report_not_available",
        "evaluation_not_ready", "evaluation_already_decided",
    }:
        status_code = status.HTTP_409_CONFLICT
    else:
        status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    raise HTTPException(status_code=status_code, detail={"code": code}) from exc


@router.post(
    "",
    dependencies=[Depends(require_roles(HR_ROLES))],
    status_code=status.HTTP_201_CREATED,
)
def create_interview(
    payload: CreateInterviewPayload,
    user: User = Depends(get_current_user),
    service: InterviewService = Depends(_service),
):
    try:
        return service.create_draft(
            requirement_id=payload.requirement_id,
            candidate_profile_id=payload.candidate_profile_id,
            scheduled_at=payload.scheduled_at,
            question_count=payload.question_count,
            actor=user,
        )
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.get(
    "/requirements/{requirement_id}",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def list_requirement_interviews(
    requirement_id: str,
    service: InterviewService = Depends(_service),
):
    try:
        return {"interviews": service.list_for_requirement(requirement_id)}
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.get(
    "/{interview_id}",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def get_interview(
    interview_id: str,
    service: InterviewService = Depends(_service),
):
    try:
        return service.get_hr_interview(interview_id)
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.get(
    "/{interview_id}/report.pdf",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def download_interview_report(
    interview_id: str,
    service: InterviewService = Depends(_service),
):
    try:
        pdf, report_id = service.get_report_pdf(interview_id)
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="interview-{report_id}.pdf"'},
        )
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.put(
    "/{interview_id}/questions",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def update_interview_questions(
    interview_id: str,
    payload: QuestionsPayload,
    user: User = Depends(get_current_user),
    service: InterviewService = Depends(_service),
):
    try:
        return service.update_questions(interview_id, payload.questions, user)
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.post(
    "/{interview_id}/approve",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def approve_interview(
    interview_id: str,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    service: InterviewService = Depends(_service),
):
    try:
        interview, message_id = service.approve(interview_id, user)
    except (InterviewServiceError, CalendarProviderError, RuntimeError) as exc:
        _raise_service_error(exc)
    background_tasks.add_task(service.deliver_message, message_id)
    return {"interview": interview, "consent_email": "queued"}


@router.post(
    "/{interview_id}/evaluation-decision",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def decide_evaluation(
    interview_id: str,
    payload: EvaluationDecisionPayload,
    user: User = Depends(get_current_user),
    service: InterviewService = Depends(_service),
):
    try:
        return service.approve_evaluation(interview_id, payload.decision, user, payload.note)
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.get("/public/{token}")
def get_candidate_interview(
    token: str,
    service: InterviewService = Depends(_service),
):
    try:
        return service.public_state(token)
    except InterviewServiceError as exc:
        _raise_service_error(exc)


@router.post("/public/{token}/consent")
def record_candidate_consent(
    token: str,
    payload: ConsentPayload,
    background_tasks: BackgroundTasks,
    service: InterviewService = Depends(_service),
):
    try:
        state, message_id = service.record_consent(token, payload.accepted)
    except InterviewServiceError as exc:
        _raise_service_error(exc)
    if message_id:
        background_tasks.add_task(service.deliver_message, message_id)
    return state


@router.post("/public/{token}/start")
def start_candidate_interview(
    token: str,
    service: InterviewService = Depends(_service),
):
    try:
        return service.start_public_interview(token)
    except InterviewServiceError as exc:
        _raise_service_error(exc)
    except InterviewAIError as exc:
        raise HTTPException(status_code=503, detail={"code": "interview_ai_unavailable"}) from exc


@router.post("/public/{token}/answer")
def submit_candidate_answer(
    token: str,
    payload: AnswerPayload,
    background_tasks: BackgroundTasks,
    service: InterviewService = Depends(_service),
):
    try:
        state, message_ids = service.submit_answer(
            token, payload.question_id, payload.answer, timed_out=payload.timed_out
        )
    except InterviewAIError as exc:
        raise HTTPException(status_code=503, detail={"code": "interview_ai_unavailable"}) from exc
    except InterviewServiceError as exc:
        _raise_service_error(exc)
    for message_id in message_ids:
        background_tasks.add_task(service.deliver_message, message_id)
    return state


@router.get(
    "/calendar/google/authorization-url",
    dependencies=[Depends(require_roles(HR_ROLES))],
)
def google_calendar_authorization_url(
    user: User = Depends(get_current_user),
    service: InterviewService = Depends(_service),
):
    try:
        return {"url": GoogleCalendarProvider.authorization_url(user.user_id, service.session_factory)}
    except CalendarProviderError as exc:
        raise HTTPException(status_code=503, detail={"code": "google_calendar_not_configured"}) from exc


@router.get("/calendar/google/callback")
def google_calendar_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    service: InterviewService = Depends(_service),
):
    if error or not code or not state:
        raise HTTPException(status_code=400, detail={"code": "google_calendar_authorization_failed"})
    try:
        GoogleCalendarProvider.complete_authorization(code, state, service.session_factory)
    except CalendarProviderError as exc:
        raise HTTPException(status_code=400, detail={"code": "google_calendar_authorization_failed"}) from exc
    frontend = os.getenv("FRONTEND_BASE_URL", "http://localhost:3001").rstrip("/")
    return RedirectResponse(f"{frontend}/candidates?calendar=connected")
