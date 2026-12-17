import unittest

from app.services.terminal_guard import validate_command
from app.services.dnf_manager import _package_name
from app.services.download_manager import _public_https_url, _filename
from app.services.project_context import safe_project_path, _walk_files
from app.services.terminal_guard import run_project_tests
from pathlib import Path
from tempfile import TemporaryDirectory


class TerminalGuardTests(unittest.TestCase):
    def test_allows_read_only_git_status(self):
        self.assertEqual(validate_command("git status"), ["git", "status"])

    def test_blocks_privilege_escalation(self):
        with self.assertRaises(ValueError):
            validate_command("sudo dnf remove firefox")

    def test_blocks_shell_chaining(self):
        with self.assertRaises(ValueError):
            validate_command("git status; rm -rf /tmp/example")

    def test_blocks_arbitrary_shell_execution(self):
        with self.assertRaises(ValueError):
            validate_command("python3 -c print(1)")


class DnfPackageNameTests(unittest.TestCase):
    def test_accepts_simple_package_name(self):
        self.assertEqual(_package_name("firefox"), "firefox")

    def test_rejects_option_injection(self):
        with self.assertRaises(ValueError):
            _package_name("--assumeyes")

    def test_rejects_path_separator(self):
        with self.assertRaises(ValueError):
            _package_name("../firefox")


class DownloadValidationTests(unittest.TestCase):
    def test_requires_https(self):
        with self.assertRaises(ValueError):
            _public_https_url("http://example.com/file.zip")

    def test_rejects_localhost(self):
        with self.assertRaises(ValueError):
            _public_https_url("https://localhost/private")

    def test_rejects_embedded_credentials(self):
        with self.assertRaises(ValueError):
            _public_https_url("https://user:password@example.com/file.zip")

    def test_sanitizes_download_filename(self):
        self.assertEqual(
            _filename("https://example.com/a.zip", 'attachment; filename="../../evil file.zip"'),
            "evil file.zip",
        )


class ProjectContextTests(unittest.TestCase):
    def test_rejects_project_path_escape(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "workspace"
            root.mkdir()
            with self.assertRaises(ValueError):
                safe_project_path("../outside", root=root)

    def test_accepts_project_inside_workspace(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "workspace"
            project = root / "demo"
            project.mkdir(parents=True)
            self.assertEqual(safe_project_path("demo", root=root), project.resolve())

    def test_ignores_env_and_dependency_folders(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text("Demo project", encoding="utf-8")
            (root / ".env").write_text("TOKEN=do-not-read", encoding="utf-8")
            dependency = root / "node_modules" / "pkg"
            dependency.mkdir(parents=True)
            (dependency / "index.js").write_text("ignored", encoding="utf-8")
            files = [item.relative_to(root).as_posix() for item in _walk_files(root)]
            self.assertIn("README.md", files)
            self.assertNotIn(".env", files)
            self.assertNotIn("node_modules/pkg/index.js", files)


class ProjectTestCommandTests(unittest.TestCase):
    def test_rejects_non_test_command(self):
        with self.assertRaises(ValueError):
            run_project_tests("rm -rf .", cwd=".")

    def test_rejects_general_shell_command(self):
        with self.assertRaises(ValueError):
            run_project_tests("python3 -c print(1)", cwd=".")


if __name__ == "__main__":
    unittest.main()
