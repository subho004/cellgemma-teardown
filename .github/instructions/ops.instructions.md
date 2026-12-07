---
applyTo: "Dockerfile,docker-compose.yml,main.py,app/core/**/*.py,.github/workflows/**,.pre-commit-config.yaml"
---

# Logging, runtime & deployment

## App lifecycle
- Use `lifespan` (asynccontextmanager) for startup/shutdown; `@app.on_event` is deprecated. Open and close the engine, pools, and HTTP clients there — never at import time.
- Configure logging inside `create_app()`/lifespan, not at module import.

## Logging (auditable & explainable)
- One log line per step: a single terse `key=value` line carrying all the context, not a series of chatty lines. Emit it once, at the end of the operation, when the outcome is known. Add a separate start line only for long-running jobs.
- Message = fixed `key=value` pairs, snake_case field names, no prose. Lazy `%s` args, never f-strings.
- Every line that records an action carries these fields (omit only if truly n/a):
  `req` (request id) · `actor` (user/service id, never email) · `action` (`noun.verb`, e.g. `order.create`) · `target` (`type:id`) · `outcome` (`ok`|`denied`|`rejected`|`error`) · `reason` (stable machine code, required unless `ok`) · `dur_ms`.
  Add decision inputs and result sizes that explain the outcome (`rule=`, `plan=`, `rows=`, `attempt=`), never payloads.
- Auditable: always log state changes, auth events (login, token refresh, logout), authorization denials, permission/role changes, data exports, admin actions, and config changes. From the line alone you must be able to say who did what to what, when, and why it succeeded or failed.
- Explainable: a failure or denial line states the reason code and the deciding input (`reason=ownership_mismatch`, `reason=rate_limited limit=5/min`); a reader should not need to re-run the code to understand it.
- Levels: `info` = successful meaningful action; `warning` = expected refusal (`denied`/`rejected`, 4xx); `exception` = unexpected failure with stack trace (once, where it is handled — don't log and re-raise at every layer); `debug` = noisy detail.
- Keep values space-free (use ids, codes, numbers); quote only when unavoidable. Never log secrets, tokens, passwords, emails/PII, `Authorization`, cookies, or request/response bodies.
- Emit action lines with `log_event(logger, action, outcome, reason=..., **fields)` from `app/core/logging.py` so every module has the same shape; it picks the level from the outcome and quotes values only if they contain whitespace.
- Log events are plain text, never JSON: `key=value` pairs on stdout via `app/core/logging.py` (no log files, no JSON formatter).
- Add request-ID middleware: accept `X-Request-ID` or generate a UUID, store it in a `contextvars.ContextVar`, inject it as `req` into every record via a `logging.Filter`, and echo it in the response header and error bodies.

```python
logger.info(
    "action=order.create outcome=ok actor=%s target=order:%s rows=%d dur_ms=%d",
    user_id,
    order.id,
    len(items),
    elapsed_ms,
)
logger.warning(
    "action=order.cancel outcome=denied actor=%s target=order:%s reason=ownership_mismatch",
    user_id,
    order_id,
)
```

## Health
- `/api/v1/health` is liveness only (no dependency checks). Add `/api/v1/ready` that runs `SELECT 1` and returns 503 while starting or draining, so a DB blip drains the pod instead of restarting it.

## Outbound calls & background work
- Every outbound call has an explicit timeout. Retry only idempotent calls, with capped exponential backoff and jitter.
- `BackgroundTasks` only for short, loss-tolerant work. Durable or retryable work goes to a queue (arq/Celery/SQS).

## Docker
- Multi-stage build: builder runs `uv sync --locked --no-dev --no-editable`; runtime copies only `.venv` and app code.
- Pin the base image and uv by version (ideally digest) — never `:latest`. Run as a non-root user. Keep `.env*`, `.git`, `tests`, caches, `.venv` in `.dockerignore`.
- Exec-form `CMD` so uvicorn is PID 1 and gets SIGTERM; set `--timeout-graceful-shutdown`. One uvicorn process per container; scale with replicas. Behind a proxy pass `--proxy-headers` and `--forwarded-allow-ips`.
- Pass secrets at runtime, never as build `ARG`s.

## CI & hooks
- CI (`.github/workflows/ci.yml`) order: `uv sync --locked` → `uv lock --check` → `ruff check` + `ruff format --check` → `mypy` → `lint-imports` → `uv audit` → `pytest` → repo-map check (PRs) → then `docker build` once added. CI also runs weekly so new advisories surface without a code change.
- Pre-commit hooks are pinned by `rev`; keep the ruff `rev` equal to the locked ruff version. mypy runs via `uv run` so it sees the real dependencies.
