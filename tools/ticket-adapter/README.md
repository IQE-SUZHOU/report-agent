# ticket-adapter

A platform-neutral defect ticket adapter: a Python library and an agent-friendly
CLI for the ticket operations Report Agent needs — discover projects, search /
create / update / comment on tickets, and manage labels and workflow states.

**Plane is the implemented backend today** (a file-backed mock for offline work
and the real Plane REST API v1). Jira and Azure DevOps backends are planned and
plug into the same interface without changing the CLI or any caller.

## Design

The contract is deliberately independent of any ticket platform:

- **One protocol, many backends.** `TicketBackend` (in `ticket_adapter/backend.py`)
  defines the neutral operations. `build_backend()` self-loads its configuration
  and selects the implementation from `TICKET_PLATFORM`; pass an explicit
  `TicketAdapterSettings` only to override it in tests. Adding a platform means
  writing a new backend module and registering it — callers stay untouched.
- **Names, not platform ids.** Tickets are created and updated with label
  *names* and state *names*; each backend resolves them to native ids
  internally. This matters because Jira labels and Azure DevOps tags are plain
  strings with no ids at all — a name-based contract is the only form that
  ports across all three platforms.
- **Canonical vocabulary.** Priorities are `urgent | high | medium | low | none`;
  workflow states are mapped onto the groups `backlog | unstarted | started |
  completed | cancelled`. These match the filing workflow in
  [`docs/ticket-management-best-practices.md`](../../docs/ticket-management-best-practices.md).
- **Neutral models.** `Ticket` carries `id` (platform internal), `key` (human
  reference such as `LCI-12`), `title`, `description_html`, `priority`, `state`,
  `state_group`, `labels` (names), `url`, and timestamps. Plane-only concepts
  (sequence ids, label/state UUIDs) never leak into the public surface.
- **Markdown in, HTML on the wire.** The CLI renders Markdown descriptions and
  comments to HTML at the boundary; backends store or convert as their platform
  requires.

```text
src/ticket_adapter/
├── backend.py        # TicketBackend protocol + build_backend registry
├── models.py         # neutral models, canonical priorities / state groups
├── cli.py            # ticket-adapter CLI (projects / tickets / labels / states)
├── settings.py       # TICKET_* + PLANE_* environment configuration
├── render.py         # Markdown -> HTML
├── textsim.py        # title similarity for dedupe candidate search
└── plane/            # Plane backend (the only implementation today)
    ├── http.py       #   PlaneHttpBackend  (Plane REST API v1)
    └── mock.py       #   PlaneMockBackend  (file-backed fake, offline)
```

## Installation

ticket-adapter is a standalone uv project that owns its env and lockfile
(`tools/ticket-adapter/uv.lock`). From the component directory:

```bash
cd tools/ticket-adapter
uv sync --extra dev --group build-tools   # creates .venv from uv.lock (deps + pytest + build tools)
uv lock                                   # refresh uv.lock after changing pyproject.toml
```

From the repository root, `make bootstrap` syncs this component (and the
harness) into their own envs; `make package` builds the wheel + sdist into
`dist/`; `make ticket-adapter` builds the standalone binary + bundled skills.

Install the wheel into any Python environment:

```bash
uv pip install dist/ticket_adapter-0.1.0-py3-none-any.whl
```

Or run the standalone binary — no Python environment needed on the target:

```bash
dist/tools/ticket-adapter/ticket-adapter --help
```

## Standalone binary

`make ticket-adapter` from the repo root dispatches through the layered
Makefiles (root -> `tools/Makefile` -> `tools/ticket-adapter/Makefile`) and runs
PyInstaller via `uv run --locked --group build-tools` (run inside the component).

- Artifact: `dist/tools/ticket-adapter/ticket-adapter` — a self-contained
  onefile executable (~22 MB on Linux x86_64) bundling CPython and all
  dependencies; the target machine needs no Python, uv, or virtualenv.
- The complete `skills/` tree is mirrored beside the binary
  (`dist/tools/ticket-adapter/skills/`), so agents can load the
  ticket-management skill from the same directory.
- Builds are per-OS/architecture: run `make ticket-adapter` on each target
  platform (Windows produces `ticket-adapter.exe`).
