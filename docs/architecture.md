# Architecture & Design

## Requirement mapping

| Requirement | Implementation |
|---|---|
| File Plane defect tickets directly (no tracking dashboard) | Creates Plane Bug tickets (title / HTML description / priority / labels / state) via `tools/ticket-adapter`; supports `mock` (file-backed fake) and `http` (Plane REST API v1) |
| Support both single defect reports and summary test reports | Auto-detects structured JSON (`defect` / `defects`), legacy `report-agent-input/1.0` contracts, and free-form Markdown / plain text; free-form text is split into defects by the LangChain extraction chain |
| Summary reports: one ticket per defect + dedupe | Each defect is filed independently; existing tickets are matched by fingerprint marker + title similarity + component/platform consistency; duplicates only get a comment, no new ticket; rerunning the same report is idempotent |
| Pilot-phase human review that never blocks automation | New tickets get a `needs-review` label and are queued in the local review queue (SQLite); reviewers can asynchronously `edit` / `approve` / `reject` while the main flow never waits |

## Components & data flow

```
Input (JSON / Markdown / plain text / legacy contract JSON)
   |  harness/langchain: ingest.py        auto-detect structured input (native / legacy)
   v
LangChain extraction chain llm.py        ChatPromptTemplate | structured_llm (with_structured_output)
   |                                      - real model: ChatOpenAI (OpenAI-compatible)
   |                                      - offline: RunnableLambda rule-based extraction (mock_llm.py)
   v
Normalization defects.py / dedupe.py     priority mapping, label cleanup, fingerprint (title+component+platform)
   v
LangChain tool layer tools.py (@tool)
   search_existing_tickets / create_defect_ticket / comment_on_ticket / update_defect_ticket
   v
tools/ticket-adapter (TicketBackend)     Plane backend: mock (data/plane_mock.json) | http (Plane REST API v1)
   v
SQLite store.py                          runs, ticket links, review queue
```

Design trade-off: the LLM handles understanding (extracting defects, splitting summary reports, mapping priorities), while **all write operations go through deterministic tools and rules** (dedupe, idempotency, filing, labeling). Repeated runs never produce dirty data and the model never makes side-effect decisions on its own.

### Package boundaries

- `harness/langchain` (package `report_agent`, entry point `report-agent`): agent pipeline, LangChain extraction, dedupe policy, review service, FastAPI, SQLite storage
- `tools/ticket-adapter` (package `ticket_adapter`, entry point `ticket-adapter`): platform-neutral ticket library + CLI (`projects` / `tickets` / `labels` / `states`), no LangChain dependency. A `TicketBackend` protocol plus a `TICKET_PLATFORM` registry decouple the contract from the platform; Plane (mock / http) is the implemented backend today, Jira / Azure DevOps are planned. Labels and states are addressed by name so the contract stays portable
- Dependency direction: `harness/langchain` -> `tools/ticket-adapter`; no reverse dependency

## Dedupe & idempotency rules

Every defect has a deterministic fingerprint: `sha256(normalized title | component | platform)[:12]`, embedded as an HTML comment in the ticket description (`<!-- report-agent:fp=...;report_id=... -->`). Matching order:

1. Local fingerprint index (SQLite `ticket_links`) finds a previously filed ticket -> candidate
2. Ticket title search finds similar tickets -> candidates
3. A candidate counts as a duplicate when either:
   - the `fp` in its description equals the current defect fingerprint, or
   - title similarity (word / CJK bigram Jaccard) >= `DEDUPE_SIMILARITY_THRESHOLD` (default 0.82) **and** component/platform do not conflict

When a duplicate is found:

| Case | Action |
|---|---|
| The ticket was created by this very report (`report_id` matches) | `already_recorded`: do nothing (rerun idempotency) |
| This report already commented on that ticket | `already_recorded`: do not comment again |
| Another report reported the same defect | `duplicate_commented`: append a recurrence comment (with `report_id` marker), no new ticket |

Otherwise a new ticket is created -> `created` -> a review record is generated. A single failing defect (e.g. Plane error) is marked `failed` without affecting the other defects.

## Human review (async, non-blocking)

