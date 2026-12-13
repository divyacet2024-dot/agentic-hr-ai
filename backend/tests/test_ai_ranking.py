from __future__ import annotations

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.embedding_service import TfidfEmbeddingService, VectorAPIEmbeddingService
from services.semantic_matcher import SemanticMatcher
from services.ai_scorer import AIScoringService
from services.score_explainer import ScoreExplainer
from services.semantic_ranking_service import SemanticRankingService


def test_embedding_consistency() -> None:
    """TF-IDF embeddings must be deterministic and unit-length normalized."""
    svc = TfidfEmbeddingService()
    text_a = "python developer with machine learning and docker experience"
    text_b = "machine learning engineer familiar with python and kubernetes"
    text_c = "accountant with excel and financial reporting skills"

    vec_a = svc.embed(text_a)
    vec_b = svc.embed(text_b)
    vec_c = svc.embed(text_c)

    assert len(vec_a) == len(vec_b) == len(vec_c) > 0, "Embedding dimensions must match."
    norm_a = math.sqrt(sum(v * v for v in vec_a))
    assert abs(norm_a - 1.0) < 1e-6, f"Embedding must be unit-norm, got {norm_a}"

    # make sure it is deterministic
    assert svc.embed(text_a) == vec_a, "Embedding must be deterministic."


def test_semantic_similarity_ordering() -> None:
    """Cosine similarity should rank related text higher than unrelated text."""
    matcher = SemanticMatcher()
    svc = TfidfEmbeddingService()

    jd = "machine learning engineer with python and deep learning"
    resume_related = "machine learning engineer with python tensorflow and deep learning"
    resume_unrelated = "accountant with excel and finance"

    sim_related = matcher.similarity_score(svc.embed(jd), svc.embed(resume_related))
    sim_unrelated = matcher.similarity_score(svc.embed(jd), svc.embed(resume_unrelated))

    assert sim_related > sim_unrelated, f"Expected related={sim_related} > unrelated={sim_unrelated}"
    assert 0 <= sim_related <= 100, "Similarity must be in [0,100]."


def test_ai_scoring_weights() -> None:
    """The AI scoring service must produce a weighted score in [0,100]."""
    scorer = AIScoringService()

    components = {
        "semantic": 90.0,
        "skills": 80.0,
        "experience": 70.0,
        "education": 60.0,
        "cgpa": 50.0,
    }
    result = scorer.compute(components)
    expected = round(
        90.0 * 0.40 + 80.0 * 0.25 + 70.0 * 0.15 + 60.0 * 0.10 + 50.0 * 0.10,
        2,
    )
    assert result["final_ai_score"] == expected, f"Expected {expected}, got {result['final_ai_score']}"
    assert 0 <= result["final_ai_score"] <= 100
    assert "component_scores" in result
    assert result["component_scores"]["semantic"] == 90.0


def test_ai_scoring_missing_fields() -> None:
    """Missing components should be neutralized (50) so the score stays bounded."""
    scorer = AIScoringService()
    result = scorer.compute({"semantic": 80.0, "skills": None, "experience": None, "education": None, "cgpa": None})
    assert 0 <= result["final_ai_score"] <= 100
    assert result["component_scores"]["skills"] == 50.0
    assert result["component_scores"]["cgpa"] == 50.0


def test_score_explainer() -> None:
    """The explainer should produce a human-readable explanation with component detail."""
    explainer = ScoreExplainer()
    breakdown = {
        "semantic_score": 90.0,
        "skills_score": 80.0,
        "experience_score": 70.0,
        "education_score": 60.0,
        "cgpa_score": 50.0,
        "weights": {"semantic": 0.40, "skills": 0.25, "experience": 0.15, "education": 0.10, "cgpa": 0.10},
        "final_ai_score": 72.5,
    }
    explanation = explainer.explain(breakdown, candidate_name="Alice")
    assert isinstance(explanation, dict)
    assert "executive_summary" in explanation
    assert "semantic" in explanation["executive_summary"].lower()
    assert "score_breakdown" in explanation


def test_semantic_ranking_service_end_to_end() -> None:
    """The ranking service should produce scored, ranked candidates without API keys."""
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["OPENAI_API_KEY"] = ""

    service = SemanticRankingService()
    parsed_candidates = [
        {
            "name": "Alice",
            "email": "alice@example.com",
            "skills": ["python", "machine learning", "tensorflow"],
            "education": "bachelor",
            "experience": "machine learning engineer",
            "projects": ["built recommender system"],
            "cgpa": 8.5,
        },
        {
            "name": "Bob",
            "email": "bob@example.com",
            "skills": ["excel", "accounting"],
            "education": "bachelor",
            "experience": "accountant",
            "projects": ["managed ledgers"],
            "cgpa": 7.0,
        },
    ]
    requirements = {
        "job_role": "Machine Learning Engineer",
        "required_skills": ["python", "machine learning"],
        "minimum_cgpa": 6.0,
        "education": "bachelor",
        "experience": "machine learning",
        "location": "",
    }

    ranked = service.rank_candidates(parsed_candidates, requirements)
    assert len(ranked) == 2
    assert all(0 <= c["score"] <= 100 for c in ranked)
    assert ranked[0]["score"] >= ranked[-1]["score"], "Candidates must be sorted descending by score."
    assert all("explanation" in c for c in ranked), "Each candidate must have an explanation."


def test_vector_api_service_fallback() -> None:
    """VectorAPIEmbeddingService should raise a clear error when no API key is set."""
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["OPENAI_API_KEY"] = ""
    svc = VectorAPIEmbeddingService()
    try:
        svc.embed("hello world")
        raise AssertionError("Expected a RuntimeError when no API key is available.")
    except RuntimeError:
        pass


if __name__ == "__main__":
    test_embedding_consistency()
    test_semantic_similarity_ordering()
    test_ai_scoring_weights()
    test_ai_scoring_missing_fields()
    test_score_explainer()
    test_semantic_ranking_service_end_to_end()
    test_vector_api_service_fallback()
    print("ALL AI RANKING TESTS PASSED")
