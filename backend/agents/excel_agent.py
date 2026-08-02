from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from memory.agent_memory import AgentStatus


class ExcelAgent:
    """Generate an Excel workbook for ranked recruitment results."""

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        memory: Optional[Any] = None,
        workflow_id: str = "unknown",
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.memory = memory
        self.workflow_id = workflow_id
        self.output_dir = Path(__file__).resolve().parent.parent / "reports"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate_excel(self, ranked_candidates: List[Dict[str, Any]], ranking_result: Dict[str, Any]) -> str:
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"recruitment_ranking_{timestamp}.xlsx"
        workbook_path = self.output_dir / filename

        workbook = Workbook()
        workbook.remove(workbook.active)

        self._create_shortlisted_sheet(workbook, ranked_candidates)
        self._create_skills_sheet(workbook, ranked_candidates)
        self._create_interview_sheet(workbook, ranked_candidates)
        self._create_analytics_sheet(workbook, ranked_candidates, ranking_result)

        workbook.save(workbook_path)

        self._record_memory(workbook_path)
        self.logger.info("Excel workbook generated: %s", workbook_path)
        return str(workbook_path)

    def _create_shortlisted_sheet(self, workbook: Workbook, ranked_candidates: List[Dict[str, Any]]) -> None:
        sheet = workbook.create_sheet("Shortlisted Candidates")
        headers = [
            "Rank",
            "Candidate Name",
            "Match Score",
            "Confidence",
            "Email",
            "Phone",
            "Recommendation",
        ]
        sheet.append(headers)

        for candidate in ranked_candidates:
            sheet.append(
                [
                    candidate.get("rank", ""),
                    candidate.get("candidate_name", ""),
                    candidate.get("score", ""),
                    candidate.get("confidence", candidate.get("score", "")),
                    candidate.get("email", ""),
                    candidate.get("phone", ""),
                    candidate.get("remarks", ""),
                ]
            )

        self._style_sheet(sheet)

    def _create_skills_sheet(self, workbook: Workbook, ranked_candidates: List[Dict[str, Any]]) -> None:
        sheet = workbook.create_sheet("Skills Analysis")
        headers = [
            "Candidate",
            "Matched Skills",
            "Missing Skills",
            "Technical Strengths",
            "Weaknesses",
        ]
        sheet.append(headers)

        for candidate in ranked_candidates:
            matched_skills = candidate.get("matched_skills") or []
            missing_skills = candidate.get("missing_skills") or []
            strengths = candidate.get("matched_skills") or []
            weaknesses = candidate.get("missing_skills") or []
            sheet.append(
                [
                    candidate.get("candidate_name", ""),
                    ", ".join(str(skill) for skill in matched_skills),
                    ", ".join(str(skill) for skill in missing_skills),
                    ", ".join(str(skill) for skill in strengths),
                    ", ".join(str(skill) for skill in weaknesses),
                ]
            )

        self._style_sheet(sheet)

    def _create_interview_sheet(self, workbook: Workbook, ranked_candidates: List[Dict[str, Any]]) -> None:
        sheet = workbook.create_sheet("Interview Questions")
        headers = [
            "Candidate",
            "Question 1",
            "Question 2",
            "Question 3",
        ]
        sheet.append(headers)

        for candidate in ranked_candidates:
            explanation = candidate.get("explanation") or {}
            questions = explanation.get("interview_questions") or []
            row = [candidate.get("candidate_name", "")]
            row.extend([questions[i] if i < len(questions) else "" for i in range(3)])
            sheet.append(row)

        self._style_sheet(sheet)

    def _create_analytics_sheet(self, workbook: Workbook, ranked_candidates: List[Dict[str, Any]], ranking_result: Dict[str, Any]) -> None:
        sheet = workbook.create_sheet("Recruitment Analytics")
        total_applicants = ranking_result.get("total_candidates", len(ranked_candidates))
        eligible_candidates = ranking_result.get("eligible_candidates", len(ranked_candidates))
        rejected_candidates = max(0, total_applicants - eligible_candidates)
        average_match_score = round(
            sum(float(candidate.get("score", 0)) for candidate in ranked_candidates) / max(1, len(ranked_candidates)),
            2,
        )

        all_matched_skills = [skill for candidate in ranked_candidates for skill in candidate.get("matched_skills") or []]
        all_missing_skills = [skill for candidate in ranked_candidates for skill in candidate.get("missing_skills") or []]

        top_matched_skills = ", ".join([skill for skill, _ in Counter(all_matched_skills).most_common(5)])
        top_missing_skills = ", ".join([skill for skill, _ in Counter(all_missing_skills).most_common(5)])
        selection_percentage = round((eligible_candidates / max(1, total_applicants)) * 100, 2)

        rows = [
            ["Total Applicants", total_applicants],
            ["Eligible Candidates", eligible_candidates],
            ["Rejected Candidates", rejected_candidates],
            ["Average Match Score", average_match_score],
            ["Top 5 Skills", top_matched_skills],
            ["Top Missing Skills", top_missing_skills],
            ["Selection Percentage", f"{selection_percentage}%"],
        ]

        for row in rows:
            sheet.append(row)

        self._style_sheet(sheet, first_row_is_header=False)

    def _style_sheet(self, sheet: Any, first_row_is_header: bool = True) -> None:
        header_font = Font(bold=True)
        center_alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

        if first_row_is_header:
            for cell in sheet[1]:
                cell.font = header_font
                cell.alignment = center_alignment

        for row in sheet.iter_rows(min_row=2 if first_row_is_header else 1, max_row=sheet.max_row):
            for cell in row:
                cell.alignment = center_alignment

        for column_cells in sheet.columns:
            max_length = 0
            for cell in column_cells:
                if cell.value is None:
                    continue
                max_length = max(max_length, len(str(cell.value)))
            adjusted_width = min(max_length + 4, 50)
            sheet.column_dimensions[column_cells[0].column_letter].width = adjusted_width

    def _record_memory(self, workbook_path: Path) -> None:
        if self.memory is None:
            return

        try:
            self.memory.record_step(
                workflow_id=self.workflow_id,
                agent_name="excel_agent",
                status=AgentStatus.SUCCESS,
                start_time=datetime.utcnow(),
                end_time=datetime.utcnow(),
                details={"file_path": str(workbook_path)},
            )
        except Exception:
            self.logger.warning("Unable to record ExcelAgent execution in memory.")
