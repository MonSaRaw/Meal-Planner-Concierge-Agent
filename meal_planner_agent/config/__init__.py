"""Configuration and secure secret management for the Meal Planner Concierge Agent."""

from meal_planner_agent.config.secrets import SecretProvider, get_secret_provider

__all__ = ["SecretProvider", "get_secret_provider"]
