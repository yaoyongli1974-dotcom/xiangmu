PY := .venv/bin/python
PIP := uv pip
ADMIN_DB ?= postgresql+psycopg://postgres:xmdevpw@localhost:55432/xiangmu

.PHONY: install migrate seed run test lint

install:
	uv venv --python 3.13 .venv
	$(PIP) install --python $(PY) -e '.[dev]'

migrate:
	MIGRATION_DATABASE_URL=$(ADMIN_DB) $(PY) -m alembic upgrade head

seed:
	MIGRATION_DATABASE_URL=$(ADMIN_DB) $(PY) -m app.db.seed

run:
	DATABASE_URL=$${DATABASE_URL:-postgresql+psycopg://app_runtime:app_runtime_pw@localhost:55432/xiangmu} \
	$(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check app tests
