"""Fetch Tahoe-100M pseudobulk DE shards one at a time and reduce them to compact matrices.

Each raw shard (about 90 MB, long format) becomes data/tahoe/reduced/shard_XXXXX.npz
(conditions x genes, stat and log2FC as float16) plus a conditions CSV, then the raw
shard is deleted. Resumable and idempotent; stops if free disk falls under MIN_FREE_GB.
Run: uv run python scripts/fetch_tahoe_de.py
"""

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from huggingface_hub import hf_hub_download

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
REPO: str = "tahoebio/Tahoe-100M"
SHARD_PATH: str = "metadata/pseudobulk_differential_expression/train-{i:05d}-of-01026.parquet"
SHARDS: list[int] = sorted({i for k in range(12) for i in range(k * 84, min(k * 84 + 22, 1026))})
RAW_DIR: Path = ROOT_DIR / "data" / "tahoe" / "raw"
OUT_DIR: Path = ROOT_DIR / "data" / "tahoe" / "reduced"
MIN_FREE_GB: float = 8.0
KEY_COLS: list[str] = ["drug", "Cell_Name_Vevo", "concentration", "plate"]

logger = get_logger(__name__)


def reduce_shard(path: Path, genes: list[str] | None) -> tuple[list[str], pd.DataFrame, np.ndarray, np.ndarray]:
    df = pd.read_parquet(
        path,
        columns=["gene_name", "log2FoldChange", "stat", "n_cells_trt", "n_cells_ctrl", *KEY_COLS],
    )
    if genes is None:
        genes = sorted(df.gene_name.unique())
    index = pd.Index(genes)
    rows, stat_rows, lfc_rows = [], [], []
    for key, g in df.groupby(KEY_COLS, sort=True):
        g = g.drop_duplicates("gene_name").set_index("gene_name").reindex(index)
        stat_rows.append(g["stat"].fillna(0.0).to_numpy(np.float32))
        lfc_rows.append(g["log2FoldChange"].fillna(0.0).to_numpy(np.float32))
        rows.append({**dict(zip(KEY_COLS, key, strict=True)), "n_cells_trt": int(g["n_cells_trt"].dropna().iloc[0]) if g["n_cells_trt"].notna().any() else 0, "n_cells_ctrl": int(g["n_cells_ctrl"].dropna().iloc[0]) if g["n_cells_ctrl"].notna().any() else 0})
    return genes, pd.DataFrame(rows), np.clip(np.vstack(stat_rows), -6e4, 6e4).astype(np.float16), np.clip(np.vstack(lfc_rows), -6e4, 6e4).astype(np.float16)


def main() -> None:
    start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    genes_path = OUT_DIR / "genes.json"
    genes: list[str] | None = json.loads(genes_path.read_text()) if genes_path.exists() else None
    for i in SHARDS:
        out = OUT_DIR / f"shard_{i:05d}.npz"
        if out.exists():
            continue
        free_gb = shutil.disk_usage(ROOT_DIR).free / 1024**3
        if free_gb < MIN_FREE_GB:
            log_event(logger, "tahoe.fetch", "rejected", reason="low_disk", free_gb=round(free_gb, 1))
            break
        raw = Path(hf_hub_download(REPO, SHARD_PATH.format(i=i), repo_type="dataset", local_dir=str(RAW_DIR.parent)))
        genes, conds, stat, lfc = reduce_shard(raw, genes)
        if not genes_path.exists():
            tmp = genes_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(genes))
            tmp.replace(genes_path)
        tmp_npz = OUT_DIR / f"shard_{i:05d}.tmp.npz"
        np.savez_compressed(tmp_npz, stat=stat, lfc=lfc, **{c: conds[c].to_numpy() for c in conds.columns})
        tmp_npz.replace(out)
        raw.unlink()
        log_event(logger, "tahoe.fetch", "ok", target=i, conditions=len(conds), cells=",".join(map(str, conds.Cell_Name_Vevo.unique()[:3])))
    log_event(logger, "tahoe.fetch", "ok", dur_ms=int((time.perf_counter() - start) * 1000))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=tahoe.fetch outcome=error reason=unhandled")
        sys.exit(1)
