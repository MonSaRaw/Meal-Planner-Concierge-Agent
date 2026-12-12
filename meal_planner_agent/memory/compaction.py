"""Context and history compaction utilities to prevent token bloat.

Provides both:
1. ADK-native EventsCompactionConfig for automatic sliding-window compaction
   on the ADK App.
2. A deterministic token-budget HistoryCompactor for direct testing and
   pre-model context trimming.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google.adk.apps.app import EventsCompactionConfig


@dataclass(frozen=True)
class CompactionResult:
    """Result of compacting a conversation turn list."""

    compacted_messages: list[dict[str, Any]]
    dropped_count: int
    estimated_tokens_before: int
    estimated_tokens_after: int
    summary_inserted: bool


def build_adk_compaction_config(
    compaction_interval: int = 6,
    overlap_size: int = 2,
    token_threshold: int = 4000,
    event_retention_size: int = 8,
) -> EventsCompactionConfig:
    """Create an ADK-native EventsCompactionConfig for sliding-window compaction.

    Args:
        compaction_interval: Number of user turns between compaction passes.
        overlap_size: Number of recent events retained across compaction windows.
        token_threshold: Approximate token threshold triggering compaction.
        event_retention_size: Minimum recent events preserved verbatim.

    Returns:
        Configured ADK EventsCompactionConfig instance.
    """
    return EventsCompactionConfig(
        compaction_interval=compaction_interval,
        overlap_size=overlap_size,
        token_threshold=token_threshold,
        event_retention_size=event_retention_size,
    )


def estimate_token_count(text: str) -> int:
    """Fast heuristic token estimator (~4 characters per token)."""
    return max(1, (len(text) + 3) // 4)


class HistoryCompactor:
    """Token-aware sliding-window and summarization compactor for chat history."""

    def __init__(self, max_tokens: int = 2000, keep_recent_turns: int = 4) -> None:
        if max_tokens < 64:
            raise ValueError("max_tokens must be at least 64.")
        if keep_recent_turns < 1:
            raise ValueError("keep_recent_turns must be at least 1.")
        self.max_tokens = max_tokens
        self.keep_recent_turns = keep_recent_turns

    def compact(self, messages: list[dict[str, Any]]) -> CompactionResult:
        """Compact older conversation turns into a concise rolling summary.

        Args:
            messages: List of message dicts containing 'role' and 'content'.

        Returns:
            CompactionResult with trimmed messages and token reduction stats.
        """
        tokens_before = sum(estimate_token_count(str(m.get("content", ""))) for m in messages)
        if tokens_before <= self.max_tokens or len(messages) <= self.keep_recent_turns:
            return CompactionResult(
                compacted_messages=list(messages),
                dropped_count=0,
                estimated_tokens_before=tokens_before,
                estimated_tokens_after=tokens_before,
                summary_inserted=False,
            )

        older = messages[: -self.keep_recent_turns]
        recent = messages[-self.keep_recent_turns :]

        highlights = []
        for msg in older:
            role = msg.get("role", "user")
            snippet = str(msg.get("content", "")).strip().replace("\n", " ")[:120]
            if snippet:
                highlights.append(f"- {role}: {snippet}")

        summary_text = (
            f"Compacted summary of {len(older)} earlier turns:\n" + "\n".join(highlights[:8])
        )
        summary_msg = {"role": "system", "content": summary_text}
        compacted = [summary_msg, *recent]
        tokens_after = sum(estimate_token_count(str(m.get("content", ""))) for m in compacted)

        return CompactionResult(
            compacted_messages=compacted,
            dropped_count=len(older),
            estimated_tokens_before=tokens_before,
            estimated_tokens_after=tokens_after,
            summary_inserted=True,
        )
