"""Append-only telemetry event store for the Analytics Dashboard (Phase 8).

Records lightweight, additive telemetry events (recruiter activity, voice AI
usage, workflow completions, RAG queries, etc.) so the analytics dashboard can
render real-time and historical metrics without touching existing business
logic.

The store is intentionally simple and dependency-free: a JSON-file append-only
log (matching the project's existing lightweight persistence pattern). It is
safe to call from any agent/service; it never raises on write failures.

Single responsibility (SOLID): telemetry persistence + simple aggregation ONLY.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

_DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "analytics_store"


def _deep_copy(value: Any) -> Any:
    """Return a JSON-safe deep copy (fallback to identity on failure)."""
    try:
        return json.loads(json.dumps(value, default=str))
    except Exception:
        return value


class EventStore:
    """Append-only JSON telemetry event store.

    Each event is a dict with at least:
      - event_id: unique id
      - type: event type (e.g. "recruiter.activity", "voice.usage", "workflow.completed", "rag.query")
      - timestamp: epoch seconds
      - payload: arbitrary event data
    """

    def __init__(
        self,
        store_root: Optional[Path] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.store_root = Path(store_root) if store_root else _DEFAULT_ROOT
        self.logger = logger or logging.getLogger(__name__)
        self._lock = threading.Lock()
        self.store_root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ #
    # Path helpers                                                        #
    # ------------------------------------------------------------------ #

    def _log_path(self) -> Path:
        # One file per day keeps the log small and easy to prune.
        day = time.strftime("%Y-%m-%d")
        return self.store_root / f"events-{day}.jsonl"

    # ------------------------------------------------------------------ #
    # Public API                                                          #
    # ------------------------------------------------------------------ #

    def record_event(
        self,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
        timestamp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Append a single telemetry event to the daily log.

        Args:
            event_type: A dot-separated type (e.g. "recruiter.activity").
            payload: Optional event data (must be JSON-serializable).
            timestamp: Optional epoch seconds (defaults to now).

        Returns:
            The stored event dict (including the assigned event_id).
        """
        event = {
            "event_id": uuid.uuid4().hex,
            "type": event_type,
            "timestamp": timestamp if timestamp is not None else time.time(),
            "payload": _deep_copy(payload or {}),
        }
        try:
            with self._lock:
                path = self._log_path()
                line = json.dumps(event, ensure_ascii=False)
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
        except Exception as exc:
            # Telemetry must never break the caller.
            self.logger.warning("EventStore write failed for %s: %s", event_type, exc)
        return event

    def query_events(
        self,
        event_type: Optional[str] = None,
        since: Optional[float] = None,
        until: Optional[float] = None,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """Return events matching the given filters (most recent first).

        Args:
            event_type: Optional exact-match filter on event type.
            since: Optional lower-bound epoch timestamp (inclusive).
            until: Optional upper-bound epoch timestamp (inclusive).
            limit: Max number of events to return (most recent first).

        Returns:
            A list of event dicts.
        """
        events: List[Dict[str, Any]] = []
        try:
            for path in sorted(self.store_root.glob("events-*.jsonl")):
                with path.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except Exception:
                            continue
                        if event_type and event.get("type") != event_type:
                            continue
                        ts = event.get("timestamp", 0)
                        if since is not None and ts < since:
                            continue
                        if until is not None and ts > until:
                            continue
                        events.append(event)
        except Exception as exc:
            self.logger.warning("EventStore read failed: %s", exc)

        events.sort(key=lambda e: e.get("timestamp", 0), reverse=True)
        return events[:limit]

    def count_events(
        self,
        event_type: Optional[str] = None,
        since: Optional[float] = None,
    ) -> int:
        """Count events matching the given filters."""
        return len(self.query_events(event_type=event_type, since=since, limit=10_000_000))

    def aggregate_by(self, key: str, event_type: Optional[str] = None) -> Dict[str, int]:
        """Aggregate events by the value of a payload key.

        Args:
            key: The payload key to group by (e.g. "recruiter", "department").
            event_type: Optional filter on event type.

        Returns:
            A dict mapping distinct key values to their occurrence counts.
        """
        counts: Dict[str, int] = {}
        for event in self.query_events(event_type=event_type, limit=10_000_000):
            value = (event.get("payload") or {}).get(key)
            if value is None:
                continue
            label = str(value)
            counts[label] = counts.get(label, 0) + 1
        return counts

    def summary(self) -> Dict[str, Any]:
        """Return a compact summary of recorded events."""
        records = self.query_events(limit=10_000_000)
        by_type: Dict[str, int] = {}
        for event in records:
            etype = event.get("type", "unknown")
            by_type[etype] = by_type.get(etype, 0) + 1
        return {
            "total_events": len(records),
            "by_type": by_type,
            "store_root": str(self.store_root),
        }


# Module-level singleton so the whole app shares one event store.
event_store = EventStore()
