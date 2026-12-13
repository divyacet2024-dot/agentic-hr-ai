"""Scheduling API for HR-approved candidate interviews."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from auth import get_current_user, require_roles
from services.scheduling_service import SchedulingService, SchedulingServiceError

router = APIRouter(prefix="/api/scheduling", tags=["Scheduling"])
_service = SchedulingService()


class ProposeRequest(BaseModel):
    evaluation_id: str
    hiring_manager_email: str
    candidate_email: str


class ConfirmRequest(BaseModel):
    meeting_id: str
    slot_index: int


class CancelRequest(BaseModel):
    meeting_id: str


class RejectRequest(BaseModel):
    candidate_email: str
    evaluation_id: str


@router.post("/propose", dependencies=[Depends(require_roles(["admin", "hr_manager"]))])
async def propose_slots(req: ProposeRequest, user=Depends(get_current_user)):
    try:
        result = _service.propose_slots(req.evaluation_id, req.hiring_manager_email, req.candidate_email)
    except SchedulingServiceError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return {"status": "success", **result}


@router.post("/confirm", dependencies=[Depends(require_roles(["admin", "hr_manager"]))])
async def confirm_slot(req: ConfirmRequest, user=Depends(get_current_user)):
    try:
        result = _service.confirm_slot(req.meeting_id, req.slot_index)
    except SchedulingServiceError as exc:
        raise HTTPException(status_code=502, detail={"code": str(exc)}) from exc
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"status": "success", **result}


@router.post("/reschedule", dependencies=[Depends(require_roles(["admin", "hr_manager"]))])
async def reschedule(req: ConfirmRequest, user=Depends(get_current_user)):
    result = _service.reschedule(req.meeting_id, req.slot_index)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"status": "success", **result}


@router.post("/cancel", dependencies=[Depends(require_roles(["admin", "hr_manager"]))])
async def cancel(req: CancelRequest, user=Depends(get_current_user)):
    result = _service.cancel(req.meeting_id)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return {"status": "success", **result}


@router.post("/send-reminders")
async def send_reminders(user=Depends(get_current_user)):
    sent = _service.send_reminders()
    return {"status": "success", "sent": sent}


@router.post("/reject")
async def send_rejection(req: RejectRequest, user=Depends(get_current_user)):
    ok = _service.send_rejection_email(req.candidate_email, req.evaluation_id)
    return {"status": "success" if ok else "skipped", "sent": ok}


@router.post("/status-update")
async def status_update(candidate_email: str, status: str, user=Depends(get_current_user)):
    ok = _service.send_status_update(candidate_email, status)
    return {"status": "success" if ok else "skipped", "sent": ok}
