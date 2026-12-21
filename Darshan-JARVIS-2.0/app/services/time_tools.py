"""Small, local time utilities exposed to the JARVIS assistant."""

from __future__ import annotations

from datetime import datetime


def get_current_time() -> str:
    """Return the computer's current local time, date, and timezone.

    The result uses the system timezone configured on the computer running
    JARVIS and includes the UTC offset so the time is unambiguous.
    """
    now = datetime.now().astimezone()
    zone_name = now.tzname() or "local time"
    utc_offset = now.strftime("%z")
    return (
        f"{now.strftime('%I:%M %p on %A, %d %B %Y')} "
        f"{zone_name} (UTC{utc_offset})"
    )
