"""
Automated Candidate Engagement Module (WhatsApp & SMS via Twilio)
Handles automated messaging, follow-ups, and document requests.
"""
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, status
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Candidate Engagement"])

# Check for Twilio availability
TWILIO_AVAILABLE = False
try:
    from twilio.rest import Client
    if os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"):
        TWILIO_AVAILABLE = True
except ImportError:
    Client = None

# Follow-up tracking storage (in production, use database)
follow_up_queue: Dict[str, Dict[str, Any]] = {}


class EngagementAgent:
    """Handles candidate engagement via WhatsApp and SMS."""
    
    def __init__(self):
        self.twilio_client = None
        self.twilio_number = os.getenv("TWILIO_PHONE_NUMBER", "")
        
        if TWILIO_AVAILABLE and Client:
            try:
                self.twilio_client = Client(
                    os.getenv("TWILIO_ACCOUNT_SID"),
                    os.getenv("TWILIO_AUTH_TOKEN")
                )
            except Exception as e:
                logger.warning(f"Failed to initialize Twilio client: {e}")
    
    def send_whatsapp_message(self, to_number: str, message: str, media_url: Optional[str] = None) -> Dict[str, Any]:
        """Send a WhatsApp message using Twilio."""
        if not self.twilio_client or not self.twilio_number:
            logger.warning("Twilio credentials not configured. WhatsApp message logged only.")
            return {
                "status": "logged",
                "message": "WhatsApp message would be sent here (Twilio not configured).",
                "to": to_number,
                "content": message
            }
        
        try:
            message_params = {
                "from_": f"whatsapp:{self.twilio_number}",
                "to": f"whatsapp:{to_number}",
                "body": message
            }
            
            if media_url:
                message_params["media_url"] = [media_url]
            
            sent_message = self.twilio_client.messages.create(**message_params)
            
            return {
                "status": "sent",
                "sid": sent_message.sid,
                "to": to_number,
                "content": message
            }
        except Exception as e:
            logger.error(f"WhatsApp message failed: {e}")
            return {
                "status": "error",
                "message": str(e),
                "to": to_number
            }
    
    def send_sms(self, to_number: str, message: str) -> Dict[str, Any]:
        """Send an SMS using Twilio."""
        if not self.twilio_client or not self.twilio_number:
            logger.warning("Twilio credentials not configured. SMS logged only.")
            return {
                "status": "logged",
                "message": "SMS would be sent here (Twilio not configured).",
                "to": to_number,
                "content": message
            }
        
        try:
            sent_message = self.twilio_client.messages.create(
                body=message,
                from_=self.twilio_number,
                to=to_number
            )
            
            return {
                "status": "sent",
                "sid": sent_message.sid,
                "to": to_number,
                "content": message
            }
        except Exception as e:
            logger.error(f"SMS failed: {e}")
            return {
                "status": "error",
                "message": str(e),
                "to": to_number
            }
    
    def schedule_follow_up(self, candidate_id: str, candidate_phone: str, candidate_name: str, 
                          interview_date: str, follow_up_hours: int = 48) -> Dict[str, Any]:
        """Schedule a follow-up reminder for unconfirmed interviews."""
        follow_up_time = datetime.now() + timedelta(hours=follow_up_hours)
        
        follow_up_queue[candidate_id] = {
            "candidate_id": candidate_id,
            "candidate_phone": candidate_phone,
            "candidate_name": candidate_name,
            "interview_date": interview_date,
            "scheduled_at": datetime.now().isoformat(),
            "follow_up_at": follow_up_time.isoformat(),
            "status": "pending"
        }
        
        logger.info(f"Follow-up scheduled for candidate {candidate_id} at {follow_up_time}")
        
        return {
            "status": "scheduled",
            "candidate_id": candidate_id,
            "follow_up_at": follow_up_time.isoformat()
        }
    
    def process_follow_ups(self) -> List[Dict[str, Any]]:
        """Process all pending follow-ups that are due."""
        results = []
        now = datetime.now()
        
        for candidate_id, follow_up in list(follow_up_queue.items()):
            follow_up_time = datetime.fromisoformat(follow_up["follow_up_at"])
            
            if now >= follow_up_time and follow_up["status"] == "pending":
                message = (
                    f"Hello {follow_up['candidate_name']}, this is a reminder about your upcoming interview "
                    f"scheduled for {follow_up['interview_date']}. Please confirm your availability. "
                    f"If you have any questions, please reply to this message."
                )
                
                result = self.send_whatsapp_message(follow_up["candidate_phone"], message)
                follow_up["status"] = "completed"
                follow_up["completed_at"] = now.isoformat()
                
                results.append({
                    "candidate_id": candidate_id,
                    "result": result
                })
        
        return results


# Global agent instance
engagement_agent = EngagementAgent()


@router.post("/send-whatsapp", response_model=None)
async def send_whatsapp(request: Dict[str, Any]):
    """
    Send a WhatsApp message to a candidate.
    
    Accepts:
    - phone_number: Candidate's phone number (with country code)
    - message: Message content
    - candidate_name: Optional candidate name for personalization
    - message_type: Type of message (interview_invite, follow_up, document_request, job_update)
    """
    try:
        phone_number = request.get("phone_number", "")
        message = request.get("message", "")
        candidate_name = request.get("candidate_name", "Candidate")
        message_type = request.get("message_type", "general")
        
        if not phone_number:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Phone number is required."
                }
            )
        
        if not message:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Message content is required."
                }
            )
        
        # Personalize message
        personalized_message = message.replace("{name}", candidate_name)
        
        result = engagement_agent.send_whatsapp_message(phone_number, personalized_message)
        
        logger.info(f"WhatsApp {message_type} sent to {candidate_name}: {result.get('status')}")
        
        return {
            "status": result.get("status", "error"),
            "message": f"WhatsApp {message_type} {'sent' if result.get('status') == 'sent' else 'logged'}.",
            "details": result
        }
        
    except Exception as e:
        logger.exception("WhatsApp sending failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to send WhatsApp message.",
                "details": str(e)
            }
        )


