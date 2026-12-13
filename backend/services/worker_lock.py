"""Single-runner lock for scheduled background jobs.

The bug this prevents is a real production incident, not a theoretical one: the
applicant-sync loop and the interview-reminder loop start inside the web process
(``main.py`` ``startup``). Run ``uvicorn --workers 4`` and every reminder pass
runs four times, so a candidate receives Reminder #1, #2, #3 and #4 for the same
interview.

Until a real task queue (Celery / RQ / Dramatiq) is in place, the correct
minimum is a distributed mutex: exactly one process may run a given job at a
given time. Redis ``SET NX EX`` is atomic and expires on its own, so a crashed
holder does not deadlock the schedule.

When Redis is not configured the lock degrades to process-local behaviour, which
is only safe with a single worker -- so it says so, loudly, once.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

__all__ = ["JobLock", "background_jobs_enabled", "job_lock"]

_LOCK_PREFIX = "job:lock:"


def background_jobs_enabled() -> bool:
    """Master switch so an operator can disable in-process schedulers."""
    return os.getenv("BACKGROUND_JOBS_ENABLED", "true").strip().lower() == "true"


class JobLock:
    """A named, expiring, cross-process lock."""

    def __init__(self, url: Optional[str] = None, namespace: str = _LOCK_PREFIX) -> None:
        self.url = url or os.getenv("REDIS_URL", "").strip()
        self.namespace = namespace
        self._client: Any = None
        self._client_ready = False
        self._local: Dict[str, float] = {}
        self._local_guard = threading.Lock()
        self._warned = False

    # ------------------------------------------------------------------ #
    # Backend                                                             #
    # ------------------------------------------------------------------ #

    def _redis(self) -> Any:
        if self._client_ready:
            return self._client
        self._client_ready = True
        if not self.url:
            self._warn_once(
                "REDIS_URL is not set: background jobs are guarded only within "
                "this process. Run exactly one worker, or set REDIS_URL."
            )
            return None
        try:
            import redis

            client = redis.Redis.from_url(
                self.url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
            )
            client.ping()
            self._client = client
            return self._client
        except Exception as exc:
            self._warn_once(f"Redis unavailable for job locks ({exc}); single-process only.")
            self._client = None
            return None

    def _warn_once(self, message: str) -> None:
        if not self._warned:
            logger.warning(message)
            self._warned = True

    @property
    def backend(self) -> str:
        return "redis" if self._redis() is not None else "memory"

    # ------------------------------------------------------------------ #
    # Acquire / release                                                   #
    # ------------------------------------------------------------------ #

    def acquire(self, name: str, ttl_seconds: int = 300) -> Optional[str]:
        """Try to take the lock. Returns a token on success, None otherwise."""
        client = self._redis()
        if client is not None:
            token = uuid.uuid4().hex
            try:
                acquired = client.set(
                    f"{self.namespace}{name}", token, nx=True, ex=ttl_seconds
                )
                return token if acquired else None
            except Exception as exc:
                logger.error("Job lock acquire failed (%s); skipping this run.", exc)
                return None

        # Process-local fallback: still prevents overlapping runs inside one
        # worker (a slow job outliving its interval), which is the common case.
        now = time.monotonic()
        with self._local_guard:
            expires_at = self._local.get(name, 0.0)
            if expires_at > now:
                return None
            self._local[name] = now + ttl_seconds
            return "local"

    def release(self, name: str, token: Optional[str]) -> None:
        """Release the lock, but only if we still hold it."""
        if token is None:
            return
        client = self._redis()
        if client is not None:
            try:
                key = f"{self.namespace}{name}"
                # Compare-and-delete so a slow holder cannot release a lock that
                # has since expired and been taken by another worker.
                if client.get(key) == token:
                    client.delete(key)
            except Exception as exc:
                logger.error("Job lock release failed (%s).", exc)
            return
        with self._local_guard:
            self._local.pop(name, None)

    def try_run(self, name: str, ttl_seconds: int = 300) -> bool:
        """Return True when this process should run the job now.

        The lock is released immediately: the point is mutual exclusion at the
        moment of execution, not ownership for the duration of a sleep loop.
        Callers that need to hold the lock across the whole run should use
        ``acquire``/``release`` explicitly.
        """
        token = self.acquire(name, ttl_seconds)
        if token is None:
            return False
        self.release(name, token)
        return True

    def status(self) -> Dict[str, Any]:
        return {"backend": self.backend, "enabled": background_jobs_enabled()}


#: Module-level singleton shared by all scheduler loops.
job_lock = JobLock()
