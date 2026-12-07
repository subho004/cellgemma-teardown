"""Extra real CellGemma generations for Phase 4 (more coverage), resumable.

Run with the MLX env: data/envs/mlx/bin/python scripts/generate_cellgemma_extra.py
Jobs run one after another in JOBS order (one model in memory at a time). Each job
appends to data/generations/<tag>_mlx8bit.jsonl and skips records already there.
Same prompt, baseline and decoding settings as generate_cellgemma_outputs.py.
Combination prompts follow the README: one full `Gene knockdown:` entry per gene
(joined by a single newline; the README does not specify the separator).
"""

import json
import sys
import time
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Job:
    tag: str  # output file stem (also the dataset tag)
    pseudobulk: str
    kind: str  # "extra_singles" | "combos" | "sampled"
    count: int  # perturbations to add (0 = all)
    seeds: tuple[int, ...] = ()  # temperature-0.7 seeds (sampled jobs only)


# --- Config ---
JOBS: tuple[Job, ...] = (
    # done (30 extra each); kept out because the pick is re-drawn from what remains on each run
    # Job("adamson", "adamson.npz", "extra_singles", 30),
    # done (30 extra each); kept out because the pick is re-drawn from what remains on each run
    # Job("replogle", "replogle_k562_essential.npz", "extra_singles", 30),
    Job("norman_combos", "norman.npz", "combos", 0),
    Job("adamson", "adamson.npz", "sampled", 35, seeds=(1, 2)),
)
DECODER_NAME: str = "k562"
QUANT_TAG: str = "mlx8bit"
OUT_DIR: Path = ROOT_DIR / "data" / "generations"
TEMPERATURE: float = 0.7
MAX_NEW_TOKENS: int = 8192
SELECT_SEED: int = 0  # reproducible choice of the extra perturbations

logger = get_logger(__name__)


def done_keys(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    return {
        (r["pert"], r["sample_id"])
        for r in (json.loads(x) for x in path.read_text().splitlines() if x.strip())
    }


def plan_job(
    job: Job, perts: list[str], kg: dict[str, str], out: Path
) -> list[tuple[str, int, float, int]]:
    """Return (pert, sample_id, temperature, seed) tuples still to run."""
    finished = done_keys(out)
    done_perts = {p for p, sid in finished if sid == 0}
    if job.kind == "extra_singles":
        pool = sorted(p for p in perts if p in kg and p not in done_perts)
        rng = np.random.default_rng(SELECT_SEED)
        pick = sorted(
            rng.choice(pool, size=min(job.count, len(pool)), replace=False).tolist()
        )
        return [(p, 0, 0.0, 0) for p in pick]
    if job.kind == "combos":
        combos = [p for p in perts if "_" in p and all(g in kg for g in p.split("_"))]
        return [(p, 0, 0.0, 0) for p in combos]
    greedy = sorted(done_perts)[: job.count]  # perts already run greedy
    return [(p, 1000 + s, TEMPERATURE, s) for p in greedy for s in job.seeds]


def prompt_text(pert: str, kg: dict[str, str]) -> str:
    return "\n".join(f"Gene knockdown: {kg[g].strip()}" for g in pert.split("_"))


def main() -> None:
    start = time.perf_counter()
    kg = {
        k.upper(): v
        for k, v in json.loads((DATA_DIR / "kg_sentences.json").read_text()).items()
    }
    md_raw = json.loads(
        (DATA_DIR / "decoders" / DECODER_NAME / "mean_delta_global.json").read_text()
    )
    md = {k.upper(): float(v) for k, v in md_raw.items()}
    model = tokenizer = None
    for job in JOBS:
        z = dict(
            np.load(
                ROOT_DIR / "data" / "pseudobulk" / job.pseudobulk, allow_pickle=True
            ).items()
        )
        genes = [str(g) for g in z["genes"]]
        gene_set = set(genes)
        ctrl = z["control_mean"].astype(np.float32)
        baseline = np.maximum(
            0.0, ctrl + np.array([md.get(g, 0.0) for g in genes], dtype=np.float32)
        )
        perts = [str(p) for p in z["pert_names"]]
        out = OUT_DIR / f"{job.tag}_{QUANT_TAG}.jsonl"
        todo = plan_job(job, perts, kg, out)
        finished = done_keys(out)
        todo = [x for x in todo if (x[0], x[1]) not in finished]
        log_event(
            logger,
            "extra.generate",
            "ok",
            step="job_start",
            target=job.tag,
            kind=job.kind,
            todo=len(todo),
        )
        if todo and model is None:
            model, tokenizer = load_model(MLX_8BIT_DIR)
        for pert, sample_id, temp, seed in todo:
            prompt = build_prompt(prompt_text(pert, kg), genes, ctrl, baseline)
            res = generate_residual_genes(
                prompt,
                model,
                tokenizer,
                gene_set,
                temperature=temp,
                max_new_tokens=MAX_NEW_TOKENS,
                seed=seed,
            )
            rec = {
                "dataset": job.tag,
                "pert": pert,
                "sample_id": sample_id,
                "temperature": temp,
                "seed": seed,
                "model": QUANT_TAG,
                "text": res["text"],
                "n_up": len(res["up"]),
                "n_down": len(res["down"]),
                "generated_tokens": res["generated_tokens"],
                "finish_reason": res["finish_reason"],
                "tps": res["generation_tps"],
                "wall_s": res["wall_s"],
                "peak_gb": res["peak_memory_gb"],
            }
            with out.open("a") as fh:
                fh.write(json.dumps(rec) + "\n")
    log_event(
        logger,
        "extra.generate",
        "ok",
        step="all_done",
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=extra.generate outcome=error reason=unhandled")
        sys.exit(1)
