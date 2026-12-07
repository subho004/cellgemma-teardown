# Pre-registration (written 2026-12-04 before running Phase 1 analysis)

Scope: the Stage-2 `ExpressionDecoder` MLPs shipped in `google/cellgemma-e4b/decoders/` (13 datasets). Phase 1 uses the decoder weights and BatchNorm statistics only. The language model is not used.

## Definitions
- Decoder input per generated gene token: `[is_up, rank, n_up, n_down] + 8 task flags`, plus the baseline expression of that gene (README `reconstruct`). Output is a delta added to the baseline.
- "Semantically consistent": a `+GENE` token decodes to delta > 0 and a `-GENE` token decodes to delta < 0.
- "Inconsistent fraction": share of probed grid points that violate this.

## Hypotheses (H) and decision rules
- **H1 (sign inversion, HF #9).** For at least one decoder, more than 10% of `+GENE` grid points in the tail half of the rank range (rank > n_up/2) decode to delta < 0, at README-typical list sizes. Confirmed if this holds in at least 3 of 13 decoders. Refuted if no decoder exceeds 2% inconsistent for up tokens across tasks and control values.
- **H2 (rank monotonicity).** Decoded |delta| should decrease with rank for the same direction. Report the Spearman correlation per decoder. A decoder fails if the correlation for either direction is positive.
- **H3 (direction encoding, HF #14).** The decoder was trained with binary direction (0/1), as the README uses. Evidence: BatchNorm running std of the direction feature is near 0.5 (Bernoulli) rather than near 1.0 (±1). Confirmed if the std is within 0.45 to 0.55 for at least 11 of 13 decoders.
- **H4 (rank base, HF #14).** The effect of using 1-based instead of 0-based ranks changes decoded values by less than 1% of the typical delta magnitude. Reported as a measured size, not a pass/fail.
- **H5 (cross-decoder consistency).** The inconsistent fraction differs across decoders and correlates with how far the decoder's training list sizes are from the probe sizes. Reported as a descriptive result.

## Controls and limits
- Probe grid: README-typical list sizes (from BatchNorm means) plus short lists of 50 and 200; ranks across 40 points; baseline expression at 0.25x, 0.5x, 1x and 2x the decoder's BatchNorm control mean, plus 0; every task flag with training share above 5%.
- A negative decoded delta for a `+GENE` token is evidence of an inconsistency between token meaning and decoder behavior. It is not by itself proof of a bug in training: the model may emit tail tokens whose true residual is small. The write-up must say so.
- No held-out expression data is used in Phase 1, so Phase 1 cannot say whether any fix improves predictions. That belongs to Phase 3.
- Decoder implementation is a numpy re-implementation of the README class. A single comparison against the README's PyTorch class is reported if torch is installable; otherwise it is stated as unverified.

## Amendment A1 (2026-12-04, after the first run of the script; disclosed, not hidden)
The first run counted any delta < 0 for `+GENE` and any delta > 0 for `-GENE` as inconsistent. Inspecting the output showed an artifact: the decoder adds +1e-6 to every output, so a gene with control expression 0 cannot move down and its `-GENE` delta of +1e-6 was counted as wrong. Changes:
1. A neutral tolerance `SIGN_TOL = 1e-3` (expression units): |delta| below it is neither right nor wrong.
2. Two threshold-free measures added: (a) the rank fraction where the decoded delta first crosses zero; (b) the share of total |delta| mass carrying the wrong sign over the full list at typical sizes.
3. The first-run numbers (no tolerance) are kept in `audit/results/phase1_grid.csv` columns `inconsistent_frac_notol` and reported next to the tolerance versions.
The H1 decision rule is evaluated on the tolerance version; the conclusion is checked to hold without it. H4's threshold (<1%) was fixed before the run and is reported against as written.

## Oracle test (Phase 1b), registered 2026-12-04 before running `scripts/audit_decoder_oracle.py`
Data: Adamson 2016 K562 CRISPRi, one 10x sample (7 perturbations, 477-696 cells each, `data/pseudobulk/adamson_10x001.npz`). Not in CellGemma's listed training data, but the `k562` decoder was trained on K562 Perturb-seq (Nadig/Replogle), so this is also a mild decoder-transfer test. True ranked residual lists are built from measured pseudobulk (top-n genes by residual size, baseline = max(0, control + mean_delta_global)). This approximates but does not reproduce the report's Wilcoxon-based DEG selection; the approximation is a limit.
- **O1.** Decoded oracle residuals add information over the mean-shift baseline: Pearson delta at list length 100 exceeds mean-shift-only for at least 5 of 7 perturbations.
- **O2.** Sign-clamping (up >= 0, down <= 0) does not lower Pearson delta at any list length by more than 0.01 on average. If clamping raises it by more than 0.01 at list length 1000, the tail sign flip is harming reconstruction.
- **O3.** Shuffling ranks within lists lowers the residual correlation, showing the decoder uses rank information.
- **O4.** Cross-perturbation specificity: the diagonal of the cross-perturbation correlation matrix exceeds the mean off-diagonal for at least 5 of 7 perturbations.
Limits: n=7 perturbations, one cell line, one normalization approximation; results are descriptive, not a population claim.

## Phase 3 benchmark (real generations), registered 2026-12-04 before any generation
Setup: Adamson 2016 K562 CRISPRi, one 10x sample, 7 gene knockdowns (BHLHE40, CREB1, DDIT3, EP300, SNAI1, SPI1, ZNF326). Prompt exactly as in the README, with the pseudobulk control mean as the Source cell and the K562 decoder's mean shift as the baseline; perturbation text is `Gene knockdown:` plus the knowledge-graph sentence. Model: official weights quantized to 8-bit with mlx-lm (not BF16; fidelity unverified, see `audit/results/phase3_lm_feasibility.md`). 3 sampled runs (T=0.7) and 1 greedy run per perturbation. The k562 decoder is the matched assay decoder for K562 data but trained on Nadig/Replogle CRISPRi, not Adamson.
Comparators: mean-shift only; leave-one-out perturbed mean (mean true delta of the other 6 perturbations); no change.
Metrics: Pearson delta against control; Systema-style Pearson of (prediction - control - LOO mean) against (truth - control - LOO mean); on-target recovery (is the knocked-down gene in the `-GENE` list; sign of its predicted change); top-1 centroid matching (chance 1/7); sign-flip share on real outputs.
- **B1.** CellGemma (README decoder) Pearson delta exceeds mean-shift-only for at least 5 of 7 perturbations.
- **B2.** CellGemma Pearson delta exceeds the leave-one-out perturbed-mean baseline for at least 5 of 7 perturbations. If not, report that a trivial baseline matches or beats the model (consistent with Ahlmann-Eltze, Systema).
- **B3.** On the Systema-style metric, CellGemma exceeds zero for at least 5 of 7 perturbations (it carries perturbation-specific information beyond the average perturbed response).
- **B4.** On-target recovery: the target gene appears in the `-GENE` list for at least 4 of 7 perturbations (CRISPRi should lower the target).
- **B5.** Clamp test on real outputs: the sign-clamped variant has Pearson delta at least 0.02 higher than the README variant on average. Otherwise the oracle gain (upper bound) does not carry over to real generations.
- **B6.** Top-1 centroid matching above chance (1/7 = 0.14) for the README variant.
Stopping rules: a generation with fewer than 5 parseable genes counts as a failure and is reported, not dropped. No perturbation, sample or variant is excluded after seeing results. Limits: n=7, one cell line, one 10x sample, 8-bit quantization, 3 samples, Adamson not yet checked for pretraining-corpus overlap (extension of Phase 2 in progress).

## Section R: resistance-reversal baselines (registered before any scoring; plan in docs/reversal-plan.md)
R1: B-sig mean Spearman with measured truth > 0 for >=80% of held-out lines.
R2: B-sig beats B-moa for >=70% of lines.
R3: B-sig top-10 precision >= 2x random.
R4: CellGemma is run only if the oracle beats B-sig by >=0.2 mean Spearman.

## Section L: leave-drug-out reversal (registered before scoring; D' is hidden from ALL lines, truth = measured D' in L)
L1: structure-kNN (Morgan/Tanimoto, k=5, profiles of other drugs in the same line) has Spearman > 0 in >=80% of lines.
L2: structure-kNN beats the random baseline in top-10 precision by a factor >= 1.5.
L3: structure-kNN beats the MoA-class mean in >=70% of lines.
L4: CellGemma is run on a subset (2 lines, up to 40 candidate drugs) only if the best non-LM leave-drug-out predictor reaches mean Spearman < 0.5 (i.e. headroom exists). Otherwise the report says the cheap predictor is already good.
