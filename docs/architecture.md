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
   |                                      - system prompt assembled at runtime from skills/failure-analysis
   |                                        (SKILL.md + references/output-contract.md + assets/defect-output.example.json)
   |                                      - real model: ChatOpenAI (OpenAI-compatible), json_object mode with
   |                                        fence-tolerant JSON parsing (PydanticOutputParser)
   |                                      - offline: RunnableLambda rule-based extraction (mock_llm.py)
   v
Normalization defects.py / dedupe.py     priority mapping, label cleanup, fingerprint (title+component+platform)
   v
LangChain tool layer tools.py (@tool)
   search_existing_tickets / create_defect_ticket / comment_on_ticket / update_defect_ticket
   v
tools/ticket-adapter (TicketBackend)     Plane backend: mock (data/plane_mock.json) | http (Plane REST API v1)
   v
SQLite store.py                          runs, run details, ticket links, review queue
```

Design trade-off: the LLM handles understanding (extracting defects, splitting summary reports, mapping priorities), while **all write operations go through deterministic tools and rules** (dedupe, idempotency, filing, labeling). Repeated runs never produce dirty data and the model never makes side-effect decisions on its own.

### Package boundaries

- `harness/langchain` (package `report_agent`, entry point `report-agent`): agent pipeline, LangChain extraction, dedupe policy, review service, FastAPI, SQLite storage
- `tools/ticket-adapter` (package `ticket_adapter`, entry point `ticket-adapter`): platform-neutral ticket library + CLI (`projects` / `tickets` / `labels` / `states`), no LangChain dependency. A `TicketBackend` protocol plus a `TICKET_PLATFORM` registry decouple the contract from the platform; Plane (mock / http) is the implemented backend today, Jira / Azure DevOps are planned. Labels and states are addressed by name so the contract stays portable
- Dependency direction: `harness/langchain` -> `tools/ticket-adapter`; no reverse dependency
- Config ownership: the adapter loads its own ticket/plane configuration (`build_backend()` with no arguments self-instantiates `TicketAdapterSettings`). The harness calls `build_backend()` without passing config and keeps only LLM / storage / labeling / dedupe settings, so the two stay loosely coupled. The backend applies its configured default state on create. Backend identity (`mock` / `http`, platform) is an internal detail and is never exposed to clients, keeping the contract platform-neutral.

## Dedupe & idempotency rules

Every defect has a deterministic identity: a failure signature derived in code from the extracted fields (`defects.to_defect` -> `dedupe.derive_signature`: `issue_type | test_tool | testcase | component | platform`, or `... | error phrase` without a testcase) — the signature is never taken from model output for text extraction (it drifts across runs); a structured JSON payload may supply an explicit signature, which wins — otherwise the test tuple `test_tool | testcase | component | platform`, otherwise the normalized title fallback. The identity is hashed to a 12-char fingerprint (`sha256(identity)[:12]` for signatures/test tuples, or `sha256(normalized title | component | platform)[:12]`). The fingerprint rides on two carriers: the managed `fp:<fingerprint>` label (primary; survives Plane HTML sanitization that strips comments) and a trailing HTML comment marker in the ticket description (`<!-- report-agent:fp=...;report_id=... -->`, secondary). Titles are presentation only — hiding volatile words (build ids, dates, percentages) in the signature keeps dedupe stable across rewording and languages. Matching order:

1. Local fingerprint index (SQLite `ticket_links`) finds a previously filed ticket -> candidate
2. Tickets carrying the managed `fp:<fingerprint>` label -> candidates
3. Ticket title search finds similar tickets -> candidates
4. A candidate counts as a duplicate when either:
   - the comment marker `fp` or the `fp:` label equals the current defect fingerprint, or
   - title similarity (word / CJK bigram Jaccard) >= `DEDUPE_SIMILARITY_THRESHOLD` (default 0.82) **and** component/platform do not conflict

When a duplicate is found:

| Case | Action |
|---|---|
| The ticket was created by this very report (`report_id` in the comment marker) | `already_recorded`: do nothing (rerun idempotency) |
| The local `ticket_links` index already links this report + fingerprint to the ticket | `already_recorded`: do nothing (works when Plane strips HTML comments) |
| This report already commented on that ticket | `already_recorded`: do not comment again |
| Another report reported the same defect | `duplicate_commented`: append a recurrence comment (with `report_id` marker), no new ticket |

Otherwise a new ticket is created -> `created` -> a review record is generated. A single failing defect (e.g. Plane error) is marked `failed` without affecting the other defects.

## Issue types, labels & templates

Each defect carries one `issue_type` from the team taxonomy in `docs/ticket-management-best-practices.md` §2 (default `investigation`). Filing adds pipeline labels `report-agent`, `needs-review`, `source:agent`, `type:<issue_type>` plus the defect's own labels. Label namespaces `type:` and `source:` are pipeline-managed: a report-supplied `type:*` may only promote to `issue_type` at ingestion when unset, `source:*` is dropped, and managed labels (`Settings.managed_labels()`) can never be injected by a report.

`render.build_description_html` selects a template from `issue_type` (`render.TEMPLATE_BY_ISSUE_TYPE`):

| `issue_type` | Template |
|---|---|
| `performance-regression`, `accuracy-regression` | A: Summary / Test Configuration / Performance Comparison / Regression Information / ... |
| `functional-failure`, `flaky-test` | B: Summary / Environment / Steps / Expected / Actual / Evidence / Source |
| `script-error`, `infrastructure`, `environment`, `improvement`, `task` | C: Summary / Affected Component / Steps / Expected Behaviour / Actual Behaviour / Evidence / Source |
| `investigation` / unset | generic Defect Report |

The exact section contracts live in `skills/report-generation/SKILL.md`, with copyable templates in `skills/report-generation/assets/` and the rendering contract in `skills/report-generation/references/`.

Business skills drive the runtime where the model is involved: `llm.build_extraction_chain` loads `SKILLS_DIR/failure-analysis` (`SKILL.md` body, `references/output-contract.md`, `assets/defect-output.example.json`) to build the extraction system prompt, so the skill package is the single source of truth for LLM extraction behavior. The deterministic stages (`regression.py`, `render.py`) stay code-authoritative and are kept consistent with `regression-analysis` / `report-generation` by `harness/langchain/tests/test_skill_contract.py`; the HTML run report template is loaded from the `report-generation` skill asset (`REPORT_TEMPLATE_PATH`).

## Human review (async, non-blocking)

New tickets automatically carry `report-agent` + `needs-review` labels and a `pending` review record (`review_id` appears in the run outcome). The automated flow ends there and never waits for a person.

- `approve`: remove `needs-review`, add `reviewed`, append an audit comment (optional edits applied first)
- `edit`: update title / description / priority (stays pending), append a "Human review updated" comment
- `reject`: move the ticket to `Cancelled`, remove `needs-review`, add `review-rejected`, append a comment

Review actions only touch **already-created** tickets. Review state and audit info live in SQLite (`reviews` table) and are mirrored as Plane comments.

Every audit comment carries `<!-- report-agent-review:review_id=...;action=...;key=... -->` and a change list (old -> new values). `approve` / `reject` use key `decided`; `edit` uses a hash of the change list. The comment is appended only when no comment with the same `(review_id, action, key)` exists, so retrying an action after a partial failure does not duplicate comments (`edit` with different content still adds a new audit comment).

## Regression analysis

`harness/langchain/src/report_agent/regression.py` implements the `regression-analysis` skill:

- `compare_benchmarks(baseline, candidate)` -> `RegressionVerdict` with pairing/comparability gates, reliability criteria (run status, errored requests), tiered thresholds (5% warning / 10% regression / 20% alert, mirroring best-practices §9), KV-cache flag, attribution diff (`changed_items` / `ruled_out_items`), verification steps and signature
- `verdict_to_defect(...)` maps a `regression` verdict to a Template A defect (issue_type `performance-regression`, `test_config`, `performance_metrics`, `regression_info`); `no_regression` / `inconclusive` are never filed

```bash
report-agent regression examples/ai_benchmark/benchmark-summary-1019.json examples/ai_benchmark/benchmark-summary-1021.json
report-agent regression <baseline> <candidate> --file   # files a ticket only when the verdict is regression
```

## HTML run report

`harness/langchain/src/report_agent/report.py` renders a single-file, self-contained HTML test report for a stored run; the display template is owned by the `report-generation` skill (`skills/report-generation/assets/template-run-report.html`, contract in `references/report-contract.md`).

- `build_report_document(store, run_id, ...)` assembles run metadata/counts/outcomes (`runs`), full defect objects + optional `RegressionVerdict` (`run_details`, saved by `ReportAgent.run(..., verdict=...)`), and latest review state (`reviews`); runs without `run_details` fall back to review snapshots or the current ticket description.
- `render_report_html(document, ...)` fills the template's `{{...}}` placeholders (unknown placeholders are rejected), escapes every dynamic field, and keeps the template free of external resources/scripts.
- Sections: Overview -> Counts -> Defects (cards with badges, signature/fingerprint, ticket link, review state, collapsible ticket description HTML) -> Regression Analysis (when a verdict is stored) -> Failures (when any outcome failed).
- The skill contract test (`test_skill_contract.py`) keeps template placeholders, contract docs, and `REPORT_PLACEHOLDERS` in sync.

```bash
report-agent run examples/summary_report.md --report-out reports/summary.html
report-agent report --run <run_id> --out reports/run.html   # default: REPORT_OUTPUT_DIR/report-<run_id>.html
report-agent regression <baseline> <candidate> --file --report-out reports/regression.html
```

## HTTP API

```bash
report-agent serve --host 127.0.0.1 --port 8000
# OpenAPI: http://127.0.0.1:8000/docs
```

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Health check (returns current llm mode) |
| POST | `/api/reports` | Process a report, body: `{"text": "..."}` or `{"report": {...}}` (exactly one) |
| GET | `/api/runs` | Run history (`?limit=`) |
| GET | `/api/runs/{run_id}` | Single run result |
| GET | `/api/runs/{run_id}/report.html` | HTML test report for the run (`text/html`) |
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
report-agent run <file|-> [--report-out <path>] [--json]   # process a report file, literal text, or stdin
report-agent report --run <run_id> [--out <path>] [--json] # render an HTML report for a stored run
report-agent runs / show <run_id>      # run history / detail
report-agent reviews [--status pending]
report-agent edit <review_id> ...      # correct a pending ticket
report-agent approve <review_id> [--reviewer --note --title --priority --description-file]
report-agent reject <review_id> [--reviewer --note]
report-agent issues                    # list Plane tickets
report-agent regression <baseline> <candidate> [--file [--report-out <path>]] [--json]
report-agent serve [--host --port]

# ticket-adapter
ticket-adapter projects list
ticket-adapter tickets list|get|search|create|update|comment|comments
ticket-adapter labels list|ensure
ticket-adapter states list|resolve
```

