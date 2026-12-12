"""ADK entrypoint exposing root_agent and app for adk web, adk run, and adk eval."""

from meal_planner_agent.agents.coordinator import build_meal_planner_agents

root_agent, app = build_meal_planner_agents()

__all__ = ["app", "root_agent"]
