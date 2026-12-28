SHELL := /bin/bash

.DEFAULT_GOAL := help
.PHONY: help bootstrap lock test demo serve package tools ticket-adapter clean

help:
	@echo "make bootstrap       Sync each component's own uv env (harness + ticket-adapter)"
	@echo "make test            Run all component test suites (offline)"
	@echo "make demo            Offline mock demo: filing / dedupe / review (harness)"
	@echo "make serve           Start harness HTTP API (http://127.0.0.1:8000)"
	@echo "make ticket-adapter  Build the standalone CLI and bundled skills"
	@echo "make tools           Build all registered tools"
	@echo "make package         Build the ticket-adapter wheel and sdist into dist/"
	@echo "make lock            Refresh each component's uv.lock"
	@echo "make clean           Remove root data/, caches and component build outputs"

bootstrap:
	$(MAKE) -C harness/langchain bootstrap
	$(MAKE) -C tools/ticket-adapter bootstrap

lock:
	$(MAKE) -C harness/langchain lock
	$(MAKE) -C tools/ticket-adapter lock

test:
	$(MAKE) -C harness/langchain test
	$(MAKE) -C tools/ticket-adapter test

demo:
	bash scripts/demo.sh

serve:
	$(MAKE) -C harness/langchain serve

package:
	$(MAKE) -C tools/ticket-adapter package

tools:
	$(MAKE) -C tools build

ticket-adapter:
	$(MAKE) -C tools ticket-adapter

clean:
	rm -rf data .pytest_cache
	$(MAKE) -C harness/langchain clean
	$(MAKE) -C tools/ticket-adapter clean
	find . -name __pycache__ -not -path './harness/langchain/.venv/*' -not -path './tools/ticket-adapter/.venv/*' -exec rm -rf {} +