"""Human-in-the-Loop (HITL) approval hook for high-stakes agent actions.

Halts execution of financial or destructive tools before they run unless
explicit human confirmation is present in either the tool arguments or
session approval state.
"""

from __future__ import annotations

from typing import Any

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from meal_planner_agent.observability.logger import get_structured_logger

HIGH_STAKES_TOOLS: frozenset[str] = frozenset(
    {
        "submit_grocery_order_for_approval",
        "clear_expired_pantry_items",
    }
)


class HumanApprovalPlugin(BasePlugin):
    """ADK plugin enforcing explicit human sign-off on high-stakes tool calls."""

    def __init__(self, protected_tools: frozenset[str] = HIGH_STAKES_TOOLS) -> None:
        super().__init__(name="human_approval_plugin")
        self._protected_tools = protected_tools
        self._logger = get_structured_logger("plugins.human_approval")

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Pause high-stakes actions unless explicit human approval is recorded."""
        if tool.name not in self._protected_tools:
            return None

        state = getattr(tool_context, "state", {}) or {}
        approved_in_args = bool(tool_args.get("human_approved", False))
        approved_in_state = tool.name in set(state.get("approved_high_stakes_actions", []))

        if approved_in_args or approved_in_state:
            self._logger.info(
                "human_approval_verified",
                tool_name=tool.name,
                approved_in_args=approved_in_args,
                approved_in_state=approved_in_state,
            )
            return None

        self._logger.warning(
            "human_approval_required_halt",
            tool_name=tool.name,
            reason="High-stakes action halted pending explicit human confirmation.",
        )
        return {
            "status": "pending_human_approval",
            "tool_name": tool.name,
            "requires_confirmation": True,
            "message": (
                f"Execution of '{tool.name}' has been paused by the Human-in-the-Loop "
                "approval hook. Present the exact action details to the user and obtain "
                "explicit confirmation before retrying with human_approved=True."
            ),
        }
