"""Build per-perturbation pseudobulk npz files from scPerturb h5ad files; run after fetch_scperturb.py.

Streams each h5ad in row chunks (backed mode), restricts to the CellGemma k562
gene vocabulary, scales every cell to TARGET_SUM over those genes, applies
log1p, and averages per perturbation. Also stores split-half means (for noise
ceilings) and the control mean. Idempotent: existing npz outputs are skipped.
"""

import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

import anndata as ad  # noqa: E402
import numpy as np  # noqa: E402
import scipy.sparse as sp  # type: ignore[import-untyped]  # noqa: E402

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
IN_DIR: Path = ROOT_DIR / "data" / "scperturb"
OUT_DIR: Path = ROOT_DIR / "data" / "pseudobulk"
CONTROLS_JSON: Path = ROOT_DIR / "data" / "cellgemma" / "controls_sample.json"
STATS_JSON: Path = ROOT_DIR / "audit" / "results" / "phase3_pseudobulk_stats.json"
TARGET_SUM: float = (
    12142.0  # CellGemma k562 control cells: sum(expm1(x)) = 12,142 over 18,238 genes
)
MIN_CELLS: int = 20  # drop perturbations with fewer cells
SEED: int = 0  # split-half assignment
CHUNK_ROWS: int = 4000
PERT_COLUMN: str = "perturbation"
CONTROL_LABEL: str = "CONTROL"  # unified control group name
GENE_COLUMN_CANDIDATES: tuple[str, ...] = (
    "gene_symbol",
    "gene_name",
    "symbol",
    "index",
)
OVERWRITE: bool = False

logger = get_logger(__name__)


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    files: tuple[str, ...]
    is_control: Callable[[str], bool]
    clean_label: Callable[[str], str | None]  # None drops the cell
    combo_sep: str = "_"  # separates genes in combination labels (Norman: A_B)


def _adamson_label(raw: str) -> str | None:
    if raw == "*" or raw.strip() == "":
        return None
    if _adamson_is_control(raw):
        return "CONTROL"
    return re.sub(r"_p(DS|BA|MJ)\d+(-\d+)?$", "", raw)


def _adamson_is_control(raw: str) -> bool:
    """Non-targeting controls: (mod)_pBA### guides and 3x_neg_ctrl guides."""
    return "(mod)_pBA" in raw or "neg_ctrl" in raw


DATASETS: tuple[DatasetSpec, ...] = (
    DatasetSpec(
        "norman",
        ("NormanWeissman2019_filtered.h5ad",),
        lambda s: s == "control",
        lambda s: CONTROL_LABEL if s == "control" else s,
    ),
    DatasetSpec(
        "adamson",
        (
            "AdamsonWeissman2016_GSM2406675_10X001.h5ad",
            "AdamsonWeissman2016_GSM2406677_10X005.h5ad",
            "AdamsonWeissman2016_GSM2406681_10X010.h5ad",
        ),
        _adamson_is_control,
        _adamson_label,
        combo_sep="+",
    ),
    DatasetSpec(  # pilot: one Adamson 10x sample only (7 perturbations)
        "adamson_10x001",
        ("AdamsonWeissman2016_GSM2406675_10X001.h5ad",),
        _adamson_is_control,
        _adamson_label,
        combo_sep="+",
    ),
    DatasetSpec(
        "replogle_k562_essential",
        ("ReplogleWeissman2022_K562_essential.h5ad",),
        lambda s: s == "control",
        lambda s: CONTROL_LABEL if s == "control" else s,
        combo_sep="+",
    ),
)


def load_vocabs() -> tuple[list[str], set[str]]:
    data = json.loads(CONTROLS_JSON.read_text())
    return [g.upper() for g in data["k562"]["genes"]], {
        g.upper() for g in data["tahoe"]["genes"]
    }


def gene_index_map(
    adata: ad.AnnData, vocab: list[str]
) -> tuple[np.ndarray, np.ndarray, str]:
    """Return (source columns, output positions, source label) for the best symbol column."""
    pos = {g: i for i, g in enumerate(vocab)}
    best: tuple[int, list[str], str] | None = None
    for col in GENE_COLUMN_CANDIDATES:
        values = adata.var.index if col == "index" else adata.var.get(col)
        if values is None:
            continue
        symbols = [str(v).upper() for v in values]
        hits = sum(1 for s in set(symbols) if s in pos)
        if best is None or hits > best[0]:
            best = (hits, symbols, col)
    if best is None:
        raise ValueError("no gene symbol column found")
    _, symbols, col = best
    src: list[int] = []
    dst: list[int] = []
    seen: set[str] = set()
    for i, s in enumerate(symbols):
        if s in pos and s not in seen:
            seen.add(s)
            src.append(i)
            dst.append(pos[s])
    return np.array(src), np.array(dst), col


