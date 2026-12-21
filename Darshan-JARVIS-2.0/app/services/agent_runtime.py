"""Permission-controlled local tool runtime for DARSHAN JARVIS.

The model may select a registered tool, but it never supplies a shell command.
All terminal invocations use fixed argument arrays with shell=False.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import platform
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote_plus, urlparse
from typing import Any
from urllib.request import urlopen

from ..config import WORKSPACE

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_FILE_BYTES = 64 * 1024
MAX_CREATE_BYTES = 24 * 1024
PLAN_TTL_SECONDS = 300

# Only fixed, read-only diagnostic command argument arrays are executable
# without approval. Never accept a command string from the model.
DIAGNOSTICS: dict[str, tuple[list[str], Path]] = {
    "system_info": (["uname", "-a"], PROJECT_ROOT),
    "memory": (["free", "-h"], PROJECT_ROOT),
    "disk": (["df", "-h"], PROJECT_ROOT),
    "uptime": (["uptime"], PROJECT_ROOT),
    "python_version": ([sys.executable, "--version"], PROJECT_ROOT),
    "git_status": (["git", "status", "--short"], PROJECT_ROOT),
    "git_log": (["git", "log", "--oneline", "-8"], PROJECT_ROOT),
    "ollama_models": (["ollama", "list"], PROJECT_ROOT),
    "jarvis_service": (["systemctl", "--user", "status", "jarvis.service", "--no-pager"], PROJECT_ROOT),
    "iverilog_version": (["iverilog", "-V"], PROJECT_ROOT),
    "verilator_version": (["verilator", "--version"], PROJECT_ROOT),
    "yosys_version": (["yosys", "-V"], PROJECT_ROOT),
    "listening_ports": (["ss", "-lnt"], PROJECT_ROOT),
}

TERMINAL_CANDIDATES = ("ptyxis", "gnome-terminal", "kgx", "konsole", "xfce4-terminal", "xterm", "alacritty", "kitty", "wezterm", "foot")
BROWSER_CANDIDATES = {
    "brave": ("brave-browser", "brave"),
    "firefox": ("firefox",),
    "chromium": ("chromium", "chromium-browser"),
    "default": ("xdg-open",),
}

APPLICATIONS: dict[str, list[str]] = {
    "terminal": ["ptyxis"],
    "files": ["nautilus"],
    "browser": ["firefox"],
    "code_editor": ["code"],
    "kicad": ["kicad"],
    "gtkwave": ["gtkwave"],
    "ngspice": ["ngspice"],
    "klayout": ["klayout"],
    "system_settings": ["gnome-control-center"],
}

TOOL_CATALOG = [
    {
        "name": "ask_ai",
        "description": "Answer a normal question or explain a technical topic. Does not execute commands.",
        "arguments": {"question": "string"},
        "risk": "LOW",
    },
    {
        "name": "web_research",
        "description": "Search public web sources for current information, trends or research, then summarise with source URLs. Use when the user explicitly asks to research, search online, find latest information or investigate a topic.",
        "arguments": {"query": "string"},
        "risk": "LOW",
    },
    {
        "name": "open_google_search",
        "description": "Open the user's default browser directly to a Google Search results page for a query. Do not scrape or automate a logged-in Google account.",
        "arguments": {"query": "string"},
        "risk": "LOW",
    },
    {
        "name": "open_website",
        "description": "Open an explicitly requested public website URL in the user's selected browser (default, Brave, Firefox or Chromium). Use this instead of merely opening the browser application when the user names a website. Only HTTP or HTTPS URLs are accepted.",
        "arguments": {"url": "website URL or known site name", "browser": "default, brave, firefox or chromium"},
        "risk": "LOW",
    },
    {
        "name": "system_status",
        "description": "Show operating system, CPU count, free RAM, disk space, and local Ollama reachability.",
        "arguments": {},
        "risk": "LOW",
    },
    {
        "name": "list_workspace",
        "description": "List files and folders inside the JARVIS workspace only.",
        "arguments": {"path": "relative path, default ."},
        "risk": "LOW",
    },
    {
        "name": "read_workspace_file",
        "description": "Read a UTF-8 text file inside the JARVIS workspace only, up to 64 KiB.",
        "arguments": {"path": "relative file path"},
        "risk": "LOW",
    },
    {
        "name": "terminal_diagnostic",
        "description": "Run one fixed read-only diagnostic selected by its ID: " + ", ".join(sorted(DIAGNOSTICS)),
        "arguments": {"diagnostic": "one registered diagnostic ID"},
        "risk": "LOW",
    },
    {
        "name": "run_terminal_command",
        "description": "Run one explicitly requested local command only if its executable and operation are on JARVIS safe allowlist. No shell operators, scripts, arbitrary interpreters, sudo, package installation, file deletion or system service changes. Examples: pwd; ls -la; git status; ollama list; iverilog -V. Always requires explicit user approval.",
        "arguments": {"command": "the exact command string requested by the user"},
        "risk": "MEDIUM",
    },
    {
        "name": "run_project_tests",
        "description": "Run the JARVIS Python unit-test suite in its project folder.",
        "arguments": {},
        "risk": "LOW",
    },
    {
        "name": "self_audit",
        "description": "Run the JARVIS self-audit: Python tests, compilation, dashboard JavaScript, shell syntax and Git whitespace checks. This is diagnostic only and does not modify source or push to GitHub.",
        "arguments": {},
        "risk": "LOW",
    },
    {
        "name": "project_engineer",
        "description": "Inspect the JARVIS project and repair safe, non-privileged source files automatically on the approved feature branch. Administrator, security and credential paths require approval. Every repair has hash/clean-file checks and is rolled back if post-change tests fail.",
        "arguments": {"request": "the user's exact error or requested code change"},
        "risk": "HIGH",
    },
    {
        "name": "open_application",
        "description": "Open an installed desktop application: " + ", ".join(sorted(APPLICATIONS)),
        "arguments": {"application": "one registered application ID"},
        "risk": "LOW",
    },
    {
        "name": "prepare_message",
        "description": "Prepare an exact outgoing text message to a contact already saved in the JARVIS Communication Hub. This tool ONLY creates a draft for owner review. It NEVER sends. Use for requests such as 'message Mr Ram \'ok\'' or 'open WhatsApp and message Mr Ram \'ok\''. Arguments: provider ('auto', 'whatsapp', 'telegram', 'slack', 'discord', 'line', 'gmail', 'outlook'), contact (saved display name), message (exact user-provided message text).",
        "arguments": {"provider": "registered messaging provider or auto", "contact": "saved contact display name", "message": "exact message text requested by the owner"},
        "risk": "LOW",
    },
    {
        "name": "create_workspace_file",
        "description": "Create a new UTF-8 text file in the JARVIS workspace without overwriting an existing file.",
        "arguments": {"path": "relative file path", "content": "text content"},
        "risk": "LOW",
    },
]

_PENDING: dict[str, dict[str, Any]] = {}
_PENDING_LOCK = threading.Lock()



# JARVIS may run a small set of non-privileged, local commands only after
# explicit user approval. Shell parsing/execution is never used: arguments
# are tokenized with shlex and passed to subprocess with shell=False.
_SAFE_TERMINAL_COMMANDS: dict[str, set[str] | None] = {
    "pwd": set(),
    "ls": None,
    "whoami": set(),
    "id": set(),
    "date": None,
    "uname": None,
    "hostname": set(),
    "uptime": set(),
    "free": None,
    "df": None,
    "lscpu": set(),
    "lsblk": None,
    "which": None,
    "whereis": None,
    "git": {"status", "diff", "log", "branch", "rev-parse", "show"},
    "ollama": {"list", "ps", "show"},
    "python": {"--version", "-V"},
    "python3": {"--version", "-V"},
    "node": {"--version", "-v"},
    "npm": {"--version", "-v"},
    "iverilog": {"-V"},
    "verilator": {"--version"},
    "yosys": {"-V"},
    "ngspice": {"--version", "-v"},
    "klayout": {"-v", "--version"},
    "kicad-cli": {"version"},
}

_FORBIDDEN_COMMAND_CHARACTERS = set(";|&><`$()\n\r")


def _parse_safe_terminal_command(raw_command: str) -> list[str]:
    """Validate a command against a conservative executable/subcommand allowlist."""
    if not isinstance(raw_command, str) or not raw_command.strip():
        raise ValueError("Enter a terminal command.")
    if len(raw_command) > 1000:
        raise ValueError("Terminal command exceeds the 1,000-character limit.")
    if any(character in raw_command for character in _FORBIDDEN_COMMAND_CHARACTERS):
        raise ValueError(
            "Shell operators, pipes, redirects, substitutions and command chaining are not allowed."
        )
    try:
        argv = shlex.split(raw_command, posix=True)
    except ValueError as exc:
        raise ValueError("The terminal command has invalid quoting.") from exc
    if not argv or len(argv) > 24:
        raise ValueError("Terminal command must contain between 1 and 24 arguments.")
    if any(not item or len(item) > 256 for item in argv):
        raise ValueError("A terminal argument is empty or too long.")

    executable = Path(argv[0]).name
    if argv[0] != executable or executable not in _SAFE_TERMINAL_COMMANDS:
        raise ValueError(
            f"'{executable}' is not on JARVIS's safe command allowlist. "
            "Scripts, interpreters, privilege escalation and package installation are blocked."
        )
    for argument in argv[1:]:
        path_parts = argument.split("/")
        if argument.startswith(("/", "~")) or ".." in path_parts:
            raise ValueError("Absolute paths and parent-directory traversal are not allowed.")
        if any(character in argument for character in _FORBIDDEN_COMMAND_CHARACTERS):
            raise ValueError("Unsafe shell syntax was found in a terminal argument.")

    allowed_subcommands = _SAFE_TERMINAL_COMMANDS[executable]
    if allowed_subcommands is not None and allowed_subcommands:
        if len(argv) < 2 or argv[1] not in allowed_subcommands:
            raise ValueError(
                f"'{executable}' is limited to these operations: "
                + ", ".join(sorted(allowed_subcommands))
            )
    elif allowed_subcommands == set() and len(argv) > 1:
        raise ValueError(f"'{executable}' does not accept additional arguments through JARVIS.")

    if executable == "systemctl":
        raise ValueError("System service changes are not available through the generic command runner.")
    return argv


def _run_safe_terminal_command(raw_command: str) -> dict[str, Any]:
    argv = _parse_safe_terminal_command(raw_command)
    executable = shutil.which(argv[0])
    if not executable:
        return {
            "ok": False,
            "error": f"Command '{argv[0]}' is not installed or not available on PATH.",
            "command": raw_command,
        }
    try:
        completed = subprocess.run(
            [executable, *argv[1:]],
            cwd=str(WORKSPACE),
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
            shell=False,
        )
        return {
            "ok": completed.returncode == 0,
            "command": raw_command,
            "exit_code": completed.returncode,
            "stdout": completed.stdout[-12000:],
            "stderr": completed.stderr[-6000:],
            "working_directory": str(WORKSPACE),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "command": raw_command, "error": "Command timed out after 45 seconds."}
    except OSError as exc:
        return {"ok": False, "command": raw_command, "error": f"Could not run command: {exc}"}



def _normalize_website_url(raw_url: str) -> str:
    """Normalize a user-requested public website URL; reject non-web schemes."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("A website URL is required.")
    value = raw_url.strip()
    if len(value) > 2048 or any(ord(ch) < 32 for ch in value):
        raise ValueError("Website URL is empty, too long or contains control characters.")
    # Reject explicit non-web URI schemes before adding a default HTTPS scheme.
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value) and not value.lower().startswith(("http://", "https://")):
        raise ValueError("Only HTTP and HTTPS websites can be opened.")
    aliases = {
        "youtube": "https://www.youtube.com",
        "youtube.com": "https://www.youtube.com",
        "github": "https://github.com",
        "github.com": "https://github.com",
        "google": "https://www.google.com",
        "google.com": "https://www.google.com",
        "chatgpt": "https://chatgpt.com",
        "chatgpt.com": "https://chatgpt.com",
        "stackoverflow": "https://stackoverflow.com",
        "stackoverflow.com": "https://stackoverflow.com",
        "wikipedia": "https://www.wikipedia.org",
        "wikipedia.org": "https://www.wikipedia.org",
    }
    value = aliases.get(value.lower(), value)
    if "://" not in value:
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS websites can be opened.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Website URL must contain a valid hostname and no embedded credentials.")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and internal hostnames cannot be opened through the website tool.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("Private, loopback and non-public IP addresses cannot be opened through the website tool.")
    return value


