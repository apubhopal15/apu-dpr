import unittest

from live_running.ai_supervisor.models import ActionRequest, ActionType
from live_running.ai_supervisor.policy import evaluate_action


def request(action_type):
    return ActionRequest(
        action_type=action_type,
        summary="test action",
        reason="unit test",
        affected_scope="test only",
    )


class ApprovalPolicyTests(unittest.TestCase):
    def test_read_only_monitoring_is_allowed_without_approval(self):
        result = evaluate_action(request(ActionType.READ_ONLY_MONITOR))
        self.assertTrue(result.allowed)
        self.assertFalse(result.requires_approval)
        self.assertFalse(result.requires_backup)

    def test_draft_preparation_is_allowed_without_submission(self):
        result = evaluate_action(request(ActionType.PREPARE_DRAFT))
        self.assertTrue(result.allowed)
        self.assertFalse(result.requires_approval)

    def test_code_change_is_blocked_without_explicit_approval(self):
        result = evaluate_action(request(ActionType.CODE_CHANGE))
        self.assertFalse(result.allowed)
        self.assertTrue(result.requires_approval)
        self.assertTrue(result.requires_backup)

    def test_deployment_is_blocked_without_explicit_approval(self):
        result = evaluate_action(request(ActionType.DEPLOYMENT))
        result = evaluate_action(request(ActionType.DEPLOYMENT))
        self.assertFalse(result.allowed)
        self.assertTrue(result.requires_backup)

    def test_external_submission_requires_explicit_approval(self):
        result = evaluate_action(request(ActionType.OFFICIAL_SUBMISSION))
        self.assertFalse(result.allowed)
        self.assertTrue(result.requires_approval)

    def test_approval_only_authorizes_policy_gate_not_execution(self):
        result = evaluate_action(
            request(ActionType.CONFIG_CHANGE),
            explicit_user_approval=True,
        )
        self.assertTrue(result.allowed)
        self.assertTrue(result.requires_backup)
        self.assertIn("Before execution", result.reason)


if __name__ == "__main__":
    unittest.main()
