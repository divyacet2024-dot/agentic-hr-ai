"""HR-only demo data and approved test-message controls."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import get_current_user, require_roles
from database import get_session_factory
from models.workflow import ApplicantSourceConnector
from scripts.seed_demo import JOBS, stable_id, upsert_demo_rows
from services.demo_service import DemoService

router = APIRouter(prefix="/api/demo", tags=["Demo"])
HR_ROLES = ["admin", "hr_manager"]


class TestEmailApproval(BaseModel):
    approved: bool


@router.post("/seed", dependencies=[Depends(require_roles(HR_ROLES))])
def seed_demo_data():
    factory = get_session_factory()
    with factory() as session:
        summary = upsert_demo_rows(session)
        connector = session.get(ApplicantSourceConnector, "demo")
        if connector is None:
            session.add(ApplicantSourceConnector(source_id="demo", enabled=True, config={}))
        else:
            connector.enabled = True
        session.commit()

    return {
        **summary,
        "requirements": [
            {"job_role": role, "requirement_id": stable_id("job", role)}
            for role, _description, _skills, _location in JOBS
        ],
        "source_mode": "synthetic_demo_feed_enabled",
    }


@router.post("/test-email", dependencies=[Depends(require_roles(HR_ROLES))])
def send_demo_test_email(
    payload: TestEmailApproval,
    user=Depends(get_current_user),
):
    if not payload.approved:
        raise HTTPException(status_code=409, detail={"code": "hr_approval_required"})
    try:
        return DemoService().send_test_email(actor_id=user.user_id, approved=True)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": str(exc)}) from exc
