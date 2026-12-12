"""Multi-agent ADK orchestration for the Meal Planner Concierge Agent.

Architecture:
- root_agent (Coordinator, LlmAgent on Gemini Flash)
  ├── inventory_manager_agent (LlmAgent on Gemini Flash)
  ├── meal_planning_pipeline (SequentialAgent)
  │   ├── dietary_analyzer_agent (LlmAgent on Gemini Flash)
  │   ├── weekly_meal_planner_agent (LlmAgent on Gemini Pro)
  │   └── nutrition_validator_agent (LlmAgent on Gemini Flash)
  └── grocery_checkout_agent (LlmAgent on Gemini Flash, guarded by HITL hook)

Wrapped in an ADK App configured with:
- EventsCompactionConfig (sliding-window history compaction)
- GuardrailsPolicyPlugin (input safety + allergen self-evaluation)
- HumanApprovalPlugin (HITL stop on financial/destructive actions)
- IntentOutcomeAuditPlugin (structured intent vs. outcome logs + OpenTelemetry)
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.apps import App

from meal_planner_agent.agents.instructions import (
    COORDINATOR_INSTRUCTION,
    DIETARY_ANALYZER_INSTRUCTION,
    GROCERY_CHECKOUT_INSTRUCTION,
    INVENTORY_MANAGER_INSTRUCTION,
    NUTRITION_VALIDATOR_INSTRUCTION,
    WEEKLY_MEAL_PLANNER_INSTRUCTION,
)
from meal_planner_agent.agents.model_router import StrategicModelRouter, TaskComplexity
from meal_planner_agent.memory.compaction import build_adk_compaction_config
from meal_planner_agent.observability.audit_hook import IntentOutcomeAuditPlugin
from meal_planner_agent.observability.tracing import configure_tracing
from meal_planner_agent.plugins.guardrails import GuardrailsPolicyPlugin
from meal_planner_agent.plugins.human_approval import HumanApprovalPlugin
from meal_planner_agent.tools.pantry_tools import (
    check_pantry_expiration,
    clear_expired_pantry_items,
    generate_grocery_cart,
    generate_weekly_meal_plan,
    list_pantry_inventory,
    record_pantry_item,
    submit_grocery_order_for_approval,
    validate_dietary_constraints,
)


def build_meal_planner_agents() -> tuple[LlmAgent, App]:
    """Construct the multi-agent Coordinator hierarchy and ADK App."""
    configure_tracing()
    router = StrategicModelRouter()

    fast_model = router.select_model(TaskComplexity.TOOL_EXECUTION).model_name
    validation_model = router.select_model(TaskComplexity.VALIDATION).model_name
    planning_model = router.select_model(TaskComplexity.COMPLEX_PLANNING).model_name
    triage_model = router.select_model(TaskComplexity.FAST_TRIAGE).model_name

    inventory_manager_agent = LlmAgent(
        name="inventory_manager_agent",
        model=fast_model,
        description="Checks pantry inventory, identifies expiring items, and updates stock.",
        instruction=INVENTORY_MANAGER_INSTRUCTION,
        tools=[
            list_pantry_inventory,
            check_pantry_expiration,
            record_pantry_item,
            clear_expired_pantry_items,
        ],
    )

    dietary_analyzer_agent = LlmAgent(
        name="dietary_analyzer_agent",
        model=fast_model,
        description="Extracts dietary preferences, excluded allergens, and budget constraints.",
        instruction=DIETARY_ANALYZER_INSTRUCTION,
        output_key="dietary_profile_summary",
    )

    weekly_meal_planner_agent = LlmAgent(
        name="weekly_meal_planner_agent",
        model=planning_model,
        description="Generates optimized multi-day meal plans using Gemini Pro.",
        instruction=WEEKLY_MEAL_PLANNER_INSTRUCTION,
        tools=[generate_weekly_meal_plan],
        output_key="draft_weekly_meal_plan",
    )

    nutrition_validator_agent = LlmAgent(
        name="nutrition_validator_agent",
        model=validation_model,
        description="Validates proposed recipes against allergen and dietary rules.",
        instruction=NUTRITION_VALIDATOR_INSTRUCTION,
        tools=[validate_dietary_constraints],
        output_key="validated_meal_plan_report",
    )

    meal_planning_pipeline = SequentialAgent(
        name="meal_planning_pipeline",
        description=(
            "Sequential 3-stage pipeline: analyze dietary constraints, generate a "
            "pantry-first weekly meal plan on Gemini Pro, and validate allergen compliance."
        ),
        sub_agents=[
            dietary_analyzer_agent,
            weekly_meal_planner_agent,
            nutrition_validator_agent,
        ],
    )

    grocery_checkout_agent = LlmAgent(
        name="grocery_checkout_agent",
        model=fast_model,
        description=(
            "Drafts categorized grocery carts for missing ingredients and requires "
            "explicit human confirmation before order submission."
        ),
        instruction=GROCERY_CHECKOUT_INSTRUCTION,
        tools=[
            generate_grocery_cart,
            submit_grocery_order_for_approval,
        ],
    )

    coordinator = LlmAgent(
        name="meal_planner_coordinator",
        model=triage_model,
        description="Root concierge coordinator delegating pantry, planning, and checkout tasks.",
        instruction=COORDINATOR_INSTRUCTION,
        sub_agents=[
            inventory_manager_agent,
            meal_planning_pipeline,
            grocery_checkout_agent,
        ],
    )

    adk_app = App(
        name="meal_planner_concierge_agent",
        root_agent=coordinator,
        events_compaction_config=build_adk_compaction_config(),
        plugins=[
            GuardrailsPolicyPlugin(),
            HumanApprovalPlugin(),
            IntentOutcomeAuditPlugin(),
        ],
    )
    return coordinator, adk_app
