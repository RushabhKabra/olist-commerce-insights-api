.PHONY: install seed demo run test lint format typecheck check train fetch-data

PYTHON ?= python3
VENV ?= .venv
PY := $(VENV)/bin/python

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e ".[dev]"

install: $(PY)

seed: $(PY)
	$(PY) -m app.etl load --data-dir data/sample

demo: seed
	$(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8000

run: demo

test: $(PY)
	$(PY) -m pytest

lint: $(PY)
	$(PY) -m ruff check app tests scripts
	$(PY) -m ruff format --check app tests scripts

format: $(PY)
	$(PY) -m ruff format app tests scripts
	$(PY) -m ruff check --fix app tests scripts

typecheck: $(PY)
	$(PY) -m mypy app scripts

check: lint typecheck test

train: $(PY)
	$(PY) scripts/train_model.py --data-dir $${DATA_DIR:-data/raw}

fetch-data:
	bash scripts/download_data.sh