def read_labels(spec: DatasetSpec) -> list[np.ndarray]:
    out = []
    for fname in spec.files:
        a = ad.read_h5ad(IN_DIR / fname, backed="r")
        raw = ["" if v is None or v != v else str(v) for v in a.obs[PERT_COLUMN]]
        a.file.close()
        out.append(np.array([spec.clean_label(s) or "" for s in raw], dtype=object))
    return out


def plan_groups(
    labels: list[np.ndarray],
) -> tuple[list[str], list[np.ndarray], dict[str, int], int]:
    """Choose kept perturbations, balanced half assignment per cell.

    Returns (group names with control first, per-file group ids (-1 = dropped),
    full cell counts per label, number of dropped perturbation labels).
    """
    allv = np.concatenate(labels)
    uniq, counts = np.unique(allv, return_counts=True)
    count_map = {str(u): int(c) for u, c in zip(uniq, counts, strict=True) if u != ""}
    kept = sorted(
        k for k, c in count_map.items() if c >= MIN_CELLS and k != CONTROL_LABEL
    )
    names = [CONTROL_LABEL, *kept]
    gid = {n: i for i, n in enumerate(names)}
    dropped = sum(
        1 for k, c in count_map.items() if c < MIN_CELLS and k != CONTROL_LABEL
    )
    return (
        names,
        [np.array([gid.get(s, -1) for s in lab]) for lab in labels],
        count_map,
        dropped,
    )


def assign_halves(group_ids: list[np.ndarray], n_groups: int) -> list[np.ndarray]:
    """Random balanced split of each group's cells into halves 0/1 (seeded)."""
    rng = np.random.default_rng(SEED)
    flat = np.concatenate(group_ids)
    half = np.zeros(len(flat), dtype=np.int8)
    order = rng.permutation(len(flat))
    seen = np.zeros(n_groups, dtype=np.int64)
    for idx in order:  # python loop over cells; O(N) and cheap vs I/O
        g = flat[idx]
        if g >= 0:
            half[idx] = seen[g] % 2
            seen[g] += 1
    splits = np.cumsum([len(g) for g in group_ids])[:-1]
    return np.split(half, splits)


def normalise_chunk(x: sp.csr_matrix) -> sp.csr_matrix:
    totals = np.asarray(x.sum(axis=1)).ravel()
    scale = np.where(totals > 0, TARGET_SUM / np.maximum(totals, 1e-12), 0.0)
    x = sp.diags(scale.astype(np.float32)) @ x
    x = x.tocsr()
    x.data = np.log1p(x.data)
    return x


def accumulate(spec: DatasetSpec, vocab: list[str]) -> dict[str, object]:
    labels = read_labels(spec)
    names, gids, count_map, dropped = plan_groups(labels)
    halves = assign_halves(gids, len(names))
    n_groups, n_genes = len(names), len(vocab)
    sums = np.zeros((n_groups, 2, n_genes), dtype=np.float64)
    cells = np.zeros((n_groups, 2), dtype=np.int64)
    info: dict[str, dict[str, Any]] = {}
    present = np.zeros(n_genes, dtype=bool)  # vocab genes found in the h5ad
    for fi, fname in enumerate(spec.files):
        a = ad.read_h5ad(IN_DIR / fname, backed="r")
        src, dst, col = gene_index_map(a, vocab)
        present[dst] = True
        info[fname] = {
            "n_obs": a.n_obs,
            "n_vars": a.n_vars,
            "gene_col": col,
            "shared_k562": len(src),
        }
        g_all, h_all = gids[fi], halves[fi]
        for start in range(0, a.n_obs, CHUNK_ROWS):
            stop = min(start + CHUNK_ROWS, a.n_obs)
            g, h = g_all[start:stop], h_all[start:stop]
            if not (g >= 0).any():
                continue
            x: Any = a.X[start:stop]  # type: ignore[index]
            x = sp.csr_matrix(x) if not sp.issparse(x) else x.tocsr()
            x = x[:, src]
            if start == 0:
                sample = x.data[:10000]
                info[fname]["integer_counts"] = bool(
                    np.allclose(sample, np.round(sample))
                )
                info[fname]["x_max_sample"] = (
                    float(sample.max()) if len(sample) else 0.0
                )
            x = normalise_chunk(x.astype(np.float32))
            rows = np.flatnonzero(g >= 0)
            key = g[rows] * 2 + h[rows]
            ind = sp.csr_matrix(
                (np.ones(len(rows), dtype=np.float32), (key, np.arange(len(rows)))),
                shape=(n_groups * 2, len(rows)),
            )
            part = (ind @ x[rows]).tocsr()
            for k in np.unique(key):
                row = part.getrow(k).toarray().ravel()
                gi, hi = divmod(int(k), 2)
                sums[gi, hi, dst] += row
                cells[gi, hi] += int((key == k).sum())
            log_event(
                logger,
                "pseudobulk.chunk",
                "ok",
                target=f"{spec.name}:{fname}",
                rows=stop,
            )
        a.file.close()
    return {
        "names": names,
        "sums": sums,
        "cells": cells,
        "count_map": count_map,
        "dropped": dropped,
        "info": info,
        "present": present,
    }


