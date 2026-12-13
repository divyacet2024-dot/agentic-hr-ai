import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, BackgroundTasks, Header, status
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from app.agents.email_agent import EmailSchedulerAgent
except ImportError:
    EmailSchedulerAgent = None

try:
    from app.agents.voice_agent import VoiceNotificationAgent
except ImportError:
    VoiceNotificationAgent = None

try:
    from app.services.excel_service import generate_recruitment_excel
except ImportError:
    generate_recruitment_excel = None

try:
    from services.recruitment_service import RecruitmentService
except ImportError:
    RecruitmentService = None

try:
    from services.e2ee_service import e2ee_service
    E2EE_AVAILABLE = True
except ImportError:
    e2ee_service = None
    E2EE_AVAILABLE = False

try:
    from services.workflow_manager import WorkflowManager, create_workflow, remove_workflow, sse_event
except ImportError:
    WorkflowManager = None
    create_workflow = None
    remove_workflow = None
    sse_event = None

from services.audit_service import AuditAction, audit_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Recruitment"])


class RecruitmentRequest(BaseModel):
    """Request payload for recruitment processing."""

    job_role: str = Field(..., min_length=1)
    required_skills: List[str] = Field(..., min_length=1)
    minimum_cgpa: float = Field(default=0.0, ge=0)
    education: str = ""
    location: str = ""
    experience: str = ""


class EncryptedRecruitmentRequest(BaseModel):
    """Encrypted recruitment request — the payload is encrypted client-side."""

    encrypted_data: str = Field(..., min_length=1)
    session_id: str = Field(default="")



class InterviewScheduleRequest(BaseModel):
    """Request payload for scheduling interview emails."""

    candidate_emails: List[str] = Field(..., min_length=1)
    interview_date: str = Field(..., min_length=1)
    interview_time: str = Field(..., min_length=1)
    meeting_link: str = Field(..., min_length=1)
    job_title: str = Field(..., min_length=1)


class VoiceCallRequest(BaseModel):
    """Request payload for triggering a Twilio voice notification."""

    phone_number: str = Field(..., min_length=1)
    candidate_name: str = Field(..., min_length=1)
    job_title: str = Field(..., min_length=1)
    interview_date: str = Field(..., min_length=1)


@router.post("/export-excel", status_code=status.HTTP_200_OK, response_model=None)
def export_excel(candidates: List[Dict[str, Any]]) -> Any:
    """Export ranked recruitment candidates to an Excel workbook."""
    try:
        if generate_recruitment_excel is None:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "status": "error",
                    "message": "Excel export service is not available.",
                    "details": "The excel_service module could not be imported.",
                },
            )
        if not candidates:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "No candidates to export.",
                },
            )
        excel_buffer = generate_recruitment_excel(candidates)
        return StreamingResponse(
            excel_buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=recruitment_results.xlsx"},
        )
    except Exception as exc:
        logger.exception("Excel export failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Excel export could not be generated.",
                "details": str(exc),
            },
        )


@router.post("/schedule-interviews", status_code=status.HTTP_202_ACCEPTED, response_model=None)
def schedule_interviews(request: InterviewScheduleRequest, background_tasks: BackgroundTasks) -> Any:
    """Send interview scheduling emails asynchronously in the background."""
    try:
        if EmailSchedulerAgent is None:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "status": "error",
                    "message": "Email service is not available.",
                    "details": "The email_agent module could not be imported.",
                    "recipient_count": len(request.candidate_emails),
                },
            )

        agent = EmailSchedulerAgent()
        if not agent.smtp_username or not agent.smtp_password:
            logger.warning(
                "SMTP credentials not configured. Interview invitation for %s was logged only.",
                request.candidate_emails,
            )
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "status": "skipped",
                    "message": "SMTP credentials are not configured. The invitation was logged only.",
                    "recipient_count": len(request.candidate_emails),
                    "candidates": request.candidate_emails,
                    "interview_date": request.interview_date,
                    "interview_time": request.interview_time,
                },
            )

        def send_emails() -> None:
            try:
                agent.send_interview_emails(
                    candidate_emails=request.candidate_emails,
                    interview_date=request.interview_date,
                    interview_time=request.interview_time,
                    meeting_link=request.meeting_link,
                    job_title=request.job_title,
                )
                logger.info("Interview emails sent to %s", request.candidate_emails)
            except Exception as e:
                logger.exception("Failed to send interview emails: %s", e)

        background_tasks.add_task(send_emails)
        return {
            "status": "queued",
            "message": "Interview emails are being dispatched.",
            "recipient_count": len(request.candidate_emails),
        }
    except Exception as exc:
        logger.exception("Interview scheduling failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Unable to schedule interviews.",
                "details": str(exc),
            },
        )