## Configuration

Two owners, each self-loading from dotenv sources. Precedence within each (highest first): **process env vars > project `.env` > `~/.ticket-adaptor` (user-level fallback) > field defaults**. Environment variables always win; a missing `~/.ticket-adaptor` is ignored.

- Harness (`report_agent.Settings`, template `harness/langchain/configs/.env.example`, root `.env`): model + storage + labeling + dedupe only.
- Adapter (`ticket_adapter.settings.TicketAdapterSettings`, local `.env` + `~/.ticket-adaptor`): all `TICKET_*` / `PLANE_*` values. The harness no longer duplicates or forwards these.

Harness-owned keys:

- Model: `LLM_MODE` (`auto` / `mock` / `openai`), `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_MODEL`, `LLM_TEMPERATURE`, `LLM_EXTRA_BODY` (JSON passed through, e.g. `{"chat_template_kwargs": {"enable_thinking": false}}` for local Qwen3 reasoning models)
- Storage & dedupe: `DB_PATH`, `AGENT_LABEL`, `AGENT_SOURCE_LABEL`, `REVIEW_PENDING_LABEL`, `REVIEW_APPROVED_LABEL`, `REVIEW_REJECTED_LABEL`, `DEDUPE_SIMILARITY_THRESHOLD`
- HTML report: `REPORT_OUTPUT_DIR` (default `reports/`), `REPORT_TEMPLATE_PATH` (default `skills/report-generation/assets/template-run-report.html`)

Adapter-owned keys:

- Ticket adapter: `TICKET_PLATFORM` (`plane` today), `TICKET_API_KEY`, `TICKET_BASE_URL`, `TICKET_DEFAULT_STATE` (applied by the backend on create)
- Plane backend: `PLANE_BACKEND` (`mock` / `http`), `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`, `PLANE_MOCK_STORE`

Real mode uses `ChatPromptTemplate | ChatOpenAI.with_structured_output(ExtractionResult)` (LangChain LCEL); offline mode swaps in a `RunnableLambda` rule-based extractor at the same position, keeping the chain shape identical. Real Plane field mapping is isolated in `tools/ticket-adapter/src/ticket_adapter/plane/http.py`.

## Scope boundaries

- No defect tracking dashboard or list UI (tracking happens in Plane); the API only exposes lightweight run/review endpoints
- No login / RBAC; reviewer names are supplied by the caller
- Review only happens after ticket creation; no blocking pre-approval
- Mock Plane uses single-machine file storage without cross-process locking; use `PLANE_BACKEND=http` for real instances
- No multi-turn conversation or memory; every run is independent
- `invoker/` (Jenkins fetching & scheduling) is not implemented yet
