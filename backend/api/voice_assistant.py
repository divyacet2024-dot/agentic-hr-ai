"""
In-App Recruiter Voice Assistant Module
Handles voice commands from HR managers for dashboard control and candidate queries.
"""
import logging
import os
from typing import Any, Dict, List

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Voice Assistant"])

# Check for optional dependencies
OPENAI_AVAILABLE = False
try:
    from openai import OpenAI
    if os.getenv("OPENAI_API_KEY"):
        OPENAI_AVAILABLE = True
except ImportError:
    pass


class VoiceAssistantAgent:
    """Handles voice command processing for recruiters."""
    
    def __init__(self):
        self.openai_client = None
        if OPENAI_AVAILABLE and os.getenv("OPENAI_API_KEY"):
            try:
                self.openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception as e:
                logger.warning(f"Failed to initialize OpenAI client: {e}")
    
    def process_voice_command(self, transcript: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process a voice command and return structured actions."""
        
        # Default response when LLM is not available
        default_response = {
            "action": "parse_command",
            "filters": {},
            "message": f"Voice command received: '{transcript}'. LLM not configured for advanced parsing.",
            "suggested_actions": []
        }
        
        if not self.openai_client:
            # Simple keyword-based parsing as fallback
            transcript_lower = transcript.lower()
            filters = {}
            
            if "python" in transcript_lower:
                filters["skills"] = ["python"]
            if "java" in transcript_lower:
                filters["skills"] = filters.get("skills", []) + ["java"]
            if "javascript" in transcript_lower or "js" in transcript_lower:
                filters["skills"] = filters.get("skills", []) + ["javascript"]
            if "senior" in transcript_lower:
                filters["experience"] = "Senior"
            if "junior" in transcript_lower:
                filters["experience"] = "Junior"
            if "fresher" in transcript_lower:
                filters["experience"] = "Fresher"
            if "top" in transcript_lower or "best" in transcript_lower:
                filters["sort_by"] = "score_desc"
            
            if filters:
                return {
                    "action": "apply_filters",
                    "filters": filters,
                    "message": f"Applied filters based on voice command: {filters}",
                    "suggested_actions": ["View filtered candidates", "Export results"]
                }
            
            return default_response
        
        try:
            # Use LLM for intelligent command parsing
            completion = self.openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": """You are a voice assistant for an HR recruitment platform. 
                        Parse voice commands from recruiters and extract structured filters/actions.
                        
                        Available filter types:
                        - skills: List of technical skills (python, java, javascript, react, sql, etc.)
                        - experience: Experience level (Fresher, Junior, Mid, Senior, Lead)
                        - min_score: Minimum candidate score (0-100)
                        - location: Target location
                        - sort_by: Sorting preference (score_desc, score_asc, name_asc)
                        
                        Return a JSON object with:
                        {
                            "action": "apply_filters" or "query_candidates" or "export_data",
                            "filters": { ... },
                            "message": "User-friendly confirmation message",
                            "suggested_actions": ["action1", "action2"]
                        }"""
                    },
                    {
                        "role": "user",
                        "content": f"Voice command: '{transcript}'"
                    }
                ],
                temperature=0.2,
                max_tokens=300,
                response_format={"type": "json_object"}
            )
            
            import json
            result = json.loads(completion.choices[0].message.content)
            return result
            
        except Exception as e:
            logger.error(f"Voice command processing failed: {e}")
            return {
                "action": "error",
                "filters": {},
                "message": "Failed to process voice command. Please try again.",
                "suggested_actions": []
            }
    
    def transcribe_audio(self, audio_data: bytes) -> str:
        """Transcribe audio using Whisper API."""
        if not self.openai_client:
            return "Transcription service unavailable."
        
        try:
            import io
            audio_file = io.BytesIO(audio_data)
            transcription = self.openai_client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="en"
            )
            return transcription.text
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            return "Transcription failed."


# Global agent instance
voice_assistant_agent = VoiceAssistantAgent()


@router.post("/voice-command", response_model=None)
async def process_voice_command(request: Dict[str, Any]):
    """
    Process a voice command from the recruiter.
    
    Accepts:
    - transcript: Text transcription of the voice command
    - audio: Optional base64-encoded audio data for transcription
    - context: Optional context about current dashboard state
    """
    try:
        transcript = request.get("transcript", "")
        audio_b64 = request.get("audio", "")
        context = request.get("context", {})
        
        if not transcript and audio_b64:
            # Transcribe audio first
            import base64
            try:
                audio_data = base64.b64decode(audio_b64)
                transcript = voice_assistant_agent.transcribe_audio(audio_data)
            except Exception as e:
                logger.error(f"Audio transcription failed: {e}")
                return JSONResponse(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    content={
                        "status": "error",
                        "message": "Failed to transcribe audio.",
                        "details": str(e)
                    }
                )
        
        if not transcript:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "No transcript or audio provided."
                }
            )
        
        # Process the command
        result = voice_assistant_agent.process_voice_command(transcript, context)
        
        return {
            "status": "success",
            "transcript": transcript,
            "result": result
        }
        
    except Exception as e:
        logger.exception("Voice command endpoint failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to process voice command.",
                "details": str(e)
            }
        )


@router.get("/voice-assistant/status")
async def voice_assistant_status():
    """Get the status of the voice assistant service."""
    try:
        return {
            "status": "ready",
            "openai_available": OPENAI_AVAILABLE,
            "api_key_configured": bool(os.getenv("OPENAI_API_KEY")),
            "features": {
                "transcription": OPENAI_AVAILABLE,
                "command_parsing": OPENAI_AVAILABLE,
                "voice_synthesis": OPENAI_AVAILABLE
            }
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }