# CLAUDE.md

## Overview
MCP server exposing Umami analytics (pageviews, metrics, active visitors) as tools over
streamable-HTTP, for use by MCP clients (e.g. Claude).

## Commands
- Dev: `python server.py` (reads `UMAMI_HOST`, `UMAMI_USERNAME`, `UMAMI_PASSWORD` from env; see `.env.example`)
- Install: `pip install -r requirements.txt`
- Test: `python -m unittest discover -s tests` (stdlib unittest, Umami API mocked with `httpx.MockTransport`)
- Lint: no linter configured yet
- Build: none (plain Python, run directly; `nixpacks.toml` defines the start command for Nixpacks-based hosting)

## Architecture
Single-file server (`server.py`) built on `mcp.server.mcpserver.MCPServer`. Logs into the
Umami API on first request, caches the bearer token in memory, and re-authenticates once on
a 401. Each `@mcp.tool()` function wraps one Umami REST endpoint. See `docs/` for more.

## Conventions
- Keep all tools as thin wrappers around the Umami API; push validation (e.g. `metric_type`)
  into the tool function, not into `_request`.
- Dates/times accepted from callers are ISO strings or raw millisecond epochs (`_to_ms`).

## Workflow quirks
- No linter is set up; CI compiles the source and runs the unit tests.
- Metric/filter names follow Umami 3 (`path`, `utmSource`...); `path`/`url` fall back to each other for Umami 2.

## Deployment
Deployed through [remote-mcp-manager](https://github.com/Dasemu/remote-mcp-manager): it builds with
Nixpacks (`nixpacks.toml` → `python server.py`), injects `HOST`/`PORT` and proxies an authenticated
`/mcp/<slug>` URL (the server has no auth of its own). It intentionally does not follow the standard
LXC/VPS + systemd setup of the `web-deploy` skill; see `LESSONS.md`.

## Gotchas
- `UMAMI_HOST`, `UMAMI_USERNAME`, `UMAMI_PASSWORD` are required; the process raises on import
  if any is missing (no defaults).

## Git workflow

```
feat/* ─┐
fix/*  ─┴─► development ──(release PR)──► main
                            hotfix/* ───► main
```

- `main` holds released code; `development` is the integration branch and the default branch.
  Both are protected: no deletion, no force push, no direct commits. Changes land only through
  PRs with green CI.
- New work: branch from `development` as `feat/<topic>` or `fix/<topic>` and open the PR against
  `development`. This also applies to Claude Code worktrees and cloud sessions: never use
  `claude/*` or other prefixes, and never target `main` from a feature branch.
- Urgent production fix: branch from `main` as `hotfix/<topic>` and open the PR against `main`.
  CI merges `main` back into `development` afterwards.
- Release: PR from `development` to `main`, merged with a merge commit (no squash or rebase).
- Head branches are deleted automatically after the merge.
- CI (`.github/workflows/ci.yml`, job `ci`) runs lint, tests and build on every push to every
  branch and on every PR. It must pass before merging.
- Versioning is automatic (`.github/workflows/version.yml`), `X.Y.Z` starting at `1.0.0`:
  a merge into `development` bumps Z; `development` → `main` bumps Y and resets Z; `hotfix/*` →
  `main` bumps Z. Every bump on `main` is tagged `vX.Y.Z`. X is only bumped by hand, in a PR that
  edits the files listed in `.github/version-files`. Never change the version otherwise, and leave
  `version-bot` commits alone.
