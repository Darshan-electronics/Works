from __future__ import annotations

import re
import shutil
import subprocess

PACKAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+:-]{0,199}$")


def _package_name(value: str) -> str:
    name = (value or "").strip()
    if not PACKAGE.fullmatch(name):
        raise ValueError("Enter a single valid RPM package name, not a command or option.")
    return name


def search_dnf(query: str) -> dict:
    value = (query or "").strip()
    if not value or len(value) > 100:
        raise ValueError("Enter a package search term between 1 and 100 characters.")
    if any(ch in value for ch in (";", "|", "&", ">", "<", "\n", "\r", "\x00")):
        raise ValueError("Search accepts plain text only.")
    if not shutil.which("dnf"):
        raise RuntimeError("DNF is not installed on this Linux distribution.")
    result = subprocess.run(
        ["dnf", "-q", "search", value],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    return {
        "query": value,
        "returncode": result.returncode,
        "stdout": result.stdout[-14000:],
        "stderr": result.stderr[-5000:],
    }


def _pkexec(action: str, package: str) -> dict:
    name = _package_name(package)
    if not shutil.which("pkexec"):
        raise RuntimeError("PolicyKit pkexec is unavailable. Use your system package manager manually.")
    result = subprocess.run(
        ["pkexec", "dnf", action, "-y", name],
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    return {
        "package": name,
        "action": action,
        "returncode": result.returncode,
        "stdout": result.stdout[-14000:],
        "stderr": result.stderr[-8000:],
        "note": "System package changes use the desktop PolicyKit authentication prompt.",
    }


def install_dnf(package: str) -> dict:
    return _pkexec("install", package)


def remove_dnf(package: str) -> dict:
    return _pkexec("remove", package)
