# CellGemma audit bundle: build plan

Drafted 2026-12-04. Follows from [exploration.md](exploration.md) section 11, ideas 1 to 3. Nothing here has been run or downloaded yet.

**Goal.** One reproducibility study answering three questions about `google/cellgemma-e4b`:
1. Is Stage 2 (the dataset-specific decoder) correct, or does it invert the sign of predicted changes?
2. Could the pretraining corpora have contained the evaluation data?
3. Does CellGemma beat simple baselines on cancer data it has not seen, when judged by an independent protocol?

**Why this bundle.** The model is days old, the community is already filing unanswered issues (HF #9, #14, #17, #19, #23), and there is no independent evaluation yet. The audits need open data and little compute, and each result is publishable whether positive or null.

## Constraints that shape the plan

| Constraint | Consequence |
|---|---|
| Local machine: Apple M4, 16 GB RAM, 38 GB free disk (checked 2026-12-04) | The 15.5 GB BF16 model won't fit comfortably. Local LM runs need an 8-bit or 4-bit MLX build, whose fidelity is unverified. Anything large (Tahoe-100M is 429 GB) needs cloud storage. |
| Repo rules (`.github/instructions/scripts.instructions.md`) | Scripts live in `scripts/`, with constants at the top instead of CLI arguments, a docstring first line, the project logger, a `main()`, and `DRY_RUN` for anything that writes. Run as `uv run python scripts/<name>.py`. |
| Dependencies | Add only what is needed with `uv add` (never `pip install`). Likely `torch`, `safetensors`, `huggingface_hub`, `numpy`, `scipy`, `anndata`. Heavy ones (`transformers`, MLX) only when Phase 3 needs them. |
| Repo map | `.github/REPO_MAP.md` does not exist. The repo-map rule asks to create it with the first change that introduces a feature or subsystem, so the first commit of real code triggers `/repo-map`. |
| Commits | Only when you ask. Work stays on the current branch with no co-author trailer, per the repo's own rules. (The attribution trailer in this session's system reminder conflicts with the repo rule. The repo's CLAUDE.md takes precedence, so I would leave it off unless you say otherwise.) |

## Phase 0: access and setup (needs your approval)

Downloads require your explicit yes. Proposed, smallest first:

| File | Source | Size | Used for |
|---|---|---|---|
| `README.md` and `decoders/*/config.json`, `mean_delta_global.json` | `google/cellgemma-e4b` | well under 100 MB total (ESTIMATE; I'd list real sizes via the HF API first) | Reading the exact encoding; Phase 1 |
| `decoders/*/model.safetensors` (13 small MLPs) | same repo | tens of MB each (ESTIMATE; check via API first) | Phase 1 |
| `controls_sample.json`, `kg_sentences.json` | same repo | small | Phase 1 |
| Census and scBaseCount dataset manifests (metadata only, no matrices) | CELLxGENE Census, Arc | small (ESTIMATE) | Phase 2 |

Not proposed yet: the 15.6 GB LM weights and any expression matrices. Those wait for Phase 3 and a hardware decision.

## Phase 1: decoder and sign audit (idea 1)

Why first: it needs only the decoder weights, not the language model, so it runs on this laptop and answers a question two community authors have already raised.

1. Reproduce the reported pattern from decoder weights alone: feed controlled synthetic rank inputs and check whether tail-ranked `+GENE` tokens receive negative residuals, on all 13 decoders.
2. Test the encoding hypothesis from HF #14: compare the README's reconstruction (direction 0/1, 0-based rank) against the report's description (±1, 1-based) and measure the difference in decoded output.
3. Oracle test (needs ground truth, so it waits for a dataset sample): encode the true ranked residuals of held-out cells, decode them, and compare. A sign problem in the decoder shows up here even with a perfect Stage 1.
4. Pre-register the comparison (sign clamp versus none) in a committed file before touching held-out data.

Deliverable: `scripts/audit_decoder_sign.py` and a short results note. Success means a clear yes or no on the sign issue, with effect sizes, even if the answer is "user error".

Risk: the issue may be a misuse of the README's decoder class, and Google may patch it first. Both outcomes still produce a documented answer.

## Phase 2: leakage audit (idea 2)

Mostly CPU and metadata, so it also runs locally.

1. Build the evaluation-set identifier list: GEO and SRA accessions, DOIs and dataset IDs for Norman, Replogle, Nadig, Tahoe, EmeraldBay, sci-Plex, Parse, Dong, VCC and the TISCH2 cohorts.
2. Pull the CELLxGENE Census dataset manifest and, where obtainable, scBaseCount accession lists. Match by accession, DOI and title.
3. For any hits or ambiguous cases, record the match type and whether the matched cells could overlap a held-out split.
4. Correlate per-setting overlap with the CellGemma-over-mean-shift gap from the report's Table A.9, as a weak consistency check.
5. Skip membership-inference probes unless cheap: they are weak evidence for language models.

Deliverable: `scripts/audit_pretraining_overlap.py` plus an overlap table. A null result (no overlap found) is still a result, and the note must say how much of the corpus could not be inspected.

## Phase 3: independent cancer benchmark (idea 3)

This is the expensive phase and needs a hardware decision.

**Design**
- **Data:** held-out Tahoe cancer cell lines and EmeraldBay (only the splits the report did not train on, which must be reconstructed from the report's appendix because manifests are unpublished), held-out Replogle K562, and optionally Frangieh and Adamson, which need a new decoder trained per dataset.
- **Baselines:** no-change, perturbed mean, additive, a linear model with pretrained embeddings, GEARS, and State where the non-commercial license allows. TxPert only if code is obtainable.
- **Metrics:** Pearson delta against both control and perturbed-mean references, the global-versus-delta gap, DEG-weighted R² with null and positive-control calibration, rank and discrimination metrics, DEG recall, and bootstrap confidence intervals. Run every model on the same splits.

**Hardware options (you decide)**

| Option | Fit | Estimated cost |
|---|---|---|
| Local, 8-bit or 4-bit MLX | Free, but slow (a community run took about 3.6 h for 20 knockdowns on a 24 GB Mac) and quantization may change outputs; would need a fidelity check first | USD 0 |
| Rented cloud GPU, 24 to 48 GB | Faithful BF16 inference; storage for data subsets | ESTIMATE: USD 300 to 1,500 for the full benchmark |
| Small pilot first, locally or on a cheap GPU | Run 1 to 2 datasets end to end before committing | ESTIMATE: under USD 100 |

I recommend the small pilot first. It tests the pipeline and the baseline code before any larger spend.

## Order, dependencies and stop points

1. Phase 0, once you approve the downloads.
2. Phase 1 and Phase 2 can run in parallel (independent files, both local).
3. Phase 3 depends on Phase 2: if leakage cannot be ruled out for a dataset, that dataset is flagged and not used as a clean benchmark.
4. Stop and report after each phase. Phase 3 needs your sign-off on cost before any rented GPU.

## Verification and definition of done

- Each phase has a pre-registered success criterion, written before data is touched.
- Scripts follow the repo's script rules and pass `ruff check`, `ruff format --check` and `mypy`. New logic gets pytest tests where it is more than a one-off (the encoding and decoding functions especially).
- Results state what was run, on what, with confidence intervals, and which findings are inference rather than measurement.
- Findings are reported as computational evidence about the model, not as biological or clinical claims.

## Open decisions

1. Approve the Phase 0 downloads?
2. Hardware for Phase 3: local pilot, rented GPU, or defer?
3. Repo-map and commits: create `.github/REPO_MAP.md` with the first code change, and commit only on request?
