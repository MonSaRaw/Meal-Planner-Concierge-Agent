.PHONY: install lint test eval web deploy-agent-engine tf-plan

install:
	uv sync --extra dev

lint:
	uv run ruff check .

test:
	uv run pytest -v

eval:
	uv run pytest tests/eval_suite/ -v

web:
	uv run adk web .

deploy-agent-engine:
	uv run adk deploy agent_engine \
		--project=$${GOOGLE_CLOUD_PROJECT} \
		--region=$${GOOGLE_CLOUD_LOCATION:-us-central1} \
		meal_planner_agent

tf-plan:
	cd terraform && terraform init && terraform plan
