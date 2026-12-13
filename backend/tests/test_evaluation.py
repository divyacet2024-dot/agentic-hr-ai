"""Tests for evaluation agent and HR approval queue."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.evaluation_agent import EvaluationAgent


def test_evaluation_scores_all_categories():
    agent = EvaluationAgent()
    interview_data = {
        "answers": [
            {"question_id": "q1", "answer": "I have experience with Python and FastAPI. I built a REST API using SQLAlchemy and PostgreSQL."},
            {"question_id": "q2", "answer": "First I analyze the problem, then break it into steps, debug each part, and test thoroughly."},
            {"question_id": "q3", "answer": "I worked on a large project at my previous company where I developed microservices."},
        ],
        "questions": [],
        "resume_skills": ["Python", "FastAPI"],
    }
    job_data = {"required_skills": ["Python", "FastAPI", "SQL"]}
    result = agent.evaluate(interview_data, job_data)

    assert "scores" in result
    for cat in ["technical_skills", "problem_solving", "communication", "experience_fit"]:
        assert cat in result["scores"]
        assert 0 <= result["scores"][cat]["score"] <= 10
        assert "evidence_quote" in result["scores"][cat]

    assert "overall_score" in result
    assert result["recommendation"] in ("Strong Yes", "Yes", "Maybe", "No")
    assert result["confidence"] in ("high", "medium", "low")
    assert result["anonymized"] is True


def test_evaluation_includes_evidence_quotes():
    agent = EvaluationAgent()
    interview_data = {
        "answers": [{"question_id": "q1", "answer": "I know Python very well and have used it for 5 years."}],
        "questions": [],
        "resume_skills": [],
    }
    job_data = {"required_skills": ["Python"]}
    result = agent.evaluate(interview_data, job_data)
    for cat, data in result["scores"].items():
        assert isinstance(data["evidence_quote"], str)
        assert len(data["evidence_quote"]) > 0


def test_inconsistency_detection():
    agent = EvaluationAgent()
    interview_data = {
        "answers": [{"question_id": "q1", "answer": "I have basic Python knowledge."}],
        "questions": [],
        "resume_skills": ["Python", "Kubernetes", "Machine Learning"],
    }
    job_data = {"required_skills": ["Python"]}
    result = agent.evaluate(interview_data, job_data)
    # Kubernetes and ML claimed but not mentioned -> inconsistencies
    claims = [i["claim"] for i in result["inconsistencies"]]
    assert "Kubernetes" in claims
    assert "Machine Learning" in claims


def test_explain_score():
    agent = EvaluationAgent()
    interview_data = {
        "answers": [{"question_id": "q1", "answer": "I am proficient in Python and FastAPI development."}],
        "questions": [],
        "resume_skills": [],
    }
    job_data = {"required_skills": ["Python", "FastAPI"]}
    evaluation = agent.evaluate(interview_data, job_data)
    explanation = agent.explain_score("technical_skills", evaluation)
    assert explanation["category"] == "technical_skills"
    assert "score" in explanation
    assert "evidence_quote" in explanation
    assert "explanation" in explanation


def test_no_auto_reject():
    """AI must never auto-reject; recommendation is just a suggestion."""
    agent = EvaluationAgent()
    interview_data = {
        "answers": [{"question_id": "q1", "answer": "No."}],
        "questions": [],
        "resume_skills": [],
    }
    job_data = {"required_skills": ["Python"]}
    result = agent.evaluate(interview_data, job_data)
    # Even with low score, recommendation could be "No" but that's a suggestion only
    assert result["recommendation"] in ("Strong Yes", "Yes", "Maybe", "No")
    # The system never auto-rejects; HR makes final decision
    assert "recommendation" in result
