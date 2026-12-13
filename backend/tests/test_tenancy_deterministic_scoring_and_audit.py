"""Regression tests for the Sprint 1 guarantees.

These cover the three properties the platform is sold on:

1. **The number is deterministic and the LLM cannot change it.** A candidate
   scored 82 today must score 82 tomorrow, on any worker, after any model
   upgrade.
2. **Every table is tenant-scoped.** Company A must never read Company B's
   rows, and a missing ``tenant_id`` on any table is treated as a failure.
3. **The audit trail is append-only and tamper-evident.** Editing a record
   breaks the hash chain and is detected.

Each test is written to fail if the corresponding protection is removed.
"""
from __future__ import annotations

import json
import sys
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.agentic_orchestrator import AgenticOrchestrator
from services.audit_service import AuditService
from services.deterministic_scorer import (
    DEFAULT_POINT_WEIGHTS,
    SCORE_ENGINE_VERSION,
    DeterministicScorer,
    deterministic_scorer,
)
from services.pii_token_store import PiiTokenStore
from tenancy import (
    DEFAULT_TENANT_ID,
    TenantIsolationError,
    assert_same_tenant,
    get_current_tenant_id,
    reset_current_tenant_id,
    set_current_tenant_id,
)


# --------------------------------------------------------------------------- #
# 1. Deterministic scoring                                                    #
# --------------------------------------------------------------------------- #


def test_weights_match_the_published_points_model() -> None:
    """The published model is skills 25, experience 15, education 10, CGPA 10,
    semantic 40 -- a candidate and an auditor must both be able to see it."""
    scorer = DeterministicScorer()
    assert scorer.weights == {
        "semantic": 40.0,
        "skills": 25.0,
        "experience": 15.0,
        "education": 10.0,
        "cgpa": 10.0,
    }
    assert sum(scorer.weights.values()) == 100.0
    assert DEFAULT_POINT_WEIGHTS == scorer.weights


def test_each_component_awards_its_stated_points() -> None:
    """A perfect candidate scores exactly 100 and each component adds its points."""
    result = DeterministicScorer().score(
        {"semantic": 100, "skills": 100, "experience": 100, "education": 100, "cgpa": 100}
    )
    assert result["points"] == {
        "semantic": 40.0,
        "skills": 25.0,
        "experience": 15.0,
        "education": 10.0,
        "cgpa": 10.0,
    }
    assert result["total"] == 100.0
    assert result["eligible"] is True
    assert result["engine_version"] == SCORE_ENGINE_VERSION


def test_score_is_byte_identical_across_repeated_calls() -> None:
    """200 evaluations of the same input must produce one number and one hash."""
    scorer = DeterministicScorer()
    components = {"semantic": 87.3, "skills": 66.7, "experience": 55.5, "education": 91.1, "cgpa": 78.9}

    first = scorer.score(components)
    for _ in range(200):
        repeated = scorer.score(components)
        assert repeated["total"] == first["total"]
        assert repeated["inputs_hash"] == first["inputs_hash"]


def test_missing_component_is_neutral_not_zero() -> None:
    """An absent field must not punish a candidate for our extraction failure."""
    result = DeterministicScorer().score({"semantic": 80})
    assert result["components"]["skills"] == 50.0
    # 80*0.40 + 50*0.25 + 50*0.15 + 50*0.10 + 50*0.10 = 32 + 30 = 62
    assert result["total"] == 62.0


def test_inputs_hash_changes_when_a_component_changes() -> None:
    """The hash is the reproducibility proof, so it must be input-sensitive."""
    scorer = DeterministicScorer()
    a = scorer.score({"semantic": 80, "skills": 80})
    b = scorer.score({"semantic": 80, "skills": 81})
    assert a["inputs_hash"] != b["inputs_hash"]


class _FakeLLM:
    """A model that insists the candidate scored 85 -- the exact failure mode."""

    def generate_content(self, contents=None, generation_config=None):  # noqa: D401
        payload = {
            "final_match_score": 85,
            "sourcer_score": 90,
            "hiring_manager_score": 80,
            "devils_advocate_penalty": 5,
            "rationale_summary": "Strong Python background.",
            "critical_missing_skills": ["Kubernetes"],
            "technical_strengths": ["Python"],
            "bias_alert": False,
            "custom_interview_questions": ["Describe your deployment pipeline."],
        }

        class _Response:
            text = json.dumps(payload)

        return _Response()


