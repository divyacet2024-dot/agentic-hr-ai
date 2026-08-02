from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class WorkflowStatus(Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    RUNNING = "RUNNING"
    SKIPPED = "SKIPPED"


@dataclass
class WorkflowState:
    workflow_id: str
    current_step: Optional[str] = None
    completed_steps: List[str] = field(default_factory=list)
    pending_steps: List[str] = field(default_factory=list)
    failed_steps: List[str] = field(default_factory=list)
    overall_status: WorkflowStatus = WorkflowStatus.RUNNING
    details: Dict[str, Any] = field(default_factory=dict)

    def start_step(self, step_name: str) -> None:
        self.current_step = step_name
        if step_name in self.pending_steps:
            self.pending_steps.remove(step_name)

    def complete_step(self, step_name: str) -> None:
        if step_name not in self.completed_steps:
            self.completed_steps.append(step_name)
        if self.current_step == step_name:
            self.current_step = None

    def fail_step(self, step_name: str) -> None:
        if step_name not in self.failed_steps:
            self.failed_steps.append(step_name)
        self.current_step = None
        self.overall_status = WorkflowStatus.FAILED

    def skip_step(self, step_name: str) -> None:
        if step_name not in self.completed_steps:
            self.completed_steps.append(step_name)
        if self.current_step == step_name:
            self.current_step = None

    def set_pending_steps(self, steps: List[str]) -> None:
        self.pending_steps = list(steps)

    def set_success(self) -> None:
        self.overall_status = WorkflowStatus.SUCCESS

    def set_failed(self) -> None:
        self.overall_status = WorkflowStatus.FAILED

    def get_summary(self) -> Dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "current_step": self.current_step,
            "completed_steps": self.completed_steps,
            "pending_steps": self.pending_steps,
            "failed_steps": self.failed_steps,
            "overall_status": self.overall_status.value,
            "details": self.details,
        }
