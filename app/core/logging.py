"""Structured logging utilities for the application.

Every log line is a single terse ``key=value`` record prefixed with the
request id (``req=``), so each step is auditable and explainable from the
line alone. Use :func:`log_event` for action records; plain
``logger.info("%s", ...)`` calls are fine for ad-hoc diagnostics.

Follow the project's logging rules: one line per step, no prints, and use
``logger.exception()`` (or ``log_event(..., exc_info=True)``) to attach
stack traces when catching.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Literal

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s req=%(req)s %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

NO_REQUEST_ID = "-"

# Set per request by middleware; read by `RequestIdFilter` for every record.
request_id_var: ContextVar[str] = ContextVar("request_id", default=NO_REQUEST_ID)

type Outcome = Literal["ok", "denied", "rejected", "error"]

_OUTCOME_LEVELS: dict[Outcome, int] = {
    "ok": logging.INFO,
    "denied": logging.WARNING,
    "rejected": logging.WARNING,
    "error": logging.ERROR,
}


class RequestIdFilter(logging.Filter):
    """Attach the current request id to every record as ``record.req``."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.req = request_id_var.get()
        return True


def configure_logging(level: int | str = logging.INFO) -> None:
    """Configure the root logger with a single stream handler.

    The handler is added only once (idempotent — avoids duplicate log
    lines), but the level is always (re)applied so callers can raise or
    lower verbosity after the first call.
    """

    root = logging.getLogger()
    root.setLevel(level)
    if root.handlers:
        return

    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT))
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a configured logger for ``name``.

    Ensures logging is configured, but never overrides a level already
    set by an explicit `configure_logging(level)` call.
    """

    if not logging.getLogger().handlers:
        configure_logging()
    return logging.getLogger(name)


def _format_value(value: object) -> str:
    """Render a field value; quote it only if it contains whitespace."""

    text = str(value)
    return repr(text) if any(ch.isspace() for ch in text) else text


def log_event(
    logger: logging.Logger,
    action: str,
    outcome: Outcome,
    *,
    reason: str | None = None,
    exc_info: bool = False,
    **fields: object,
) -> None:
    """Emit one ``key=value`` line describing a completed step.

    Level follows the outcome: ``ok`` → INFO, ``denied``/``rejected`` →
    WARNING, ``error`` → ERROR. Pass ``reason`` (a stable machine code) for
    every outcome except ``ok``. Common fields: ``actor``, ``target``
    (``type:id``), ``dur_ms``, ``rows``. Fields whose value is ``None`` are
    omitted. Never pass secrets, PII, or payloads.

    Set ``exc_info=True`` inside an ``except`` block to attach the stack
    trace (once, where the error is handled).
    """

    level = _OUTCOME_LEVELS[outcome]
    if not logger.isEnabledFor(level):
        return

    pairs: dict[str, object] = {"action": action, "outcome": outcome, "reason": reason}
    pairs.update(fields)
    shown = {key: value for key, value in pairs.items() if value is not None}
    message = " ".join(f"{key}={_format_value(value)}" for key, value in shown.items())
    logger.log(level, "%s", message, exc_info=exc_info, stacklevel=2)


__all__ = [
    "LOG_DATE_FORMAT",
    "LOG_FORMAT",
    "NO_REQUEST_ID",
    "Outcome",
    "RequestIdFilter",
    "configure_logging",
    "get_logger",
    "log_event",
    "request_id_var",
]
