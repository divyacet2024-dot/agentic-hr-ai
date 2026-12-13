"""Public careers page API (no auth required)."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile, status

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import get_session_factory
from models.hiring_requirement import HiringRequirement
from services.candidate_requirement_service import CandidateRequirementService
from services.career_intake_service import CareerIntakeService, MAX_RESUME_BYTES
from sqlalchemy import select

router = APIRouter(prefix="/api/careers", tags=["Careers"])

# In-memory job store (file-based for demo; use DB in production)
_JOBS: List[Dict[str, Any]] = [
    {
        "job_id": "job-ai-engineer",
        "title": "AI Engineer",
        "slug": "ai-engineer",
        "description": "Build and deploy machine learning models and AI systems.",
        "location": "Bangalore",
        "work_mode": "Hybrid",
        "required_skills": ["Python", "Machine Learning", "TensorFlow", "NLP"],
        "minimum_cgpa": 7.0,
        "education": "B.Tech",
        "experience": "2 years",
        "headcount": 3,
        "status": "open",
    },
    {
        "job_id": "job-frontend-dev",
        "title": "Frontend Developer",
        "slug": "frontend-developer",
        "description": "Build responsive web applications with React and TypeScript.",
        "location": "Remote",
        "work_mode": "Remote",
        "required_skills": ["React", "TypeScript", "CSS", "JavaScript"],
        "minimum_cgpa": 6.5,
        "education": "B.Tech",
        "experience": "1 year",
        "headcount": 2,
        "status": "open",
    },
    {
        "job_id": "job-data-scientist",
        "title": "Data Scientist",
        "slug": "data-scientist",
        "description": "Analyze data and build predictive models.",
        "location": "Hyderabad",
        "work_mode": "Onsite",
        "required_skills": ["Python", "SQL", "Statistics", "Machine Learning"],
        "minimum_cgpa": 7.5,
        "education": "M.Tech",
        "experience": "3 years",
        "headcount": 1,
        "status": "open",
    },
]

@router.get("/jobs")
async def list_jobs():
    """List all open jobs (public)."""
    open_jobs = [j for j in _JOBS if j["status"] == "open"]
    return {"status": "success", "jobs": open_jobs, "total": len(open_jobs)}


@router.get("/jobs/{slug}")
async def get_job(slug: str):
    """Get a single job by slug (public)."""
    for job in _JOBS:
        if job["slug"] == slug:
            return {"status": "success", "job": job}
    raise HTTPException(status_code=404, detail="Job not found")


@router.post("/apply")
async def apply(
    background_tasks: BackgroundTasks,
    name: str = Form(...),
    email: str = Form(...),
    job_slug: str = Form(...),
    resume: UploadFile = File(...),
    consent: bool = Form(False),
):
    """Submit a job application (public, no auth)."""
    # Find job
    job = None
    for j in _JOBS:
        if j["slug"] == job_slug:
            job = j
            break
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if not consent:
        raise HTTPException(status_code=400, detail="AI screening consent is required")

    content = await resume.read(MAX_RESUME_BYTES + 1)
    try:
        factory = get_session_factory()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "persistence_not_configured"},
        ) from exc

    requirements = CandidateRequirementService(factory)
    with factory() as session:
        requirement = session.scalar(select(HiringRequirement).where(
            HiringRequirement.job_role == job["title"],
            HiringRequirement.location == job["location"],
            HiringRequirement.is_public.is_(True),
            HiringRequirement.status == "active",
        ))
    if requirement is None:
        experience_text = str(job.get("experience") or "")
        years = re.search(r"\d+(?:\.\d+)?", experience_text)
        try:
            requirement = requirements.create(
                {
                    "job_role": job["title"],
                    "job_description": job["description"],
                    "is_public": True,
                    "required_skills": job.get("required_skills", []),
                    "minimum_experience_years": float(years.group()) if years else None,
                    "location": job["location"],
                    "education": job.get("education"),
                    "minimum_cgpa": job.get("minimum_cgpa"),
                    "requested_count": job.get("headcount"),
                },
                created_by="public_careers_intake",
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc

    intake = CareerIntakeService(factory)
    try:
        application = intake.enqueue(
            filename=resume.filename or "",
            content_type=resume.content_type or "",
            content=content,
            source="careers_page",
            requirement_id=requirement.requirement_id,
            applicant_name=name,
            applicant_email=email,
            consent_for_ai=consent,
            public_application=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc

    if not application["duplicate"]:
        background_tasks.add_task(intake.process_application, application["application_id"])
    return {
        "status": "duplicate" if application["duplicate"] else "success",
        "message": (
            "You have already applied with this resume."
            if application["duplicate"]
            else "Application submitted successfully. You will be notified of the screening result."
        ),
        "application_id": application["application_id"],
    }


@router.get("/applications")
async def list_applications(job_slug: Optional[str] = None):
    """List applications (for HR dashboard)."""
    try:
        intake = CareerIntakeService(get_session_factory())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "persistence_not_configured"}) from exc
    requirement_id = None
    if job_slug:
        job = next((item for item in _JOBS if item["slug"] == job_slug), None)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        with get_session_factory()() as session:
            requirement = session.scalar(select(HiringRequirement).where(
                HiringRequirement.job_role == job["title"],
                HiringRequirement.location == job["location"],
                HiringRequirement.is_public.is_(True),
            ))
        requirement_id = requirement.requirement_id if requirement else None
        if requirement_id is None:
            return {"status": "success", "applications": [], "total": 0}
    applications = intake.list_applications(requirement_id)
    return {"status": "success", "applications": applications, "total": len(applications)}
