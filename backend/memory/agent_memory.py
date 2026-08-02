from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class AgentStatus(Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RETRY = "RETRY"
    SKIPPED = "SKIPPED"


@dataclass
class AgentMemoryRecord:
    workflow_id: str
    agent_name: str
    start_time: datetime
    end_time: datetime
    status: AgentStatus
    confidence: Optional[float] = None
    reason: Optional[str] = None
    execution_time_ms: int = 0
    details: Dict[str, Any] = field(default_factory=dict)


class AgentMemory:
    """In-memory storage for agent execution records."""

    def __init__(self) -> None:
        self.records: List[AgentMemoryRecord] = []

    def record_step(
        self,
        workflow_id: str,
        agent_name: str,
        status: AgentStatus,
        start_time: datetime,
        end_time: datetime,
        confidence: Optional[float] = None,
        reason: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> AgentMemoryRecord:
        execution_time_ms = int((end_time - start_time).total_seconds() * 1000)
        record = AgentMemoryRecord(
            workflow_id=workflow_id,
            agent_name=agent_name,
            start_time=start_time,
            end_time=end_time,
            status=status,
            confidence=confidence,
            reason=reason,
            execution_time_ms=execution_time_ms,
            details=details or {},
        )
        self.records.append(record)
        return record

    def get_records(self, workflow_id: Optional[str] = None) -> List[AgentMemoryRecord]:
        if workflow_id is None:
            return list(self.records)
        return [record for record in self.records if record.workflow_id == workflow_id]
