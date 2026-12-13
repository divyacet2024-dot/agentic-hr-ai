"""HR resume uploads routed through the shared candidate/application intake."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status

from auth import get_current_user, require_permissions
from auth.models import User
from services.career_intake_service import CareerIntakeService, MAX_RESUME_BYTES

router = APIRouter(prefix="/api", tags=["Resume Upload"])


@router.post(
    "/upload-resumes",
    dependencies=[Depends(require_permissions(["candidate_profiles.manage"]))],
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_resumes(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    requirement_id: Optional[str] = Form(default=None),
    user: User = Depends(get_current_user),
):
    if not files or len(files) > 50:
        raise HTTPException(status_code=422, detail={"code": "resume_batch_size_invalid"})
    try:
        intake = CareerIntakeService()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "persistence_not_configured"},
        ) from exc

    accepted = []
    for file in files:
        if (file.filename or "").lower().endswith(".zip"):
            try:
                archive_result = intake.enqueue_zip(
                    filename=file.filename or "",
                    content=await file.read(50 * 1024 * 1024 + 1),
                    source="hr_bulk_upload",
                    requirement_id=requirement_id,
                    created_by=user.user_id,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
            for item in archive_result["files"]:
                accepted.append({**item, "stored_name": item["application_id"]})
                if not item["duplicate"]:
                    background_tasks.add_task(intake.process_application, item["application_id"])
            continue
        try:
            result = intake.enqueue(
                filename=file.filename or "",
                content_type=file.content_type or "",
                content=await file.read(MAX_RESUME_BYTES + 1),
                source="hr_bulk_upload",
                requirement_id=requirement_id,
                created_by=user.user_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc
        accepted.append({
            "original_name": file.filename,
            "stored_name": result["application_id"],
            "application_id": result["application_id"],
            "duplicate": result["duplicate"],
            "status": result["status"],
        })
        if not result["duplicate"]:
            background_tasks.add_task(intake.process_application, result["application_id"])
    return {
        "message": "Resume intake queued.",
        "total_uploaded": len(accepted),
        "files": accepted,
    }
