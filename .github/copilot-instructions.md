# Backend Engineering Guide

FastAPI + async SQLAlchemy 2 + Pydantic v2 backend template. Python 3.14, managed with `uv`.
Match existing patterns. This file holds the rules that apply everywhere; path-specific rules
live in `.github/instructions/` (see **Scoped rules**).

## Working agreement

- State assumptions; if a request is ambiguous, ask or present options instead of guessing.
- Surgical changes: touch only what the task needs. Flag smells in adjacent code, don't silently fix them.
- Build only what's asked (YAGNI). Logic used in ≥ 2 places goes in `utils/` or a shared service (DRY).
- Turn vague tasks into verifiable ones ("fix the bug" → reproduce, fix, re-run). Loop until verified.
- Don't add a dependency without need: `uv add <pkg>` (or `uv add --dev`). Never `pip install`; never edit `uv.lock` by hand.

## Research & tools

Don't rely on memorized knowledge for decisions; library APIs, security guidance, and "best practice" go stale. Verify first, then build the proven option.

- **Search before choosing.** For any non-trivial decision (new library, pattern, architecture, security-sensitive code, performance fix, unfamiliar error), web-search current sources: official docs and changelogs first, then maintainers' issues/discussions, well-regarded forums (Stack Overflow, Reddit, GitHub Discussions), engineering blogs, and papers/standards (OWASP, RFCs). Prefer approaches with a track record in production over novel ones.
- **Fetch, don't recall.** Read the page rather than trusting a search snippet. Check the date and the version it applies to; ignore advice that predates the versions in `uv.lock`. Cross-check anything important against a second independent source.
- **Use every tool that fits.** Run the code, tests, linters, `uv audit`, a REPL, `EXPLAIN`, the browser/Chrome tools, and existing `scripts/` to confirm behavior instead of assuming it.
- **Delegate when it pays off.** Use sub-agents for independent work: parallel research on competing options, wide codebase searches, an independent review of your own diff. Give each a precise question, and treat their answers as unverified until checked against code or a fetched source. Don't spawn agents for small, single-file tasks.
- **Report what was verified.** In the summary, say what you looked up and what you took on trust. If you could not verify something, say so; don't present memory as fact.
- Record a decision that future changes depend on in the commit body or PR description (the why and the source), not in code comments.

## Commits

- After finishing a change (checks pass), commit it: one focused commit per logical change, short imperative subject, body only if the why isn't obvious.
- **No `Co-Authored-By` trailer and no tool/AI attribution lines** (e.g. "Generated with ...") in commit messages or PR descriptions, whatever the tool's defaults say.
- Allowed trailer: `Map-Impact: none - <reason>` (see **Repo map**). Never use `--no-verify` to skip the hooks; fix the failure instead.
- Work and commit directly on the current branch (normally `main`). Don't create a new branch, open a PR, or push unless asked.
- Don't force-push or amend/rewrite existing commits unless asked.

## Commands

```bash
uv sync                                  # create .venv + install locked deps (incl. dev)
uv run uvicorn main:app --reload         # run (entrypoint: main:app at repo root)
uv run ruff check . && uv run ruff format --check .
uv run mypy --explicit-package-bases .   # app/ is a namespace package (no __init__.py)
uv run lint-imports                      # layer contracts (import-linter, pyproject.toml)
uv audit --locked --preview-features audit-command   # dependency vulnerabilities (uv >= 0.13; also runs in CI)
uv run pytest -v                         # unit/integration/API (default; excludes e2e)
uv run pytest -m e2e                     # e2e against the running stack
pre-commit install                       # enable hooks (ruff, ruff-format, mypy, import-linter, repo-map)
docker compose up --build                # run via Docker
```

**Definition of done**: `uv lock --check`, `ruff check`, `ruff format --check`, `mypy`, `lint-imports`, and `pytest` all pass
with no new suppressions, and new/changed behavior has pytest tests (plus e2e / Chrome checks when the change type needs them — see `tests.instructions.md`). Fix root causes; don't silence warnings.

## Layout & layers

```
main.py            # create_app() factory + uvicorn runner
app/api/v1/        # router.py aggregator: mounts each domain router under /api/v1 (health.py lives here)
app/domains/<d>/   # one folder per business domain (users, orders, ...): everything for that domain
app/core/          # config.py, exceptions.py, logging.py (cross-cutting, no domain logic)
app/db/            # async engine / session / Base
utils/             # pure, stateless helpers (used by ≥ 2 domains)
tests/             # mirrors the source tree (tests/domains/<d>/)
scripts/           # one-off / ops scripts: constants at top, no CLI args
```

