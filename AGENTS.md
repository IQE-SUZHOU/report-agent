# AGENTS.md

This repository turns defect reports and summary test reports into Plane defect tickets with a LangChain agent, plus an asynchronous human review queue that never blocks the automated flow.

## Layout & boundaries

- `harness/langchain/`: LangChain Report Agent (Python package `report_agent`, CLI `report-agent` + FastAPI); standalone uv project with its own `uv.lock` and `.venv`
- `tools/ticket-adapter/`: platform-neutral ticket adapter (Python package `ticket_adapter`, CLI `ticket-adapter`; Plane backend today, Jira / Azure DevOps planned); standalone uv project with its own `uv.lock` and `.venv`, depended on by the harness
- `skills/`: business skill docs (failure-analysis / regression-analysis / report-generation); each is a standard skill package with `SKILL.md` plus optional `references/` and `assets/` (templates / output examples)
- `tools/ticket-adapter/skills/`: tool usage skill (ticket-management)
- `invoker/`: Jenkins fetching & scheduling service (placeholder, not implemented yet)
- `harness/plugins/`: custom plugins (placeholder)
- `infra/`, `scripts/`, `docs/`, `examples/`

## Development commands

- `make bootstrap`: `uv sync` in each component — creates `harness/langchain/.venv` and `tools/ticket-adapter/.venv` from their own `uv.lock` (no root env)
- `make lock`: refresh each component's `uv.lock` after changing dependencies (`uv lock` per component)
- `make test`: run all component pytest suites (offline, no intranet access)
- `make demo`: offline mock demo (rule-based mock LLM + file-backed mock Plane)
- `make serve`: start the harness HTTP API (127.0.0.1:8000)
- `make package`: build the ticket-adapter wheel + sdist into `dist/` (component `uv build`)
- `harness/langchain/.venv/bin/report-agent ...` / `tools/ticket-adapter/.venv/bin/ticket-adapter ...`: component CLIs

## Layered Makefiles

Run **`make ticket-adapter`** from the repository root to build the standalone
CLI and its skills. Install uv first. Each component is a standalone uv project
that owns its env and uses its own locked dependencies; the repo root has no uv
project. Use `make package` separately for Python wheel and source distributions.

| Layer | Responsibility | Example |
| --- | --- | --- |
| Root Makefile | Default to help, expose shortcuts and dispatch to components | `make ticket-adapter`, `make test` |
| harness/langchain/Makefile | Own env sync, tests and serving | `make -C harness/langchain test` |
| tools/Makefile | Register tools in `TOOLS` and dispatch each build | `make -C tools ticket-adapter` |
| tools/<tool>/Makefile | Own dependencies, checks, packaging and cleanup | `make -C tools/ticket-adapter build` |

Keep packaging logic in the component. Provide `build`, `test`, `lint`, and
`clean` for each tool. Register new tools in the tools layer and verify
`make -C tools <tool>`. Add root shortcuts for frequently built tools.
Use tab-indented recipes, `.PHONY` action targets and `$(MAKE) -C` for
recursion. Propagate failures. Declare dependencies and isolate work and
output directories before enabling parallel builds. Component cleanup must
only remove its own outputs. Root `make clean` also deletes `data/`.

### Build scope and verification

For ticket-adapter changes, run these commands in order. Stop on failure.

```sh
make -C tools/ticket-adapter lint
make -C tools/ticket-adapter test
make ticket-adapter
./dist/tools/ticket-adapter/ticket-adapter --help
test -s dist/tools/ticket-adapter/skills/ticket-management/SKILL.md
diff -ru tools/ticket-adapter/skills dist/tools/ticket-adapter/skills
```

- Build only affected components. For shared tool changes, lint and test each
  affected tool and run `make tools`. Run `make test` for cross-component
  interface changes after bootstrapping both components. Full release and
  invoker build targets are not yet defined.
- Build Python executables with uv and PyInstaller on each target OS and
  architecture. Keep the launcher aligned with the declared console script.
  Windows executables use the `.exe` suffix.
