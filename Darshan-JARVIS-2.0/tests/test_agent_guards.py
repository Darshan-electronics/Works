import unittest

from app.services.terminal_guard import validate_command
from app.services.dnf_manager import _package_name
from app.services.download_manager import _public_https_url, _filename
from app.services.project_context import safe_project_path, _walk_files
from app.services.terminal_guard import run_project_tests
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import json

from app.services.engineering_pipeline import validate_relative_file, validate_plan, save_project_memory, search_project_memory
from app.services.github_publisher import _collect_approved_files
from app.services.engineering_build import validate_build_command
from app.services.engineering_validation import PROFILE_EXTENSIONS, _source_files, _check_spice_netlist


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


class EngineeringPlanTests(unittest.TestCase):
    def test_accepts_hdl_and_kicad_file_paths(self):
        self.assertEqual(validate_relative_file("rtl/top.sv"), "rtl/top.sv")
        self.assertEqual(validate_relative_file("board/main.kicad_pcb"), "board/main.kicad_pcb")

    def test_rejects_project_path_traversal(self):
        for value in ("../escape.py", "src/../../escape.py", "/tmp/escape.py", "src//main.py"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_relative_file(value)

    def test_rejects_duplicate_plan_files(self):
        with self.assertRaises(ValueError):
            validate_plan({
                "name": "Duplicate demo",
                "objective": "Test duplicate planned file rejection.",
                "files": [
                    {"path": "src/main.py", "purpose": "Main"},
                    {"path": "src/main.py", "purpose": "Duplicate"},
                ],
            })

    def test_requires_a_file_plan(self):
        with self.assertRaises(ValueError):
            validate_plan({"name": "No files", "objective": "No files provided.", "files": []})


class EngineeringMemoryTests(unittest.TestCase):
    def test_project_memory_is_scoped_to_project_id(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plans = root / "plans"
            projects = root / "engineering_projects"
            workspace = root / "workspace"
            plans.mkdir()
            projects.mkdir()
            workspace.mkdir()
            db_path = root / "jarvis-test.db"
            project_id = "a" * 32
            plan = {
                "id": project_id,
                "name": "STM32 CAN demo",
                "project_path": "engineering_projects/stm32-can-demo",
                "files": [],
            }
            (plans / f"{project_id}.json").write_text(json.dumps(plan), encoding="utf-8")
            with patch("app.services.engineering_pipeline.PLAN_DIR", plans):
                with patch("app.services.engineering_pipeline.PROJECT_DIR", projects):
                    with patch("app.services.engineering_pipeline.WORKSPACE", workspace):
                        with patch("app.services.engineering_pipeline.DB_PATH", db_path):
                            saved = save_project_memory(project_id, "CAN timing", "CAN1 configured for 500 kbps.")
                            results = search_project_memory(project_id, "CAN timing")
            self.assertTrue(saved["id"])
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["title"], "CAN timing")


class ApprovedPublishTests(unittest.TestCase):
    def test_publish_collection_requires_approved_and_validated_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "workspace"
            project = workspace / "engineering_projects" / "demo"
            project.mkdir(parents=True)
            proposals = root / "proposals"
            proposals.mkdir()
            content = "print('hello')\\n"
            source = project / "main.py"
            source.write_text(content, encoding="utf-8")
            digest = hashlib.sha256(content.encode()).hexdigest()
            (proposals / "approved.json").write_text(json.dumps({
                "status": "APPLIED",
                "path": "engineering_projects/demo/main.py",
                "new_sha256": digest,
            }), encoding="utf-8")
            plan = {
                "project_path": "engineering_projects/demo",
                "files": [{"path": "main.py"}],
                "validation_runs": [{"status": "PASS", "file_hashes": {"main.py": digest}}],
            }
            with patch("app.services.github_publisher.WORKSPACE", workspace):
                with patch("app.services.github_publisher.PROPOSAL_DIR", proposals):
                    files = _collect_approved_files(plan)
            self.assertEqual(files, [("main.py", content.encode())])

    def test_publish_collection_rejects_unapproved_file(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "workspace"
            project = workspace / "engineering_projects" / "demo"
            project.mkdir(parents=True)
            (project / "main.py").write_text("print('unsafe')", encoding="utf-8")
            proposals = root / "proposals"
            proposals.mkdir()
            plan = {
                "project_path": "engineering_projects/demo",
                "files": [{"path": "main.py"}],
                "validation_runs": [{"status": "PASS", "file_hashes": {"main.py": hashlib.sha256(b"print('unsafe')").hexdigest()}}],
            }
            with patch("app.services.github_publisher.WORKSPACE", workspace):
                with patch("app.services.github_publisher.PROPOSAL_DIR", proposals):
                    with self.assertRaises(ValueError):
                        _collect_approved_files(plan)


class EngineeringValidationProfileTests(unittest.TestCase):
    def test_profiles_cover_common_ece_toolchains(self):
        self.assertIn("hdl_sim", PROFILE_EXTENSIONS)
        self.assertIn("verilator", PROFILE_EXTENSIONS)
        self.assertIn("yosys", PROFILE_EXTENSIONS)
        self.assertIn("ngspice", PROFILE_EXTENSIONS)
        self.assertIn("kicad_erc", PROFILE_EXTENSIONS)

    def test_selected_validation_files_must_be_in_the_plan(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "top.sv").write_text("module top; endmodule", encoding="utf-8")
            plan = {
                "id": "b" * 32,
                "name": "HDL validation test",
                "project_path": "engineering_projects/hdl-test",
                "files": [{"path": "top.sv"}],
            }
            with patch("app.services.engineering_validation.project_root", return_value=root):
                files = _source_files(plan, ["top.sv"], "hdl")
                self.assertEqual(files, [root / "top.sv"])
                with self.assertRaises(ValueError):
                    _source_files(plan, ["../outside.sv"], "hdl")

    def test_typescript_has_its_own_compiler_profile(self):
        self.assertEqual(PROFILE_EXTENSIONS["javascript"], {".js"})
        self.assertIn(".ts", PROFILE_EXTENSIONS["typescript"])


class EngineeringBuildCommandTests(unittest.TestCase):
    def test_accepts_common_project_build_commands(self):
        self.assertEqual(validate_build_command("make"), ["make"])
        self.assertEqual(validate_build_command("idf.py build"), ["idf.py", "build"])
        self.assertEqual(validate_build_command("cmake --build build"), ["cmake", "--build", "build"])

    def test_rejects_shell_chaining_and_arbitrary_commands(self):
        for command in ("make; rm -rf .", "python3 -c print(1)", "npm install", "cmake --build ../outside"):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    validate_build_command(command)


    def test_publish_collection_rejects_files_changed_after_approval(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "workspace"
            project = workspace / "engineering_projects" / "demo"
            project.mkdir(parents=True)
            source = project / "main.py"
            source.write_text("print('changed')", encoding="utf-8")
            proposals = root / "proposals"
            proposals.mkdir()
            (proposals / "approved.json").write_text(json.dumps({
                "status": "APPLIED",
                "path": "engineering_projects/demo/main.py",
                "new_sha256": hashlib.sha256(b"print('original')").hexdigest(),
            }), encoding="utf-8")
            plan = {
                "project_path": "engineering_projects/demo",
                "files": [{"path": "main.py"}],
                "validation_runs": [{
                    "status": "PASS",
                    "file_hashes": {"main.py": hashlib.sha256(b"print('changed')").hexdigest()},
                }],
            }
            with patch("app.services.github_publisher.WORKSPACE", workspace):
                with patch("app.services.github_publisher.PROPOSAL_DIR", proposals):
                    with self.assertRaises(ValueError):
                        _collect_approved_files(plan)


class SpiceSafetyTests(unittest.TestCase):
    def test_blocks_shell_commands_in_netlist(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            netlist = root / "unsafe.cir"
            netlist.write_text(".control\\nshell touch /tmp/not-allowed\\n.endc\\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                _check_spice_netlist(netlist, root)

    def test_blocks_external_include_paths(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            netlist = root / "unsafe.cir"
            netlist.write_text('.include "/etc/passwd"\\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                _check_spice_netlist(netlist, root)

    def test_accepts_project_local_model_include(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "model.lib").write_text("* local model\\n", encoding="utf-8")
            netlist = root / "safe.cir"
            netlist.write_text('.include "model.lib"\\n', encoding="utf-8")
            _check_spice_netlist(netlist, root)


if __name__ == "__main__":
    unittest.main()
