from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import socket
from email.message import Message
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import httpx


DOWNLOAD_DIR = Path.home() / "Downloads" / "JARVIS"
MAX_BYTES = 1024 * 1024 * 1024
MAX_REDIRECTS = 4
SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._ -]+")


def _public_https_url(value: str) -> str:
    url = (value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Downloads require an HTTPS URL.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not accepted.")
    host = parsed.hostname.rstrip(".")
    if host.lower() in {"localhost", "localhost.localdomain"}:
        raise ValueError("Local and private network hosts cannot be downloaded.")
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        try:
            records = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"Could not resolve download host: {host}") from exc
        addresses = []
        for record in records:
            try:
                addresses.append(ipaddress.ip_address(record[4][0].split("%", 1)[0]))
            except ValueError:
                continue
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("The download host must resolve only to public IP addresses.")
    return url


def _filename(url: str, content_disposition: str | None) -> str:
    name = ""
    if content_disposition:
        message = Message()
        message["content-disposition"] = content_disposition
        name = message.get_filename() or ""
    if not name:
        name = Path(unquote(urlparse(url).path)).name
    name = SAFE_FILENAME.sub("_", name).strip(" ._-")[:160]
    return name or "download.bin"


def download_https(url: str, max_bytes: int = MAX_BYTES) -> dict:
    current = _public_https_url(url)
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    total = 0
    response_url = current
    headers = {"User-Agent": "Darshan-JARVIS/2.0 (user-approved download)"}

    with httpx.Client(
        timeout=httpx.Timeout(connect=15, read=60, write=30, pool=15),
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for redirect in range(MAX_REDIRECTS + 1):
            with client.stream("GET", current, headers=headers) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    if redirect >= MAX_REDIRECTS:
                        raise RuntimeError("Too many redirects; download was not started.")
                    location = response.headers.get("location")
                    if not location:
                        raise RuntimeError("Server returned a redirect without a Location header.")
                    current = _public_https_url(urljoin(current, location))
                    continue

                response.raise_for_status()
                length = response.headers.get("content-length")
                if length and int(length) > max_bytes:
                    raise ValueError(f"File exceeds the {max_bytes // (1024 * 1024)} MB download limit.")

                filename = _filename(str(response.url), response.headers.get("content-disposition"))
                target = DOWNLOAD_DIR / filename
                stem, suffix = target.stem, target.suffix
                counter = 1
                while target.exists():
                    target = DOWNLOAD_DIR / f"{stem}-{counter}{suffix}"
                    counter += 1

                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                fd = os.open(target, flags, 0o600)
                try:
                    with os.fdopen(fd, "wb") as file:
                        for chunk in response.iter_bytes(1024 * 256):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > max_bytes:
                                raise ValueError("Download exceeded the configured size limit.")
                            digest.update(chunk)
                            file.write(chunk)
                except Exception:
                    try:
                        target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise

                response_url = str(response.url)
                return {
                    "ok": True,
                    "filename": target.name,
                    "path": str(target),
                    "bytes": total,
                    "sha256": digest.hexdigest(),
                    "source": response_url,
                    "content_type": response.headers.get("content-type", ""),
                    "executed": False,
                    "note": "Saved as a non-executable user file. JARVIS did not open or run it.",
                }

    raise RuntimeError("Download did not complete.")
