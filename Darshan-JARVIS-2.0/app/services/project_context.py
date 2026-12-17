from __future__ import annotations

import re
from pathlib import Path

from ..config import WORKSPACE

IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".next", "dist", "build", "target",
    "models", "data", ".cache", ".idea", ".vscode",
}
SECRET_MARKERS = ("secret", "credential", "password", "token", "private", "id_rsa", "keystore")
TEXT_SUFFIXES = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss",
    ".json", ".toml", ".yaml", ".yml", ".md", ".rst", ".txt", ".sh", ".bash",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".sv", ".v", ".vh", ".vhd", ".vhdl",
    ".tcl", ".cmake", ".xml", ".ini", ".cfg", ".ino", ".java", ".kt", ".rs",
    ".go", ".sql", ".ipynb",
}
IMPORTANT_NAMES = {
    "README", "README.md", "README.rst", "pyproject.toml", "requirements.txt",
    "requirements-dev.txt", "package.json", "Cargo.toml", "CMakeLists.txt",
    "Makefile", "PlatformIO.ini", "platformio.ini", "Dockerfile",
    "docker-compose.yml", "compose.yml", "setup.py", "setup.cfg",
}
TOKEN_RE = re.compile(r"[A-Za-z0-9_]{3,}")


def safe_project_path(relative_path: str = ".", root: Path | None = None) -> Path:
    workspace = (root or Path(WORKSPACE)).expanduser().resolve()
    candidate = (workspace / (relative_path or ".")).expanduser().resolve()
    if candidate != workspace and workspace not in candidate.parents:
        raise ValueError("Project path must stay inside the JARVIS workspace.")
    if not candidate.exists() or not candidate.is_dir():
        raise ValueError("Project folder does not exist inside the JARVIS workspace.")
    return candidate


def _is_sensitive(path: Path) -> bool:
    lowered = path.name.lower()
    if lowered.startswith(".env") or lowered.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    return any(marker in lowered for marker in SECRET_MARKERS)


def _walk_files(root: Path, max_files: int = 160) -> list[Path]:
    found: list[Path] = []
    for current, dirs, files in __import__("os").walk(root, followlinks=False):
        dirs[:] = [
            name for name in sorted(dirs)
            if name not in IGNORED_DIRS and not name.startswith(".")
            and not (Path(current) / name).is_symlink()
        ]
        for name in sorted(files):
            path = Path(current) / name
            if _is_sensitive(path) or path.is_symlink():
                continue
            if path.suffix.lower() not in TEXT_SUFFIXES and name not in IMPORTANT_NAMES:
                continue
            try:
                if path.stat().st_size > 32_000:
                    continue
            except OSError:
                continue
            found.append(path)
            if len(found) >= max_files:
                return found
    return found


def inspect_project(relative_path: str = ".", question: str = "") -> dict:
    root = safe_project_path(relative_path)
    files = _walk_files(root)
    rel_paths = [str(path.relative_to(root)) for path in files]

    important: list[dict] = []
    relevant: list[dict] = []
    question_tokens = {token.lower() for token in TOKEN_RE.findall(question)[:20]}
    total_chars = 0

    for path in files:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name = path.name
        relative = str(path.relative_to(root))
        if name in IMPORTANT_NAMES:
            snippet = content[:5000]
            if snippet:
                important.append({"path": relative, "content": snippet})
                total_chars += len(snippet)

        if question_tokens and path.suffix.lower() in TEXT_SUFFIXES:
            path_tokens = {token.lower() for token in TOKEN_RE.findall(relative)}
            try:
                body_tokens = {token.lower() for token in TOKEN_RE.findall(content[:12000])}
            except Exception:
                body_tokens = set()
            overlap = len(question_tokens & (path_tokens | body_tokens))
            if overlap:
                preview = content[:2200]
                relevant.append((overlap, {"path": relative, "content": preview}))
    relevant.sort(key=lambda item: (-item[0], item[1]["path"]))
    relevant_items = [item for _, item in relevant[:4]]

    # Keep context compact; the AI layer applies a second hard character cap.
    important_items = important[:5]
    return {
        "project": root.name,
        "project_path": str(root),
        "file_count": len(rel_paths),
        "files": rel_paths[:160],
        "important_files": important_items,
        "relevant_files": relevant_items,
        "scope_note": (
            "Read-only project metadata and selected text files inside the JARVIS workspace. "
            "Hidden folders, dependency trees, build outputs, models, data folders and likely secrets are excluded."
        ),
    }
