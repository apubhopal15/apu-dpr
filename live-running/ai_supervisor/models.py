"""Small, dependency-free data models for the APU AI Master Supervisor scaffold."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ActionType(str, Enum):
    READ_ONLY_MONITOR = "read_only_monitor"
    ANALYSE = "analyse"
    PREPARE_DRAFT = "prepare_draft"
    OFFICIAL_SUBMISSION = "official_submission"
    CODE_CHANGE = "code_change"
    CONFIG_CHANGE = "config_change"
    DATA_MUTATION = "data_mutation"
    SERVER_OPERATION = "server_operation"
    DEPLOYMENT = "deployment"


class ActionStatus(str, Enum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"
    VERIFIED = "verified"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


@dataclass(frozen=True)
class ActionRequest:
    action_type: ActionType
    summary: str
    reason: str
    affected_scope: str
    risk: str = "not_assessed"
    backup_required: bool = False
    rollback_plan: str = ""


@dataclass
class AuditEvent:
    action_id: str
    status: ActionStatus
    detail: str
    actor: str
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    metadata: dict[str, Any] = field(default_factory=dict)
