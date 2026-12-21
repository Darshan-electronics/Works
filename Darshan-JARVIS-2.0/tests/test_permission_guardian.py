import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import agent_runtime
from app.services import permission_guardian


class PermissionGuardianTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.event_dir = root / "data"
        self.event_path = self.event_dir / "permission_guardian.jsonl"
        self.dir_patch = patch.object(permission_guardian, "EVENT_DIR", self.event_dir)
        self.path_patch = patch.object(permission_guardian, "EVENT_PATH", self.event_path)
        self.dir_patch.start()
        self.path_patch.start()
        with agent_runtime._PENDING_LOCK:
            agent_runtime._PENDING.clear()

    def tearDown(self):
        with agent_runtime._PENDING_LOCK:
            agent_runtime._PENDING.clear()
        self.path_patch.stop()
        self.dir_patch.stop()
        self.temp.cleanup()

    def test_permission_request_is_visible_and_logged_without_tool_arguments(self):
        plan_id = agent_runtime._save_pending(
            "open_application",
            {"application": "terminal"},
            "Open the terminal at user request",
            "Application: terminal",
            "MEDIUM",
        )
        pending = agent_runtime.pending_permissions()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["plan_id"], plan_id)
        self.assertEqual(pending[0]["tool"], "open_application")

        events = permission_guardian.recent_events()
        self.assertEqual(events[0]["event"], "permission_requested")
        self.assertEqual(events[0]["request_id"], plan_id)
        self.assertNotIn("arguments", events[0])

    def test_rejection_is_logged_and_consumes_the_request(self):
        plan_id = agent_runtime._save_pending(
            "run_project_tests", {}, "Run tests", "python -m unittest", "MEDIUM"
        )
        result = agent_runtime.execute_approved_plan(plan_id, False)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(agent_runtime.pending_permissions(), [])
        events = permission_guardian.recent_events()
        self.assertEqual(events[0]["event"], "permission_decided")
        self.assertEqual(events[0]["outcome"], "REJECTED")

    def test_expired_request_is_removed_and_logged(self):
        plan_id = agent_runtime._save_pending(
            "run_project_tests", {}, "Run tests", "python -m unittest", "MEDIUM"
        )
        with agent_runtime._PENDING_LOCK:
            agent_runtime._PENDING[plan_id]["created_at"] -= agent_runtime.PLAN_TTL_SECONDS + 1
        self.assertEqual(agent_runtime.pending_permissions(), [])
        events = permission_guardian.recent_events()
        self.assertEqual(events[0]["outcome"], "EXPIRED")


if __name__ == "__main__":
    unittest.main()
