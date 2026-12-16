"""GitHub-backed self-improvement proposals with explicit per-change approval.

JARVIS may audit its own project and prepare a one-file change proposal. The
only write path is an authenticated decision endpoint requiring the user's
approval for the exact proposal. Writes are restricted to the existing
jarvis/reliability-foundation branch; main/master are never writable here.
"""
from __future__ import annotations

import base64
import difflib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKS_ROOT = PROJECT_ROOT.parent
DATA_ROOT = PROJECT_ROOT / "data"
PROPOSAL_DIR = DATA_ROOT / "github_self_improvement"
PROPOSAL_DIR.mkdir(parents=True, exist_ok=True)

REPOSITORY_OWNER = os.getenv("GITHUB_OWNER", "Darshan-electronics").strip()
REPOSITORY_NAME = os.getenv("GITHUB_REPOSITORY", "Works").strip()
TARGET_BRANCH = os.getenv("JARVIS_GITHUB_BRANCH", "jarvis/reliability-foundation").strip()
APPROVAL_PHRASE = "APPLY THIS EXACT PATCH TO THE JARVIS FEATURE BRANCH"
MAX_SOURCE_BYTES = 160 * 1024
MAX_DIFF_CHARS = 24000
ALLOWED_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".html", ".css", ".sh", ".md", ".yml", ".yaml", ".json", ".toml", ".txt"}
_FORBIDDEN_PARTS = {
    ".env", ".venv", "node_modules", "workspace", "data", "logs", "models",
    "__pycache__", ".git", "keystore", "secrets", "credentials",
}


class GitHubSelfImprovementError(RuntimeError):
    pass


def _validate_target() -> None:
    if TARGET_BRANCH in {"main", "master"}:
        raise GitHubSelfImprovementError("Self-improvement is blocked on the default branch.")
    if TARGET_BRANCH != "jarvis/reliability-foundation":
        raise GitHubSelfImprovementError(
            "The configured target is not the approved JARVIS feature branch."
        )
    if not REPOSITORY_OWNER or not REPOSITORY_NAME:
        raise GitHubSelfImprovementError("GitHub repository configuration is incomplete.")


def _validate_repo_path(raw_path: str) -> str:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Enter a repository-relative file path.")
    path = raw_path.strip().replace("\\", "/")
    if path.startswith("/") or path.startswith("./") or "\x00" in path:
        raise ValueError("Use a repository-relative path.")
    parts = Path(path).parts
    if not parts or parts[0] != "Darshan-JARVIS-2.0":
        raise ValueError("Self-improvement is restricted to Darshan-JARVIS-2.0/.")
    if any(part in {"", ".", ".."} or part.lower() in _FORBIDDEN_PARTS for part in parts):
        raise ValueError("This path is protected from self-modification.")
    if Path(path).suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError("This file type is not approved for self-improvement.")
    if any(part.lower().endswith((".pem", ".key", ".p12", ".pfx")) for part in parts):
        raise ValueError("Credential and key files are protected.")
    return path


def _github_token() -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        return token

    gh = shutil.which("gh")
    if gh:
        try:
            completed = subprocess.run(
                [gh, "auth", "token"],
                cwd=str(WORKS_ROOT),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
                shell=False,
            )
            if completed.returncode == 0 and completed.stdout.strip():
                return completed.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass

    raise GitHubSelfImprovementError(
        "GitHub is not authenticated for JARVIS. Install GitHub CLI and run "
        "'gh auth login', or configure GITHUB_TOKEN in the local JARVIS .env "
        "with Contents: Read and write permission. Never paste the token into chat."
    )


