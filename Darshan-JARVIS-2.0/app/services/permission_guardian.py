"""Permission Guardian audit log for JARVIS.

This module records tool permission requests and outcomes without recording
secrets, arbitrary command strings, or full tool arguments. Pending execution
plans remain in the agent runtime and expire after five minutes.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVENT_DIR = PROJECT_ROOT / "data"
EVENT_PATH = EVENT_DIR / "permission_guardian.jsonl"
_LOCK = threading.Lock()

ADMIN_PATH_PARTS = {
    "admin", "administrator", "security", "credentials", "secrets",
    ".ssh", "systemd", "polkit", "sudoers", "certificates", "keys",
    "private", "auth", "identity",
}
ADMIN_FILE_NAMES = {
    ".env", ".env.local", ".env.production", ".env.development",
    "credentials.json", "secrets.json", "token.json", "id_rsa",
    "id_ed25519", "sudoers", "authorized_keys",
}
ADMIN_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".keystore")


def requires_admin_approval_path(relative_path: str) -> bool:
    """Identify administrator, credential, security or OS-control files."""
    from pathlib import PurePosixPath
    if not isinstance(relative_path, str) or not relative_path.strip():
        return True
    normalized = relative_path.replace("\\", "/").strip()
    parts = {part.lower() for part in PurePosixPath(normalized).parts}
    name = PurePosixPath(normalized).name.lower()
    return bool(parts & ADMIN_PATH_PARTS) or name in ADMIN_FILE_NAMES or name.endswith(ADMIN_SUFFIXES)


def _append(event: dict[str, Any]) -> None:
    EVENT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
    with _LOCK:
        fd = os.open(EVENT_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(payload)
        except Exception:
            # fdopen owns and closes the descriptor even when write fails.
            raise


def request_created(
    request_id: str,
    tool: str,
    reason: str,
    risk: str,
    preview: str,
    expires_at: float,
) -> None:
    _append({
        "timestamp": time.time(),
        "event": "permission_requested",
        "request_id": request_id,
        "tool": tool,
        "reason": str(reason)[:500],
        "risk": risk,
        "preview": str(preview)[:1200],
        "expires_at": expires_at,
        "status": "PENDING",
    })


def request_decided(request_id: str, tool: str, approved: bool, outcome: str) -> None:
    _append({
        "timestamp": time.time(),
        "event": "permission_decided",
        "request_id": request_id,
        "tool": tool,
        "approved": bool(approved),
        "outcome": str(outcome)[:120],
    })


def action_completed(tool: str, outcome: str, detail: str = "") -> None:
    _append({
        "timestamp": time.time(),
        "event": "tool_action",
        "tool": str(tool)[:80],
        "outcome": str(outcome)[:120],
        "detail": str(detail)[:300],
    })


def recent_events(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    if not EVENT_PATH.is_file():
        return []
    events: list[dict[str, Any]] = []
    try:
        with _LOCK:
            with EVENT_PATH.open("r", encoding="utf-8") as handle:
                lines = handle.readlines()[-limit:]
        for line in lines:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                events.append(item)
    except OSError:
        return []
    return list(reversed(events))


def status() -> dict[str, Any]:
    events = recent_events(100)
    request_states: dict[str, str] = {}
    for item in reversed(events):
        request_id = item.get("request_id")
        if not request_id:
            continue
        if item.get("event") == "permission_requested":
            request_states.setdefault(request_id, "PENDING")
        elif item.get("event") == "permission_decided":
            request_states[request_id] = str(item.get("outcome", "DECIDED"))
    pending_count = sum(1 for state in request_states.values() if state == "PENDING")
    return {
        "name": "JARVIS Permission Guardian",
        "state": "MONITORING",
        "events_logged": len(events),
        "pending_approval_events": pending_count,
        "audit_log": str(EVENT_PATH),
        "policy": (
            "Routine local assistant actions and safe workspace files run without approval. "
            "Administrator, credential, security, operating-system, financial, phone and remote-account writes remain gated."
        ),
    }
