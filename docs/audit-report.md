# CellGemma reproducibility audit: report

Status: complete, including the Phase 4 extensions (clamp and cap fix test, enlarged Adamson and Replogle sets, sampled decoding, Norman doubles; sections 8 to 10). Catch-up log: `docs/PROGRESS.md`. Plan: `docs/audit-plan.md`. Pre-registered hypotheses: `audit/preregistration.md`.

All results are computational. They say nothing about clinical or biological truth. Evidence is marked VERIFIED (re-run here from code and data) or UNVERIFIED.

## 1. Summary

| # | Question | Answer | Status |
|---|---|---|---|
| 1 | Does the shipped Stage-2 decoder respect the +/- sign of a ranked list? | In 12 of 13 single-cell decoders the tail of a ranked list decodes to the opposite sign. 15 to 51% of the absolute delta mass has the wrong sign. The L1000 bulk decoder is the exception. | VERIFIED |
| 2 | Does that matter? (oracle lists, Adamson K562) | Yes in an upper-bound test: clamping signs raised Pearson delta by +0.034 (n=25) to +0.193 (n=1000) in 7 of 7 perturbations. | VERIFIED (upper bound) |
| 3 | Do the evaluation datasets overlap the model's pretraining sources? | Exact overlaps: sci-Plex 3, Replogle 2022 (K562 and RPE1), Nadig 2025, Papalexi. Adamson, Dixit, Shifrut: none (strong test). | VERIFIED for metadata, UNVERIFIED for actual use (the 717-dataset list is not public) |
| 4 | On a clean-ish held-out set (Adamson), does CellGemma beat simple baselines? | No. CellGemma 0.183 mean Pearson delta vs mean-shift-only 0.215 vs leave-one-out perturbed mean 0.453 (n=65; the first n=35 gave 0.182, 0.222, 0.442). | VERIFIED, with caveats in section 6 |

Bottom line: on this one cell line and this local 8-bit build, the data do not reproduce the headline claim that CellGemma beats a mean-shift baseline. They do not refute it either (section 6).

## 2. Phase 1: decoder sign audit

Method: `scripts/audit_decoder_sign.py`. A numpy copy of the README `ExpressionDecoder` matches the PyTorch class (max abs error about 1e-6 over all 13 decoders). Ranked lists of length 10 to 1000 are decoded with +GENE and -GENE flags and the sign of each decoded change is checked. A change below 1e-3 counts as no change (Amendment A1; the decoder adds 1e-6, so a strict test over-counts).

Findings (tables: `audit/results/phase1_summary.csv`, `phase1_mass.csv`, `phase1_encoding.csv`):
- Wrong-sign tail: 12 of 13 decoders. The first wrong rank sits at 40 to 75% of the list. Wrong-sign mass is 15 to 51% of total |delta|.
- BatchNorm std of the direction input is 0.47 to 0.50 in all 13 decoders, so direction was trained as binary 0/1, as the README says (H3 confirmed).
- Rank base (0 vs 1) changes outputs by 0.2 to 2.0%, above 1% in 7 decoders. Small effect.
- Lists of 50 genes or fewer decode almost entirely with the wrong sign, because they lie outside the decoder's training range.
- Cause not determined.

![delta vs rank](figures/phase1_delta_vs_rank.png)
![wrong-sign heatmap](figures/phase1_wrong_sign_heatmap.png)
![mass and crossing](figures/phase1_mass_and_crossing.png)

## 3. Phase 1b: oracle test (Adamson K562 CRISPRi, one 10x sample, 7 perturbations, `k562` decoder)

Oracle lists are built from the true expression change, so the signs are right by construction. Pre-registered predictions O1 to O4 were all met (`audit/results/phase1b_decisions.json`):
- O1: decoded residual beats mean-shift-only in 7 of 7.
- O2: sign-clamping raises Pearson delta in 7 of 7, +0.034 at n=25 up to +0.193 at n=1000 (0.569 vs 0.376).
- O3: shuffling ranks loses 0.37 residual correlation.
- O4: the diagonal beats the off-diagonal in the cross-perturbation matrix in 7 of 7 (0.39 vs 0.25).
- Split-half noise ceiling 0.453 (Spearman-Brown 0.62).
- Transfer probe: the matched `k562` decoder gave 0.243, while tahoe gave 0.513 and sciplex 0.508. The matched decoder is not the best on this data.

Caveat: this is an upper bound for the clamp, because real model tails are noisy (section 4).

![oracle sweep](figures/phase1b_oracle_sweep_adamson10x001.png)
![oracle cross matrix](figures/phase1b_oracle_cross_adamson10x001.png)
![decoder transfer](figures/phase1b_decoder_transfer_adamson10x001.png)

