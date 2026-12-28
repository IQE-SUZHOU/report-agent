# report-agent

A LangChain agent that turns **single defect reports** and **summary test reports** into **defect tickets**, with an asynchronous, non-blocking human review queue for the pilot phase. Tickets are filed through a platform-neutral adapter (Plane backend today; Jira / Azure DevOps planned). Works fully offline by default (rule-based mock LLM + file-backed mock Plane).

## Project structure

```text
report-agent/
├── harness/                        # Agent Harness
│   ├── langchain/                  # LangChain-based Report Agent (in-house harness)
│   │   ├── configs/.env.example    # LLM_* / TICKET_* / PLANE_* configuration template
│   │   ├── src/report_agent/       # agent / llm / ingest / dedupe / reviews / api / cli
│   │   ├── tests/
│   │   └── pyproject.toml
│   └── plugins/                    # Custom plugins (placeholder)
│
├── invoker/                        # Agent Invoker Service (Jenkins fetching & scheduling, placeholder)
│   ├── src/
│   ├── configs/
│   └── tests/
│
├── tools/                          # Agent Tools
│   └── ticket-adapter/             # Platform-neutral ticket adapter (standalone package + CLI)
│       ├── src/ticket_adapter/
│       ├── skills/ticket-management/SKILL.md
│       ├── tests/
│       └── pyproject.toml
│
├── skills/                         # Report Agent business skills
│   ├── failure-analysis/SKILL.md
│   ├── regression-analysis/SKILL.md
│   └── report-generation/SKILL.md
│
├── infra/                          # Infrastructure & Deployment
│   ├── docker/Dockerfile
│   ├── configs/
│   └── deploy/
│
├── scripts/                        # Development & Maintenance
│   ├── bootstrap.sh
│   └── demo.sh
├── docs/                           # Documentation
├── examples/                       # Sample reports and AI benchmark data
├── AGENTS.md
├── Makefile
├── pyproject.toml                  # uv workspace root
├── uv.lock                         # committed lockfile for reproducible installs
└── README.md
```

## Components

| Component | Responsibility |
|---|---|
| `harness/langchain` | Input detection -> LangChain extraction -> normalization & fingerprinting -> dedupe -> create/comment tickets via ticket-adapter -> enqueue async review; exposes CLI (`report-agent`) and FastAPI |
| `tools/ticket-adapter` | Platform-neutral ticket operations behind a `TicketBackend` interface: projects, tickets (search / create / update / comment), labels, states. Plane backend today (mock / http REST v1); Jira / Azure DevOps planned. Standalone CLI (`ticket-adapter`), depended on by the harness |
| `skills/` | Business skill docs: failure analysis, regression analysis & root-cause hints, ticket/comment output conventions |
| `tools/ticket-adapter/skills/` | Tool usage skill: ticket-management CLI reference |
| `invoker/` | Placeholder: future service for Jenkins fetching & scheduling the harness |
| `infra/` | Dockerfile and deployment/configuration notes |

## Quick start

```bash
make bootstrap     # uv sync: create .venv from uv.lock (both packages + pytest)
make lock          # refresh uv.lock after dependency changes
make test          # run all tests (offline, no intranet access)
make demo          # offline mock demo: filing / dedupe / review
make serve         # start HTTP API (http://127.0.0.1:8000, OpenAPI at /docs)
make package       # build ticket-adapter wheel + sdist into dist/ (uv build)
```

Defaults: `LLM_MODE=mock` (offline rule-based extraction) and `PLANE_BACKEND=mock` (`data/plane_mock.json`). To connect a real model or Plane instance, copy [`harness/langchain/configs/.env.example`](harness/langchain/configs/.env.example) to `.env` at the repo root and fill it in.

```bash
# Common CLI commands
.venv/bin/report-agent run examples/summary_report.md     # summary report -> one ticket per defect
.venv/bin/report-agent reviews --status pending           # pending review queue
.venv/bin/report-agent approve <review_id> --reviewer alice --note "ok"
.venv/bin/ticket-adapter tickets list                     # list tickets (mock or real Plane)
```

## Ticket adapter interface

`ticket-adapter` exposes a platform-neutral contract so agents are not bound to a specific ticket platform:

- Resources: `projects`, `tickets`, `labels`, `states`, `comments`; labels and states are addressed by **name** (portable to platforms where labels are plain strings, e.g. Jira / Azure DevOps)
- Canonical priorities (`urgent|high|medium|low|none`) and state groups (`backlog|unstarted|started|completed|cancelled`); each backend maps native workflow states onto these groups
- Backend selection via `TICKET_PLATFORM` (currently `plane`); new platforms implement the `TicketBackend` protocol and register in `ticket_adapter/backend.py`
- Every command supports `--json` for agent consumption; Markdown input (`--description-file`, `--body`) is rendered to HTML at the CLI boundary

See [`tools/ticket-adapter/skills/ticket-management/SKILL.md`](tools/ticket-adapter/skills/ticket-management/SKILL.md) for the full CLI reference and [`docs/ticket-management-best-practices.md`](docs/ticket-management-best-practices.md) for the filing workflow.

## Documentation

- [tools/ticket-adapter/README.md](tools/ticket-adapter/README.md): ticket-adapter design, configuration, CLI / Python API, and how to add a backend
- [docs/architecture.md](docs/architecture.md): architecture, dedupe/idempotency rules, manual review, HTTP API, configuration, scope
- [docs/input-formats.md](docs/input-formats.md): structured JSON / legacy contract / free-form text input formats
- [docs/benchmark-regression-analysis.md](docs/benchmark-regression-analysis.md): AI benchmark performance regression analysis example (1019 vs 1021)
- [AGENTS.md](AGENTS.md): repository conventions and development commands
