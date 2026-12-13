from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agents.hr_requirement_agent import HRRequirementAgent
from agents.matching_agent import MatchingAgent
from api.recruitment import RecruitmentRequest


def test_recruitment_search_accepts_role_and_skills_without_optional_filters() -> None:
    request = RecruitmentRequest(
        job_role="Python Developer",
        required_skills=["python"],
    )

    requirements = HRRequirementAgent().parse_requirements(
        request.model_dump()
    )

    assert requirements == {
        "job_role": "Python Developer",
        "required_skills": ["python"],
        "minimum_cgpa": 0.0,
        "experience": "",
        "location": "",
        "education": "",
    }


def test_unspecified_filters_do_not_reduce_candidate_score() -> None:
    matcher = MatchingAgent()

    assert matcher._score_experience_and_projects(None, [], None) == 100.0
    assert matcher._score_cgpa(None, 0.0) == 100.0