- Component targets: `make -C tools/ticket-adapter build|lint|test|clean`
  (`clean` removes only this tool's own outputs).

Verification sequence after packaging changes (from `AGENTS.md`, mocks only —
never live tickets during builds):

```bash
make -C tools/ticket-adapter lint
make -C tools/ticket-adapter test
make ticket-adapter
./dist/tools/ticket-adapter/ticket-adapter --help
test -s dist/tools/ticket-adapter/skills/ticket-management/SKILL.md
diff -ru tools/ticket-adapter/skills dist/tools/ticket-adapter/skills
```

## Configuration

Environment variables (or a `.env` file in the working directory). Generic
`TICKET_*` values apply to whichever platform is selected; `PLANE_*` values are
Plane-specific extras.

Precedence (highest first): **process environment variables > local `.env` >
`~/.ticket-adaptor` > field defaults**. `~/.ticket-adaptor` is a user-level dotenv
file used as a fallback for keys not set in the environment or the local `.env`;
a missing file is ignored. Environment variables always win over both files.

| Variable | Default | Meaning |
|---|---|---|
| `TICKET_PLATFORM` | `plane` | Backend selector (`plane` today; `jira` / `azure` planned) |
| `TICKET_API_KEY` | – | API key for the selected platform (sent as `X-API-Key` on Plane) |
| `TICKET_BASE_URL` | platform default | API origin (`https://api.plane.so` for Plane cloud; set your host for self-hosted) |
| `TICKET_DEFAULT_STATE` | `Backlog` | State name applied on create when `--state` is omitted |
| `PLANE_BACKEND` | `mock` | Plane transport: `mock` (offline fake) or `http` (real REST API v1) |
| `PLANE_WORKSPACE_SLUG` | `mock-workspace` | Plane workspace slug |
| `PLANE_PROJECT_ID` | `mock-project` | Plane project id (UUID on real Plane) |
| `PLANE_PROJECT_IDENTIFIER` | `OPS` | Project identifier used to render ticket keys (`OPS-12`) |
| `PLANE_WEB_URL` | `https://app.plane.so` | Web UI origin used to build ticket links |
| `PLANE_MOCK_STORE` | `data/plane_mock.json` | JSON file backing the mock backend |

Offline default: with no configuration at all, the CLI runs against the mock
backend and persists tickets to `data/plane_mock.json` — no network access.

## CLI

Every command supports `--json` (machine-readable output for agents and
scripts). Failures print `error: ...` to stderr and exit with code `2`.

```bash
# Discover projects
ticket-adapter projects list [--json]

# Query tickets in the configured project
ticket-adapter tickets list [--json]
ticket-adapter tickets get <ticket_id> [--json]
ticket-adapter tickets search "GPU reload fails" [--limit N] [--json]

# Create: labels are created if missing; --state must be an existing state name
ticket-adapter tickets create --title "[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%" \
  --description-file desc.md --priority high \
  --labels "type:performance-regression,framework:vllm,source:agent" [--json]

# Update: fields, state and labels, all by name
ticket-adapter tickets update <ticket_id> --state "In Progress" \
  --add-labels needs-reproduction --remove-labels needs-review [--json]

# Comments (Markdown or raw HTML)
ticket-adapter tickets comment <ticket_id> --body "Observed again on build 1024" [--json]
ticket-adapter tickets comments <ticket_id> [--json]

# Labels & workflow states
ticket-adapter labels list [--json]
ticket-adapter labels ensure type:flaky-test source:agent [--json]
ticket-adapter states list [--json]
ticket-adapter states resolve --group started [--json]
```

Use the returned `id` for follow-up `get` / `update` / `comment` calls; use
`key` and `url` in reports and human-facing output. The full agent-facing
reference lives in [`skills/ticket-management/SKILL.md`](skills/ticket-management/SKILL.md).

## Example output

Captured from the standalone binary against the offline mock backend (default
`OPS` project, `PLANE_MOCK_STORE` pointing at a fresh JSON file). Real Plane
returns the same shapes with real ids, keys, and URLs.

```bash
ticket-adapter tickets create \
  --title "[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%" \
  --description-file desc.md --priority high \
  --labels "type:performance-regression,framework:vllm,source:agent" --json
```

returns the full neutral `Ticket` — Markdown rendered to HTML, labels ensured
by name, default state `Backlog`:

```json
{
  "id": "iss-17990b4a14",
  "key": "OPS-1",
  "title": "[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%",
  "description_html": "<h2>Summary</h2>\n<p>Throughput drops ~15% after the scheduler change.</p>\n<ul>\n<li>baseline build: 1021</li>\n<li>regression build: 1024</li>\n</ul>",
  "priority": "high",
  "state": "Backlog",
  "state_group": "backlog",
  "labels": [
    "type:performance-regression",
    "framework:vllm",
    "source:agent"
  ],
  "url": "http://localhost:8000/mock-plane/mock-workspace/projects/mock-project/issues/iss-17990b4a14",
  "created_at": "2026-12-28T08:51:05Z",
  "updated_at": "2026-12-28T08:51:05Z"
}
```

`tickets list` (text form; `--json` returns an array of the same `Ticket`
objects):

```text
OPS-1  [high]  (Backlog)  [vLLM][MI300X] Llama-3.1-70B throughput drops by 15%  labels=type:performance-regression,framework:vllm,source:agent
  url: http://localhost:8000/mock-plane/mock-workspace/projects/mock-project/issues/iss-17990b4a14
```

```bash
ticket-adapter tickets update iss-17990b4a14 --state "In Progress" \
  --add-labels needs-reproduction
```

```text
OPS-1  [high]  (In Progress)  [vLLM][MI300X] Llama-3.1-70B throughput drops by 15%  labels=type:performance-regression,framework:vllm,source:agent,needs-reproduction
  url: http://localhost:8000/mock-plane/mock-workspace/projects/mock-project/issues/iss-17990b4a14
```

```bash
ticket-adapter tickets comment iss-17990b4a14 \
  --body "Observed again on build **1024**." --json
```

```json
{
  "id": "cmt-9d22cd6748",
  "ticket_id": "iss-17990b4a14",
  "body_html": "<p>Observed again on build <strong>1024</strong>.</p>",
  "created_at": "2026-12-28T08:51:06Z"
}
```

`states resolve --group started --json`:

```json
{
  "id": "state-in-progress",
  "name": "In Progress",
  "group": "started"
}
```

`labels list`:

```text
lbl-19da9e2985  framework:vllm
lbl-b334193189  needs-reproduction
lbl-311426fe7e  source:agent
lbl-12d1d31e25  type:performance-regression
```

Failures print `error: ...` to stderr and exit with code `2`:

```console
$ ticket-adapter tickets get iss-missing
error: ticket iss-missing not found
$ echo $?
2
```

## Python API

```python
from ticket_adapter import TicketCreate, build_backend

backend = build_backend()  # self-loads config (env > .env > ~/.ticket-adaptor); mock Plane by default
ticket = backend.create_ticket(
    TicketCreate(
        title="[CI][Benchmark] Parser fails to read vLLM benchmark results",
        description_html="<p>KeyError: output_throughput</p>",
        priority="high",
        labels=["type:script-error", "source:agent"],
    )
)
backend.add_comment(ticket.id, "<p>also seen on build 1024</p>")
```

`ReportAgent` (the harness) calls `build_backend()` with no arguments and
consumes exactly this interface through its LangChain tool layer; it never
forwards ticket/plane config. The dependency direction is always harness ->
adapter.

## Adding a backend (Jira / Azure DevOps)

1. Create `src/ticket_adapter/<platform>/` with a class implementing the
   `TicketBackend` protocol. Map the platform's native concepts onto the neutral
   models: issue/work item -> `Ticket`, label/tag -> `Label`, status/state ->
   `State` with a canonical group, project key -> `Project.key`.
2. Accept label and state **names** in `create_ticket` / `update_ticket` and
   resolve them internally; convert `description_html` to the platform's native
   format (e.g. ADF for Jira).
3. Read the generic `TICKET_API_KEY` / `TICKET_BASE_URL` settings plus any
   platform-specific extras you add to `settings.py`.
4. Register the platform in `build_backend` (`backend.py`) and add offline tests
   (a mock backend keeps the suite network-free).

## Development

```bash
make test                              # from the repo root: all suites, fully offline
make package                           # build wheel + sdist into dist/
make ticket-adapter                    # build the standalone binary + bundled skills
make -C tools/ticket-adapter lint      # ruff on src / tests / standalone.py
make -C tools/ticket-adapter test      # adapter suite only (mock backend)
make -C tools/ticket-adapter sync      # uv sync this component's own .venv
make -C tools/ticket-adapter lock      # refresh this component's uv.lock
```

Tests cover the mock backend lifecycle, the CLI surface, and the backend
registry. The mock store format is stable JSON, so tickets survive restarts and
can be inspected directly.