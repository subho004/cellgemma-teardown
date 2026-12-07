"""Download the small non-LM files of google/cellgemma-e4b; run once for Phase 0.

Fetches README, config, 13 decoders, mean-delta files and sample controls.
Idempotent: files already present with the right size are skipped. LM weight
shards are skipped unless FETCH_LM_WEIGHTS is flipped (about 15.6 GB).
"""

import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
REPO_ID: str = "google/cellgemma-e4b"
DEST_DIR: Path = ROOT_DIR / "data" / "cellgemma"
FETCH_LM_WEIGHTS: bool = False  # True downloads the ~15.6 GB LM shards
SKIP_SUFFIXES: tuple[str, ...] = (".gitattributes",)

logger = get_logger(__name__)


def is_lm_shard(path: str) -> bool:
    return path.startswith("model") and path.endswith(".safetensors")


def main() -> None:
    start = time.perf_counter()
    api = HfApi()
    files = [
        f
        for f in api.list_repo_tree(REPO_ID, recursive=True)
        if hasattr(f, "size") and not f.path.endswith(SKIP_SUFFIXES)
    ]
    wanted = [f for f in files if FETCH_LM_WEIGHTS or not is_lm_shard(f.path)]
    log_event(
        logger,
        "cellgemma.fetch",
        "ok",
        step="start",
        files=len(wanted),
        lm=FETCH_LM_WEIGHTS,
    )
    done = skipped = 0
    for f in wanted:
        target = DEST_DIR / f.path
        if target.exists() and target.stat().st_size == f.size:
            skipped += 1
            continue
        hf_hub_download(REPO_ID, f.path, local_dir=DEST_DIR)
        done += 1
    log_event(
        logger,
        "cellgemma.fetch",
        "ok",
        downloaded=done,
        skipped=skipped,
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=cellgemma.fetch outcome=error reason=unhandled")
        sys.exit(1)
