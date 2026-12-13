"""Connector health monitoring (Phase 10).

Runs health checks across registered connectors and aggregates the results.
Each connector's `health()` returns a `ConnectorHealth`; this manager collects
and summarizes them for the dashboard and the Planner Agent's selection logic.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

from connectors.models import ConnectorHealth


class ConnectorHealthManager:
    """Aggregates health checks for registered connectors.

    Single responsibility: health monitoring only.
    """

    def __init__(
        self,
        logger: Optional[logging.Logger] = None,
        timeout_seconds: float = 3.0,
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.timeout_seconds = timeout_seconds

    def check(self, name: str, health_fn: Callable[[], ConnectorHealth]) -> ConnectorHealth:
        """Run a single connector health check and return its result."""
        start = time.time()
        try:
            result = health_fn()
            result.latency_ms = (time.time() - start) * 1000.0
            return result
        except Exception as exc:
            self.logger.warning("Connector %s health check failed: %s", name, exc)
            return ConnectorHealth(
                connector=name,
                status="unhealthy",
                error=str(exc),
                latency_ms=(time.time() - start) * 1000.0,
            )

    def check_all(
        self,
        health_fns: Dict[str, Callable[[], ConnectorHealth]],
    ) -> List[ConnectorHealth]:
        """Run health checks across all connectors and return the results."""
        results: List[ConnectorHealth] = []
        for name, health_fn in health_fns.items():
            results.append(self.check(name, health_fn))
        return results

    def to_dicts(self, results: List[ConnectorHealth]) -> List[Dict[str, Any]]:
        """Return health results as serializable dicts."""
        return [r.to_dict() for r in results]

    def overall_status(self, results: List[ConnectorHealth]) -> str:
        """Return an aggregate status across connectors."""
        if not results:
            return "no_connectors"
        statuses = {r.status for r in results}
        if "unhealthy" in statuses:
            return "degraded"
        if "unconfigured" in statuses and statuses == {"unconfigured"}:
            return "unconfigured"
        return "healthy"
