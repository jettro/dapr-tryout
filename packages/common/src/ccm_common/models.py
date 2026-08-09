"""Domain models shared across the case management services."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid4().hex[:12]


class CaseChannel(StrEnum):
    """How a case entered the system."""

    MAIL = "mail"
    API = "api"
    FRONTEND = "frontend"


class CaseStatus(StrEnum):
    """Lifecycle status of a case, driven by the Dapr Workflow."""

    RECEIVED = "received"
    TRIAGING = "triaging"
    TRIAGED = "triaged"
    ROUTED = "routed"
    RESOLVED = "resolved"
    FAILED = "failed"


class CasePriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class CaseCreate(BaseModel):
    """Payload accepted from any intake channel."""

    subject: str = Field(..., min_length=1, max_length=200)
    body: str = Field(default="", max_length=10000)
    channel: CaseChannel = CaseChannel.API
    reporter: str | None = Field(default=None, max_length=200)
    metadata: dict[str, str] = Field(default_factory=dict)


class IntakeEvent(BaseModel):
    """Event published to the intake topic; consumed by the case-service."""

    case_id: str = Field(default_factory=_new_id)
    subject: str
    body: str = ""
    channel: CaseChannel = CaseChannel.API
    reporter: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    received_at: datetime = Field(default_factory=_now)


class TriageResult(BaseModel):
    """Structured output produced by the agent (LLM) triage step."""

    category: str
    priority: CasePriority
    summary: str
    suggested_team: str
    suggested_reply: str
    requires_human: bool = False
    tags: list[str] = Field(default_factory=list)


class Case(BaseModel):
    """The persisted case aggregate, stored in the Dapr state store."""

    case_id: str = Field(default_factory=_new_id)
    subject: str
    body: str = ""
    channel: CaseChannel = CaseChannel.API
    reporter: str | None = None
    status: CaseStatus = CaseStatus.RECEIVED
    metadata: dict[str, str] = Field(default_factory=dict)
    triage: TriageResult | None = None
    assigned_team: str | None = None
    history: list[str] = Field(default_factory=list)
    workflow_instance_id: str | None = None
    received_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

    def log(self, message: str) -> None:
        """Append a timestamped entry to the case history and bump updated_at."""
        stamp = _now()
        self.updated_at = stamp
        self.history.append(f"{stamp.isoformat()} | {message}")

    @classmethod
    def from_intake(cls, event: IntakeEvent) -> Case:
        case = cls(
            case_id=event.case_id,
            subject=event.subject,
            body=event.body,
            channel=event.channel,
            reporter=event.reporter,
            metadata=event.metadata,
            received_at=event.received_at,
        )
        case.log(f"Case received via {event.channel}")
        return case
