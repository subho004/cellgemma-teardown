"""Smoke-test CellGemma on MLX (8-bit vs 4-bit) with one K562 MYC prompt; Phase 3 LM feasibility.

Run after convert_cellgemma_mlx.py with ``data/envs/mlx/bin/python scripts/lm_smoke_test.py``.
Per bit-width: greedy and sampled (T=0.7) generation, memory, speed, gene parsing; then
teacher-forced log-prob fidelity and top-200 Jaccard between 8-bit and 4-bit greedy.
Idempotent: finished runs are cached in data/cellgemma_lm_runs/.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(ROOT_DIR / "scripts"))

import cellgemma_lm as cg  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
RUN_DIR: Path = ROOT_DIR / "data" / "cellgemma_lm_runs"
RESULT_JSON: Path = ROOT_DIR / "audit" / "results" / "phase3_lm_smoke.json"
MODELS: dict[str, Path] = {"8bit": cg.MLX_8BIT_DIR, "4bit": cg.MLX_4BIT_DIR}
MODES: dict[str, float] = {"greedy": 0.0, "sampled": 0.7}  # name -> temperature
MAX_NEW_TOKENS: int = cg.MAX_NEW_TOKENS
CELL_IDX: int = 0
SEED: int = 0
REFERENCE_TOKENS: int = 400  # teacher-forced reference length (8-bit greedy prefix)
TOPK_JACCARD: int = 200
GENE_TOKEN_CHECK: tuple[str, ...] = (
    "MYC",
    "TP53",
    "GAPDH",
    "RPL13A",
    "MT-CO1",
    "KRTAP19-1",
)

logger = get_logger(__name__)


def jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa | sb else float("nan")


def ordered_genes(text: str, gene_set: set[str], signed: bool = True) -> list[str]:
    """Unique known genes in output order (first occurrence); optionally keep the +/- sign."""
    seen: dict[str, None] = {}
    for tok in text.split():
        if tok[:1] in "+-" and tok[1:].upper() in gene_set:
            seen.setdefault(
                tok[0] + tok[1:].upper() if signed else tok[1:].upper(), None
            )
    return list(seen)


def run_generation(
    bits: str, mode: str, prompt: str, gene_set: set[str], model, tok
) -> dict:
    path = RUN_DIR / f"{bits}_{mode}.json"
    if path.exists():
        return json.loads(path.read_text())
    res = cg.generate_residual_genes(
        prompt,
        model,
        tok,
        gene_set,
        temperature=MODES[mode],
        max_new_tokens=MAX_NEW_TOKENS,
        seed=SEED,
    )
    res["n_parsed_up"], res["n_parsed_down"] = len(res["up"]), len(res["down"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(res))
    tmp.replace(path)
    return res


def teacher_forced(
    bits: str, prompt: str, ref_ids: list[int], model, tok
) -> np.ndarray:
    path = RUN_DIR / f"{bits}_tf.npy"
    if path.exists():
        return np.load(path)
    lp = cg.teacher_forced_logprobs(model, tok, prompt, ref_ids)
    np.save(path, lp)
    return lp


def main() -> None:
    import mlx.core as mx

    start = time.perf_counter()
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    prompt, genes = cg.load_k562_example(CELL_IDX)
    gene_set = set(genes)
    log_event(
        logger,
        "lm.smoke",
        "ok",
        step="start",
        genes=len(genes),
        prompt_chars=len(prompt),
    )
    summary: dict = {}
    ref_ids: list[int] | None = None
    ref_path = RUN_DIR / "reference_ids.json"
    if ref_path.exists():
        ref_ids = json.loads(ref_path.read_text())
    for bits, mdir in MODELS.items():
        t0 = time.perf_counter()
        mx.reset_peak_memory()
        model, tok = cg.load_model(mdir)
        load_s = time.perf_counter() - t0
        rec: dict = {"load_s": load_s, "load_mem_gb": mx.get_active_memory() / 1024**3}
        if bits == "8bit":
            rec["gene_tokens"] = {
                g: tok.encode(g, add_special_tokens=False) for g in GENE_TOKEN_CHECK
            }
            rec["prompt_tokens"] = len(cg.encode_prompt(tok, prompt))
        for mode in MODES:
            r = run_generation(bits, mode, prompt, gene_set, model, tok)
            rec[mode] = {
                k: v
                for k, v in r.items()
                if k not in ("token_ids", "up", "down", "text")
            }
            rec[mode]["text_head"], rec[mode]["text_tail"] = (
                r["text"][:300],
                r["text"][-300:],
            )
            rec[mode]["ranked"] = r["up"] + r["down"]
            rec[mode]["up"], rec[mode]["down"] = r["up"], r["down"]
            if bits == "8bit" and mode == "greedy" and ref_ids is None:
                ref_ids = r["token_ids"][:REFERENCE_TOKENS]
                ref_path.write_text(json.dumps(ref_ids))
        rec["tf_logprobs"] = teacher_forced(
            bits, prompt, ref_ids or [], model, tok
        ).tolist()
        summary[bits] = rec
        del model
        mx.clear_cache()
    lp8, lp4 = (
        np.array(summary["8bit"]["tf_logprobs"]),
        np.array(summary["4bit"]["tf_logprobs"]),
    )
    summary["fidelity"] = {
        "ref_tokens": len(lp8),
        "mean_logprob_8bit": float(lp8.mean()),
        "mean_logprob_4bit": float(lp4.mean()),
        "mean_abs_diff": float(np.abs(lp8 - lp4).mean()),
        "corr": float(np.corrcoef(lp8, lp4)[0, 1]),
    }
    texts = {
        f"{b}_{m}": json.loads((RUN_DIR / f"{b}_{m}.json").read_text())["text"]
        for b in MODELS
        for m in MODES
    }
    top = {
        k: ordered_genes(t, gene_set, signed=False)[:TOPK_JACCARD]
        for k, t in texts.items()
    }
    tops = {
        k: ordered_genes(t, gene_set, signed=True)[:TOPK_JACCARD]
        for k, t in texts.items()
    }
    pairs = [
        ("8bit_greedy", "4bit_greedy"),
        ("8bit_sampled", "4bit_sampled"),
        ("8bit_greedy", "8bit_sampled"),
        ("4bit_greedy", "4bit_sampled"),
    ]
    summary["jaccard_top200"] = {
        f"{a}__{b}": {
            "gene": jaccard(top[a], top[b]),
            "signed": jaccard(tops[a], tops[b]),
        }
        for a, b in pairs
    }
    summary["output_stats"] = {}
    for k, t in texts.items():
        toks = t.split()
        known = [x for x in toks if x[:1] in "+-" and x[1:].upper() in gene_set]
        summary["output_stats"][k] = {
            "tokens_whitespace": len(toks),
            "known_signed": len(known),
            "unique_genes": len({x[1:].upper() for x in known}),
            "unique_signed": len(set(known)),
            "frac_up": sum(x[0] == "+" for x in known) / max(len(known), 1),
        }
    for b in MODELS:
        summary[b]["tf_logprobs"] = None
    RESULT_JSON.write_text(json.dumps(summary, indent=1))
    log_event(
        logger, "lm.smoke", "ok", dur_ms=int((time.perf_counter() - start) * 1000)
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=lm.smoke outcome=error reason=unhandled")
        sys.exit(1)
