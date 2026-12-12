"""OpenTelemetry distributed tracing setup for agent turns and tool spans.

Links parent request spans through coordinator routing, sub-agent turns, and
tool executions. Supports Google Cloud Trace when ENABLE_CLOUD_TRACE=true and
provides an in-memory span exporter for deterministic unit tests.
"""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from meal_planner_agent.config.secrets import RuntimeConfig

_TRACER_INITIALIZED = False
_MEMORY_EXPORTER: InMemorySpanExporter | None = None


def configure_tracing(
    service_name: str = "meal-planner-concierge-agent",
    enable_in_memory_exporter: bool = True,
) -> TracerProvider:
    """Configure OpenTelemetry TracerProvider with optional Cloud Trace export."""
    global _TRACER_INITIALIZED, _MEMORY_EXPORTER

    if _TRACER_INITIALIZED:
        provider = trace.get_tracer_provider()
        if isinstance(provider, TracerProvider):
            return provider

    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    if enable_in_memory_exporter:
        _MEMORY_EXPORTER = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(_MEMORY_EXPORTER))

    cfg = RuntimeConfig.from_env()
    if cfg.enable_cloud_trace and cfg.gcp_project_id:
        try:
            from opentelemetry.exporter.cloud_trace import (  # type: ignore[import-untyped]
                CloudTraceSpanExporter,
            )

            cloud_exporter = CloudTraceSpanExporter(project_id=cfg.gcp_project_id)
            provider.add_span_processor(SimpleSpanProcessor(cloud_exporter))
        except ImportError:
            pass

    trace.set_tracer_provider(provider)
    _TRACER_INITIALIZED = True
    return provider


def get_tracer(name: str = "meal_planner_agent") -> trace.Tracer:
    """Return an OpenTelemetry tracer, initializing the provider if needed."""
    if not _TRACER_INITIALIZED:
        configure_tracing()
    return trace.get_tracer(name)


def get_in_memory_span_exporter() -> InMemorySpanExporter | None:
    """Return the in-memory OpenTelemetry span exporter for test verification."""
    if not _TRACER_INITIALIZED:
        configure_tracing()
    return _MEMORY_EXPORTER
