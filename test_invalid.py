import sys
sys.path.insert(0, 'backend')
from services.recruitment_service import RecruitmentService, CandidateState
from agents.matching_agent import MatchingAgent

svc = RecruitmentService()
agent = MatchingAgent()

print('=== Invalid Transition Tests ===')
errors = 0

# Test 1: Evaluated -> Interview Invited (should fail)
c1 = svc.create_manual_candidate(name='Test', skills=['python'])
try:
    svc.transition_candidate(c1, CandidateState.INTERVIEW_INVITED)
    print('1. FAIL: Evaluated -> Interview Invited should have raised error')
    errors += 1
except ValueError as e:
    print('1. PASS: Evaluated -> Interview Invited raised ValueError:', str(e)[:50])

# Test 2: Recommended -> Interview Invited (should fail - no HR approval)
c2 = svc.create_manual_candidate(name='Test', skills=['python'])
c2['state'] = 'Recommended'
try:
    svc.transition_candidate(c2, CandidateState.INTERVIEW_INVITED)
    print('2. FAIL: Recommended -> Interview Invited should have raised error')
    errors += 1
except ValueError as e:
    print('2. PASS: Recommended -> Interview Invited raised ValueError:', str(e)[:50])

# Test 3: Waiting -> Interview Invited (should fail)
c3 = svc.create_manual_candidate(name='Test', skills=['python'])
c3['state'] = 'Waiting'
try:
    svc.transition_candidate(c3, CandidateState.INTERVIEW_INVITED)
    print('3. FAIL: Waiting -> Interview Invited should have raised error')
    errors += 1
except ValueError as e:
    print('3. PASS: Waiting -> Interview Invited raised ValueError:', str(e)[:50])

# Test 4: Rejected -> Interview Invited (should fail)
c4 = svc.create_manual_candidate(name='Test', skills=['python'])
c4['state'] = 'Rejected'
try:
    svc.transition_candidate(c4, CandidateState.INTERVIEW_INVITED)
    print('4. FAIL: Rejected -> Interview Invited should have raised error')
    errors += 1
except ValueError as e:
    print('4. PASS: Rejected -> Interview Invited raised ValueError:', str(e)[:50])

# Test 5: Evaluated -> Interview Scheduled (should fail)
c5 = svc.create_manual_candidate(name='Test', skills=['python'])
try:
    svc.transition_candidate(c5, CandidateState.INTERVIEW_SCHEDULED)
    print('5. FAIL: Evaluated -> Interview Scheduled should have raised error')
    errors += 1
except ValueError as e:
    print('5. PASS: Evaluated -> Interview Scheduled raised ValueError:', str(e)[:50])

# Test 6: Recommended -> Interview Scheduled (should fail)
c6 = svc.create_manual_candidate(name='Test', skills=['python'])
c6['state'] = 'Recommended'
try:
    svc.transition_candidate(c6, CandidateState.INTERVIEW_SCHEDULED)
    print('6. FAIL: Recommended -> Interview Scheduled should have raised error')
    errors += 1
except ValueError as e:
    print('6. PASS: Recommended -> Interview Scheduled raised ValueError:', str(e)[:50])

# Test 7: Waiting -> Interview Scheduled (should fail)
c7 = svc.create_manual_candidate(name='Test', skills=['python'])
c7['state'] = 'Waiting'
try:
    svc.transition_candidate(c7, CandidateState.INTERVIEW_SCHEDULED)
    print('7. FAIL: Waiting -> Interview Scheduled should have raised error')
    errors += 1
except ValueError as e:
    print('7. PASS: Waiting -> Interview Scheduled raised ValueError:', str(e)[:50])

# Test 8: Rejected -> Interview Scheduled (should fail)
c8 = svc.create_manual_candidate(name='Test', skills=['python'])
c8['state'] = 'Rejected'
try:
    svc.transition_candidate(c8, CandidateState.INTERVIEW_SCHEDULED)
    print('8. FAIL: Rejected -> Interview Scheduled should have raised error')
    errors += 1
except ValueError as e:
    print('8. PASS: Rejected -> Interview Scheduled raised ValueError:', str(e)[:50])

print()
print('Invalid transition tests: {} errors'.format(errors))
print('HR approval gate: Only Shortlisted can become Interview Invited' if errors == 0 else 'SOME TESTS FAILED')