<div align="center">

# cellgemma-teardown

**An independent, pre-registered teardown of Google DeepMind's CellGemma: what's inside the decoder, and how it compares with simple baselines.**<br>
Run locally on a 16 GB Mac. Code, data pointers, hypotheses and every number are in this repo.

[![Status](https://img.shields.io/badge/status-complete-brightgreen)](docs/PROGRESS.md)
[![Python](https://img.shields.io/badge/python-3.14-blue?logo=python&logoColor=white)](pyproject.toml)
[![uv](https://img.shields.io/badge/deps-uv-5C4EE5)](https://docs.astral.sh/uv/)
[![Model](https://img.shields.io/badge/model-google%2Fcellgemma--e4b-orange?logo=huggingface&logoColor=white)](https://huggingface.co/google/cellgemma-e4b)
[![Apple Silicon](https://img.shields.io/badge/runs%20on-Apple%20Silicon%20(MLX%208--bit)-black?logo=apple)](docs/audit-report.md#limits)
[![Pre-registered](https://img.shields.io/badge/hypotheses-pre--registered-informational)](audit/preregistration.md)
[![Lint](https://img.shields.io/badge/lint-ruff-261230)](https://docs.astral.sh/ruff/)

[**One-page summary**](docs/audit-summary.md) · [**Full report**](docs/audit-report.md) · [**Drug-reversal report**](docs/reversal-report.md) · [**Pre-registration**](audit/preregistration.md) · [**Progress log**](docs/PROGRESS.md)

</div>

---

CellGemma predicts how a cell's gene expression changes after a perturbation (a gene knockdown, a drug). This project asks one question: **does it beat the simplest possible baseline, "predict the average perturbation response and ignore the specific perturbation"?**

Everything here is computational. Nothing says anything about biology or the clinic. Results come from an 8-bit MLX conversion of the official weights that we made ourselves, so a full-precision run could differ (untested).

## Findings

| # | Finding | Evidence |
|---|---|---|
| 1 | **The shipped Stage-2 decoder flips signs on long ranked lists.** In 12 of 13 decoders the tail decodes to the opposite sign of its `+`/`-` flag; 15 to 51% of the predicted change has the wrong sign. | [Report §2](docs/audit-report.md) |
| 2 | **Fixing the signs helps, but only up to the baseline.** Clamping signs and capping lists at 100 genes lifts CellGemma to roughly mean-shift level, not past it. | [Report §8](docs/audit-report.md) |
| 3 | **More of the model's list means a worse score**, on all three single-gene datasets. | [Report §8](docs/audit-report.md) |
| 4 | **Doubles are the exception.** On 125 Norman pairs it beats the baseline, but a plain additive model beats it in every pair. | [Report §9](docs/audit-report.md) |
| 5 | **Several benchmark datasets overlap the model's public pretraining sources**, so some good numbers may be memorisation. | [Report §5](docs/audit-report.md) |

Mean Pearson delta (higher is better, greedy decoding):

| Set | CellGemma | + clamp & cap 100 | Mean-shift only | Leave-one-out mean |
|---|---|---|---|---|
| Adamson K562 CRISPRi (n=65) | 0.183 | 0.219 | 0.215 | 0.453 |
| Replogle K562 essential (n=65) | 0.094 | 0.129 | 0.133 | 0.146 |
| Norman singles, CRISPRa (n=44) | 0.287 | 0.348 | 0.356 | 0.589 |
| Norman doubles, CRISPRa (n=125) | 0.440 | 0.496 (clamp only) | 0.395 | 0.621 (additive: 0.851) |

<p align="center">
  <img src="docs/figures/phase4_fix_cap_clamp.png" width="85%" alt="Score versus list length, with and without the sign clamp">
</p>

### What this does and does not show

It does **not** refute the published claim. The authors evaluate 30 settings with retrained baselines; this audit covers four datasets, one cell-line family and our own prompt and normalisation choices following the README. It **does** show a reproducible decoder sign defect and that, in this setup, the model sits at or below a trivial baseline.

Also tested: a leave-drug-out reversal ranking on Tahoe-100M (CellGemma 0.230 Spearman vs 0.131 best size-only control), reported with a leakage caveat because Tahoe is in its fine-tuning data. See the [reversal report](docs/reversal-report.md).

## How the audit was run

| Phase | What | Script |
|---|---|---|
| 1 | Decoder sign audit across all 13 decoders | `scripts/audit_decoder_sign.py` |
| 1b | Oracle test: do right-signed lists help? | `scripts/audit_decoder_oracle.py` |
| 2 | Pretraining overlap (metadata only) | `scripts/audit_pretraining_overlap.py` |
| 3 | Real generations vs baselines (Adamson, Replogle, Norman) | `scripts/generate_cellgemma_outputs.py`, `scripts/analyze_benchmark.py` |
| 4 | Clamp and cap fix, doubles, sampled decoding | `scripts/generate_cellgemma_extra.py`, `scripts/eval_fix.py`, `scripts/analyze_combos.py` |
| R | Drug reversal on Tahoe-100M, leave-drug-out | `scripts/reversal_*.py`, `scripts/generate_cellgemma_drugs.py`, `scripts/score_cellgemma_drugs.py` |

Hypotheses and pass/fail thresholds were written down before the runs: [`audit/preregistration.md`](audit/preregistration.md). Result tables and decisions: [`audit/results/`](audit/results/).

## Reproduce

Needs Apple Silicon for generation (MLX); scoring runs anywhere. Large data under `data/` is git-ignored and is re-fetched by the scripts.

```bash
uv sync

# Data and weights (one-off): fetch_cellgemma_files.py, fetch_cellgemma_lm.py, convert_cellgemma_mlx.py
# (8-bit MLX conversion), fetch_scperturb.py and build_pseudobulk.py (datasets), fetch_tahoe_de.py (Tahoe).

# Phase 1 to 2: no GPU, no model
uv run python scripts/audit_decoder_sign.py
uv run python scripts/audit_decoder_oracle.py
uv run python scripts/audit_pretraining_overlap.py

# Phase 3 to 4: generation uses a throwaway MLX env with the converted 8-bit weights
data/envs/mlx/bin/python scripts/generate_cellgemma_outputs.py
data/envs/mlx/bin/python scripts/generate_cellgemma_extra.py
uv run python scripts/analyze_benchmark.py
uv run python scripts/eval_fix.py
uv run python scripts/analyze_combos.py

# Rebuild the standalone HTML reports
uv run python scripts/build_report_html.py
```

Generation takes hours (roughly 1 to 8 minutes per perturbation at about 18 tokens/s). Every generator is resumable and skips finished records. Config constants sit at the top of each script.

## Repository layout

```
audit/            pre-registration, result tables, decisions
docs/             reports (md + standalone html), figures, progress log, exploration notes
scripts/          audit, generation and analysis scripts
data/             git-ignored: weights, pseudobulk, generations, Tahoe reductions
app/ main.py ...  FastAPI template scaffolding this project started from
```

The FastAPI backend scaffold the repository was created from is documented in [`docs/backend-template.md`](docs/backend-template.md).

## Limits

- One cell-line family (K562); one 8-bit model conversion; greedy decoding for main results.
- About half of generations hit the 8,192-token cap, possibly a quantisation artefact (untested).
- Norman is CRISPRa, but prompts used the documented `Gene knockdown:` wording and the k562 decoder.
- Clamp and cap settings were tuned on Adamson; Norman and Replogle are the out-of-sample check.
- A dataset overlap means the data were available to the pipeline, not that they were used.

Full list: [report §6](docs/audit-report.md).

## Contributing

Issues and corrections are welcome, especially a full-precision (BF16) rerun, a CRISPRa-matched prompt for Norman, or tests on drugs outside Tahoe. Evidence is marked VERIFIED or UNVERIFIED in the report; if you find a number that doesn't reproduce, please open an issue with the command you ran.

## Acknowledgements

[CellGemma](https://huggingface.co/google/cellgemma-e4b) by Google DeepMind. Data: Adamson 2016, Replogle 2022, Norman 2019 (via scPerturb), [Tahoe-100M](https://huggingface.co/datasets/tahoebio/Tahoe-100M) (CC0). This is an independent project and is not affiliated with Google or DeepMind.