## 4. Phase 3: real generations on Adamson (held out by metadata)

Setup: official `google/cellgemma-e4b` weights converted by us to 8-bit MLX (BF16 does not fit in 16 GB RAM). Prompt in README format with the control mean as Source. Scoring: `scripts/analyze_benchmark.py`; pseudobulk normalised to a total of 12,142 per cell over the k562 genes, then log1p.

### 4.1 Pilot: 7 perturbations, 28 runs (3 sampled at T=0.7 plus 1 greedy each)

| Prediction | Result |
|---|---|
| B1 beats mean-shift-only (>=5/7) | pass, 6/7, values near 0 |
| B2 beats leave-one-out perturbed mean (>=5/7) | FAIL, 0/7 |
| B3 Systema-style >0 (>=5/7) | pass, 5/7, values 0.03 to 0.18 |
| B4 target gene in the -GENE list (>=4/7) | FAIL, 2/7 |
| B5 clamp gain >=0.02 | FAIL, mean -0.001 |
| B6 centroid match above chance | FAIL, 1/7 = chance |

17 of 28 runs hit the 8,192-token cap.

### 4.2 Scale-up: greedy, 35 scored perturbations

| Quantity | Value |
|---|---|
| CellGemma mean Pearson delta (README decoder) | 0.182 |
| Mean-shift-only baseline | 0.222 |
| Leave-one-out perturbed mean | 0.442 |
| B1 beats mean-shift-only | FAIL, 9/35 |
| B2 beats leave-one-out mean | FAIL, 8/35 |
| B3 Systema-style >0 | 22/35 = 63%, below the 71% bar |
| B4 target in -GENE list | 17/35 = 49%, below the bar |
| B5 clamp gain | +0.0205, marginal pass (pilot: -0.001, so inconclusive) |
| B6 centroid match | 2/35 = 5.7% vs chance 1.2% (two hits) |
| Runs that hit the token cap | 19/35 |

The pre-registered thresholds were written for n=7 and applied here as fractions. Pearson delta on a set dominated by essential-gene knockdowns is driven by the shared stress response, which is why mean-shift-only reaches 0.22.

![benchmark pilot](figures/phase3_benchmark_adamson10x001_mlx8bit.png)
![benchmark adamson](figures/phase3_benchmark_adamson_mlx8bit.png)
![on-target recovery](figures/phase3_ontarget_adamson_mlx8bit.png)

Files: `audit/results/phase3_benchmark_*_adamson_mlx8bit.*`, `phase3_decisions_pilot.md`, `phase3_decisions_adamson.md`.

## 5. Phase 2: pretraining overlap (metadata only)

Matched against CELLxGENE Discover, the Human Cell Atlas and scBaseCount. See `audit/results/phase2_notes.md` and `phase2_overlap.csv`.

| Dataset | Result |
|---|---|
| sci-Plex 3 | exact match in CELLxGENE Discover |
| Replogle 2022 (K562) | 6,237 of 7,883 SRX in scBaseCount 2026-01-12 |
| Replogle RPE1 | 1,698 of 1,848 SRX |
| Nadig 2025 | 2,063 of 2,240 SRX |
| Papalexi | 8 of 14 SRX |
| Norman, Tahoe-100M, EmeraldBay, VCC, Parse, Dong, TISCH2, L1000 | none found, several weakly tested |
| Adamson | 0 of 17 SRX (strong test) |
| Dixit, Shifrut | 0 of 6 and 0 of 8 SRX |
| Frangieh | none, weak test (controlled-access raw data) |

A match means the data were available to the pipeline, not that CellGemma was trained on them. The 717-dataset list is not public.

![overlap matrix](figures/phase2_overlap_matrix.png)

### Replogle K562 essential (source IS in scBaseCount), 39 scored perturbations, greedy

| Quantity | Replogle (overlap found) | Adamson (no overlap found) |
|---|---|---|
| CellGemma mean Pearson delta | 0.087 | 0.182 |
| Mean-shift-only | 0.108 | 0.222 |
| Leave-one-out perturbed mean | 0.122 | 0.442 |
| Beats mean-shift-only | 21/39 | 9/35 |
| Beats leave-one-out mean | 15/39 | 8/35 |
| Systema-style >0 | 7/39 | 22/35 |
| Target in -GENE list | 14/39 | 17/35 |
| Clamp gain | +0.007 | +0.0205 |
| Centroid top-1 | 0/39 | 2/35 |
| Runs at token cap | 12/39 | 19/35 |

Reading: there is no sign that overlap with a pretraining source helps. CellGemma sits just under the mean-shift baseline on both sets, and its absolute scores are lower on Replogle. Replogle's perturbations are broad essential-gene knockdowns with weak, mostly shared effects (leave-one-out mean only 0.12), so the two datasets differ in more than overlap and this does not isolate leakage. Files: `audit/results/phase3_benchmark_*_replogle_mlx8bit.*`.

### Norman (no overlap found, weakly tested), 44 scored single perturbations, greedy

CellGemma mean Pearson delta 0.287, mean-shift-only 0.356, leave-one-out perturbed mean 0.589. Beats mean-shift-only 12/44, beats leave-one-out mean 4/44, Systema-style >0 in 14/44, target in the -GENE list 6/44, clamp gain +0.032, centroid top-1 1/44 (chance 1/98), 19/44 runs at the token cap. Same pattern as Adamson and Replogle: below the mean-shift baseline. Norman combinations were not run. Files: `audit/results/phase3_benchmark_*_norman_mlx8bit.*`.

![norman benchmark](figures/phase3_benchmark_norman_mlx8bit.png)

![replogle benchmark](figures/phase3_benchmark_replogle_mlx8bit.png)

## 6. Limits

- One cell line family (K562): Adamson and Replogle at n=65 each, Norman 44 singles and 125 doubles. Greedy for all main results; sampled decoding only on Adamson (section 10).
- The model is an 8-bit conversion we made. A BF16 reference could not run on 16 GB, so 8-bit versus BF16 fidelity is UNVERIFIED. The high rate of runs hitting the token cap (17/28 and 19/35) may be a quantisation artefact.
- 4-bit was tested in the smoke test and is not faithful, so it was not used.
- The oracle clamp gain is an upper bound. Real clamp gain is within noise.
- Normalisation, the control reference and the decoder choice are our choices following the README, not the authors' code. A different pipeline could score differently.
- The authors' report evaluates 30 settings with retrained baselines. We covered one dataset here, so we do not compare against their numbers.
- Norman is a CRISPRa dataset, but prompts used the documented `Gene knockdown:` wording and the k562 decoder for baseline and decoding (the README documents no activation wording; a dedicated norman decoder exists). This may handicap CellGemma on Norman and is untested.
- The cap and clamp settings in section 8 were chosen on Adamson; Norman and Replogle serve as out-of-sample checks.
- No clinical or biological conclusions follow from this.

## 7. Reproduce

```bash
uv run python scripts/audit_decoder_sign.py
uv run python scripts/audit_decoder_oracle.py
uv run python scripts/audit_pretraining_overlap.py
data/envs/mlx/bin/python scripts/generate_cellgemma_outputs.py
uv run python scripts/analyze_benchmark.py
data/envs/mlx/bin/python scripts/generate_cellgemma_extra.py   # more perturbations, Norman doubles, sampled runs
uv run python scripts/eval_fix.py                              # clamp and cap, all sets, greedy and sampled
uv run python scripts/analyze_combos.py                        # Norman doubles
```

Config constants sit at the top of each script. Data under `data/` is git-ignored.

## 8. Phase 4: does a sign-clamp plus a length cap fix it?

Method: `scripts/eval_fix.py` (offline, no GPU). Greedy decoding is a causal prefix, so cutting a finished generation to its first N genes per direction gives the same list a generation-time cap of N would give, as long as the cap is applied per direction after parsing. A token cap on the raw text would cut both directions together, which is a small difference. Each cap in {25, 50, 100, 200, 400, 1000, none} is crossed with the clamp on or off (up-list deltas floored at 0, down-list deltas capped at 0). Outputs: `audit/results/phase4_fix_runs.csv`, `phase4_fix_summary.csv`; figure `figures/phase4_fix_cap_clamp.png`.

Mean Pearson delta (greedy runs). Adamson and Replogle were enlarged from 35 and 39 to 65 perturbations each (30 extra, drawn at random with a fixed seed from the remaining ones); with the larger sets Adamson's gain over the baseline shrank (0.219 vs 0.215, beats the baseline in 39 of 65):

| Dataset (n) | Unfixed | Clamp only | Cap 100 + clamp | Mean-shift only | Leave-one-out mean |
|---|---|---|---|---|---|
| Adamson (65) | 0.183 | 0.203 | 0.219 | 0.215 | 0.453 |
| Norman singles (44) | 0.287 | 0.320 | 0.348 | 0.356 | 0.589 |
| Replogle (65) | 0.094 | 0.100 | 0.129 | 0.133 | 0.146 |

