"""Engineering workbench helpers.

The workbench exposes safe workspace inspection, bounded text reading,
predefined read-only diagnostics and approval-gated creation of new files.
It intentionally does not accept arbitrary terminal command strings.
"""
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path
from typing import Any

from . import agent_runtime

MAX_EDITOR_READ_BYTES = 128 * 1024
MAX_NEW_FILE_BYTES = 24 * 1024
MAX_WORKSPACE_ITEMS = 200

PROTECTED_PARTS = {
    ".env", ".venv", ".git", "node_modules", "__pycache__", "data",
    "logs", "models", "secrets", "credentials", "keystore",
}
READABLE_SUFFIXES = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".css",
    ".json", ".toml", ".yaml", ".yml", ".md", ".txt", ".sh", ".sv", ".v",
    ".vh", ".vhd", ".vhdl", ".c", ".h", ".cpp", ".hpp", ".ino", ".tcl",
    ".sdc", ".xdc", ".sp", ".cir", ".net", ".pcf", ".xdc", ".xml",
}


def _safe_target(relative_path: str) -> Path:
    target = agent_runtime._safe_workspace_path(relative_path)
    parts = {part.lower() for part in Path(relative_path).parts}
    if parts & PROTECTED_PARTS:
        raise ValueError("This workspace path is protected.")
    return target


def list_files(relative_path: str = ".") -> dict[str, Any]:
    target = _safe_target(relative_path)
    if not target.exists():
        raise FileNotFoundError("Workspace directory does not exist.")
    if not target.is_dir():
        raise ValueError("Workspace path is not a directory.")

    entries: list[dict[str, Any]] = []
    for item in sorted(target.iterdir(), key=lambda value: (not value.is_dir(), value.name.lower())):
        if item.name.lower() in PROTECTED_PARTS or item.name.startswith("."):
            continue
        try:
            if item.is_symlink():
                entries.append({"name": item.name, "type": "symlink", "size_bytes": None})
            elif item.is_dir():
                entries.append({"name": item.name, "type": "directory", "size_bytes": None})
            elif item.is_file():
                entries.append({"name": item.name, "type": "file", "size_bytes": item.stat().st_size})
        except OSError:
            continue
        if len(entries) >= MAX_WORKSPACE_ITEMS:
            break
    display_path = "." if target == agent_runtime.WORKSPACE.resolve() else str(
        target.relative_to(agent_runtime.WORKSPACE.resolve())
    )
    return {"ok": True, "path": display_path, "items": entries}


def read_file(relative_path: str) -> dict[str, Any]:
    target = _safe_target(relative_path)
    if not target.is_file():
        raise FileNotFoundError("Workspace file does not exist.")
    if target.suffix.lower() not in READABLE_SUFFIXES:
        raise ValueError("This file type is not available in the text editor.")
    size = target.stat().st_size
    if size > MAX_EDITOR_READ_BYTES:
        raise ValueError("File exceeds the 128 KiB editor read limit.")
    try:
        data = target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("The selected file is not UTF-8 text.") from exc
    return {"ok": True, "path": relative_path, "content": data, "size_bytes": size}


def run_diagnostic(diagnostic_id: str) -> dict[str, Any]:
    item = agent_runtime.DIAGNOSTICS.get(diagnostic_id)
    if item is None:
        raise ValueError("Diagnostic is not registered.")
    argv, cwd = item
    return agent_runtime._run_fixed(argv, cwd, timeout=30)


def toolchain_status() -> dict[str, Any]:
    commands = {
        "Git": "git",
        "Python": "python3",
        "VS Code": "code",
        "KiCad CLI": "kicad-cli",
        "KiCad": "kicad",
        "Verilator": "verilator",
        "Icarus Verilog": "iverilog",
        "Yosys": "yosys",
        "OpenROAD": "openroad",
        "Magic": "magic",
        "KLayout": "klayout",
        "ngspice": "ngspice",
        "GTKWave": "gtkwave",
        "Ollama": "ollama",
    }
    tools: list[dict[str, Any]] = []
    for label, command in commands.items():
        path = shutil.which(command)
        tools.append({
            "name": label,
            "command": command,
            "installed": bool(path),
            "path": path or "",
        })

    try:
        qiskit_installed = importlib.util.find_spec("qiskit") is not None
    except (ImportError, ValueError):
        qiskit_installed = False
    tools.append({
        "name": "Qiskit",
        "command": "python package",
        "installed": qiskit_installed,
        "path": "Python environment" if qiskit_installed else "",
    })
    installed = sum(1 for tool in tools if tool["installed"])
    return {
        "tools": tools,
        "installed": installed,
        "total": len(tools),
        "message": f"{installed} of {len(tools)} engineering tools detected in the JARVIS service environment.",
    }


def _requires_admin_approval(relative_path: str) -> bool:
    from .permission_guardian import requires_admin_approval_path
    return requires_admin_approval_path(relative_path)


def propose_new_file(relative_path: str, content: str, reason: str = "Create a new engineering workspace file") -> dict[str, Any]:
    if not isinstance(content, str):
        raise ValueError("File content must be text.")
    if len(content.encode("utf-8")) > MAX_NEW_FILE_BYTES:
        raise ValueError("New file content exceeds the 24 KiB limit.")
    target = _safe_target(relative_path)
    if target.exists():
        raise ValueError("That path already exists. JARVIS will not overwrite files.")
    if not target.parent.is_dir():
        raise ValueError("The parent folder must already exist in the workspace.")
    if target.suffix.lower() not in READABLE_SUFFIXES:
        raise ValueError("The editor only creates supported text/code file types.")
    preview = (
        f"Create new file: {relative_path}\n"
        f"Size: {len(content.encode('utf-8'))} bytes\n"
        "The file will be created only if you approve this request. Existing files cannot be overwritten."
    )
    if _requires_admin_approval(relative_path):
        plan_id = agent_runtime._save_pending(
            "create_workspace_file", {"path": relative_path, "content": content},
            reason[:500], preview, "HIGH",
        )
        return {
            "status": "approval_required",
            "plan_id": plan_id,
            "path": relative_path,
            "preview": preview,
            "message": "This administrator/security file requires your approval. Nothing has been written.",
        }

    # Ordinary workspace files are created immediately, without overwriting.
    try:
        with target.open("x", encoding="utf-8") as handle:
            handle.write(content)
    except FileExistsError as exc:
        raise ValueError("That file was created by another process; JARVIS will not overwrite it.") from exc
    from .permission_guardian import action_completed
    action_completed("create_workspace_file", "COMPLETED", f"Created {relative_path}")
    return {
        "status": "completed",
        "path": relative_path,
        "created": str(target.relative_to(agent_runtime.WORKSPACE.resolve())),
        "message": f"Created {relative_path}. Existing files are never overwritten.",
    }