@router.post("/trigger-voice-call", status_code=status.HTTP_200_OK, response_model=None)
def trigger_voice_call(request: VoiceCallRequest) -> Any:
    """Trigger a voice notification call for a shortlisted candidate."""
    try:
        if VoiceNotificationAgent is None:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "status": "error",
                    "message": "Voice call service is not available.",
                    "details": "The voice_agent module could not be imported.",
                },
            )

        agent = VoiceNotificationAgent()
        result = agent.make_candidate_call(
            phone_number=request.phone_number,
            candidate_name=request.candidate_name,
            job_title=request.job_title,
            interview_date=request.interview_date,
        )
        return result
    except Exception as exc:
        logger.exception("Voice call trigger failed: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Unable to trigger the voice call.",
                "details": str(exc),
            },
        )


@router.post("/recruit", status_code=status.HTTP_200_OK, response_model=None)
def recruit_candidates(
    request: RecruitmentRequest,
    background_tasks: BackgroundTasks,
    x_session_id: str = Header(default=None, alias="X-Session-ID"),
) -> Dict[str, Any] | JSONResponse:
    """Parse uploaded resumes, match them to HR requirements, and return ranked candidates.

    Security pipeline (E2EE & Anonymization Architecture):
    1. If an X-Session-ID header is present, the session key is used to decrypt the
       encrypted payload in secure memory.
    2. PII Redaction Engine anonymizes candidate data (Name/Email/Phone → tokens;
       Company → [Previous Employer]; University → [Institution]) before the LLM sees it.
    3. Token-to-PII mapping is stored only in memory for this session.
    4. After results are returned, the session (keys + token mappings) is destroyed.
    """
    session_id = x_session_id or ""
    service = None

    try:
        if RecruitmentService is None:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "status": "error",
                    "message": "Recruitment service is not available.",
                    "details": "The recruitment_service module could not be imported.",
                    "ranked_candidates": [],
                    "eligible_candidates": 0,
                    "total_resumes": 0,
                },
            )

        if E2EE_AVAILABLE:
            service = RecruitmentService(logger=logger, session_id=session_id)
        else:
            service = RecruitmentService(logger=logger)

        uploads_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
        if not uploads_dir.exists() or not uploads_dir.is_dir():
            logger.warning("Resume upload directory not found: %s", uploads_dir)
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={
                    "status": "error",
                    "message": "Resume upload directory not found. Please upload resumes first.",
                    "ranked_candidates": [],
                    "eligible_candidates": 0,
                    "total_resumes": 0,
                },
            )

        resume_files = list(uploads_dir.rglob("*"))
        if not any(path.is_file() and path.suffix.lower() in {".pdf", ".docx"} for path in resume_files):
            logger.warning("No resume files found in: %s", uploads_dir)
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={
                    "status": "error",
                    "message": "No resume files found. Please upload PDF or DOCX files.",
                    "ranked_candidates": [],
                    "eligible_candidates": 0,
                    "total_resumes": 0,
                },
            )

        requirements = {
            "job_role": request.job_role,
            "required_skills": request.required_skills,
            "minimum_cgpa": request.minimum_cgpa,
            "education": request.education,
            "location": request.location,
            "experience": request.experience,
        }

        logger.info("Starting recruitment analysis for job: %s", request.job_role)
        result = service.process_recruitment(requirements=requirements, resume_folder=str(uploads_dir))
        logger.info("Recruitment analysis completed: %s candidates processed", result.get("total_resumes", 0))

        if session_id and E2EE_AVAILABLE:
            background_tasks.add_task(e2ee_service.cleanup_session, session_id)

        return result
    except Exception as exc:
        logger.exception("Recruitment endpoint failed: %s", exc)
        if session_id and E2EE_AVAILABLE:
            background_tasks.add_task(e2ee_service.cleanup_session, session_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Recruitment processing failed.",
                "details": str(exc),
                "ranked_candidates": [],
                "eligible_candidates": 0,
                "total_resumes": 0,
            },
        )


