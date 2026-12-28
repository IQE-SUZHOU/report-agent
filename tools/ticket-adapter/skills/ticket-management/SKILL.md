---
name: ticket-management
description: Use the ticket-adapter CLI to query, create, update, and comment on defect tickets in Plane (or the local mock), and manage labels and states. Use when dedupe checks, ticket creation, comments, or ticket updates are needed.
---

# Ticket Management (ticket-adapter CLI)

## Configuration

Read from environment variables or `.env` in the current directory:

- `PLANE_BACKEND=mock|http` (default `mock`, data stored in `data/plane_mock.json`)
- `http` mode: `PLANE_BASE_URL`, `PLANE_API_KEY`, `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`
- `PLANE_DEFAULT_STATE` (default `Backlog`)

## Commands

```bash
# Query
ticket-adapter issues list [--json]
ticket-adapter issues get <issue_id> [--json]
ticket-adapter issues search "<query>" [--limit N] [--json]

# Create (--description-file accepts Markdown and converts it to HTML)
ticket-adapter issues create --title "<title>" \
  [--description-file desc.md | --description-html "<p>...</p>"] \
  [--priority urgent|high|medium|low|none] \
  [--labels "a,b"] [--state "<StateName>"] [--json]

# Update
ticket-adapter issues update <issue_id> \
  [--title "..."] [--description-file f.md | --description-html html] \
  [--priority P] [--state S] [--add-labels a,b] [--remove-labels a,b] [--json]

# Comments
ticket-adapter issues comment <issue_id> (--body "markdown" | --file f.md | --html-file f.html | --html "...") [--json]
ticket-adapter issues comments <issue_id> [--json]

# Labels & states
ticket-adapter labels list [--json]
ticket-adapter labels ensure <name...> [--json]
ticket-adapter states list [--json]
ticket-adapter states resolve --name "<name>" | --group backlog|unstarted|started|completed|cancelled [--json]
```

## Conventions

- `issue_id` is the Plane internal id (`iss-xxxxxxxxxx` for mock, a UUID for real Plane); `identifier` (e.g. `OPS-12`) is for display
- Every command supports `--json`; output can be parsed directly by scripts / agents
- Failures print `error: ...` to stderr and exit with code 2
- Dedupe example: `ticket-adapter issues search "GPU reload fails" --json`
- After creating a ticket, use the returned `id` / `identifier` / `url` for follow-up comments, updates, and reports
