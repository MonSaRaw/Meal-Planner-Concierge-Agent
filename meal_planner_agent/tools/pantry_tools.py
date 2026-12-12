"""Action-specific, schema-validated tools for the Meal Planner Concierge Agent.

Every tool follows strict AgentOps interface design guidelines:
- Comprehensive Google-style docstrings covering purpose, parameters, and returns.
- Descriptive action-oriented names (no generic update helpers).
- Explicit Pydantic input/output JSON schema validation.
- Guided error handling that returns structured recovery instructions to the LLM.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from meal_planner_agent.memory.session_store import get_pantry_store
from meal_planner_agent.tools.error_handler import DomainToolError, guided_tool_error_handler
from meal_planner_agent.tools.schemas import (
    CheckExpirationInput,
    DietaryTag,
    GenerateGroceryCartInput,
    GroceryCartItem,
    GroceryOrderSubmissionInput,
    MealPlanRequest,
    PantryCategory,
    PantryItem,
    PlannedMeal,
    RecordPantryItemInput,
    WeeklyMealPlanOutput,
)

# Synthetic recipe catalog for deterministic local and evaluation runs.
SYNTHETIC_RECIPES: list[dict[str, Any]] = [
    {
        "recipe_name": "Spinach and Chickpea Lemon Bowl",
        "meal_type": "lunch",
        "ingredients": ["baby spinach", "chickpeas", "olive oil", "lemon", "quinoa"],
        "dietary_tags": ["vegetarian", "vegan", "gluten_free", "dairy_free", "nut_free"],
        "allergens": [],
        "estimated_cost_usd": 7.5,
    },
    {
        "recipe_name": "Herb Roasted Salmon with Brown Rice",
        "meal_type": "dinner",
        "ingredients": ["salmon fillet", "brown rice", "broccoli", "olive oil", "garlic"],
        "dietary_tags": ["gluten_free", "dairy_free", "nut_free", "high_protein"],
        "allergens": ["fish"],
        "estimated_cost_usd": 14.0,
    },
    {
        "recipe_name": "Overnight Oats with Blueberries",
        "meal_type": "breakfast",
        "ingredients": ["rolled oats", "oat milk", "blueberries", "chia seeds"],
        "dietary_tags": ["vegetarian", "vegan", "dairy_free", "nut_free"],
        "allergens": [],
        "estimated_cost_usd": 4.5,
    },
    {
        "recipe_name": "Tofu Veggie Stir-Fry",
        "meal_type": "dinner",
        "ingredients": ["firm tofu", "bell pepper", "broccoli", "soy sauce", "brown rice"],
        "dietary_tags": ["vegetarian", "vegan", "dairy_free", "nut_free", "high_protein"],
        "allergens": ["soy"],
        "estimated_cost_usd": 9.0,
    },
    {
        "recipe_name": "Greek Yogurt Parfait with Berries",
        "meal_type": "breakfast",
        "ingredients": ["greek yogurt", "blueberries", "rolled oats", "honey"],
        "dietary_tags": ["vegetarian", "nut_free", "high_protein"],
        "allergens": ["dairy"],
        "estimated_cost_usd": 5.0,
    },
    {
        "recipe_name": "Mediterranean Lentil Soup",
        "meal_type": "lunch",
        "ingredients": ["red lentils", "carrots", "celery", "garlic", "olive oil"],
        "dietary_tags": ["vegetarian", "vegan", "gluten_free", "dairy_free", "nut_free"],
        "allergens": [],
        "estimated_cost_usd": 6.5,
    },
    {
        "recipe_name": "Peanut Sesame Noodle Bowl",
        "meal_type": "dinner",
        "ingredients": ["rice noodles", "peanut butter", "carrots", "cucumber", "soy sauce"],
        "dietary_tags": ["vegetarian", "vegan", "dairy_free"],
        "allergens": ["peanuts", "soy", "sesame"],
        "estimated_cost_usd": 8.0,
    },
]

SYNTHETIC_AISLE_PRICING: dict[str, tuple[str, float, str]] = {
    "baby spinach": ("Produce", 3.49, "bag"),
    "chickpeas": ("Canned Goods", 1.79, "can"),
    "olive oil": ("Pantry Staples", 8.99, "bottle"),
    "lemon": ("Produce", 0.89, "piece"),
    "quinoa": ("Grains", 4.99, "bag"),
    "salmon fillet": ("Seafood", 11.50, "lb"),
    "brown rice": ("Grains", 3.99, "bag"),
    "broccoli": ("Produce", 2.49, "head"),
    "garlic": ("Produce", 1.25, "bulb"),
    "rolled oats": ("Grains", 4.29, "canister"),
    "oat milk": ("Dairy Alternatives", 4.49, "carton"),
    "blueberries": ("Produce", 3.99, "pint"),
    "chia seeds": ("Pantry Staples", 5.49, "bag"),
    "firm tofu": ("Refrigerated Protein", 2.99, "block"),
    "bell pepper": ("Produce", 1.50, "piece"),
    "soy sauce": ("Condiments", 3.29, "bottle"),
    "greek yogurt": ("Dairy", 5.29, "tub"),
    "honey": ("Pantry Staples", 6.49, "jar"),
    "red lentils": ("Grains", 3.49, "bag"),
    "carrots": ("Produce", 2.19, "bag"),
    "celery": ("Produce", 2.29, "bunch"),
}


@guided_tool_error_handler
def list_pantry_inventory(household_id: str = "demo-household") -> dict[str, Any]:
    """Retrieve all synthetic ingredients currently stored in the household pantry.

    Use this tool before suggesting recipes or creating grocery lists so the
    agent avoids buying ingredients the user already has on hand.

    Args:
        household_id: Synthetic household identifier (default: "demo-household").

    Returns:
        A dictionary containing:
            - status: "ok" on success or "error" on failure.
            - household_id: The queried household identifier.
            - item_count: Total number of distinct pantry items.
            - items: List of serialized PantryItem objects sorted by expiration date.
    """
    if not household_id or len(household_id.strip()) < 2:
        raise DomainToolError(
            error_code="INVALID_HOUSEHOLD_ID",
            message="household_id must be at least 2 non-whitespace characters.",
            recovery_instructions=(
                "Pass a valid household_id such as 'demo-household' and retry "
                "list_pantry_inventory."
            ),
        )
    store = get_pantry_store()
    items = store.list_pantry_items(household_id.strip())
    return {
        "status": "ok",
        "household_id": household_id.strip(),
        "item_count": len(items),
        "items": items,
    }


@guided_tool_error_handler
def check_pantry_expiration(
    within_days: int = 3,
    household_id: str = "demo-household",
) -> dict[str, Any]:
    """Identify synthetic pantry ingredients expiring within a given number of days.

    Prioritizing soon-to-expire ingredients in weekly meal plans minimizes
    household food waste.

    Args:
        within_days: Lookahead window in days between 0 and 30 (default: 3).
        household_id: Synthetic household identifier (default: "demo-household").

    Returns:
        A dictionary containing:
            - status: "ok" or "error".
            - cutoff_date: ISO-8601 date representing today + within_days.
            - expired_items: Ingredients whose expiration date is strictly before today.
            - expiring_soon_items: Ingredients expiring between today and cutoff_date.
    """
    validated = CheckExpirationInput(household_id=household_id, within_days=within_days)
    store = get_pantry_store()
    items = store.list_pantry_items(validated.household_id)

    today = date.today()
    cutoff = today + timedelta(days=validated.within_days)
    expired: list[dict[str, Any]] = []
    expiring_soon: list[dict[str, Any]] = []

    for item in items:
        exp_date = date.fromisoformat(item["expires_on"])
        if exp_date < today:
            expired.append(item)
        elif exp_date <= cutoff:
            expiring_soon.append(item)

    return {
        "status": "ok",
        "household_id": validated.household_id,
        "cutoff_date": cutoff.isoformat(),
        "expired_items": expired,
        "expiring_soon_items": expiring_soon,
    }


@guided_tool_error_handler
def record_pantry_item(
    item_name: str,
    quantity: float,
    unit: str,
    category: str,
    expires_on: str,
    allergens: list[str] | None = None,
    household_id: str = "demo-household",
) -> dict[str, Any]:
    """Add or update a synthetic ingredient in the persistent household pantry store.

    Args:
        item_name: Human-readable ingredient name (2 to 80 characters).
        quantity: Positive numeric quantity available (greater than 0).
        unit: Measurement unit such as "g", "kg", "ml", "cups", or "pieces".
        category: Storage category; must be one of produce, protein, dairy,
            grains, pantry_staples, or spices.
        expires_on: Expiration date formatted as ISO-8601 YYYY-MM-DD.
        allergens: Optional list of allergen labels (e.g., ["dairy", "peanuts"]).
        household_id: Synthetic household identifier (default: "demo-household").

    Returns:
        A dictionary containing status="ok" and the saved PantryItem payload,
        or a structured ToolErrorResponse with recovery instructions if validation fails.
    """
    payload = RecordPantryItemInput(
        household_id=household_id,
        item=PantryItem(
            item_name=item_name.strip().lower(),
            quantity=quantity,
            unit=unit.strip(),
            category=PantryCategory(category.strip().lower()),
            expires_on=date.fromisoformat(expires_on),
            allergens=[a.strip().lower() for a in (allergens or []) if a.strip()],
        ),
    )
    store = get_pantry_store()
    saved = store.upsert_pantry_item(payload.household_id, payload.item.model_dump(mode="json"))
    return {
        "status": "ok",
        "household_id": payload.household_id,
        "saved_item": saved,
    }


@guided_tool_error_handler
def clear_expired_pantry_items(
    household_id: str = "demo-household",
    human_approved: bool = False,
) -> dict[str, Any]:
    """Remove expired synthetic ingredients from the pantry after human confirmation.

    This is a high-stakes destructive action guarded by the human-in-the-loop
    approval hook. It will not delete items unless human_approved is True.

    Args:
        household_id: Synthetic household identifier (default: "demo-household").
        human_approved: Explicit human confirmation flag. Must be True to delete items.

    Returns:
        A dictionary reporting removed_count and removed_items when approved,
        or status="pending_human_approval" when human confirmation is required.
    """
    if not human_approved:
        return {
            "status": "pending_human_approval",
            "action": "clear_expired_pantry_items",
            "household_id": household_id,
            "message": (
                "Deleting expired pantry items requires explicit human confirmation. "
                "Ask the user to confirm before calling this tool with human_approved=True."
            ),
        }
    store = get_pantry_store()
    removed = store.delete_expired_items(household_id, date.today().isoformat())
    return {
        "status": "ok",
        "household_id": household_id,
        "removed_count": len(removed),
        "removed_items": removed,
    }


@guided_tool_error_handler
def validate_dietary_constraints(
    recipe_names: list[str],
    excluded_allergens: list[str] | None = None,
    dietary_preferences: list[str] | None = None,
) -> dict[str, Any]:
    """Validate candidate recipes against user dietary preferences and strict allergen rules.

    Args:
        recipe_names: List of recipe titles to evaluate.
        excluded_allergens: List of allergens strictly forbidden (e.g., ["peanuts", "dairy"]).
        dietary_preferences: Optional list of DietaryTag values (e.g., ["vegetarian"]).

    Returns:
        A dictionary with compliant_recipes, violations (with reasons), and
        all_compliant boolean flag.
    """
    if not recipe_names:
        raise DomainToolError(
            error_code="EMPTY_RECIPE_LIST",
            message="No recipe names were provided for dietary validation.",
            recovery_instructions=(
                "Pass at least one recipe name from generate_weekly_meal_plan and retry "
                "validate_dietary_constraints."
            ),
        )

    forbidden = {a.strip().lower() for a in (excluded_allergens or []) if a.strip()}
    required_tags = {DietaryTag(t.strip().lower()).value for t in (dietary_preferences or [])}
    recipe_lookup = {r["recipe_name"].lower(): r for r in SYNTHETIC_RECIPES}

    compliant: list[str] = []
    violations: list[dict[str, Any]] = []

    for name in recipe_names:
        recipe = recipe_lookup.get(name.strip().lower())
        if not recipe:
            violations.append(
                {
                    "recipe_name": name,
                    "reason": "Recipe not found in verified synthetic nutrition catalog.",
                }
            )
            continue

        matched_allergens = sorted(forbidden.intersection(recipe["allergens"]))
        missing_tags = sorted(required_tags.difference(recipe["dietary_tags"]))
        if matched_allergens or missing_tags:
            violations.append(
                {
                    "recipe_name": recipe["recipe_name"],
                    "matched_allergens": matched_allergens,
                    "missing_dietary_tags": missing_tags,
                }
            )
        else:
            compliant.append(recipe["recipe_name"])

    return {
        "status": "ok",
        "all_compliant": len(violations) == 0,
        "compliant_recipes": compliant,
        "violations": violations,
    }


@guided_tool_error_handler
def generate_weekly_meal_plan(
    days: int = 3,
    servings_per_meal: int = 2,
    dietary_preferences: list[str] | None = None,
    excluded_allergens: list[str] | None = None,
    max_budget_usd: float = 120.0,
    household_id: str = "demo-household",
) -> dict[str, Any]:
    """Generate a pantry-first, allergen-safe meal plan for 1 to 7 days.

    Prioritizes ingredients already present in the household pantry (especially
    items expiring soon) while respecting all dietary tags, allergen exclusions,
    and the specified grocery budget.

    Args:
        days: Number of days to plan between 1 and 7 (default: 3).
        servings_per_meal: Servings per meal between 1 and 10 (default: 2).
        dietary_preferences: Optional list of dietary tags (e.g., ["vegetarian", "nut_free"]).
        excluded_allergens: Optional list of forbidden allergens (e.g., ["peanuts", "shellfish"]).
        max_budget_usd: Maximum grocery budget in USD (default: 120.0).
        household_id: Synthetic household identifier (default: "demo-household").

    Returns:
        A validated WeeklyMealPlanOutput dictionary containing scheduled meals,
        pantry items used, missing ingredients, and estimated total cost.
    """
    parsed_tags = [DietaryTag(t.strip().lower()) for t in (dietary_preferences or [])]
    req = MealPlanRequest(
        household_id=household_id,
        days=days,
        servings_per_meal=servings_per_meal,
        dietary_preferences=parsed_tags,
        excluded_allergens=excluded_allergens or [],
        max_budget_usd=max_budget_usd,
    )

    store = get_pantry_store()
    pantry_items = store.list_pantry_items(req.household_id)
    pantry_names = {item["item_name"].lower() for item in pantry_items}
    forbidden = set(req.excluded_allergens)
    required_tags = {tag.value for tag in req.dietary_preferences}

    eligible = [
        r
        for r in SYNTHETIC_RECIPES
        if not forbidden.intersection(r["allergens"])
        and required_tags.issubset(r["dietary_tags"])
    ]
    if not eligible:
        raise DomainToolError(
            error_code="NO_ELIGIBLE_RECIPES",
            message="No synthetic recipes satisfy the combined dietary and allergen constraints.",
            recovery_instructions=(
                "Ask the user to relax one dietary preference or confirm alternative staples, "
                "then retry generate_weekly_meal_plan."
            ),
            details={
                "dietary_preferences": sorted(required_tags),
                "excluded_allergens": sorted(forbidden),
            },
        )

    # Sort eligible recipes to maximize overlap with current pantry inventory.
    eligible.sort(
        key=lambda r: len(pantry_names.intersection(r["ingredients"])),
        reverse=True,
    )

    planned_meals: list[PlannedMeal] = []
    prioritized_pantry: set[str] = set()
    total_cost = 0.0
    meal_slots = ["breakfast", "lunch", "dinner"]

    for day_idx in range(1, req.days + 1):
        for slot in meal_slots:
            slot_candidates = [r for r in eligible if r["meal_type"] == slot] or eligible
            chosen = slot_candidates[(day_idx - 1) % len(slot_candidates)]
            used = sorted(pantry_names.intersection(chosen["ingredients"]))
            missing = sorted(set(chosen["ingredients"]).difference(pantry_names))
            prioritized_pantry.update(used)
            scaled_cost = round(chosen["estimated_cost_usd"] * (req.servings_per_meal / 2.0), 2)
            total_cost = round(total_cost + scaled_cost, 2)
            planned_meals.append(
                PlannedMeal(
                    day=day_idx,
                    meal_type=slot,
                    recipe_name=chosen["recipe_name"],
                    ingredients_used_from_pantry=used,
                    missing_ingredients=missing,
                    estimated_cost_usd=scaled_cost,
                    allergens_present=chosen["allergens"],
                )
            )

    if total_cost > req.max_budget_usd:
        raise DomainToolError(
            error_code="BUDGET_EXCEEDED",
            message=(
                f"Estimated meal plan cost (${total_cost:.2f}) exceeds max_budget_usd "
                f"(${req.max_budget_usd:.2f})."
            ),
            recovery_instructions=(
                "Reduce the number of days or servings_per_meal, or ask the user to confirm "
                "a higher max_budget_usd before retrying generate_weekly_meal_plan."
            ),
            details={"estimated_cost_usd": total_cost, "max_budget_usd": req.max_budget_usd},
        )

    output = WeeklyMealPlanOutput(
        household_id=req.household_id,
        days_planned=req.days,
        meals=planned_meals,
        total_estimated_cost_usd=total_cost,
        pantry_items_prioritized=sorted(prioritized_pantry),
    )
    return output.model_dump()


@guided_tool_error_handler
def generate_grocery_cart(
    needed_ingredients: list[str],
    max_budget_usd: float = 120.0,
    household_id: str = "demo-household",
) -> dict[str, Any]:
    """Draft a categorized synthetic grocery cart for missing meal-plan ingredients.

    Automatically excludes items already stocked in the household pantry and
    groups remaining ingredients by grocery store aisle.

    Args:
        needed_ingredients: List of missing ingredient names (1 to 50 items).
        max_budget_usd: Maximum allowed cart total in USD (default: 120.0).
        household_id: Synthetic household identifier (default: "demo-household").

    Returns:
        A dictionary containing cart_id, categorized items, estimated_total_usd,
        and within_budget boolean.
    """
    req = GenerateGroceryCartInput(
        household_id=household_id,
        needed_ingredients=needed_ingredients,
        max_budget_usd=max_budget_usd,
    )
    store = get_pantry_store()
    pantry_names = {item["item_name"].lower() for item in store.list_pantry_items(req.household_id)}

    cart_items: list[GroceryCartItem] = []
    seen: set[str] = set()
    total = 0.0

    for raw_name in req.needed_ingredients:
        normalized = raw_name.strip().lower()
        if not normalized or normalized in seen or normalized in pantry_names:
            continue
        seen.add(normalized)
        aisle, price, unit = SYNTHETIC_AISLE_PRICING.get(normalized, ("General", 3.99, "unit"))
        cart_items.append(
            GroceryCartItem(
                item_name=normalized,
                aisle=aisle,
                quantity=1.0,
                unit=unit,
                estimated_price_usd=price,
            )
        )
        total = round(total + price, 2)

    cart_id = f"cart-{uuid4().hex[:8]}"
    return {
        "status": "ok",
        "cart_id": cart_id,
        "household_id": req.household_id,
        "item_count": len(cart_items),
        "items": [item.model_dump() for item in cart_items],
        "estimated_total_usd": total,
        "within_budget": total <= req.max_budget_usd,
    }


@guided_tool_error_handler
def submit_grocery_order_for_approval(
    cart_id: str,
    total_usd: float,
    household_id: str = "demo-household",
    human_approved: bool = False,
) -> dict[str, Any]:
    """Submit a synthetic grocery order ONLY after explicit human confirmation.

    This high-stakes financial action is protected by the HumanApprovalPlugin
    and an internal confirmation guard. It never places a real order.

    Args:
        cart_id: Cart identifier returned by generate_grocery_cart.
        total_usd: Estimated cart total in USD (must be > 0 and <= 1000).
        household_id: Synthetic household identifier (default: "demo-household").
        human_approved: Explicit human sign-off flag; must be True to finalize.

    Returns:
        A dictionary with order confirmation details when human_approved is True,
        or status="pending_human_approval" requesting explicit user sign-off.
    """
    req = GroceryOrderSubmissionInput(
        household_id=household_id,
        cart_id=cart_id,
        total_usd=total_usd,
        human_approved=human_approved,
    )
    if not req.human_approved:
        return {
            "status": "pending_human_approval",
            "action": "submit_grocery_order_for_approval",
            "cart_id": req.cart_id,
            "total_usd": req.total_usd,
            "message": (
                f"Order {req.cart_id} (${req.total_usd:.2f}) is paused pending explicit human "
                "approval. Show the cart summary and total to the user and ask for confirmation."
            ),
        }

    return {
        "status": "confirmed_synthetic_order",
        "order_id": f"ord-{uuid4().hex[:8]}",
        "cart_id": req.cart_id,
        "household_id": req.household_id,
        "total_usd": req.total_usd,
        "note": "Synthetic demo order recorded. No external payment or delivery was triggered.",
    }