Reading:
- The fix removes the harm and no more. Cap 100 plus clamp lifts CellGemma by +0.03 to +0.06 on Adamson and Norman and about +0.02 on Replogle, which brings it level with the mean-shift-only baseline and not above it.
- Adamson is the only set where it edges ahead (0.219 vs 0.215 at n=65; 0.227 vs 0.222 at the earlier n=35), and that difference is within noise.
- The cap was picked on Adamson, so Adamson is partly fitted. On the two other datasets the same setting stays just under mean-shift-only (Norman 0.348 vs 0.356, Replogle 0.129 vs 0.133).
- A cap without the clamp helps less (Adamson 0.208). Short lists decode almost entirely with the wrong sign (wrong-sign mass about 0.47 at cap 100, 0.99 at cap 25, measured on the n=35 run), so the clamp does most of the work.
- Systema-style score (prediction minus leave-one-out mean) stays near zero or negative after the fix on all three sets. The lists add no perturbation-specific signal beyond what the baseline gives.
- The curves fall as more of the list is kept and meet the mean-shift line as it shrinks: the more of CellGemma's list is used, the worse the score, on all three sets.
- None of the fixed variants approaches the leave-one-out perturbed mean.

Conclusion: the decoder sign problem is real and the clamp-plus-cap repairs it, so it matters for anyone using the shipped decoders on real lists. It is not what limits CellGemma on these sets: even repaired, it matches the mean-shift baseline and does not beat it.

![clamp and cap sweep](figures/phase4_fix_cap_clamp.png)

## 9. Phase 4: Norman double perturbations (125 pairs, greedy)

Method: `scripts/generate_cellgemma_extra.py` (generation, prompt = one `Gene knockdown:` entry per gene per the README, newline-separated; the separator is our choice) and `scripts/analyze_combos.py`. 125 of the 131 doubles have knowledge-graph sentences for both genes; six were skipped. Outputs: `audit/results/phase4_combos_*`, figure `figures/phase4_combos.png`. 45 of 125 runs hit the token cap.

| Predictor | Mean Pearson delta |
|---|---|
| Mean-shift only | 0.395 |
| CellGemma (README decoder) | 0.440 |
| CellGemma, signs clamped | 0.496 |
| CellGemma, clamped, cap 100 | 0.435 |
| Leave-one-out perturbed mean | 0.621 |
| Additive baseline (sum of the two measured single-gene changes) | 0.851 |

Counts: the README decoder beats mean-shift-only in 81 of 125 pairs; clamped, in 104 of 125. The clamped model beats the leave-one-out mean in 25 of 125 and the additive baseline in 0 of 125.

Reading:
- Doubles are the first set where CellGemma clears the mean-shift baseline, and the clamp adds a clear +0.056 here, more than on singles. The cap does not help on doubles (0.435).
- The additive baseline is far ahead (0.851), and it beats CellGemma in every pair. Note it uses measured single-gene effects from the same dataset, which a user would have for these pairs only if the singles were run. This agrees with published work that no deep model beat the additive baseline on Norman doubles (see `docs/exploration.md`).
- Likely confounds: Norman is in CellGemma's fine-tuning data, so single and some double conditions may have been seen; the README's `Gene knockdown:` wording and the k562 decoder do not match a CRISPRa dataset; the clamp-versus-cap contrast was not pre-registered.
- The interaction score (prediction minus additive versus truth minus additive) is 0.27 to 0.40, but it is dominated by how far the prediction is from additive; we do not read it as evidence of modelling interactions.

![Norman doubles](figures/phase4_combos.png)

## 10. Phase 4: sampled decoding (Adamson, temperature 0.7)

Method: two sampled runs (seeds 1 and 2; temperature 0.7, top_k 64, top_p 0.95, the README evaluation setting) for 35 of the Adamson perturbations, 70 runs in all, scored with `scripts/eval_fix.py` (34 perturbations scored). Outputs: temperature 0.7 rows of `audit/results/phase4_fix_summary.csv`.

| Adamson, mean Pearson delta | Greedy (n=65) | Sampled (n=34) |
|---|---|---|
| Unfixed | 0.183 | 0.179 |
| Clamp only | 0.203 | 0.201 |
| Cap 100 + clamp | 0.219 | 0.227 |
| Mean-shift only | 0.215 | 0.225 |
| Leave-one-out mean | 0.453 | 0.437 |

Sampling does not change the picture. Unfixed CellGemma stays below mean-shift-only; clamp plus cap lands level with it (0.227 vs 0.225). Runs reaching the 8,192-token cap: 45 of 70 sampled (64%) vs 32 of 66 greedy (48%) on Adamson, and 26 of 73 greedy on Replogle. The higher cap rate under sampling and its presence under greedy decoding still fit a quantisation artefact, which remains untested.
