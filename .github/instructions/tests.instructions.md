---
applyTo: "tests/**/*.py"
---

# Test rules

pytest is mandatory: every new or changed behavior ships with pytest tests, and the suite must pass before a task is done. Add e2e and Chrome-based checks on top when the kind of change calls for them (table below).

## Pytest (always)
- pytest + pytest-asyncio (`asyncio_mode = auto`). Files `test_*.py`, mirroring the source tree (`tests/domains/user/test_service.py`). Name tests after behavior (`test_create_user_returns_409_on_duplicate_email`).
- Bug fix → write the failing regression test first, then fix. New route/service/repo → test its success path and its main failure paths (validation, not-found, forbidden, conflict).
- Unit tests mock repositories. Integration tests use a real PostgreSQL (compose service or testcontainers), never SQLite; run migrations once per session.
- API tests use `httpx.AsyncClient(transport=ASGITransport(app=app))`. Override dependencies with `app.dependency_overrides` and clear them in teardown; don't patch globals.
- Target ≥ 80% coverage on services and repositories (`uv run pytest --cov=app`; add with `uv add --dev pytest-cov`).
- Tests are deterministic: no real network, no wall-clock sleeps, no reliance on test order.

## Pick the test types by what changed
| Change | Required tests |
| --- | --- |
| `utils/`, schemas, pure logic | unit (pytest) |
| Services | unit with mocked repos (pytest) |
| Repositories, models, migrations | integration on real Postgres (pytest) |
| Routes, dependencies, error handling | API tests via `ASGITransport` (pytest) |
| Auth, payments, multi-step or cross-layer flows | pytest **+ e2e** |
| CORS, cookies/redirects, `/docs` UI, anything a browser or frontend exercises | pytest **+ Chrome check** |
| Docker / config / startup changes | pytest + e2e smoke against the running stack |

## E2E (pytest, real stack)
- Mark with `@pytest.mark.e2e`. They hit a running app + real Postgres over HTTP (`docker compose up --build`), via `httpx` against `E2E_BASE_URL` from settings/env. Excluded from the default run; run with `uv run pytest -m e2e`.
- Cover full user journeys (register → login → act → verify state), not single endpoints. Keep them few and stable; push detail down to the lower layers.

## Chrome checks (browser extension)
- Use the Claude-in-Chrome tools when behavior is only visible in a browser: CORS preflights, cookie/redirect flows, the Swagger/ReDoc UI, or a frontend calling the API. Start the app locally first.
- Drive the flow, then confirm with console output (`read_console_messages`) and network calls (`read_network_requests`); record multi-step flows as a GIF with a meaningful name (e.g. `login_flow.gif`).
- These are verification, not a replacement for pytest: if the check finds a bug, add a pytest regression test for it. Never trigger `alert`/`confirm` dialogs; stop and ask if the browser stops responding after 2–3 attempts.

## Clean up (all test types)
- Leave no stale data. Clean up everything a test creates (DB rows, files, cache/queue entries, external resources, browser state) in fixtures (`yield` + cleanup, or a transaction/SAVEPOINT rollback per test), not at the end of the test body, so it runs even when assertions fail. The environment after a run must equal the environment before it.
