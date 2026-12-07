"""Phase 4 (item 2): score CellGemma on Norman double perturbations against baselines.

Baselines: mean-shift only, leave-one-out perturbed mean, and the additive baseline
(sum of the two measured single-gene changes; only for pairs whose singles were measured).
Also the interaction score: does pred minus additive correlate with truth minus additive.
Project env: uv run python scripts/analyze_combos.py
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
PSEUDOBULK: Path = ROOT_DIR / "data" / "pseudobulk" / "norman.npz"
GENERATIONS: Path = ROOT_DIR / "data" / "generations" / "norman_combos_mlx8bit.jsonl"
DECODER_NAME: str = "k562"
VARIANTS: tuple[tuple[str, int, bool], ...] = (
    ("readme", 0, False),
    ("clamp", 0, True),
    ("cap100_clamp", 100, True),
)
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"

logger = get_logger(__name__)


def main() -> None:
    if not GENERATIONS.exists():
        log_event(logger, "combos.analyze", "rejected", reason="no_generations")
        return
    z = dict(np.load(PSEUDOBULK, allow_pickle=True).items())
    genes = [str(g) for g in z["genes"]]
    gidx = {g: i for i, g in enumerate(genes)}
    present = z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    baseline = np.maximum(0.0, ctrl + load_mean_delta(DECODER_NAME, np.array(genes)))
    names = [str(p) for p in z["pert_names"]]
    true = {p: z["mean_expr"][i] - ctrl for i, p in enumerate(names)}
    singles = {p: d for p, d in true.items() if "_" not in p}
    dec = NumpyDecoder(DECODER_NAME)
    recs = [json.loads(x) for x in GENERATIONS.read_text().splitlines() if x.strip()]
    rows: list[dict[str, object]] = []
    for rec in recs:
        p = rec["pert"]
        a, b = p.split("_")
        t = true[p]
        loo = np.mean([d for q, d in true.items() if q != p], axis=0)
        has_add = a in singles and b in singles
        add = singles[a] + singles[b] if has_add else None
        up, down = parse(rec["text"], set(genes))
        up, down = list(dict.fromkeys(up)), list(dict.fromkeys(down))
        row: dict[str, object] = {
            "pert": p,
            "has_additive": has_add,
            "mean_shift": pearson((baseline - ctrl)[present], t[present]),
            "loo": pearson(loo[present], t[present]),
            "additive": pearson(add[present], t[present])
            if add is not None
            else np.nan,
            "token_cap": rec["finish_reason"] == "length",
        }
        for name, cap, clamp in VARIANTS:
            u, d = up[: cap or None], down[: cap or None]
            resid, _ = decode_text_lists(dec, u, d, gidx, baseline, clamp)
            pred = baseline + resid - ctrl
            row[name] = pearson(pred[present], t[present])
            if add is not None:
                row[f"{name}_interaction"] = pearson(
                    (pred - add)[present], (t - add)[present]
                )
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(RESULT_DIR / "phase4_combos_runs.csv", index=False)
    cols = [
        "mean_shift",
        "loo",
        "additive",
        *[v[0] for v in VARIANTS],
        *[f"{v[0]}_interaction" for v in VARIANTS],
    ]
    summ = df[cols].mean().rename("mean").to_frame()
    summ["n"] = df[cols].count()
    summ.to_csv(RESULT_DIR / "phase4_combos_summary.csv")
    wins = {v[0]: int((df[v[0]] > df["mean_shift"]).sum()) for v in VARIANTS}
    (RESULT_DIR / "phase4_combos_wins.json").write_text(
        json.dumps({"n": len(df), "beats_mean_shift": wins}, indent=1)
    )
    fig, ax = plt.subplots(figsize=(7, 4))
    labels = ["mean_shift", "loo", "additive", "readme", "clamp", "cap100_clamp"]
    ax.bar(
        labels,
        [summ.loc[k, "mean"] for k in labels],
        color=["gray", "tab:blue", "tab:purple", "tab:red", "tab:green", "tab:olive"],
    )
    ax.set_ylabel("mean Pearson delta")
    ax.set_title(f"Norman doubles (n={len(df)})")
    plt.setp(ax.get_xticklabels(), rotation=30)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "phase4_combos.png", dpi=130)
    log_event(logger, "combos.analyze", "ok", n=len(df))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=combos.analyze outcome=error reason=unhandled")
        sys.exit(1)
