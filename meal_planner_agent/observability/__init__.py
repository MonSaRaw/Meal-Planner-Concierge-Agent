"""Observability, structured JSON logging, OpenTelemetry tracing, and PII scrubbing."""

from meal_planner_agent.observability.audit_hook import AuditRecord, IntentOutcomeAuditPlugin
from meal_planner_agent.observability.logger import (
    configure_structured_logging,
    get_structured_logger,
)
from meal_planner_agent.observability.pii_scrubber import redact_pii, redact_structure
from meal_planner_agent.observability.tracing import (
    configure_tracing,
    get_in_memory_span_exporter,
    get_tracer,
)

__all__ = [
    "AuditRecord",
    "IntentOutcomeAuditPlugin",
    "configure_structured_logging",
    "configure_tracing",
    "get_in_memory_span_exporter",
    "get_structured_logger",
    "get_tracer",
    "redact_pii",
    "redact_structure",
]
