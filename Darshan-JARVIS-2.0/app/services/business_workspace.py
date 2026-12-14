"""Local business workspace: lightweight CRM, follow-ups and notes."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from typing import Any

from ..config import DB_PATH


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _due_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Due date must use YYYY-MM-DD format") from exc


def init_business() -> None:
    with _connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS business_leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company TEXT NOT NULL,
                contact_name TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'new',
                source TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS business_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'medium',
                status TEXT NOT NULL DEFAULT 'open',
                lead_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(lead_id) REFERENCES business_leads(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS business_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                created_at TEXT NOT NULL
            );
            """
        )
        db.commit()


def create_lead(
    company: str,
    contact_name: str = "",
    email: str = "",
    phone: str = "",
    stage: str = "new",
    source: str = "",
    notes: str = "",
) -> dict[str, Any]:
    company = company.strip()
    if not company:
        raise ValueError("Company name is required")
    timestamp = _now()
    with _connect() as db:
        cursor = db.execute(
            """INSERT INTO business_leads
               (company, contact_name, email, phone, stage, source, notes, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                company.strip(),
                contact_name.strip(),
                email.strip(),
                phone.strip(),
                stage.strip().lower(),
                source.strip(),
                notes.strip(),
                timestamp,
                timestamp,
            ),
        )
        lead_id = cursor.lastrowid
        db.commit()
    return get_lead(int(lead_id))


def get_lead(lead_id: int) -> dict[str, Any]:
    with _connect() as db:
        row = db.execute(
            "SELECT * FROM business_leads WHERE id = ?", (lead_id,)
        ).fetchone()
    if row is None:
        raise KeyError("Lead not found")
    return dict(row)


def list_leads(query: str = "", stage: str = "", limit: int = 100) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if query.strip():
        pattern = f"%{query.strip()}%"
        clauses.append(
            "(company LIKE ? OR contact_name LIKE ? OR email LIKE ? OR notes LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern])
    if stage.strip():
        clauses.append("stage = ?")
        params.append(stage.strip().lower())
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with _connect() as db:
        rows = db.execute(
            f"SELECT * FROM business_leads{where} ORDER BY updated_at DESC LIMIT ?",
            (*params, max(1, min(limit, 250))),
        ).fetchall()
    return [dict(row) for row in rows]


def update_lead(lead_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = {"company", "contact_name", "email", "phone", "stage", "source", "notes"}
    updates = {key: value for key, value in changes.items() if key in allowed and value is not None}
    if not updates:
        return get_lead(lead_id)
    if "stage" in updates:
        updates["stage"] = str(updates["stage"]).strip().lower()
    for key in updates:
        if isinstance(updates[key], str):
            updates[key] = updates[key].strip()
    if "company" in updates and not updates["company"]:
        raise ValueError("Company name is required")
    updates["updated_at"] = _now()
    columns = ", ".join(f"{key} = ?" for key in updates)
    values = [*updates.values(), lead_id]
    with _connect() as db:
        cursor = db.execute(
            f"UPDATE business_leads SET {columns} WHERE id = ?", values
        )
        db.commit()
    if cursor.rowcount == 0:
        raise KeyError("Lead not found")
    return get_lead(lead_id)


def create_task(
    title: str,
    description: str = "",
    due_date: str = "",
    priority: str = "medium",
    lead_id: int | None = None,
) -> dict[str, Any]:
    title = title.strip()
    if not title:
        raise ValueError("Task title is required")
    due_date = _due_date(due_date)
    timestamp = _now()
    priority_value = priority.strip().lower()
    if priority_value not in {"low", "medium", "high"}:
        raise ValueError("Priority must be low, medium, or high")
    with _connect() as db:
        if lead_id is not None:
            exists = db.execute(
                "SELECT 1 FROM business_leads WHERE id = ?", (lead_id,)
            ).fetchone()
            if exists is None:
                raise KeyError("Lead not found")
        cursor = db.execute(
            """INSERT INTO business_tasks
               (title, description, due_date, priority, status, lead_id, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'open', ?, ?, ?)""",
            (
                title.strip(),
                description.strip(),
                due_date.strip(),
                priority_value,
                lead_id,
                timestamp,
                timestamp,
            ),
        )
        task_id = cursor.lastrowid
        db.commit()
    return get_task(int(task_id))


def get_task(task_id: int) -> dict[str, Any]:
    with _connect() as db:
        row = db.execute(
            "SELECT * FROM business_tasks WHERE id = ?", (task_id,)
        ).fetchone()
    if row is None:
        raise KeyError("Task not found")
    return dict(row)


def list_tasks(status: str = "", limit: int = 100) -> list[dict[str, Any]]:
    with _connect() as db:
        if status.strip():
            rows = db.execute(
                """SELECT * FROM business_tasks WHERE status = ?
                   ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                   CASE WHEN due_date = '' THEN 1 ELSE 0 END, due_date, created_at DESC LIMIT ?""",
                (status.strip().lower(), max(1, min(limit, 250))),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT * FROM business_tasks
                   ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                   CASE WHEN due_date = '' THEN 1 ELSE 0 END, due_date, created_at DESC LIMIT ?""",
                (max(1, min(limit, 250)),),
            ).fetchall()
    return [dict(row) for row in rows]


