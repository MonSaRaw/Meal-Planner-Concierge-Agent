"""Active PII redaction pipeline for logs, audit events, and memory storage.

Scrubs emails, phone numbers, credit card numbers, SSNs, and street addresses
before data is emitted to structured logs or persisted in memory. Supports
Google Cloud DLP when ENABLE_CLOUD_DLP=true and uses deterministic regex
redaction for fast local and CI execution.
"""

from __future__ import annotations

import re
from typing import Any

from meal_planner_agent.config.secrets import RuntimeConfig

_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (
        re.compile(
            r"\b\d{1,5}\s+[A-Za-z0-9.\s]{2,30}\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr)\b",
            re.IGNORECASE,
        ),
        "[REDACTED_ADDRESS]",
    ),
]


def redact_pii(text: str) -> str:
    """Scrub sensitive personal identifiers from a string."""
    if not text:
        return text

    cfg = RuntimeConfig.from_env()
    if cfg.enable_cloud_dlp and cfg.gcp_project_id:
        dlp_result = _redact_with_cloud_dlp(text, cfg.gcp_project_id)
        if dlp_result is not None:
            return dlp_result

    scrubbed = text
    for pattern, replacement in _PII_PATTERNS:
        scrubbed = pattern.sub(replacement, scrubbed)
    return scrubbed


def redact_structure(data: Any) -> Any:
    """Recursively redact PII across nested dicts, lists, and strings."""
    if isinstance(data, str):
        return redact_pii(data)
    if isinstance(data, dict):
        return {k: redact_structure(v) for k, v in data.items()}
    if isinstance(data, list):
        return [redact_structure(item) for item in data]
    if isinstance(data, tuple):
        return tuple(redact_structure(item) for item in data)
    return data


def _redact_with_cloud_dlp(text: str, project_id: str) -> str | None:
    """Optional Google Cloud DLP de-identification hook for cloud deployments."""
    try:
        from google.cloud import dlp_v2  # type: ignore[import-untyped]
    except ImportError:
        return None

    client = dlp_v2.DlpServiceClient()
    parent = f"projects/{project_id}"
    response = client.deidentify_content(
        request={
            "parent": parent,
            "deidentify_config": {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            },
            "inspect_config": {
                "info_types": [
                    {"name": "EMAIL_ADDRESS"},
                    {"name": "PHONE_NUMBER"},
                    {"name": "CREDIT_CARD_NUMBER"},
                    {"name": "US_SOCIAL_SECURITY_NUMBER"},
                    {"name": "STREET_ADDRESS"},
                ]
            },
            "item": {"value": text},
        }
    )
    return str(response.item.value)
