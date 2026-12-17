from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from pathlib import Path

from ..ai import chat
from ..config import DB_PATH, WORKSPACE

PLAN_DIR = Path(WORKSPACE) / "data" / "engineering_plans"
PROJECT_DIR = Path(WORKSPACE) / "engineering_projects"
PLAN_DIR.mkdir(parents=True, exist_ok=True)
PROJECT_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_SUFFIXES = {
    ".py", ".js", ".ts", ".json", ".md", ".yaml", ".yml", ".toml", ".sh",
    ".c", ".h", ".cpp", ".hpp", ".sv", ".v", ".vh", ".vhd", ".vhdl",
    ".tcl", ".cmake", ".ini", ".cfg", ".txt", ".xml", ".ino", ".kicad_pcb", ".kicad_sch", ".cir", ".sp", ".spice",
}
SLUG_RE = re.compile(r"[^a-z0-9]+")
SAFE_PART = re.compile(r"^[A-Za-z0-9_.-]+$")


def slugify(value: str) -> str:
    return SLUG_RE.sub("-", value.lower()).strip("-")[:48] or "engineering-project"


def validate_relative_file(value: str) -> str:
    raw = (value or "").strip().replace("\\", "/")
    raw_parts = raw.split("/")
    path = Path(raw)
    if not raw or path.is_absolute() or any(part in {"", ".", ".."} for part in raw_parts):
        raise ValueError("Project file paths must be relative and cannot contain traversal segments.")
    if any(not SAFE_PART.fullmatch(part) for part in path.parts):
        raise ValueError("Project file paths may contain only letters, numbers, dots, underscores and hyphens.")
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError(f"Unsupported engineering source type: {path.suffix or '(no extension)'}")
    if any(part.lower() in {".git", ".venv", "node_modules", "data"} for part in path.parts):
        raise ValueError("Generated files cannot target dependency, VCS or data directories.")
    return path.as_posix()


def validate_plan(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("The project planner did not return a JSON object.")
    name = str(raw.get("name", "")).strip()[:120]
    objective = str(raw.get("objective", "")).strip()[:2000]
    if not name or not objective:
        raise ValueError("The project plan must include a name and objective.")
    files = raw.get("files", [])
    if not isinstance(files, list) or not files:
        raise ValueError("The project plan must include at least one proposed source file.")
    if len(files) > 8:
        raise ValueError("A project plan may contain at most eight initial source files.")
    normalised_files = []
    seen = set()
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("Each planned file must contain a path and purpose.")
        path = validate_relative_file(str(item.get("path", "")))
        if path in seen:
            raise ValueError(f"Duplicate planned file path: {path}")
        seen.add(path)
        purpose = str(item.get("purpose", "")).strip()[:500]
        if not purpose:
            raise ValueError(f"Planned file {path} is missing its purpose.")
        normalised_files.append({
            "path": path,
            "purpose": purpose,
            "language": str(item.get("language", Path(path).suffix.lstrip(".")))[:40],
        })

    def text_list(key: str, limit: int = 12) -> list[str]:
        values = raw.get(key, [])
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list):
            return []
        return [str(value).strip()[:500] for value in values[:limit] if str(value).strip()]

    architecture = raw.get("architecture", [])
    if isinstance(architecture, str):
        architecture = [architecture]
    if not isinstance(architecture, list):
        architecture = []
    return {
        "name": name,
        "objective": objective,
        "discipline": str(raw.get("discipline", "electronics/software engineering"))[:100],
        "requirements": text_list("requirements"),
        "architecture": architecture[:12],
        "interfaces": text_list("interfaces"),
        "components": text_list("components"),
        "risks": text_list("risks"),
        "acceptance_criteria": text_list("acceptance_criteria"),
        "validation_profiles": text_list("validation_profiles"),
        "files": normalised_files,
        "assumptions": text_list("assumptions"),
    }


