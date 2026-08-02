"""
WorkflowManager - Manages recruitment workflow state and SSE event emission.

Responsibilities:
- Manage recruitment workflow state
- Coordinate AgentOrchestrator and existing agents
- Track current workflow stage
- Emit SSE progress events
- Store waiting-for-confirmation state
- Resume workflow only after HR confirmation
- Prevent automatic interview scheduling
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


class WorkflowStage(Enum):
    """Enumeration of workflow stages for the recruitment pipeline."""
    IDLE = "idle"
    UNDERSTANDING_REQUIREMENTS = "understanding_requirements"
    SEARCHING_APPLICANTS = "searching_applicants"
    MATCHING_RESUMES = "matching_resumes"
    RANKING_CANDIDATES = "ranking_candidates"
    EXPLAINING_CANDIDATE_SELECTION = "explaining_candidate_selection"
    SHORTLISTED_CANDIDATES_READY = "shortlisted_candidates_ready"
    WAITING_FOR_HR_CONFIRMATION = "waiting_for_hr_confirmation"
    SCHEDULING_INTERVIEWS = "scheduling_interviews"
    SENDING_EMAILS = "sending_emails"
    TRIGGERING_VOICE_CALLS = "triggering_voice_calls"
    UPDATING_DASHBOARD = "updating_dashboard"
    EXPORTING_REPORTS = "exporting_reports"
    COMPLETED = "completed"
    ERROR = "error"


@dataclass
class WorkflowState:
    """Represents the current state of a recruitment workflow."""
    workflow_id: str
    current_stage: WorkflowStage = WorkflowStage.IDLE
    completed_stages: List[WorkflowStage] = field(default_factory=list)
    shortlist_data: Optional[Dict[str, Any]] = None
    awaiting_confirmation: bool = False
    hr_confirmed: bool = False
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


def sse_event(event_type: str, data: Any) -> str:
    """Format an SSE event frame.
    
    Args:
        event_type: The type of event (e.g., 'understanding_requirements')
        data: The data payload to send
        
    Returns:
        Formatted SSE event string
    """
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


class WorkflowManager:
    """Manages the recruitment workflow state and coordinates agents.
    
    This service:
    - Tracks the current workflow stage
    - Emits SSE progress events
    - Pauses after shortlist generation for HR confirmation
    - Only resumes after explicit HR confirmation
    - Prevents automatic interview scheduling
    """
    
    def __init__(
        self,
        workflow_id: Optional[str] = None,
        logger: Optional[logging.Logger] = None
    ) -> None:
        import uuid
        self.workflow_id = workflow_id or str(uuid.uuid4())
        self.logger = logger or logging.getLogger(__name__)
        self.state = WorkflowState(workflow_id=self.workflow_id)
        self._confirmation_callback: Optional[Callable[[], None]] = None
    
    def get_state(self) -> WorkflowState:
        """Get the current workflow state."""
        return self.state
    
    def set_stage(self, stage: WorkflowStage) -> None:
        """Update the current stage and track completed stages."""
        if self.state.current_stage != WorkflowStage.IDLE:
            if self.state.current_stage not in self.state.completed_stages:
                self.state.completed_stages.append(self.state.current_stage)
        self.state.current_stage = stage
        self.logger.info(f"Workflow {self.workflow_id} advanced to stage: {stage.value}")
    
    def set_shortlist_data(self, data: Dict[str, Any]) -> None:
        """Store shortlist data and enter waiting-for-confirmation state."""
        self.state.shortlist_data = data
        self.state.awaiting_confirmation = True
        self.set_stage(WorkflowStage.WAITING_FOR_HR_CONFIRMATION)
    
    def confirm_hr_approval(self) -> bool:
        """Mark HR confirmation as received.
        
        Returns:
            True if confirmation was successfully recorded, False if no confirmation was pending.
        """
        if not self.state.awaiting_confirmation:
            self.logger.warning(f"Workflow {self.workflow_id}: No confirmation pending")
            return False
        
        self.state.hr_confirmed = True
        self.state.awaiting_confirmation = False
        self.logger.info(f"Workflow {self.workflow_id}: HR confirmation received")
        return True
    
    def set_error(self, message: str) -> None:
        """Set error state."""
        self.state.error_message = message
        self.set_stage(WorkflowStage.ERROR)
    
    def is_awaiting_confirmation(self) -> bool:
        """Check if workflow is waiting for HR confirmation."""
        return self.state.awaiting_confirmation
    
    def can_proceed_to_post_shortlist(self) -> bool:
        """Check if workflow can proceed to post-shortlist actions."""
        return (
            self.state.hr_confirmed and 
            self.state.current_stage == WorkflowStage.WAITING_FOR_HR_CONFIRMATION
        )
    
    # SSE Event Emitters
    
    def emit_understanding_requirements(self, status: str = "running") -> str:
        """Emit understanding_requirements event."""
        self.set_stage(WorkflowStage.UNDERSTANDING_REQUIREMENTS)
        return sse_event("understanding_requirements", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_searching_applicants(self, status: str = "running") -> str:
        """Emit searching_applicants event."""
        self.set_stage(WorkflowStage.SEARCHING_APPLICANTS)
        return sse_event("searching_applicants", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_matching_resumes(self, status: str = "running") -> str:
        """Emit matching_resumes event."""
        self.set_stage(WorkflowStage.MATCHING_RESUMES)
        return sse_event("matching_resumes", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_ranking_candidates(self, status: str = "running") -> str:
        """Emit ranking_candidates event."""
        self.set_stage(WorkflowStage.RANKING_CANDIDATES)
        return sse_event("ranking_candidates", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_explaining_candidate_selection(self, status: str = "running") -> str:
        """Emit explaining_candidate_selection event."""
        self.set_stage(WorkflowStage.EXPLAINING_CANDIDATE_SELECTION)
        return sse_event("explaining_candidate_selection", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_shortlisted_candidates_ready(self, data: Dict[str, Any]) -> str:
        """Emit shortlisted_candidates_ready event."""
        self.set_shortlist_data(data)
        return sse_event("shortlisted_candidates_ready", {
            "status": "done",
            "workflow_id": self.workflow_id,
            **data
        })
    
    def emit_waiting_for_hr_confirmation(self) -> str:
        """Emit waiting_for_hr_confirmation event."""
        return sse_event("waiting_for_hr_confirmation", {
            "message": "Shortlist is ready. Please confirm to proceed with interviews, emails, voice calls, and report export.",
            "workflow_id": self.workflow_id,
            "eligible_candidates": self.state.shortlist_data.get("eligible_candidates", 0) if self.state.shortlist_data else 0
        })
    
    def emit_scheduling_interviews(self, status: str = "running") -> str:
        """Emit scheduling_interviews event."""
        self.set_stage(WorkflowStage.SCHEDULING_INTERVIEWS)
        return sse_event("scheduling_interviews", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_sending_emails(self, status: str = "running") -> str:
        """Emit sending_emails event."""
        self.set_stage(WorkflowStage.SENDING_EMAILS)
        return sse_event("sending_emails", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_triggering_voice_calls(self, status: str = "running") -> str:
        """Emit triggering_voice_calls event."""
        self.set_stage(WorkflowStage.TRIGGERING_VOICE_CALLS)
        return sse_event("triggering_voice_calls", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_updating_dashboard(self, status: str = "running") -> str:
        """Emit updating_dashboard event."""
        self.set_stage(WorkflowStage.UPDATING_DASHBOARD)
        return sse_event("updating_dashboard", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_exporting_reports(self, status: str = "running") -> str:
        """Emit exporting_reports event."""
        self.set_stage(WorkflowStage.EXPORTING_REPORTS)
        return sse_event("exporting_reports", {
            "status": status,
            "workflow_id": self.workflow_id
        })
    
    def emit_completed(self, data: Optional[Dict[str, Any]] = None) -> str:
        """Emit workflow completion event."""
        self.set_stage(WorkflowStage.COMPLETED)
        return sse_event("completed", {
            "status": "done",
            "workflow_id": self.workflow_id,
            **(data or {})
        })
    
    def emit_error(self, message: str) -> str:
        """Emit error event."""
        self.set_error(message)
        return sse_event("error", {
            "message": message,
            "workflow_id": self.workflow_id
        })


# Singleton registry for active workflows
_active_workflows: Dict[str, WorkflowManager] = {}


def get_workflow(workflow_id: str) -> Optional[WorkflowManager]:
    """Get an active workflow by ID."""
    return _active_workflows.get(workflow_id)


def create_workflow(workflow_id: Optional[str] = None, logger: Optional[logging.Logger] = None) -> WorkflowManager:
    """Create and register a new workflow."""
    workflow = WorkflowManager(workflow_id, logger)
    _active_workflows[workflow.workflow_id] = workflow
    return workflow


def remove_workflow(workflow_id: str) -> None:
    """Remove a completed workflow from the registry."""
    if workflow_id in _active_workflows:
        del _active_workflows[workflow_id]