@router.post("/send-sms", response_model=None)
async def send_sms(request: Dict[str, Any]):
    """
    Send an SMS to a candidate.
    
    Accepts:
    - phone_number: Candidate's phone number
    - message: Message content
    - candidate_name: Optional candidate name
    """
    try:
        phone_number = request.get("phone_number", "")
        message = request.get("message", "")
        candidate_name = request.get("candidate_name", "Candidate")
        
        if not phone_number:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Phone number is required."
                }
            )
        
        if not message:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Message content is required."
                }
            )
        
        personalized_message = message.replace("{name}", candidate_name)
        result = engagement_agent.send_sms(phone_number, personalized_message)
        
        return {
            "status": result.get("status", "error"),
            "message": f"SMS {'sent' if result.get('status') == 'sent' else 'logged'}.",
            "details": result
        }
        
    except Exception as e:
        logger.exception("SMS sending failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to send SMS.",
                "details": str(e)
            }
        )


@router.post("/schedule-follow-up", response_model=None)
async def schedule_follow_up(request: Dict[str, Any]):
    """
    Schedule a follow-up reminder for a candidate.
    
    Accepts:
    - candidate_id: Unique candidate identifier
    - phone_number: Candidate's phone number
    - candidate_name: Candidate's name
    - interview_date: Scheduled interview date
    - follow_up_hours: Hours until follow-up (default: 48)
    """
    try:
        candidate_id = request.get("candidate_id", "")
        phone_number = request.get("phone_number", "")
        candidate_name = request.get("candidate_name", "")
        interview_date = request.get("interview_date", "")
        follow_up_hours = request.get("follow_up_hours", 48)
        
        if not candidate_id or not phone_number:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "Candidate ID and phone number are required."
                }
            )
        
        result = engagement_agent.schedule_follow_up(
            candidate_id, phone_number, candidate_name, interview_date, follow_up_hours
        )
        
        return {
            "status": "success",
            "message": f"Follow-up scheduled for {candidate_name}.",
            "details": result
        }
        
    except Exception as e:
        logger.exception("Follow-up scheduling failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to schedule follow-up.",
                "details": str(e)
            }
        )


@router.post("/process-follow-ups")
async def process_follow_ups():
    """Process all pending follow-ups that are due."""
    try:
        results = engagement_agent.process_follow_ups()
        return {
            "status": "success",
            "processed": len(results),
            "results": results
        }
    except Exception as e:
        logger.exception("Follow-up processing failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to process follow-ups.",
                "details": str(e)
            }
        )


@router.get("/follow-up-queue")
async def get_follow_up_queue():
    """Get the current follow-up queue status."""
    try:
        pending = [f for f in follow_up_queue.values() if f.get("status") == "pending"]
        completed = [f for f in follow_up_queue.values() if f.get("status") == "completed"]
        
        return {
            "status": "success",
            "queue": {
                "pending": len(pending),
                "completed": len(completed),
                "total": len(follow_up_queue)
            },
            "pending_follow_ups": pending[:10]  # Return first 10
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


@router.post("/send-interview-reminder", response_model=None)
async def send_interview_reminder(request: Dict[str, Any], background_tasks: BackgroundTasks):
    """
    Send an interview reminder via WhatsApp/SMS.
    
    Accepts:
    - candidates: List of candidate objects with phone, name, interview_date
    - message_template: Optional custom message template
    """
    try:
        candidates = request.get("candidates", [])
        message_template = request.get("message_template", 
            "Hello {name}, this is a reminder about your interview scheduled for {date}. "
            "Please confirm your availability. Meeting link: {link}")
        meeting_link = request.get("meeting_link", "https://meet.google.com/")
        
        if not candidates:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": "No candidates provided."
                }
            )
        
        def send_reminders():
            results = []
            for candidate in candidates:
                phone = candidate.get("phone") or candidate.get("phone_number")
                name = candidate.get("name") or candidate.get("candidate_name", "Candidate")
                date = candidate.get("interview_date", "your scheduled interview")
                
                if not phone:
                    results.append({"name": name, "status": "skipped", "reason": "no_phone"})
                    continue
                
                message = message_template.replace("{name}", name).replace("{date}", date).replace("{link}", meeting_link)
                
                # Try WhatsApp first, fall back to SMS
                result = engagement_agent.send_whatsapp_message(phone, message)
                if result.get("status") != "sent":
                    result = engagement_agent.send_sms(phone, message)
                
                results.append({"name": name, "status": result.get("status")})
            
            logger.info(f"Interview reminders sent: {len([r for r in results if r['status'] == 'sent'])}/{len(candidates)}")
        
        background_tasks.add_task(send_reminders)
        
        return {
            "status": "queued",
            "message": f"Interview reminders queued for {len(candidates)} candidates.",
            "candidate_count": len(candidates)
        }
        
    except Exception as e:
        logger.exception("Interview reminder failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to send interview reminders.",
                "details": str(e)
            }
        )