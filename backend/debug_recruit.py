import sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path('.').resolve()))
try:
    from services.recruitment_service import RecruitmentService
    service = RecruitmentService()
    uploads_dir = Path('resumes/uploads')
    print('uploads_dir', uploads_dir.exists(), str(uploads_dir.resolve()))
    result = service.process_recruitment(
        requirements={
            'job_role': 'Software Engineer',
            'required_skills': ['python', 'fastapi'],
            'minimum_cgpa': 6.0,
            'education': 'Bachelor',
            'location': 'Any',
            'experience': 'Mid',
        },
        resume_folder=str(uploads_dir)
    )
    print('RESULT', result)
except Exception:
    traceback.print_exc()
