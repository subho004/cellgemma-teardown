"""Transcriptional-reversal baselines on Tahoe-100M pseudobulk DE (idea 6, baseline-first).

For each held-out cell line L and each response signature S (drug D measured in L), rank
other drugs D' by how well they reverse S in L, predicting from OTHER lines only:
B-sig (drug mean over other lines), B-moa (MoA-class mean), random, and a
different-concentration reference (headroom gate, R4). Truth is the measured profile of D'
in L. Writes CSVs and figures. Run: uv run python scripts/reversal_baselines.py
"""

import glob
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
REDUCED_DIR: Path = ROOT_DIR / "data" / "tahoe" / "reduced"
DRUG_META: Path = ROOT_DIR / "data" / "tahoe" / "metadata" / "drug_metadata.parquet"
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"
CONC: float = 0.5  # main concentration for truth and signatures (uM)
REF_CONC: float = 5.0  # reference concentration for the headroom gate
N_GENES: int = 5000  # most variable genes by stat variance
N_SIGNATURES: int = 25  # strongest-response drugs per line used as S
MIN_LINE_DRUGS: int = 150  # lines with fewer drugs at CONC are dropped
TOP_K: int = 10
SEED: int = 0

logger = get_logger(__name__)


def load_conditions() -> tuple[pd.DataFrame, np.ndarray]:
    metas, mats = [], []
    for f in sorted(glob.glob(str(REDUCED_DIR / "shard_*.npz"))):
        z = np.load(f, allow_pickle=True)
        metas.append(pd.DataFrame({k: z[k] for k in ["drug", "Cell_Name_Vevo", "concentration", "plate"]}))
        mats.append(z["stat"])
    return pd.concat(metas, ignore_index=True), np.vstack(mats)


def build_profiles(meta: pd.DataFrame, stat: np.ndarray, conc: float) -> dict[tuple[str, str], np.ndarray]:
    sel = np.isclose(meta.concentration.to_numpy(), conc, atol=1e-4)
    out: dict[tuple[str, str], list[np.ndarray]] = {}
    for i in np.flatnonzero(sel):
        out.setdefault((meta.drug[i], meta.Cell_Name_Vevo[i]), []).append(stat[i].astype(np.float32))
    return {k: np.mean(v, axis=0) for k, v in out.items()}


def corr_to(sig: np.ndarray, mat: np.ndarray) -> np.ndarray:
    a = sig - sig.mean()
    b = mat - mat.mean(axis=1, keepdims=True)
    return (b @ a) / (np.linalg.norm(b, axis=1) * np.linalg.norm(a) + 1e-9)


def top_precision(pred: np.ndarray, truth: np.ndarray, k: int) -> float:
    return len(set(np.argsort(pred)[:k]) & set(np.argsort(truth)[:k])) / k


