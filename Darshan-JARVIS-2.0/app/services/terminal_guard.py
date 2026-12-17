from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

from ..config import WORKSPACE

# Commands are run without a shell, inside the JARVIS workspace only.
# Destructive commands, privilege escalation, arbitrary scripts and shell
# operators are deliberately excluded.
SAFE_PREFIXES = (
    ("pwd",),
    ("ls",),
    ("git", "status"),
    ("git", "diff"),
    ("git", "log"),
    ("git", "branch"),
    ("git", "show"),
    ("which",),
    ("uname",),
    ("df", "-h"),
    ("free", "-h"),
    ("flatpak", "list"),
    ("flatpak", "search"),
    ("flatpak", "info"),
    ("rpm", "-qa"),
    ("dnf", "list", "installed"),
    ("dnf", "search"),
    ("ps", "-eo", "comm="),
    ("python", "-m", "pytest"),
    ("python3", "-m", "pytest"),
    ("pytest",),
    ("npm", "test"),
    ("npm", "run", "test"),
    ("node", "--test"),
    ("python", "-m", "py_compile"),
    ("python3", "-m", "py_compile"),
    ("cmake", "--build"),
    ("make",),
    ("ninja",),
    ("verilator", "--version"),
    ("yosys", "-V"),
    ("iverilog", "-V"),
    ("vvp", "-V"),
)


def _inside_workspace(value: str) -> Path:
    root = Path(WORKSPACE).resolve()
    target = (root / value).resolve()
    if target != root and root not in target.parents:
        raise ValueError("Working directory must stay inside the JARVIS workspace.")
    if not target.exists() or not target.is_dir():
        raise ValueError("Working directory does not exist.")
    return target


def validate_command(command: str) -> list[str]:
    if not command or len(command) > 1500:
        raise ValueError("Enter a command between 1 and 1500 characters.")
    if any(char in command for char in (";", "|", "&", ">", "<", "\n", "\r", "\x00", "`")):
        raise ValueError("Shell operators, redirection and multi-command input are not allowed.")
    if "$(" in command or "${" in command:
        raise ValueError("Shell expansion is not allowed.")
    try:
        args = shlex.split(command)
    except ValueError as exc:
        raise ValueError(f"Could not parse command: {exc}") from exc
    if not args:
        raise ValueError("No command provided.")

    if args[0] in {"sudo", "su", "pkexec", "doas", "rm", "rmdir", "dd", "mkfs", "wipefs", "shutdown", "reboot"}:
        raise ValueError("This command is blocked by the JARVIS safety policy.")

    allowed = any(
        len(args) >= len(prefix) and tuple(args[: len(prefix)]) == prefix
        for prefix in SAFE_PREFIXES
    )
    if not allowed:
        raise ValueError(
            "This command is not in the approved set. Allowed categories: read-only system "
            "inventory, Git inspection, tests, syntax checks and build tools."
        )

    # Block obvious path traversal even though the subprocess itself never invokes a shell.
    if any(part == ".." for part in args[1:]):
        raise ValueError("Parent-directory traversal is not allowed.")
    return args


def run_safe_command(command: str, cwd: str = ".") -> dict:
    args = validate_command(command)
    working_dir = _inside_workspace(cwd)
    try:
        result = subprocess.run(
            args,
            cwd=str(working_dir),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        return {
            "command": command,
            "cwd": str(working_dir),
            "returncode": result.returncode,
            "stdout": result.stdout[-18000:],
            "stderr": result.stderr[-8000:],
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "command": command,
            "cwd": str(working_dir),
            "returncode": None,
            "stdout": stdout[-18000:],
            "stderr": stderr[-8000:],
            "timed_out": True,
        }



def run_project_tests(command: str, cwd: str = ".") -> dict:
    """Run only recognised test commands after explicit API-level confirmation."""
    args = validate_command(command)
    allowed_prefixes = (
        ("python", "-m", "pytest"),
        ("python3", "-m", "pytest"),
        ("pytest",),
        ("npm", "test"),
        ("npm", "run", "test"),
        ("node", "--test"),
    )
    if not any(
        len(args) >= len(prefix) and tuple(args[: len(prefix)]) == prefix
        for prefix in allowed_prefixes
    ):
        raise ValueError(
            "Project test runs are limited to pytest, npm test, npm run test, and node --test."
        )
    working_dir = _inside_workspace(cwd)
    try:
        result = subprocess.run(
            args,
            cwd=str(working_dir),
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        return {
            "command": command,
            "cwd": str(working_dir),
            "returncode": result.returncode,
            "passed": result.returncode == 0,
            "stdout": result.stdout[-22000:],
            "stderr": result.stderr[-12000:],
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "command": command,
            "cwd": str(working_dir),
            "returncode": None,
            "passed": False,
            "stdout": stdout[-22000:],
            "stderr": stderr[-12000:],
            "timed_out": True,
        }
