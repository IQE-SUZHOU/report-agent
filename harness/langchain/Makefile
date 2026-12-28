RUN := uv run --locked

.PHONY: bootstrap sync lock test serve clean

bootstrap: sync

sync:
	uv sync

lock:
	uv lock

test:
	$(RUN) python -m pytest tests

serve:
	$(RUN) python -m report_agent serve --host 127.0.0.1 --port 8000

clean:
	rm -rf .pytest_cache
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +