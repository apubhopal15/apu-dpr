"""Permission gate. This module does not execute actions or access production."""
from dataclasses import dataclass

from .models import ActionRequest, ActionType


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    requires_backup: bool
    reason: str


_MUTATING_OR_EXTERNAL = {
    ActionType.OFFICIAL_SUBMISSION,
    ActionType.CODE_CHANGE,
    ActionType.CONFIG_CHANGE,
    ActionType.DATA_MUTATION,
    ActionType.SERVER_OPERATION,
    ActionType.DEPLOYMENT,
}


def evaluate_action(
    request: ActionRequest,
    *,
    explicit_user_approval: bool = False,
) -> PolicyDecision:
    """Evaluate permission only; never performs the requested action.

    Read-only monitoring, analysis, and draft preparation can proceed.
    Any external submission or state-changing operation requires an
    explicit approval for that specific action. A generic prior approval
    or silence must not be treated as consent.
    """
    if request.action_type in _MUTATING_OR_EXTERNAL:
        if not explicit_user_approval:
            return PolicyDecision(
                allowed=False,
                requires_approval=True,
                requires_backup=request.action_type in {
                    ActionType.CODE_CHANGE,
                    ActionType.CONFIG_CHANGE,
                    ActionType.DATA_MUTATION,
                    ActionType.SERVER_OPERATION,
                    ActionType.DEPLOYMENT,
                },
                reason=(
                    "Blocked: explicit user approval for this specific action "
                    "is required. No change or submission has been performed."
                ),
            )
        return PolicyDecision(
            allowed=True,
            requires_approval=True,
            requires_backup=request.action_type in {
                ActionType.CODE_CHANGE,
                ActionType.CONFIG_CHANGE,
                ActionType.DATA_MUTATION,
                ActionType.SERVER_OPERATION,
                ActionType.DEPLOYMENT,
            },
            reason=(
                "Approval flag supplied. Before execution, verify the approval "
                "scope, create the required backup, and run validation."
            ),
        )

    return PolicyDecision(
        allowed=True,
        requires_approval=False,
        requires_backup=False,
        reason="Read-only or draft-only action; no production state change is authorized.",
    )
