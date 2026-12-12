"""Asynchronous background memory extraction and consolidation.

Runs dietary preference extraction, PII scrubbing, and persistence in
non-blocking asyncio background tasks so user-facing turns stay fast.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from meal_planner_agent.memory.session_store import PantryStoreProtocol, get_pantry_store
from meal_planner_agent.observability.logger import get_structured_logger
from meal_planner_agent.observability.pii_scrubber import redact_pii

PREFERENCE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(allergic to|no)\s+(peanuts?|shellfish|dairy|gluten|soy)\b", re.I), "allergen"),
    (re.compile(r"\b(vegetarian|vegan|gluten[- ]free|dairy[- ]free|nut[- ]free)\b", re.I), "diet"),
    (re.compile(r"\bbudget\s+(?:of\s+)?\$?(\d+(?:\.\d{1,2})?)\b", re.I), "budget"),
]


class AsyncMemoryConsolidator:
    """Schedules non-blocking background tasks to consolidate household preferences."""

    def __init__(self, store: PantryStoreProtocol | None = None) -> None:
        self._store = store
        self._tasks: set[asyncio.Task[Any]] = set()
        self._logger = get_structured_logger("memory.async_consolidator")

    def schedule_consolidation(
        self, household_id: str, conversation_text: str
    ) -> asyncio.Task[list[str]]:
        """Dispatch background memory consolidation without blocking the active turn.

        Args:
            household_id: Synthetic household identifier.
            conversation_text: Recent user or assistant message text.

        Returns:
            The scheduled asyncio.Task resolving to the list of extracted facts.
        """
        task = asyncio.create_task(
            self._extract_and_persist(household_id=household_id, raw_text=conversation_text),
            name=f"memory-consolidate-{household_id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def flush(self) -> None:
        """Await all pending background consolidation tasks (used on shutdown/tests)."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def _extract_and_persist(self, household_id: str, raw_text: str) -> list[str]:
        # Yield to event loop so the foreground turn completes immediately.
        await asyncio.sleep(0)
        scrubbed_text = redact_pii(raw_text)
        extracted: list[str] = []

        for pattern, category in PREFERENCE_PATTERNS:
            for match in pattern.finditer(scrubbed_text):
                extracted.append(f"{category}:{match.group(0).strip().lower()}")

        if extracted:
            store = self._store or get_pantry_store()
            store.save_memory_facts(household_id, extracted)
            self._logger.info(
                "memory_consolidated",
                household_id=household_id,
                facts_saved=len(extracted),
            )
        return extracted
