# Makefile — Agentic RAG Studio (Enterprise Edition)
#
# NOTE: Docker targets were NOT run in the build environment (Docker is not
# installed there). `make up` / `make build` are expected to work on a machine
# with Docker Compose; verify on first use.

COMPOSE ?= docker compose
BACKEND_DIR := platform/backend
FRONTEND_DIR := platform/frontend

.PHONY: up down build logs backend-test frontend-check migrate lint clean help

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

up: ## Start the full stack (postgres, redis, backend, worker, frontend)
	$(COMPOSE) up --build -d

down: ## Stop the stack (keeps volumes)
	$(COMPOSE) down

build: ## Build backend + frontend images without starting
	$(COMPOSE) build

logs: ## Tail logs for all services
	$(COMPOSE) logs -f

backend-test: ## Run the backend pytest suite
	cd $(BACKEND_DIR) && python -m pytest -q

frontend-check: ## Typecheck + lint the frontend
	cd $(FRONTEND_DIR) && npm run typecheck && npm run lint

migrate: ## Apply Alembic migrations (backend container must be up, or DATABASE_URL set)
	$(COMPOSE) exec backend alembic upgrade head

migrate-new: ## Create a new Alembic revision — usage: make migrate-new MSG="add foo"
	cd $(BACKEND_DIR) && alembic revision --autogenerate -m "$(MSG)"

lint: ## Lint backend (ruff) — fails gracefully if ruff is not installed
	cd $(BACKEND_DIR) && (ruff check . && ruff format --check .) || echo "ruff not installed or lint failed — see output above"

clean: ## Stop the stack and remove containers, networks and volumes (DATA LOSS: pgdata/uploads)
	$(COMPOSE) down -v
	rm -rf $(BACKEND_DIR)/.pytest_cache $(BACKEND_DIR)/__pycache__