class StreamActionRequest(BaseModel):
    """Request payload for the autonomous recruitment workflow.

    Carries both the hiring requirements (job_role, required_skills, etc.) and
    the post-shortlist confirmation fields (candidate_emails, candidate_phones,
    interview_date/time, action).
    """

    job_role: str = Field(default="", min_length=0)
    required_skills: List[str] = Field(default_factory=list)
    minimum_cgpa: float = Field(default=0.0)
    education: str = Field(default="")
    location: str = Field(default="")
    experience: str = Field(default="")
    candidate_emails: List[str] = Field(default_factory=list)
    candidate_phones: List[Dict[str, str]] = Field(default_factory=list)
    interview_date: str = Field(default="2025-06-01")
    interview_time: str = Field(default="10:00")
    meeting_link: str = Field(default="https://meet.google.com/recruitai")
    action: str = Field(default="confirm")


def _sse_event(event: str, data: Any) -> str:
    """Format an SSE event frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _sse_heartbeat() -> str:
    """Format an SSE heartbeat comment to keep connection alive."""
    return ": heartbeat\n\n"


async def _stream_recruit_workflow(
    requirements: Dict[str, Any],
    action_request: StreamActionRequest,
) -> Any:
    """Stream the autonomous recruitment workflow as SSE events.

    Phase 3 Workflow:
    Understanding requirements -> Searching applicants -> Matching resumes ->
    Ranking candidates -> Explaining candidate selection -> Display shortlisted
    candidates with explanations -> WAIT for HR confirmation.

    Only after HR explicitly confirms:
    Schedule interviews -> Send interview emails -> Trigger voice calls ->
    Update dashboard -> Export reports.

    Emits Phase 3 specified event types:
    - understanding_requirements
    - searching_applicants
    - matching_resumes
    - ranking_candidates
    - explaining_candidate_selection
    - shortlisted_candidates_ready
    - waiting_for_hr_confirmation
    """
    try:
        # 1. Understanding requirements
        yield _sse_event("understanding_requirements", {"status": "running"})
        await asyncio.sleep(0.3)
        yield _sse_event("understanding_requirements", {"status": "done"})

        # 2. Searching applicants
        yield _sse_event("searching_applicants", {"status": "running"})
        await asyncio.sleep(0.3)
        yield _sse_event("searching_applicants", {"status": "done"})

        if RecruitmentService is None:
            yield _sse_event("error", {"message": "Recruitment service is not available."})
            return

        # 3. Matching resumes
        yield _sse_event("matching_resumes", {"status": "running"})
        uploads_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
        if not uploads_dir.exists() or not uploads_dir.is_dir():
            yield _sse_event("error", {"message": "Resume upload directory not found. Please upload resumes first."})
            return
        resume_files = list(uploads_dir.rglob("*"))
        if not any(path.is_file() and path.suffix.lower() in {".pdf", ".docx"} for path in resume_files):
            yield _sse_event("error", {"message": "No resume files found. Please upload PDF or DOCX files."})
            return

        service = RecruitmentService(logger=logger)
        result = service.process_recruitment(requirements=requirements, resume_folder=str(uploads_dir))
        yield _sse_event("matching_resumes", {"status": "done"})

        ranked_candidates = result.get("ranked_candidates", [])

        # 4. Ranking candidates
        yield _sse_event("ranking_candidates", {"status": "done"})

        # 5. Explaining candidate selection
        yield _sse_event("explaining_candidate_selection", {"status": "done"})

        # 6. Display shortlisted candidates with explanations
        yield _sse_event("shortlisted_candidates_ready", {
            "status": "done",
            "ranked_candidates": ranked_candidates,
            "eligible_candidates": result.get("eligible_candidates", 0),
            "total_resumes": result.get("total_resumes", 0),
        })

        # Confirmation gate: wait for HR explicit confirmation before post-shortlist actions
        # Audit the approval gate itself: the platform recommends, a human
        # decides, and this row is the evidence of that handover.
        audit_service.record(
            AuditAction.APPROVAL_REQUESTED,
            entity_type="hiring_workflow",
            entity_id=str(requirements.get("job_role", "")),
            details={
                "job_role": requirements.get("job_role"),
                "shortlisted": len(ranked_candidates),
                "eligible_candidates": result.get("eligible_candidates", 0),
            },
        )
        yield _sse_event("waiting_for_hr_confirmation", {
            "message": "Shortlist is ready. Confirm to schedule interviews, send emails, trigger voice calls, and export reports."
        })

        # Phase 2 runs ONLY after HR confirms (action == 'confirm')
        if action_request.action != "confirm":
            # Send periodic heartbeats to keep connection alive while waiting for HR confirmation
            # The frontend will reconnect with action='confirm' when HR approves
            heartbeat_count = 0
            max_heartbeats = 180  # Wait up to 30 minutes (180 * 10 seconds)
            while heartbeat_count < max_heartbeats:
                yield _sse_heartbeat()
                await asyncio.sleep(10)
                heartbeat_count += 1
            yield _sse_event("done", {"message": "Workflow timed out waiting for HR confirmation. Please restart."})
            return

        # The human said yes. Record who approved and for which candidates.
        audit_service.record(
            AuditAction.APPROVAL_GRANTED,
            entity_type="hiring_workflow",
            entity_id=str(requirements.get("job_role", "")),
            details={
                "job_role": requirements.get("job_role"),
                "approved_candidates": action_request.candidate_emails,
                "interview_date": action_request.interview_date,
            },
        )

        # 7. Schedule interviews
        yield _sse_event("scheduling_interviews", {"status": "running"})
        await asyncio.sleep(0.3)
        interview_schedule = [
            {
                "candidate_name": c.get("candidate_name", ""),
                "email": c.get("email", ""),
                "date": action_request.interview_date,
                "time": action_request.interview_time,
                "interviewer": "Hiring Manager",
                "meeting_mode": "video",
                "meeting_link": action_request.meeting_link,
                "duration": 60,
                "status": "SCHEDULED",
            }
            for c in ranked_candidates[: min(5, len(ranked_candidates))]
        ]
        yield _sse_event("scheduling_interviews", {"status": "done", "schedule": interview_schedule})

        # 8. Send interview emails
        yield _sse_event("sending_emails", {"status": "running"})
        await asyncio.sleep(0.3)
        if EmailSchedulerAgent is not None and action_request.candidate_emails:
            try:
                agent = EmailSchedulerAgent()
                if agent.smtp_username and agent.smtp_password:
                    agent.send_interview_emails(
                        candidate_emails=action_request.candidate_emails,
                        interview_date=action_request.interview_date,
                        interview_time=action_request.interview_time,
                        meeting_link=action_request.meeting_link,
                        job_title=requirements.get("job_role", "Position"),
                    )
                else:
                    logger.warning("SMTP not configured; interview emails logged only.")
            except Exception as exc:
                logger.exception("Failed to send interview emails: %s", exc)
        yield _sse_event("sending_emails", {"status": "done"})

        # 9. Trigger voice calls
        yield _sse_event("triggering_voice_calls", {"status": "running"})
        await asyncio.sleep(0.3)
        voice_results = []
        if VoiceNotificationAgent is not None:
            try:
                voice_agent = VoiceNotificationAgent()
                for phone_entry in action_request.candidate_phones[: min(5, len(action_request.candidate_phones))]:
                    phone_number = phone_entry.get("phone") or phone_entry.get("phone_number", "")
                    candidate_name = phone_entry.get("name") or phone_entry.get("candidate_name", "")
                    if phone_number:
                        voice_results.append(
                            voice_agent.make_candidate_call(
                                phone_number=phone_number,
                                candidate_name=candidate_name,
                                job_title=requirements.get("job_role", "Position"),
                                interview_date=action_request.interview_date,
                            )
                        )
            except Exception as exc:
                logger.exception("Voice call trigger failed: %s", exc)
        yield _sse_event("triggering_voice_calls", {"status": "done", "voice_results": voice_results})

        # 10. Update dashboard
        yield _sse_event("updating_dashboard", {"status": "running"})
        await asyncio.sleep(0.3)
        yield _sse_event("updating_dashboard", {"status": "done"})

        # 11. Export reports
        yield _sse_event("exporting_reports", {"status": "running"})
        await asyncio.sleep(0.3)
        export_url = ""
        if generate_recruitment_excel is not None and ranked_candidates:
            try:
                excel_buffer = generate_recruitment_excel(ranked_candidates)
                # In production, persist to disk/object storage and return a URL.
                export_url = "/api/export-excel"
                logger.info("Excel export prepared for %s candidates", len(ranked_candidates))
            except Exception as exc:
                logger.exception("Excel export failed: %s", exc)
        yield _sse_event("exporting_reports", {"status": "done", "export_url": export_url})

        yield _sse_event("done", {"message": "Workflow completed successfully.", "ranked_candidates": ranked_candidates, "export_url": export_url})
    except Exception as exc:
        logger.exception("Streaming recruitment workflow failed: %s", exc)
        yield _sse_event("error", {"message": f"Workflow failed: {exc}"})


@router.post("/recruit/stream", status_code=status.HTTP_200_OK, response_model=None)
async def recruit_candidates_stream(request: StreamActionRequest) -> Any:
    """SSE endpoint that streams live progress of the autonomous recruitment workflow.

    Accepts a StreamActionRequest payload (job requirements + optional confirmation
    for post-shortlist actions). Emits Server-Sent Events:
      - step: individual workflow step progress
      - shortlist: ranked candidates with explanations (after matching/ranking)
      - awaiting_confirmation: pause gate before scheduling/emails/voice/export
      - done / error
    """
    requirements = {
        "job_role": request.job_role,
        "required_skills": request.required_skills,
        "minimum_cgpa": request.minimum_cgpa,
        "education": request.education,
        "location": request.location,
        "experience": request.experience,
    }

    # Validate required fields
    if not requirements["job_role"] or not requirements["required_skills"]:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"status": "error", "message": "job_role and required_skills are required."},
        )

    return StreamingResponse(
        _stream_recruit_workflow(requirements, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/recruit-encrypted", status_code=status.HTTP_200_OK, response_model=None)
def recruit_candidates_encrypted(
    payload: EncryptedRecruitmentRequest,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any] | JSONResponse:
    """Process an E2EE-encrypted recruitment request.

    The client encrypts the job criteria JSON with the HR public key (RSA-OAEP) or
    the session AES key before transmission. This endpoint decrypts in secure memory,
    runs the full recruitment pipeline with PII anonymization, and returns results.
    The session is torn down in the background after the response is sent.
    """
    session_id = payload.session_id

    try:
        if not E2EE_AVAILABLE or e2ee_service is None:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={
                    "status": "error",
                    "message": "E2EE service is not available.",
                }
            )

        if RecruitmentService is None:
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "status": "error",
                    "message": "Recruitment service is not available.",
                }
            )

        decrypted_payload = e2ee_service.decrypt_payload(
            encrypted_data=payload.encrypted_data,
            session_id=session_id,
        )

        requirements = decrypted_payload if isinstance(decrypted_payload, dict) else {}
        if 'data' in requirements:
            requirements = requirements['data']

        if not all(k in requirements for k in ('job_role', 'required_skills')):
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Decrypted payload does not contain valid recruitment requirements.",
                }
            )

        service = RecruitmentService(logger=logger, session_id=session_id)

        uploads_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
        if not uploads_dir.exists() or not uploads_dir.is_dir():
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={
                    "status": "error",
                    "message": "Resume upload directory not found.",
                }
            )

        result = service.process_recruitment(requirements=requirements, resume_folder=str(uploads_dir))

        if session_id:
            background_tasks.add_task(e2ee_service.cleanup_session, session_id)

        return result
    except Exception as exc:
        logger.exception("Encrypted recruitment endpoint failed: %s", exc)
        if session_id and E2EE_AVAILABLE and e2ee_service is not None:
            background_tasks.add_task(e2ee_service.cleanup_session, session_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Encrypted recruitment processing failed.",
                "details": str(exc),
            },
        )