def _open_website(raw_url: str, browser: str = "default") -> dict[str, Any]:
    url = _normalize_website_url(raw_url)
    browser = (browser or "default").strip().lower()
    if browser not in BROWSER_CANDIDATES:
        raise ValueError("Choose the default browser, Brave, Firefox or Chromium.")
    executable = None
    for candidate in BROWSER_CANDIDATES[browser]:
        executable = shutil.which(candidate)
        if executable:
            break
    if not executable:
        label = "system default browser" if browser == "default" else browser.capitalize()
        return {
            "ok": False,
            "error": f"{label} browser is not installed or its launcher is not on PATH.",
            "url": url,
            "browser": browser,
        }
    try:
        child = subprocess.Popen(
            [executable, url],
            cwd=str(WORKSPACE),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return {
            "ok": True,
            "action": "open_website",
            "url": url,
            "browser": browser,
            "executable": Path(executable).name,
            "pid": child.pid,
        }
    except OSError as exc:
        return {"ok": False, "url": url, "browser": browser, "error": str(exc)}


def _resolve_application_command(application: str) -> list[str] | None:
    """Resolve the installed terminal; prefer Ptyxis on Rocky Linux 10."""
    if application == "terminal":
        for candidate in TERMINAL_CANDIDATES:
            executable = shutil.which(candidate)
            if executable:
                return [executable]
        return None
    command = APPLICATIONS.get(application)
    if not command:
        return None
    executable = shutil.which(command[0])
    if not executable:
        return None
    return [executable, *command[1:]]



def _safe_workspace_path(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("A workspace-relative path is required.")
    candidate = (WORKSPACE / raw_path).resolve()
    root = WORKSPACE.resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError("Path is outside the JARVIS workspace.")
    return candidate


def _run_fixed(argv: list[str], cwd: Path, timeout: int = 25) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=False,
        )
        return {
            "ok": completed.returncode == 0,
            "exit_code": completed.returncode,
            "stdout": completed.stdout[-12000:],
            "stderr": completed.stderr[-6000:],
        }
    except FileNotFoundError:
        return {"ok": False, "error": f"Required program not installed: {argv[0]}"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Command timed out after {timeout} seconds."}
    except OSError as exc:
        return {"ok": False, "error": f"Could not run diagnostic: {exc}"}


def _system_status() -> dict[str, Any]:
    available_mb = None
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                available_mb = int(line.split()[1]) // 1024
                break
    except (OSError, ValueError, IndexError):
        pass

    disk = shutil.disk_usage(PROJECT_ROOT)
    ollama = {"ok": False, "error": "Ollama API not reachable"}
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as response:
            ollama = {"ok": response.status == 200}
    except Exception as exc:
        ollama = {"ok": False, "error": type(exc).__name__}

    return {
        "ok": True,
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "available_ram_mb": available_mb,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "ollama": ollama,
    }


def _execute_registered(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "system_status":
        return _system_status()

    if name == "open_google_search":
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("A Google search query is required.")
        return {
            "ok": True,
            "action": "open_google_search",
            "query": query.strip()[:500],
            "message": "Google Search is ready to open in your desktop browser.",
        }

    if name == "open_website":
        return _open_website(arguments.get("url", ""), arguments.get("browser", "default"))

    if name == "list_workspace":
        target = _safe_workspace_path(arguments.get("path", "."))
        if not target.exists():
            return {"ok": False, "error": "Workspace path does not exist."}
        if not target.is_dir():
            return {"ok": False, "error": "Requested workspace path is not a directory."}
        items = []
        for child in sorted(target.iterdir(), key=lambda p: p.name.lower())[:150]:
            if child.is_symlink():
                items.append({"name": child.name, "type": "symlink", "size_bytes": None})
                continue
            items.append({
                "name": child.name,
                "type": "directory" if child.is_dir() else "file",
                "size_bytes": child.stat().st_size if child.is_file() else None,
            })
        return {"ok": True, "path": str(target.relative_to(WORKSPACE.resolve()) or "."), "items": items}

    if name == "read_workspace_file":
        target = _safe_workspace_path(arguments.get("path", ""))
        if not target.is_file():
            return {"ok": False, "error": "File not found in JARVIS workspace."}
        if target.stat().st_size > MAX_FILE_BYTES:
            return {"ok": False, "error": "File exceeds the 64 KiB read limit."}
        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return {"ok": False, "error": "This tool only reads UTF-8 text files."}
        return {"ok": True, "path": str(target.relative_to(WORKSPACE.resolve())), "content": content}

    if name == "terminal_diagnostic":
        diagnostic = arguments.get("diagnostic")
        if diagnostic not in DIAGNOSTICS:
            raise ValueError("Diagnostic is not registered.")
        argv, cwd = DIAGNOSTICS[diagnostic]
        return _run_fixed(argv, cwd)

    if name == "run_terminal_command":
        return _run_safe_terminal_command(arguments.get("command", ""))

    if name == "run_project_tests":
        return _run_fixed(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            PROJECT_ROOT,
            timeout=180,
        )

    if name == "self_audit":
        from .github_self_improvement import run_self_audit
        return run_self_audit()

    if name == "open_application":
        application = arguments.get("application")
        if application not in APPLICATIONS:
            raise ValueError("Application is not registered.")
        command = _resolve_application_command(application)
        if not command:
            if application == "terminal":
                return {
                    "ok": False,
                    "error": (
                        "No supported terminal emulator was found. Rocky Linux 10 uses "
                        "Ptyxis. Install it with: sudo dnf install ptyxis"
                    ),
                    "checked": list(TERMINAL_CANDIDATES),
                }
            return {"ok": False, "error": f"{application} is not installed ({APPLICATIONS[application][0]})."}
        try:
            child = subprocess.Popen(
                command,
                cwd=str(WORKSPACE),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                shell=False,
            )
            return {"ok": True, "application": application, "pid": child.pid}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    if name == "apply_project_patch":
        from .project_engineer import apply_proposal
        return apply_proposal(arguments)

    if name == "create_workspace_file":
        target = _safe_workspace_path(arguments.get("path", ""))
        content = arguments.get("content")
        if not isinstance(content, str):
            raise ValueError("File content must be text.")
        if len(content.encode("utf-8")) > MAX_CREATE_BYTES:
            raise ValueError("New file content exceeds the 24 KiB limit.")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("x", encoding="utf-8") as handle:
                handle.write(content)
        except FileExistsError:
            return {"ok": False, "error": "File already exists; JARVIS will not overwrite it."}
        return {"ok": True, "created": str(target.relative_to(WORKSPACE.resolve()))}

    raise ValueError("Tool is not registered.")


def _parse_json_object(raw: str) -> dict[str, Any]:
    """Compatibility wrapper for the model gateway JSON parser."""
    from ..modules.model_gateway import parse_json_object
    return parse_json_object(raw)


async def _model_plan(
    user_request: str,
    images: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Ask the dedicated model gateway to choose from the registered tool catalogue."""
    from ..modules.model_gateway import route_tool_request
    return await route_tool_request(user_request, TOOL_CATALOG, images=images)

def _validate_plan(plan: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    tool = plan.get("tool")
    arguments = plan.get("arguments", {})
    reason = str(plan.get("reason", ""))[:500]
    known = {item["name"]: item for item in TOOL_CATALOG}

    if tool == "unsupported":
        raise ValueError("I don't have an approved tool for that action yet. " + reason)
    if tool not in known:
        raise ValueError("The model selected an unknown tool. No action was executed.")
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object.")

    allowed_keys = {
        "ask_ai": {"question"},
        "web_research": {"query"},
        "open_google_search": {"query"},
        "open_website": {"url", "browser"},
        "system_status": set(),
        "list_workspace": {"path"},
        "read_workspace_file": {"path"},
        "terminal_diagnostic": {"diagnostic"},
        "run_terminal_command": {"command"},
        "run_project_tests": set(),
        "self_audit": set(),
        "project_engineer": {"request"},
        "open_application": {"application"},
        "prepare_message": {"provider", "contact", "message"},
        "create_workspace_file": {"path", "content"},
    }[tool]
    if set(arguments) - allowed_keys:
        raise ValueError("The model supplied unexpected tool arguments.")

    if tool == "ask_ai":
        question = arguments.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError("The question is missing.")
        arguments = {"question": question[:4000]}
    elif tool == "web_research" or tool == "open_google_search":
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("A search query is required.")
        arguments = {"query": query.strip()[:1000]}
    elif tool == "open_website":
        url = _normalize_website_url(arguments.get("url", ""))
        browser = arguments.get("browser", "default")
        if not isinstance(browser, str) or browser.strip().lower() not in BROWSER_CANDIDATES:
            raise ValueError("Choose the default browser, Brave, Firefox or Chromium.")
        arguments = {"url": url, "browser": browser.strip().lower()}
    elif tool == "system_status" or tool == "run_project_tests" or tool == "self_audit":
        arguments = {}
    elif tool == "project_engineer":
        request = arguments.get("request")
        if not isinstance(request, str) or not request.strip():
            raise ValueError("The exact error or requested code change is required.")
        arguments = {"request": request.strip()[:4000]}
    elif tool == "list_workspace":
        path = arguments.get("path", ".")
        _safe_workspace_path(path)
        arguments = {"path": path}
    elif tool == "read_workspace_file":
        path = arguments.get("path")
        _safe_workspace_path(path)
        arguments = {"path": path}
    elif tool == "terminal_diagnostic":
        diagnostic = arguments.get("diagnostic")
        if diagnostic not in DIAGNOSTICS:
            raise ValueError("The requested terminal diagnostic is not approved.")
        arguments = {"diagnostic": diagnostic}
    elif tool == "run_terminal_command":
        command = arguments.get("command")
        argv = _parse_safe_terminal_command(command)
        arguments = {"command": shlex.join(argv)}
    elif tool == "open_application":
        app_id = arguments.get("application")
        if app_id not in APPLICATIONS:
            raise ValueError("The requested application is not on the approved list.")
        arguments = {"application": app_id}
    elif tool == "prepare_message":
        provider = arguments.get("provider", "auto")
        contact = arguments.get("contact")
        message = arguments.get("message")
        if provider not in {"auto", "whatsapp", "telegram", "slack", "discord", "line", "gmail", "outlook"}:
            raise ValueError("Choose a supported messaging provider.")
        if not isinstance(contact, str) or not contact.strip() or len(contact) > 200:
            raise ValueError("The recipient must be a saved contact name.")
        if not isinstance(message, str) or not message.strip() or len(message) > 12000:
            raise ValueError("The message text must contain 1–12,000 characters.")
        arguments = {"provider": provider, "contact": contact.strip(), "message": message.strip()}
    elif tool == "create_workspace_file":
        path = arguments.get("path")
        content = arguments.get("content")
        _safe_workspace_path(path)
        if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_CREATE_BYTES:
            raise ValueError("File content is missing or exceeds the 24 KiB limit.")
        arguments = {"path": path, "content": content}

    return tool, arguments, reason


def _save_pending(
    tool: str,
    arguments: dict[str, Any],
    reason: str,
    preview: str,
    risk: str = "MEDIUM",
) -> str:
    now = time.time()
    with _PENDING_LOCK:
        expired = [key for key, item in _PENDING.items() if now - item["created_at"] > PLAN_TTL_SECONDS]
        for key in expired:
            old = _PENDING.pop(key, None)
            if old:
                from .permission_guardian import request_decided
                request_decided(key, old["tool"], False, "EXPIRED")
        plan_id = secrets.token_urlsafe(18)
        item = {
            "tool": tool,
            "arguments": arguments,
            "reason": reason,
            "preview": preview,
            "risk": risk,
            "created_at": now,
            "expires_at": now + PLAN_TTL_SECONDS,
        }
        _PENDING[plan_id] = item

    from .permission_guardian import request_created
    request_created(
        plan_id,
        tool,
        reason,
        risk,
        preview,
        item["expires_at"],
    )
    return plan_id


def pending_permissions() -> list[dict[str, Any]]:
    now = time.time()
    expired: list[tuple[str, dict[str, Any]]] = []
    pending: list[dict[str, Any]] = []
    with _PENDING_LOCK:
        for key, item in list(_PENDING.items()):
            if now - item["created_at"] > PLAN_TTL_SECONDS:
                expired.append((key, _PENDING.pop(key)))
            else:
                pending.append({
                    "plan_id": key,
                    "tool": item["tool"],
                    "reason": item["reason"],
                    "preview": item["preview"],
                    "risk": item["risk"],
                    "created_at": item["created_at"],
                    "expires_at": item["expires_at"],
                })
    if expired:
        from .permission_guardian import request_decided
        for key, item in expired:
            request_decided(key, item["tool"], False, "EXPIRED")
    return sorted(pending, key=lambda item: item["created_at"])


def _quick_plan(user_request: str) -> dict[str, Any] | None:
    """Deterministic routing for common, explicitly named safe actions."""
    text = user_request.strip().lower()
    time_date_phrases = (
        "what time is it", "what is the time", "what's the time", "whats the time",
        "tell me the time", "current time", "time right now", "time in ",
        "what is today's date", "what's today's date", "what is todays date",
        "todays date", "today's date", "what date is it", "what day is it",
        "how many days until", "how many days left until", "days until",
        "days left until", "how many days between", "days between",
        "date difference", "difference between dates", "what date will it be",
        "what day will it be", "days from now", "date in ",
    )
    if any(phrase in text for phrase in time_date_phrases):
        return {
            "tool": "ask_ai",
            "arguments": {"question": user_request.strip()},
            "reason": (
                "You asked for the current time/date or a date calculation. "
                "Use JARVIS's built-in clock or its discovered MCP time tools."
            ),
        }

    # Exact message text is extracted locally so the model cannot rewrite it.
    # The tool creates a draft only; the owner must approve the saved message.
    message_match = re.match(
        r"^(?:please\\s+)?(?:(?:open\\s+)?(?P<provider>whatsapp|telegram|slack|discord|line|gmail|outlook)\\s+and\\s+)?"
        r"(?:message|text|send\\s+(?:a\\s+)?message\\s+to|tell)\\s+"
        r"(?P<contact>.+?)\\s+(?:with\\s+)?(?P<quote>[\"'])(?P<message>.+?)(?P=quote)\\s*$",
        user_request.strip(),
        re.IGNORECASE,
    )
    if message_match:
        provider = (message_match.group("provider") or "auto").lower()
        return {
            "tool": "prepare_message",
            "arguments": {
                "provider": provider,
                "contact": message_match.group("contact").strip(),
                "message": message_match.group("message"),
            },
            "reason": "You asked JARVIS to prepare this exact message for a saved contact. It will wait for your separate approval before any send or WhatsApp handoff.",
        }

    command_prefixes = ("run terminal command ", "run command ", "execute command ")
    for prefix in command_prefixes:
        if text.startswith(prefix):
            command = user_request.strip()[len(prefix):].strip()
            return {
                "tool": "run_terminal_command",
                "arguments": {"command": command},
                "reason": "You explicitly asked JARVIS to run this local command. It will be shown for approval before execution.",
            }


    website_match = re.match(
        r"^(?:please\s+)?(?:open|visit|go to|navigate to)\s+(.+?)(?:\s+in\s+(brave|firefox|chromium|default)(?:\s+browser)?)?$",
        text,
    )
    if website_match:
        site = website_match.group(1).strip().rstrip(".,!?")
        browser = (website_match.group(2) or "default").lower()
        website_aliases = {"youtube", "youtube.com", "github", "github.com", "google", "google.com", "chatgpt", "chatgpt.com", "stackoverflow", "stackoverflow.com", "wikipedia", "wikipedia.org"}
        if site.lower() in website_aliases or "://" in site or "." in site:
            try:
                url = _normalize_website_url(site)
            except ValueError:
                url = ""
            if url:
                return {
                    "tool": "open_website",
                    "arguments": {"url": url, "browser": browser},
                    "reason": "You asked JARVIS to open a website in the requested browser.",
                }

    direct = [
        (("open google for ", "open google search for ", "open google and search "),
         {"tool": "open_google_search", "arguments": {"query": user_request.strip()}, "reason": "You asked JARVIS to open a Google search page in your browser."}),
        (("google ", "google search", "search google for", "search the web", "search online", "look up online", "find the latest", "latest news", "what is trending", "what's trending", "trend research", "research "),
         {"tool": "web_research", "arguments": {"query": user_request.strip()}, "reason": "You asked JARVIS to search public web sources for current information."}),
        (("fix yourself", "fix your own bugs", "fix the code", "fix this code", "debug this", "debug the code", "debug the project", "there is an error", "there's an error", "there is some error", "i have an error", "find the error", "fix the error", "repair the code", "repair the project", "change the master code", "change master code", "modify the master code", "update the master code", "change the codebase", "modify the codebase", "improve the codebase"),
         {"tool": "project_engineer", "arguments": {"request": user_request.strip()}, "reason": "You asked JARVIS to inspect its project code and repair safe source files automatically after validation. Administrator/security paths remain approval-gated."}),
        (("audit yourself", "self audit", "self-audit", "review your own code", "places you can improve", "improve yourself"),
         {"tool": "self_audit", "arguments": {}, "reason": "You explicitly asked JARVIS to run its read-only project checks. This reports defects but does not edit files."}),
        (("run tests", "run the tests", "test this project", "execute tests"),
         {"tool": "run_project_tests", "arguments": {}, "reason": "You explicitly requested the JARVIS test suite."}),
        (("git status", "check git changes", "show git changes"),
         {"tool": "terminal_diagnostic", "arguments": {"diagnostic": "git_status"}, "reason": "Read-only Git status."}),
        (("ollama list", "show installed models", "show installed ollama models", "list ollama models"),
         {"tool": "terminal_diagnostic", "arguments": {"diagnostic": "ollama_models"}, "reason": "Read-only list of local Ollama models."}),
        (("list files", "show files", "list workspace", "show workspace"),
         {"tool": "list_workspace", "arguments": {"path": "."}, "reason": "List the configured JARVIS workspace."}),
        (("check ram", "check memory", "system status", "system information", "check my system"),
         {"tool": "system_status", "arguments": {}, "reason": "Read-only local system status."}),
        (("open terminal",),
         {"tool": "open_application", "arguments": {"application": "terminal"}, "reason": "Open the GNOME terminal application."}),
        (("open files", "open file manager"),
         {"tool": "open_application", "arguments": {"application": "files"}, "reason": "Open the GNOME file manager."}),
        (("open browser", "launch browser"),
         {"tool": "open_application", "arguments": {"application": "browser"}, "reason": "Open the configured browser."}),
        (("open vscode", "open vs code", "open code editor"),
         {"tool": "open_application", "arguments": {"application": "code_editor"}, "reason": "Open Visual Studio Code."}),
        (("open kicad", "launch kicad"),
         {"tool": "open_application", "arguments": {"application": "kicad"}, "reason": "Open KiCad."}),
        (("open gtkwave", "launch gtkwave", "open waveform viewer"),
         {"tool": "open_application", "arguments": {"application": "gtkwave"}, "reason": "Open GTKWave waveform viewer."}),
        (("open ngspice", "launch ngspice"),
         {"tool": "open_application", "arguments": {"application": "ngspice"}, "reason": "Open ngspice."}),
        (("open klayout", "launch klayout"),
         {"tool": "open_application", "arguments": {"application": "klayout"}, "reason": "Open KLayout."}),
    ]
    for phrases, plan in direct:
        if any(phrase in text for phrase in phrases):
            return plan

    # Robustly catch natural phrasings beyond the exact examples above.
    project_actions = ("fix", "debug", "repair", "change", "edit", "modify", "update", "improve", "inspect", "find", "trace")
    project_targets = ("code", "codebase", "project", "master", "bug", "bugs", "error", "errors", "application", "app", "repository", "repo")
    if any(action in text for action in project_actions) and any(target in text for target in project_targets):
        return {
            "tool": "project_engineer",
            "arguments": {"request": user_request.strip()},
            "reason": "You asked JARVIS to inspect the project and repair safe source files automatically after validation. Administrator/security paths remain approval-gated.",
        }
    return None


async def handle_request(
    user_request: str,
    images: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    if not isinstance(user_request, str) or not user_request.strip():
        raise ValueError("Enter a command or question.")
    if len(user_request) > 4000:
        raise ValueError("Request exceeds the 4,000-character limit.")

    plan = _quick_plan(user_request.strip()) or await _model_plan(user_request.strip(), images=images)
    tool, arguments, reason = _validate_plan(plan)

    if tool == "prepare_message":
        from .services.messaging_hub import prepare_outbound_message
        try:
            draft = prepare_outbound_message(
                arguments["provider"], arguments["contact"], arguments["message"]
            )
        except ValueError as exc:
            return {"status": "completed", "tool": tool, "message": str(exc)}
        return {
            "status": "message_approval_required",
            "tool": tool,
            "draft_id": draft["draft_id"],
            "provider": draft["provider"],
            "contact_name": draft["contact_name"],
            "message_preview": draft["message_preview"],
            "message": draft["message"],
            "approval_required": True,
        }

    if tool == "ask_ai":
        from ..ai import answer
        from .permission_guardian import action_completed
        response = await answer(arguments["question"], {}, images=images)
        action_completed(tool, "COMPLETED", "Assistant answered a text query.")
        return {"status": "completed", "tool": tool, "message": response}

    if tool == "web_research":
        from ..config import get_web_research_enabled, get_searxng_urls
        from .web_research import search_with_fallback
        from ..ai import learn_from_research
        query = arguments["query"]
        if not get_web_research_enabled():
            raise ValueError("Web research is disabled. Set WEB_RESEARCH_ENABLED=true in .env.")
        results = await search_with_fallback(query, get_searxng_urls())
        if not results:
            from .permission_guardian import action_completed
            action_completed(tool, "NO_RESULTS", "Search providers returned no public results.")
            return {
                "status": "completed",
                "tool": tool,
                "message": "I could not retrieve public web results. Check your internet connection or search provider.",
                "result": {"query": query, "sources": []},
            }
        note = await learn_from_research(query, results)
        sources = [
            {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("content", "")[:500]}
            for item in results[:8]
        ]
        summary = str(note.get("summary", "")).strip()
        facts = note.get("facts", [])
        caveats = note.get("caveats", [])
        message = summary or "I found web sources but could not produce a summary."
        if facts:
            message += "\\n\\nKey findings:\\n" + "\\n".join(f"- {str(item)}" for item in facts[:8])
        if caveats:
            message += "\\n\\nCaveats:\\n" + "\\n".join(f"- {str(item)}" for item in caveats[:5])
        message += "\\n\\nSources:\\n" + "\\n".join(
            f"- {item['title'] or item['url']}: {item['url']}" for item in sources if item["url"]
        )
        from .permission_guardian import action_completed
        action_completed(tool, "COMPLETED", f"Returned {len(sources)} source links.")
        return {
            "status": "completed",
            "tool": tool,
            "message": message,
            "result": {"query": query, "note": note, "sources": sources},
        }

    if tool == "project_engineer":
        from .project_engineer import ProjectEngineerError, prepare_repair, apply_proposal
        from .permission_guardian import action_completed
        try:
            proposal = await prepare_repair(arguments["request"])
        except ProjectEngineerError as exc:
            action_completed(tool, "ERROR", str(exc)[:400])
            return {
                "status": "completed",
                "tool": tool,
                "message": "PROJECT INSPECTION FAILED: " + str(exc),
            }
        report = proposal.get("report", {})
        if proposal.get("status") != "patch_ready":
            action_completed(tool, "INSPECTION_COMPLETE", "Project scan completed; no patch was prepared.")
            return {
                "status": "completed",
                "tool": tool,
                "message": proposal.get("message", "Project inspection completed. No files were changed."),
                "result": report,
            }

        # Safe project source repairs are auto-applied inside the approved feature branch.
        # project_engineer validates protected paths, hashes, clean target files and limits,
        # then rolls all changed files back if post-change checks fail.
        from .permission_guardian import requires_admin_approval_path
        privileged_paths = [
            patch["path"] for patch in proposal["patches"]
            if requires_admin_approval_path(patch["path"])
        ]
        if privileged_paths:
            reason = (
                "This repair touches administrator, security or credential-related source paths: "
                + ", ".join(privileged_paths[:8])
            )
            plan_id = _save_pending(
                "apply_project_patch", {"patches": proposal["patches"]}, reason,
                proposal["preview"], "HIGH",
            )
            return {
                "status": "approval_required",
                "plan_id": plan_id,
                "tool": tool,
                "risk": "HIGH",
                "reason": reason,
                "preview": proposal["preview"],
                "message": "Administrator/security files require your approval before they are changed.",
                "result": report,
                "changed_file_count": len(proposal["patches"]),
            }

        try:
            applied = apply_proposal({"patches": proposal["patches"]})
        except ProjectEngineerError as exc:
            action_completed(tool, "REPAIR_BLOCKED_OR_ROLLED_BACK", str(exc)[:300])
            return {
                "status": "completed",
                "tool": tool,
                "message": "I prepared a safe repair, but did not leave changes behind: " + str(exc),
                "result": report,
            }
        action_completed(
            tool,
            "REPAIR_APPLIED",
            f"Applied {len(applied.get('changed_files', []))} protected-scope source repair(s) after post-change checks.",
        )
        return {
            "status": "completed",
            "tool": tool,
            "message": applied.get("message", "The safe JARVIS source repair passed its checks."),
            "result": {**report, "repair": applied},
        }

    if tool == "create_workspace_file":
        from .permission_guardian import requires_admin_approval_path
        if requires_admin_approval_path(arguments["path"]):
            reason = reason or "Administrator/security file creation requires explicit approval."
            preview = f"Create administrator/security file: {arguments['path']}"
            plan_id = _save_pending(tool, arguments, reason, preview, "HIGH")
            return {
                "status": "approval_required",
                "plan_id": plan_id,
                "tool": tool,
                "risk": "HIGH",
                "reason": reason,
                "preview": preview,
                "message": "Administrator/security file creation requires your approval.",
            }

    definition = next(item for item in TOOL_CATALOG if item["name"] == tool)
    if definition["risk"] == "MEDIUM":
        if tool == "run_project_tests":
            preview = "Command: python -m unittest discover -s tests -v"
        elif tool == "self_audit":
            preview = "Read-only checks: Python unit tests, Python compile, Electron/dashboard JavaScript syntax, shell script syntax, git diff --check and branch/working-tree status. No files are modified."
        elif tool == "open_google_search":
            preview = "Open Google Search in the default browser for query: " + arguments["query"]
        elif tool == "open_application":
            preview = f"Application: {arguments['application']}"
        elif tool == "run_terminal_command":
            preview = (
                "Terminal command (runs as your normal Linux user, without a shell):\\n"
                + arguments["command"]
                + "\\nWorking directory: " + str(WORKSPACE)
            )
        elif tool == "create_workspace_file":
            preview = f"New workspace file: {arguments['path']}\\nFull content to be written:\\n{arguments['content']}"
        else:
            preview = definition["description"]
        plan_id = _save_pending(tool, arguments, reason, preview, definition["risk"])
        return {
            "status": "approval_required",
            "plan_id": plan_id,
            "tool": tool,
            "risk": definition["risk"],
            "reason": reason or definition["description"],
            "preview": preview,
            "message": f"Approval required before I {definition['description'].lower()}",
        }

    result = await asyncio.to_thread(_execute_registered, tool, arguments)
    from .permission_guardian import action_completed
    action_completed(tool, "COMPLETED", "Read-only registered tool executed.")
    return {
        "status": "completed",
        "tool": tool,
        "message": json.dumps(result, ensure_ascii=False, indent=2),
        "result": result,
    }


def execute_approved_plan(plan_id: str, confirmed: bool) -> dict[str, Any]:
    with _PENDING_LOCK:
        item = _PENDING.pop(plan_id, None)
    if item is None:
        raise ValueError("This approval request has expired or was already used.")

    from .permission_guardian import request_decided, action_completed
    if time.time() > item.get("expires_at", item["created_at"] + PLAN_TTL_SECONDS):
        request_decided(plan_id, item["tool"], False, "EXPIRED")
        raise ValueError("This approval request has expired. Ask JARVIS to prepare it again.")
    if not confirmed:
        request_decided(plan_id, item["tool"], False, "REJECTED")
        return {"status": "cancelled", "message": "Action cancelled. Nothing was executed."}

    request_decided(plan_id, item["tool"], True, "APPROVED")
    try:
        result = _execute_registered(item["tool"], item["arguments"])
    except Exception as exc:
        action_completed(item["tool"], "ERROR", type(exc).__name__)
        raise
    action_completed(item["tool"], "COMPLETED", "Approved action executed.")
    return {
        "status": "completed",
        "tool": item["tool"],
        "message": json.dumps(result, ensure_ascii=False, indent=2),
        "result": result,
    }
