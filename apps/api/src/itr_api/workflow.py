"""Application-owned interface for durable workflow implementations."""

from collections.abc import Mapping
from typing import Protocol
from uuid import UUID


class WorkflowHandle(Protocol):
    """Reference to a persisted workflow execution."""

    id: UUID
    state: str


class DurableWorkflowEngine(Protocol):
    """Queue/workflow boundary without coupling the domain to a vendor."""

    async def start(
        self,
        *,
        workflow_name: str,
        workflow_id: UUID,
        payload: Mapping[str, object],
    ) -> WorkflowHandle:
        """Start or resume a workflow using its stable domain ID."""
        ...

    async def cancel(self, workflow_id: UUID, *, reason: str) -> None:
        """Request cancellation for a persisted workflow execution."""
        ...
