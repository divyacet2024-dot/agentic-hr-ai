from pathlib import Path
from agents.parser_agent import ResumeParserAgent
from agents.matching_agent import MatchingAgent
from agents.hr_requirement_agent import HRRequirementAgent
from agents.ranking_agent import RankingAgent

requirements = {
    'job_role': 'Software Engineer',
    'required_skills': ['python', 'sql'],
    'minimum_cgpa': 6.0,
    'education': 'bachelor',
    'location': 'bangalore',
    'experience': 'software engineer',
}

reqs = HRRequirementAgent().parse_requirements(requirements)
resume_folder = Path('backend/resumes/uploads')
files = sorted([p for p in resume_folder.rglob('*') if p.is_file() and p.suffix.lower() in {'.pdf', '.docx'}])
print('found', len(files), 'resume files')
parser = ResumeParserAgent
matcher = MatchingAgent()
results = []
for path in files[:10]:
    try:
        parsed = parser(str(path)).parse_resume()
        result = matcher.match_candidate(parsed, reqs)
        results.append((path.name, parsed, result))
    except Exception as e:
        print('ERROR', path.name, type(e).__name__, e)
        continue

print('\nSAMPLE RESULTS')
for name, parsed, result in results:
    print('FILE:', name)
    print('  name=', parsed.get('name'))
    print('  skills=', parsed.get('skills'))
    print('  education=', parsed.get('education'))
    print('  experience=', parsed.get('experience'))
    print('  projects=', parsed.get('projects'))
    print('  score=', result['score'], 'eligible=', result['eligible'], 'remarks=', result['remarks'])
    print('  matched=', result['matched_skills'], 'missing=', result['missing_skills'])

ranking = RankingAgent().rank_candidates([r for _, _, r in results])
print('\nRANKING OUTPUT')
print(ranking)
