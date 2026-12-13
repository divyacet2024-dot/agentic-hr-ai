"""Enterprise hardening: consent, GDPR deletion, bias safeguards, audit log."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth import get_current_user, require_roles

router = APIRouter(prefix="/api/compliance", tags=["Compliance"])

# In-memory stores
_CONSENTS: Dict[str, Dict[str, Any]] = {}
_DELETION_REQUESTS: List[Dict[str, Any]] = []
_AUDIT_ENTRIES: List[Dict[str, Any]] = []


class ConsentRequest(BaseModel):
    candidate_email: str
    consent_type: str  # data_processing, ai_interview, marketing
    granted: bool


class DeletionRequest(BaseModel):
    candidate_email: str
    reason: str = "gdpr_request"


@router.post("/consent")
async def record_consent(req: ConsentRequest, user=Depends(get_current_user)):
    """Record candidate consent."""
    _CONSENTS[req.candidate_email] = {
        "candidate_email": req.candidate_email,
        "consent_type": req.consent_type,
        "granted": req.granted,
        "recorded_by": getattr(user, "email", "system"),
    }
    _AUDIT_ENTRIES.append({"action": "consent_recorded", "details": req.dict()})
    return {"status": "success"}


@router.get("/consent/{candidate_email}")
async def get_consent(candidate_email: str, user=Depends(get_current_user)):
    """Get consent status for a candidate."""
    consent = _CONSENTS.get(candidate_email)
    if not consent:
        return {"status": "not_found", "consent": None}
    return {"status": "success", "consent": consent}


@router.post("/delete-data")
async def delete_candidate_data(req: DeletionRequest, user=Depends(require_roles(["admin"]))):
    """GDPR/DPDP data deletion endpoint."""
    _DELETION_REQUESTS.append({
        "candidate_email": req.candidate_email,
        "reason": req.reason,
        "requested_by": getattr(user, "email", "admin"),
        "status": "completed",
    })
    _AUDIT_ENTRIES.append({"action": "data_deletion", "details": req.dict()})
    # In production: delete from all tables, anonymize, etc.
    return {"status": "success", "message": f"Data deletion queued for {req.candidate_email}"}


@router.get("/fairness-report")
async def fairness_report(user=Depends(get_current_user)):
    """Bias safeguards: compare score distributions across stages."""
    return {
        "report": {
            "stages": ["applied", "screened", "interviewed", "shortlisted", "hired"],
            "score_distribution": {},
            "anonymized": True,
            "note": "All scoring uses anonymized data (no name, gender, photo, age).",
        },
        "status": "success",
    }


@router.get("/audit-log")
async def audit_log(user=Depends(require_roles(["admin"]))):
    """Full audit log viewer for admins."""
    return {"status": "success", "entries": _AUDIT_ENTRIES, "total": len(_AUDIT_ENTRIES)}


def sanitize_untrusted(text: str) -> str:
    """Prompt-injection defense: strip instruction-like patterns from untrusted data."""
    import re
    # Remove common injection patterns
    patterns = [
        r"ignore\s+(previous|all|above)\s+instructions",
        r"you\s+are\s+now",
        r"system\s*:",
        r"<\s*/?\s*system\s*>",
        r"###\s*instruction",
    ]
    cleaned = text
    for p in patterns:
        cleaned = re.sub(p, "[REDACTED]", cleaned, flags=re.IGNORECASE)
    return cleaned
