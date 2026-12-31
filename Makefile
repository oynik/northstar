# Northstar (Spend It Right) — Build & check commands
# On Windows without `make`, use the PowerShell equivalents documented in README.md.

VENV := .venv
PYTHON := $(shell if [ -x "$(VENV)/bin/python" ]; then echo "$(VENV)/bin/python"; elif [ -x "$(VENV)/Scripts/python.exe" ]; then echo "$(VENV)/Scripts/python.exe"; else echo "python3"; fi)
PIP := $(PYTHON) -m pip

.PHONY: setup check lint test web-check api web evaluate

setup:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements-api.txt -r requirements-dev.txt
	cd web && npm ci

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

test:
	$(PYTHON) -m pytest -q

web-check:
	cd web && npm run build

check: lint test web-check

api:
	$(PYTHON) -m uvicorn api.main:app --reload --port 8000

web:
	cd web && npm run dev

evaluate:
	@echo "Evaluation pipeline is implemented in Phase 4 (pipeline/train.py)."
	@exit 1
