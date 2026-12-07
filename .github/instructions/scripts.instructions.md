---
applyTo: "scripts/**/*.py"
---

# Script rules

Scripts exist to test things and do one-off or operational tasks. Optimise for "edit a value, press run".

- **Reuse before writing.** Check the repo map's **Essential scripts** section and `scripts/` first; run or extend an existing script instead of writing a new one.
- **Make it discoverable.** Start every script with a docstring whose first line says what it does and when to use it. If the script is reusable for essential or frequent work (seeding, backfills, migration helpers, smoke checks), add it to the map's **Essential scripts** table in the same change; one-offs stay out.
- **Constants, not args.** Put every tunable at the top as an `UPPER_SNAKE` module constant (ids, limits, file paths, `DRY_RUN`, ...). No `argparse`/`click`/`sys.argv`/`input()` unless explicitly asked. To change behavior, edit the constant.
- Group constants in one block under a `# --- Config ---` comment, typed (`LIMIT: int = 100`), each with a short comment where the meaning isn't obvious.
- Secrets, URLs, and DB settings come from `settings` (env), never from constants. Never hardcode credentials.
- Destructive or write scripts default to safe: `DRY_RUN: bool = True` logs what would change and touches nothing; flip the constant to apply. Scope writes explicitly (ids/filters in constants) and be idempotent, so a re-run is harmless.
- Put logic in small functions and a single `main()` (`async def main()` + `asyncio.run(main())` when using the DB/async code). Guard with `if __name__ == "__main__":`; nothing runs on import.
- Run from any cwd: add the repo root to `sys.path` before importing `app`/`utils` (mark those imports `# noqa: E402`). Must work as `uv run python scripts/<name>.py`.
- Reuse app code (services, repositories, `settings`, `get_logger`) instead of re-implementing it. Open DB sessions from the app sessionmaker, commit once, and dispose the engine at the end.
- Log with the project logger, never `print()`: one `log_event(...)` start line, one per meaningful step or batch (counts, not per-row spam), and a final line with `outcome` and `dur_ms`. Wrap `main()` so a failure logs once with the stack trace and exits non-zero (`sys.exit(1)`).
- Name files `snake_case` after the action (`backfill_user_roles.py`, `check_health.py`). Keep test/exploration scripts in `scripts/`, not `tests/`; delete or clean up anything they create.

```python
"""Backfill default roles for users created before roles existed."""

import asyncio
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
DRY_RUN: bool = True  # False to apply changes
BATCH_SIZE: int = 500
DEFAULT_ROLE: str = "member"

logger = get_logger(__name__)


async def main() -> None:
    start = time.perf_counter()
    log_event(
        logger, "roles.backfill", "ok", dry_run=DRY_RUN, batch=BATCH_SIZE, step="start"
    )
    ...  # one set-based query/update per batch
    log_event(
        logger,
        "roles.backfill",
        "ok",
        dry_run=DRY_RUN,
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    asyncio.run(main())
```
