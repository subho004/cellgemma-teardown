# Resistance-reversal pipeline, baseline-first: result

Plan and pre-registration: `docs/reversal-plan.md`, `audit/preregistration.md` section R. Code: `scripts/fetch_tahoe_de.py`, `scripts/reversal_baselines.py`. Tables: `audit/results/reversal_*.csv`, `reversal_decisions.json`. Computational only; no viability or clinical data.

## What was tested
Data: Tahoe-100M pseudobulk differential expression (drug vs control, Wald stat, top 5,000 variable genes), concentration 0.5 uM, 16 cell lines with at least 150 drugs (265 shards, about 1,000 conditions per line across concentrations). For each held-out line L, 25 strongest-response drugs D were used as a response signature S. Every other drug D' of a different MoA was ranked by how well it reverses S in L. Predictors saw only the OTHER 15 lines. Truth is the measured profile of D' in L. This tests transcriptional reversal only; it does not show restored drug sensitivity.

## Results (mean over 16 lines x 25 signatures)

| Method | Spearman vs measured | Top-10 precision |
|---|---|---|
| B-sig: drug mean over other lines (signature-reversal baseline) | **0.873** | 0.633 |
| Potency only (control, ignores S) | 0.363 | 0.118 |
| Different-concentration profile in the same line (5 uM) | 0.334 | 0.210 |
| B-moa: MoA-class mean | -0.070 | 0.040 |
| Random | -0.002 | 0.056 |

Random top-10 precision is 0.059.

| Pre-registered | Outcome |
|---|---|
| R1 B-sig Spearman >0 in >=80% of lines | PASS, 16/16 (range 0.80 to 0.94) |
| R2 B-sig beats B-moa in >=70% of lines | PASS, 16/16 |
| R3 top-10 precision >= 2x random | PASS, 10.7x |
| R4 run CellGemma only if the reference beats B-sig by >=0.2 | NOT MET (reference -0.54 vs B-sig), so CellGemma was not run |

![reversal baselines](figures/reversal_baselines.png)

## Reading
- A drug's transcriptional effect transfers strongly across cancer cell lines, so measured profiles from other lines predict reversal in a new line very well (0.87). Potency alone explains 0.36, so B-sig adds about 0.51 beyond generic strength.
- Because of this, the gate stopped the CellGemma step. There is little headroom for a model on drugs that were already measured elsewhere.
- Caveats: the R4 reference (a different dose in the same line) is a weak oracle, so the gate is conservative evidence, not proof. Every candidate drug was measured in other lines, so this says nothing about new compounds or unseen drug-line pairs, which is where a generative model could still help. The audit (`docs/audit-report.md`) found CellGemma below the mean-shift baseline, so it is unlikely to beat B-sig here. Tahoe is also in CellGemma's training data, so the setting would favour it. Signature drugs are strongest responders, a stand-in for an adaptive state, not measured resistance.

## What this suggests for a unique project
A pipeline that does not need CellGemma already works on measured data. The open question is new compounds and unmeasured lines, so a fair next test is leave-drug-out (hide D' entirely) with a structure or MoA based predictor against CellGemma. That needs a held-out drug protocol and is not done here.

## Stage 2: leave-drug-out (candidate drug D' fully hidden)

Predictors never see D'. Non-LM baselines run on all 16 lines (`audit/results/reversal_ldo_*`); CellGemma ran on A549 only (40-drug pool, `data/generations/ldo_pool.json`; the prereg said 2 lines, so this is a disclosed deviation, because only A549 Tahoe control cells ship with the model).

Non-LM, 16 lines (mean Spearman of predicted vs measured reversal ranking): structure-kNN 0.119, MoA mean 0.052, target mean 0.024, random 0.

| Pre-registered | Outcome |
|---|---|
| L1 struct-kNN Spearman >0 in >=80% of lines | PASS, 16/16 |
| L2 top-10 precision >=1.5x random | PASS, 1.79x |
| L3 beats MoA mean in >=70% of lines | PASS, 81% |
| L4 run CellGemma if best non-LM <0.5 | gate open (0.119), run on A549 |

CellGemma on A549 (40 drugs, 0 failed lists, 4 of 40 hit the token cap), same pool for all methods:

| Method | Spearman | Top-5 precision (random 0.13) |
|---|---|---|
| CellGemma (README decoder) | 0.230 | 0.255 |
| CellGemma, signs clamped | 0.235 | 0.26 |
| Potency control: CellGemma output size only | 0.085 | 0.16 |
| Potency control: measured response size (oracle) | 0.131 | 0.08 |
| Structure-kNN (in this pool) | -0.054 | 0.145 |
| Random | 0.001 | 0.09 |

Reading:
- Here CellGemma beats the structure baseline and both potency controls, so its output carries something beyond response size. This is the first setting in this audit where it does.
- It cannot be read as generalisation. Tahoe-100M is in CellGemma's fine-tuning data, so A549 drug profiles are probably seen. We cannot tell which of the 40 drugs were held out by the authors.
- Structure-kNN scores 0.125 on A549 in the full 16-line run but -0.054 in this 40-drug pool; the pool is small and drug-signature sets differ, so compare methods within the table only.
- One line, one pool, one run, greedy decoding, 8-bit model. The sign clamp adds only +0.005.
- Next test that would settle it: drugs known to be outside Tahoe (EmeraldBay compounds or new SMILES). Not run.

![CellGemma leave-drug-out](figures/reversal_cellgemma.png)
