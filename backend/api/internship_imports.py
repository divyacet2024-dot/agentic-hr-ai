"""Authenticated, two-step applicant import gateway for authorized exports."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from services.applicant_import_parser import ImportValidationError, MAX_BYTES
from services.applicant_import_service import ApplicantImportService, ImportConfirmationError
from services.internship_applicant_repository import InternshipApplicantRepository

router = APIRouter(prefix="/api/internship-imports", tags=["Internship Applicant Imports"])


def get_import_service() -> ApplicantImportService:
    """Build the gateway lazily so preview remains available without a DB."""
    try:
        return ApplicantImportService(InternshipApplicantRepository(get_session_factory()))
    except RuntimeError:
        return ApplicantImportService()


async def _read_bounded(file: UploadFile) -> bytes:
    chunks = []
    size = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        size += len(chunk)
        if size > MAX_BYTES:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail={"code": "file_size_invalid"})
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_mapping(mapping_json: Optional[str]):
    if not mapping_json:
        return None
    try:
        return json.loads(mapping_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": "invalid_mapping"}) from exc


def _safe_error(exc: Exception) -> HTTPException:
    code = getattr(exc, "code", "import_rejected")
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": code})


@router.post("/preview", dependencies=[Depends(require_permissions(["internship_import.preview"]))])
async def preview_import(
    file: UploadFile = File(...),
    source: str = Form(...),
    mapping: Optional[str] = Form(None),
    user: User = Depends(get_current_user),
    service: ApplicantImportService = Depends(get_import_service),
):
    content = await _read_bounded(file)
    try:
        preview = service.preview(
            actor_id=user.user_id, source=source, filename=file.filename or "",
            content_type=file.content_type or "", content=content, mapping=_parse_mapping(mapping),
        )
        return {"status": "success", "preview": preview.to_dict()}
    except (ImportValidationError, ImportConfirmationError) as exc:
        raise _safe_error(exc) from exc


@router.post("/confirm", dependencies=[Depends(require_permissions(["internship_import.confirm"]))])
async def confirm_import(
    file: UploadFile = File(...),
    source: str = Form(...),
    preview_identifier: str = Form(...),
    sha256_digest: str = Form(...),
    mapping: Optional[str] = Form(None),
    user: User = Depends(get_current_user),
    service: ApplicantImportService = Depends(get_import_service),
):
    content = await _read_bounded(file)
    try:
        result = service.confirm(
            actor_id=user.user_id, source=source, filename=file.filename or "",
            content_type=file.content_type or "", content=content, mapping=_parse_mapping(mapping),
            preview_identifier=preview_identifier, expected_digest=sha256_digest,
        )
        return {"status": "success", "import": result.to_dict()}
    except (ImportValidationError, ImportConfirmationError) as exc:
        raise _safe_error(exc) from exc
