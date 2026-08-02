import traceback
from pathlib import Path
import sys
sys.path.insert(0, str(Path('.').resolve()))

from services.recruitment_service import RecruitmentService

requirements = {
    'job_role': 'Software Engineer',
    'required_skills': ['python', 'sql'],
    'minimum_cgpa': 6.0,
    'education': 'bachelor',
    'location': 'bangalore',
    'experience': 'software engineer',
}

service = RecruitmentService()
resume_folder = Path('backend/resumes/uploads')
print('checking resume_folder', resume_folder.resolve(), resume_folder.exists(), resume_folder.is_dir())
print('files:', len(list(resume_folder.rglob('*'))))
try:
    result = service.process_recruitment(requirements=requirements, resume_folder=str(resume_folder))
    print('result status:', result.get('status'))
    print('total_resumes:', result.get('total_resumes'))
    print('eligible_candidates:', result.get('eligible_candidates'))
    print('ranked_candidates count:', len(result.get('ranked_candidates', [])))
    if result.get('ranked_candidates'):
        for i, candidate in enumerate(result['ranked_candidates'][:5], start=1):
            print(f"candidate {i}: {candidate.get('candidate_name')} score={candidate.get('score')} eligible={candidate.get('eligible')} matched={candidate.get('matched_skills')} missing={candidate.get('missing_skills')}")
except Exception:
    traceback.print_exc()
