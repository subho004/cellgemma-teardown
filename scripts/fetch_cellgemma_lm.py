"""Download the official google/cellgemma-e4b LM safetensors shards (15.5 GB); Phase 3 LM run.

Resumable via huggingface_hub (partial files resume). Checks free disk first and
records the repo revision hash to data/cellgemma_lm/REVISION.txt. Idempotent.
"""

import shutil
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from huggingface_hub import HfApi, snapshot_download  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
REPO_ID: str = "google/cellgemma-e4b"
DEST_DIR: Path = ROOT_DIR / "data" / "cellgemma_lm"
ALLOW_PATTERNS: tuple[str, ...] = (
    "model-*.safetensors",
    "model.safetensors.index.json",
    "config.json",
    "generation_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
)
MIN_FREE_AFTER_GB: float = 10.0  # keep at least this much free after download
GB: int = 1024**3

logger = get_logger(__name__)


def main() -> None:
    start = time.perf_counter()
    DEST_DIR.mkdir(parents=True, exist_ok=True)
    api = HfApi()
    info = api.model_info(REPO_ID, files_metadata=True)
    files = [
        s
        for s in info.siblings or []
        if any(_match(s.rfilename, p) for p in ALLOW_PATTERNS)
    ]
    total = sum(s.size or 0 for s in files)
    have = sum(
        (DEST_DIR / s.rfilename).stat().st_size
        for s in files
        if (DEST_DIR / s.rfilename).exists()
    )
    free = shutil.disk_usage(DEST_DIR).free
    log_event(
        logger,
        "cellgemma.lm_fetch",
        "ok",
        step="start",
        revision=info.sha,
        total_gb=round(total / GB, 2),
        have_gb=round(have / GB, 2),
        free_gb=round(free / GB, 1),
    )
    if free - (total - have) < MIN_FREE_AFTER_GB * GB:
        log_event(logger, "cellgemma.lm_fetch", "rejected", reason="disk_low")
        sys.exit(1)
    snapshot_download(
        REPO_ID,
        revision=info.sha,
        local_dir=DEST_DIR,
        allow_patterns=list(ALLOW_PATTERNS),
    )
    (DEST_DIR / "REVISION.txt").write_text(f"{REPO_ID} {info.sha}\n")
    log_event(
        logger,
        "cellgemma.lm_fetch",
        "ok",
        revision=info.sha,
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


def _match(name: str, pattern: str) -> bool:
    from fnmatch import fnmatch

    return fnmatch(name, pattern)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=cellgemma.lm_fetch outcome=error reason=unhandled")
        sys.exit(1)
