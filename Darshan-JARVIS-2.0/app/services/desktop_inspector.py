from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

APP_DIRS = (
    Path.home() / ".local/share/applications",
    Path.home() / ".local/share/flatpak/exports/share/applications",
    Path("/var/lib/flatpak/exports/share/applications"),
    Path("/var/lib/snapd/desktop/applications"),
    Path("/usr/local/share/applications"),
    Path("/usr/share/applications"),
)


def _read_desktop_file(path: Path) -> dict | None:
    values: dict[str, str] = {}
    in_entry = False
    try:
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line.startswith("[") and line.endswith("]"):
                in_entry = line == "[Desktop Entry]"
                continue
            if not in_entry or not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key] = value
    except OSError:
        return None

    if values.get("Type", "Application") != "Application":
        return None
    if values.get("Hidden", "false").lower() == "true":
        return None
    if values.get("NoDisplay", "false").lower() == "true":
        return None

    name = values.get("Name", "").strip()
    if not name:
        return None

    exec_line = values.get("Exec", "").strip()
    executable = ""
    try:
        tokens = shlex.split(exec_line)
        if tokens:
            executable = Path(tokens[0]).name.lower()
    except ValueError:
        pass

    return {
        "id": path.name,
        "name": name[:120],
        "description": (values.get("Comment") or values.get("GenericName") or "")[:300],
        "categories": values.get("Categories", "")[:200],
        "executable": executable[:100],
        "startup_wm_class": values.get("StartupWMClass", "")[:100],
    }


def _process_names() -> list[str]:
    try:
        result = subprocess.run(
            ["ps", "-eo", "comm="],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode != 0:
            return []
        names = {
            Path(line.strip()).name.lower()
            for line in result.stdout.splitlines()
            if line.strip()
        }
        return sorted(names)
    except (OSError, subprocess.TimeoutExpired):
        return []


def _active_window() -> dict:
    """Best-effort active-window metadata on X11; Wayland may restrict this."""
    if os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland":
        return {
            "available": False,
            "session": "wayland",
            "reason": "Wayland does not expose the focused window to this background service by default.",
        }
    try:
        title = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"],
            capture_output=True, text=True, timeout=3, check=False,
        )
        pid = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowpid"],
            capture_output=True, text=True, timeout=3, check=False,
        )
        if title.returncode != 0 or pid.returncode != 0:
            return {"available": False, "reason": "No active window could be read."}
        raw_pid = pid.stdout.strip()
        process = ""
        if raw_pid.isdigit():
            proc = subprocess.run(
                ["ps", "-p", raw_pid, "-o", "comm="],
                capture_output=True, text=True, timeout=3, check=False,
            )
            process = proc.stdout.strip()
        return {
            "available": True,
            "title": title.stdout.strip()[:300],
            "pid": int(raw_pid) if raw_pid.isdigit() else None,
            "process": process[:120],
            "session": "x11",
        }
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "reason": "Install xdotool for X11 active-window metadata."}


def resolve_desktop_app(query: str) -> list[dict]:
    needle = (query or "").strip().lower()
    if not needle or len(needle) > 120:
        raise ValueError("Enter an application name.")
    snapshot = desktop_snapshot(limit=200)
    matches = []
    for app in snapshot["applications"]:
        haystack = " ".join((app["name"], app["id"], app["description"])).lower()
        if needle in haystack:
            matches.append(app)
    return matches[:10]


def launch_desktop_app(desktop_id: str) -> dict:
    value = (desktop_id or "").strip()
    if not value or "/" in value or not value.endswith(".desktop"):
        raise ValueError("Select an application from the detected desktop app list.")
    found = False
    for directory in APP_DIRS:
        candidate = directory / value
        if candidate.is_file() and _read_desktop_file(candidate):
            found = True
            break
    if not found:
        raise ValueError("That desktop application is not in the detected application inventory.")
    launcher = value[:-len(".desktop")]
    try:
        result = subprocess.run(
            ["gtk-launch", launcher],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("gtk-launch is not installed. Install the GTK desktop utilities first.") from exc
    return {
        "desktop_id": value,
        "returncode": result.returncode,
        "stdout": result.stdout[-2000:],
        "stderr": result.stderr[-3000:],
        "launched": result.returncode == 0,
    }


def desktop_snapshot(limit: int = 120) -> dict:
    """Read-only inventory of visible desktop launchers and running process names."""
    apps_by_id: dict[str, dict] = {}
    for directory in APP_DIRS:
        if not directory.is_dir():
            continue
        try:
            paths = directory.glob("*.desktop")
            for path in paths:
                app = _read_desktop_file(path)
                if app:
                    # User-local launchers take precedence over system launchers.
                    apps_by_id.setdefault(app["id"], app)
                    if directory == APP_DIRS[0]:
                        apps_by_id[app["id"]] = app
        except OSError:
            continue

    processes = _process_names()
    process_set = set(processes)
    apps = []
    for app in apps_by_id.values():
        names = {app["executable"], app["startup_wm_class"].lower()}
        names.discard("")
        running = any(
            process == name or process.startswith(name + "-")
            for name in names
            for process in process_set
        )
        apps.append({
            "id": app["id"],
            "name": app["name"],
            "description": app["description"],
            "categories": app["categories"],
            "running": running,
        })

    apps.sort(key=lambda item: (not item["running"], item["name"].lower()))
    running_apps = [app for app in apps if app["running"]]
    return {
        "platform": "linux",
        "desktop": os.getenv("XDG_CURRENT_DESKTOP", ""),
        "active_window": _active_window(),
        "installed_app_count": len(apps),
        "running_processes": processes[:60],
        "running_apps": running_apps[:60],
        "applications": apps[: max(1, min(limit, 200))],
        "scope_note": (
            "This is launcher/process inventory, not a recording of the screen. "
            "Wayland may not expose the exact foreground window to background services."
        ),
    }
