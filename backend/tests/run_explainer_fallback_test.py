import os
import sys
import asyncio
import json
from pathlib import Path

# Ensure project root is on sys.path so 'app' package can be imported
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.agents.explainer_agent import CandidateExplainerAgent

# Ensure no API keys so the agent uses the local fallback
os.environ.pop('GEMINI_API_KEY', None)
os.environ.pop('OPENAI_API_KEY', None)

agent = CandidateExplainerAgent()
print('provider_detected', agent._provider)

async def main():
    res = await agent.explain_candidate(
        {'name': 'Test User', 'skills': ['python', 'fastapi']},
        {'required_skills': ['python', 'sql']}
    )
    print('result_keys', sorted(res.keys()))
    print(json.dumps(res, indent=2))

if __name__ == '__main__':
    asyncio.run(main())
