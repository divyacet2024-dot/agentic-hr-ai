"""Dashboard aggregation endpoints."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth import get_current_user, require_roles
from database import get_session_factory
from models import CandidateProfile, HiringRequirement, Interview, ScheduledMeeting
from services.workflow_service import WorkflowService
from tenancy import get_current_tenant_id

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/pipeline/{job_id}")
async def pipeline_funnel(job_id: str, user=Depends(get_current_user)):
    """Pipeline funnel per job: Applied -> Screened -> Interviewed -> Shortlisted -> Scheduled -> Hired."""
    # Placeholder aggregation - in production, query DB
    stages = ["applied", "screened", "interviewed", "shortlisted", "scheduled", "hired"]
    counts = {s: 0 for s in stages}
    return {"job_id": job_id, "funnel": counts, "total": 0}


@router.get("/kpis")
async def kpis(user=Depends(get_current_user)):
    """KPIs: time-to-hire, drop-off by stage, source quality, interviews this week."""
    return {
        "time_to_hire_days": 0,
        "drop_off_by_stage": {},
        "source_quality": {},
        "interviews_this_week": 0,
    }


@router.get("/approvals")
async def pending_approvals(user=Depends(get_current_user)):
    """Pending HR approvals queue."""
    return {"approvals": [], "total": 0}


@router.get("/activity-feed")
async def activity_feed(user=Depends(get_current_user)):
    """Live agent activity feed."""
    owner_id = user.user_id if user.role == "recruiter" else None
    events = WorkflowService().list_activity(owner_id=owner_id, limit=30)
    return {"events": events, "total": len(events)}


@router.get("/calendar")
async def calendar_events(user=Depends(get_current_user)):
    """Scheduled interviews calendar."""
    tenant_id = getattr(user, "tenant_id", None) or get_current_tenant_id()
    with get_session_factory()() as session:
        rows = session.execute(
            select(ScheduledMeeting, Interview, CandidateProfile, HiringRequirement)
            .join(Interview, Interview.interview_id == ScheduledMeeting.interview_id)
            .join(CandidateProfile, CandidateProfile.profile_id == Interview.candidate_profile_id)
            .join(HiringRequirement, HiringRequirement.requirement_id == Interview.requirement_id)
            .where(
                ScheduledMeeting.status == "confirmed",
                ScheduledMeeting.tenant_id == tenant_id,
                Interview.tenant_id == tenant_id,
                CandidateProfile.tenant_id == tenant_id,
                HiringRequirement.tenant_id == tenant_id,
            )
        ).all()

    events = []
    for meeting, interview, candidate, requirement in rows:
        slot = meeting.confirmed_slot or {}
        scheduled_at = slot.get("starts_at")
        if not scheduled_at:
            proposed_slots = meeting.proposed_slots or []
            slot_index = meeting.confirmed_slot_index
            if slot_index is not None and slot_index < len(proposed_slots):
                scheduled_at = proposed_slots[slot_index].get("starts_at")
        events.append({
            "event_id": meeting.calendar_event_id or meeting.meeting_id,
            "meeting_id": meeting.meeting_id,
            "interview_id": interview.interview_id,
            "title": f"{requirement.job_role} interview - {candidate.name}",
            "candidate_name": candidate.name,
            "job_title": requirement.job_role,
            "status": meeting.status,
            "scheduled_at": scheduled_at or interview.scheduled_at.isoformat(),
            "url": interview.meeting_link,
        })
    return {"events": events, "total": len(events)}


@router.get("/export/excel")
async def export_excel(user=Depends(get_current_user)):
    """Export dashboard to Excel."""
    return {"status": "not_implemented", "message": "Excel export coming soon"}


@router.get("/export/pdf")
async def export_pdf(user=Depends(get_current_user)):
    """Export dashboard to PDF."""
    return {"status": "not_implemented", "message": "PDF export coming soon"}
