"""Intent vs. Outcome observability plugin for ADK tool executions.

Captures every tool call's intended action BEFORE execution and records the
actual outcome, latency, and OpenTelemetry span AFTER execution, with active
PII redaction on all logged fields.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from meal_planner_agent.observability.logger import get_structured_logger
from meal_planner_agent.observability.pii_scrubber import redact_structure
from meal_planner_agent.observability.tracing import get_tracer


@dataclass
class AuditRecord:
    """Paired Intent-vs-Outcome audit record for a single tool invocation."""

    tool_name: str
    intended_action: str
    sanitized_args: dict[str, Any]
    started_at: float
    outcome_status: str = "in_flight"
    actual_outcome: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    matched_intent: bool = False


class IntentOutcomeAuditPlugin(BasePlugin):
    """ADK plugin recording structured Intent before execution and Outcome after."""

    def __init__(self) -> None:
        super().__init__(name="intent_outcome_audit_plugin")
        self._logger = get_structured_logger("observability.audit_hook")
        self._tracer = get_tracer("meal_planner_agent.audit")
        self._in_flight: dict[str, tuple[AuditRecord, Any]] = {}
        self.audit_log: list[AuditRecord] = []

    def _key(self, tool: BaseTool, tool_context: ToolContext) -> str:
        invocation_id = getattr(tool_context, "invocation_id", "local")
        return f"{invocation_id}:{tool.name}"

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Record the agent's intended tool action and open an OpenTelemetry span."""
        sanitized = redact_structure(tool_args)
        record = AuditRecord(
            tool_name=tool.name,
            intended_action=f"Execute tool '{tool.name}' with validated parameters.",
            sanitized_args=sanitized,
            started_at=time.perf_counter(),
        )
        span = self._tracer.start_span(
            name=f"tool.{tool.name}",
            attributes={
                "agent.tool.name": tool.name,
                "agent.audit.phase": "intent",
            },
        )
        self._in_flight[self._key(tool, tool_context)] = (record, span)
        self._logger.info(
            "tool_intent_captured",
            tool_name=tool.name,
            intended_action=record.intended_action,
            args=sanitized,
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Record actual outcome, compare against intent, and close the trace span."""
        key = self._key(tool, tool_context)
        entry = self._in_flight.pop(key, None)
        sanitized_result = redact_structure(result)
        status = (
            str(sanitized_result.get("status", "ok"))
            if isinstance(sanitized_result, dict)
            else "ok"
        )

        if entry is not None:
            record, span = entry
            record.latency_ms = round((time.perf_counter() - record.started_at) * 1000.0, 2)
            record.outcome_status = status
            record.actual_outcome = (
                sanitized_result
                if isinstance(sanitized_result, dict)
                else {"value": sanitized_result}
            )
            record.matched_intent = status in {"ok", "confirmed_synthetic_order"}
            span.set_attribute("agent.audit.outcome_status", status)
            span.set_attribute("agent.audit.matched_intent", record.matched_intent)
            span.set_attribute("agent.audit.latency_ms", record.latency_ms)
            span.end()
            self.audit_log.append(record)
            self._logger.info(
                "tool_outcome_captured",
                tool_name=tool.name,
                outcome_status=status,
                matched_intent=record.matched_intent,
                latency_ms=record.latency_ms,
                outcome=record.actual_outcome,
            )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Capture unexpected tool exceptions in both the audit log and trace span."""
        key = self._key(tool, tool_context)
        entry = self._in_flight.pop(key, None)
        if entry is not None:
            record, span = entry
            record.latency_ms = round((time.perf_counter() - record.started_at) * 1000.0, 2)
            record.outcome_status = "exception"
            record.actual_outcome = {"error": str(error)}
            record.matched_intent = False
            span.record_exception(error)
            span.set_attribute("agent.audit.outcome_status", "exception")
            span.end()
            self.audit_log.append(record)
            self._logger.error(
                "tool_execution_exception",
                tool_name=tool.name,
                error=str(error),
                latency_ms=record.latency_ms,
            )
        return None
