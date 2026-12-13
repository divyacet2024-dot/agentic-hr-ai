import sys
sys.path.insert(0, 'backend')
from services.parser_service import ParserService
from pathlib import Path

svc = ParserService()

# Test 1: Parse a real resume if available
resume_folder = Path('backend/resumes/uploads')
if resume_folder.exists():
    files = list(resume_folder.rglob('*.pdf')) + list(resume_folder.rglob('*.docx'))
    print(f'Found {len(files)} resume files')
    for f in files[:3]:
        try:
            candidates = svc.parse_folder(str(resume_folder), source='uploaded_file')
            print(f'  {f.name}: parsed {len(candidates)} candidates')
            for c in candidates:
                print(f'    status: {c.get("resume_extraction_status")}, source: {c.get("resume_source")}, name: {c.get("name")}')
        except Exception as e:
            print(f'  {f.name}: ERROR {e}')
else:
    print('No resume folder found')

# Test 2: Test with a non-existent folder
print()
print('=== Test Non-existent Folder ===')
try:
    candidates = svc.parse_folder(str(Path('nonexistent')))
    print(f'Parsed {len(candidates)} candidates')
except Exception as e:
    print(f'ERROR: {e}')

# Test 3: Test with invalid source
print()
print('=== Test Invalid Source ===')
try:
    candidates = svc.parse_folder(str(resume_folder), source='invalid_source')
    print(f'Parsed {len(candidates)} candidates')
except Exception as e:
    print(f'ERROR: {e}')