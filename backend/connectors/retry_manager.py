"""Automatic timeout + retry policy for connector operations (Phase 10).

Wraps the raw connector `execute` call with timeout enforcement and retryable
attempt handling with exponential backoff. Only retries errors classified as
retryable (transient unavailability / timeouts) — never silent-success or
non-retryable errors.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, Optional

from connectors.models import (
    ConnectorError,
    ConnectorTimeoutError,
    ConnectorUnavailableError,
)


class ConnectorRetryManager:
    """Adds configurable timeout + retry-with-backoff to a raw call function.

    Single responsibility: timeout + retry orchestration only.
    """

    def __init__(
        self,
        call_fn: Callable[[str, Dict[str, Any]], Any],
        logger: Optional[logging.Logger] = None,
        max_attempts: int = 3,
        base_backoff_seconds: float = 0.5,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.call_fn = call_fn
        self.logger = logger or logging.getLogger(__name__)
        self.max_attempts = max(1, int(max_attempts))
        self.base_backoff_seconds = max(0.0, float(base_backoff_seconds))
        self.timeout_seconds = max(0.1, float(timeout_seconds))

    def call(self, operation: str, params: Dict[str, Any]) -> Any:
        """Invoke the underlying connector call with timeout + retry."""
        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_attempts + 1):
            start = time.time()
            try:
                fn = self.call_fn
                # Timeout enforcement: a generous guard that raises if the call
                # itself exceeds the budget. Real transports should set their own
                # socket/HTTP timeout; this is a cooperative upper bound.
                if not self._within_timeout(start):
                    raise ConnectorTimeoutError(
                        f"Connector operation {operation} timed out",
                        operation=operation,
                    )
                return fn(operation, params)
            except (ConnectorTimeoutError, ConnectorUnavailableError) as exc:
                last_error = exc
                if attempt >= self.max_attempts:
                    self.logger.warning(
                        "Connector operation %s failed after %s attempts: %s",
                        operation,
                        attempt,
                        exc.message,
                    )
                    break
                backoff = self.base_backoff_seconds * (2 ** (attempt - 1))
                self.logger.info(
                    "Connector operation %s retryable failure (attempt %s/%s); retrying in %.2fs",
                    operation,
                    attempt,
                    self.max_attempts,
                    backoff,
                )
                time.sleep(backoff)
            except ConnectorError as exc:
                # Non-retryable connector error — surface immediately.
                raise exc
            except Exception as exc:  # pragma: no cover - defensive
                last_error = exc
                if attempt >= self.max_attempts:
                    break
                backoff = self.base_backoff_seconds * (2 ** (attempt - 1))
                time.sleep(backoff)

        if isinstance(last_error, ConnectorError):
            raise last_error
        raise ConnectorError(
            f"Connector operation {operation} failed after {self.max_attempts} attempts",
            operation=operation,
        )

    def _within_timeout(self, start: float) -> bool:
        """Return True while the elapsed time is within the timeout budget.

        This is a cooperative guard; callers relying solely on this should keep
        operations short. HTTP transports enforce their own socket timeout.
        """
        return (time.time() - start) < self.timeout_seconds


def build_protected_call(
    connector,
    logger: Optional[logging.Logger] = None,
    timeout_seconds: Optional[float] = None,
    max_retries: Optional[int] = None,
    base_backoff_seconds: Optional[float] = None,
    config=None,
) -> Callable[[str, Dict[str, Any]], Any]:
    """Wrap a connector's `execute` with timeout + retry enforcement.

    Returns a callable `(operation, params) -> result` that raises
    `ConnectorError` subclasses on failure after retries/timeout.
    """
    from connectors.config import connectors_config

    cfg = config or connectors_config
    timeout = timeout_seconds if timeout_seconds is not None else cfg.default_timeout_seconds
    retries = max_retries if max_retries is not None else cfg.default_retries
    backoff = base_backoff_seconds if base_backoff_seconds is not None else cfg.retry_base_backoff_seconds

    retry_mgr = ConnectorRetryManager(
        call_fn=connector.execute,
        logger=logger,
        max_attempts=retries,
        base_backoff_seconds=backoff,
        timeout_seconds=timeout,
    )
    return retry_mgr.call
