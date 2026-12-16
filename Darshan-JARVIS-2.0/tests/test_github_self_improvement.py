import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import github_self_improvement as github


class GitHubSelfImprovementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.proposal_dir = Path(self.temp.name)
        self.dir_patch = patch.object(github, "PROPOSAL_DIR", self.proposal_dir)
        self.dir_patch.start()
        self.branch_patch = patch.object(github, "TARGET_BRANCH", "jarvis/reliability-foundation")
        self.branch_patch.start()
        self.api_patch = patch.object(github, "_api")
        self.mock_api = self.api_patch.start()
        self.branch_ref_patch = patch.object(github, "_branch_ref", return_value={"ref": "refs/heads/jarvis/reliability-foundation"})
        self.branch_ref_patch.start()
        self.remote_patch = patch.object(github, "_get_remote_file")
        self.mock_remote = self.remote_patch.start()

    def tearDown(self):
        self.remote_patch.stop()
        self.branch_ref_patch.stop()
        self.api_patch.stop()
        self.branch_patch.stop()
        self.dir_patch.stop()
        self.temp.cleanup()

    def test_only_repository_relative_jarvis_source_paths_are_allowed(self):
        self.assertEqual(
            github._validate_repo_path("Darshan-JARVIS-2.0/app/main.py"),
            "Darshan-JARVIS-2.0/app/main.py",
        )
        for path in (
            "../.env",
            "Darshan-JARVIS-2.0/.env",
            "Darshan-JARVIS-2.0/workspace/note.txt",
            "Darshan-JARVIS-2.0/app/../../README.md",
            "/etc/passwd",
            "OtherProject/app.py",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    github._validate_repo_path(path)

    def test_default_branch_is_never_writable(self):
        with patch.object(github, "TARGET_BRANCH", "main"):
            with self.assertRaisesRegex(github.GitHubSelfImprovementError, "default branch"):
                github._validate_target()

    def test_proposal_creates_diff_without_writing_to_github(self):
        old = "VALUE = 1\n"
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "old-blob-sha",
            "content": base64.b64encode(old.encode()).decode(),
        }
        result = github.create_proposal(
            "Darshan-JARVIS-2.0/app/example.py",
            "VALUE = 2\n",
            "Fix an example defect",
        )
        self.assertEqual(result["status"], "PENDING_APPROVAL")
        self.assertIn("-VALUE = 1", result["diff"])
        self.assertIn("+VALUE = 2", result["diff"])
        self.mock_api.assert_not_called()
        self.assertEqual(len(github.list_pending()), 1)

    def test_approval_requires_exact_phrase_and_does_not_write_without_it(self):
        old = "VALUE = 1\n"
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "old-blob-sha",
            "content": base64.b64encode(old.encode()).decode(),
        }
        result = github.create_proposal(
            "Darshan-JARVIS-2.0/app/example.py",
            "VALUE = 2\n",
            "Fix an example defect",
        )
        with self.assertRaisesRegex(ValueError, "approval phrase"):
            github.decide_proposal(result["id"], True, "yes")
        self.mock_api.assert_not_called()

    def test_approved_patch_is_committed_only_to_feature_branch(self):
        old = "VALUE = 1\n"
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "old-blob-sha",
            "content": base64.b64encode(old.encode()).decode(),
        }
        proposal = github.create_proposal(
            "Darshan-JARVIS-2.0/app/example.py",
            "VALUE = 2\n",
            "Fix an example defect",
        )
        self.mock_api.return_value = {
            "commit": {
                "sha": "new-commit",
                "html_url": "https://github.com/Darshan-electronics/Works/commit/new-commit",
            }
        }
        applied = github.decide_proposal(
            proposal["id"],
            True,
            github.APPROVAL_PHRASE,
        )
        args, kwargs = self.mock_api.call_args
        self.assertEqual(args[0], "PUT")
        self.assertIn("jarvis/reliability-foundation", kwargs["payload"]["branch"])
        self.assertEqual(applied["status"], "APPLIED_TO_GITHUB")
        self.assertEqual(applied["commit_sha"], "new-commit")

    def test_stale_remote_blob_is_rejected(self):
        old = "VALUE = 1\n"
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "old-blob-sha",
            "content": base64.b64encode(old.encode()).decode(),
        }
        proposal = github.create_proposal(
            "Darshan-JARVIS-2.0/app/example.py",
            "VALUE = 2\n",
            "Fix an example defect",
        )
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "somebody-else-updated-it",
            "content": base64.b64encode("VALUE = 3\n".encode()).decode(),
        }
        with self.assertRaisesRegex(github.GitHubSelfImprovementError, "changed after"):
            github.decide_proposal(proposal["id"], True, github.APPROVAL_PHRASE)
        self.mock_api.assert_not_called()

    def test_rejection_consumes_pending_proposal(self):
        self.mock_remote.return_value = {
            "type": "file",
            "sha": "old-blob-sha",
            "content": base64.b64encode(b"VALUE = 1\n").decode(),
        }
        proposal = github.create_proposal(
            "Darshan-JARVIS-2.0/app/example.py",
            "VALUE = 2\n",
            "Fix an example defect",
        )
        rejected = github.decide_proposal(proposal["id"], False)
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(github.list_pending(), [])


if __name__ == "__main__":
    unittest.main()
