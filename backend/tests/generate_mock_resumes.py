from __future__ import annotations

import os
from pathlib import Path
from typing import List

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def create_mock_resumes(output_dir: str | Path | None = None) -> List[Path]:
    """Create three mock PDF resumes for recruitment scoring verification."""
    base_dir = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent
    output_dir_path = base_dir / "mock_resumes"
    output_dir_path.mkdir(parents=True, exist_ok=True)

    resumes = [
        {
            "filename": "resume_a_high_match.pdf",
            "name": "Aarav Sharma",
            "skills": ["Python", "FastAPI", "SQL", "Machine Learning"],
            "education": "B.E Computer Science",
            "experience": "2 years software engineer",
            "cgpa": 8.5,
            "location": "Bangalore",
            "projects": ["AI chatbot", "Forecasting engine"],
        },
        {
            "filename": "resume_b_medium_match.pdf",
            "name": "Bhavya Rao",
            "skills": ["Python", "SQL"],
            "education": "B.Tech Information Technology",
            "experience": "1 year intern",
            "cgpa": 7.6,
            "location": "Delhi",
            "projects": ["Data pipeline"],
        },
        {
            "filename": "resume_c_low_match.pdf",
            "name": "Chaitanya Verma",
            "skills": ["Java", "HTML"],
            "education": "B.Sc",
            "experience": "Fresh graduate",
            "cgpa": 6.2,
            "location": "Pune",
            "projects": [],
        },
    ]

    created_files: List[Path] = []
    for resume in resumes:
        file_path = output_dir_path / resume["filename"]
        _write_pdf(file_path, resume)
        created_files.append(file_path)

    return created_files


def _write_pdf(file_path: Path, resume_data: dict) -> None:
    pdf_canvas = canvas.Canvas(str(file_path), pagesize=letter)
    pdf_canvas.setFont("Helvetica", 12)
    pdf_canvas.drawString(50, 760, f"Name: {resume_data['name']}")
    pdf_canvas.drawString(50, 735, f"Skills: {', '.join(resume_data['skills'])}")
    pdf_canvas.drawString(50, 710, f"Education: {resume_data['education']}")
    pdf_canvas.drawString(50, 685, f"Experience: {resume_data['experience']}")
    pdf_canvas.drawString(50, 660, f"CGPA: {resume_data['cgpa']}")
    pdf_canvas.drawString(50, 635, f"Location: {resume_data['location']}")
    pdf_canvas.drawString(50, 610, f"Projects: {', '.join(resume_data['projects'])}")
    pdf_canvas.save()


if __name__ == "__main__":
    created = create_mock_resumes()
    print("Created mock resumes:")
    for item in created:
        print(item)
