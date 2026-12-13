"""Database repository for assistant conversation history."""
from __future__ import annotations

from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session
from models.conversation_message import ConversationMessage


class ConversationMemoryRepository:
    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def list_messages(self, user_id: str, session_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(select(ConversationMessage).where(
                ConversationMessage.user_id == user_id,
                ConversationMessage.session_id == session_id,
                ConversationMessage.role.in_(("user", "assistant")),
            ).order_by(ConversationMessage.created_at.desc(), ConversationMessage.message_id.desc()).limit(limit)).all()
        return [{"role": row.role, "content": row.content} for row in reversed(rows)]

    def get_hiring_request(self, user_id: str) -> dict[str, Any]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ConversationMessage)
                .where(
                    ConversationMessage.user_id == user_id,
                    ConversationMessage.role == "system",
                    ConversationMessage.content == "Hiring request context updated.",
                )
                .order_by(ConversationMessage.created_at.desc(), ConversationMessage.message_id.desc())
                .limit(1)
            ).all()
        if rows:
            state = (rows[0].metadata_json or {}).get("hiring_request")
            if isinstance(state, dict):
                return state
        return {}

    def save_hiring_request(self, user_id: str, session_id: str, state: dict[str, Any]) -> None:
        with self._session_factory() as session:
            session.add(ConversationMessage(user_id=user_id, session_id=session_id, role="system", content="Hiring request context updated.", metadata_json={"hiring_request": state}))
            self._commit(session)

    def append(self, user_id: str, session_id: str, role: str, content: str, metadata: dict[str, Any] | None = None) -> None:
        with self._session_factory() as session:
            session.add(ConversationMessage(user_id=user_id, session_id=session_id, role=role, content=content, metadata_json=metadata or {}))
            self._commit(session)

    @staticmethod
    def _commit(session: Session) -> None:
        try:
            session.commit()
        except Exception:
            session.rollback()
            raise
