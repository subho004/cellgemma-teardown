"""Reusable CellGemma LM helpers for Apple Silicon (MLX): prompt build, generate, parse.

Import from other scripts (``sys.path`` must include ``scripts/``) and run them with
the throwaway env ``data/envs/mlx/bin/python`` (mlx-lm is not a project dependency).
Main entry point: ``generate_residual_genes``.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
DATA_DIR: Path = ROOT_DIR / "data" / "cellgemma"
MLX_8BIT_DIR: Path = ROOT_DIR / "data" / "cellgemma_mlx" / "8bit"
MLX_4BIT_DIR: Path = ROOT_DIR / "data" / "cellgemma_mlx" / "4bit"
TEMPERATURE: float = 0.7  # README "evaluation setup"
TOP_K: int = 64  # from the official generation_config.json (HF generate applies it)
TOP_P: float = 0.95  # from the official generation_config.json
MAX_NEW_TOKENS: int = 8192
TOP_N_GENES: int = 1000
STOP_TOKENS: tuple[str, ...] = ("<turn|>",)  # plus tokenizer eos (id 1)
PREFILL_STEP: int = 512  # chunk size for teacher-forced prefill
PREAMBLE: str = (
    "Examine how the single-cell sample, captured in 'Source:', responds "
    "transcriptionally to the perturbation under the stated experimental "
    "conditions. You are given the dataset-wide average prediction in 'Mean "
    "Global prediction:' and you need to predict the residual from that mean "
    "to the true final expression."
)

logger = get_logger(__name__)


def top_genes(v: np.ndarray, genes: list[str], k: int = TOP_N_GENES) -> str:
    """Top-k genes with value > 0, highest first, as a space-joined sentence."""
    ranked = [genes[i] for i in np.argsort(v)[::-1] if v[i] > 0]
    return " ".join(ranked[:k])


def load_control_cell(
    dataset: str, cell_idx: int, controls_all: dict, mean_deltas: dict
):
    """Return (genes, control expression, mean-shift baseline) as in the README."""
    controls = controls_all[dataset]
    genes = [g.upper() for g in controls["genes"]]
    ctrl_expr = np.array(controls["cells"][cell_idx]["expression"], dtype=np.float32)
    md = {k.upper(): float(v) for k, v in mean_deltas.items()}
    mean_vec = np.array([md[g] for g in genes], dtype=np.float32)
    return genes, ctrl_expr, np.maximum(0.0, ctrl_expr + mean_vec)


def build_prompt(perturbation_text: str, genes: list[str], ctrl_expr, baseline) -> str:
    """Build the README prompt body (preamble, perturbation, Source, Mean Global, Target)."""
    return (
        f"{PREAMBLE}\n\n{perturbation_text}\n\n"
        f"Source: {top_genes(ctrl_expr, genes)}\n\n"
        f"Mean Global prediction: {top_genes(baseline, genes)}\n"
        "Target: "
    )


def wrap_turn(prompt: str) -> str:
    """Apply the Gemma 4 turn wrapper; tokenize the result with add_special_tokens=False."""
    return f"<bos><|turn>user\n{prompt}<turn|>\n<|turn>model\n"


def parse_genes(text: str, gene_set: set[str]) -> tuple[list[str], list[str]]:
    """Split output into ordered known upregulated (+) and downregulated (-) genes."""
    tokens = text.split()
    up = [t[1:].upper() for t in tokens if t.startswith("+")]
    down = [t[1:].upper() for t in tokens if t.startswith("-")]
    return [g for g in up if g in gene_set], [g for g in down if g in gene_set]


def load_model(model_dir: Path):
    """Load an MLX CellGemma checkpoint and register the extra stop token(s)."""
    from mlx_lm import load

    model, tokenizer = load(str(model_dir))
    for tok in STOP_TOKENS:
        tokenizer.add_eos_token(tok)
    return model, tokenizer


def encode_prompt(tokenizer, prompt: str) -> list[int]:
    """Tokenize a wrapped prompt without adding special tokens (bos is in the text)."""
    return tokenizer.encode(wrap_turn(prompt), add_special_tokens=False)


def generate_residual_genes(
    prompt: str,
    model,
    tokenizer,
    gene_set: set[str],
    temperature: float = TEMPERATURE,
    max_new_tokens: int = MAX_NEW_TOKENS,
    seed: int = 0,
) -> dict:
    """Generate ranked residual DEGs for one prompt body; temperature 0 means greedy.

    Returns text, up/down gene lists, token counts, tokens/s and peak memory (GB).
    """
    import mlx.core as mx
    from mlx_lm import stream_generate
    from mlx_lm.sample_utils import make_sampler

    mx.random.seed(seed)
    ids = encode_prompt(tokenizer, prompt)
    sampler = make_sampler(
        temp=temperature,
        top_p=TOP_P if temperature > 0 else 0.0,
        top_k=TOP_K if temperature > 0 else 0,
    )
    mx.reset_peak_memory()
    start = time.perf_counter()
    pieces: list[str] = []
    token_ids: list[int] = []
    last = None
    for resp in stream_generate(
        model, tokenizer, ids, max_tokens=max_new_tokens, sampler=sampler
    ):
        pieces.append(resp.text)
        token_ids.append(int(resp.token))
        last = resp
    text = "".join(pieces).strip()
    up, down = parse_genes(text, gene_set)
    out = {
        "text": text,
        "token_ids": token_ids,
        "up": up,
        "down": down,
        "prompt_tokens": len(ids),
        "generated_tokens": last.generation_tokens if last else 0,
        "finish_reason": last.finish_reason if last else None,
        "prompt_tps": last.prompt_tps if last else 0.0,
        "generation_tps": last.generation_tps if last else 0.0,
        "peak_memory_gb": mx.get_peak_memory() / 1024**3,
        "wall_s": time.perf_counter() - start,
    }
    log_event(
        logger,
        "cellgemma.generate",
        "ok",
        prompt_tokens=out["prompt_tokens"],
        gen_tokens=out["generated_tokens"],
        tps=round(out["generation_tps"], 1),
        up=len(up),
        down=len(down),
        dur_ms=int(out["wall_s"] * 1000),
    )
    return out


def teacher_forced_logprobs(
    model, tokenizer, prompt: str, reference_ids: list[int]
) -> np.ndarray:
    """Log-prob of each reference token given prompt + preceding reference tokens."""
    import mlx.core as mx
    from mlx_lm.models.cache import make_prompt_cache

    ids = encode_prompt(tokenizer, prompt)
    full = ids + list(reference_ids)
    cache = make_prompt_cache(model)
    first = len(ids) - 1  # logits at this position predict reference_ids[0]
    out: list[np.ndarray] = []
    pos = 0
    while pos < len(full) - 1:
        end = min(pos + PREFILL_STEP, len(full) - 1)
        logits = model(mx.array(full[pos:end])[None], cache=cache)[0].astype(mx.float32)
        lo = max(first - pos, 0)
        if end > first:
            sel = logits[lo:]
            lp = sel - mx.logsumexp(sel, axis=-1, keepdims=True)
            tgt = mx.array(full[max(pos, first) + 1 : end + 1])
            out.append(np.array(mx.take_along_axis(lp, tgt[:, None], axis=-1)[:, 0]))
        mx.eval([c.state for c in cache])
        pos = end
    return np.concatenate(out)


def load_k562_example(cell_idx: int = 0, gene: str = "MYC"):
    """Load the K562 control cell, decoder mean deltas and MYC KG sentence from data/cellgemma."""
    controls_all = json.loads((DATA_DIR / "controls_sample.json").read_text())
    mean_deltas = json.loads(
        (DATA_DIR / "decoders" / "k562" / "mean_delta_global.json").read_text()
    )
    kg = json.loads((DATA_DIR / "kg_sentences.json").read_text())
    genes, ctrl, base = load_control_cell("k562", cell_idx, controls_all, mean_deltas)
    prompt = build_prompt(f"Gene knockdown: {kg[gene].strip()}", genes, ctrl, base)
    return prompt, genes
