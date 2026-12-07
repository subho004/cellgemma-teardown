"""Score CellGemma A549 drug generations on leave-drug-out reversal ranking (stage B).

Within the generated pool, each drug D is a signature S (measured stat profile, 0.5 uM).
Every other pool drug D' of a different MoA is ranked by corr(S, predicted profile);
truth is corr(S, measured profile of D'). Compared with structure-kNN (which sees all
other A549 drugs but never D'), potency-free random, and CellGemma with signs clamped.
Run: uv run python scripts/score_cellgemma_drugs.py
"""

import json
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
from analyze_benchmark import decode_text_lists, parse  # noqa: E402
from audit_decoder_sign import NumpyDecoder  # noqa: E402
from reversal_baselines import (  # noqa: E402
    CONC,
    DRUG_META,
    FIG_DIR,
    N_GENES,
    REDUCED_DIR,
    RESULT_DIR,
    build_profiles,
    corr_to,
    load_conditions,
)

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
POOL_PATH: Path = ROOT_DIR / "data" / "generations" / "ldo_pool.json"
GEN_PATH: Path = ROOT_DIR / "data" / "generations" / "ldo_a549_mlx8bit.jsonl"
CONTROLS: Path = ROOT_DIR / "data" / "cellgemma" / "controls_sample.json"
DECODER_NAME: str = "tahoe"
LINE: str = "A549"
TOP_K: int = 5
K_NEIGHBOURS: int = 5
MIN_LIST: int = 5

logger = get_logger(__name__)
RDLogger.DisableLog("rdApp.*")


