---
name: version-bump
description: Bump a component's semantic version according to Conventional Commit impact, using whatever package management tool the component ships (uv, npm, cargo, pip, go, etc.). Use when committing or releasing changes that touch a versioned component, when asked to bump / version / release, or when applying feat (minor), fix (patch), or BREAKING CHANGE (major) rules. Not language-specific.
---

# Version Bump

## Overview

Raise the version of each affected component by the highest-impact change since
its last version, following Semantic Versioning. Use the component's own package
manager — do not assume a language or tool. Bump only components whose code the
change actually touches.

## Bump rules

Pick the level from the highest-impact Conventional Commit type affecting the
component since its current version:

| Commit impact | Level | Rule | Example |
|---|---|---|---|
| `feat` (new functionality) | Minor | `X.Y.Z -> X.(Y+1).0` | `1.2.3 -> 1.3.0` |
| Breaking change / major compat adjustment | Major | `X.Y.Z -> (X+1).0.0` | `1.2.3 -> 2.0.0` |
| `fix` (bug fix) | Patch | `X.Y.Z -> X.Y.(Z+1)` | `1.2.3 -> 1.2.4` |

- A breaking change outranks `feat`, which outranks `fix`. If a release contains
  several types, apply the single highest level once — do not stack bumps.
- Detect breaking changes from a `BREAKING CHANGE:` footer or a `!` after the
  type/scope (e.g. `feat!:` / `feat(api)!:`) in the commit message.
- `fix` defaults to patch unless the user explicitly asks for a different level.
- Pure `docs` / `chore` / `test` / `ci` / `style` changes do not bump the version
  unless they alter shipped behavior or the user requests it.

## Procedure

1. Identify the affected component(s) from the changed files, and for each find
   its package manager and version source (see table below).
2. Determine the highest-impact commit type touching that component since its
   current version; map it to major / minor / patch using the rules above.
3. Read the current version, compute the new version, and write it back using
   the package manager's native mechanism (preferred) or by editing the version
   field directly. Change only the version — leave the rest of the manifest intact.
4. Refresh the lockfile when it records the component's own version (e.g.
   `uv lock`, `npm install --package-lock-only`, `cargo update -p <name>`). Skip
   this when the lockfile does not embed the version.
5. Verify: run the component's build / tests so the bump did not break packaging.
6. Report old -> new version and level per component, and any lockfile refresh.

## Common version sources (illustrative, not exhaustive)

| Tool | Version field | Lockfile embeds version? | Native bump path |
|---|---|---|---|
| uv / Python | `pyproject.toml` `[project].version` | yes (`uv.lock`) | edit field, then `uv lock` |
| npm / Node | `package.json` `version` | yes (`package-lock.json`) | `npm version <level>` |
| cargo / Rust | `Cargo.toml` `[package].version` | yes (`Cargo.lock`) | edit field, then `cargo update -p <name>` |
| pip / setuptools | `setup.cfg` / `setup.py` version | n/a | edit field |
| go modules | no static version (VCS tags) | n/a | tag `vX.Y.Z` instead of editing a file |

Always confirm the actual manifest and lockfile behavior in the repository before
bumping; do not assume a tool from the file extension alone.

## This repository

Both components are standalone uv projects with a static version in
`pyproject.toml`, and `uv.lock` records that version:

- `harness/langchain` -> package `report-agent`
- `tools/ticket-adapter` -> package `ticket-adapter`

Bump the affected component's `pyproject.toml` `version`, then run `make lock`
(or `uv lock` inside the component) to refresh its `uv.lock`, and verify with the
component's `make test` / build. The harness depends on the adapter; an adapter
interface change may require re-syncing the harness env (`make bootstrap`).