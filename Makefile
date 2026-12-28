SHELL := /bin/bash
PYTHON := .venv/bin/python
REPORT_AGENT := $(PYTHON) -m report_agent
TICKET_ADAPTER := .venv/bin/ticket-adapter

.PHONY: bootstrap lock test demo serve package clean

bootstrap:
	bash scripts/bootstrap.sh

lock:
	uv lock

test:
	$(PYTHON) -m pytest

demo:
	bash scripts/demo.sh

serve:
	$(REPORT_AGENT) serve --host 127.0.0.1 --port 8000

package:
	uv build --package ticket-adapter --out-dir dist

clean:
	rm -rf data .pytest_cache
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +

.DEFAULT_GOAL := help
.PHONY: help tools ticket-adapter

help:
	@echo "make ticket-adapter  Build the standalone CLI and bundled skills"
	@echo "make tools           Build all registered tools"
	@echo "make package         Build the ticket-adapter wheel and sdist"
	@echo "Development targets: bootstrap lock test demo serve clean"

tools:
	$(MAKE) -C tools build

ticket-adapter:
	$(MAKE) -C tools ticket-adapter
