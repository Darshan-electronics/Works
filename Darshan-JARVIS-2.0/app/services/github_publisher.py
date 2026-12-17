from __future__ import annotations

import base64
import json
import re
import hashlib
from urllib.parse import quote
from pathlib import Path

import httpx

from ..config import GITHUB_TOKEN, WORKSPACE
from .self_modification import PROPOSAL_DIR

ALLOWED_SUFFIXES = {".py", ".js", ".ts", ".json", ".md", ".yaml", ".yml", ".toml", ".sh", ".c", ".h", ".cpp", ".hpp", ".sv", ".v", ".vh", ".vhd", ".vhdl", ".tcl", ".cmake", ".ini", ".cfg", ".txt", ".xml", ".ino", ".kicad_pcb", ".kicad_sch", ".cir", ".sp", ".spice"}


def _validate_repo(value: str) -> tuple[str, str]:
    match = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", (value or "").strip())
    if not match:
        raise ValueError("Repository must use owner/name format.")
    return match.group(1), match.group(2)


def _applied_proposal_hashes() -> dict[str, set[str]]:
    approved: dict[str, set[str]] = {}
    for path in PROPOSAL_DIR.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("status") == "APPLIED":
                relative = record.get("path", "")
                digest = record.get("new_sha256", "")
                if relative and digest:
                    approved.setdefault(relative, set()).add(digest)
        except (OSError, ValueError):
            continue
    return approved


def _collect_approved_files(plan: dict) -> list[tuple[str, bytes]]:
    workspace = Path(WORKSPACE).resolve()
    project_root = (workspace / plan["project_path"]).resolve()
    if workspace not in project_root.parents:
        raise ValueError("Project directory is outside the JARVIS workspace.")
    approved_hashes = _applied_proposal_hashes()
    validated_hashes = {}
    for run in plan.get("validation_runs", []):
        if run.get("status") == "PASS":
            validated_hashes.update(run.get("file_hashes", {}))
    files = []
    for item in plan.get("files", []):
        relative = item["path"]
        proposal_path = f"{plan['project_path']}/{relative}"
        if proposal_path not in approved_hashes:
            raise ValueError(f"{relative} does not have an applied, explicitly approved code proposal.")
        path = (project_root / relative).resolve()
        if project_root not in path.parents or not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing or unsafe project file: {relative}")
        if path.suffix.lower() not in ALLOWED_SUFFIXES or path.stat().st_size > 1_000_000:
            raise ValueError(f"Unsupported or oversized GitHub file: {relative}")
        if path.name.lower().startswith(".env") or any(word in path.name.lower() for word in ("secret", "credential", "password", "token", "private")):
            raise ValueError(f"Potential secret file is excluded from publishing: {relative}")
        content = path.read_bytes()
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"Binary file cannot be published by this text-file publisher: {relative}") from exc
        secret_markers = ("-----BEGIN PRIVATE KEY-----", "ghp_", "github_pat_", "AKIA")
        if any(marker in decoded for marker in secret_markers):
            raise ValueError(f"Potential secret material detected in {relative}; publishing was blocked.")
        current_hash = hashlib.sha256(content).hexdigest()
        if current_hash not in approved_hashes[proposal_path]:
            raise ValueError(
                f"{relative} has changed since its approved proposal was applied. "
                "Generate and approve a new proposal before publishing."
            )
        if validated_hashes.get(relative) != current_hash:
            raise ValueError(
                f"{relative} has not passed a successful validation against its current content. "
                "Run the appropriate compile/lint/DRC profile again before publishing."
            )
        files.append((relative, content))
    if not files:
        raise ValueError("There are no approved project files to publish.")
    return files


def publish_project_pull_request(plan: dict, repository: str, base_branch: str = "main") -> dict:
    if not GITHUB_TOKEN:
        raise RuntimeError("GITHUB_TOKEN is not configured in the JARVIS .env file.")
    owner, name = _validate_repo(repository)
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", base_branch) or base_branch.startswith("-"):
        raise ValueError("Invalid base branch name.")
    files = _collect_approved_files(plan)
    api = "https://api.github.com"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    branch = f"jarvis/{plan['slug']}"
    with httpx.Client(timeout=httpx.Timeout(connect=10, read=45, write=30, pool=10), headers=headers, trust_env=False) as client:
        def call(method: str, endpoint: str, payload: dict | None = None) -> dict:
            response = client.request(method, api + endpoint, json=payload)
            if response.is_error:
                raise RuntimeError(f"GitHub API {method} {endpoint} failed ({response.status_code}): {response.text[:1200]}")
            return response.json()

        ref = call("GET", f"/repos/{owner}/{name}/git/ref/heads/{quote(base_branch, safe='')}")
        base_sha = ref["object"]["sha"]
        base_commit = call("GET", f"/repos/{owner}/{name}/git/commits/{base_sha}")
        base_tree = base_commit["tree"]["sha"]

        tree_entries = []
        for relative, content in files:
            blob = call("POST", f"/repos/{owner}/{name}/git/blobs", {
                "content": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
            })
            tree_entries.append({
                "path": relative,
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"],
            })

        tree = call("POST", f"/repos/{owner}/{name}/git/trees", {
            "base_tree": base_tree,
            "tree": tree_entries,
        })
        commit = call("POST", f"/repos/{owner}/{name}/git/commits", {
            "message": f"Add JARVIS project: {plan['name']}",
            "tree": tree["sha"],
            "parents": [base_sha],
        })
        try:
            call("POST", f"/repos/{owner}/{name}/git/refs", {
                "ref": f"refs/heads/{branch}",
                "sha": commit["sha"],
            })
        except RuntimeError as exc:
            raise RuntimeError(
                f"Could not create branch {branch}. It may already exist; use a new project name or remove the stale branch. {exc}"
            ) from exc
        pull = call("POST", f"/repos/{owner}/{name}/pulls", {
            "title": f"JARVIS engineering project: {plan['name']}",
            "head": branch,
            "base": base_branch,
            "body": (
                f"## {plan['name']}\n\n{plan['objective']}\n\n"
                "This pull request contains only project files that were individually reviewed "
                "and explicitly approved in JARVIS before publishing.\n"
            ),
        })
        return {
            "repository": f"{owner}/{name}",
            "branch": branch,
            "commit": commit["sha"],
            "pull_request_number": pull["number"],
            "pull_request_url": pull["html_url"],
            "files": [path for path, _ in files],
            "merged": False,
        }
