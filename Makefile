# =============================================================================
# TrustGrid — Development Makefile
# Uses the project's .venv Python — no Docker required.
# Works with: Git Bash / WSL on Windows, macOS, Linux
#
# Quick start:
#   make setup      # create .venv, install deps, seed DB (run once)
#   make start      # launch app server on :8000
#   make test       # run all tests
#   make demo       # end-to-end violation demo
# =============================================================================

# ── Detect OS ─────────────────────────────────────────────────────────────────
ifeq ($(OS),Windows_NT)
  PY    := .venv/Scripts/python.exe
  PIP   := .venv/Scripts/pip.exe
  RM    := del /Q
  MKDIR := mkdir
else
  PY    := .venv/bin/python
  PIP   := .venv/bin/pip
  RM    := rm -f
  MKDIR := mkdir -p
endif

APP_URL  := http://localhost:8000
DATA_DIR := data

# ── Colours ───────────────────────────────────────────────────────────────────
RESET  := \033[0m
BOLD   := \033[1m
GREEN  := \033[32m
YELLOW := \033[33m
CYAN   := \033[36m
RED    := \033[31m

.PHONY: help setup venv install start test test-file test-filter test-cov \
        test-local demo demo-reseed demo-table seed reseed lint fmt clean

# ── Default ───────────────────────────────────────────────────────────────────
help:
	@printf "\n$(BOLD)TrustGrid — available make targets$(RESET)\n\n"
	@printf "$(CYAN)First time$(RESET)\n"
	@printf "  $(BOLD)make setup$(RESET)            Create .venv, install deps, seed DB\n"
	@printf "\n$(CYAN)App$(RESET)\n"
	@printf "  $(BOLD)make start$(RESET)            Launch app server on $(APP_URL)\n"
	@printf "  $(BOLD)make seed$(RESET)             Seed demo tables (idempotent)\n"
	@printf "  $(BOLD)make reseed$(RESET)           Force-reseed (clears + repopulates)\n"
	@printf "\n$(CYAN)Tests$(RESET)\n"
	@printf "  $(BOLD)make test$(RESET)             Run all tests (in-memory DuckDB)\n"
	@printf "  $(BOLD)make test-file F=<path>$(RESET)   e.g. F=tests/test_execution.py\n"
	@printf "  $(BOLD)make test-filter K=<expr>$(RESET)  e.g. K=orders\n"
	@printf "  $(BOLD)make test-cov$(RESET)         Tests + HTML coverage report\n"
	@printf "\n$(CYAN)Demo$(RESET)\n"
	@printf "  $(BOLD)make demo$(RESET)             End-to-end rule check demo\n"
	@printf "  $(BOLD)make demo-reseed$(RESET)      Force reseed then run demo\n"
	@printf "  $(BOLD)make demo-table T=<fqn>$(RESET)   e.g. T=demo_catalog.sales.orders\n"
	@printf "\n$(CYAN)Code quality$(RESET)\n"
	@printf "  $(BOLD)make lint$(RESET)             ruff check\n"
	@printf "  $(BOLD)make fmt$(RESET)              ruff format (auto-fix)\n"
	@printf "  $(BOLD)make clean$(RESET)            Remove .venv, data/, caches\n"
	@printf "\n"

# ── First-time setup ──────────────────────────────────────────────────────────
setup:
	@printf "$(CYAN)▶$(RESET) Running setup…\n"
	python scripts/setup_local.py
	@printf "\n$(GREEN)✓ Setup complete.$(RESET) Run $(BOLD)make start$(RESET) or press F5 in VS Code.\n"

venv:
	python -m venv .venv
	@printf "$(GREEN)✓$(RESET) Virtual environment created at .venv\n"

install: venv
	$(PIP) install -r requirements.txt
	$(PIP) install pytest pytest-cov pytest-mock duckdb ruff
	@printf "$(GREEN)✓$(RESET) Dependencies installed\n"

# ── App ───────────────────────────────────────────────────────────────────────
start:
	@printf "$(CYAN)▶$(RESET) Starting TrustGrid at $(APP_URL) …\n"
	@printf "  $(YELLOW)Press Ctrl+C to stop.$(RESET)\n"
	TG_LOCAL_MODE=true \
	TG_DUCK_PATH=$(DATA_DIR)/trustgrid.db \
	TG_SEED_ON_START=true \
	TG_DEBUG=true \
	PORT=8000 \
	$(PY) app.py

# ── Testing ───────────────────────────────────────────────────────────────────
test:
	@printf "$(CYAN)▶$(RESET) Running test suite…\n"
	TG_LOCAL_MODE=true TG_DUCK_PATH=:memory: TG_SEED_ON_START=false \
	$(PY) -m pytest tests/ --tb=short --color=yes -v
	@printf "$(GREEN)✓$(RESET) Done.\n"

test-file:
	@if [ -z "$(F)" ]; then printf "$(RED)Set F= to a test file, e.g. make test-file F=tests/test_execution.py$(RESET)\n"; exit 1; fi
	TG_LOCAL_MODE=true TG_DUCK_PATH=:memory: TG_SEED_ON_START=false \
	$(PY) -m pytest $(F) --tb=short --color=yes -v

test-filter:
	@if [ -z "$(K)" ]; then printf "$(RED)Set K= to a keyword, e.g. make test-filter K=orders$(RESET)\n"; exit 1; fi
	TG_LOCAL_MODE=true TG_DUCK_PATH=:memory: TG_SEED_ON_START=false \
	$(PY) -m pytest tests/ -k "$(K)" --tb=short --color=yes -v

test-cov:
	@printf "$(CYAN)▶$(RESET) Running tests with coverage…\n"
	TG_LOCAL_MODE=true TG_DUCK_PATH=:memory: TG_SEED_ON_START=false \
	$(PY) -m pytest tests/ --cov=trustgrid --cov-report=html --cov-report=term-missing --tb=short
	@printf "$(GREEN)✓$(RESET) HTML report: $(BOLD)htmlcov/index.html$(RESET)\n"

# ── Demo ──────────────────────────────────────────────────────────────────────
demo:
	@printf "$(CYAN)▶$(RESET) Running end-to-end demo…\n"
	TG_LOCAL_MODE=true TG_DUCK_PATH=$(DATA_DIR)/trustgrid_demo.db TG_SEED_ON_START=false \
	$(PY) scripts/run_local_checks.py

demo-reseed:
	TG_LOCAL_MODE=true TG_DUCK_PATH=$(DATA_DIR)/trustgrid_demo.db TG_SEED_ON_START=false \
	$(PY) scripts/run_local_checks.py --reseed

demo-table:
	@if [ -z "$(T)" ]; then printf "$(RED)Set T= to a table FQN$(RESET)\n"; exit 1; fi
	TG_LOCAL_MODE=true TG_DUCK_PATH=$(DATA_DIR)/trustgrid_demo.db TG_SEED_ON_START=false \
	$(PY) scripts/run_local_checks.py --table "$(T)"

# ── Database ──────────────────────────────────────────────────────────────────
seed:
	TG_LOCAL_MODE=true TG_DUCK_PATH=$(DATA_DIR)/trustgrid.db \
	$(PY) -c "from trustgrid.local.seed_data import maybe_seed; maybe_seed()"

reseed:
	TG_LOCAL_MODE=true TG_DUCK_PATH=$(DATA_DIR)/trustgrid.db \
	$(PY) -c "from trustgrid.local.seed_data import maybe_seed; maybe_seed(force=True)"

# ── Code quality ──────────────────────────────────────────────────────────────
lint:
	$(PY) -m ruff check trustgrid/ tests/ scripts/

fmt:
	$(PY) -m ruff check --fix trustgrid/ tests/ scripts/
	$(PY) -m ruff format trustgrid/ tests/ scripts/

# ── Clean ─────────────────────────────────────────────────────────────────────
clean:
	@printf "$(YELLOW)⚠$(RESET)  Removing .venv, data/, and caches…\n"
	rm -rf .venv data/ htmlcov/ .pytest_cache/ .ruff_cache/ .mypy_cache/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@printf "$(GREEN)✓$(RESET) Clean done. Run $(BOLD)make setup$(RESET) to rebuild.\n"
