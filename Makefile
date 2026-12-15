SHELL := /bin/bash
PYTHON := .venv/bin/python
NODE_BIN := $(shell ls -d $(HOME)/.nvm/versions/node/v22*/bin 2>/dev/null | tail -n 1)
export PATH := $(if $(NODE_BIN),$(NODE_BIN):,)$(PATH)

PORT ?= 8765
HOST ?= 127.0.0.1

.PHONY: help mc mc-dev mc-build mc-check lint brief test tui mockups

help:
	@echo "OOPS Mission Control V5 — Common Commands"
	@echo "  make mc         Launch Mission Control V5 (http://$(HOST):$(PORT))"
	@echo "  make mc-dev     Run FastAPI (--reload) + SvelteKit Vite dev server"
	@echo "  make mc-build   Type-check & build SvelteKit static bundle (mc/web/build)"
	@echo "  make mc-check   Run lint, svelte-check, and backend/studio self-tests"
	@echo "  make lint       Run OOPS FSW/mission AST linter (tools/lint.py)"
	@echo "  make brief      Emit deterministic FSW + career session brief"
	@echo "  make tui        Launch legacy Textual TUI (mc.py)"
	@echo "  make mockups    Serve V5 clickable mockups on http://127.0.0.1:8766"

mc:
	PYTHONPATH=mc $(PYTHON) -m server --host $(HOST) --port $(PORT)

mc-dev:
	@trap 'kill 0' INT TERM EXIT; \
	PYTHONPATH=mc $(PYTHON) -m uvicorn server.app:app --host $(HOST) --port $(PORT) --reload & \
	npm --prefix mc/web run dev & \
	wait

mc-build:
	npm --prefix mc/web run check
	npm --prefix mc/web run build

lint:
	$(PYTHON) tools/lint.py

brief:
	$(PYTHON) tools/session_brief.py

mc-check: lint
	npm --prefix mc/web run check
	PYTHONPATH=mc $(PYTHON) mc/server/smoke_test.py
	$(PYTHON) tools/studio_server.py --self-test

tui:
	$(PYTHON) tools/archive/mc_tui.py

mockups:
	python3 -m http.server 8766 --directory docs/mockups/v5 --bind 127.0.0.1
