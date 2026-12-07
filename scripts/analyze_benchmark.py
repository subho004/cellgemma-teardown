"""Score real CellGemma generations against baselines on held pseudobulk; Phase 3, stage B.

Reads data/generations/*.jsonl, decodes the +GENE/-GENE lists with the shipped
decoder (README encoding, and a sign-clamped variant), and compares with: mean
shift only, leave-one-out perturbed mean, and no change. Also measures list
quality, on-target recovery, centroid matching and the sign-flip share on REAL
outputs. Writes CSVs and figures. Project env: uv run python scripts/analyze_benchmark.py
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from audit_decoder_oracle import load_mean_delta, pearson  # noqa: E402
from audit_decoder_sign import NumpyDecoder, build_features  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
PSEUDOBULK: Path = ROOT_DIR / "data" / "pseudobulk" / "norman.npz"
GENERATIONS: Path = ROOT_DIR / "data" / "generations" / "norman_mlx8bit.jsonl"
DECODER_NAME: str = "k562"
TAG: str = "norman_mlx8bit"
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"
TASK: int = 7
MIN_LIST: int = 5  # a generation with fewer known genes than this counts as failed

logger = get_logger(__name__)


def decode_text_lists(
    dec: NumpyDecoder,
    up_genes: list[str],
    down_genes: list[str],
    gene_index: dict[str, int],
    baseline: np.ndarray,
    clamp: bool,
) -> tuple[np.ndarray, float]:
    up = [gene_index[g] for g in dict.fromkeys(up_genes) if g in gene_index]
    down = [gene_index[g] for g in dict.fromkeys(down_genes) if g in gene_index]
    residual = np.zeros_like(baseline)
    wrong = total = 0.0
    for is_up, idx in ((1.0, up), (0.0, down)):
        if not idx:
            continue
        feats = build_features(is_up, np.arange(len(idx)), len(up), len(down), TASK, 0)
        delta = dec.forward(feats, baseline[np.array(idx)].astype(np.float32))
        signed = delta if is_up == 1.0 else -delta
        wrong += float(np.abs(delta[signed < 0]).sum())
        total += float(np.abs(delta).sum())
        if clamp:
            delta = np.maximum(delta, 0) if is_up == 1.0 else np.minimum(delta, 0)
        residual[np.array(idx)] = delta
    return residual, (wrong / total if total else 0.0)


def parse(text: str, gene_set: set[str]) -> tuple[list[str], list[str]]:
    toks = text.split()
    up = [t[1:].upper() for t in toks if t.startswith("+")]
    down = [t[1:].upper() for t in toks if t.startswith("-")]
    return [g for g in up if g in gene_set], [g for g in down if g in gene_set]


def main() -> None:
    start = time.perf_counter()
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    z = {k: v for k, v in np.load(PSEUDOBULK, allow_pickle=True).items()}
    genes = [str(g) for g in z["genes"]]
    gene_index = {g: i for i, g in enumerate(genes)}
    present = z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    baseline = np.maximum(0.0, ctrl + load_mean_delta(DECODER_NAME, np.array(genes)))
    perts = [str(p) for p in z["pert_names"] if str(p) in gene_index]  # drops UPR-arm labels
    true = {p: z["mean_expr"][i] for i, p in enumerate(perts)}
    dec = NumpyDecoder(DECODER_NAME)
    recs = [json.loads(line) for line in GENERATIONS.read_text().splitlines() if line.strip()]
    log_event(logger, "benchmark.analyze", "ok", step="start", records=len(recs), perts=len(perts))
    rows: list[dict[str, object]] = []
    pred_store: dict[tuple[str, str], np.ndarray] = {}
    for rec in recs:
        p = rec["pert"]
        if p not in true:  # pert not in the k562 vocabulary
            continue
        up_g, down_g = parse(rec["text"], set(genes))
        failed = len(up_g) + len(down_g) < MIN_LIST
        loo = np.mean([true[q] - ctrl for q in perts if q != p], axis=0)
        t = true[p]
        for variant, clamp in (("readme", False), ("clamped", True)):
            resid, wrong = decode_text_lists(dec, up_g, down_g, gene_index, baseline, clamp)
            pred = baseline + resid
            rows.append(
                {
                    "pert": p, "sample_id": rec["sample_id"], "temperature": rec["temperature"],
                    "variant": variant, "failed": failed,
                    "finish_reason": rec["finish_reason"], "generated_tokens": rec["generated_tokens"],
                    "n_up": len(up_g), "n_down": len(down_g), "wrong_mass": wrong,
                    "pearson_delta": pearson((pred - ctrl)[present], (t - ctrl)[present]),
                    "pearson_resid": pearson(resid[present], (t - baseline)[present]),
                    "systema_vs_loo": pearson((pred - ctrl - loo)[present], (t - ctrl - loo)[present]),
                    "target_in_down": float(p in set(down_g)),
                    "target_rank_down": (down_g.index(p) if p in down_g else -1),
                    "target_true_lfc": float((t - ctrl)[gene_index[p]]) if p in gene_index else np.nan,
                    "target_pred_lfc": float((pred - ctrl)[gene_index[p]]) if p in gene_index else np.nan,
                }
            )
            if (variant, p) not in pred_store:  # first run per pert kept for the matching matrix
                pred_store[(variant, p)] = pred - ctrl
    df = pd.DataFrame(rows)
    # Baselines (deterministic, per perturbation)
    base_rows = []
    for p in perts:
        t = true[p]
        loo = np.mean([true[q] - ctrl for q in perts if q != p], axis=0)
        for name, d in (("mean_shift_only", baseline - ctrl), ("loo_perturbed_mean", loo)):
            pred_delta = d
            base_rows.append(
                {
                    "pert": p, "method": name,
                    "pearson_delta": pearson(pred_delta[present], (t - ctrl)[present]),
                    "systema_vs_loo": pearson((pred_delta - loo)[present], (t - ctrl - loo)[present]),
                }
            )
    base = pd.DataFrame(base_rows)
    df.to_csv(RESULT_DIR / f"phase3_benchmark_runs_{TAG}.csv", index=False)
    base.to_csv(RESULT_DIR / f"phase3_benchmark_baselines_{TAG}.csv", index=False)
    summ = (
        df[~df.failed]
        .groupby(["variant", "temperature"])[["pearson_delta", "pearson_resid", "systema_vs_loo", "wrong_mass", "n_up", "n_down"]]
        .mean()
    )
    summ.to_csv(RESULT_DIR / f"phase3_benchmark_summary_{TAG}.csv")
    # Centroid matching (first sampled run): is pred_i most correlated with true_i?
    match = {}
    for variant in ("readme", "clamped"):
        hits = []
        for p in perts:
            if (variant, p) not in pred_store:
                continue
            scores = [pearson(pred_store[(variant, p)][present], (true[q] - ctrl)[present]) for q in perts]
            hits.append(perts[int(np.argmax(scores))] == p)
        match[variant] = {"top1_accuracy": float(np.mean(hits)) if hits else float("nan"), "n": len(hits), "chance": 1 / len(perts)}
    (RESULT_DIR / f"phase3_benchmark_matching_{TAG}.json").write_text(json.dumps(match, indent=1))
    make_figures(df, base, perts)
    log_event(logger, "benchmark.analyze", "ok", runs=len(df), dur_ms=int((time.perf_counter() - start) * 1000))


def make_figures(df: pd.DataFrame, base: pd.DataFrame, perts: list[str]) -> None:
    ok = df[~df.failed]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    for ax, metric, title in (
        (axes[0], "pearson_delta", "Pearson delta vs control reference"),
        (axes[1], "systema_vs_loo", "Systema-style: vs leave-one-out perturbed mean"),
    ):
        x = np.arange(len(perts))
        for off, (variant, color) in zip((-0.27, -0.09), (("readme", "tab:red"), ("clamped", "tab:green")), strict=True):
            m = ok[ok.variant == variant].groupby("pert")[metric].mean().reindex(perts)
            ax.bar(x + off, m.values, 0.18, color=color, label=f"CellGemma ({variant})")
        for off, name, color in ((0.09, "mean_shift_only", "tab:gray"), (0.27, "loo_perturbed_mean", "tab:blue")):
            m = base[base.method == name].set_index("pert")[metric].reindex(perts)
            ax.bar(x + off, m.values, 0.18, color=color, label=name)
        ax.axhline(0, color="k", lw=0.6)
        ax.set_xticks(x, perts, rotation=45)
        ax.set_title(title)
        ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"phase3_benchmark_{TAG}.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.scatter(ok[ok.variant == "readme"].target_true_lfc, ok[ok.variant == "readme"].target_pred_lfc, c="tab:red", label="readme decoder")
    ax.axhline(0, color="k", lw=0.5)
    ax.axvline(0, color="k", lw=0.5)
    ax.set_xlabel("true target-gene log change (CRISPRi knockdown)")
    ax.set_ylabel("predicted target-gene change")
    ax.set_title("On-target recovery")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"phase3_ontarget_{TAG}.png", dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=benchmark.analyze outcome=error reason=unhandled")
        sys.exit(1)
