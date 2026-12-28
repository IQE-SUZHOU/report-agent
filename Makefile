SHELL := /bin/bash
PYTHON := .venv/bin/python
REPORT_AGENT := $(PYTHON) -m report_agent
TICKET_ADAPTER := .venv/bin/ticket-adapter

.PHONY: bootstrap test demo serve clean

bootstrap:
	bash scripts/bootstrap.sh

test:
	$(PYTHON) -m pytest

demo:
	bash scripts/demo.sh

serve:
	$(REPORT_AGENT) serve --host 127.0.0.1 --port 8000

clean:
	rm -rf data .pytest_cache
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
