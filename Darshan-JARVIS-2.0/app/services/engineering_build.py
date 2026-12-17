from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from .engineering_pipeline import project_root

EXACT_BUILD_COMMANDS = {
    ("make",),
    ("ninja",),
    ("npm", "run", "build"),
    ("cargo", "build"),
    ("idf.py", "build"),
    ("platformio", "run"),
    ("pio", "run"),
    ("west", "build"),
    ("gradle", "build"),
}


def validate_build_command(command: str) -> list[str]:
    if not command or len(command) > 300:
        raise ValueError("Enter one build command up to 300 characters.")
    if any(char in command for char in (";", "|", "&", ">", "<", "\n", "\r", "\x00", "`")):
        raise ValueError("Shell operators, redirection and multiple commands are not allowed.")
    if "$(" in command or "${" in command:
        raise ValueError("Shell expansion is not allowed.")
    try:
        args = shlex.split(command)
    except ValueError as exc:
        raise ValueError(f"Could not parse build command: {exc}") from exc
    if tuple(args) in EXACT_BUILD_COMMANDS:
        return args
    if len(args) == 3 and args[:2] == ["cmake", "--build"]:
        build_dir = Path(args[2])
        if build_dir.is_absolute() or ".." in build_dir.parts or not build_dir.parts:
            raise ValueError("CMake build directory must be relative to the project.")
        return args
    raise ValueError(
        "Build command is not approved. Supported commands: make, ninja, cmake --build build, "
        "npm run build, cargo build, idf.py build, platformio run, pio run, west build, gradle build."
    )


def build_engineering_project(plan: dict, command: str) -> dict:
    args = validate_build_command(command)
    root = project_root(plan)
    executable = shutil.which(args[0])
    if not executable:
        return {
            "project_id": plan["id"],
            "project": plan["name"],
            "command": command,
            "status": "UNAVAILABLE",
            "returncode": 127,
            "stdout": "",
            "stderr": f"{args[0]} is not installed or not on PATH.",
            "note": "JARVIS did not install dependencies or execute a fallback command.",
        }

    environment = os.environ.copy()
    environment["CI"] = "1"
    started = time.monotonic()
    try:
        result = subprocess.run(
            [executable, *args[1:]],
            cwd=str(root),
            env=environment,
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
            shell=False,
        )
        return {
            "project_id": plan["id"],
            "project": plan["name"],
            "command": command,
            "status": "PASS" if result.returncode == 0 else "FAIL",
            "returncode": result.returncode,
            "stdout": result.stdout[-24000:],
            "stderr": result.stderr[-16000:],
            "duration_seconds": round(time.monotonic() - started, 2),
            "note": "Build ran inside the project workspace. Dependencies were not installed automatically.",
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "project_id": plan["id"],
            "project": plan["name"],
            "command": command,
            "status": "TIMEOUT",
            "returncode": None,
            "stdout": stdout[-24000:],
            "stderr": stderr[-16000:],
            "duration_seconds": round(time.monotonic() - started, 2),
        }
