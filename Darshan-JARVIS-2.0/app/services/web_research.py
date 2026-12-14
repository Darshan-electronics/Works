"""Small HTTP client for SearXNG web research."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx


async def search_web(query: str, searxng_url: str) -> list[dict[str, str]]:
    """Return up to eight normalized SearXNG results.

    An unavailable search service is represented by an empty list so callers
    can show a useful "research unavailable" state without crashing chat.
    """
    if not query or not query.strip() or not searxng_url:
        return []

    base_url = searxng_url.rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return []

    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
            response = await client.get(
                f"{base_url}/search",
                params={"q": query.strip(), "format": "json", "language": "en"},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, ValueError):
        return []

    results = payload.get("results", []) if isinstance(payload, dict) else []
    normalized: list[dict[str, str]] = []
    for item in results[:8]:
        if not isinstance(item, dict):
            continue
        normalized.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "content": str(item.get("content") or ""),
            }
        )
    return normalized


async def fetch_page(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only absolute HTTP(S) URLs can be fetched")

    async with httpx.AsyncClient(
        timeout=30,
        follow_redirects=True,
        headers={"User-Agent": "Darshan-JARVIS/2.0"},
    ) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text[:200000]
