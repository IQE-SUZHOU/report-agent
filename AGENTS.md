# AGENTS.md

This repository turns defect reports and summary test reports into Plane defect tickets with a LangChain agent, plus an asynchronous human review queue that never blocks the automated flow.

## Layout & boundaries

- `harness/langchain/`: LangChain Report Agent (Python package `report_agent`, CLI `report-agent` + FastAPI)
- `tools/ticket-adapter/`: platform-neutral ticket adapter (Python package `ticket_adapter`, CLI `ticket-adapter`; Plane backend today, Jira / Azure DevOps planned), depended on by the harness
- `skills/`: business skill docs (failure-analysis / regression-analysis / report-generation)
- `tools/ticket-adapter/skills/`: tool usage skill (ticket-management)
- `invoker/`: Jenkins fetching & scheduling service (placeholder, not implemented yet)
- `harness/plugins/`: custom plugins (placeholder)
- `infra/`, `scripts/`, `docs/`, `examples/`

## Development commands

- `make bootstrap`: `uv sync` — create `.venv` and install both workspace packages plus the dev group from `uv.lock`
- `make lock`: refresh `uv.lock` after changing dependencies (`uv lock`)
- `make test`: run all pytest suites (offline, no intranet access)
- `make demo`: offline mock demo (rule-based mock LLM + file-backed mock Plane)
- `make serve`: start the HTTP API (127.0.0.1:8000)
- `make package`: build the ticket-adapter wheel + sdist into `dist/` (`uv build`)
- `.venv/bin/report-agent ...` / `.venv/bin/ticket-adapter ...`: component CLIs

## Conventions

- Offline by default: `LLM_MODE=mock` + `PLANE_BACKEND=mock` runs the entire flow; tests and CI must never call intranet or external services
- Configuration: root `.env` (gitignored); template in `harness/langchain/configs/.env.example`; never commit secrets or print them in tests/logs
- Business rules live in `skills/**/SKILL.md`; update the matching SKILL doc when behavior changes
- Dedupe/idempotency relies on `<!-- report-agent:fp=... -->` markers in ticket descriptions and `<!-- report-agent-comment:... -->` in comments; do not remove them
- Review is an async side path: filing must never wait for review; review actions only touch already-created tickets
- Dependencies: edit `pyproject.toml`, run `make lock`, commit `uv.lock`; `make bootstrap` reconciles `.venv` (source edits are live via editable installs)
- Dependency direction: `harness/langchain` -> `tools/ticket-adapter`; never the reverse
- All repository content (code, comments, docs, prompts, fixtures) must be written in English
