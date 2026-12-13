import sys
sys.path.insert(0, 'backend')

from agents.matching_agent import MatchingAgent

# Create a matching agent
agent = MatchingAgent()

# Test candidate with some skills
candidate = {
    'name': 'Test Candidate',
    'skills': ['python', 'sql'],
    'education': 'B.Tech',
    'experience': '3 years',
    'cgpa': 8.5,
    'location': 'bangalore',
    'resume_source': 'uploaded_file',
    'state': 'Evaluated'
}

# Test requirements
requirements = {
    'required_skills': ['python', 'sql', 'react'],
    'minimum_cgpa': 8.0,
    'education': 'B.Tech',
    'experience': '3 years',
    'location': 'bangalore',
    'job_role': 'Software Engineer'
}

# Run matching
result = agent.match_candidate(candidate, requirements)

# Check the explanation
exp = result.get('explanation', {})
print('=== Explanation Fields ===')
for key in ['executive_summary', 'key_strengths', 'skill_gaps', 'matched_requirements', 'missing_requirements', 'information_not_found', 'uncertain_information', 'interview_questions', 'evidence_source']:
    val = exp.get(key, "MISSING")
    print(f'{key}: {val}')

print()
print('=== Requirement Evaluations ===')
for eval_result in result.get('requirement_evaluations', []):
    print(f'  {eval_result.get("field")}: status={eval_result.get("status")}, evidence={eval_result.get("evidence")[:80]}...')

print()
print('=== Test T2: React NOT_FOUND check ===')
skill_gaps = exp.get('skill_gaps', [])
for sg in skill_gaps:
    if 'react' in sg.lower():
        print(f'FOUND: {sg}')
        # Check it does not say candidate lacks React
        if 'does not establish that the candidate lacks' in sg or 'not found in resume' in sg:
            print('  -> Correctly uses careful wording')
        else:
            print('  -> WARNING: May infer candidate lacks skill')

print()
print('=== Test T4: Manual HR entry evidence source ===')
manual_candidate = {
    'name': 'Manual Candidate',
    'skills': ['python'],
    'education': 'B.Tech',
    'experience': '3 years',
    'cgpa': 8.5,
    'location': 'bangalore',
    'resume_source': 'manual_entry',
    'data_origin': 'manual_hr_entry',
    'state': 'Evaluated'
}
result_manual = agent.match_candidate(manual_candidate, requirements)
exp_manual = result_manual.get('explanation', {})
print(f'evidence_source: {exp_manual.get("evidence_source")}')
print(f'  -> Should be "manual_hr_entry" or "both"')

print()
print('=== Test T1: Python+SQL matched ===')
matched_reqs = exp.get('matched_requirements', [])
print(f'matched_requirements count: {len(matched_reqs)}')
for mr in matched_reqs:
    print(f'  - {mr.get("requirement")}: {mr.get("evidence")[:60]}')

print()
print('=== Test T3: Resume parsing failed ===')
failed_candidate = {
    'name': 'Failed Parse',
    'skills': [],
    'education': None,
    'experience': None,
    'cgpa': None,
    'location': None,
    'resume_source': 'uploaded_file',
    'state': 'Evaluated'
}
result_failed = agent.match_candidate(failed_candidate, requirements)
exp_failed = result_failed.get('explanation', {})
print(f'executive_summary: {exp_failed.get("executive_summary")}')
print(f'evidence_source: {exp_failed.get("evidence_source")}')
print(f'skill_gaps: {exp_failed.get("skill_gaps")}')

print()
print('=== Test T5: Both resume and HR ===')
both_candidate = {
    'name': 'Both Source',
    'skills': ['python'],
    'education': 'B.Tech',
    'experience': '3 years',
    'cgpa': 8.5,
    'location': 'bangalore',
    'resume_source': 'manual_entry',
    'data_origin': 'manual_hr_entry',
    'state': 'Evaluated'
}
result_both = agent.match_candidate(both_candidate, requirements)
exp_both = result_both.get('explanation', {})
print(f'evidence_source: {exp_both.get("evidence_source")}')
print(f'  -> Should be "both"')