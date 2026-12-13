import logging
import re
from pathlib import Path
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class ResumeParserAgent:
    """Parse a resume PDF or DOCX file and extract common structured fields."""

    def __init__(self, file_path: str):
        self.file_path = Path(file_path)
        self.text = ""
        self.file_type = self._detect_file_type()

    def _detect_file_type(self) -> str:
        if not self.file_path.exists():
            raise FileNotFoundError(f"File not found: {self.file_path}")

        suffix = self.file_path.suffix.lower()
        if suffix == ".pdf":
            return "pdf"
        if suffix == ".docx":
            return "docx"

        with self.file_path.open("rb") as handle:
            header = handle.read(4)
            if header.startswith(b"%PDF"):
                return "pdf"
            if header.startswith(b"PK"):
                return "docx"

        raise ValueError("Unsupported file type. Please provide a PDF or DOCX resume.")

    def _extract_text(self) -> str:
        if self.file_type == "pdf":
            try:
                import pdfplumber

                text_parts: List[str] = []
                with pdfplumber.open(str(self.file_path)) as pdf:
                    for page in pdf.pages:
                        page_text = page.extract_text() or ""
                        if page_text:
                            text_parts.append(page_text)
                self.text = "\n".join(text_parts)
                if not self.text:
                    self.text = self._extract_text_with_pdfminer()
            except Exception as exc:
                logger.warning(
                    "PDF parsing failed for %s with pdfplumber: %s. Attempting fallback parsers.",
                    self.file_path,
                    exc,
                )
                self.text = self._extract_text_with_pdfminer()
            if not self.text:
                self.text = self._extract_text_from_raw_bytes()

        elif self.file_type == "docx":
            try:
                from docx import Document

                document = Document(str(self.file_path))
                paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
                self.text = "\n".join(paragraphs)
            except Exception as exc:
                logger.warning(
                    "DOCX parsing failed for %s: %s. Resume text will be empty.",
                    self.file_path,
                    exc,
                )
                self.text = ""
        else:
            self.text = ""

        return self.text

    def parse_resume(self) -> Dict[str, object]:
        self._extract_text()
        return {
            "name": self.extract_name(),
            "email": self.extract_email(),
            "phone": self.extract_phone(),
            "skills": self.extract_skills(),
            "education": self.extract_education(),
            "projects": self.extract_projects(),
            "experience": self.extract_experience(),
        }

    def extract_name(self) -> Optional[str]:
        text = self.text or self._extract_text()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return None

        first_line = lines[0]
        if ':' in first_line.lower() and 'name' in first_line.lower():
            return first_line.split(':', 1)[1].strip() or first_line
        if re.search(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b", first_line):
            return first_line

        for line in lines[:8]:
            if ':' in line.lower() and 'name' in line.lower():
                return line.split(':', 1)[1].strip() or line
            if re.search(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}\b", line):
                return line

        return None

    def extract_email(self) -> Optional[str]:
        text = self.text or self._extract_text()
        match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
        return match.group(0) if match else None

    def extract_phone(self) -> Optional[str]:
        text = self.text or self._extract_text()
        match = re.search(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,3}\d{3,4}", text)
        return match.group(0).strip() if match else None

    def extract_skills(self) -> List[str]:
        text = self.text or self._extract_text()
        lower_text = text.lower()
        common_skills = [
            "python",
            "java",
            "javascript",
            "typescript",
            "c++",
            "c#",
            "sql",
            "mysql",
            "postgresql",
            "mongodb",
            "django",
            "flask",
            "fastapi",
            "react",
            "node.js",
            "html",
            "css",
            "aws",
            "azure",
            "docker",
            "kubernetes",
            "git",
            "linux",
            "machine learning",
            "data science",
            "ai",
            "spark",
            "pandas",
            "numpy",
            "tensorflow",
            "pytorch",
            "recruiting",
            "hris",
            "onboarding",
            "employee relations",
            "talent acquisition",
            "payroll",
            "excel",
            "communication",
        ]

        found_skills = []
        for skill in common_skills:
            if skill in lower_text:
                found_skills.append(skill)

        return found_skills

    def extract_education(self) -> List[str]:
        text = self.text or self._extract_text()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        education_keywords = ["education", "university", "college", "school", "bachelor", "master", "phd", "degree"]

        results: List[str] = []
        for line in lines:
            lower_line = line.lower()
            if any(keyword in lower_line for keyword in education_keywords):
                results.append(line)

        return results

    def extract_projects(self) -> List[str]:
        text = self.text or self._extract_text()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        projects: List[str] = []

        for line in lines:
            lower_line = line.lower()
            if "project" in lower_line or "projects" in lower_line:
                projects.append(line)

        return projects

    def extract_experience(self) -> List[str]:
        text = self.text or self._extract_text()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        experience: List[str] = []

        for line in lines:
            lower_line = line.lower()
            if any(keyword in lower_line for keyword in ["experience", "worked", "developer", "engineer", "intern", "software"]):
                experience.append(line)

        return experience

    def _extract_text_with_pdfminer(self) -> str:
        try:
            import importlib

            pdfminer_spec = importlib.util.find_spec("pdfminer.high_level")
            if pdfminer_spec is None:
                raise ImportError("pdfminer.six is not installed")

            from pdfminer.high_level import extract_text

            text = extract_text(str(self.file_path)) or ""
            return text
        except Exception as exc:
            logger.warning(
                "PDF parsing fallback with pdfminer failed for %s: %s. Resume text will be empty.",
                self.file_path,
                exc,
            )
            return ""

    def _extract_text_from_raw_bytes(self) -> str:
        try:
            with self.file_path.open("rb") as handle:
                raw = handle.read()
            text = raw.decode("utf-8", errors="ignore")
            if not text.strip():
                text = raw.decode("latin-1", errors="ignore")
            return text
        except Exception as exc:
            logger.warning(
                "Fallback raw-byte text extraction failed for %s: %s. Resume text will be empty.",
                self.file_path,
                exc,
            )
            return ""