New tickets automatically carry `report-agent` + `needs-review` labels and a `pending` review record (`review_id` appears in the run outcome). The automated flow ends there and never waits for a person.

- `approve`: remove `needs-review`, add `reviewed`, append an audit comment (optional edits applied first)
- `edit`: update title / description / priority (stays pending), append a "Human review updated" comment
- `reject`: move the ticket to `Cancelled`, remove `needs-review`, add `review-rejected`, append a comment

Review actions only touch **already-created** tickets. Review state and audit info live in SQLite (`reviews` table) and are mirrored as Plane comments.

## HTTP API

```bash
report-agent serve --host 127.0.0.1 --port 8000
# OpenAPI: http://127.0.0.1:8000/docs
```

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Health check (returns current llm / plane modes) |
| POST | `/api/reports` | Process a report, body: `{"text": "..."}` or `{"report": {...}}` (exactly one) |
| GET | `/api/runs` | Run history (`?limit=`) |
| GET | `/api/runs/{run_id}` | Single run result |
| GET | `/api/reviews` | Review queue (`?status=pending\|approved\|rejected`) |
| GET | `/api/reviews/{review_id}` | Single review record |
| POST | `/api/reviews/{review_id}/edit` | Correct ticket: `{"title"?, "description"?, "priority"?}` |
| POST | `/api/reviews/{review_id}/approve` | Approve: `{"reviewer"?, "note"?, "edits"?}` |
| POST | `/api/reviews/{review_id}/reject` | Reject (closes ticket): `{"reviewer"?, "note"?}` |
| GET | `/api/plane/issues` | List Plane tickets (inspection / acceptance, not a dashboard) |

Error codes: invalid input 422; review not found 404; review already decided 409; Plane call failure 502.

## CLI

```bash
# harness (report-agent)
report-agent run <file|-> [--json]     # process a report file, literal text, or stdin
report-agent runs / show <run_id>      # run history / detail
report-agent reviews [--status pending]
report-agent edit <review_id> ...      # correct a pending ticket
report-agent approve <review_id> [--reviewer --note --title --priority --description-file]
report-agent reject <review_id> [--reviewer --note]
report-agent issues                    # list Plane tickets
report-agent serve [--host --port]

# ticket-adapter
ticket-adapter projects list
ticket-adapter tickets list|get|search|create|update|comment|comments
ticket-adapter labels list|ensure
ticket-adapter states list|resolve
```

## Configuration

Environment variables or root `.env` (template: `harness/langchain/configs/.env.example`):

- Model: `LLM_MODE` (`auto` / `mock` / `openai`), `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_MODEL`, `LLM_TEMPERATURE`, `LLM_EXTRA_BODY` (JSON passed through, e.g. `{"chat_template_kwargs": {"enable_thinking": false}}` for local Qwen3 reasoning models)
- Ticket adapter: `TICKET_PLATFORM` (`plane` today), `TICKET_API_KEY`, `TICKET_BASE_URL`, `TICKET_DEFAULT_STATE`
- Plane backend: `PLANE_BACKEND` (`mock` / `http`), `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`
- Storage & dedupe: `DB_PATH`, `PLANE_MOCK_STORE`, `AGENT_LABEL`, `REVIEW_PENDING_LABEL`, `REVIEW_APPROVED_LABEL`, `REVIEW_REJECTED_LABEL`, `DEDUPE_SIMILARITY_THRESHOLD`

Real mode uses `ChatPromptTemplate | ChatOpenAI.with_structured_output(ExtractionResult)` (LangChain LCEL); offline mode swaps in a `RunnableLambda` rule-based extractor at the same position, keeping the chain shape identical. Real Plane field mapping is isolated in `tools/ticket-adapter/src/ticket_adapter/plane/http.py`.

## Scope boundaries

- No defect tracking dashboard or list UI (tracking happens in Plane); the API only exposes lightweight run/review endpoints
- No login / RBAC; reviewer names are supplied by the caller
- Review only happens after ticket creation; no blocking pre-approval
- Mock Plane uses single-machine file storage without cross-process locking; use `PLANE_BACKEND=http` for real instances
- No multi-turn conversation or memory; every run is independent
- `invoker/` (Jenkins fetching & scheduling) is not implemented yet
