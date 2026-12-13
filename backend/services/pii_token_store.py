"""Session-scoped PII token mappings, shared safely across workers.

Why this module exists
----------------------
The original implementation kept token mappings in a plain in-process dict
(``e2ee_service._token_mappings``). With more than one worker that is a data
breach waiting to happen, in three distinct ways:

1. **Lost restore.** The request that tokenized a candidate lands on worker A;
   the request that renders the report lands on worker B. Worker B has no
   mapping, so ``{PII_AB12CD}`` is shown to the recruiter instead of a name.
2. **Misattributed restore.** Two sessions can reuse an identifier; a stale
   in-memory entry then restores *another candidate's* PII into this report.
3. **Restart loss.** Any deploy or crash drops every in-flight mapping.

Backing the mapping with Redis fixes all three: every worker sees the same
mapping, entries carry a TTL so they expire without a cleanup job, and a restart
no longer destroys in-flight work.

The fallback to memory is deliberate -- local development and tests must work
without Redis -- but it reports ``backend="memory"`` so a deployment can assert
in its health check that Redis is actually in use.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

__all__ = ["PiiTokenStore", "pii_token_store"]

_KEY_PREFIX = "pii:tokens:"
_DEFAULT_TTL_SECONDS = 3600


class PiiTokenStore:
    """Store and retrieve PII token mappings by session id."""

    def __init__(
        self,
        url: Optional[str] = None,
        ttl_seconds: Optional[int] = None,
        namespace: str = _KEY_PREFIX,
    ) -> None:
        self.url = url or os.getenv("REDIS_URL", "").strip()
        self.ttl_seconds = ttl_seconds or int(
            os.getenv("PII_TOKEN_TTL_SECONDS", str(_DEFAULT_TTL_SECONDS))
        )
        self.namespace = namespace
        self._client: Any = None
        self._client_ready = False
        # session_id -> (payload, expires_at_monotonic)
        self._memory: Dict[str, tuple] = {}

    # ------------------------------------------------------------------ #
    # Backend selection                                                   #
    # ------------------------------------------------------------------ #

    @property
    def backend(self) -> str:
        """Return ``"redis"`` or ``"memory"``."""
        return "redis" if self._redis() is not None else "memory"

    def _redis(self) -> Any:
        """Return a live Redis client, or None when Redis is unavailable."""
        if self._client_ready:
            return self._client

        self._client_ready = True
        if not self.url:
            logger.warning(
                "REDIS_URL is not set: PII token mappings are process-local. "
                "Run a single worker, or set REDIS_URL before scaling out."
            )
            return None
        try:
            import redis  # imported lazily so the dependency stays optional

            client = redis.Redis.from_url(
                self.url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
            )
            client.ping()
            self._client = client
            logger.info("PII token store connected to Redis.")
            return self._client
        except Exception as exc:
            logger.warning(
                "Redis unavailable for PII token store (%s). Falling back to "
                "process-local memory; do not run multiple workers in this mode.",
                exc,
            )
            self._client = None
            return None

    def status(self) -> Dict[str, Any]:
        """Return a readiness snapshot for health checks."""
        return {
            "backend": self.backend,
            "ttl_seconds": self.ttl_seconds,
            "memory_sessions": len(self._memory),
        }

    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def save(self, session_id: str, tokens: Dict[str, Dict[str, Any]]) -> None:
        """Persist the token mapping for a session, replacing any previous one."""
        if not session_id:
            return
        payload = json.dumps(tokens, separators=(",", ":"), default=str)

        client = self._redis()
        if client is not None:
            try:
                client.setex(self._key(session_id), self.ttl_seconds, payload)
                return
            except Exception as exc:
                logger.error("Redis write failed for PII tokens (%s); using memory.", exc)

        self._memory[session_id] = (payload, time.monotonic() + self.ttl_seconds)
        self._evict_expired()

    def get(self, session_id: str) -> Dict[str, Dict[str, Any]]:
        """Return the token mapping for a session, or an empty dict."""
        if not session_id:
            return {}

        client = self._redis()
        if client is not None:
            try:
                raw = client.get(self._key(session_id))
                return json.loads(raw) if raw else {}
            except Exception as exc:
                logger.error("Redis read failed for PII tokens (%s).", exc)

        entry = self._memory.get(session_id)
        if entry is None:
            return {}
        payload, expires_at = entry
        if time.monotonic() > expires_at:
            self._memory.pop(session_id, None)
            return {}
        try:
            return json.loads(payload)
        except Exception:
            return {}

    def delete(self, session_id: str) -> None:
        """Delete a session's mapping (called when the session is torn down)."""
        if not session_id:
            return
        client = self._redis()
        if client is not None:
            try:
                client.delete(self._key(session_id))
            except Exception as exc:
                logger.error("Redis delete failed for PII tokens (%s).", exc)
        self._memory.pop(session_id, None)

    # ------------------------------------------------------------------ #
    # Internal                                                            #
    # ------------------------------------------------------------------ #

    def _key(self, session_id: str) -> str:
        return f"{self.namespace}{session_id}"

    def _evict_expired(self) -> None:
        now = time.monotonic()
        expired = [key for key, (_, expires) in self._memory.items() if expires <= now]
        for key in expired:
            self._memory.pop(key, None)


#: Module-level singleton shared by the E2EE service.
pii_token_store = PiiTokenStore()