def _api(method: str, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    _validate_target()
    token = _github_token()
    url = f"https://api.github.com/repos/{REPOSITORY_OWNER}/{REPOSITORY_NAME}{endpoint}"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        with httpx.Client(timeout=20, follow_redirects=False) as client:
            response = client.request(method, url, headers=headers, json=payload)
    except httpx.HTTPError as exc:
        raise GitHubSelfImprovementError(f"GitHub network request failed: {type(exc).__name__}") from exc

    if response.status_code >= 400:
        try:
            detail = response.json().get("message", response.reason_phrase)
        except (ValueError, AttributeError):
            detail = response.reason_phrase
        if response.status_code == 401:
            message = "GitHub rejected the saved credentials. Re-authenticate with gh auth login."
        elif response.status_code == 403:
            message = "GitHub denied this action. The token needs repository Contents: Read and write permission."
        elif response.status_code == 404:
            message = "GitHub repository, branch, or file was not found, or the token cannot access it."
        elif response.status_code == 409:
            message = "GitHub reported a conflict. Refresh the branch and prepare a new proposal."
        else:
            message = f"GitHub API returned HTTP {response.status_code}: {str(detail)[:300]}"
        raise GitHubSelfImprovementError(message)

    if not response.content:
        return {}
    try:
        value = response.json()
    except ValueError as exc:
        raise GitHubSelfImprovementError("GitHub returned an invalid JSON response.") from exc
    if not isinstance(value, dict):
        raise GitHubSelfImprovementError("GitHub returned an unexpected response.")
    return value


def _branch_ref() -> dict[str, Any]:
    branch = quote(TARGET_BRANCH, safe="/")
    return _api("GET", f"/git/ref/heads/{branch}")


def _get_remote_file(path: str) -> dict[str, Any] | None:
    encoded = quote(path, safe="/")
    try:
        return _api("GET", f"/contents/{encoded}?ref={quote(TARGET_BRANCH, safe='/')}")
    except GitHubSelfImprovementError as exc:
        if "was not found" in str(exc):
            return None
        raise


def _decode_remote_content(item: dict[str, Any] | None) -> str:
    if not item:
        return ""
    if item.get("type") != "file" or not isinstance(item.get("content"), str):
        raise GitHubSelfImprovementError("The selected GitHub path is not a normal file.")
    raw = "".join(item["content"].split())
    try:
        return base64.b64decode(raw, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise GitHubSelfImprovementError("The existing GitHub file is not valid UTF-8 text.") from exc


def status() -> dict[str, Any]:
    try:
        _github_token()
        configured = True
    except GitHubSelfImprovementError:
        configured = False
    return {
        "repository": f"{REPOSITORY_OWNER}/{REPOSITORY_NAME}",
        "branch": TARGET_BRANCH,
        "write_target": "feature branch only",
        "configured_auth_available": configured,
        "pending_proposals": len(list_pending()),
        "approval_phrase": APPROVAL_PHRASE,
        "note": (
            "Every GitHub write requires a separate approval of the exact diff. "
            "The default branch is not writable through this tool."
        ),
    }


def create_proposal(path: str, new_content: str, reason: str) -> dict[str, Any]:
    _validate_target()
    path = _validate_repo_path(path)
    if not isinstance(new_content, str):
        raise ValueError("Proposed file content must be text.")
    encoded = new_content.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ValueError("The proposed file is larger than 160 KiB.")
    if not reason or not reason.strip():
        raise ValueError("Explain why this change is being proposed.")
    if len(reason) > 2000:
        raise ValueError("Proposal reason must be 2,000 characters or fewer.")

    _branch_ref()  # Validate the protected feature branch exists before reading.
    current = _get_remote_file(path)
    old_content = _decode_remote_content(current)
    old_sha = current.get("sha") if current else None
    if old_content == new_content:
        raise ValueError("The proposed content is identical to the current GitHub file.")

    diff = "".join(difflib.unified_diff(
        old_content.splitlines(keepends=True),
        new_content.splitlines(keepends=True),
        fromfile=f"a/{path}" if current else "/dev/null",
        tofile=f"b/{path}",
        n=4,
    ))
    if len(diff) > MAX_DIFF_CHARS:
        raise ValueError("The proposed diff is too large to review safely in the dashboard.")

    proposal_id = uuid.uuid4().hex
    payload = {
        "id": proposal_id,
        "status": "PENDING_APPROVAL",
        "path": path,
        "reason": reason.strip(),
        "owner": REPOSITORY_OWNER,
        "repository": REPOSITORY_NAME,
        "branch": TARGET_BRANCH,
        "old_sha": old_sha,
        "old_sha256": __import__("hashlib").sha256(old_content.encode()).hexdigest(),
        "new_sha256": __import__("hashlib").sha256(encoded).hexdigest(),
        "old_content": old_content,
        "new_content": new_content,
        "diff": diff,
        "created_at": time.time(),
    }
    PROPOSAL_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = PROPOSAL_DIR / f"{proposal_id}.json"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    return {
        "id": proposal_id,
        "status": payload["status"],
        "path": path,
        "reason": payload["reason"],
        "branch": TARGET_BRANCH,
        "old_sha": old_sha,
        "new_sha256": payload["new_sha256"],
        "diff": diff,
        "requires_explicit_user_approval": True,
        "message": "Patch prepared. GitHub has not been modified; review the exact diff and approve it explicitly.",
    }


def _read_proposal(proposal_id: str) -> tuple[Path, dict[str, Any]]:
    if not re.fullmatch(r"[0-9a-f]{32}", proposal_id or ""):
        raise ValueError("Invalid proposal identifier.")
    file_path = PROPOSAL_DIR / f"{proposal_id}.json"
    if not file_path.is_file():
        raise FileNotFoundError("GitHub patch proposal not found.")
    try:
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GitHubSelfImprovementError("Could not read the pending proposal record.") from exc
    if payload.get("id") != proposal_id:
        raise GitHubSelfImprovementError("Proposal record ID does not match.")
    return file_path, payload


def get_proposal(proposal_id: str) -> dict[str, Any]:
    _, item = _read_proposal(proposal_id)
    return {
        key: item.get(key)
        for key in (
            "id", "status", "path", "reason", "branch", "old_sha",
            "new_sha256", "diff", "created_at", "commit_sha", "commit_url",
        )
    }


def list_pending() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not PROPOSAL_DIR.exists():
        return items
    for file_path in sorted(PROPOSAL_DIR.glob("*.json")):
        try:
            item = json.loads(file_path.read_text(encoding="utf-8"))
            if item.get("status") == "PENDING_APPROVAL":
                items.append({
                    "id": item["id"],
                    "path": item["path"],
                    "reason": item.get("reason", ""),
                    "branch": item.get("branch", ""),
                    "created_at": item.get("created_at"),
                    "diff": item.get("diff", ""),
                })
        except (OSError, KeyError, json.JSONDecodeError):
            continue
    return items


def decide_proposal(proposal_id: str, approved: bool, confirmation: str = "") -> dict[str, Any]:
    file_path, item = _read_proposal(proposal_id)
    if item.get("status") != "PENDING_APPROVAL":
        raise ValueError(f"This proposal is already {item.get('status', 'closed')}.")

    if not approved:
        item["status"] = "REJECTED"
        item["decided_at"] = time.time()
        item["decision"] = "rejected"
        file_path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"id": proposal_id, "status": "REJECTED", "changed": False}

    if confirmation != APPROVAL_PHRASE:
        raise ValueError("Explicit approval phrase does not match. Nothing was pushed.")

    _validate_target()
    if item.get("branch") != TARGET_BRANCH or item.get("repository") != REPOSITORY_NAME or item.get("owner") != REPOSITORY_OWNER:
        raise GitHubSelfImprovementError("Proposal target has changed; refusing to apply it.")

    path = _validate_repo_path(item.get("path", ""))
    _branch_ref()
    latest = _get_remote_file(path)
    current_sha = latest.get("sha") if latest else None
    if current_sha != item.get("old_sha"):
        raise GitHubSelfImprovementError(
            "The GitHub file changed after this proposal was prepared. No write was made; refresh and prepare a new diff."
        )

    request_body: dict[str, Any] = {
        "message": f"JARVIS approved improvement: {path}",
        "content": base64.b64encode(item["new_content"].encode("utf-8")).decode("ascii"),
        "branch": TARGET_BRANCH,
    }
    if current_sha:
        request_body["sha"] = current_sha
    result = _api("PUT", f"/contents/{quote(path, safe='/')}", request_body)

    commit = result.get("commit") if isinstance(result.get("commit"), dict) else {}
    item["status"] = "APPLIED_TO_GITHUB"
    item["decided_at"] = time.time()
    item["decision"] = "approved"
    item["commit_sha"] = commit.get("sha", "")
    item["commit_url"] = commit.get("html_url", "")
    file_path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "id": proposal_id,
        "status": item["status"],
        "changed": True,
        "path": path,
        "branch": TARGET_BRANCH,
        "commit_sha": item["commit_sha"],
        "commit_url": item["commit_url"],
        "message": (
            "The approved patch was committed to the JARVIS feature branch. "
            "GitHub Actions should now run its checks; main was not modified."
        ),
    }