async def create_plan(request: str, research: list[dict] | None = None, knowledge: list[dict] | None = None) -> dict:
    if not request or len(request.strip()) < 10:
        raise ValueError("Describe the project in at least 10 characters.")
    research = research or []
    prompt = """You are a senior systems engineer planning an implementable engineering project.
Return JSON only with these keys:
name, objective, discipline, requirements, architecture, interfaces, components,
risks, acceptance_criteria, validation_profiles, files, assumptions.
files must be a list of at most 8 objects, each with path, purpose, language.
Choose a coherent multi-file starting structure appropriate to the project language.
For an HDL project prefer a synthesizable RTL file, a self-checking testbench and a
short README. For embedded firmware include source/header files and a test or example.
For Python include package files, tests and a README. For software include source,
tests and configuration. Do not make up exact IC part numbers or electrical limits:
put uncertain choices in assumptions. Use only text source files. Make each file's
purpose specific enough that another engineer can implement it."""
    raw = await chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": json.dumps({
            "request": request,
            "documentation_search_results": research[:6],
            "relevant_saved_engineering_knowledge": (knowledge or [])[:6],
        }, ensure_ascii=False)},
    ], temperature=0.15, max_tokens=1700)
    try:
        plan = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            raise RuntimeError("The engineering planner returned invalid JSON.")
        plan = json.loads(match.group(0))
    plan = validate_plan(plan)
    plan_id = uuid.uuid4().hex
    folder_name = f"{slugify(plan['name'])}-{plan_id[:8]}"
    plan["id"] = plan_id
    plan["slug"] = folder_name
    plan["project_path"] = f"engineering_projects/{folder_name}"
    plan["request"] = request.strip()[:4000]
    plan["research_sources"] = research[:6]
    plan["created_at"] = time.time()
    plan["status"] = "PLANNED"
    (PROJECT_DIR / folder_name).mkdir(parents=True, exist_ok=True)
    save_plan(plan)
    return plan


def save_plan(plan: dict) -> None:
    target = PLAN_DIR / f"{plan['id']}.json"
    target.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")


def get_plan(plan_id: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", plan_id or ""):
        raise ValueError("Invalid engineering project ID.")
    path = PLAN_DIR / f"{plan_id}.json"
    if not path.is_file():
        raise FileNotFoundError("Engineering project plan was not found.")
    return json.loads(path.read_text(encoding="utf-8"))


def list_plans(limit: int = 50) -> list[dict]:
    items = []
    for path in sorted(PLAN_DIR.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        try:
            plan = json.loads(path.read_text(encoding="utf-8"))
            items.append({
                "id": plan["id"],
                "name": plan["name"],
                "discipline": plan.get("discipline", ""),
                "project_path": plan["project_path"],
                "status": plan.get("status", "PLANNED"),
                "created_at": plan.get("created_at"),
                "file_count": len(plan.get("files", [])),
            })
        except (OSError, ValueError, KeyError):
            continue
        if len(items) >= max(1, min(limit, 100)):
            break
    return items


def project_root(plan: dict) -> Path:
    relative = Path(plan["project_path"])
    root = (Path(WORKSPACE).resolve() / relative).resolve()
    base = PROJECT_DIR.resolve()
    if root == base or base not in root.parents:
        raise ValueError("Engineering project path escaped its managed project directory.")
    root.mkdir(parents=True, exist_ok=True)
    return root


def planned_file_path(plan: dict, relative_file: str) -> str:
    file_path = validate_relative_file(relative_file)
    allowed = {item["path"] for item in plan.get("files", [])}
    if file_path not in allowed:
        raise ValueError("The file is not part of this approved project plan.")
    return f"{plan['project_path']}/{file_path}"


def init_project_memory() -> None:
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS engineering_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'user',
                url TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_engineering_memory_project ON engineering_memory(project_id, created_at DESC)"
        )


def save_project_memory(project_id: str, title: str, content: str, source: str = "user", url: str = "") -> dict:
    get_plan(project_id)
    if not title.strip() or not content.strip():
        raise ValueError("A project note needs both a title and content.")
    init_project_memory()
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "INSERT INTO engineering_memory(project_id,title,content,source,url,created_at) VALUES(?,?,?,?,?,?)",
            (project_id, title[:300], content[:20000], source[:100], url[:2000], time.time()),
        )
        note_id = cursor.lastrowid
    return {"id": note_id, "project_id": project_id, "title": title[:300], "source": source[:100]}


def search_project_memory(project_id: str, query: str, limit: int = 10) -> list[dict]:
    get_plan(project_id)
    init_project_memory()
    words = [word.lower() for word in re.findall(r"[A-Za-z0-9_]{3,}", query or "")[:12]]
    if not words:
        return []
    where = " OR ".join(["lower(title || ' ' || content) LIKE ?"] * len(words))
    parameters = [project_id, *[f"%{word}%" for word in words], max(1, min(limit, 30))]
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"SELECT id,title,content,source,url,created_at FROM engineering_memory WHERE project_id=? AND ({where}) ORDER BY created_at DESC LIMIT ?",
            parameters,
        ).fetchall()
    return [dict(row) for row in rows]
