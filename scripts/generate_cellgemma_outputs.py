"""Generate real CellGemma Stage-1 outputs for pseudobulk perturbations (Phase 3, stage A).

Run with the MLX env: data/envs/mlx/bin/python scripts/generate_cellgemma_outputs.py
Appends one JSON line per (perturbation, sample) to data/generations/*.jsonl and
skips records already present, so it can be interrupted and resumed safely.
Scoring happens separately in analyze_benchmark.py (project env).
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

from cellgemma_lm import (  # noqa: E402
    DATA_DIR,
    MLX_8BIT_DIR,
    build_prompt,
    generate_residual_genes,
    load_model,
)

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
PSEUDOBULK: Path = ROOT_DIR / "data" / "pseudobulk" / "norman.npz"
DATASET_TAG: str = "norman"
DECODER_NAME: str = "k562"  # supplies mean_delta_global (baseline)
MODEL_DIR: Path = MLX_8BIT_DIR
QUANT_TAG: str = "mlx8bit"
OUT_DIR: Path = ROOT_DIR / "data" / "generations"
SAMPLED_SEEDS: tuple[int, ...] = ()  # temperature-0.7 samples per perturbation
TEMPERATURE: float = 0.7
INCLUDE_GREEDY: bool = True  # one greedy run (temperature 0) per perturbation
MAX_NEW_TOKENS: int = 8192
MAX_PERTS: int = 45  # 0 = all perturbations; set small for a quick trial

logger = get_logger(__name__)


def load_inputs() -> tuple[dict[str, np.ndarray], dict[str, str], dict[str, float]]:
    z = {k: v for k, v in np.load(PSEUDOBULK, allow_pickle=True).items()}
    kg = json.loads((DATA_DIR / "kg_sentences.json").read_text())
    md_raw = json.loads(
        (DATA_DIR / "decoders" / DECODER_NAME / "mean_delta_global.json").read_text()
    )
    return z, {k.upper(): v for k, v in kg.items()}, {k.upper(): float(v) for k, v in md_raw.items()}


def done_keys(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    keys = set()
    for line in path.read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            keys.add((rec["pert"], rec["sample_id"]))
    return keys


def main() -> None:
    start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{DATASET_TAG}_{QUANT_TAG}.jsonl"
    z, kg, md = load_inputs()
    genes = [str(g) for g in z["genes"]]
    gene_set = set(genes)
    ctrl = z["control_mean"].astype(np.float32)
    mean_vec = np.array([md.get(g, 0.0) for g in genes], dtype=np.float32)
    baseline = np.maximum(0.0, ctrl + mean_vec)
    perts = [str(p) for p in z["pert_names"]]
    perts = [p for p in perts if p in kg]  # combos and non-genes have no sentence
    if MAX_PERTS:
        perts = perts[:MAX_PERTS]
    plan = [(p, 1000 + s, TEMPERATURE, s) for p in perts for s in SAMPLED_SEEDS]
    if INCLUDE_GREEDY:
        plan += [(p, 0, 0.0, 0) for p in perts]
    finished = done_keys(out_path)
    todo = [x for x in plan if (x[0], x[1]) not in finished]
    log_event(logger, "cellgemma.generate_batch", "ok", step="start", total=len(plan), todo=len(todo), model=QUANT_TAG)
    model, tokenizer = load_model(MODEL_DIR)
    for pert, sample_id, temp, seed in todo:
        if pert not in kg:
            log_event(logger, "cellgemma.generate_batch", "rejected", reason="no_kg_sentence", target=pert)
            continue
        prompt = build_prompt(f"Gene knockdown: {kg[pert].strip()}", genes, ctrl, baseline)
        res = generate_residual_genes(
            prompt, model, tokenizer, gene_set, temperature=temp,
            max_new_tokens=MAX_NEW_TOKENS, seed=seed,
        )
        rec = {
            "dataset": DATASET_TAG, "pert": pert, "sample_id": sample_id,
            "temperature": temp, "seed": seed, "model": QUANT_TAG,
            "text": res["text"], "n_up": len(res["up"]), "n_down": len(res["down"]),
            "generated_tokens": res["generated_tokens"],
            "finish_reason": res["finish_reason"], "tps": res["generation_tps"],
            "wall_s": res["wall_s"], "peak_gb": res["peak_memory_gb"],
        }
        with out_path.open("a") as fh:  # one line per record: safe to resume
            fh.write(json.dumps(rec) + "\n")
    log_event(logger, "cellgemma.generate_batch", "ok", written=len(todo),
              dur_ms=int((time.perf_counter() - start) * 1000))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=cellgemma.generate_batch outcome=error reason=unhandled")
        sys.exit(1)
