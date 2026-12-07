"""Leave-drug-out transcriptional reversal on Tahoe-100M (idea 6, stage 2).

Candidate drug D' is hidden from every line; predictors may use only OTHER drugs.
Compares structure kNN (Morgan fingerprints), MoA-class mean, target-overlap mean and
random against the measured D' profile in the held-out line. Reuses helpers from
reversal_baselines.py. Run: uv run python scripts/reversal_leave_drug_out.py
"""

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from rdkit import Chem, DataStructs, RDLogger
from rdkit.Chem import rdFingerprintGenerator
from scipy.stats import spearmanr

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from reversal_baselines import (  # noqa: E402
    CONC,
    DRUG_META,
    FIG_DIR,
    MIN_LINE_DRUGS,
    N_GENES,
    N_SIGNATURES,
    RESULT_DIR,
    SEED,
    TOP_K,
    build_profiles,
    corr_to,
    load_conditions,
    top_precision,
)

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
K_NEIGHBOURS: int = 5
UNKNOWN_MOA: str = "unclear"

logger = get_logger(__name__)
RDLogger.DisableLog("rdApp.*")


def fingerprints(meta: pd.DataFrame) -> dict[str, object]:
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    out = {}
    for drug, smi in zip(meta.drug, meta.canonical_smiles, strict=True):
        mol = Chem.MolFromSmiles(smi) if isinstance(smi, str) else None
        if mol is not None:
            out[drug] = gen.GetFingerprint(mol)
    return out


def main() -> None:
    start = time.perf_counter()
    rng = np.random.default_rng(SEED)
    cond, stat = load_conditions()
    var = stat[:: max(1, len(stat) // 3000)].astype(np.float32).var(axis=0)
    stat = stat[:, np.argsort(var)[::-1][:N_GENES]]
    meta = pd.read_parquet(DRUG_META).drop_duplicates("drug").reset_index(drop=True)
    moa = dict(zip(meta.drug, meta["moa-fine"], strict=True))
    targets = {d: set(str(t).split(",")) for d, t in zip(meta.drug, meta.targets, strict=True) if isinstance(t, str)}
    fps = fingerprints(meta)
    prof = build_profiles(cond, stat, CONC)
    lines = sorted({c for _, c in prof})
    by_line = {c: sorted(d for d, cc in prof if cc == c) for c in lines}
    lines = [c for c in lines if len(by_line[c]) >= MIN_LINE_DRUGS]
    rows = []
    for line in lines:
        drugs = [d for d in by_line[line] if d in fps]
        sig_drugs = sorted(drugs, key=lambda d: -np.linalg.norm(prof[(d, line)]))[:N_SIGNATURES]
        for d in sig_drugs:
            s = prof[(d, line)]
            cands = [x for x in drugs if x != d and not (moa.get(x) == moa.get(d) and moa.get(d) != UNKNOWN_MOA)]
            truth = corr_to(s, np.vstack([prof[(x, line)] for x in cands]))
            preds: dict[str, list[float]] = {"struct_knn": [], "moa_mean": [], "target_mean": []}
            for x in cands:
                pool = [y for y in drugs if y != x and y != d]  # hide D' (x) and the signature drug itself
                sims = np.array(DataStructs.BulkTanimotoSimilarity(fps[x], [fps[y] for y in pool]))
                top = np.argsort(sims)[::-1][:K_NEIGHBOURS]
                w = np.maximum(sims[top], 1e-3)
                knn = np.average(np.vstack([prof[(pool[i], line)] for i in top]), axis=0, weights=w)
                preds["struct_knn"].append(float(corr_to(s, knn[None])[0]))
                peers = [y for y in pool if moa.get(y) == moa.get(x) and moa.get(x) != UNKNOWN_MOA]
                preds["moa_mean"].append(float(corr_to(s, np.mean([prof[(y, line)] for y in peers], axis=0)[None])[0]) if peers else 0.0)
                tpeers = [y for y in pool if targets.get(y, set()) & targets.get(x, {"__none__"})]
                preds["target_mean"].append(float(corr_to(s, np.mean([prof[(y, line)] for y in tpeers], axis=0)[None])[0]) if tpeers else 0.0)
            preds["random"] = list(rng.standard_normal(len(cands)))
            for name, p in preds.items():
                arr = np.array(p)
                rows.append(
                    {
                        "line": line, "signature_drug": d, "method": name, "n_cand": len(cands),
                        "spearman": float(spearmanr(arr, truth).statistic) if arr.std() > 0 else 0.0,
                        "top_precision": top_precision(arr, truth, TOP_K),
                        "top_precision_random": TOP_K / len(cands),
                    }
                )
        log_event(logger, "reversal_ldo.line", "ok", target=line)
    df = pd.DataFrame(rows)
    df.to_csv(RESULT_DIR / "reversal_ldo_runs.csv", index=False)
    per_line = df.groupby(["line", "method"])[["spearman", "top_precision"]].mean().reset_index()
    per_line.to_csv(RESULT_DIR / "reversal_ldo_per_line.csv", index=False)
    summ = df.groupby("method")[["spearman", "top_precision", "top_precision_random"]].mean()
    summ.to_csv(RESULT_DIR / "reversal_ldo_summary.csv")
    piv = per_line.pivot(index="line", columns="method", values="spearman")
    decisions = {
        "n_lines": len(piv),
        "L1_struct_spearman_gt0_frac": float((piv["struct_knn"] > 0).mean()),
        "L2_struct_top10_ratio_vs_random": float(summ.loc["struct_knn", "top_precision"] / summ.loc["struct_knn", "top_precision_random"]),
        "L3_struct_beats_moa_frac": float((piv["struct_knn"] > piv["moa_mean"]).mean()),
        "L4_best_nonlm_mean_spearman": float(summ.drop("random")["spearman"].max()),
        "mean_spearman": summ["spearman"].round(4).to_dict(),
    }
    pd.Series(decisions).to_json(RESULT_DIR / "reversal_ldo_decisions.json", indent=1)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    piv.plot.bar(ax=axes[0], width=0.8)
    axes[0].set_title("Leave-drug-out: Spearman vs measured reversal")
    axes[0].axhline(0, color="k", lw=0.6)
    summ[["top_precision", "top_precision_random"]].plot.bar(ax=axes[1])
    axes[1].set_title(f"Top-{TOP_K} precision")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "reversal_leave_drug_out.png", dpi=130)
    plt.close(fig)
    log_event(logger, "reversal_ldo.run", "ok", dur_ms=int((time.perf_counter() - start) * 1000))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=reversal_ldo.run outcome=error reason=unhandled")
        sys.exit(1)
