import unittest

from app.services.terminal_guard import validate_command
from app.services.dnf_manager import _package_name
from app.services.download_manager import _public_https_url, _filename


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


if __name__ == "__main__":
    unittest.main()
