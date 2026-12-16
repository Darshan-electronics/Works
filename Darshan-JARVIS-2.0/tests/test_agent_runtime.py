import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import agent_runtime as agent


class AgentRuntimeTests(unittest.TestCase):
    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(agent, "WORKSPACE", Path(temp)):
                with self.assertRaisesRegex(ValueError, "outside"):
                    agent._safe_workspace_path("../.env")

    def test_workspace_list_stays_inside_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "notes.txt").write_text("hello", encoding="utf-8")
            with patch.object(agent, "WORKSPACE", root):
                result = agent._execute_registered("list_workspace", {"path": "."})
            self.assertTrue(result["ok"])
            self.assertEqual(result["items"][0]["name"], "notes.txt")

    def test_workspace_read_is_text_only_and_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "notes.txt").write_text("safe text", encoding="utf-8")
            with patch.object(agent, "WORKSPACE", root):
                result = agent._execute_registered("read_workspace_file", {"path": "notes.txt"})
            self.assertEqual(result["content"], "safe text")

    def test_unknown_diagnostic_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "not approved"):
            agent._validate_plan({
                "tool": "terminal_diagnostic",
                "arguments": {"diagnostic": "rm_everything"},
                "reason": "",
            })

    def test_unexpected_model_arguments_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unexpected"):
            agent._validate_plan({
                "tool": "terminal_diagnostic",
                "arguments": {"diagnostic": "system_info", "command": "rm -rf /"},
                "reason": "",
            })

    def test_terminal_command_uses_fixed_args_without_shell(self):
        fake = type("Result", (), {"returncode": 0, "stdout": "Linux\n", "stderr": ""})()
        with patch.object(agent.subprocess, "run", return_value=fake) as run:
            result = agent._execute_registered("terminal_diagnostic", {"diagnostic": "system_info"})
        self.assertTrue(result["ok"])
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["uname", "-a"])
        self.assertIs(kwargs["shell"], False)

    def test_medium_risk_action_requires_single_use_approval(self):
        plan_id = agent._save_pending("run_project_tests", {}, "Test suite execution", "Run project tests", "MEDIUM")
        cancelled = agent.execute_approved_plan(plan_id, False)
        self.assertEqual(cancelled["status"], "cancelled")
        # A denied plan is consumed; it cannot be replayed.
        with self.assertRaisesRegex(ValueError, "expired or was already used"):
            agent.execute_approved_plan(plan_id, True)

    def test_plan_parser_accepts_plain_json(self):
        value = agent._parse_json_object('{"tool":"system_status","arguments":{},"reason":"status"}')
        self.assertEqual(value["tool"], "system_status")

    def test_common_read_only_command_routes_without_model(self):
        plan = agent._quick_plan("please show installed ollama models")
        self.assertEqual(plan["tool"], "terminal_diagnostic")
        self.assertEqual(plan["arguments"]["diagnostic"], "ollama_models")

    def test_explicit_research_routes_to_public_web_search(self):
        plan = agent._quick_plan("research latest semiconductor packaging trends")
        self.assertEqual(plan["tool"], "web_research")
        self.assertIn("semiconductor packaging trends", plan["arguments"]["query"])

    def test_google_phrase_routes_to_public_web_research(self):
        plan = agent._quick_plan("google latest EDA open source releases")
        self.assertEqual(plan["tool"], "web_research")
        self.assertIn("EDA open source releases", plan["arguments"]["query"])

    def test_open_google_browser_requires_approval(self):
        import asyncio
        plan = agent._quick_plan("open google for STM32 CAN bus examples")
        self.assertEqual(plan["tool"], "open_google_search")
        result = asyncio.run(agent.handle_request("open google for STM32 CAN bus examples"))
        self.assertEqual(result["status"], "approval_required")
        self.assertIn("Google Search", result["preview"])
        cancelled = agent.execute_approved_plan(result["plan_id"], False)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_fix_yourself_request_routes_to_project_engineer(self):
        plan = agent._quick_plan(
            "I give you permission to fix yourself and all the bugs and places you can improve"
        )
        self.assertEqual(plan["tool"], "project_engineer")
        self.assertIn("fix yourself", plan["arguments"]["request"])

    def test_natural_debug_phrases_route_to_project_engineer(self):
        for request in (
            "There is some error in the JARVIS project",
            "Please debug the voice recognition code",
            "Change the master code to fix this bug",
            "The app is not working, find and repair the error",
        ):
            with self.subTest(request=request):
                plan = agent._quick_plan(request)
                self.assertIsNotNone(plan)
                self.assertEqual(plan["tool"], "project_engineer")
                self.assertEqual(plan["arguments"]["request"], request)

    def test_project_engineer_plan_requires_a_concrete_request(self):
        with self.assertRaisesRegex(ValueError, "exact error"):
            agent._validate_plan({
                "tool": "project_engineer",
                "arguments": {},
                "reason": "debug project",
            })

    def test_project_engineer_request_requires_approval_before_patch(self):
        import asyncio
        from unittest.mock import AsyncMock, patch

        proposal = {
            "status": "patch_ready",
            "message": "Inspected 40 source files and prepared a repair.",
            "preview": "Unified diff: app/main.py",
            "report": {"source_file_count": 40, "context_paths": ["app/main.py"]},
            "patches": [{"path": "app/main.py", "content": "new", "original_content": "old"}],
        }
        with patch("app.services.project_engineer.prepare_repair", new=AsyncMock(return_value=proposal)):
            result = asyncio.run(agent.handle_request("fix the error in the project"))
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(result["risk"], "HIGH")
        self.assertIn("Unified diff", result["preview"])
        cancelled = agent.execute_approved_plan(result["plan_id"], False)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_self_audit_action_is_approval_gated(self):
        import asyncio
        result = asyncio.run(agent.handle_request("audit yourself and find bugs"))
        self.assertEqual(result["status"], "approval_required")
        self.assertIn("No files are modified", result["preview"])
        cancelled = agent.execute_approved_plan(result["plan_id"], False)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_test_execution_requires_approval_and_shows_preview(self):
        import asyncio
        result = asyncio.run(agent.handle_request("run tests"))
        self.assertEqual(result["status"], "approval_required")
        self.assertIn("python -m unittest", result["preview"])
        cancelled = agent.execute_approved_plan(result["plan_id"], False)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_list_workspace_is_low_risk_and_executes(self):
        import asyncio
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "sample.txt").write_text("sample", encoding="utf-8")
            with patch.object(agent, "WORKSPACE", root):
                result = asyncio.run(agent.handle_request("list files"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["items"][0]["name"], "sample.txt")


if __name__ == "__main__":
    unittest.main()
