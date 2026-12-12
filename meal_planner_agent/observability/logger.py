"""Structured JSON logging configured with structlog and automatic PII redaction.

All runtime modules emit machine-parseable JSON logs compatible with Google
Cloud Logging instead of plain print statements.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from meal_planner_agent.config.secrets import RuntimeConfig
from meal_planner_agent.observability.pii_scrubber import redact_structure

_CONFIGURED = False


def _scrub_event_dict(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Structlog processor that redacts PII from every log field before serialization."""
    return redact_structure(event_dict)


def configure_structured_logging(level: str | None = None) -> None:
    """Initialize process-wide JSON structured logging."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    log_level_name = (level or RuntimeConfig.from_env().log_level).upper()
    numeric_level = getattr(logging, log_level_name, logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _scrub_event_dict,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    _CONFIGURED = True


def get_structured_logger(component: str) -> structlog.stdlib.BoundLogger:
    """Return a JSON logger bound to a specific agent component name."""
    configure_structured_logging()
    return structlog.get_logger(component=component)
