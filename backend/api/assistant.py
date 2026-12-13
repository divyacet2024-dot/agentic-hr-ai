"""Authenticated API surface for the LLM-powered HR assistant."""
from __future__ import annotations
import logging
from uuid import uuid4
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from auth import get_current_user, require_permissions
from auth.models import User
from database import get_session_factory
from services.conversation_memory_repository import ConversationMemoryRepository
from services.hr_assistant_service import AssistantToolError, HRAssistantService, LLMUnavailableError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/assistant", tags=["Assistant"])

class AssistantChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = Field(default=None, max_length=128)
    context: str | None = Field(default=None, max_length=12000)
    conversation_mode: bool = False
    hiring_request: dict[str, Any] | None = None

@router.post("/chat", dependencies=[Depends(require_permissions(["recruitment.run"]))])
def chat(request: AssistantChatRequest, user: User = Depends(get_current_user)) -> dict[str, str]:
    session_id = request.session_id or str(uuid4())
    try:
        return HRAssistantService(ConversationMemoryRepository(get_session_factory())).chat(
            user.user_id,
            session_id,
            request.message.strip(),
            user.name,
            request.context,
            request.conversation_mode,
            request.hiring_request,
        )
    except LLMUnavailableError as exc:
        logger.exception("Assistant LLM unavailable")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI service unavailable") from exc
    except AssistantToolError as exc:
        logger.exception("Assistant tool operation failed")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Assistant tool operation failed.") from exc
    except RuntimeError as exc:
        logger.exception("Assistant persistence is unavailable")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Assistant memory is unavailable.") from exc
