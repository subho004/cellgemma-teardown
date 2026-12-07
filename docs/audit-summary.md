# CellGemma audit: what we found (one page)

Computational results only. They say nothing about biology or the clinic. Full detail: `docs/audit-report.md`. Everything was re-run here from code and data, on a 16 GB Mac, using an 8-bit conversion of the official weights (a full-precision check was not possible and is untested).

## The four findings

1. **The shipped decoder flips signs on long ranked lists.** In 12 of 13 expression decoders, the tail of a ranked list decodes to the opposite sign of its +/- flag. 15 to 51% of the total predicted change has the wrong sign. Lists of 50 genes or fewer decode almost entirely wrong. The bulk L1000 decoder is fine.
2. **It matters, but only so much.** With perfect (oracle) lists, forcing the signs right raises Pearson delta by +0.03 to +0.19, in 7 of 7 perturbations. On real model lists the clamp gain is +0.02 to +0.03.
3. **Some evaluation data overlap the model's public pretraining sources.** Exact matches: sci-Plex 3, Replogle (K562, RPE1), Nadig, Papalexi. No match for Adamson, Dixit, Shifrut. A match means the data were available, not that they were used (the training list is not public).
4. **On held-out-by-metadata data, CellGemma did not beat a mean-shift-only baseline.**

| Set (single-gene perturbations, greedy) | CellGemma | Mean-shift only | Leave-one-out perturbed mean |
|---|---|---|---|
| Adamson K562 CRISPRi (n=65) | 0.183 | 0.215 | 0.453 |
| Norman K562 CRISPRa (n=44) | 0.287 | 0.356 | 0.589 |
| Replogle K562 essential (n=65) | 0.094 | 0.133 | 0.146 |
| Norman doubles K562 CRISPRa (n=125) | 0.440 | 0.395 | 0.621 |

(mean Pearson delta; higher is better)

## Does fixing the decoder help?

Clamping the signs and capping each list at 100 genes lifts CellGemma to roughly the mean-shift level on single-gene sets: Adamson 0.219 (baseline 0.215), Norman 0.348 (0.356), Replogle 0.129 (0.133). It removes the harm. It does not make CellGemma better than the baseline, and the Systema-style score (does it add anything beyond the average perturbation response) stays near zero or negative. Sampled decoding (T=0.7) gives the same picture on Adamson.

## Norman double perturbations (125 pairs)

The one place CellGemma clears the mean-shift baseline: 0.440 vs 0.395, and 0.496 with signs clamped (beats the baseline in 104 of 125 pairs). The additive baseline (sum of the two measured single-gene changes) scores 0.851 and wins in all 125 pairs. Norman is in CellGemma's fine-tuning data, so this is not clean evidence of generalisation.

## Leave-drug-out on Tahoe (A549, 40 drugs)

CellGemma ranks drug reversal with Spearman 0.230, ahead of structure-kNN (-0.054 in the same pool) and size-only controls (0.085 and 0.131). Tahoe is in its fine-tuning data, so this does not show generalisation to new drugs.

## Extra checks

- Replogle overlaps pretraining sources, Adamson does not. CellGemma scored no higher on Replogle, so there is no sign of a memorisation benefit. The two sets differ in other ways, so this does not settle it.
- Real generations hit the 8,192-token cap in roughly half of runs. This may come from the 8-bit conversion.
- Reversal baselines and the leave-drug-out test: `docs/reversal-report.md`.

## What this does and does not show

It does not refute the published claim. The authors evaluate 30 settings with retrained baselines; we ran three datasets, one cell-line family, with prompt and normalisation choices following the README. It does show that the decoder has a reproducible sign defect and that, in our setup, the model sits at or below a trivial baseline.

Open items: full-precision check (needs a GPU), CRISPRa-specific prompt and decoder for Norman, a test on drugs outside Tahoe.

Figures:

![decoder sign by rank](figures/phase1_wrong_sign_heatmap.png)
![oracle clamp test](figures/phase1b_oracle_sweep_adamson10x001.png)
![dataset overlap](figures/phase2_overlap_matrix.png)
![Adamson benchmark](figures/phase3_benchmark_adamson_mlx8bit.png)
![clamp and cap sweep](figures/phase4_fix_cap_clamp.png)
![Norman doubles](figures/phase4_combos.png)
![leave-drug-out](figures/reversal_cellgemma.png)
