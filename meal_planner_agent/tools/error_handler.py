"""Guided error handling utilities for Meal Planner tools.

Instead of letting unhandled exceptions crash an agent turn, tools convert
validation, lookup, and business-rule errors into structured payloads with
explicit recovery instructions so the LLM can self-correct.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any

from pydantic import ValidationError

from meal_planner_agent.tools.schemas import ToolErrorResponse


class DomainToolError(Exception):
    """Domain-specific error carrying explicit LLM recovery guidance."""

    def __init__(
        self,
        error_code: str,
        message: str,
        recovery_instructions: str,
        retryable: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.recovery_instructions = recovery_instructions
        self.retryable = retryable
        self.details = details or {}


def format_validation_error(exc: ValidationError, tool_name: str) -> dict[str, Any]:
    """Translate a Pydantic ValidationError into guided recovery instructions."""
    invalid_fields = [
        ".".join(str(part) for part in err.get("loc", ())) for err in exc.errors()
    ]
    field_summary = ", ".join(invalid_fields) or "unknown fields"
    payload = ToolErrorResponse(
        error_code="INVALID_TOOL_ARGUMENTS",
        message=f"Tool '{tool_name}' rejected invalid arguments for: {field_summary}.",
        recovery_instructions=(
            f"Inspect the required schema for '{tool_name}', fix the invalid field(s) "
            f"({field_summary}), ensure dates use YYYY-MM-DD and numbers stay within allowed "
            "bounds, and retry the tool call."
        ),
        retryable=True,
        details={"validation_errors": exc.errors()},
    )
    return payload.model_dump()


def guided_tool_error_handler(func: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Decorator that guarantees structured, LLM-recoverable error responses."""

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return func(*args, **kwargs)
        except ValidationError as exc:
            return format_validation_error(exc, func.__name__)
        except DomainToolError as exc:
            return ToolErrorResponse(
                error_code=exc.error_code,
                message=exc.message,
                recovery_instructions=exc.recovery_instructions,
                retryable=exc.retryable,
                details=exc.details,
            ).model_dump()
        except ValueError as exc:
            return ToolErrorResponse(
                error_code="VALUE_ERROR",
                message=str(exc),
                recovery_instructions=(
                    f"Verify parameter formats and value ranges for '{func.__name__}', "
                    "correct the offending argument, and retry."
                ),
                retryable=True,
            ).model_dump()
        except Exception as exc:  # noqa: BLE001
            return ToolErrorResponse(
                error_code="UNEXPECTED_TOOL_FAILURE",
                message=f"Unexpected failure in '{func.__name__}': {exc}",
                recovery_instructions=(
                    "Inform the user that the operation temporarily failed, avoid repeating "
                    "identical arguments blindly, and offer an alternative step."
                ),
                retryable=False,
            ).model_dump()

    return wrapper