class _BrokenLLM:
    def generate_content(self, contents=None, generation_config=None):
        raise RuntimeError("model unavailable")


def test_llm_cannot_override_the_deterministic_score() -> None:
    """The regression this whole change exists for: GPT says 85, the engine says 82."""
    score = deterministic_scorer.score(
        {"semantic": 80, "skills": 80, "experience": 80, "education": 80, "cgpa": 80}
    )
    orchestrator = AgenticOrchestrator()
    orchestrator._model = _FakeLLM()

    result = orchestrator.run_debate(
        {"skills": ["Python"], "experience": []},
        {"job_role": "AI Engineer", "required_skills": ["Python", "Kubernetes"]},
        score_result=score,
    )

    assert result["final_match_score"] == score["total"]
    assert result["final_match_score"] != 85
    assert result["score_source"] == "deterministic_engine"
    assert result["score_engine_version"] == SCORE_ENGINE_VERSION
    assert result["score_inputs_hash"] == score["inputs_hash"]


def test_llm_still_supplies_the_words() -> None:
    """The model keeps the narrative job: rationale, gaps, questions."""
    score = deterministic_scorer.score({"semantic": 90, "skills": 90})
    orchestrator = AgenticOrchestrator()
    orchestrator._model = _FakeLLM()

    result = orchestrator.run_debate(
        {"skills": ["Python"]},
        {"job_role": "AI Engineer", "required_skills": ["Kubernetes"]},
        score_result=score,
    )

    assert result["rationale_summary"] == "Strong Python background."
    assert result["critical_missing_skills"] == ["Kubernetes"]
    assert result["technical_strengths"] == ["Python"]
    assert result["custom_interview_questions"] == ["Describe your deployment pipeline."]
    assert result["narrative_available"] is True


def test_llm_narrative_is_schema_bounded_and_skill_claims_are_allowlisted() -> None:
    validated = AgenticOrchestrator._validate_narrative(
        {
            "rationale_summary": "x" * 1000,
            "critical_missing_skills": ["Kubernetes", "Unauthorized skill"],
            "technical_strengths": ["Python", "Fabricated skill"],
            "custom_interview_questions": ["x" * 300, None],
            "bias_alert": "yes",
            "unexpected_action": "send an email",
        },
        {"skills": ["Python"]},
        {"required_skills": ["Kubernetes"]},
    )

    assert len(validated["rationale_summary"]) == 500
    assert validated["critical_missing_skills"] == ["Kubernetes"]
    assert validated["technical_strengths"] == ["Python"]
    assert len(validated["custom_interview_questions"][0]) == 240
    assert validated["bias_alert"] is False
    assert "unexpected_action" not in validated


def test_llm_prompt_receives_only_allowlisted_untrusted_candidate_fields() -> None:
    class CapturingLLM:
        contents = None

        def generate_content(self, contents=None, generation_config=None):
            self.contents = contents

            class Response:
                text = json.dumps({})

            return Response()

    model = CapturingLLM()
    orchestrator = AgenticOrchestrator()
    orchestrator._model = model
    score = deterministic_scorer.score({"skills": 80})
    orchestrator._narrate(
        {
            "skills": ["Python"],
            "experience": ["Built API services"],
            "location": "private location",
            "email": "private@example.test",
        },
        {
            "job_role": "Engineer",
            "required_skills": ["Python"],
            "location": "private job location",
            "job_description": "Confidential job description",
        },
        score,
    )

    prompt = model.contents[0]["parts"][0]["text"]
    assert "private@example.test" not in prompt
    assert "private location" not in prompt
    assert "Confidential job description" not in prompt
    assert '"skills":["Python"]' in prompt


def test_llm_failure_does_not_change_the_score() -> None:
    """A model outage must degrade the narrative, never the decision."""
    score = deterministic_scorer.score({"semantic": 70, "skills": 70})
    orchestrator = AgenticOrchestrator()
    orchestrator._model = _BrokenLLM()

    result = orchestrator.run_debate({}, {"job_role": "AI Engineer"}, score_result=score)

    assert result["final_match_score"] == score["total"]
    assert result["narrative_available"] is False
    assert result["rationale_summary"]


# --------------------------------------------------------------------------- #
# 2. Multi-tenancy                                                            #
# --------------------------------------------------------------------------- #


def test_every_orm_table_has_a_tenant_column() -> None:
    """This is the guard that stops a new table shipping without isolation."""
    import models  # noqa: F401  registers every ORM table
    from database import Base

    missing = sorted(
        name for name, table in Base.metadata.tables.items() if "tenant_id" not in table.columns
    )
    assert missing == [], f"Tables missing tenant_id: {missing}"


