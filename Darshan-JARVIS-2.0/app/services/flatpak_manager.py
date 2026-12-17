from __future__ import annotations

import re
import subprocess

APP_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{1,199}$")


def _validate_id(app_id: str) -> str:
    value = (app_id or "").strip()
    if not APP_ID.fullmatch(value):
        raise ValueError("Enter a valid Flatpak application ID.")
    return value


def _run(args: list[str], app_id: str) -> dict:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=1200, check=False)
        return {
            "application_id": app_id,
            "returncode": result.returncode,
            "stdout": result.stdout[-12000:],
            "stderr": result.stderr[-8000:],
        }
    except FileNotFoundError as exc:
        raise RuntimeError("Flatpak is not installed on this system.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Flatpak operation exceeded the 20-minute timeout.") from exc


def install_flatpak(app_id: str) -> dict:
    value = _validate_id(app_id)
    return _run(["flatpak", "install", "--user", "--assumeyes", "flathub", value], value)


def uninstall_flatpak(app_id: str) -> dict:
    value = _validate_id(app_id)
    return _run(["flatpak", "uninstall", "--user", "--assumeyes", value], value)
