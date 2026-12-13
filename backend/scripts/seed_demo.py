"""Populate the configured SQLite database and local RAG index with demo records."""
from __future__ import annotations

import argparse
import hashlib
from html import escape
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import Base, get_engine, get_session_factory
from models import (
    CandidateApplication,
    CandidateProfile,
    CandidateRecruitment,
    CandidateShortlist,
    HiringRequirement,
    Interview,
    InterviewAuditLog,
    InterviewCalendarEvent,
    InterviewOutbox,
    ScheduledMeeting,
)
from rag.config import rag_config
from rag.knowledge_manager import knowledge_manager
from rag.models import IndexingStatus
from rag.rag_service import RAGService
from services.embedding_service import TfidfEmbeddingService

SEED_MARKER = "demo-seed-recruitai-v1"
CREATED_BY = SEED_MARKER
DEMO_POLICY_FILENAME = "demo_seed_hr_leave_policy.txt"
DEMO_POLICY_MARKER = "DEMO SEED DOCUMENT — NOT AN OFFICIAL COMPANY POLICY"
DEMO_RESUME_DIRECTORY = Path(__file__).resolve().parents[1] / "resumes" / "uploads" / "demo_seed_recruitai"
DEMO_RESUME_MARKER = "SYNTHETIC RECRUITAI DEMO RESUME"
ROLES = ("AI Engineer", "Python Developer", "HR Executive")
SOURCES = ("careers_page", "naukri", "linkedin", "aicte_internship", "email", "bulk_upload")
JOBS = (
    ("AI Engineer", "Build responsible ML features and retrieval workflows.", ["Python", "LLMs", "RAG"], "Bengaluru"),
    ("Python Developer", "Develop reliable Python APIs and data services.", ["Python", "FastAPI", "SQL"], "Remote"),
    ("HR Executive", "Support recruiting operations and employee programs.", ["Recruiting", "Communication", "HRIS"], "Remote"),
)
BASE_CANDIDATES = (
    ("Aarav Mehta", "AI Engineer", 91, "careers_page", ["Python", "RAG", "LLMs"]),
    ("Diya Nair", "Python Developer", 88, "naukri", ["Python", "FastAPI", "SQL"]),
    ("Kabir Shah", "HR Executive", 86, "linkedin", ["Recruiting", "HRIS", "Communication"]),
    ("Mira Iyer", "AI Engineer", 84, "aicte_internship", ["Python", "NLP", "PyTorch"]),
    ("Arjun Rao", "Python Developer", 82, "email", ["Python", "Django", "PostgreSQL"]),
    ("Sara Khan", "HR Executive", 80, "bulk_upload", ["Recruiting", "Onboarding", "Excel"]),
    ("Neel Kapoor", "AI Engineer", 79, "careers_page", ["Python", "Embeddings", "NLP"]),
    ("Tara Bose", "Python Developer", 77, "naukri", ["Python", "Flask", "Redis"]),
    ("Ishaan Das", "HR Executive", 75, "linkedin", ["HRIS", "Employee Relations", "Excel"]),
    ("Anaya Menon", "AI Engineer", 73, "aicte_internship", ["Python", "Computer Vision", "ML"]),
    ("Rohan Joshi", "Python Developer", 72, "email", ["Python", "FastAPI", "Docker"]),
    ("Leela Varma", "HR Executive", 70, "bulk_upload", ["Recruiting", "Payroll", "Communication"]),
    ("Dev Malhotra", "AI Engineer", 68, "careers_page", ["Python", "LLMs", "Data Science"]),
    ("Ira Sen", "Python Developer", 66, "naukri", ["Python", "SQL", "AWS"]),
    ("Vivaan Pillai", "HR Executive", 64, "linkedin", ["Talent Acquisition", "HRIS", "Onboarding"]),
    ("Nisha Reddy", "AI Engineer", 62, "aicte_internship", ["Python", "ML", "Statistics"]),
    ("Aditya Bhat", "Python Developer", 60, "email", ["Python", "Django", "Testing"]),
    ("Zoya Ali", "HR Executive", 58, "bulk_upload", ["Recruiting", "Employee Relations", "HRIS"]),
    ("Reyansh Gupta", "AI Engineer", 56, "careers_page", ["Python", "RAG", "Vector Search"]),
    ("Myra Thomas", "Python Developer", 54, "naukri", ["Python", "FastAPI", "SQL"]),
)