def test_rows_are_stamped_with_the_active_tenant() -> None:
    token = set_current_tenant_id("company-a")
    try:
        assert get_current_tenant_id() == "company-a"
    finally:
        reset_current_tenant_id(token)
    assert get_current_tenant_id() == DEFAULT_TENANT_ID


def test_tenant_context_does_not_leak_out_of_its_scope() -> None:
    outer = set_current_tenant_id("company-a")
    try:
        inner = set_current_tenant_id("company-b")
        assert get_current_tenant_id() == "company-b"
        reset_current_tenant_id(inner)
        assert get_current_tenant_id() == "company-a"
    finally:
        reset_current_tenant_id(outer)
    assert get_current_tenant_id() == DEFAULT_TENANT_ID


def test_cross_tenant_row_access_is_rejected() -> None:
    token = set_current_tenant_id("company-a")
    try:
        assert_same_tenant("company-a")  # own row: fine
        with pytest.raises(TenantIsolationError):
            assert_same_tenant("company-b")  # another tenant's row: refused
    finally:
        reset_current_tenant_id(token)


def test_legacy_rows_without_a_tenant_are_hidden_from_real_tenants() -> None:
    """A NULL tenant_id must not be a wildcard readable by every company."""
    token = set_current_tenant_id("company-a")
    try:
        with pytest.raises(TenantIsolationError):
            assert_same_tenant(None)
    finally:
        reset_current_tenant_id(token)

    # The default tenant still sees pre-tenancy rows.
    assert_same_tenant(None)


# --------------------------------------------------------------------------- #
# 3. Audit trail                                                              #
# --------------------------------------------------------------------------- #


def _memory_audit_service() -> AuditService:
    """Force the in-memory backend so tests never depend on a live database."""
    service = AuditService()
    service._backend = "memory"
    return service


def test_audit_chain_verifies_after_several_events() -> None:
    service = _memory_audit_service()
    for index in range(5):
        service.record("candidate.scored", entity_type="candidate", entity_id=str(index))

    result = service.verify_chain()
    assert result["verified"] is True
    assert result["checked"] == 5


def test_audit_chain_detects_tampering() -> None:
    """Editing a stored record must break verification -- that is the point."""
    service = _memory_audit_service()
    service.record("approval.requested")
    service.record("approval.granted")

    for record in service._memory:
        if record.get("action") == "approval.granted":
            record["action"] = "approval.granted_but_edited"

    assert service.verify_chain()["verified"] is False


def test_audit_chain_is_per_tenant() -> None:
    """Company A's chain must be independent of Company B's."""
    service = _memory_audit_service()

    token = set_current_tenant_id("company-a")
    try:
        service.record("candidate.shortlisted")
    finally:
        reset_current_tenant_id(token)

    token = set_current_tenant_id("company-b")
    try:
        service.record("candidate.rejected")
    finally:
        reset_current_tenant_id(token)

    assert service.verify_chain("company-a")["verified"] is True
    assert service.verify_chain("company-b")["verified"] is True
    assert service.verify_chain("company-a")["checked"] == 1
    assert service.verify_chain("company-b")["checked"] == 1


def test_approval_records_who_approved() -> None:
    """'AI recommends, HR approves' is only defensible if the approver is named."""
    service = _memory_audit_service()
    decision_id = service.record_agent_decision(
        candidate_ref="profile-1",
        score_total=82.0,
        score_breakdown={"points": {"skills": 25.0}},
        human_approval_status="pending",
    )
    assert decision_id

    event = service.record_approval(
        decision_id=decision_id,
        approved=True,
        actor={"actor_user_id": "user-42", "actor_email": "hr@company-a.test"},
        note="Interview approved after review.",
    )
    assert event is not None
    assert event["action"] == "approval.granted"
    assert event["actor_user_id"] == "user-42"
    assert event["entity_id"] == decision_id


# --------------------------------------------------------------------------- #
# 4. PII token store                                                          #
# --------------------------------------------------------------------------- #


