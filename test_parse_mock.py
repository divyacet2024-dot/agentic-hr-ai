import sys
sys.path.insert(0, 'backend')
from services.parser_service import ParserService
from pathlib import Path

svc = ParserService()
resume_folder = Path('backend/tests/mock-resumes-3zkfossm/mock_resumes')
candidates = svc.parse_folder(str(resume_folder), source='uploaded_file')
print(f'Parsed {len(candidates)} candidates from mock resumes')
for c in candidates:
    print(f'  name: {c.get("name")}, status: {c.get("resume_extraction_status")}, source: {c.get("resume_source")}, skills: {c.get("skills")}, education: {c.get("education")}')