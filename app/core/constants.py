"""Code-based application constants.

Fixed configuration that does not change per deployment and is not a
credential: names, limits, counters, timeouts, sizes. These are NOT read
from the environment (see `.env.sample` for the small set that is).

Feature code never imports this module. Each constant is exposed through
`app.core.config.settings`, the single access point.
"""

from __future__ import annotations

from typing import Final

APP_NAME: Final[str] = "YOUR Backend"

# Local `python main.py` bind address. Docker/production pass --host/--port to uvicorn.
HOST: Final[str] = "127.0.0.1"
PORT: Final[int] = 8000
