---
name: ticket-management
description: Use the platform-neutral ticket-adapter CLI to discover projects, query, create, update, and comment on defect tickets, and manage labels and workflow states. Plane is the implemented backend today (mock or real); Jira and Azure DevOps are planned. Use when dedupe checks, ticket creation, comments, or ticket updates are needed.
---

# Ticket Management (ticket-adapter CLI)

The CLI speaks a platform-neutral contract: tickets, labels, and states are
addressed by **name**, never by platform-specific ids, so the same commands
work across backends. Plane is the only implemented backend today; Jira and
Azure DevOps backends will plug into the same interface.

## Configuration

Read from environment variables or `.env` in the current directory:

- `TICKET_PLATFORM=plane` (default; the only supported value today)
- `TICKET_API_KEY` (API key for the selected platform)
- `TICKET_BASE_URL` (API origin; defaults to `https://api.plane.so` for Plane)
- `TICKET_DEFAULT_STATE` (default `Backlog`; state name applied on create when `--state` is omitted)
- Plane backend: `PLANE_BACKEND=mock|http` (default `mock`, data stored in `data/plane_mock.json`)
- `http` mode: `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`

## Commands

```bash
# Discover projects
ticket-adapter projects list [--json]

# Query tickets (in the configured project)
ticket-adapter tickets list [--json]
ticket-adapter tickets get <ticket_id> [--json]
ticket-adapter tickets search "<query>" [--limit N] [--json]

# Create (--description-file accepts Markdown and converts it to HTML;
# --labels names are created if missing; --state must be an existing state name)
ticket-adapter tickets create --title "<title>" \
  [--description-file desc.md | --description-html "<p>...</p>"] \
  [--priority urgent|high|medium|low|none] \
  [--labels "a,b"] [--state "<StateName>"] [--json]

# Update (labels and states by name)
ticket-adapter tickets update <ticket_id> \
  [--title "..."] [--description-file f.md | --description-html html] \
  [--priority P] [--state "<StateName>"] [--add-labels a,b] [--remove-labels a,b] [--json]

# Comments
ticket-adapter tickets comment <ticket_id> (--body "markdown" | --file f.md | --html-file f.html | --html "...") [--json]
ticket-adapter tickets comments <ticket_id> [--json]

# Labels & states
ticket-adapter labels list [--json]
ticket-adapter labels ensure <name...> [--json]
ticket-adapter states list [--json]
ticket-adapter states resolve --name "<name>" | --group backlog|unstarted|started|completed|cancelled [--json]
```

## Neutral model

- `Ticket`: `id` (platform internal id), `key` (human reference, e.g. `LCI-12`), `title`, `description_html`, `priority`, `state`, `state_group`, `labels` (names), `url`, timestamps
- Priorities are canonical: `urgent|high|medium|low|none`
- State groups are canonical: `backlog|unstarted|started|completed|cancelled`; each backend maps its native workflow states onto these groups
- Descriptions and comments are HTML on the wire; pass Markdown via `--description-file` / `--body` and the CLI renders it

## Conventions

- Use the returned `id` for follow-up `get` / `update` / `comment` calls; use `key` and `url` in reports and human-facing output
- Every command supports `--json`; output can be parsed directly by scripts / agents
- Failures print `error: ...` to stderr and exit with code 2
- Dedupe example: `ticket-adapter tickets search "GPU reload fails" --json`
- Filing rules, templates, and the state workflow live in `docs/ticket-management-best-practices.md`