Structure is **domain-first**: group by business domain, then layer inside it. Never add top-level
`app/services/`, `app/repositories/`, `app/schemas/`, or `app/models/` folders.

```
app/domains/user/
├── router.py        # HTTP: parse input, call service, respond
├── dependencies.py  # Depends() wiring: session -> repository -> service
├── schemas.py       # Pydantic *Create/*Update/*Response
├── service.py       # use cases, owns the transaction
├── repository.py    # all DB access for this domain
├── models.py        # SQLAlchemy ORM models
├── exceptions.py    # domain AppError subclasses (only when needed)
└── helpers.py       # helpers used only by this domain (only when needed)
```

Namespace packages (no `__init__.py`). Create only the files a domain needs (YAGNI); a domain with no
DB has no `repository.py` or `models.py`.

| Layer (file in a domain) | Does                               | Never                                   |
| ------------------------ | ---------------------------------- | --------------------------------------- |
| `router.py`              | parse input, call service, respond | DB queries, business logic              |
| `service.py`             | orchestrate use cases, commit      | `Request`/`Response` objects            |
| `repository.py`          | ORM queries, `add`/`flush`         | commit, business rules, HTTP concerns   |
| `schemas.py`             | Pydantic I/O models                | ORM models, repository/service imports  |
| `utils/`                 | pure stateless helpers             | state, DB, HTTP, I/O                    |

- Dependency direction inside a domain: `router → service → repository → models`. `app/api/v1/router.py` imports domain routers; nothing in `app/domains/` imports `app.api`. Both are enforced by `lint-imports`.
- **Cross-domain calls go through the other domain's `service` only.** Never import another domain's `repository` or `models` (use a foreign key by id, not a relationship across domains). Avoid cycles: if two domains need each other, extract the shared piece into a third domain or `utils/`.
- Services and repositories are classes with dependencies injected via `__init__`; wire them with `Depends()` in the domain's `dependencies.py`. Never instantiate dependencies inline or create sessions inside a service.
- Prefer composition over inheritance. When a domain file outgrows ~300 lines, turn that file into a folder of the same name (`service.py` → `service/` with a `user_service.py` facade and one file per use case; see `services.instructions.md`). Split a domain only when it holds two distinct business concepts. Functions ≤ ~30 lines, one responsibility.
- Shared code: stateless and used by ≥ 2 domains → `utils/`; config/logging/errors → `app/core/`; session/engine → `app/db/`. Anything that needs the session, settings, or a repository is a service, not a util.

## Code style

- Full type annotations (mypy `strict`). Avoid `Any`; if unavoidable, `# type: ignore[code]` with a reason.
- Descriptive names (`get_user_by_email`, not `get_user`). Python 3.14 syntax: `X | None`, `class Foo[T]`.
- Use `Annotated[T, Depends(fn)]` for dependencies; alias reusable ones (`DbSession = Annotated[AsyncSession, Depends(get_db)]`).
- `async def` only when everything inside is awaited. Blocking calls (`requests`, `boto3`, `psycopg2`, file I/O, CPU work) go in a plain `def` or `anyio.to_thread.run_sync`. For new outbound HTTP use async `httpx` with an explicit timeout.
- Use `app.core.logging.get_logger`, never `print()`. One terse `key=value` line per step with `req`/`actor`/`action`/`target`/`outcome`/`reason`/`dur_ms` (see `ops.instructions.md`); lazy `%s` formatting; `logger.exception()` in `except` blocks. Never log secrets, tokens, passwords, PII, or request bodies.
- Handle exceptions narrowly (no blind `except Exception`); re-raise with context (`raise X from exc`).
- Config only via `from app.core.config import settings`; no hardcoded secrets, URLs, or env-specific values. Two tiers:
  - **`.env`** holds credentials and per-deployment values only (`DATABASE_URL`, secrets, `ENV`, `DEBUG`, `CORS_ORIGINS`). Keep it minimal; do not add an env var for a non-credential knob.
  - **`app/core/constants.py`** holds everything else as `UPPER_SNAKE: Final` constants: app name, host/port, limits, counters, page sizes, timeouts, pool sizes, token TTLs. Expose each through a read-only property on `Settings` (so env vars cannot override it); feature code imports `settings`, never `constants` or `os.environ`.