def main() -> None:
    start = time.perf_counter()
    rng = np.random.default_rng(SEED)
    meta, stat = load_conditions()
    var = stat[:: max(1, len(stat) // 3000)].astype(np.float32).var(axis=0)
    keep = np.argsort(var)[::-1][:N_GENES]
    stat = stat[:, keep]
    moa = pd.read_parquet(DRUG_META).drop_duplicates("drug").set_index("drug")["moa-fine"].to_dict()
    prof = build_profiles(meta, stat, CONC)
    ref = build_profiles(meta, stat, REF_CONC)
    lines = sorted({c for _, c in prof})
    drugs_by_line = {c: sorted(d for d, cc in prof if cc == c) for c in lines}
    lines = [c for c in lines if len(drugs_by_line[c]) >= MIN_LINE_DRUGS]
    log_event(logger, "reversal.load", "ok", lines=len(lines), conditions=len(meta), genes=stat.shape[1])
    rows = []
    for line in lines:
        others = [c for c in lines if c != line]
        drugs = drugs_by_line[line]
        sig_drugs = sorted(drugs, key=lambda d: -np.linalg.norm(prof[(d, line)]))[:N_SIGNATURES]
        for d in sig_drugs:
            s = prof[(d, line)]
            cands = [x for x in drugs if x != d and moa.get(x) != moa.get(d) and (x, line) in ref]
            truth_mat = np.vstack([prof[(x, line)] for x in cands])
            truth = corr_to(s, truth_mat)
            other_mean = {}
            for x in cands:
                vecs = [prof[(x, c)] for c in others if (x, c) in prof]
                other_mean[x] = np.mean(vecs, axis=0) if vecs else np.zeros_like(s)
            sig_pred = corr_to(s, np.vstack([other_mean[x] for x in cands]))
            moa_vecs: dict[str, np.ndarray] = {}
            moa_pred = []
            for x in cands:
                peers = [y for y in cands if moa.get(y) == moa.get(x) and y != x and moa.get(x)]
                if peers:
                    moa_pred.append(float(corr_to(s, np.mean([other_mean[y] for y in peers], axis=0)[None])[0]))
                else:
                    moa_pred.append(0.0)
            del moa_vecs
            ref_pred = corr_to(s, np.vstack([ref[(x, line)] for x in cands]))
            rand_pred = rng.standard_normal(len(cands))
            potency = np.array([np.linalg.norm(other_mean[x]) for x in cands])  # control: S-independent
            for name, pred in (("B-sig", sig_pred), ("B-moa", np.array(moa_pred)), ("random", rand_pred), ("potency_only", potency), ("ref_conc", ref_pred)):
                rows.append(
                    {
                        "line": line, "signature_drug": d, "method": name, "n_cand": len(cands),
                        "spearman": float(spearmanr(pred, truth).statistic),
                        "top_precision": top_precision(pred, truth, TOP_K),
                        "top_precision_random": TOP_K / len(cands),
                    }
                )
        log_event(logger, "reversal.line", "ok", target=line, sigs=len(sig_drugs))
    df = pd.DataFrame(rows)
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(RESULT_DIR / "reversal_runs.csv", index=False)
    per_line = df.groupby(["line", "method"])[["spearman", "top_precision"]].mean().reset_index()
    per_line.to_csv(RESULT_DIR / "reversal_per_line.csv", index=False)
    summ = df.groupby("method")[["spearman", "top_precision", "top_precision_random"]].mean()
    summ.to_csv(RESULT_DIR / "reversal_summary.csv")
    piv = per_line.pivot(index="line", columns="method", values="spearman")
    decisions = {
        "n_lines": len(piv),
        "R1_bsig_spearman_gt0_frac": float((piv["B-sig"] > 0).mean()),
        "R2_bsig_beats_bmoa_frac": float((piv["B-sig"] > piv["B-moa"]).mean()),
        "R3_top10_ratio_vs_random": float(summ.loc["B-sig", "top_precision"] / summ.loc["B-sig", "top_precision_random"]),
        "R4_ref_minus_bsig_spearman": float(summ.loc["ref_conc", "spearman"] - summ.loc["B-sig", "spearman"]),
        "bsig_minus_potency_spearman": float(summ.loc["B-sig", "spearman"] - summ.loc["potency_only", "spearman"]),
        "mean_spearman": summ["spearman"].round(4).to_dict(),
    }
    pd.Series(decisions).to_json(RESULT_DIR / "reversal_decisions.json", indent=1)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    piv.plot.bar(ax=axes[0], width=0.8)
    axes[0].set_ylabel("Spearman vs measured reversal")
    axes[0].set_title("Held-out line: predicted vs measured reversal ranking")
    axes[0].axhline(0, color="k", lw=0.6)
    summ[["top_precision", "top_precision_random"]].plot.bar(ax=axes[1])
    axes[1].set_title(f"Top-{TOP_K} precision")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "reversal_baselines.png", dpi=130)
    plt.close(fig)
    log_event(logger, "reversal.run", "ok", dur_ms=int((time.perf_counter() - start) * 1000))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=reversal.run outcome=error reason=unhandled")
        sys.exit(1)