def _run_check(name: str, argv: list[str], cwd: Path, timeout: int = 180) -> dict[str, Any]:
    try:
        result = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True,
            timeout=timeout, check=False, shell=False,
        )
        output = (result.stdout + "\n" + result.stderr).strip()
        return {
            "name": name,
            "ok": result.returncode == 0,
            "exit_code": result.returncode,
            "output": output[-6000:],
        }
    except FileNotFoundError:
        return {"name": name, "ok": False, "error": f"Required executable not found: {argv[0]}"}
    except subprocess.TimeoutExpired:
        return {"name": name, "ok": False, "error": f"Timed out after {timeout} seconds."}


def run_self_audit() -> dict[str, Any]:
    """Run fixed, read-only project checks; no source files are changed."""
    checks: list[dict[str, Any]] = []
    python = str(PROJECT_ROOT / ".venv" / "bin" / "python")
    if not Path(python).is_file():
        python = shutil.which("python3") or "python3"

    checks.append(_run_check(
        "Python unit tests",
        [python, "-m", "unittest", "discover", "-s", "tests", "-v"],
        PROJECT_ROOT,
        240,
    ))
    checks.append(_run_check(
        "Python compile",
        [python, "-m", "compileall", "-q", "app", "tests"],
        PROJECT_ROOT,
        90,
    ))

    node = shutil.which("node")
    if node:
        checks.append(_run_check("Electron main JavaScript", [node, "--check", "desktop/main.js"], PROJECT_ROOT, 30))
        dashboard = PROJECT_ROOT / "frontend" / "index.html"
        with tempfile.TemporaryDirectory(prefix="jarvis-audit-") as temp_dir:
            script_file = Path(temp_dir) / "dashboard.js"
            try:
                source = dashboard.read_text(encoding="utf-8")
                if "<script>" not in source or "</script>" not in source:
                    raise ValueError("Dashboard inline script block was not found.")
                script_file.write_text(source.split("<script>", 1)[1].split("</script>", 1)[0], encoding="utf-8")
                checks.append(_run_check("Dashboard JavaScript", [node, "--check", str(script_file)], PROJECT_ROOT, 30))
            except (OSError, ValueError) as exc:
                checks.append({"name": "Dashboard JavaScript", "ok": False, "error": str(exc)})
    else:
        checks.append({"name": "JavaScript checks", "ok": False, "error": "Node.js is not installed."})

    bash = shutil.which("bash")
    if bash:
        shell_errors = []
        for script in sorted((PROJECT_ROOT / "scripts").glob("*.sh")):
            result = _run_check(f"Shell syntax: {script.name}", [bash, "-n", str(script)], PROJECT_ROOT, 20)
            if not result["ok"]:
                shell_errors.append(result)
        checks.append({
            "name": "Shell scripts",
            "ok": not shell_errors,
            "output": "\n".join(item.get("error", item.get("output", "")) for item in shell_errors),
            "checked": len(list((PROJECT_ROOT / "scripts").glob("*.sh"))),
        })
    else:
        checks.append({"name": "Shell scripts", "ok": False, "error": "Bash is not installed."})

    checks.append(_run_check("Git whitespace check", ["git", "diff", "--check"], WORKS_ROOT, 30))
    branch = _run_check("Git current branch", ["git", "branch", "--show-current"], WORKS_ROOT, 15)
    changes = _run_check("Git working tree", ["git", "status", "--short"], WORKS_ROOT, 15)

    passed = sum(1 for item in checks if item.get("ok"))
    failed = len(checks) - passed
    return {
        "ok": failed == 0,
        "passed": passed,
        "failed": failed,
        "branch": branch.get("output", "").strip(),
        "working_tree": changes.get("output", ""),
        "checks": checks,
        "message": (
            f"Self-audit completed: {passed} checks passed, {failed} failed. "
            "This audit reports checks; it does not edit or push files."
        ),
    }
