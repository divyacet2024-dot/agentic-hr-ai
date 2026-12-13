from __future__ import annotations

from io import BytesIO
from datetime import datetime
from typing import Any, Dict, List

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter


from enum import Enum


class CandidateState(Enum):
    EVALUATED = "Evaluated"
    RECOMMENDED = "Recommended"
    SHORTLISTED = "Shortlisted"
    WAITING = "Waiting"
    REJECTED = "Rejected"
    INTERVIEW_INVITED = "Interview Invited"
    INTERVIEW_SCHEDULED = "Interview Scheduled"
    INTERVIEW_COMPLETED = "Interview Completed"


def generate_recruitment_excel(ranked_candidates: list[dict]) -> BytesIO:
    """Generate a styled Excel workbook for ranked recruitment candidates."""
    rows: List[Dict[str, Any]] = []
    for candidate in ranked_candidates:
        explanation = candidate.get("explanation") or {}
        skills = candidate.get("skills") or []
        rows.append(
            {
                "Rank": candidate.get("rank", ""),
                "Name": candidate.get("candidate_name", ""),
                "Overall Score (%)": candidate.get("score", 0),
                "CGPA": candidate.get("cgpa", ""),
                "Top Skills": ", ".join(str(skill) for skill in skills),
                "Email": candidate.get("email", ""),
                "Phone": candidate.get("phone", ""),
                "AI Summary": explanation.get("executive_summary", ""),
                "Key Strengths": "; ".join(explanation.get("key_strengths", [])),
                "Suggested Interview Questions": "\n".join(explanation.get("interview_questions", [])),
                "Status": "Shortlisted",
            }
        )

    df = pd.DataFrame(rows)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Recruitment Results")

    output.seek(0)
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.create_sheet("Recruitment Results")
    workbook = load_workbook_from_bytes(output.getvalue())

    sheet = workbook["Recruitment Results"]
    header_fill = PatternFill(fill_type="solid", fgColor="1F4E78")
    header_font = Font(bold=True, color="FFFFFF")
    thin = Side(border_style="thin", color="D9D9D9")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    alignment = Alignment(vertical="top", wrap_text=True)

    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for row in sheet.iter_rows(min_row=2, max_row=sheet.max_row):
        for cell in row:
            cell.border = border
            cell.alignment = alignment

    for row in sheet.iter_rows(min_row=2, max_row=sheet.max_row):
        score_cell = row[2]
        if isinstance(score_cell.value, (int, float)):
            score_cell.number_format = '0.00"%"'

    for column in sheet.columns:
        max_length = 0
        for cell in column:
            if cell.value is None:
                continue
            length = len(str(cell.value))
            if length > max_length:
                max_length = length
        adjusted = max_length + 2
        sheet.column_dimensions[get_column_letter(column[0].column)].width = min(adjusted, 40)

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    excel_buffer = BytesIO()
    workbook.save(excel_buffer)
    excel_buffer.seek(0)
    return excel_buffer


def load_workbook_from_bytes(data: bytes):
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(data))
    return workbook


def generate_shortlisted_excel(ranked_candidates: list[dict]) -> BytesIO:
    """Generate an Excel workbook containing only shortlisted candidates.

    Filters candidates to those with CandidateState.SHORTLISTED.
    Exports to Shortlisted_Candidates.xlsx with evidence-based fields.

    Columns:
    - candidate_name
    - email
    - phone
    - skills
    - matched_skills
    - missing_skills
    - education
    - experience
    - cgpa
    - location
    - score
    - explanation_key
    """
    from datetime import datetime

    # Filter candidates that are shortlisted
    shortlisted = []
    for candidate in ranked_candidates:
        state = candidate.get("state", "")
        if state == CandidateState.SHORTLISTED.value or state == "Shortlisted":
            shortlisted.append(candidate)

    rows: List[Dict[str, Any]] = []
    for candidate in shortlisted:
        explanation = candidate.get("explanation") or {}
        skills = candidate.get("skills") or []
        matched_skills = candidate.get("matched_skills") or []
        missing_skills = candidate.get("missing_skills") or []

        # Safely get explanation_key
        explanation_key = ""
        if isinstance(explanation, dict):
            explanation_key = explanation.get("executive_summary", "") or explanation.get("matching_score", "") or ""

        row = {
            "candidate_name": candidate.get("candidate_name") or "N/A",
            "email": candidate.get("email") or "N/A",
            "phone": candidate.get("phone") or "N/A",
            "skills": ", ".join(str(skill) for skill in skills) if skills else "N/A",
            "matched_skills": ", ".join(str(skill) for skill in matched_skills) if matched_skills else "N/A",
            "missing_skills": ", ".join(str(skill) for skill in missing_skills) if missing_skills else "N/A",
            "education": candidate.get("education") or "N/A",
            "experience": candidate.get("experience") or "N/A",
            "cgpa": str(candidate.get("cgpa")) if candidate.get("cgpa") is not None else "N/A",
            "location": candidate.get("location") or "N/A",
            "score": candidate.get("score", 0),
            "explanation_key": explanation_key,
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Shortlisted Candidates")

    output.seek(0)
    return output


def generate_waiting_excel(waiting_candidates: list[dict]) -> BytesIO:
    """Generate an Excel workbook containing only waiting candidates.

    Filters candidates to those with CandidateState.WAITING.
    Exports to Waiting_Candidates.xlsx with reason and original score.

    Columns:
    - candidate_name
    - email
    - reason
    - original_score
    - date_added
    """
    # Filter candidates that are waiting
    waiting = []
    for candidate in waiting_candidates:
        state = candidate.get("state", "")
        if state == CandidateState.WAITING.value or state == "Waiting":
            waiting.append(candidate)

    rows: List[Dict[str, Any]] = []
    for candidate in waiting:
        explanation = candidate.get("explanation") or {}
        reason = explanation.get("executive_summary") or "Pending HR decision"

        row = {
            "candidate_name": candidate.get("candidate_name") or "N/A",
            "email": candidate.get("email") or "N/A",
            "reason": reason,
            "original_score": candidate.get("score", 0),
            "date_added": candidate.get("created_at") or datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Waiting Candidates")

    output.seek(0)
    return output
