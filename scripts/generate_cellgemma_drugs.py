"""Generate real CellGemma outputs for A549 drug perturbations (leave-drug-out test, stage A).

Run with the MLX env: data/envs/mlx/bin/python scripts/generate_cellgemma_drugs.py
One greedy generation per pool drug, appended to data/generations/ldo_a549_mlx8bit.jsonl
(resumable). Source = mean of the 100 shipped A549 control cells; Mean Global =
max(0, control + tahoe mean_delta_global). Scoring: scripts/score_cellgemma_drugs.py.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

from cellgemma_lm import DATA_DIR, MLX_8BIT_DIR, build_prompt, generate_residual_genes, load_model  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
POOL_PATH: Path = ROOT_DIR / "data" / "generations" / "ldo_pool.json"
OUT_PATH: Path = ROOT_DIR / "data" / "generations" / "ldo_a549_mlx8bit.jsonl"
DECODER_NAME: str = "tahoe"
CONC_TEXT: str = "0.5 uM"
MAX_NEW_TOKENS: int = 8192

logger = get_logger(__name__)


def main() -> None:
    start = time.perf_counter()
    pool = json.loads(POOL_PATH.read_text())["pool"]
    z = json.loads((DATA_DIR / "controls_sample.json").read_text())["tahoe"]
    genes = [g.upper() for g in z["genes"]]
    ctrl = np.mean([c["expression"] for c in z["cells"]], axis=0).astype(np.float32)
    md = {k.upper(): float(v) for k, v in json.loads((DATA_DIR / "decoders" / DECODER_NAME / "mean_delta_global.json").read_text()).items()}
    baseline = np.maximum(0.0, ctrl + np.array([md[g] for g in genes], dtype=np.float32))
    done = {json.loads(line)["drug"] for line in OUT_PATH.read_text().splitlines() if line.strip()} if OUT_PATH.exists() else set()
    todo = [p for p in pool if p["drug"] not in done]
    log_event(logger, "ldo.generate", "ok", step="start", total=len(pool), todo=len(todo))
    model, tokenizer = load_model(MLX_8BIT_DIR)
    gene_set = set(genes)
    for p in todo:
        text = f"Drug name: {p['drug']}\nDrug SMILES: {p['smiles']}\nConcentration: {CONC_TEXT}"
        res = generate_residual_genes(build_prompt(text, genes, ctrl, baseline), model, tokenizer, gene_set, temperature=0.0, max_new_tokens=MAX_NEW_TOKENS, seed=0)
        rec = {"drug": p["drug"], "text": res["text"], "n_up": len(res["up"]), "n_down": len(res["down"]), "generated_tokens": res["generated_tokens"], "finish_reason": res["finish_reason"], "wall_s": res["wall_s"]}
        with OUT_PATH.open("a") as fh:
            fh.write(json.dumps(rec) + "\n")
    log_event(logger, "ldo.generate", "ok", written=len(todo), dur_ms=int((time.perf_counter() - start) * 1000))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=ldo.generate outcome=error reason=unhandled")
        sys.exit(1)
