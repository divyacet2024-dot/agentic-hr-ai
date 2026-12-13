from __future__ import annotations

import asyncio
import hashlib
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.parser_agent import ResumeParserAgent
from api import dashboard
from database import Base
from models import CandidateApplication, CandidateProfile, HiringRequirement, Interview
from scripts.seed_demo import (
    CANDIDATES,
    CREATED_BY,
    SOURCES,
    remove_demo_resumes,
    reset_demo_rows,
    upsert_demo_rows,
)
from services.career_intake_service import CareerIntakeService


@pytest.fixture
def demo_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def test_seed_demo_creates_one_hundred_complete_resumes_and_is_idempotent(
    demo_session: Session,
    tmp_path: Path,
) -> None:
    resume_directory = tmp_path / "demo-resumes"

    summary = upsert_demo_rows(demo_session, resume_directory)
    demo_session.commit()

    assert summary["candidates"] == 100
    assert summary["resumes"] == 100
    applications = list(
        demo_session.scalars(
            select(CandidateApplication).where(CandidateApplication.created_by == CREATED_BY)
        )
    )
    profiles = list(demo_session.scalars(select(CandidateProfile)))
    assert len(applications) == 100
    assert len(profiles) == 100
    assert {application.source for application in applications} == set(SOURCES)
    assert all(application.is_demo for application in applications)

    interviews = list(demo_session.scalars(select(Interview)))
    assert len(interviews) == 5
    for interview in interviews:
        report = interview.report_json
        assert report["summary"]
        assert report["recommendation"]
        assert report["recommendation_status"] == "pending_human_review"
        assert report["human_review_required"] is True
        assert report["scores"]
        assert all(
            score["score"] >= 0 and score["evidence_quote"]
            for score in report["scores"].values()
        )
        assert report["inconsistencies"]

    profiles_by_id = {profile.profile_id: profile for profile in profiles}
    for application in applications:
        profile = profiles_by_id[application.candidate_profile_id]
        assert profile.name and profile.email and profile.phone
        assert profile.skills and profile.education and profile.projects and profile.experience
        resume_path = Path(application.resume_path)
        assert resume_path.is_file()
        assert application.resume_sha256 == hashlib.sha256(resume_path.read_bytes()).hexdigest()

        parsed = ResumeParserAgent(str(resume_path)).parse_resume()
        assert parsed["name"] == application.applicant_name
        assert parsed["email"] == application.applicant_email
        assert parsed["phone"]
        assert parsed["skills"]
        assert parsed["education"]
        assert parsed["projects"]
        assert parsed["experience"]

    factory = sessionmaker(bind=demo_session.get_bind(), expire_on_commit=False)
    intake = CareerIntakeService(factory, storage_dir=tmp_path / "intake")
    requirements = list(demo_session.scalars(select(HiringRequirement)))
    assert len(requirements) == 3
    for requirement in requirements:
        screened = intake.screen_requirement(requirement.requirement_id)
        assert screened["ranked_candidates"], requirement.job_role

    hashes_before_repeat = {
        application.resume_sha256 for application in applications
    }
    assert upsert_demo_rows(demo_session, resume_directory) == summary
    demo_session.commit()
    assert demo_session.scalar(select(func.count()).select_from(CandidateApplication)) == 100
    assert {
        application.resume_sha256
        for application in demo_session.scalars(select(CandidateApplication))
    } == hashes_before_repeat

    reset_demo_rows(demo_session)
    demo_session.commit()
    remove_demo_resumes(resume_directory)
    assert demo_session.scalar(select(func.count()).select_from(CandidateApplication)) == 0
    assert not list(resume_directory.glob("demo_candidate_*.pdf"))

    assert upsert_demo_rows(demo_session, resume_directory)["resumes"] == len(CANDIDATES)


def test_seeded_meetings_appear_in_dashboard_calendar(
    demo_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upsert_demo_rows(demo_session, tmp_path / "demo-resumes")
    demo_session.commit()
    factory = sessionmaker(bind=demo_session.get_bind(), expire_on_commit=False)
    monkeypatch.setattr(dashboard, "get_session_factory", lambda: factory)

    result = asyncio.run(dashboard.calendar_events(user=None))

    assert result["total"] == 2
    assert len(result["events"]) == 2
    assert all(event["status"] == "confirmed" for event in result["events"])
    assert all(event["scheduled_at"] and event["url"] for event in result["events"])


def test_seeded_interview_list_includes_candidate_job_and_evaluation(
    demo_session: Session,
    tmp_path: Path,
) -> None:
    from services.interview_service import InterviewService

    upsert_demo_rows(demo_session, tmp_path / "demo-resumes")
    demo_session.commit()
    service = InterviewService(sessionmaker(bind=demo_session.get_bind(), expire_on_commit=False))
    interviews = []
    for requirement in demo_session.scalars(select(HiringRequirement)):
        interviews.extend(service.list_for_requirement(requirement.requirement_id))

    assert len(interviews) == 5
    for interview in interviews:
        assert interview["candidate_name"]
        assert interview["job_title"]
        assert interview["report"]["scores"]
        assert interview["report"]["inconsistencies"]
