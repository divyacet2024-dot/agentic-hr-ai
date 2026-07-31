from fastapi import APIRouter, UploadFile, File, HTTPException
from typing import List
from pathlib import Path
import shutil
import uuid

router = APIRouter(prefix="/api", tags=["Resume Upload"])

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_FOLDER = BASE_DIR / "resumes" / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf", ".docx"}

@router.post("/upload-resumes")
async def upload_resumes(files: List[UploadFile] = File(...)):
    uploaded_files = []

    for file in files:
        extension = Path(file.filename).suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"{file.filename} is not supported. Upload PDF or DOCX."
            )

        unique_name = f"{uuid.uuid4()}{extension}"
        destination = UPLOAD_FOLDER / unique_name

        with destination.open("wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        uploaded_files.append({
            "original_name": file.filename,
            "stored_name": unique_name
        })

    return {
        "message": "Resumes uploaded successfully!",
        "total_uploaded": len(uploaded_files),
        "files": uploaded_files
    }