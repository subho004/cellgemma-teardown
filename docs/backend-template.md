# Backend template setup (moved from the root README)

This repository is a draft FastAPI backend setup intended to be used as a reusable template.

Uses **Python 3.14.2** and [`uv`](https://docs.astral.sh/uv/) for fast, reproducible dependency management.

## Prerequisites

Install `uv` (see the [docs](https://docs.astral.sh/uv/getting-started/installation/)):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Setup

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock` (commit both). One command creates the venv with the right Python and installs everything, dev tools included:

```bash
uv sync
```

Manage dependencies with uv (never edit `uv.lock` by hand):

```bash
uv add <package>             # runtime dependency
uv add --dev <package>       # dev dependency
uv remove <package>
uv lock --upgrade            # refresh the lockfile
```

## Configuration

Two tiers, both read through `from app.core.config import settings`:

- **`.env`** (copy `.env.sample`): credentials and per-deployment values only (`DATABASE_URL`, `ENV`, `DEBUG`, `CORS_ORIGINS`).
- **`app/core/constants.py`**: everything else (app name, host/port, limits, counters, timeouts). Edit the constant, not the environment.

## Run the app

Start the FastAPI server with Uvicorn:

```bash
uv run uvicorn main:app --reload
```

Then hit the health check at `http://127.0.0.1:8000/` or `http://127.0.0.1:8000/health`.

> If your FastAPI app is located in a different module, update `main:app` accordingly.

## Test

```bash
uv run pytest -v        # unit / integration / API
uv run pytest -m e2e    # e2e against the running stack (docker compose up --build)
```

## Checks & hooks

```bash
pre-commit install            # one-time: installs pre-commit and commit-msg hooks
uv run lint-imports           # layer contracts
uv run python scripts/check_repo_map.py   # repo-map gate (runs on commit-msg and in CI)
```

The repo map (`.github/REPO_MAP.md`) is created by the `/repo-map` prompt on the first feature and must be updated when a change affects architecture. Opt out per commit with a trailer: `Map-Impact: none - <reason>`.

To require review on sensitive paths (`.github/REPO_MAP.md`, `.github/instructions/`, workflows, `pyproject.toml`, `Dockerfile`), add your own `.github/CODEOWNERS` with your team's handles; none is shipped because owners are specific to each project.

## Docker

Build and run the API with Docker Compose:

```bash
docker compose up --build
```

The image uses the `python:3.14.2-slim` base and installs locked, production-only dependencies with `uv sync --locked --no-dev`.

## Notes

- `uv run` syncs the env and executes commands inside the project environment automatically — no manual activation needed.
- For production deployments, replace `--reload` with a production-ready configuration.

## AI assistants & editors

All guidance lives in [`.github/copilot-instructions.md`](.github/copilot-instructions.md) (repo-wide) and [`.github/instructions/`](.github/instructions/) (path-scoped by `applyTo`, auto-loaded by Copilot; other tools are pointed to them from the main file). Each tool below has a thin pointer to it — edit only the canonical file.

| Tool | File |
| --- | --- |
| GitHub Copilot | `.github/copilot-instructions.md` (native) |
| Claude Code | `CLAUDE.md` |
| Codex, Amp, opencode, Junie, Zed, Windsurf, Cursor (and other `AGENTS.md` readers) | `AGENTS.md` |
| Gemini CLI | `GEMINI.md` |
| Cursor | `.cursor/rules/` |
| Windsurf | `.windsurf/rules/` |
| Cline | `.clinerules/` |
| Roo Code | `.roo/rules/` |
| Continue | `.continue/rules/` |
| Aider | `.aider.conf.yml` |
| JetBrains Junie | `.junie/guidelines.md` |
| Amazon Q Developer | `.amazonq/rules/` |
| Trae | `.trae/rules/` |
| Kiro | `.kiro/steering/` |
| Augment | `.augment/rules/` |
| Zed | `.rules` |
