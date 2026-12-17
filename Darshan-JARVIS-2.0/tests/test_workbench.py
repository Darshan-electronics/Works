import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import agent_runtime, workbench


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace_patch = patch.object(agent_runtime, "WORKSPACE", self.root)
        self.workspace_patch.start()
        with agent_runtime._PENDING_LOCK:
            agent_runtime._PENDING.clear()

    def tearDown(self):
        with agent_runtime._PENDING_LOCK:
            agent_runtime._PENDING.clear()
        self.workspace_patch.stop()
        self.temp.cleanup()

    def test_file_explorer_hides_protected_directories_and_files(self):
        (self.root / "src").mkdir()
        (self.root / ".env").write_text("secret", encoding="utf-8")
        (self.root / ".venv").mkdir()
        (self.root / "data").mkdir()
        (self.root / "main.py").write_text("print('hi')", encoding="utf-8")

        result = workbench.list_files(".")
        names = {item["name"] for item in result["items"]}
        self.assertIn("src", names)
        self.assertIn("main.py", names)
        self.assertNotIn(".env", names)
        self.assertNotIn(".venv", names)
        self.assertNotIn("data", names)

    def test_file_explorer_cannot_escape_workspace(self):
        with self.assertRaises(ValueError):
            workbench.list_files("../")

    def test_editor_reads_supported_utf8_source(self):
        (self.root / "main.py").write_text("print('JARVIS')\n", encoding="utf-8")
        result = workbench.read_file("main.py")
        self.assertEqual(result["content"], "print('JARVIS')\n")

    def test_editor_blocks_secrets_binary_files_and_large_files(self):
        (self.root / ".env").write_text("secret", encoding="utf-8")
        (self.root / "photo.png").write_bytes(b"not text")
        (self.root / "large.py").write_text("x" * (workbench.MAX_EDITOR_READ_BYTES + 1), encoding="utf-8")
        for path in (".env", "photo.png", "large.py"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    workbench.read_file(path)

    def test_diagnostic_accepts_only_registered_fixed_ids(self):
        expected = {"ok": True, "exit_code": 0, "stdout": "Git clean", "stderr": ""}
        with patch.object(agent_runtime, "_run_fixed", return_value=expected) as run:
            result = workbench.run_diagnostic("git_status")
        self.assertEqual(result, expected)
        self.assertEqual(run.call_args.args[0], agent_runtime.DIAGNOSTICS["git_status"][0])
        with self.assertRaisesRegex(ValueError, "not registered"):
            workbench.run_diagnostic("rm -rf")

    def test_safe_new_file_is_created_without_routine_approval(self):
        (self.root / "src").mkdir()
        result = workbench.propose_new_file("src/top.sv", "module top; endmodule\n")
        self.assertEqual(result["status"], "completed")
        self.assertTrue((self.root / "src/top.sv").is_file())
        self.assertEqual((self.root / "src/top.sv").read_text(encoding="utf-8"), "module top; endmodule\n")
        self.assertEqual(agent_runtime.pending_permissions(), [])

    def test_admin_workspace_file_still_requires_approval(self):
        (self.root / "admin").mkdir()
        result = workbench.propose_new_file("admin/policy.py", "ALLOW_ADMIN = False\n")
        self.assertEqual(result["status"], "approval_required")
        self.assertFalse((self.root / "admin/policy.py").exists())
        self.assertEqual(agent_runtime.pending_permissions()[0]["tool"], "create_workspace_file")

    def test_new_file_proposal_rejects_overwrite_and_unsafe_extensions(self):
        (self.root / "existing.py").write_text("old", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "already exists"):
            workbench.propose_new_file("existing.py", "new")
        with self.assertRaisesRegex(ValueError, "supported"):
            workbench.propose_new_file("malware.bin", "new")
        with self.assertRaises(ValueError):
            workbench.propose_new_file("../outside.py", "new")

    def test_new_file_proposal_checks_content_size(self):
        with self.assertRaisesRegex(ValueError, "24 KiB"):
            workbench.propose_new_file(
                "large.py",
                "x" * (workbench.MAX_NEW_FILE_BYTES + 1),
            )

    def test_toolchain_status_reports_real_path_lookup(self):
        with patch.object(workbench.shutil, "which", side_effect=lambda name: "/usr/bin/" + name if name in {"git", "yosys"} else None):
            result = workbench.toolchain_status()
        found = {item["name"]: item["installed"] for item in result["tools"]}
        self.assertTrue(found["Git"])
        self.assertTrue(found["Yosys"])
        self.assertFalse(found["OpenROAD"])
        self.assertEqual(result["total"], len(result["tools"]))


if __name__ == "__main__":
    unittest.main()
