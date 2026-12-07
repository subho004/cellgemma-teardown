"""Convert official CellGemma safetensors to MLX 8-bit and 4-bit; run after fetch_cellgemma_lm.py.

Run with the throwaway env: ``data/envs/mlx/bin/python scripts/convert_cellgemma_mlx.py``.
Idempotent: a target dir that already holds model.safetensors.index.json is skipped.
Writes data/cellgemma_mlx/{8bit,4bit}/ and a PROVENANCE.txt next to each.
"""

import sys
import time
from importlib import metadata
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
SRC_DIR: Path = ROOT_DIR / "data" / "cellgemma_lm"
OUT_ROOT: Path = ROOT_DIR / "data" / "cellgemma_mlx"
BITS_TO_BUILD: tuple[int, ...] = (8, 4)
GROUP_SIZE: int = 64

logger = get_logger(__name__)


def convert_one(bits: int) -> None:
    from mlx_lm import convert

    out = OUT_ROOT / f"{bits}bit"
    if (out / "model.safetensors.index.json").exists() or (
        out / "model.safetensors"
    ).exists():
        log_event(logger, "cellgemma.convert", "ok", bits=bits, step="skip_existing")
        return
    start = time.perf_counter()
    convert(
        str(SRC_DIR),
        mlx_path=str(out),
        quantize=True,
        q_group_size=GROUP_SIZE,
        q_bits=bits,
    )
    revision = (SRC_DIR / "REVISION.txt").read_text().strip()
    (out / "PROVENANCE.txt").write_text(
        f"source: {revision}\nmlx-lm {metadata.version('mlx-lm')} mlx {metadata.version('mlx')}\n"
        f"bits={bits} group_size={GROUP_SIZE}\nlicense: apache-2.0 (google/cellgemma-e4b)\n"
    )
    size_gb = sum(p.stat().st_size for p in out.glob("*.safetensors")) / 1024**3
    log_event(
        logger,
        "cellgemma.convert",
        "ok",
        bits=bits,
        size_gb=round(size_gb, 2),
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


def main() -> None:
    for bits in BITS_TO_BUILD:
        convert_one(bits)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=cellgemma.convert outcome=error reason=unhandled")
        sys.exit(1)