def update_task(task_id: int, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = {"title", "description", "due_date", "priority", "status", "lead_id"}
    updates = {key: value for key, value in changes.items() if key in allowed and value is not None}
    if not updates:
        return get_task(task_id)
    for key in ("priority", "status"):
        if key in updates:
            updates[key] = str(updates[key]).strip().lower()
    if updates.get("priority", "low") not in {"low", "medium", "high"}:
        raise ValueError("Priority must be low, medium, or high")
    if updates.get("status", "open") not in {"open", "in_progress", "done", "cancelled"}:
        raise ValueError("Status must be open, in_progress, done, or cancelled")
    for key in updates:
        if isinstance(updates[key], str):
            updates[key] = updates[key].strip()
    if "title" in updates and not updates["title"]:
        raise ValueError("Task title is required")
    if "due_date" in updates:
        updates["due_date"] = _due_date(str(updates["due_date"] or ""))
    if "lead_id" in updates and updates["lead_id"] is not None:
        with _connect() as db:
            exists = db.execute(
                "SELECT 1 FROM business_leads WHERE id = ?", (updates["lead_id"],)
            ).fetchone()
        if exists is None:
            raise KeyError("Lead not found")
    updates["updated_at"] = _now()
    columns = ", ".join(f"{key} = ?" for key in updates)
    values = [*updates.values(), task_id]
    with _connect() as db:
        cursor = db.execute(
            f"UPDATE business_tasks SET {columns} WHERE id = ?", values
        )
        db.commit()
    if cursor.rowcount == 0:
        raise KeyError("Task not found")
    return get_task(task_id)


def create_note(title: str, content: str, category: str = "general") -> dict[str, Any]:
    title = title.strip()
    content = content.strip()
    if not title or not content:
        raise ValueError("Note title and content are required")
    with _connect() as db:
        cursor = db.execute(
            """INSERT INTO business_notes(title, content, category, created_at)
               VALUES (?, ?, ?, ?)""",
            (title.strip(), content.strip(), category.strip().lower(), _now()),
        )
        note_id = cursor.lastrowid
        db.commit()
        row = db.execute(
            "SELECT * FROM business_notes WHERE id = ?", (note_id,)
        ).fetchone()
    return dict(row)


def list_notes(query: str = "", limit: int = 100) -> list[dict[str, Any]]:
    with _connect() as db:
        if query.strip():
            pattern = f"%{query.strip()}%"
            rows = db.execute(
                """SELECT * FROM business_notes
                   WHERE title LIKE ? OR content LIKE ? OR category LIKE ?
                   ORDER BY created_at DESC LIMIT ?""",
                (pattern, pattern, pattern, max(1, min(limit, 250))),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM business_notes ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 250)),),
            ).fetchall()
    return [dict(row) for row in rows]


def overview() -> dict[str, int]:
    with _connect() as db:
        leads = db.execute("SELECT COUNT(*) FROM business_leads").fetchone()[0]
        open_tasks = db.execute(
            "SELECT COUNT(*) FROM business_tasks WHERE status IN ('open', 'in_progress')"
        ).fetchone()[0]
        overdue_tasks = db.execute(
            """SELECT COUNT(*) FROM business_tasks
               WHERE status IN ('open', 'in_progress')
               AND due_date <> '' AND due_date < date('now')"""
        ).fetchone()[0]
        notes = db.execute("SELECT COUNT(*) FROM business_notes").fetchone()[0]
    return {
        "leads": int(leads),
        "open_tasks": int(open_tasks),
        "overdue_tasks": int(overdue_tasks),
        "notes": int(notes),
    }


def context_for_question(query: str, limit: int = 10) -> dict[str, Any]:
    """Collect a bounded and compact local CRM context for a user question."""
    text = query.strip()
    limit = max(1, min(int(limit), 10))
    matching_leads = list_leads(text, limit=limit) if text else []
    matching_notes = list_notes(text, limit=limit) if text else []

    def compact(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            for field in fields:
                value = item.get(field)
                if isinstance(value, str) and len(value) > 600:
                    item[field] = value[:600] + "…"
            result.append(item)
        return result

    return {
        "overview": overview(),
        "matching_leads": compact(matching_leads, ("notes",)),
        "recent_leads": compact(list_leads(limit=limit), ("notes",)) if not matching_leads else [],
        "open_tasks": compact(list_tasks("open", limit=limit), ("description",)),
        "in_progress_tasks": compact(list_tasks("in_progress", limit=limit), ("description",)),
        "matching_notes": compact(matching_notes, ("content",)),
        "recent_notes": compact(list_notes(limit=limit), ("content",)) if not matching_notes else [],
    }
