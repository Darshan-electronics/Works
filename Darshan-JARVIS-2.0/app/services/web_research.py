"""Small HTTP client for SearXNG web research."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse
from typing import Any

import httpx


def normalize_results(payload: Any, limit: int = 8) -> list[dict[str, str]]:
    """Convert SearXNG's result payload into stable, bounded records."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return []
    normalized: list[dict[str, str]] = []
    for item in payload["results"][: max(0, limit)]:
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


async def search_web(query: str, searxng_url: str) -> list[dict[str, str]]:
    """Return up to eight normalized SearXNG results, or [] when unavailable."""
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

    return normalize_results(payload)


def _ddgs_search_sync(query: str) -> list[dict[str, str]]:
    """Last-resort, keyless metasearch through DDGS."""
    try:
        from ddgs import DDGS

        with DDGS(timeout=12) as search:
            results = search.text(
                query,
                region="wt-wt",
                safesearch="moderate",
                max_results=8,
            )
        return [
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("href") or item.get("url") or ""),
                "content": str(item.get("body") or item.get("content") or ""),
            }
            for item in results
            if isinstance(item, dict)
        ][:8]
    except Exception:
        # Search providers can block or rate-limit requests. Keep chat available.
        return []


async def search_with_fallback(query: str, searxng_urls: list[str]) -> list[dict[str, str]]:
    """Try SearXNG endpoints, then keyless DDGS when none return results."""
    if not query or not query.strip():
        return []
    for url in searxng_urls:
        results = await search_web(query, url)
        if results:
            return results
    return await asyncio.to_thread(_ddgs_search_sync, query.strip())


async def fetch_page(url: str) -> str:
    """Fetch a page only when its URL is an absolute HTTP(S) URL."""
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
