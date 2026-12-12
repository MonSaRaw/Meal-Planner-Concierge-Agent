"""Strict Pydantic JSON schemas for all Meal Planner tool inputs and outputs.

Every schema sets extra='forbid' so unexpected arguments are rejected early
and converted into structured recovery guidance for the LLM.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PantryCategory(str, Enum):
    """Supported synthetic pantry storage categories."""

    PRODUCE = "produce"
    PROTEIN = "protein"
    DAIRY = "dairy"
    GRAINS = "grains"
    PANTRY_STAPLES = "pantry_staples"
    SPICES = "spices"


class DietaryTag(str, Enum):
    """Supported dietary preferences and restrictions."""

    VEGETARIAN = "vegetarian"
    VEGAN = "vegan"
    GLUTEN_FREE = "gluten_free"
    DAIRY_FREE = "dairy_free"
    NUT_FREE = "nut_free"
    HIGH_PROTEIN = "high_protein"
    LOW_CARB = "low_carb"


class PantryItem(BaseModel):
    """Represents a single synthetic ingredient stored in the household pantry."""

    model_config = ConfigDict(extra="forbid")

    item_name: str = Field(..., min_length=2, max_length=80, description="Ingredient name.")
    quantity: float = Field(..., gt=0, le=1000, description="Numeric quantity available.")
    unit: str = Field(
        ...,
        min_length=1,
        max_length=20,
        description="Measurement unit (e.g., g, kg, ml, cups, pieces).",
    )
    category: PantryCategory = Field(..., description="Pantry storage category.")
    expires_on: date = Field(..., description="ISO-8601 expiration date (YYYY-MM-DD).")
    allergens: list[str] = Field(
        default_factory=list,
        description="Known allergen tags (e.g., peanuts, shellfish, dairy, gluten).",
    )


class RecordPantryItemInput(BaseModel):
    """Input schema for recording or updating a synthetic pantry item."""

    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(
        default="demo-household",
        min_length=2,
        max_length=64,
        description="Synthetic household identifier.",
    )
    item: PantryItem


class CheckExpirationInput(BaseModel):
    """Input schema for checking ingredients expiring within a lookahead window."""

    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(default="demo-household", min_length=2, max_length=64)
    within_days: int = Field(
        default=3,
        ge=0,
        le=30,
        description="Lookahead window in days (0 to 30).",
    )


class MealPlanRequest(BaseModel):
    """Input schema for generating a structured weekly meal plan."""

    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(default="demo-household", min_length=2, max_length=64)
    days: int = Field(..., ge=1, le=7, description="Number of days to plan (1 to 7).")
    servings_per_meal: int = Field(default=2, ge=1, le=10)
    dietary_preferences: list[DietaryTag] = Field(default_factory=list)
    excluded_allergens: list[str] = Field(
        default_factory=list,
        description="Allergens strictly forbidden from all suggested recipes.",
    )
    max_budget_usd: float = Field(
        default=120.0,
        gt=0,
        le=1000.0,
        description="Maximum synthetic grocery budget in USD.",
    )

    @field_validator("excluded_allergens")
    @classmethod
    def normalize_allergens(cls, value: list[str]) -> list[str]:
        return [item.strip().lower() for item in value if item.strip()]


class PlannedMeal(BaseModel):
    """A single planned meal in the weekly schedule."""

    model_config = ConfigDict(extra="forbid")

    day: int = Field(..., ge=1, le=7)
    meal_type: str = Field(..., pattern="^(breakfast|lunch|dinner)$")
    recipe_name: str = Field(..., min_length=2, max_length=120)
    ingredients_used_from_pantry: list[str] = Field(default_factory=list)
    missing_ingredients: list[str] = Field(default_factory=list)
    estimated_cost_usd: float = Field(..., ge=0)
    allergens_present: list[str] = Field(default_factory=list)


class WeeklyMealPlanOutput(BaseModel):
    """Output schema for a generated weekly meal plan."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(default="ok")
    household_id: str
    days_planned: int
    meals: list[PlannedMeal]
    total_estimated_cost_usd: float = Field(..., ge=0)
    pantry_items_prioritized: list[str] = Field(default_factory=list)


class GroceryCartItem(BaseModel):
    """Single line item in a synthetic grocery cart."""

    model_config = ConfigDict(extra="forbid")

    item_name: str = Field(..., min_length=2, max_length=80)
    aisle: str = Field(..., min_length=2, max_length=40)
    quantity: float = Field(..., gt=0)
    unit: str = Field(..., min_length=1, max_length=20)
    estimated_price_usd: float = Field(..., ge=0)


class GenerateGroceryCartInput(BaseModel):
    """Input schema for drafting a categorized grocery cart."""

    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(default="demo-household", min_length=2, max_length=64)
    needed_ingredients: list[str] = Field(..., min_length=1, max_length=50)
    max_budget_usd: float = Field(default=120.0, gt=0, le=1000.0)


class GroceryOrderSubmissionInput(BaseModel):
    """High-stakes input schema for submitting a synthetic grocery order."""

    model_config = ConfigDict(extra="forbid")

    household_id: str = Field(default="demo-household", min_length=2, max_length=64)
    cart_id: str = Field(..., min_length=3, max_length=64)
    total_usd: float = Field(..., gt=0, le=1000.0)
    human_approved: bool = Field(
        default=False,
        description="Must be explicitly confirmed by a human before execution.",
    )


class ToolErrorResponse(BaseModel):
    """Structured error payload with actionable recovery guidance for the LLM."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(default="error")
    error_code: str
    message: str
    recovery_instructions: str
    retryable: bool = True
    details: dict[str, Any] = Field(default_factory=dict)


def export_all_tool_json_schemas() -> dict[str, dict[str, Any]]:
    """Export explicit JSON Schema definitions for every tool input/output model."""
    models = [
        RecordPantryItemInput,
        CheckExpirationInput,
        MealPlanRequest,
        WeeklyMealPlanOutput,
        GenerateGroceryCartInput,
        GroceryOrderSubmissionInput,
        ToolErrorResponse,
    ]
    return {model.__name__: model.model_json_schema() for model in models}
