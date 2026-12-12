"""Strategic model routing for cost-latency-quality optimization.

Routes lightweight extraction, triage, tool execution, and validation tasks to
Gemini Flash while reserving Gemini Pro for complex multi-day meal planning
and multi-constraint optimization.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from meal_planner_agent.config.secrets import RuntimeConfig
from meal_planner_agent.observability.logger import get_structured_logger


class TaskComplexity(str, Enum):
    """Task complexity tiers mapped to appropriate Gemini model families."""

    FAST_TRIAGE = "fast_triage"
    TOOL_EXECUTION = "tool_execution"
    VALIDATION = "validation"
    COMPLEX_PLANNING = "complex_planning"


@dataclass(frozen=True)
class ModelRouteDecision:
    """Recorded model routing decision with rationale."""

    task_complexity: TaskComplexity
    model_name: str
    rationale: str


class StrategicModelRouter:
    """Selects the optimal Gemini model for each sub-agent role."""

    def __init__(self, config: RuntimeConfig | None = None) -> None:
        self._config = config or RuntimeConfig.from_env()
        self._logger = get_structured_logger("agents.model_router")

    def select_model(self, complexity: TaskComplexity) -> ModelRouteDecision:
        """Choose between Flash and Pro models based on task complexity."""
        if complexity == TaskComplexity.COMPLEX_PLANNING:
            decision = ModelRouteDecision(
                task_complexity=complexity,
                model_name=self._config.planning_model_name,
                rationale=(
                    "Routed to Gemini Pro for multi-day nutritional balancing, "
                    "pantry waste optimization, and budget constraint solving."
                ),
            )
        else:
            decision = ModelRouteDecision(
                task_complexity=complexity,
                model_name=self._config.fast_model_name,
                rationale=(
                    f"Routed to Gemini Flash for low-latency {complexity.value} "
                    "and deterministic tool execution."
                ),
            )
        self._logger.info(
            "model_route_selected",
            task_complexity=decision.task_complexity.value,
            model_name=decision.model_name,
            rationale=decision.rationale,
        )
        return decision