SYNTHETIC_FIRST_NAMES = ("Amol", "Bhavya", "Chitra", "Dhruv", "Esha", "Farhan", "Garima", "Harish", "Ishita", "Jatin")
SYNTHETIC_LAST_NAMES = ("Desai", "Kulkarni", "Shetty", "Gill", "Bhatia", "Rangan", "Choudhary", "Fernandes", "Qureshi", "Soni")
ROLE_SKILLS = {
    "AI Engineer": (
        ["Python", "Machine Learning", "PyTorch", "RAG"],
        ["Python", "LLMs", "NLP", "SQL"],
        ["Python", "TensorFlow", "Data Science", "Docker"],
    ),
    "Python Developer": (
        ["Python", "FastAPI", "SQL", "Docker"],
        ["Python", "Django", "PostgreSQL", "Git"],
        ["Python", "Flask", "AWS", "Testing"],
    ),
    "HR Executive": (
        ["Recruiting", "HRIS", "Onboarding", "Excel"],
        ["Talent Acquisition", "Employee Relations", "Communication", "HRIS"],
        ["Recruiting", "Payroll", "Onboarding", "Excel"],
    ),
}


def build_candidates() -> tuple[tuple[str, str, int, str, list[str]], ...]:
    candidates = list(BASE_CANDIDATES)
    for index in range(len(candidates), 100):
        name_index = index - len(BASE_CANDIDATES)
        first_name = SYNTHETIC_FIRST_NAMES[name_index % len(SYNTHETIC_FIRST_NAMES)]
        last_name = SYNTHETIC_LAST_NAMES[(name_index // len(SYNTHETIC_FIRST_NAMES)) % len(SYNTHETIC_LAST_NAMES)]
        role = ROLES[index % len(ROLES)]
        skills = ROLE_SKILLS[role][(index // len(ROLES)) % len(ROLE_SKILLS[role])]
        score = 50 + ((index * 17) % 46)
        source = SOURCES[index % len(SOURCES)]
        candidates.append((f"{first_name} {last_name}", role, score, source, skills))
    return tuple(candidates)


CANDIDATES = build_candidates()


def stable_id(kind: str, key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"{SEED_MARKER}:{kind}:{key}"))


def ensure_demo_resume(
    index: int,
    candidate: tuple[str, str, int, str, list[str]],
    resume_directory: Path = DEMO_RESUME_DIRECTORY,
) -> tuple[Path, str]:
    name, role, score, source, skills = candidate
    resume_path = resume_directory / f"demo_candidate_{index + 1:03d}.pdf"
    resume_directory.mkdir(parents=True, exist_ok=True)

    if not resume_path.is_file():
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("DemoResumeTitle", parent=styles["Title"], textColor=colors.HexColor("#183153"))
        heading_style = ParagraphStyle("DemoResumeHeading", parent=styles["Heading2"], textColor=colors.HexColor("#183153"), spaceBefore=8)
        body_style = styles["BodyText"]
        experience_years = 1 + index % 8
        location = ("Bengaluru", "Hyderabad", "Remote", "Pune", "Chennai")[index % 5]
        email = f"candidate-{index + 1:03d}@example.test"
        phone = f"+1 (555) {index + 100:03d}-{index + 1000:04d}"
        education = "Bachelor of Science in Computer Science" if role != "HR Executive" else "Bachelor of Arts in Human Resources"
        employer = {
            "AI Engineer": "Illustrative AI Labs",
            "Python Developer": "Sample Systems",
            "HR Executive": "Demo People Operations",
        }[role]
        projects = (
            f"Demo project: delivered a {skills[0]} workflow for a fictional team.",
            f"Portfolio: documented measurable improvements using {skills[-1]}.",
        )
        content = [
            Paragraph(escape(name), title_style),
            Paragraph(escape(DEMO_RESUME_MARKER), body_style),
            Paragraph(escape(f"Email: {email} | Phone: {phone} | Location: {location}"), body_style),
            Paragraph("Professional Summary", heading_style),
            Paragraph(
                escape(f"Fictional demo applicant seeking a {role} role, with {experience_years} years of relevant experience and strengths in {', '.join(skills)}."),
                body_style,
            ),
            Paragraph("Work Experience", heading_style),
            Paragraph(escape(f"{role} | {employer} | {experience_years} years"), body_style),
            Paragraph(
                escape(f"Built and maintained demo projects using {', '.join(skills)}; collaborated with stakeholders and documented outcomes."),
                body_style,
            ),
            Paragraph("Projects", heading_style),
            Paragraph(escape(projects[0]), body_style),
            Paragraph(escape(projects[1]), body_style),
            Paragraph("Education", heading_style),
            Paragraph(escape(f"{education} | Demo Institute | CGPA: {7.0 + (index % 30) / 10:.1f}"), body_style),
            Paragraph("Skills", heading_style),
            Paragraph(escape(", ".join(skills)), body_style),
            Spacer(1, 0.15 * inch),
            Paragraph(escape(f"Application source: {source} | Illustrative match score: {score}"), styles["Italic"]),
            Paragraph(escape("Synthetic sample only. Not a real person or a verified employment record."), styles["Italic"]),
        ]
        SimpleDocTemplate(
            str(resume_path),
            pagesize=letter,
            rightMargin=0.7 * inch,
            leftMargin=0.7 * inch,
            topMargin=0.55 * inch,
            bottomMargin=0.55 * inch,
            title=f"Demo resume - {name}",
            author="RecruitAI demo seeder",
        ).build(content)
    else:
        with resume_path.open("rb") as resume_file:
            if resume_file.read(5) != b"%PDF-":
                raise RuntimeError(f"Existing demo resume is not a PDF: {resume_path}")

    digest = hashlib.sha256(resume_path.read_bytes()).hexdigest()
    return resume_path.resolve(), digest


def remove_demo_resumes(resume_directory: Path = DEMO_RESUME_DIRECTORY) -> None:
    for index in range(1, len(CANDIDATES) + 1):
        (resume_directory / f"demo_candidate_{index:03d}.pdf").unlink(missing_ok=True)


def upsert_demo_rows(session: Session, resume_directory: Path = DEMO_RESUME_DIRECTORY) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    requirements: dict[str, HiringRequirement] = {}
    for index, (role, description, skills, location) in enumerate(JOBS):
        requirement_id = stable_id("job", role)
        requirement = session.get(HiringRequirement, requirement_id)
        if requirement is None:
            requirement = HiringRequirement(requirement_id=requirement_id, created_by=CREATED_BY)
            session.add(requirement)
        requirement.job_role = role
        requirement.job_description = description
        requirement.is_public = True
        requirement.required_skills = skills
        requirement.minimum_experience_years = 1
        requirement.location = location
        requirement.education = "Bachelor"
        requirement.requested_count = (3, 4, 2)[index]
        requirement.created_by = CREATED_BY
        requirement.created_by_email = "demo-hr@example.test"
        requirement.hiring_manager_id = None
        requirement.report_recipients = []
        requirement.status = "active"
        requirement.normalized_requirement = {"demo_seed": SEED_MARKER, "job_role": role, "required_skills": skills}
        requirement.updated_at = now
        requirements[role] = requirement
    session.flush()

    profile_ids: dict[int, str] = {}
    application_ids: dict[int, str] = {}
    for index, (name, role, score, source, skills) in enumerate(CANDIDATES):
        key = f"candidate-{index + 1:02d}"
        resume_path, resume_sha256 = ensure_demo_resume(index, CANDIDATES[index], resume_directory)
        profile_id = stable_id("profile", key)
        profile = session.get(CandidateProfile, profile_id)
        if profile is None:
            profile = CandidateProfile(profile_id=profile_id, source=source)
            session.add(profile)
        email = f"candidate-{index + 1:03d}@example.test"
        profile.source = source
        profile.source_reference = f"{SEED_MARKER}:{key}"
        profile.applicant_id = f"{SEED_MARKER}-{key}"
        profile.name = name
        profile.email = email
        profile.normalized_email = email
        profile.phone = f"+1 (555) {index + 100:03d}-{index + 1000:04d}"
        profile.resume_sha256 = resume_sha256
        profile.skills = skills
        profile.education = [
            "Bachelor of Science in Computer Science"
            if role != "HR Executive"
            else "Bachelor of Arts in Human Resources"
        ]
        profile.projects = [f"Demo portfolio project for {role}"]
        years_experience = 1 + index % 8
        profile.experience = [f"{years_experience} year{'s' if years_experience != 1 else ''} relevant experience"]
        profile.cgpa = round(7.2 + (index % 25) / 10, 1)
        profile.location = ("Bengaluru", "Hyderabad", "Remote", "Pune", "Chennai")[index % 5]
        profile.raw_data = {"is_demo": True, "demo_seed": SEED_MARKER, "match_score": score}
        profile.extraction_status = "parsed"
        profile.profile_status = "active"

        requirement = requirements[role]
        application_id = stable_id("application", key)
        application = session.get(CandidateApplication, application_id)
        if application is None:
            application = CandidateApplication(application_id=application_id)
            session.add(application)
        application.requirement_id = requirement.requirement_id
        application.application_scope = requirement.requirement_id
        application.candidate_profile_id = profile_id
        application.applicant_name = name
        application.applicant_email = email
        application.normalized_email = email
        application.applicant_id = f"{SEED_MARKER}-{key}"
        application.resume_sha256 = resume_sha256
        application.resume_path = str(resume_path)
        application.source = source
        application.source_reference = f"{SEED_MARKER}:{key}"
        application.job_role = role
        application.is_demo = True
        application.created_by = CREATED_BY
        application.consent_for_ai = True
        application.status = "applied"
        application.match_score = float(score)
        application.match_details = {"demo_seed": SEED_MARKER, "skills": skills, "recommendation": "Demo match score"}
        application.error_code = None
        application.created_at = now - timedelta(days=19 - index)
        application.updated_at = now
        profile_ids[index] = profile_id
        application_ids[index] = application_id
    session.flush()

    shortlist_indices = set(range(6))
    waiting_indices = set(range(6, 10))
    for index, (_name, role, _score, _source, _skills) in enumerate(CANDIDATES):
        if index not in shortlist_indices | waiting_indices:
            continue
        requirement_id = requirements[role].requirement_id
        profile_id = profile_ids[index]
        recruitment = session.scalar(select(CandidateRecruitment).where(
            CandidateRecruitment.requirement_id == requirement_id,
            CandidateRecruitment.candidate_profile_id == profile_id,
        ))
        if recruitment is None:
            recruitment = CandidateRecruitment(
                recruitment_id=stable_id("recruitment", f"{index}:{role}"),
                requirement_id=requirement_id,
                candidate_profile_id=profile_id,
                created_by=CREATED_BY,
            )
            session.add(recruitment)
        recruitment.status = "shortlisted" if index in shortlist_indices else "waiting_list"
        recruitment.created_by = CREATED_BY
        recruitment.decision_note = "Demo seed: sample pipeline status"
        if index in shortlist_indices:
            shortlist = session.scalar(select(CandidateShortlist).where(
                CandidateShortlist.requirement_id == requirement_id,
                CandidateShortlist.candidate_profile_id == profile_id,
            ))
            if shortlist is None:
                shortlist = CandidateShortlist(
                    shortlist_id=stable_id("shortlist", f"{index}:{role}"),
                    requirement_id=requirement_id,
                    candidate_profile_id=profile_id,
                    created_by=CREATED_BY,
                )
                session.add(shortlist)
            shortlist.status = "shortlisted"
            shortlist.created_by = CREATED_BY
            shortlist.decision_note = "Demo seed: shortlisted for review"
    session.flush()

    for index in range(5):
        _name, role, score, _source, skills = CANDIDATES[index]
        interview_id = stable_id("interview", f"{index}:{role}")
        interview = session.get(Interview, interview_id)
        scheduled_at = now - timedelta(days=7 - index, hours=2)
        question_list = [
            {"question_id": f"demo-q{q}", "category": "skill" if q < 3 else "experience", "skill": skills[(q - 1) % len(skills)], "question": f"Demo {role} interview question {q}: describe your approach and trade-offs.", "difficulty": "intermediate", "time_limit_seconds": 180}
            for q in range(1, 4)
        ]
        answer_list = [
            {"question_id": question["question_id"], "question": question["question"], "answer": f"Demo response {q} covering {skills[(q - 1) % len(skills)] if q < 3 else 'cross-functional project delivery'}, measurable impact, and a considered trade-off.", "timed_out": False, "submitted_at": (scheduled_at + timedelta(minutes=q * 8)).isoformat()}
            for q, question in enumerate(question_list, start=1)
        ]
        answer_quotes = [answer["answer"] for answer in answer_list]
        answered_text = " ".join(answer_quotes).casefold()
        evaluation = {
            "demo_seed": SEED_MARKER,
            "overall_score": round(score / 10, 1),
            "recommendation": "recommend" if score >= 80 else "consider",
            "recommendation_status": "pending_human_review",
            "human_review_required": True,
            "scores": {
                "technical_skills": {"score": round(score / 10, 1), "evidence_quote": answer_quotes[0]},
                "problem_solving": {"score": round(max(4, score - 5) / 10, 1), "evidence_quote": answer_quotes[1]},
                "communication": {"score": round(min(100, score + 2) / 10, 1), "evidence_quote": answer_quotes[2]},
                "experience_fit": {"score": round(max(4, score - 2) / 10, 1), "evidence_quote": answer_quotes[0]},
            },
            "inconsistencies": [
                {
                    "claim": skill,
                    "issue": "Resume skill was not mentioned in the interview answers.",
                    "severity": "low",
                }
                for skill in skills
                if skill.casefold() not in answered_text
            ],
            "strengths": skills[:2],
            "development_areas": ["Demo feedback: validate depth in a live interview"],
            "summary": f"Demo evaluation for {role}; human review is required before any hiring decision.",
            "dimension_scores": {"role_relevance": score, "communication": max(50, score - 3), "problem_solving": min(100, score + 2)},
        }
        if interview is None:
            interview = Interview(
                interview_id=interview_id,
                requirement_id=requirements[role].requirement_id,
                candidate_profile_id=profile_ids[index],
                created_by=CREATED_BY,
                scheduled_at=scheduled_at,
            )
            session.add(interview)
        interview.requirement_id = requirements[role].requirement_id
        interview.candidate_profile_id = profile_ids[index]
        interview.created_by = CREATED_BY
        interview.status = "completed"
        interview.question_count = len(question_list)
        interview.questions_json = question_list
        interview.answers_json = answer_list
        interview.report_json = evaluation
        interview.consent_status = "accepted"
        interview.consent_at = scheduled_at - timedelta(days=1)
        interview.scheduled_at = scheduled_at
        interview.meeting_link = f"https://meet.example.test/demo/{index + 1}"
        interview.hr_decision = "pending"
        interview.hr_decision_note = None
        interview.hr_decided_by = None
        interview.hr_decided_at = None
    session.flush()

    meeting_count = 0
    for index in range(2):
        _name, role, _score, _source, _skills = CANDIDATES[index]
        interview_id = stable_id("interview", f"{index}:{role}")
        interview = session.get(Interview, interview_id)
        meeting = session.scalar(select(ScheduledMeeting).where(ScheduledMeeting.interview_id == interview_id))
        if meeting is None:
            meeting = ScheduledMeeting(
                meeting_id=stable_id("meeting", str(index)),
                interview_id=interview_id,
                idempotency_key=stable_id("meeting-idempotency", str(index))[:64],
                hiring_manager_email="demo-hr@example.test",
                candidate_email=f"candidate-{index + 1:03d}@example.test",
            )
            session.add(meeting)
        meeting.hiring_manager_email = "demo-hr@example.test"
        meeting.candidate_email = f"candidate-{index + 1:03d}@example.test"
        meeting_start = now + timedelta(days=index + 2, hours=2)
        meeting.proposed_slots = [{"starts_at": meeting_start.isoformat(), "duration_minutes": 30, "label": "Demo follow-up meeting"}]
        meeting.confirmed_slot_index = 0
        meeting.confirmed_slot = meeting.proposed_slots[0]
        meeting.status = "confirmed"
        meeting.calendar_event_id = f"demo-calendar-event-{index + 1}"
        meeting.reminders_sent = []
        meeting_count += 1

    session.flush()
    return {"jobs": len(requirements), "candidates": len(CANDIDATES), "resumes": len(CANDIDATES), "shortlisted": len(shortlist_indices), "waiting_list": len(waiting_indices), "completed_interviews": 5, "scheduled_meetings": meeting_count}


def reset_demo_rows(session: Session) -> None:
    requirement_ids = [stable_id("job", role) for role in ROLES]
    profile_ids = [stable_id("profile", f"candidate-{i:02d}") for i in range(1, len(CANDIDATES) + 1)]
    interview_ids = [stable_id("interview", f"{i}:{CANDIDATES[i][1]}") for i in range(5)]
    session.execute(delete(ScheduledMeeting).where(ScheduledMeeting.interview_id.in_(interview_ids)))
    session.execute(delete(InterviewOutbox).where(InterviewOutbox.interview_id.in_(interview_ids)))
    session.execute(delete(InterviewCalendarEvent).where(InterviewCalendarEvent.interview_id.in_(interview_ids)))
    session.execute(delete(InterviewAuditLog).where(InterviewAuditLog.interview_id.in_(interview_ids)))
    session.execute(delete(Interview).where(Interview.interview_id.in_(interview_ids)))
    session.execute(delete(CandidateShortlist).where(CandidateShortlist.candidate_profile_id.in_(profile_ids)))
    session.execute(delete(CandidateRecruitment).where(CandidateRecruitment.candidate_profile_id.in_(profile_ids)))
    session.execute(delete(CandidateApplication).where(
        CandidateApplication.created_by == CREATED_BY,
        CandidateApplication.is_demo.is_(True),
        CandidateApplication.source_reference.like(f"{SEED_MARKER}:%"),
    ))
    session.execute(delete(CandidateProfile).where(CandidateProfile.profile_id.in_(profile_ids)))
    session.execute(delete(HiringRequirement).where(
        HiringRequirement.requirement_id.in_(requirement_ids),
        HiringRequirement.created_by == CREATED_BY,
    ))


def seed_knowledge_document(reset: bool) -> str:
    matches = [record for record in knowledge_manager.list_documents("hr_policies") if record.filename == DEMO_POLICY_FILENAME]
    demo_matches = []
    for record in matches:
        stored = Path(record.stored_path)
        try:
            is_demo_document = stored.is_file() and DEMO_POLICY_MARKER in stored.read_text(encoding="utf-8")
        except OSError as exc:
            raise RuntimeError(f"Unable to verify ownership of knowledge document {stored}") from exc
        if is_demo_document:
            demo_matches.append(record)
        else:
            raise RuntimeError(
                f"A non-demo document named {DEMO_POLICY_FILENAME} already exists; "
                "rename it before seeding demo data."
            )

    if reset:
        for record in demo_matches:
            stored = Path(record.stored_path)
            knowledge_manager.delete_document("hr_policies", record.document_id)
            stored.unlink(missing_ok=True)
        demo_matches = []
    if demo_matches:
        ready = next((record for record in demo_matches if record.status == IndexingStatus.READY), None)
        if ready:
            return "already present"
        raise RuntimeError("A document with the demo seed filename exists but is not indexed; remove it in Knowledge before reseeding.")

    policy = f"""{DEMO_POLICY_MARKER}
Sample HR Leave Policy (demo only; replace with your organization's approved policy)

Purpose
This sample demonstrates how the knowledge base can answer employee leave questions. It is not legal advice and is not an official employer policy.

Annual leave
For this demo only, employees are shown a sample allowance of 18 working days per calendar year. Requests should normally be submitted through the HR system at least five working days before planned leave. A manager reviews coverage and confirms approval before leave begins.

Sick leave
Employees should notify their manager and HR as soon as practical when illness prevents work. HR may request supporting documentation where permitted by the actual organization policy and local law.

Company holidays and carry-over
Public holidays are handled according to the applicable local holiday calendar. This demo does not define carry-over or payout rules; employees should consult the current approved policy or HR.

Questions
For a real decision, consult HR and the current approved employee handbook. This sample is clearly marked demo data and must not be relied on as an actual policy.
"""
    rag_config.ensure_dirs()
    with tempfile.TemporaryDirectory(prefix="recruitai-demo-policy-") as temporary_directory:
        source = Path(temporary_directory) / DEMO_POLICY_FILENAME
        source.write_text(policy, encoding="utf-8")
        service = RAGService(
            embedding_service=TfidfEmbeddingService(),
            vector_store=knowledge_manager.vector_store,
            knowledge_manager=knowledge_manager,
        )
        result = service.ingest_document("hr_policies", source)
    if result.get("status") != "success":
        raise RuntimeError(f"Demo knowledge document indexing failed: {result.get('error', 'unknown error')}")
    return "indexed"


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the SQLite database with clearly marked RecruitAI demo records.")
    parser.add_argument("--reset", action="store_true", help="delete only this script's demo records, then recreate them")
    args = parser.parse_args()
    engine = get_engine()
    if engine.dialect.name != "sqlite":
        parser.error("seed_demo.py is restricted to SQLite; set DATABASE_URL to your demo SQLite database first")
    Base.metadata.create_all(bind=engine)
    session_factory = get_session_factory()
    try:
        with session_factory() as session:
            if args.reset:
                reset_demo_rows(session)
                session.commit()
        if args.reset:
            remove_demo_resumes()
        with session_factory() as session:
            summary = upsert_demo_rows(session)
            session.commit()
        knowledge_status = seed_knowledge_document(reset=args.reset)
        print("Demo seed complete:")
        for label, value in summary.items():
            print(f"  {label}: {value}")
        print(f"  knowledge_document: {knowledge_status}")
        return 0
    except Exception:
        with session_factory() as session:
            session.rollback()
        raise
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