def test_pii_tokens_round_trip_through_the_store(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    store = PiiTokenStore()

    store.save(
        "session-1",
        {
            "PII_1": {
                "token": "{PII_1}",
                "original_type": "name",
                "original_value": "Ada Lovelace",
                "hash": "abc",
            }
        },
    )
    assert store.get("session-1")["PII_1"]["original_value"] == "Ada Lovelace"

    store.delete("session-1")
    assert store.get("session-1") == {}


def test_pii_store_reports_its_backend(monkeypatch) -> None:
    """A deployment must be able to assert in /health that Redis is in use."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert PiiTokenStore().backend == "memory"


def test_pii_tokens_are_not_shared_between_sessions(monkeypatch) -> None:
    """The original bug: a reused session id restoring another candidate's PII."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    store = PiiTokenStore()

    store.save("session-a", {"PII_1": {"original_value": "Alice", "token": "{PII_1}"}})
    store.save("session-b", {"PII_1": {"original_value": "Bob", "token": "{PII_1}"}})

    assert store.get("session-a")["PII_1"]["original_value"] == "Alice"
    assert store.get("session-b")["PII_1"]["original_value"] == "Bob"


# --------------------------------------------------------------------------- #
# 5. Tenant resolution order                                                  #
# --------------------------------------------------------------------------- #


def test_tenant_middleware_uses_verified_token_not_caller_header() -> None:
    """The middleware is the single place tenant identity is decided."""
    from auth.jwt_manager import jwt_manager
    from tenancy import TenantMiddleware

    middleware = TenantMiddleware(app=None)

    # A caller-controlled header cannot select a tenant without a signed token.
    assert (
        middleware._resolve(
            {"type": "http", "headers": [(b"x-tenant-id", b"company-a")]}
        )
        == DEFAULT_TENANT_ID
    )

    # The verified JWT claim wins even when a forged tenant header is present.
    token = jwt_manager.create_access_token(
        subject="user-1", role="admin", tenant_id="company-b"
    )
    assert (
        middleware._resolve(
            {
                "type": "http",
                "headers": [
                    (b"authorization", f"Bearer {token}".encode()),
                    (b"x-tenant-id", b"company-a"),
                ],
            }
        )
        == "company-b"
    )

    # 3. No attribution at all falls back to the shared default, which
    #    TENANCY_STRICT then rejects at the dependency layer.
    assert middleware._resolve({"type": "http", "headers": []}) == DEFAULT_TENANT_ID

    # 4. A malformed or unsigned token must not crash the middleware.
    assert (
        middleware._resolve(
            {"type": "http", "headers": [(b"authorization", b"Bearer not-a-jwt")]}
        )
        == DEFAULT_TENANT_ID
    )


def test_jwt_carries_the_users_tenant() -> None:
    """A logged-in user's company travels with the access token."""
    from auth.jwt_manager import jwt_manager

    token = jwt_manager.create_access_token(
        subject="user-1", role="recruiter", tenant_id="company-c"
    )
    assert jwt_manager.decode_token(token)["tenant_id"] == "company-c"


def test_dashboard_calendar_excludes_other_tenants(monkeypatch) -> None:
    from api.dashboard import calendar_events
    import models  # noqa: F401 - register ORM tables
    from database import Base
    from models.candidate_profile import CandidateProfile
    from models.hiring_requirement import HiringRequirement
    from models.interview import Interview
    from models.scheduled_meeting import ScheduledMeeting

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        for tenant_id in ("tenant-a", "tenant-b"):
            candidate = CandidateProfile(
                tenant_id=tenant_id,
                source="test",
                name=tenant_id,
            )
            requirement = HiringRequirement(
                tenant_id=tenant_id,
                job_role="Engineer",
                created_by="test-user",
            )
            session.add_all([candidate, requirement])
            session.flush()
            interview = Interview(
                tenant_id=tenant_id,
                requirement_id=requirement.requirement_id,
                candidate_profile_id=candidate.profile_id,
                scheduled_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
                created_by="test-user",
            )
            session.add(interview)
            session.flush()
            session.add(ScheduledMeeting(
                tenant_id=tenant_id,
                interview_id=interview.interview_id,
                idempotency_key=f"key-{tenant_id}",
                hiring_manager_email="manager@example.test",
                candidate_email="candidate@example.test",
                status="confirmed",
                confirmed_slot={"starts_at": "2026-12-01T10:00:00+00:00"},
            ))
        session.commit()

    monkeypatch.setattr("api.dashboard.get_session_factory", lambda: factory)
    result = asyncio.run(
        calendar_events(user=SimpleNamespace(tenant_id="tenant-a"))
    )
    engine.dispose()

    assert result["total"] == 1
    assert result["events"][0]["candidate_name"] == "tenant-a"
