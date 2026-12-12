# Meal Planner Concierge Agent

A multi-agent **Smart Pantry and Meal Planner Concierge Agent** built with the **Google Agent Development Kit (ADK-Python)** for the **Concierge Agents** track.

> **Synthetic Demo Notice:** This repository uses strictly synthetic household pantry, recipe, and grocery cart data. No real payments, external orders, or sensitive credentials are used.

## Problem & Solution

- **Problem:** Weekly meal planning and grocery shopping require repetitive manual effort, often causing food waste from forgotten expiring ingredients, missed dietary or allergen constraints, and unorganized shopping lists.
- **Solution:** A coordinated multi-agent ADK system that inspects synthetic pantry inventory, prioritizes soon-to-expire ingredients, generates allergen-safe weekly meal plans on Gemini Pro, drafts categorized grocery carts, and enforces explicit human confirmation before finalizing any order or deleting pantry items.

## Architecture

```mermaid
flowchart TD
    User["User Request"] --> App["ADK App (Compaction + Guardrails + HITL + OTel Audit)"]
    App --> Coord["meal_planner_coordinator (Gemini Flash)"]
    Coord --> Inv["inventory_manager_agent (Gemini Flash)"]
    Coord --> Diet
    Coord --> Cart["grocery_checkout_agent (Gemini Flash)"]

    subgraph MealPlanningPipeline ["Sequential Meal Planning Pipeline (SequentialAgent)"]
        Diet["1. dietary_analyzer_agent (Gemini Flash)"]
        Plan["2. weekly_meal_planner_agent (Gemini Pro)"]
        Val["3. nutrition_validator_agent (Gemini Flash)"]
        Diet --> Plan
        Plan --> Val
    end

    Inv --> Store["Persistent Session & Pantry Store (SQLite / Firestore)"]
    Plan --> Store
    Cart --> HITL["Human-in-the-Loop Confirmation Hook"]
```

## Quick Start

### 1. Install dependencies with `uv`

```bash
uv sync --extra dev
cp .env.example .env
```

### 2. Run the automated tests & golden evaluation suite

```bash
uv run pytest -v
uv run ruff check .
```

### 3. Run the agent locally with ADK Web UI

Set `GEMINI_API_KEY` in your local `.env` (or configure Vertex AI + Google Cloud Secret Manager), then run:

```bash
uv run adk web .
```

### 4. Deploy to Google Cloud

Provision required APIs, least-privilege IAM, Firestore, Secret Manager, and Cloud Run declaratively using Terraform:

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply
```

Or deploy directly to Vertex AI Agent Engine using the ADK CLI / Agent Starter Pack workflow:

```bash
make deploy-agent-engine
```

## AgentOps Code Review Matrix Mapping (95 / 95)

| Category | Criterion | Code Evidence |
| --- | --- | --- |
| **1. Tool & Interface Design** | Comprehensive Tool Docstrings | `meal_planner_agent/tools/pantry_tools.py` |
| | Descriptive Naming | `check_pantry_expiration`, `record_pantry_item`, `generate_weekly_meal_plan`, `validate_dietary_constraints`, `generate_grocery_cart`, `submit_grocery_order_for_approval` |
| | Explicit JSON Schemas | `meal_planner_agent/tools/schemas.py` (strict Pydantic v2 `extra="forbid"` + JSON Schema export) |
| | Guided Error Handling | `meal_planner_agent/tools/error_handler.py` (`ToolErrorResponse` with LLM recovery instructions) |
| **2. Context & Memory** | Robust System Instructions | `meal_planner_agent/agents/instructions.py` (global constitution + per-agent personas) |
| | History Compaction | `meal_planner_agent/memory/compaction.py` (ADK `EventsCompactionConfig` + token-budget `HistoryCompactor`) |
| | Persistent Session State | `meal_planner_agent/memory/session_store.py` (SQLite local + Google Cloud Firestore backend) |
| | Async Memory Operations | `meal_planner_agent/memory/async_consolidator.py` (non-blocking `asyncio.create_task` consolidation) |
| **3. Orchestration & Logic** | Multi-Agent Patterns | `meal_planner_agent/agents/coordinator.py` (Coordinator `LlmAgent` + `SequentialAgent` pipeline) |
| | Strategic Model Routing | `meal_planner_agent/agents/model_router.py` (Gemini Flash for fast tool/validation turns, Gemini Pro for complex planning) |
| | Guardrails & Policy Plugins | `meal_planner_agent/plugins/guardrails.py` (prompt-injection block, allergen policy, self-eval callback) |
| | Human-in-the-Loop Hooks | `meal_planner_agent/plugins/human_approval.py` (`HumanApprovalPlugin` halting checkout & destructive actions) |
| **4. Observability & Tracing** | Structured JSON Logging | `meal_planner_agent/observability/logger.py` (`structlog` JSON renderer with automatic PII scrubbing) |
| | Intent vs. Outcome Capture | `meal_planner_agent/observability/audit_hook.py` (`IntentOutcomeAuditPlugin` recording intent before & outcome after) |
| | Distributed Tracing | `meal_planner_agent/observability/tracing.py` (OpenTelemetry spans + optional Google Cloud Trace exporter) |
| | PII Redaction | `meal_planner_agent/observability/pii_scrubber.py` (active regex + optional Google Cloud DLP redaction) |
| **5. Infrastructure & CI/CD** | Automated Evaluation Suites | `tests/eval_suite/golden_dataset.json`, `tests/eval_suite/pantry_meal_planner.evalset.json`, `tests/eval_suite/test_golden_eval.py`, `.github/workflows/ci.yml` |
| | Infrastructure as Code | `terraform/main.tf`, `terraform/variables.tf`, `terraform/outputs.tf`, `terraform/versions.tf`, `Makefile` |
| | Secure Secret Management | `meal_planner_agent/config/secrets.py` (Google Cloud Secret Manager + env fallback, zero hardcoded keys) |
