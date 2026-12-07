"""Probe CellGemma Stage-2 decoders for sign and rank consistency; Phase 1 audit.

Re-implements the README ExpressionDecoder in numpy, sweeps feature grids per
decoder, and writes CSVs plus figures. Run after fetch_cellgemma_files.py.
Pre-registered hypotheses: audit/preregistration.md.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from safetensors.numpy import load_file
from scipy.stats import spearmanr

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
DECODER_DIR: Path = ROOT_DIR / "data" / "cellgemma" / "decoders"
RESULT_DIR: Path = ROOT_DIR / "audit" / "results"
FIG_DIR: Path = ROOT_DIR / "docs" / "figures"
N_RANK_POINTS: int = 40  # rank grid size per list
SHORT_LIST_SIZES: tuple[int, ...] = (50, 200)  # extra list sizes probed
CTRL_MULTIPLIERS: tuple[float, ...] = (0.0, 0.25, 0.5, 1.0, 2.0)  # x BN ctrl mean
TASK_SHARE_MIN: float = 0.05  # probe task flags used in at least this share
MAX_EXP_ARG: float = 88.0
BN_EPS: float = 1e-5
DECODER_EPS: float = 1e-6
TAIL_START: float = 0.5  # tail = rank above this fraction of the list
SIGN_TOL: float = 1e-3  # |delta| below this is neutral (amendment A1)

logger = get_logger(__name__)


class NumpyDecoder:
    """Numpy copy of the README ExpressionDecoder (eval mode)."""

    def __init__(self, name: str) -> None:
        folder = DECODER_DIR / name
        cfg = json.loads((folder / "config.json").read_text())
        self.name = name
        self.sd = load_file(folder / "model.safetensors")
        self.n_hidden = len(cfg["hidden_dims"])
        self.bn_mean = self.sd["bn0.running_mean"]
        self.bn_std = np.sqrt(self.sd["bn0.running_var"])

    def forward(self, features: np.ndarray, ctrl: np.ndarray) -> np.ndarray:
        x = np.concatenate([features, ctrl.reshape(-1, 1)], axis=1).astype(np.float32)
        x = (x - self.bn_mean) / np.sqrt(self.sd["bn0.running_var"] + BN_EPS)
        x = x * self.sd["bn0.weight"] + self.sd["bn0.bias"]
        for i in range(self.n_hidden):
            idx = 1 + 2 * i
            x = np.maximum(
                x @ self.sd[f"mlp.{idx}.weight"].T + self.sd[f"mlp.{idx}.bias"], 0
            )
        last = 1 + 2 * self.n_hidden
        out = x @ self.sd[f"mlp.{last}.weight"].T + self.sd[f"mlp.{last}.bias"]
        raw = out.reshape(-1)
        c = ctrl.reshape(-1).astype(np.float32)
        c_safe = c - np.where(raw >= 0, DECODER_EPS, -DECODER_EPS)
        exp_term = np.minimum(raw / c_safe, MAX_EXP_ARG)
        neg_delta = c_safe * (np.exp(exp_term) - 1.0)
        return np.where(raw > 0, raw, neg_delta) + DECODER_EPS

    def active_tasks(self) -> list[int]:
        return [i for i in range(8) if self.bn_mean[4 + i] >= TASK_SHARE_MIN]

    def typical_sizes(self) -> tuple[int, int]:
        return round(float(self.bn_mean[2])), round(float(self.bn_mean[3]))


def build_features(
    is_up: float, ranks: np.ndarray, n_up: int, n_down: int, task: int, rank_base: int
) -> np.ndarray:
    feats = np.zeros((len(ranks), 12), dtype=np.float32)
    feats[:, 0] = is_up
    feats[:, 1] = ranks + rank_base
    feats[:, 2] = n_up
    feats[:, 3] = n_down
    feats[:, 4 + task] = 1.0
    return feats


def probe_decoder(dec: NumpyDecoder) -> list[dict[str, float | int | str]]:
    rows: list[dict[str, float | int | str]] = []
    typ_up, typ_down = dec.typical_sizes()
    ctrl_mean = float(dec.bn_mean[12])
    sizes = [(typ_up, typ_down, "typical")] + [
        (s, s, f"short{s}") for s in SHORT_LIST_SIZES
    ]
    for n_up, n_down, size_tag in sizes:
        for task in dec.active_tasks():
            for mult in CTRL_MULTIPLIERS:
                ctrl_val = mult * ctrl_mean
                for is_up, n in ((1.0, n_up), (0.0, n_down)):
                    ranks = np.linspace(0, n - 1, N_RANK_POINTS).astype(int)
                    feats = build_features(is_up, ranks, n_up, n_down, task, 0)
                    ctrl = np.full(len(ranks), ctrl_val, dtype=np.float32)
                    delta = dec.forward(feats, ctrl)
                    expected_pos = is_up == 1.0
                    bad = delta < -SIGN_TOL if expected_pos else delta > SIGN_TOL
                    bad_notol = delta < 0 if expected_pos else delta > 0
                    tail = ranks >= TAIL_START * n
                    rho = spearmanr(ranks, np.abs(delta)).statistic
                    rows.append(
                        {
                            "decoder": dec.name,
                            "size_tag": size_tag,
                            "task": task,
                            "ctrl_mult": mult,
                            "direction": "up" if expected_pos else "down",
                            "n_list": n,
                            "inconsistent_frac": float(bad.mean()),
                            "inconsistent_frac_notol": float(bad_notol.mean()),
                            "inconsistent_tail_frac": float(bad[tail].mean()),
                            "delta_first": float(delta[0]),
                            "delta_median": float(np.median(delta)),
                            "delta_last": float(delta[-1]),
                            "rho_abs_delta_vs_rank": float(rho),
                        }
                    )
    return rows


def mass_and_crossing(dec: NumpyDecoder) -> list[dict[str, float | str]]:
    """Threshold-free view over the full typical-size list (task 7, ctrl = BN mean)."""
    n_up, n_down = dec.typical_sizes()
    ctrl_val = float(dec.bn_mean[12])
    rows: list[dict[str, float | str]] = []
    for is_up, n, name in ((1.0, n_up, "up"), (0.0, n_down, "down")):
        ranks = np.arange(n)
        ctrl = np.full(n, ctrl_val, dtype=np.float32)
        delta = dec.forward(build_features(is_up, ranks, n_up, n_down, 7, 0), ctrl)
        signed = delta if is_up == 1.0 else -delta  # positive = consistent
        wrong_mass = float(np.abs(delta[signed < 0]).sum() / np.abs(delta).sum())
        cross = np.where(signed < 0)[0]
        rows.append(
            {
                "decoder": dec.name,
                "direction": name,
                "n_list": n,
                "wrong_mass_frac": wrong_mass,
                "wrong_count_frac": float((signed < -SIGN_TOL).mean()),
                "first_wrong_rank_frac": float(cross[0] / n)
                if len(cross)
                else float("nan"),
            }
        )
    return rows


def encoding_effects(dec: NumpyDecoder) -> dict[str, float | str]:
    """Size of 0- vs 1-based rank and 0/1 vs +/-1 direction effects (typical)."""
    n_up, n_down = dec.typical_sizes()
    task = 7
    ctrl_val = float(dec.bn_mean[12])
    out: dict[str, float | str] = {"decoder": dec.name}
    ranks = np.linspace(0, n_up - 1, N_RANK_POINTS).astype(int)
    ctrl = np.full(len(ranks), ctrl_val, dtype=np.float32)
    d0 = dec.forward(build_features(1.0, ranks, n_up, n_down, task, 0), ctrl)
    d1 = dec.forward(build_features(1.0, ranks, n_up, n_down, task, 1), ctrl)
    scale = float(np.mean(np.abs(d0)))
    out["rank_base_rel_diff"] = float(np.mean(np.abs(d1 - d0)) / scale)
    f_pm = build_features(1.0, ranks, n_up, n_down, task, 0)
    f_pm[:, 0] = 1.0
    dn_bin = dec.forward(build_features(0.0, ranks, n_up, n_down, task, 0), ctrl)
    f_dn_pm = build_features(0.0, ranks, n_up, n_down, task, 0)
    f_dn_pm[:, 0] = -1.0
    dn_pm = dec.forward(f_dn_pm, ctrl)
    out["down_binary_vs_pm1_rel_diff"] = float(
        np.mean(np.abs(dn_pm - dn_bin)) / max(float(np.mean(np.abs(dn_bin))), 1e-9)
    )
    out["bn_dir_mean"] = float(dec.bn_mean[0])
    out["bn_dir_std"] = float(dec.bn_std[0])
    out["bn_ctrl_mean"] = ctrl_val
    out["typical_n_up"] = n_up
    out["typical_n_down"] = n_down
    return out


def plot_curves(decoders: list[NumpyDecoder]) -> None:
    fig, axes = plt.subplots(3, 5, figsize=(17, 9), sharey=False)
    for ax, dec in zip(axes.ravel(), decoders, strict=False):
        n_up, n_down = dec.typical_sizes()
        ctrl_val = float(dec.bn_mean[12])
        for is_up, n, color, label in (
            (1.0, n_up, "tab:red", "+GENE"),
            (0.0, n_down, "tab:blue", "-GENE"),
        ):
            ranks = np.arange(0, n)
            feats = build_features(is_up, ranks, n_up, n_down, 7, 0)
            ctrl = np.full(len(ranks), ctrl_val, dtype=np.float32)
            ax.plot(ranks, dec.forward(feats, ctrl), color=color, label=label)
        ax.axhline(0, color="k", lw=0.6)
        ax.set_title(dec.name)
        ax.set_xlabel("rank in list")
        ax.set_ylabel("decoded delta")
    for ax in axes.ravel()[len(decoders) :]:
        ax.axis("off")
    axes[0, 0].legend()
    fig.suptitle(
        "Decoded delta vs rank at typical list sizes, task flag 7, control = BN mean"
    )
    fig.tight_layout()
    fig.savefig(FIG_DIR / "phase1_delta_vs_rank.png", dpi=130)
    plt.close(fig)


def plot_heatmap(summary: pd.DataFrame) -> None:
    pivot = summary.pivot(
        index="decoder", columns="direction", values="inconsistent_frac"
    )
    fig, ax = plt.subplots(figsize=(5, 6))
    im = ax.imshow(pivot.values, vmin=0, vmax=1, cmap="magma_r", aspect="auto")
    ax.set_xticks(range(len(pivot.columns)), pivot.columns)
    ax.set_yticks(range(len(pivot.index)), pivot.index)
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            ax.text(
                j, i, f"{pivot.values[i, j]:.2f}", ha="center", va="center", fontsize=8
            )
    fig.colorbar(im, label="fraction of grid points with wrong sign")
    ax.set_title("Wrong-sign fraction, typical sizes, all tasks/controls")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "phase1_wrong_sign_heatmap.png", dpi=130)
    plt.close(fig)


def plot_mass(mass: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, col, title in (
        (axes[0], "wrong_mass_frac", "Share of |delta| mass with wrong sign"),
        (
            axes[1],
            "first_wrong_rank_frac",
            "Rank fraction where sign first turns wrong",
        ),
    ):
        pv = mass.pivot(index="decoder", columns="direction", values=col)
        pv.plot.bar(ax=ax, color={"up": "tab:red", "down": "tab:blue"})
        ax.set_title(title)
        ax.set_xlabel("")
        ax.set_ylim(0, 1)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "phase1_mass_and_crossing.png", dpi=130)
    plt.close(fig)


def main() -> None:
    start = time.perf_counter()
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    names = sorted(p.name for p in DECODER_DIR.iterdir() if p.is_dir())
    log_event(logger, "audit.decoder_sign", "ok", step="start", decoders=len(names))
    decoders = [NumpyDecoder(n) for n in names]
    rows = [r for d in decoders for r in probe_decoder(d)]
    grid = pd.DataFrame(rows)
    grid.to_csv(RESULT_DIR / "phase1_grid.csv", index=False)
    mass = pd.DataFrame([r for d in decoders for r in mass_and_crossing(d)])
    mass.to_csv(RESULT_DIR / "phase1_mass.csv", index=False)
    plot_mass(mass)
    enc = pd.DataFrame([encoding_effects(d) for d in decoders])
    enc.to_csv(RESULT_DIR / "phase1_encoding.csv", index=False)
    typical = grid[grid["size_tag"] == "typical"]
    summary = (
        typical.groupby(["decoder", "direction"])[
            ["inconsistent_frac", "inconsistent_tail_frac", "rho_abs_delta_vs_rank"]
        ]
        .mean()
        .reset_index()
    )
    summary.to_csv(RESULT_DIR / "phase1_summary.csv", index=False)
    plot_curves(decoders)
    plot_heatmap(summary)
    log_event(
        logger,
        "audit.decoder_sign",
        "ok",
        grid_rows=len(grid),
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("action=audit.decoder_sign outcome=error reason=unhandled")
        sys.exit(1)
