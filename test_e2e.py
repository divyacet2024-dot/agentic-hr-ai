import sys
sys.path.insert(0, 'backend')
from services.recruitment_service import RecruitmentService
from agents.matching_agent import MatchingAgent

svc = RecruitmentService()
agent = MatchingAgent()

# Full end-to-end test: manual candidate -> matching
requirements = {
    'required_skills': ['python', 'sql', 'react'],
    'minimum_cgpa': 8.0,
    'education': 'B.Tech',
    'experience': '3 years',
    'location': 'bangalore',
    'job_role': 'Software Engineer'
}

# Create manual candidate with some fields
candidate = svc.create_manual_candidate(
    name='HR Entered Candidate',
    skills=['python'],
    education='B.Tech',
    experience='2 years',
    cgpa=7.5,
    location='bangalore'
)

print(f'Candidate state: {candidate["state"]}')
print(f'Candidate data_origin: {candidate["data_origin"]}')
print(f'Candidate skills: {candidate["skills"]}')

# Run matching
result = agent.match_candidate(candidate, requirements)
exp = result.get('explanation', {})

print()
print(f'Evidence source: {exp.get("evidence_source")}')
print(f'Executive summary: {exp.get("executive_summary")}')
print(f'Skill gaps: {exp.get("skill_gaps")}')
print(f'Matched requirements: {len(exp.get("matched_requirements", []))}')
print(f'Missing requirements: {len(exp.get("missing_requirements", []))}')
print(f'Score: {result.get("score")}')
print(f'Eligible: {result.get("eligible")}')