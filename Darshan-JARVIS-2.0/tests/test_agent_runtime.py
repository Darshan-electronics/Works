import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import agent_runtime as agent


class AgentRuntimeTests(unittest.TestCase):
    def test_quick_plan_routes_whatsapp_message_to_saved_contact_approval_flow(self):
        plan = agent._quick_plan("open whatsapp and message Mr Ram 'OK, I will call you.'")
        self.assertEqual(plan["tool"], "prepare_message")
        self.assertEqual(plan["arguments"]["provider"], "whatsapp")
        self.assertEqual(plan["arguments"]["contact"], "Mr Ram")
        self.assertEqual(plan["arguments"]["message"], "OK, I will call you.")

    def test_quick_plan_extracts_message_text_without_rewriting_it(self):
        exact_text = "I am in class. I will reply after 3 PM."
        plan = agent._quick_plan(f'message Asha "{exact_text}"')
        self.assertEqual(plan["tool"], "prepare_message")
        self.assertEqual(plan["arguments"]["provider"], "auto")
        self.assertEqual(plan["arguments"]["message"], exact_text)

    def test_prepare_message_validator_rejects_unregistered_provider(self):
        with self.assertRaisesRegex(ValueError, "supported messaging provider"):
            agent._validate_plan({
                "tool": "prepare_message",
                "arguments": {"provider": "personal-account-scraper", "contact": "Ram", "message": "Hi"},
                "reason": "",
            })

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

    def test_terminal_launch_prefers_ptyxis_on_rocky_linux_10(self):
        with patch.object(agent.shutil, "which", side_effect=lambda name: "/usr/bin/ptyxis" if name == "ptyxis" else None):
            with patch.object(agent.subprocess, "Popen") as popen:
                result = agent._execute_registered("open_application", {"application": "terminal"})
        self.assertTrue(result["ok"])
        args = popen.call_args.args[0]
        self.assertEqual(args, ["/usr/bin/ptyxis"])

    def test_terminal_launch_falls_back_when_ptyxis_is_not_installed(self):
        def resolve(name):
            return "/usr/bin/kgx" if name == "kgx" else None
        with patch.object(agent.shutil, "which", side_effect=resolve):
            with patch.object(agent.subprocess, "Popen") as popen:
                result = agent._execute_registered("open_application", {"application": "terminal"})
        self.assertTrue(result["ok"])
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/kgx"])

    def test_terminal_launch_reports_rocky_package_when_no_terminal_exists(self):
        with patch.object(agent.shutil, "which", return_value=None):
            result = agent._execute_registered("open_application", {"application": "terminal"})
        self.assertFalse(result["ok"])
        self.assertIn("sudo dnf install ptyxis", result["error"])

    def test_safe_terminal_command_accepts_simple_read_only_command(self):
        self.assertEqual(agent._parse_safe_terminal_command("ls -la"), ["ls", "-la"])
        self.assertEqual(agent._parse_safe_terminal_command("git status"), ["git", "status"])

    def test_safe_terminal_command_rejects_shell_chaining_and_redirects(self):
        for command in ("ls; rm -rf .", "ls | head", "ls > files.txt", "echo $(whoami)"):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "Shell operators"):
                    agent._parse_safe_terminal_command(command)

    def test_safe_terminal_command_rejects_privileged_and_arbitrary_scripts(self):
        for command in ("sudo dnf install ptyxis", "rm -rf build", "python3 -c print(1)", "git push origin main"):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    agent._parse_safe_terminal_command(command)

    def test_safe_terminal_command_rejects_parent_directory_traversal(self):
        with self.assertRaisesRegex(ValueError, "parent-directory traversal"):
            agent._parse_safe_terminal_command("ls ../")

    def test_safe_terminal_command_runs_without_a_shell_in_workspace(self):
        fake = type("Result", (), {"returncode": 0, "stdout": "hello\\n", "stderr": ""})()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(agent, "WORKSPACE", root):
                with patch.object(agent.shutil, "which", return_value="/usr/bin/ls"):
                    with patch.object(agent.subprocess, "run", return_value=fake) as run:
                        result = agent._execute_registered("run_terminal_command", {"command": "ls -la"})
        self.assertTrue(result["ok"])
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["/usr/bin/ls", "-la"])
        self.assertEqual(kwargs["cwd"], str(root))
        self.assertIs(kwargs["shell"], False)

    def test_terminal_command_is_routed_to_approval_before_execution(self):
        import asyncio
        plan = agent._quick_plan("run command pwd")
        self.assertEqual(plan["tool"], "run_terminal_command")
        self.assertEqual(plan["arguments"]["command"], "pwd")
        result = asyncio.run(agent.handle_request("run command pwd"))
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(result["tool"], "run_terminal_command")
        self.assertIn("pwd", result["preview"])
        agent.execute_approved_plan(result["plan_id"], False)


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

    def test_agent_planner_disables_tools_while_generating_registered_plan(self):
        import asyncio
        from unittest.mock import AsyncMock
        from app import ai

        async def check():
            planned = '{"tool":"ask_ai","arguments":{"question":"explain VLSI"},"reason":"normal question"}'
            with patch.object(ai, "chat", new=AsyncMock(return_value=planned)) as model:
                result = await agent._model_plan("explain VLSI")

            self.assertEqual(result["tool"], "ask_ai")
            self.assertIs(model.await_args.kwargs["enable_tools"], False)

        asyncio.run(check())

    def test_time_and_date_requests_route_to_ai_time_tools(self):
        requests = (
            "whats the time",
            "What time is it right now?",
            "Tell me the current time in Tokyo",
            "What's today's date?",
            "How many days until January 1, 2027?",
            "How many days between 2026-12-01 and 2026-12-21?",
            "What date will it be 14 days from now?",
        )
        for request in requests:
            with self.subTest(request=request):
                plan = agent._quick_plan(request)
                self.assertIsNotNone(plan)
                self.assertEqual(plan["tool"], "ask_ai")
                self.assertEqual(plan["arguments"]["question"], request)
                tool, arguments, _ = agent._validate_plan(plan)
                self.assertEqual(tool, "ask_ai")
                self.assertEqual(arguments["question"], request)

    def test_explicit_research_routes_to_public_web_search(self):
        plan = agent._quick_plan("research latest semiconductor packaging trends")
        self.assertEqual(plan["tool"], "web_research")
        self.assertIn("semiconductor packaging trends", plan["arguments"]["query"])

    def test_google_phrase_routes_to_public_web_research(self):
        plan = agent._quick_plan("google latest EDA open source releases")
        self.assertEqual(plan["tool"], "web_research")
        self.assertIn("EDA open source releases", plan["arguments"]["query"])

    def test_open_google_browser_runs_without_routine_approval(self):
        import asyncio
        plan = agent._quick_plan("open google for STM32 CAN bus examples")
        self.assertEqual(plan["tool"], "open_google_search")
        result = asyncio.run(agent.handle_request("open google for STM32 CAN bus examples"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["result"]["action"], "open_google_search")
        self.assertIn("STM32 CAN bus examples", result["result"]["query"])

    def test_open_youtube_in_brave_routes_to_website_not_browser_app(self):
        plan = agent._quick_plan("open youtube in brave browser")
        self.assertEqual(plan["tool"], "open_website")
        self.assertEqual(plan["arguments"]["url"], "https://www.youtube.com")
        self.assertEqual(plan["arguments"]["browser"], "brave")

    def test_open_website_launches_requested_brave_url(self):
        import asyncio
        fake_child = type("Child", (), {"pid": 4321})()
        with patch.object(agent.shutil, "which", side_effect=lambda name: "/usr/bin/brave-browser" if name == "brave-browser" else None):
            with patch.object(agent.subprocess, "Popen", return_value=fake_child) as popen:
                result = asyncio.run(agent.handle_request("open youtube in brave browser"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["tool"], "open_website")
        self.assertEqual(result["result"]["url"], "https://www.youtube.com")
        self.assertEqual(result["result"]["browser"], "brave")
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/brave-browser", "https://www.youtube.com"])
        self.assertIs(popen.call_args.kwargs["shell"], False)

    def test_website_url_rejects_non_web_schemes_credentials_and_private_hosts(self):
        for url in (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https://user:password@example.com",
            "http://127.0.0.1:8787",
            "http://printer.local",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    agent._normalize_website_url(url)

    def test_website_url_adds_https_to_domain_names(self):
        self.assertEqual(
            agent._normalize_website_url("example.com/docs"),
            "https://example.com/docs",
        )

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

    def test_safe_project_engineer_patch_auto_applies_with_guards(self):
        import asyncio
        from unittest.mock import AsyncMock, patch

        proposal = {
            "status": "patch_ready",
            "message": "Inspected 40 source files and prepared a repair.",
            "preview": "Unified diff: app/main.py",
            "report": {"source_file_count": 40, "context_paths": ["app/main.py"]},
            "patches": [{"path": "app/main.py", "content": "new", "original_content": "old"}],
        }
        applied = {
            "ok": True,
            "changed_files": ["app/main.py"],
            "checks": {"ok": True, "passed": 32},
            "message": "Applied 1 safe repair. Post-change checks passed.",
        }
        with patch("app.services.project_engineer.prepare_repair", new=AsyncMock(return_value=proposal)), \
             patch("app.services.project_engineer.apply_proposal", return_value=applied) as apply:
            result = asyncio.run(agent.handle_request("fix the error in the project"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["tool"], "project_engineer")
        self.assertIn("Post-change checks passed", result["message"])
        apply.assert_called_once_with({"patches": proposal["patches"]})
        self.assertEqual(agent.pending_permissions(), [])

    def test_admin_project_engineer_patch_stays_approval_gated(self):
        import asyncio
        from unittest.mock import AsyncMock, patch

        proposal = {
            "status": "patch_ready",
            "message": "Prepared administrator repair.",
            "preview": "Unified diff: app/admin/policy.py",
            "report": {"source_file_count": 40, "context_paths": ["app/admin/policy.py"]},
            "patches": [{"path": "app/admin/policy.py", "content": "new", "original_content": "old"}],
        }
        with patch("app.services.project_engineer.prepare_repair", new=AsyncMock(return_value=proposal)), \
             patch("app.services.project_engineer.apply_proposal") as apply:
            result = asyncio.run(agent.handle_request("fix the administrator policy in the project"))
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(result["risk"], "HIGH")
        self.assertIn("administrator", result["reason"].lower())
        apply.assert_not_called()
        cancelled = agent.execute_approved_plan(result["plan_id"], False)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_self_audit_runs_without_routine_approval(self):
        import asyncio
        with patch.object(agent, "_execute_registered", return_value={"ok": True, "passed": 32}):
            result = asyncio.run(agent.handle_request("audit yourself and find bugs"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["tool"], "self_audit")

    def test_test_execution_runs_without_routine_approval(self):
        import asyncio
        with patch.object(agent, "_execute_registered", return_value={"ok": True, "exit_code": 0}):
            result = asyncio.run(agent.handle_request("run tests"))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["tool"], "run_project_tests")

    def test_admin_paths_are_the_only_local_file_paths_that_keep_approval(self):
        from app.services.permission_guardian import requires_admin_approval_path
        self.assertTrue(requires_admin_approval_path("admin/policy.py"))
        self.assertTrue(requires_admin_approval_path("config/secrets.json"))
        self.assertTrue(requires_admin_approval_path("certs/private.key"))
        self.assertFalse(requires_admin_approval_path("src/controller.py"))
        self.assertFalse(requires_admin_approval_path("notes/project.txt"))

    def test_safe_workspace_file_creation_auto_runs_but_admin_file_waits(self):
        import asyncio
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "admin").mkdir()
            safe_plan = {
                "tool": "create_workspace_file",
                "arguments": {"path": "src/readme.txt", "content": "hello"},
                "reason": "Create a normal project note",
            }
            admin_plan = {
                "tool": "create_workspace_file",
                "arguments": {"path": "admin/policy.py", "content": "POLICY = True"},
                "reason": "Create administrator policy",
            }
            with patch.object(agent, "WORKSPACE", root):
                with patch.object(agent, "_model_plan", new=AsyncMock(return_value=safe_plan)):
                    safe = asyncio.run(agent.handle_request("create a project note"))
                self.assertEqual(safe["status"], "completed")
                self.assertTrue((root / "src/readme.txt").is_file())
                with patch.object(agent, "_model_plan", new=AsyncMock(return_value=admin_plan)):
                    admin = asyncio.run(agent.handle_request("create administrator policy"))
                self.assertEqual(admin["status"], "approval_required")
                self.assertFalse((root / "admin/policy.py").exists())

    def test_agent_passes_current_screen_image_to_visual_answer(self):
        import asyncio
        from unittest.mock import AsyncMock
        image = {"mime_type": "image/jpeg", "data_base64": "ZmFrZQ=="}
        with patch.object(agent, "_quick_plan", return_value={
            "tool": "ask_ai", "arguments": {"question": "What is on the screen?"},
            "reason": "Visual question",
        }):
            with patch("app.ai.answer", new=AsyncMock(return_value="I can see the desktop.")) as answer:
                result = asyncio.run(agent.handle_request("what is on my screen", images=[image]))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(answer.await_args.kwargs["images"], [image])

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
