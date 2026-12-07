"""Oracle test of CellGemma Stage 2 on real perturbation data; Phase 1b audit.

Builds the TRUE ranked residual lists (+GENE/-GENE) from measured pseudobulk,
decodes them with the shipped ExpressionDecoder (README encoding), and scores
the reconstruction. A perfect Stage 1 is simulated, so errors are attributable
to Stage 2. Variants: README as-is, sign-clamped, shuffled ranks; list-length
sweep; cross-perturbation control; split-half noise ceiling; decoder transfer.
Run after build_pseudobulk.py. Pre-registered in audit/preregistration.md (O1-O4).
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
from audit_decoder_sign import DECODER_DIR, NumpyDecoder, build_features  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
PSEUDOBULK: Path = ROOT_DIR / "data" / "pseudobulk" / "adamson_10x001.npz"
DECODER_NAME: str = "k562"  # K562 CRISPRi data -> K562 decoder
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"
TAG: str = "adamson10x001"  # output file tag
LIST_SIZES: tuple[int, ...] = (25, 50, 100, 200, 300, 500, 750, 1000)
MATRIX_LIST_SIZE: int = 300  # list size used for the cross-perturbation matrix
TRANSFER_LIST_SIZE: int = 300
TASK: int = 7  # README mean-global residual task flag
SEED: int = 0

logger = get_logger(__name__)


def pearson(a: np.ndarray, b: np.ndarray) -> float:
    if a.std() < 1e-12 or b.std() < 1e-12:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def load_mean_delta(name: str, genes: np.ndarray) -> np.ndarray:
    raw = json.loads((DECODER_DIR / name / "mean_delta_global.json").read_text())
    md = {k.upper(): float(v) for k, v in raw.items()}
    return np.array([md.get(g, 0.0) for g in genes], dtype=np.float32)


def select_lists(
    residual: np.ndarray, present: np.ndarray, n_sel: int
) -> tuple[np.ndarray, np.ndarray]:
    """Top n_sel most-up and most-down genes by true residual, ranked by size."""
    r = np.where(present, residual, 0.0)
    up = np.argsort(-r)[:n_sel]
    up = up[r[up] > 0]
    down = np.argsort(r)[:n_sel]
    down = down[r[down] < 0]
    return up, down


def decode_lists(
    dec: NumpyDecoder,
    up: np.ndarray,
    down: np.ndarray,
    baseline: np.ndarray,
    clamp: bool = False,
) -> tuple[np.ndarray, float]:
    """Decode lists into a residual vector; also return wrong-sign |delta| share."""
    residual = np.zeros_like(baseline)
    wrong = total = 0.0
    for is_up, idx in ((1.0, up), (0.0, down)):
        if len(idx) == 0:
            continue
        feats = build_features(is_up, np.arange(len(idx)), len(up), len(down), TASK, 0)
        delta = dec.forward(feats, baseline[idx].astype(np.float32))
        signed = delta if is_up == 1.0 else -delta
        wrong += float(np.abs(delta[signed < 0]).sum())
        total += float(np.abs(delta).sum())
        if clamp:
            delta = np.maximum(delta, 0) if is_up == 1.0 else np.minimum(delta, 0)
        residual[idx] = delta
    return residual, (wrong / total if total else 0.0)


def score(
    pred_resid: np.ndarray,
    baseline: np.ndarray,
    ctrl: np.ndarray,
    true: np.ndarray,
    mask: np.ndarray,
) -> dict[str, float]:
    pred = baseline + pred_resid
    return {
        "pearson_delta": pearson((pred - ctrl)[mask], (true - ctrl)[mask]),
        "pearson_resid": pearson(pred_resid[mask], (true - baseline)[mask]),
    }


def run_sweep(
    z: dict[str, np.ndarray], dec: NumpyDecoder, rng: np.random.Generator
) -> pd.DataFrame:
    genes, present = z["genes"], z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    baseline = np.maximum(0.0, ctrl + load_mean_delta(DECODER_NAME, genes))
    rows: list[dict[str, float | str | int]] = []
    for i, pert in enumerate(z["pert_names"]):
        true = z["mean_expr"][i]
        resid_true = true - baseline
        ceiling = pearson(
            (z["half_a_mean"][i] - ctrl)[present], (z["half_b_mean"][i] - ctrl)[present]
        )
        base = score(np.zeros_like(baseline), baseline, ctrl, true, present)
        for n_sel in LIST_SIZES:
            up, down = select_lists(resid_true, present, n_sel)
            variants: dict[str, tuple[np.ndarray, float]] = {}
            variants["readme"] = decode_lists(dec, up, down, baseline)
            variants["clamped"] = decode_lists(dec, up, down, baseline, clamp=True)
            variants["shuffled"] = decode_lists(
                dec, rng.permutation(up), rng.permutation(down), baseline
            )
            for name, (resid, wrong) in variants.items():
                rows.append(
                    {
                        "pert": str(pert),
                        "n_sel": n_sel,
                        "variant": name,
                        "wrong_mass": wrong,
                        "noise_ceiling": ceiling,
                        "mean_shift_pearson_delta": base["pearson_delta"],
                        **score(resid, baseline, ctrl, true, present),
                    }
                )
    return pd.DataFrame(rows)


def cross_matrix(z: dict[str, np.ndarray], dec: NumpyDecoder) -> np.ndarray:
    genes, present = z["genes"], z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    baseline = np.maximum(0.0, ctrl + load_mean_delta(DECODER_NAME, genes))
    n = len(z["pert_names"])
    pred = []
    for i in range(n):
        up, down = select_lists(z["mean_expr"][i] - baseline, present, MATRIX_LIST_SIZE)
        pred.append(decode_lists(dec, up, down, baseline)[0])
    mat = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            mat[i, j] = pearson(pred[i][present], (z["mean_expr"][j] - baseline)[present])
    return mat


def transfer_probe(z: dict[str, np.ndarray]) -> pd.DataFrame:
    genes, present = z["genes"], z["gene_present"].astype(bool)
    ctrl = z["control_mean"].astype(np.float32)
    rows: list[dict[str, float | str]] = []
    for name in sorted(p.name for p in DECODER_DIR.iterdir() if p.is_dir()):
        dec = NumpyDecoder(name)
        baseline = np.maximum(0.0, ctrl + load_mean_delta(name, genes))
        base_s, dec_s = [], []
        for i in range(len(z["pert_names"])):
            true = z["mean_expr"][i]
            up, down = select_lists(true - baseline, present, TRANSFER_LIST_SIZE)
            resid, _ = decode_lists(dec, up, down, baseline)
            base_s.append(score(np.zeros_like(baseline), baseline, ctrl, true, present)["pearson_delta"])
            dec_s.append(score(resid, baseline, ctrl, true, present)["pearson_delta"])
        rows.append(
            {
                "decoder": name,
                "mean_shift_only": float(np.mean(base_s)),
                "decoded": float(np.mean(dec_s)),
            }
        )
    return pd.DataFrame(rows)


def make_figures(sweep: pd.DataFrame, mat: np.ndarray, perts: list[str], tr: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.6))
    colors = {"readme": "tab:red", "clamped": "tab:green", "shuffled": "tab:gray"}
    for metric, ax, title in (
        ("pearson_delta", axes[0], "Pearson delta vs true (oracle lists)"),
        ("pearson_resid", axes[1], "Corr of decoded vs true residual"),
        ("wrong_mass", axes[2], "Share of |delta| with wrong sign"),
    ):
        for v, c in colors.items():
            g = sweep[sweep.variant == v].groupby("n_sel")[metric]
            m, lo, hi = g.mean(), g.min(), g.max()
            ax.plot(m.index, m.values, color=c, marker="o", label=v)
            ax.fill_between(m.index, lo.values, hi.values, color=c, alpha=0.15)
        if metric == "pearson_delta":
            ax.axhline(sweep.mean_shift_pearson_delta.mean(), color="k", ls="--", label="mean-shift only")
            ax.axhline(sweep.noise_ceiling.mean(), color="tab:blue", ls=":", label="split-half ceiling")
        ax.set_xscale("log")
        ax.set_xlabel("list length per direction")
        ax.set_title(title)
        ax.legend(fontsize=8)
    fig.suptitle(f"Stage-2 oracle test, {DECODER_NAME} decoder, Adamson K562 CRISPRi (n={len(perts)} perturbations; band = min-max)")
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"phase1b_oracle_sweep_{TAG}.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.5, 4.8))
    im = ax.imshow(mat, cmap="viridis")
    ax.set_xticks(range(len(perts)), perts, rotation=60)
    ax.set_yticks(range(len(perts)), perts)
    ax.set_xlabel("true residual of perturbation j")
    ax.set_ylabel("decoded residual from lists of i")
    fig.colorbar(im, label="Pearson")
    ax.set_title("Cross-perturbation specificity (diag = matched)")
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"phase1b_oracle_cross_{TAG}.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4))
    x = np.arange(len(tr))
    ax.bar(x - 0.2, tr.mean_shift_only, 0.4, label="mean shift only", color="tab:gray")
    ax.bar(x + 0.2, tr.decoded, 0.4, label="mean shift + decoded oracle residual", color="tab:red")
    ax.set_xticks(x, tr.decoder, rotation=45)
    ax.set_ylabel("Pearson delta vs truth")
    ax.set_title("Decoder transfer to Adamson K562 CRISPRi (oracle lists, mean over perturbations)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG_DIR / f"phase1b_decoder_transfer_{TAG}.png", dpi=130)
    plt.close(fig)


def main() -> None:
    start = time.perf_counter()
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    z = dict(np.load(PSEUDOBULK, allow_pickle=True))
    perts = [str(p) for p in z["pert_names"]]
    log_event(logger, "audit.decoder_oracle", "ok", step="start", perts=len(perts), decoder=DECODER_NAME)
    rng = np.random.default_rng(SEED)
    dec = NumpyDecoder(DECODER_NAME)
    sweep = run_sweep(z, dec, rng)
    sweep.to_csv(RESULT_DIR / f"phase1b_oracle_sweep_{TAG}.csv", index=False)
    mat = cross_matrix(z, dec)
    pd.DataFrame(mat, index=perts, columns=perts).to_csv(RESULT_DIR / f"phase1b_oracle_cross_{TAG}.csv")
    tr = transfer_probe(z)
    tr.to_csv(RESULT_DIR / f"phase1b_decoder_transfer_{TAG}.csv", index=False)
    make_figures(sweep, mat, perts, tr)
    log_event(
        logger,
        "audit.decoder_oracle",
        "ok",
        rows=len(sweep),
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=audit.decoder_oracle outcome=error reason=unhandled")
        sys.exit(1)
