"""MCP server exposing local time and date utilities to JARVIS and other MCP hosts."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mcp.server import MCPServer

from app.services.time_tools import get_current_time

mcp = MCPServer(
    "DARSHAN JARVIS Time Server",
    instructions=(
        "Use current_time for the computer's local time, current_date for today's date, "
        "date_diff for the number of days between ISO dates, time_in_timezone for a "
        "named IANA timezone, and date_after for adding or subtracting days."
    ),
)


@mcp.tool()
def current_time() -> str:
    """Get the current local time, date, timezone abbreviation and UTC offset."""
    return get_current_time()


@mcp.tool()
def current_date() -> str:
    """Get today's date and weekday in the computer's local timezone."""
    now = datetime.now().astimezone()
    return now.strftime("%A, %d %B %Y") + f" ({now.tzname() or 'local time'})"


@mcp.tool()
def date_diff(start_date: str, end_date: str) -> str:
    """Calculate signed and absolute whole-day difference between two ISO dates.

    Dates must use YYYY-MM-DD. Positive means end_date is after start_date.
    """
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except ValueError as exc:
        raise ValueError("Dates must be valid ISO dates in YYYY-MM-DD format.") from exc

    signed_days = (end - start).days
    return (
        f"{abs(signed_days)} day(s) between {start.isoformat()} and {end.isoformat()}. "
        f"Signed difference (end minus start): {signed_days} days."
    )


@mcp.tool()
def time_in_timezone(timezone_name: str) -> str:
    """Get the current date and time in an IANA timezone such as Asia/Kolkata."""
    try:
        zone = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(
            f"Unknown timezone {timezone_name!r}. Use an IANA timezone such as Asia/Kolkata."
        ) from exc

    now = datetime.now(zone)
    return (
        f"{now.strftime('%I:%M %p on %A, %d %B %Y')} "
        f"{now.tzname() or timezone_name} (UTC{now.strftime('%z')})"
    )


@mcp.tool()
def date_after(start_date: str, days: int) -> str:
    """Calculate the date after adding signed days to an ISO date (YYYY-MM-DD)."""
    try:
        start = date.fromisoformat(start_date)
    except ValueError as exc:
        raise ValueError("start_date must be a valid ISO date in YYYY-MM-DD format.") from exc
    if not -365000 <= days <= 365000:
        raise ValueError("days must be between -365000 and 365000.")
    result = start + timedelta(days=days)
    return f"{start.isoformat()} plus {days} day(s) is {result.isoformat()} ({result.strftime('%A')})."


if __name__ == "__main__":
    mcp.run(transport="stdio")