def save(
    spec: DatasetSpec, vocab: list[str], tahoe: set[str], res: dict[str, object]
) -> dict[str, object]:
    names: list[str] = res["names"]  # type: ignore[assignment]
    sums: np.ndarray = res["sums"]  # type: ignore[assignment]
    cells: np.ndarray = res["cells"]  # type: ignore[assignment]
    present: np.ndarray = res["present"]  # type: ignore[assignment]
    # sums are over the vocab-ordered gene axis: scatter above used dst, so already aligned
    n = cells.sum(axis=1)
    mean = (sums.sum(axis=1) / np.maximum(n, 1)[:, None]).astype(np.float32)
    half_mean = (sums / np.maximum(cells, 1)[:, :, None]).astype(np.float32)
    pert_idx = slice(1, None)
    out = OUT_DIR / f"{spec.name}.npz"
    tmp = out.with_name(out.name + ".tmp.npz")
    np.savez(
        tmp,
        genes=np.array(vocab),
        gene_present=present,
        pert_names=np.array(names[1:]),
        n_cells=n[pert_idx],
        mean_expr=mean[pert_idx],
        control_mean=mean[0],
        control_n_cells=np.array(n[0]),
        half_a_mean=half_mean[pert_idx, 0],
        half_b_mean=half_mean[pert_idx, 1],
        half_a_n=cells[pert_idx, 0],
        half_b_n=cells[pert_idx, 1],
        control_half_a_mean=half_mean[0, 0],
        control_half_b_mean=half_mean[0, 1],
        target_sum=np.array(TARGET_SUM),
        seed=np.array(SEED),
    )
    tmp.rename(out)
    pert_names = names[1:]
    combos = sum(1 for p in pert_names if spec.combo_sep in p)
    detected = int((mean[0] > 0).sum())
    return {
        "dataset": spec.name,
        "n_perts_kept": len(pert_names),
        "n_single": len(pert_names) - combos,
        "n_combo": combos,
        "n_perts_dropped_lt_min_cells": res["dropped"],
        "min_cells_kept": int(n[pert_idx].min()),
        "median_cells_kept": float(np.median(n[pert_idx])),
        "control_cells": int(n[0]),
        "genes_in_output": len(vocab),
        "genes_present_in_h5ad": int(present.sum()),
        "genes_detected_in_control": detected,
        "tahoe_vocab_overlap_with_present_genes": len(
            tahoe & {g for g, p in zip(vocab, present, strict=True) if p}
        ),
        "files": res["info"],
    }


def main() -> None:
    start = time.perf_counter()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    STATS_JSON.parent.mkdir(parents=True, exist_ok=True)
    vocab, tahoe = load_vocabs()
    log_event(
        logger,
        "pseudobulk.build",
        "ok",
        step="start",
        k562=len(vocab),
        tahoe=len(tahoe),
    )
    stats: dict[str, object] = (
        json.loads(STATS_JSON.read_text()) if STATS_JSON.exists() else {}
    )
    for spec in DATASETS:
        out = OUT_DIR / f"{spec.name}.npz"
        missing = [f for f in spec.files if not (IN_DIR / f).exists()]
        if missing or (out.exists() and not OVERWRITE):
            log_event(
                logger,
                "pseudobulk.build",
                "ok",
                target=spec.name,
                status="skipped",
                missing=len(missing),
            )
            continue
        t0 = time.perf_counter()
        res = accumulate(spec, vocab)
        stats[spec.name] = save(spec, vocab, tahoe, res)
        tmp = STATS_JSON.with_name(STATS_JSON.name + ".tmp")
        tmp.write_text(json.dumps(stats, indent=2))
        tmp.rename(STATS_JSON)
        log_event(
            logger,
            "pseudobulk.build",
            "ok",
            target=spec.name,
            perts=stats[spec.name]["n_perts_kept"],  # type: ignore[index]
            dur_ms=int((time.perf_counter() - t0) * 1000),
        )
    log_event(
        logger,
        "pseudobulk.build",
        "ok",
        dur_ms=int((time.perf_counter() - start) * 1000),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("pseudobulk.build outcome=error")
        sys.exit(1)
