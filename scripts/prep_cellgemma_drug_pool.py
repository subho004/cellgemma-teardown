"""Pick the A549 drug pool and write control/baseline inputs for CellGemma drug generations.

Writes data/generations/ldo_pool.json: 40 seeded-random A549 drugs with SMILES and
the 0.5 uM profile available in the reduced Tahoe data. Run: uv run python scripts/prep_cellgemma_drug_pool.py
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

from reversal_baselines import CONC, DRUG_META, load_conditions  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
LINE: str = "A549"  # the only Tahoe control cells shipped with CellGemma are A549
POOL_SIZE: int = 40
SEED: int = 0
OUT_PATH: Path = ROOT_DIR / "data" / "generations" / "ldo_pool.json"

logger = get_logger(__name__)


def main() -> None:
    cond, _ = load_conditions()
    sel = cond[(cond.Cell_Name_Vevo == LINE) & np.isclose(cond.concentration, CONC, atol=1e-4)]
    meta = pd.read_parquet(DRUG_META).drop_duplicates("drug").set_index("drug")
    drugs = sorted(d for d in sel.drug.unique() if d in meta.index and isinstance(meta.loc[d, "canonical_smiles"], str))
    pool = sorted(np.random.default_rng(SEED).choice(drugs, POOL_SIZE, replace=False).tolist())
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out = [{"drug": d, "smiles": meta.loc[d, "canonical_smiles"], "moa": meta.loc[d, "moa-fine"]} for d in pool]
    tmp = OUT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({"line": LINE, "conc": CONC, "pool": out}, indent=1))
    tmp.replace(OUT_PATH)
    log_event(logger, "ldo.pool", "ok", line=LINE, available=len(drugs), pool=len(pool))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=ldo.pool outcome=error reason=unhandled")
        sys.exit(1)