def main() -> None:
    start = time.perf_counter()
    pool = json.loads(POOL_PATH.read_text())["pool"]
    gens = {
        r["drug"]: r
        for r in (json.loads(x) for x in GEN_PATH.read_text().splitlines() if x.strip())
    }
    drugs = [p["drug"] for p in pool if p["drug"] in gens]
    moa = {p["drug"]: p["moa"] for p in pool}
    # measured profiles (all A549 drugs) on the 5,000 most variable genes
    cond, stat = load_conditions()
    var = stat[:: max(1, len(stat) // 3000)].astype(np.float32).var(axis=0)
    keep = np.argsort(var)[::-1][:N_GENES]
    tahoe_genes = np.array(
        [g.upper() for g in json.loads((REDUCED_DIR / "genes.json").read_text())]
    )[keep]
    prof = build_profiles(cond, stat[:, keep], CONC)
    a549 = sorted(d for d, c in prof if c == LINE)
    # CellGemma decoding
    z = json.loads(CONTROLS.read_text())["tahoe"]
    dgenes = [g.upper() for g in z["genes"]]
    gidx = {g: i for i, g in enumerate(dgenes)}
    ctrl = np.mean([c["expression"] for c in z["cells"]], axis=0).astype(np.float32)
    md = {
        k.upper(): float(v)
        for k, v in json.loads(
            (
                ROOT_DIR / "data/cellgemma/decoders/tahoe/mean_delta_global.json"
            ).read_text()
        ).items()
    }
    baseline = np.maximum(
        0.0, ctrl + np.array([md[g] for g in dgenes], dtype=np.float32)
    )
    dec = NumpyDecoder(DECODER_NAME)
    common = [i for i, g in enumerate(tahoe_genes) if g in gidx]
    cg_idx = np.array([gidx[tahoe_genes[i]] for i in common])
    common = np.array(common)
    pred, pred_clamped, failed = {}, {}, {}
    for d in drugs:
        up, down = parse(gens[d]["text"], set(dgenes))
        failed[d] = len(up) + len(down) < MIN_LIST
        for store, clamp in ((pred, False), (pred_clamped, True)):
            resid, _ = decode_text_lists(dec, up, down, gidx, baseline, clamp)
            store[d] = (baseline + resid - ctrl)[cg_idx]
    # structure kNN
    meta = pd.read_parquet(DRUG_META).drop_duplicates("drug").set_index("drug")
    gen_fp = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    fps = {}
    for d in a549:
        mol = (
            Chem.MolFromSmiles(meta.loc[d, "canonical_smiles"])
            if d in meta.index and isinstance(meta.loc[d, "canonical_smiles"], str)
            else None
        )
        if mol is not None:
            fps[d] = gen_fp.GetFingerprint(mol)
    rng = np.random.default_rng(0)
    rows = []
    for d in drugs:
        s = prof[(d, LINE)][common]
        cands = [
            x
            for x in drugs
            if x != d and not (moa[x] == moa[d] and moa[d] != "unclear")
        ]
        truth = corr_to(s, np.vstack([prof[(x, LINE)][common] for x in cands]))
        preds = {
            "cellgemma": corr_to(s, np.vstack([pred[x] for x in cands])),
            "cellgemma_clamped": corr_to(
                s, np.vstack([pred_clamped[x] for x in cands])
            ),
            "random": rng.standard_normal(len(cands)),
            # potency controls: ignore the signature, rank by response size only
            "ctrl_cellgemma_norm": np.array([np.linalg.norm(pred[x]) for x in cands]),
            "ctrl_measured_norm": np.array(
                [np.linalg.norm(prof[(x, LINE)][common]) for x in cands]
            ),
        }
        knn = []
        for x in cands:
            pl = [y for y in fps if y not in (x, d)]
            sims = np.array(
                DataStructs.BulkTanimotoSimilarity(fps[x], [fps[y] for y in pl])
            )
            top = np.argsort(sims)[::-1][:K_NEIGHBOURS]
            v = np.average(
                np.vstack([prof[(pl[i], LINE)][common] for i in top]),
                axis=0,
                weights=np.maximum(sims[top], 1e-3),
            )
            knn.append(float(corr_to(s, v[None])[0]))
        preds["struct_knn"] = np.array(knn)
        for name, p in preds.items():
            hit = (
                len(set(np.argsort(p)[:TOP_K]) & set(np.argsort(truth)[:TOP_K])) / TOP_K
            )
            rows.append(
                {
                    "signature_drug": d,
                    "method": name,
                    "n_cand": len(cands),
                    "spearman": float(spearmanr(p, truth).statistic),
                    "top_precision": hit,
                    "top_precision_random": TOP_K / len(cands),
                }
            )
    df = pd.DataFrame(rows)
    df.to_csv(RESULT_DIR / "reversal_cellgemma_runs.csv", index=False)
    summ = df.groupby("method").agg(
        spearman=("spearman", "mean"),
        sem=("spearman", lambda x: x.std() / np.sqrt(len(x))),
        top_precision=("top_precision", "mean"),
        top_precision_random=("top_precision_random", "mean"),
    )
    summ.to_csv(RESULT_DIR / "reversal_cellgemma_summary.csv")
    gen_stats = {
        "n_drugs": len(drugs),
        "failed_lists": int(sum(failed.values())),
        "hit_token_cap": int(sum(gens[d]["finish_reason"] == "length" for d in drugs)),
        "mean_up": float(np.mean([gens[d]["n_up"] for d in drugs])),
        "mean_down": float(np.mean([gens[d]["n_down"] for d in drugs])),
    }
    (RESULT_DIR / "reversal_cellgemma_stats.json").write_text(
        json.dumps(gen_stats, indent=1)
    )
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    summ["spearman"].plot.bar(ax=ax, yerr=summ["sem"])
    ax.axhline(0, color="k", lw=0.6)
    ax.set_title(f"A549 leave-drug-out reversal, {len(drugs)}-drug pool")
    ax.set_ylabel("Spearman vs measured")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "reversal_cellgemma.png", dpi=130)
    plt.close(fig)
    log_event(
        logger,
        "ldo.score",
        "ok",
        drugs=len(drugs),
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=ldo.score outcome=error reason=unhandled")
        sys.exit(1)
