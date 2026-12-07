# Resistance-reversal pipeline: baseline-first plan (project idea 6)

Scope chosen by the user: baseline-first on measured data, free and local. Constraints as in `docs/audit-plan.md`. No paid GPU, no commits.

## Honest framing
Tahoe-100M has no viability readout, so "resistance" is not measured. We test transcriptional reversal only: an adaptive-response signature S in cell line L (the measured response to drug D) is reversed by drug D' if D' measured in L moves genes opposite to S. Transcriptional reversal does not imply restored drug sensitivity. A result here is about how well profile-transfer baselines work and how much headroom a model such as CellGemma has, not about patients.

## Data
Tahoe-100M `metadata/pseudobulk_differential_expression` (CC0): per (drug, cell line, concentration, plate) DESeq2-style log2FC and Wald stat for about 62.7k genes. 1,026 shards of about 90 MB; the dataset has about 379 drugs. We stream a sample of shards one at a time, reduce each to a conditions-by-genes matrix (stat and log2FC, float16) in `data/tahoe/reduced/`, then delete the raw shard. Tahoe is IN CellGemma's training data, so any CellGemma result is in-distribution. The baselines are not affected.

## Task
For each cell line L with measured profiles for many drugs:
1. Pick a "resistance proxy" signature S = profile of drug D in L.
2. Candidate reversers D' (different MoA from D) have measured profiles in L (hidden truth) and in other lines (available to predictors).
3. Predictors rank D' by predicted anti-correlation with S in L, using only data from lines other than L (the held-out-line split) and, as a second split, with D' held out of all lines of the same MoA.
4. Truth: rank by measured correlation of D' in L with S.

## Methods
- B-sig: signature-reversal baseline: D' profile averaged over other lines, ranked by negative correlation with S (L1000-style).
- B-mean: global drug mean over other lines (same as B-sig; reported as the ceiling of transfer).
- B-moa: MoA-class mean over other drugs.
- B-random.
- CellGemma (stage 2 only if baselines leave headroom; gated, see below).

## Pre-registration (written before any scoring; see `audit/preregistration.md` section R)
R1: B-sig Spearman with truth is above random (0) for at least 80% of held-out lines.
R2: B-sig beats B-moa for at least 70% of lines.
R3: top-10 precision of B-sig exceeds random by a factor of at least 2.
R4: Headroom gate: CellGemma is run only if an oracle (measured profile in L itself) beats B-sig by at least 0.2 mean Spearman. Otherwise the report states that the data show little to gain and stops.
Report all outcomes, including failures.

## Steps
1. `scripts/fetch_tahoe_de.py`: sampled shards to reduced npz, resumable, stops under 8 GB free.
2. `scripts/reversal_baselines.py`: build matrices, run B-sig/B-moa/random, figures and tables.
3. Gate R4, then optionally CellGemma on a small set.
4. `docs/reversal-report.md`.
