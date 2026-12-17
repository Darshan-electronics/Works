from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable

from ..ai import learn_from_research
from ..config import get_searxng_urls, get_web_research_enabled
from ..knowledge import remember
from ..memory import add_memory, audit
from .web_research import search_web


DEFAULT_INTERESTS = (
    "VLSI semiconductor design and ASIC physical design",
    "quantum computing hardware and quantum control electronics",
    "AI accelerators and electronics engineering",
    "embedded systems robotics and FPGA design",
)


def _interests() -> list[str]:
    configured = os.getenv("JARVIS_INTERESTS", "").strip()
    values = configured.split(";") if configured else list(DEFAULT_INTERESTS)
    return [value.strip() for value in values if value.strip()][:20]


async def background_learning_loop(is_idle: Callable[[], bool]) -> None:
    """Learn from a small number of source-backed searches only while JARVIS is idle."""
    topics = _interests()
    if not topics:
        return
    index = 0
    idle_minutes = max(10, min(240, int(os.getenv("JARVIS_LEARNING_IDLE_MINUTES", "30"))))
    interval_hours = max(3, min(24, int(os.getenv("JARVIS_LEARNING_INTERVAL_HOURS", "6"))))
    while True:
        await asyncio.sleep(900)
        if os.getenv("JARVIS_BACKGROUND_LEARNING", "true").strip().lower() not in {"1", "true", "yes", "on"}:
            continue
        if not get_web_research_enabled() or not is_idle():
            continue
        topic = topics[index % len(topics)]
        index += 1
        try:
            results = []
            for search_url in get_searxng_urls():
                results = await search_web(topic, search_url)
                if results:
                    break
            if not results:
                audit("background_learning", "LOW", "no_results", topic)
                await asyncio.sleep(interval_hours * 3600)
                continue
            note = await learn_from_research(topic, results)
            urls = "\n".join(item.get("url", "") for item in results[:8] if item.get("url"))
            facts = "\n".join(f"- {item}" for item in note.get("facts", []))
            caveats = "\n".join(f"- {item}" for item in note.get("caveats", []))
            content = (
                f"{note.get('summary', '')}\n\nFacts:\n{facts}"
                f"\n\nCaveats:\n{caveats}"
            )
            remember(note.get("title", topic), content, source="background_web_research", url=urls)
            add_memory("learned_topic", f"Background research: {topic}", source="background_web_research", confidence=0.65, approved=True)
            audit("background_learning", "LOW", "saved_with_sources", topic)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            audit("background_learning", "LOW", "error", f"{topic}: {type(exc).__name__}: {exc}"[:500])
        await asyncio.sleep(interval_hours * 3600)
