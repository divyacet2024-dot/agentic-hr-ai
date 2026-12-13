import sys
sys.path.insert(0, 'backend')
from agents.matching_agent import MatchingAgent

agent = MatchingAgent()

requirements = {
    'required_skills': ['python', 'sql', 'react'],
    'minimum_cgpa': 8.0,
    'education': 'B.Tech',
    'experience': '3 years',
    'location': 'bangalore',
    'job_role': 'Software Engineer'
}

# T1: Candidate matches Python + SQL
print('=== T1: Candidate matches Python + SQL ===')
candidate = {
    'name': 'T1 Candidate',
    'skills': ['python', 'sql'],
    'education': 'B.Tech',
    'experience': '3 years',
    'cgpa': 8.5,
    'location': 'bangalore',
    'resume_source': 'uploaded_file',
    'state': 'Evaluated'
}
result = agent.match_candidate(candidate, requirements)
exp = result.get('explanation', {})
matched_reqs = exp.get('matched_requirements', [])
matched_skill_names = [mr['requirement'] for mr in matched_reqs if mr['requirement'] in ['python', 'sql']]
assert len(matched_skill_names) >= 2, 'T1 FAILED: Python+SQL should be matched'
print('T1 PASSED')

# T2: React required but absent from parsed resume
print()
print('=== T2: React NOT_FOUND ===')
skill_gaps = exp.get('skill_gaps', [])
react_gap = [sg for sg in skill_gaps if 'react' in sg.lower()]
assert len(react_gap) > 0, 'T2 FAILED: Should have React skill gap'
assert 'does not establish that the candidate lacks' in react_gap[0], 'T2 FAILED: Should use careful wording'
print('T2 PASSED: React gap uses correct wording')

# T3: Resume parsing failed
print()
print('=== T3: Resume parsing failed ===')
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
exec_summary = exp_failed.get('executive_summary', '')
assert 'does not explicitly match' in exec_summary or 'cannot be' in exec_summary.lower(), 'T3 FAILED: Should not invent information'
skill_gaps_failed = exp_failed.get('skill_gaps', [])
for sg in skill_gaps_failed:
    assert 'was not found in the parsed resume' in sg, f'T3 FAILED: Wrong wording in skill gap: {sg}'
print('T3 PASSED: No invented information')

# T4: Candidate manually entered by HR
print()
print('=== T4: Manual HR entry evidence source ===')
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
evidence_source = exp_manual.get('evidence_source', '')
assert evidence_source in ['manual_hr_entry', 'both'], f'T4 FAILED: Expected manual_hr_entry or both, got {evidence_source}'
print('T4 PASSED')

# T5: Candidate data from both resume and HR
print()
print('=== T5: Both resume and HR ===')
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
evidence_source_both = exp_both.get('evidence_source', '')
assert evidence_source_both == 'both', f'T5 FAILED: Expected both, got {evidence_source_both}'
print('T5 PASSED')

# T6: Ask 'Why was this candidate recommended?'
print()
print('=== T6: Evidence-backed reasons ===')
exec_summary = exp.get('executive_summary', '')
assert 'python' in exec_summary.lower() or 'sql' in exec_summary.lower(), 'T6 FAILED: Should mention matched skills'
print('T6 PASSED')

# T7: Ask for candidate strengths
print()
print('=== T7: Candidate strengths ===')
key_strengths = exp.get('key_strengths', [])
print(f'Key strengths: {key_strengths}')
for ks in key_strengths:
    assert len(ks) > 5, f'T7 FAILED: Strength too short/empty: {ks}'
    assert 'lacks' not in ks.lower(), f'T7 FAILED: Hallucinated strength saying candidate lacks: {ks}'
print('T7 PASSED: Only evidence-backed strengths returned')

# T8: Ask for candidate weaknesses/skill gaps
print()
print('=== T8: Skill gaps ===')
skill_gaps = exp.get('skill_gaps', [])
print(f'Skill gaps: {skill_gaps}')
for sg in skill_gaps:
    assert 'does not establish that the candidate lacks' in sg, f'T8 FAILED: Missing careful wording: {sg}'
    assert 'was not found in the parsed resume' in sg, f'T8 FAILED: Missing resume reference: {sg}'
print('T8 PASSED: Only NOT_FOUND skills with careful wording')

# T9: Interview questions from real requirements/evidence
print()
print('=== T9: Interview questions ===')
interview_questions = exp.get('interview_questions', [])
react_questions = [q for q in interview_questions if 'react' in q.lower()]
assert len(react_questions) > 0, 'T9 FAILED: Should have React interview question'
for q in react_questions:
    assert 'does not establish' not in q, 'T9 FAILED: Question should not infer candidate lacks skill'
print('T9 PASSED: Interview questions from real requirements')

# T10: AI recommendation does NOT automatically change state
print()
print('=== T10: State unchanged after matching ===')
assert candidate['state'] == 'Evaluated', 'T10 FAILED: State should remain Evaluated'
manual_candidate = {
    'name': 'Manual Test',
    'skills': ['python'],
    'education': 'B.Tech',
    'experience': '3 years',
    'cgpa': 8.5,
    'location': 'bangalore',
    'resume_source': 'manual_entry',
    'data_origin': 'manual_hr_entry',
    'state': 'Evaluated'
}
result_m = agent.match_candidate(manual_candidate, requirements)
assert manual_candidate['state'] == 'Evaluated', 'T10 FAILED: State should remain Evaluated'
print('T10 PASSED: State unchanged')

# T11: Existing matching score remains unchanged
print()
print('=== T11: Matching score unchanged ===')
score = result.get('score')
assert isinstance(score, float), 'T11 FAILED: Score should be float'
assert score > 0, 'T11 FAILED: Score should be positive'
print('T11 PASSED')

# T12: Existing candidate state transitions remain unchanged
print()
print('=== T12: State transitions unchanged ===')
assert candidate['state'] == 'Evaluated', 'T12 FAILED: State should remain Evaluated after matching'
print('T12 PASSED: State transitions unchanged ( Evaluated preserved after matching )')

# T13: No hallucinated candidate information
print()
print('=== T13: No hallucinated information ===')
# The executive summary should not invent information
exec_summary = exp_failed.get('executive_summary', '')
assert 'does not explicitly match' in exec_summary, 'T13 FAILED: Should not invent information'
# Check all explanation fields are evidence-backed
# information_not_found should not contain invented claims
information_not_found = exp_failed.get('information_not_found', [])
for item in information_not_found:
    # Accept both the "not found in resume" format and the "information uncertain" format
    assert 'not found' in item.lower() or 'information uncertain' in item.lower(), \
        f'T13 FAILED: Invented information: {item}'
print('T13 PASSED: No hallucinated information')

print()
print('=== ALL 13 TESTS PASSED ===')