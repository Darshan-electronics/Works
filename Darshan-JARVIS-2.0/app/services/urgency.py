"""JARVIS urgency and escalation policy.

This module decides how an event should reach the user. It deliberately does
not place a call itself; the phone gateway is invoked only after the policy
allows escalation.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import DB_PATH


LEVELS = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3, "EMERGENCY": 4}


@dataclass
class AlertDecision:
    level: str
    notify: bool
    call: bool
    reason: str
    cooldown_seconds: int
    call_requires_confirmation: bool = False


def _init() -> None:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS alert_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL,
                level TEXT NOT NULL,
                created_at REAL NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0,
                call_attempted INTEGER NOT NULL DEFAULT 0
            )"""
        )
        db.commit()


def decide(
    level: str,
    event_key: str,
    acknowledged: bool = False,
    allow_call: bool = False,
) -> AlertDecision:
    _init()
    normalized = level.upper()
    if normalized not in LEVELS:
        normalized = "MEDIUM"

    # Critical and emergency events may request escalation, but calls are
    # never placed unless the caller passes allow_call=True after confirmation.
    cooldown = 30 * 60 if normalized == "CRITICAL" else 5 * 60
    now = time.time()

    with sqlite3.connect(DB_PATH) as db:
        recent = db.execute(
            """SELECT id, call_attempted FROM alert_events
               WHERE event_key=? AND created_at>? ORDER BY created_at DESC LIMIT 1""",
            (event_key, now - cooldown),
        ).fetchone()

        if acknowledged:
            return AlertDecision(normalized, True, False, "already acknowledged", cooldown)

        call_eligible = normalized in {"CRITICAL", "EMERGENCY"}
        if normalized == "EMERGENCY":
            reason = "emergency escalation requires explicit confirmation"
        elif normalized == "CRITICAL":
            reason = "critical escalation requires explicit confirmation"
        else:
            reason = "notification-only policy"

        # The model or alert classifier can never initiate a phone call alone.
        # A caller must pass allow_call=True after a user-facing confirmation.
        call = bool(allow_call and call_eligible and not (recent and recent[1]))

        db.execute(
            """INSERT INTO alert_events(event_key, level, created_at, call_attempted)
               VALUES (?, ?, ?, ?)""",
            (event_key, normalized, now, int(call)),
        )
        db.commit()

    return AlertDecision(
        normalized, True, call, reason, cooldown,
        call_requires_confirmation=call_eligible and not allow_call,
    )