- Mirror the tool's complete skill tree beside the CLI on every build.
  Edit sources only. After packaging changes, build twice and check for
  obsolete files, nested `skills/skills/` or overwritten sibling outputs.
- Update tool skills and tests for changes to commands, flags, JSON or exit
  codes. For tool skill edits alone, rebuild and compare the trees and check
  example flags against CLI help. For root business skill edits, validate
  the affected workflow and CLI references without repackaging the CLI.
- Use mocks for verification. Never deploy, create live tickets or embed
  credentials during builds. Report commands, results, artifact paths and
  unverified checks at handoff.

## Git workflow & versioning

- Never push directly to `main`. Every change lands through a pull request; `main` advances only by merging PRs.
- Develop each new feature or fix on a new branch cut from the latest `main` (e.g. `feat/<topic>`, `fix/<topic>`).
- Before opening or updating a PR, sync the branch with `main`: `git fetch origin`, merge `origin/main` into the branch, resolve all conflicts, run the affected component checks, then push and open the PR. Do not open a PR that still conflicts with `main`.
- Commits follow Conventional Commits: `<type>(<optional scope>): <subject>`, types `feat` / `fix` / `docs` / `refactor` / `build` / `chore` / `test` / `perf` / `ci`. Mark breaking changes with a `BREAKING CHANGE:` footer or `!` after the type/scope.
- Version bump: when a change touches a component that has a package management tool, bump that component's version by the highest-impact commit type since its last version — `feat` -> minor (`X.Y.Z -> X.(Y+1).0`), breaking change -> major (`X.Y.Z -> (X+1).0.0`), `fix` -> patch (`X.Y.Z -> X.Y.(Z+1)`). This is tool-agnostic: use whatever package manager the component ships (uv / npm / cargo / ...). Follow the `version-bump` skill (`.qoder/skills/version-bump/`) for the procedure; refresh the lockfile when it records the version.

## Conventions

- Offline by default: `LLM_MODE=mock` + `PLANE_BACKEND=mock` runs the entire flow; tests and CI must never call intranet or external services
- Configuration: precedence (highest first) is process env vars > project `.env` (gitignored) > `~/.ticket-adaptor` (user-level dotenv fallback) > defaults; template in `harness/langchain/configs/.env.example`. The harness owns only LLM/storage/labeling/dedupe settings; the ticket-adapter package self-loads all `TICKET_*`/`PLANE_*` config (`build_backend()` takes no config from the harness). Never commit secrets or print them in tests/logs
- Business rules live in `skills/**/SKILL.md` and its bundled `references/` / `assets/`; update the matching SKILL doc and bundled templates when behavior changes. `llm.build_extraction_chain` composes the LLM extraction system prompt from `skills/failure-analysis` at runtime (`SKILLS_DIR`), so LLM behavior follows those files directly
- `docs/ticket-management-best-practices.md` is the authority for the team workflow, label taxonomy, issue types, title conventions, ticket templates, priority criteria and regression thresholds; the three business skills apply it and must stay consistent with the code. `harness/langchain/tests/test_skill_contract.py` guards this drift — update it when rules change
- Identity/dedupe: `signature` (or the `test_tool | testcase | component | platform` tuple) is the dedupe identity; the title is presentation only. Pipeline-managed label namespaces `type:` / `source:` and managed labels (`Settings.managed_labels()`) are never accepted from reports
- Dedupe/idempotency relies on `<!-- report-agent:fp=... -->` markers in ticket descriptions and `<!-- report-agent-comment:... -->` in comments; do not remove them
- Review is an async side path: filing must never wait for review; review actions only touch already-created tickets
- Dependencies: each uv-managed project owns its env and lockfile. Edit the component's `pyproject.toml`, run `make lock` (or `uv lock` inside the component), commit its `uv.lock`; `make bootstrap` reconciles each component's own `.venv` (source edits are live via editable installs). The harness pulls in ticket-adapter as an editable path dependency, never the reverse
- Dependency direction: `harness/langchain` -> `tools/ticket-adapter`; never the reverse
- All repository content (code, comments, docs, prompts, fixtures) must be written in English
