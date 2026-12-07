"""Phase 4 (item 1): does a sign-clamp plus a list-length cap fix the decoder problem?

Re-scores existing real generations offline (no GPU): for each cap N (genes kept per
direction, in generated order) and clamp on/off, decode and compare with the
mean-shift-only and leave-one-out baselines. Project env: uv run python scripts/eval_fix.py
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))
sys.path.append(str(Path(__file__).resolve().parent))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from analyze_benchmark import decode_text_lists, parse  # noqa: E402
from audit_decoder_oracle import load_mean_delta, pearson  # noqa: E402
from audit_decoder_sign import NumpyDecoder  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
DATASETS: dict[str, tuple[str, str]] = {  # tag -> (pseudobulk file, generations file)
    "adamson": ("adamson.npz", "adamson_mlx8bit.jsonl"),
    "replogle": ("replogle_k562_essential.npz", "replogle_mlx8bit.jsonl"),
    "norman": ("norman.npz", "norman_mlx8bit.jsonl"),
}
CAPS: tuple[int, ...] = (25, 50, 100, 200, 400, 1000, 0)  # 0 = no cap
DECODER_NAME: str = "k562"
GREEDY_ONLY: bool = False  # sampled runs are reported as their own temperature group
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"

logger = get_logger(__name__)


def score_dataset(
    tag: str, pb: str, gen: str, dec: NumpyDecoder
) -> list[dict[str, object]]:
    z = dict(np.load(ROOT_DIR / "data" / "pseudobulk" / pb, allow_pickle=True).items())
    genes = [str(g) for g in z["genes"]]
    gidx = {g: i for i, g in enumerate(genes)}
    present = z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    baseline = np.maximum(0.0, ctrl + load_mean_delta(DECODER_NAME, np.array(genes)))
    perts = [str(p) for p in z["pert_names"] if str(p) in gidx]
    true = {p: z["mean_expr"][i] for i, p in enumerate(perts)}
    recs = [
        json.loads(x)
        for x in (ROOT_DIR / "data" / "generations" / gen).read_text().splitlines()
        if x.strip()
    ]
    rows: list[dict[str, object]] = []
    for rec in recs:
        p = rec["pert"]
        if p not in true or (GREEDY_ONLY and rec["temperature"] != 0.0):
            continue
        up, down = parse(rec["text"], set(genes))
        loo = np.mean([true[q] - ctrl for q in perts if q != p], axis=0)
        t = true[p] - ctrl
        ms = pearson((baseline - ctrl)[present], t[present])
        loo_s = pearson(loo[present], t[present])
        for cap in CAPS:
            u = list(dict.fromkeys(up))[: cap or None]
            d = list(dict.fromkeys(down))[: cap or None]
            for clamp in (False, True):
                resid, wrong = decode_text_lists(dec, u, d, gidx, baseline, clamp)
                pred = baseline + resid - ctrl
                rows.append(
                    {
                        "dataset": tag,
                        "temperature": rec["temperature"],
                        "pert": p,
                        "cap": cap,
                        "clamp": clamp,
                        "pearson_delta": pearson(pred[present], t[present]),
                        "systema": pearson((pred - loo)[present], (t - loo)[present]),
                        "wrong_mass": wrong,
                        "mean_shift": ms,
                        "loo": loo_s,
                    }
                )
    return rows


def main() -> None:
    dec = NumpyDecoder(DECODER_NAME)
    rows: list[dict[str, object]] = []
    for tag, (pb, gen) in DATASETS.items():
        rows += score_dataset(tag, pb, gen, dec)
        log_event(logger, "eval_fix", "ok", step="scored", target=tag, rows=len(rows))
    df = pd.DataFrame(rows)
    df.to_csv(RESULT_DIR / "phase4_fix_runs.csv", index=False)
    g = df.groupby(["dataset", "temperature", "cap", "clamp"])
    summ = g.agg(
        n=("pert", "nunique"),
        pearson_delta=("pearson_delta", "mean"),
        systema=("systema", "mean"),
        wrong_mass=("wrong_mass", "mean"),
        mean_shift=("mean_shift", "mean"),
        loo=("loo", "mean"),
        beats_ms=("pearson_delta", lambda s: 0),
    ).reset_index()
    beats = (
        df.assign(b=df.pearson_delta > df.mean_shift)
        .groupby(["dataset", "temperature", "cap", "clamp"])
        .b.sum()
        .reset_index()
    )
    summ["beats_ms"] = beats.b.values
    summ.to_csv(RESULT_DIR / "phase4_fix_summary.csv", index=False)
    fig, axes = plt.subplots(
        1, len(DATASETS), figsize=(5 * len(DATASETS), 4), sharey=False
    )
    for ax, tag in zip(axes, DATASETS, strict=True):
        s = summ[(summ.dataset == tag) & (summ.temperature == 0.0)]
        xs = [str(c) if c else "all" for c in CAPS]
        for clamp, col in ((False, "tab:red"), (True, "tab:green")):
            v = s[s.clamp == clamp].set_index("cap").reindex(CAPS)
            ax.plot(xs, v.pearson_delta.values, "o-", color=col, label=f"clamp={clamp}")
        ax.axhline(s.mean_shift.iloc[0], color="gray", ls="--", label="mean-shift only")
        ax.axhline(s.loo.iloc[0], color="tab:blue", ls=":", label="leave-one-out mean")
        ax.set_title(f"{tag} (n={int(s.n.iloc[0])})")
        ax.set_xlabel("genes kept per direction")
        ax.set_ylabel("mean Pearson delta")
        ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "phase4_fix_cap_clamp.png", dpi=130)
    log_event(logger, "eval_fix", "ok", step="done", rows=len(summ))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=eval_fix outcome=error reason=unhandled")
        sys.exit(1)
