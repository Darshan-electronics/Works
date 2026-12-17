import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import project_engineer as engineer


class ProjectEngineerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project_patch = patch.object(engineer, "PROJECT_ROOT", self.root)
        self.repo_patch = patch.object(engineer, "REPO_ROOT", self.root)
        self.project_patch.start()
        self.repo_patch.start()

    def tearDown(self):
        self.project_patch.stop()
        self.repo_patch.stop()
        self.temp.cleanup()

    def write(self, relative, content):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_project_scan_indexes_source_tree_and_finds_python_syntax_errors(self):
        self.write("app/main.py", "def main():\n    return True\n")
        self.write("app/broken.py", "def broken(:\n    pass\n")
        self.write("tests/test_main.py", "def test_main():\n    assert True\n")
        self.write(".env", "SECRET=never-read")
        self.write("models/cache.txt", "generated model data")
        report = engineer.inspect_project("debug app/main.py")
        self.assertEqual(report["source_file_count"], 3)
        self.assertTrue(any(item["path"] == "app/broken.py" for item in report["syntax_findings"]))
        self.assertNotIn(".env", [item["path"] for item in report["inventory"]])
        self.assertNotIn("models/cache.txt", [item["path"] for item in report["inventory"]])

    def test_project_scan_searches_inside_source_files_for_error_symbols(self):
        self.write("app/main.py", "from app.voice import recognize\n")
        self.write("app/voice.py", "raise RuntimeError('Vosk model not loaded')\n")
        self.write("app/other.py", "def unrelated():\n    return 1\n")
        selected, hits = engineer._select_context("fix Vosk model not loaded error", list((self.root / "app").glob("*.py")))
        self.assertIn(self.root / "app/voice.py", selected)
        self.assertTrue(any(item["path"] == "app/voice.py" for item in hits))

    def test_stack_trace_path_is_prioritized(self):
        main = self.write("app/main.py", "def main():\n    pass\n")
        voice = self.write("app/voice_service.py", "def transcribe():\n    raise RuntimeError()\n")
        selected, _hits = engineer._select_context(
            'Traceback: File "/home/user/Works/Darshan-JARVIS-2.0/app/voice_service.py", line 2',
            [main, voice],
        )
        self.assertEqual(selected[0], voice)

    def test_model_patch_rejects_paths_not_in_inspected_context(self):
        original = self.write("app/main.py", "old = True\n")
        payload = {"files": [{"path": "app/main.py", "content": "old = False\n"}]}
        with self.assertRaisesRegex(engineer.ProjectEngineerError, "not included"):
            engineer._validate_model_patch(payload, allowed_paths={"app/ai.py"})

    def test_model_patch_rejects_protected_and_outside_paths(self):
        with self.assertRaises(ValueError):
            engineer._safe_project_path(".env", require_existing=False)
        with self.assertRaises(ValueError):
            engineer._safe_project_path("../outside.py", require_existing=False)
        real_file = self.write("app/real.py", "value = 1\\n")
        (self.root / "app/link.py").symlink_to(real_file)
        with self.assertRaisesRegex(ValueError, "Symbolic-link"):
            engineer._safe_project_path("app/link.py", require_existing=False)

    def test_model_patch_rejects_too_many_files_and_oversized_content(self):
        for index in range(engineer.MAX_PATCH_FILES + 1):
            self.write(f"app/file{index}.py", "value = 1\n")
        payload = {
            "files": [
                {"path": f"app/file{index}.py", "content": "value = 2\n"}
                for index in range(engineer.MAX_PATCH_FILES + 1)
            ]
        }
        with self.assertRaisesRegex(engineer.ProjectEngineerError, "exceeds"):
            engineer._validate_model_patch(payload)
        payload = {"files": [{"path": "app/file0.py", "content": "x" * (engineer.MAX_PATCH_FILE_BYTES + 1)}]}
        with self.assertRaisesRegex(engineer.ProjectEngineerError, "per-file"):
            engineer._validate_model_patch(payload)

    def make_patch(self, path="app/main.py", old="value = 1\n", new="value = 2\n"):
        self.write(path, old)
        return {
            "path": path,
            "original_sha256": hashlib.sha256(old.encode("utf-8")).hexdigest(),
            "original_content": old,
            "content": new,
        }

    def test_apply_requires_approved_feature_branch(self):
        patch_item = self.make_patch()
        with patch.object(engineer, "_current_branch", return_value="main"):
            with self.assertRaisesRegex(engineer.ProjectEngineerError, "restricted"):
                engineer.apply_proposal({"patches": [patch_item]})
        self.assertEqual((self.root / "app/main.py").read_text(encoding="utf-8"), "value = 1\n")

    def test_apply_refuses_stale_file_content(self):
        patch_item = self.make_patch()
        (self.root / "app/main.py").write_text("value = user_change\n", encoding="utf-8")
        with patch.object(engineer, "_current_branch", return_value=engineer.APPROVED_BRANCH):
            with self.assertRaisesRegex(engineer.ProjectEngineerError, "changed after"):
                engineer.apply_proposal({"patches": [patch_item]})
        self.assertEqual((self.root / "app/main.py").read_text(encoding="utf-8"), "value = user_change\n")

    def test_apply_changes_files_only_after_approved_handler_calls_it(self):
        path = self.write("app/main.py", "value = 1\n")
        path.chmod(0o755)
        original = "value = 1\n"
        patch_item = {
            "path": "app/main.py",
            "original_sha256": hashlib.sha256(original.encode("utf-8")).hexdigest(),
            "original_content": original,
            "content": "value = 2\n",
        }
        with patch.object(engineer, "_current_branch", return_value=engineer.APPROVED_BRANCH):
            with patch.object(engineer, "_dirty_target_paths", return_value=[]):
                with patch.object(engineer, "_post_change_checks", return_value={"ok": True, "passed": 8}):
                    result = engineer.apply_proposal({"patches": [patch_item]})
        self.assertTrue(result["ok"])
        self.assertEqual(result["changed_files"], ["app/main.py"])
        self.assertEqual(path.read_text(encoding="utf-8"), "value = 2\n")
        self.assertEqual(path.stat().st_mode & 0o777, 0o755)

    def test_apply_rolls_back_all_touched_files_when_post_checks_fail(self):
        patch_item = self.make_patch()
        with patch.object(engineer, "_current_branch", return_value=engineer.APPROVED_BRANCH):
            with patch.object(engineer, "_dirty_target_paths", return_value=[]):
                with patch.object(engineer, "_post_change_checks", return_value={"ok": False, "failed": 1}):
                    with self.assertRaisesRegex(engineer.ProjectEngineerError, "POST_CHANGE_CHECKS_FAILED"):
                        engineer.apply_proposal({"patches": [patch_item]})
        self.assertEqual((self.root / "app/main.py").read_text(encoding="utf-8"), "value = 1\n")

    def test_temp_or_dirty_target_is_not_overwritten(self):
        patch_item = self.make_patch()
        with patch.object(engineer, "_current_branch", return_value=engineer.APPROVED_BRANCH):
            with patch.object(engineer, "_dirty_target_paths", return_value=["app/main.py"]):
                with self.assertRaisesRegex(engineer.ProjectEngineerError, "local Git changes"):
                    engineer.apply_proposal({"patches": [patch_item]})
        self.assertEqual((self.root / "app/main.py").read_text(encoding="utf-8"), "value = 1\n")


if __name__ == "__main__":
    unittest.main()
