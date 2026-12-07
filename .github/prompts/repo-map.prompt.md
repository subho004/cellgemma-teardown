---
mode: agent
description: Create or update .github/REPO_MAP.md, the repository's discovery index
---

Read `.github/copilot-instructions.md` first so you know what it already covers. Then create `.github/REPO_MAP.md`, or if it exists, update it **in place**: keep every still-accurate line, fix or delete stale ones, add what changed.

## Purpose

The map is for **discovery**: it lets any AI agent or editor find things fast: where a feature lives, what each module holds, how a flow moves through files, which ready-made script to run. The instruction files (`copilot-instructions.md` and `.github/instructions/*.instructions.md`) are for **making changes**: conventions, rules, commands. The two must not overlap.

- **Never repeat instructions.** No conventions, "must/never/always" rules, naming rules, code style, commands, definition of done, or layer rules. If a sentence would fit in an instruction file, it does not belong here; link to the file instead.
- The map says **what exists, where it is, and why it exists**. If a fact is found faster with `ls`/`grep` than by reading the map, leave it out and give the path instead.

## Hard rules

- **Cap: 250 lines** (~3-4k tokens). Prune on every update; never grow past the cap.
- **Path-anchored.** Every claim names a real path in backticks (`app/api/v1/router.py`). Before writing, list the real tree and verify each path exists. Anything not built yet is marked `planned` on that line and never described as present. Never invent features, endpoints, integrations, scripts, or domain entities.
- **No implementation detail.** Describe modules, responsibilities, flows, and decisions, never individual functions or classes.
- **Plain text and tables.** No Mermaid by default; use numbered file-path chains for flows. At most one small diagram, only if text cannot convey the flow.
- **Omit empty sections.** Never write "N/A".
- **Front matter**, updated on every edit:

```yaml
---
verified_commit: <output of `git rev-parse --short HEAD`>
verified_date: <YYYY-MM-DD>
---
```

## Sections (include a section only if it has real content)

1. **What this is** (≤ 8 lines): what the system does, the problem it solves, non-goals, what is inside vs. outside the system boundary.
2. **Where to find things**: a lookup table `Looking for…` | `Go to`. Cover what an agent most often hunts for: routes and routers, request/response schemas, models and migrations, business logic per domain, config/settings, error types, response helpers, logging, DB session setup, tests, Docker/CI, scripts.
3. **Module index**: table `path` | what lives here | depends on. One row per package/module that exists today (and `planned` ones marked). Ownership boundaries must be unambiguous: say who owns each piece of data.
4. **Key flows**: a numbered chain of files per important flow (request lifecycle, auth, persistence, background work, external calls), naming where validation, business logic, the transaction commit, and error mapping happen.
5. **Domain model**: shared vocabulary, core entities and relationships, lifecycles and state transitions. No class-level docs.
6. **Essential scripts**: see below.
7. **External dependencies**: only significant ones (database, third-party APIs, auth provider, queue, storage, search, AI providers): why it exists and which module uses it.
8. **Configuration**: the two tiers and the file that defines each: environment variables (credentials and per-deployment values, defined in `app/core/config.py`, listed in `.env.sample`) vs. code constants (`app/core/constants.py`, exposed through `settings`). Name categories (secrets, feature flags, limits, runtime config), never values or secrets.
9. **Cross-cutting, where implemented**: one line per concern (auth, authorization, logging, error handling, validation, retries, caching, rate limiting, observability) giving only the owning path. No rules.
10. **Decisions & why**: one line per non-obvious architectural decision with its reason (link an ADR in `docs/adr/` if the repo has them). Mark a reversed decision as superseded instead of silently rewriting it.
11. **Extension recipes**: "to add X, touch these files in this order" (new endpoint, domain, migration, integration, script). Paths and order only; the rules for each file live in the instruction files.
12. **Read first / rarely changed**: the few files to read first, and files that rarely change or are risky to touch.

## Essential scripts (section 6)

Some scripts are needed for very essential or frequent changes (e.g. seeding data, backfills, migration helpers, health/smoke checks, repo-map check). List **only those**, not every file in `scripts/` and not one-offs, so an AI agent runs the existing script instead of writing its own.

| Script | What it does | Use it when | How to run |
| --- | --- | --- | --- |
| `scripts/<name>.py` | one line | the situation that calls for it | `uv run python scripts/<name>.py` and which constants at its top to edit |

- Read each script's docstring and `# --- Config ---` block to fill this accurately; do not guess.
- Scripts take constants, not CLI args, so "How to run" names the constants to edit.
- Add a script here when it is reusable for essential work; drop it when it is deleted or no longer essential.

## When the map must change

The trigger list lives in `.github/copilot-instructions.md` under **Repo map** (effect-based, applies to bug fixes too). Do not duplicate it here. `scripts/check_repo_map.py` enforces it.

## Finish

1. Set `verified_commit` / `verified_date`.
2. Run `uv run python scripts/check_repo_map.py` and fix any `path_missing`, size, or front-matter problem.
3. Report what you added, changed, and removed, in a few lines.