- Naming: files `snake_case`; domain folders singular (`user`, `order_item`) with fixed file names by role (`router.py`, `service.py`, ...), URL segments plural (`/users`); schemas suffixed `Create`/`Update`/`Response`/`InDB`; tables plural `snake_case`; PK always `id`; constraint names use `ix_`/`uq_`/`fk_`/`ck_`/`pk_` prefixes (enforced by the `MetaData` naming convention).

## Non-negotiables (details in `security.instructions.md`)

- All SQL goes through the ORM; `text()` only with bound parameters.
- Every non-public route has an authorization dependency and checks object ownership; user identity comes from the verified token, never the request body.
- Request schemas use `extra="forbid"`; never return ORM objects directly — use `*Response` schemas.
- CORS: explicit origin list from settings; never `*` together with credentials.
- Error messages to clients come from `AppError` subclasses only (see `services.instructions.md`).

## Repo map

`.github/REPO_MAP.md` is for **discovery**: where things live, what each module holds, how flows move through files, and which essential scripts already exist. These instruction files are for **making changes** (rules, conventions, commands); the map never repeats them. Capped at 250 lines and anchored to real paths. Prompt: `.github/prompts/repo-map.prompt.md` (Claude Code: `/repo-map`).

- If it exists, read it before exploring source, then verify against the code (trust code over the map if they differ, and fix the map).
- Check its **Essential scripts** section (and `scripts/`) before writing a script; run an existing one instead of writing your own.
- If it does not exist, don't create it for trivial work. Create it with the first change that introduces a feature, subsystem, or integration: run the prompt, then continue.
- **The trigger is the effect of the diff, not the type of change.** A bug fix that does any of the following must update the map in the same change:
  - adds or removes a dependency (not a plain version bump)
  - adds a migration, or changes tables, columns, or indexes
  - changes the public API contract (route, path, request/response shape, status code)
  - adds a module, folder, or layer, or moves code across layers
  - changes a layer boundary, or an ownership boundary between modules
  - adds a config/env var, or changes Docker or CI
  - adds an external call (HTTP client, queue, cache, third-party SDK)
  - changes auth, transaction, or session behavior
- Otherwise (pure bug fix, refactor, rename, formatting, internal change, minor optimization) leave the map alone and add the commit trailer `Map-Impact: none - <reason>` when a gate asks for it.
- Before finishing any task, list which trigger above the diff hits (if any). Don't answer from memory: look at the diff.
- Edit in place, prune stale lines, keep `verified_commit` / `verified_date` current. Describe what/how/why, never individual functions or classes.
- Enforced by `scripts/check_repo_map.py` (pre-commit `commit-msg` hook and CI): it fails when contract files change, or files under `app/`, `utils/`, `alembic/`, `scripts/`, `main.py`, or workflows are added/deleted/renamed, without a map change or a `Map-Impact: none - <reason>` trailer. It also fails on missing paths, a missing front matter, or a map over the cap.

## Scoped rules

Copilot loads these automatically by path. Other tools: read the matching file before editing those paths.

| File (`.github/instructions/`) | Applies to |
| --- | --- |
| `api.instructions.md` | `app/api/**`, `app/domains/**/router.py`, `app/domains/**/schemas.py`, `utils/response.py` — routes, responses, URLs, pagination |
| `services.instructions.md` | `app/domains/**/service*`, `app/domains/**/repository*`, `app/core/exceptions.py` — transactions, errors, domain structure |
| `database.instructions.md` | `app/domains/**/models*`, `app/db/**`, `alembic/**` — ORM models, sessions, migrations |
| `security.instructions.md` | `app/**`, `main.py` — authn/authz, secrets, CORS, uploads, SSRF |
| `ops.instructions.md` | `Dockerfile`, `docker-compose.yml`, `main.py`, `app/core/**`, CI, pre-commit — logging, probes, deploy |
| `tests.instructions.md` | `tests/**` |
| `scripts.instructions.md` | `scripts/**` |

Tooling already enforces import order, `print()`, blind `except`, f-string logging, naming, banned
`HTTPException` imports, and annotations (see `[tool.ruff]` in `pyproject.toml`, `mypy.ini`) — don't restate or work around them.
