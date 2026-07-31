import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.email_agent import EmailSchedulerAgent
from app.agents.voice_agent import VoiceNotificationAgent
from app.services.excel_service import generate_recruitment_excel
from services.recruitment_service import RecruitmentService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Recruitment"])


class RecruitmentRequest(BaseModel):
    """Request payload for recruitment processing."""

    job_role: str = Field(..., min_length=1)
    required_skills: List[str] = Field(..., min_length=1)
    minimum_cgpa: float = Field(..., ge=0)
    education: str = Field(..., min_length=1)
    location: str = Field(..., min_length=1)
    experience: str = Field(..., min_length=1)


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


@router.post("/export-excel", status_code=status.HTTP_200_OK)
def export_excel(candidates: List[Dict[str, Any]]) -> StreamingResponse:
    """Export ranked recruitment candidates to an Excel workbook."""
    excel_buffer = generate_recruitment_excel(candidates)
    return StreamingResponse(
        excel_buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=recruitment_results.xlsx"},
    )


@router.post("/schedule-interviews", status_code=status.HTTP_202_ACCEPTED)
def schedule_interviews(request: InterviewScheduleRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    """Send interview scheduling emails asynchronously in the background."""
    try:
        agent = EmailSchedulerAgent()

        def send_emails() -> None:
            agent.send_interview_emails(
                candidate_emails=request.candidate_emails,
                interview_date=request.interview_date,
                interview_time=request.interview_time,
                meeting_link=request.meeting_link,
                job_title=request.job_title,
            )

        background_tasks.add_task(send_emails)
        return {
            "status": "queued",
            "message": "Interview emails are being dispatched.",
            "recipient_count": len(request.candidate_emails),
        }
    except Exception as exc:
        logger.exception("Interview scheduling failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to schedule interviews.",
        ) from exc


@router.post("/trigger-voice-call", status_code=status.HTTP_200_OK)
def trigger_voice_call(request: VoiceCallRequest) -> Dict[str, Any]:
    """Trigger a voice notification call for a shortlisted candidate."""
    try:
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
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to trigger the voice call.",
        ) from exc


@router.post("/recruit", status_code=status.HTTP_200_OK)
def recruit_candidates(request: RecruitmentRequest) -> Dict[str, Any]:
    """Parse uploaded resumes, match them to HR requirements, and return ranked candidates."""
    try:
        uploads_dir = Path(__file__).resolve().parent.parent / "resumes" / "uploads"
        if not uploads_dir.exists() or not uploads_dir.is_dir():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resume upload directory not found.",
            )

        requirements = {
            "job_role": request.job_role,
            "required_skills": request.required_skills,
            "minimum_cgpa": request.minimum_cgpa,
            "education": request.education,
            "location": request.location,
            "experience": request.experience,
        }

        service = RecruitmentService(logger=logger)
        result = service.process_recruitment(requirements=requirements, resume_folder=str(uploads_dir))

        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Recruitment endpoint failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Recruitment processing failed.",
        ) from exc
