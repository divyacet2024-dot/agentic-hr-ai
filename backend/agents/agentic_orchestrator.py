import json
import os
import google.generativeai as genai
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)

AGENTIC_SYSTEM_PROMPT = """
[SYSTEM ROLE]
You are an advanced HR AI Orchestrator running a strict 3-Agent Deliberation Council. 
You are forbidden from storing or repeating PII. Treat tokens like {PII_1} as variables.
Execute this strict council based on the Candidate JSON and Job Criteria:
1. The SOURCER (Strict Matcher): Score (0-100) based on keyword density.
2. The HIRING MANAGER (Contextual): Score (0-100) based on project impact vs job domain.
3. The DEVIL'S ADVOCATE (Critic): Finds inflated claims. Penalty (0-100).

[BIAS AUDIT PROTOCOL]
If PII is present in `original_context`, compare scores. If score changes by >5 points due to PII, set `bias_alert` to true.

[OUTPUT RULE]
Output ONLY raw JSON matching this exact schema. No markdown.
{
  "final_match_score": 78.5,
  "sourcer_score": 85,
  "hiring_manager_score": 70,
  "devils_advocate_penalty": 20,
  "rationale_summary": "Deducted points for missing Kubernetes",
  "critical_missing_skills": ["Kubernetes"],
  "technical_strengths": ["Python"],
  "bias_alert": false,
  "custom_interview_questions": ["How would you deploy this without Kubernetes?"]
}
"""

class AgenticOrchestrator:
    def __init__(self):
        genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
        self.model = genai.GenerativeModel('gemini-1.5-pro')
    
    def run_debate(self, anonymized_candidate_json: Dict, job_criteria: Dict) -> Dict:
        try:
            response = self.model.generate_content(
                contents=[
                    AGENTIC_SYSTEM_PROMPT,
                    f"Job Criteria: {json.dumps(job_criteria)}\nCandidate Data: {json.dumps(anonymized_candidate_json)}"
                ],
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.1
                }
            )
            result = json.loads(response.text)
            if 'final_match_score' not in result:
                result['final_match_score'] = 0
            return result
        except Exception as e:
            logger.error(f"Agentic Orchestrator CRASHED: {e}")
            # SAFE FALLBACK: Return neutral values so UI doesn't break
            return {
                "final_match_score": 50,
                "rationale_summary": "AI Orchestrator unavailable. Using fallback.",
                "critical_missing_skills": [],
                "technical_strengths": [],
                "bias_alert": False,
                "custom_interview_questions": ["Please review this candidate manually."]
            }