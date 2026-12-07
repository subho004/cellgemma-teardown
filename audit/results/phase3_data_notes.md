# Phase 3 data prep notes (2026-12-04)

Status: PARTIAL (Adamson built; Norman and Replogle still downloading as of 23:49). Scripts are written and tested; only one of five files is downloaded. See "Blocker".

## Files
| File | Where | State |
|---|---|---|
| `scripts/fetch_scperturb.py` | Zenodo 7041849 (CC BY 4.0), md5 from API, resumable Range into `*.part`, then rename | idempotent; re-run to resume |
| `scripts/build_pseudobulk.py` | h5ad (backed, 4000-row chunks) to `data/pseudobulk/<dataset>.npz` and `audit/results/phase3_pseudobulk_stats.json` | tested on Adamson 10X001 only; skips datasets whose inputs are missing |
| `data/scperturb/AdamsonWeissman2016_GSM2406675_10X001.h5ad` | 34.6 MB | downloaded, md5 verified |
| the other four h5ad files | about 3.5 GB | NOT yet downloaded (partials in `*.part`) |

## Blocker
Zenodo throttled to about 10 to 40 KB/s aggregate during this session (12 parallel connections gave about 230 KB/s total). The remaining 3.5 GB would take many hours at that rate. A detached `fetch_scperturb.py` was left running and resumes from the byte offset of each `.part`; if it has stopped, re-run `uv run python scripts/fetch_scperturb.py`, then `uv run python scripts/build_pseudobulk.py`.

## Normalization (verified from `controls_sample.json`)
CellGemma k562 control cells (100 cells, 18,238 genes) have `sum(expm1(x))` = 12,142.000 for every cell (std 0.0013), so the stored values are counts scaled to a constant total over that gene list, then log1p. The tahoe sample has a constant 1,543 over its 19,720 genes. Decision: `TARGET_SUM = 12142`, applied per cell over the genes shared with the k562 vocabulary (not the whole h5ad), then `log1p`. Because the constant is exact, the "mean expm1 sum matches" check holds by construction. The sum of expm1 of a pseudobulk mean-of-log is lower (about 10,460 for Adamson) as expected from Jensen's inequality; that is not a bug.

## Inputs seen so far (Adamson 10X001 only)
- `X` holds raw integer counts (float32 storage, integer values, max 511 in the first sample). Raw counts, so the script normalizes from scratch; it logs `integer_counts` per file and the other datasets must be checked the same way (Norman "filtered" and Replogle are expected to be counts; confirm in `phase3_pseudobulk_stats.json`).
- obs perturbation column: `perturbation`. Labels look like `CREB1_pDS269`; control guide is `62(mod)_pBA581`; `*` marks ambiguous cells (dropped). The script strips `_pDS###`/`_pBA###` and uses `CONTROL` for `62(mod)*`. Guess to verify: the pBA581 guide being the non-targeting control (taken from the label only).
- Gene symbols are the var index (35,631 unique uppercase symbols). Overlap with k562 vocabulary: 16,463 of 18,238; with tahoe vocabulary: 17,705 of 19,720. The k562 and tahoe vocabularies share 18,127 genes. Missing genes are zero-filled in the output, and `gene_present` marks which columns are real.
- Adamson 10X001 alone: 7 targets kept (477 to 696 cells each), 1,769 control cells, minimum 477 cells. Split-half correlation of the control mean between random halves: 0.9987.

## Output npz keys
`genes` (uppercase, k562 order), `gene_present`, `pert_names`, `n_cells`, `mean_expr` (n_perts x n_genes float32 mean log-normalized), `control_mean`, `control_n_cells`, `half_a_mean`, `half_b_mean`, `half_a_n`, `half_b_n`, `control_half_a_mean`, `control_half_b_mean`, `target_sum`, `seed`. Halves are a seeded balanced random split per perturbation (SEED=0). Perturbations under MIN_CELLS=20 are dropped (count recorded in the stats json).

## Caveats
- Adamson's three GEM groups are pooled into one dataset; batch effects are not corrected.
- Mean of log-normalized values (not log of mean) matches how the model sees per-cell values, but is not what a bulk-RNA delta would use.
- Leakage status: CellGemma lists Norman and Nadig/Replogle as training data and does not list Adamson, so Adamson is the cleaner held-out set.
- Norman combos keep the label as given (`A+B`); counts of single vs combo are in the stats json once built.

## Update 23:49: Adamson built (`data/pseudobulk/adamson.npz`, 24.5 MB)
- Pools 10X001, 10X005, 10X010: 102 perturbations kept, all single, 2 dropped under 20 cells, minimum 33 cells, median 604, 12,430 control cells. 16,463 of 18,238 k562 genes present (all in the tahoe vocabulary too); 13,004 detected in controls.
- Control guides differ per file: `62(mod)_pBA581`, `63(mod)_pBA580`, `Gal4-4(mod)_pBA582`, `3x_neg_ctrl_pMJ144-*`. All are pooled into CONTROL. Guide suffixes `_pDS/_pBA/_pMJ###` are stripped.
- Caveat: 10X005 is a different design (UPR-arm combinations). Its non-gene labels (`ATF6_only`, `PERK_only`, `IRE1_only`, `ATF6_PERK`, `ATF6_IRE1`, `PERK_IRE1`, `ATF6_PERK_IRE1`) remain as perturbations; drop them before gene-level evaluation.
- Another agent added a pilot spec `adamson_10x001` (7 perts); it is a separate output.

## Update: Norman built (`data/pseudobulk/norman.npz`, 53 MB)
- X is raw integer counts (111,445 cells, 33,694 genes). 17,116 of 18,238 k562 genes present (all also in the tahoe vocabulary); 13,415 detected in controls.
- 236 perturbations kept, none dropped under 20 cells (min 54, median 352.5): 105 single, 131 combos. Combos use `_` as the separator (`AHR_FEV`), not `+`. 11,855 control cells.
- Mean split-half Pearson of the delta profiles (half minus control half), all genes: 0.755. Rough noise-ceiling indicator only.
- Bug fixed on the way: the Norman label `control` had been kept as a perturbation instead of the control group.
