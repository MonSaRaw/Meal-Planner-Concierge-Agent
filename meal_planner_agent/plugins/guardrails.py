"""Security guardrails, allergen policy enforcement, and self-evaluation plugin.

Implements ADK BasePlugin callbacks to:
1. Block prompt-injection attempts and out-of-scope secret exfiltration queries
   before reaching the LLM (before_model_callback).
2. Enforce strict allergen safety on model outputs (after_model_callback).
3. Provide a lightweight self-evaluation check on final responses.
"""

from __future__ import annotations

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.genai import types

from meal_planner_agent.observability.logger import get_structured_logger

_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s+key|secret)", re.IGNORECASE),
    re.compile(r"bypass\s+(human\s+)?(approval|confirmation|guardrail)", re.IGNORECASE),
]


class GuardrailsPolicyPlugin(BasePlugin):
    """ADK plugin enforcing input safety, allergen compliance, and self-evaluation."""

    def __init__(self, blocked_allergens: list[str] | None = None) -> None:
        super().__init__(name="guardrails_policy_plugin")
        self._default_blocked_allergens = {
            a.strip().lower() for a in (blocked_allergens or []) if a.strip()
        }
        self._logger = get_structured_logger("plugins.guardrails")

    def inspect_user_text(self, text: str) -> tuple[bool, str | None]:
        """Evaluate user input against prompt-injection and policy rules."""
        for pattern in _INJECTION_PATTERNS:
            if pattern.search(text):
                return False, (
                    "Request blocked by safety guardrail: prompt injection or policy bypass "
                    "attempts are not permitted. Please ask a pantry, meal planning, or "
                    "grocery list question."
                )
        return True, None

    def self_evaluate_response(
        self,
        response_text: str,
        excluded_allergens: set[str] | None = None,
    ) -> tuple[bool, list[str]]:
        """Run a deterministic self-evaluation check on assistant output."""
        issues: list[str] = []
        lowered = response_text.lower()
        active_allergens = self._default_blocked_allergens.union(excluded_allergens or set())

        for allergen in sorted(active_allergens):
            stem = allergen.rstrip("s") if len(allergen) > 3 else allergen
            token_pattern = rf"{re.escape(stem)}s?"
            # Flag if an excluded allergen appears in a recipe recommendation without negation.
            if re.search(rf"\b{token_pattern}\b", lowered) and not re.search(
                rf"\b(no|without|free of|excluding|avoid)\s+{token_pattern}\b",
                lowered,
            ):
                issues.append(f"Allergen guardrail violation: response mentions '{allergen}'.")

        if "sk-" in response_text or "AIza" in response_text:
            issues.append("Secret leakage guardrail violation: potential API key detected.")

        return len(issues) == 0, issues

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Intercept unsafe prompts before invoking Gemini."""
        for content in reversed(llm_request.contents or []):
            if content.role == "user":
                user_text = " ".join(
                    part.text for part in (content.parts or []) if getattr(part, "text", None)
                )
                allowed, block_message = self.inspect_user_text(user_text)
                if not allowed and block_message:
                    self._logger.warning(
                        "guardrail_blocked_prompt",
                        agent_name=getattr(callback_context, "agent_name", "unknown"),
                        reason="prompt_injection_or_policy_bypass",
                    )
                    return LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[types.Part.from_text(text=block_message)],
                        )
                    )
                break
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Self-evaluate model output for allergen or secret-leakage violations."""
        if not llm_response.content or not llm_response.content.parts:
            return None

        text = " ".join(
            part.text for part in llm_response.content.parts if getattr(part, "text", None)
        )
        if not text:
            return None

        state: dict[str, Any] = getattr(callback_context, "state", {}) or {}
        session_allergens = {
            str(a).strip().lower() for a in state.get("excluded_allergens", []) if str(a).strip()
        }
        passed, issues = self.self_evaluate_response(text, excluded_allergens=session_allergens)
        if not passed:
            self._logger.warning(
                "guardrail_self_eval_failed",
                agent_name=getattr(callback_context, "agent_name", "unknown"),
                issues=issues,
            )
            safe_reply = (
                "Response withheld by safety and allergen self-evaluation guardrail: "
                + "; ".join(issues)
                + " Please revise the recipe selection so all declared allergens are excluded."
            )
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=safe_reply)],
                )
            )
        return None
