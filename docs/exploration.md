# CellGemma exploration

Compiled 2026-12-04. CellGemma was released 2026-12-01, so everything here is at most three days old and none of it is peer reviewed.

**How this was produced.** A planner agent drafted the workstreams. Seven research agents ran in parallel (WS1 to WS7). A supervisor agent audited them, checked conflicts against the report PDF text, and drafted the project ideas (WS8). A second round of three agents closed the supervisor's gaps (R2A to R2C). The supervisor's verdict was *good enough for planning and project selection; one more targeted round before any public or wet-lab claim*. That round is done, and the remaining gaps are listed in section 12.

**Evidence tags.**
- `V(PDF)`: checked against the text of the CellGemma report.
- `V(web)`: the page was fetched this session. The fetch tool returns summaries from a small model, not verbatim text.
- `U`: unverified, seen only in a search snippet or a secondary source.
- `ESTIMATE`: my own arithmetic or extrapolation, not a sourced number.

**Provenance caveat.** `docs/idea.txt` came from a chatbot. Every claim in it was treated as unverified. Section 2 shows which ones held up.

---

## 1. Bottom line

1. **CellGemma is real and open.** `google/cellgemma-e4b` is Apache-2.0, not gated, and built on Gemma 4 E4B. It predicts transcriptional responses to drugs, gene knockdowns, cytokines and clinical conditions. It is for research only and not for clinical use. `V(web)`
2. **Google's own benchmark is strong but not independent.** It scores 48.9% Normalized Recovery on Pearson delta against 32.7% for a mean-shift baseline and 30.8% for TxPert (the best published model). The authors retrained every baseline themselves, and the baselines were evaluated on different subsets of settings. `V(PDF)`
3. **The margins are uneven.** CellGemma does not significantly beat the strongest competitor in about 8 or 9 of 32 settings. Another baseline (Rhaister) beats it on two settings. On ranking metrics such as ROC-AUC, CellGemma scores *below* several other models. `V(PDF)`
4. **The headline cancer demo is a thin proof of concept.** Five compounds were tested, three raised surface GPNMB, and only one (NVP-BHG712) improved CAR T killing in two of three cell lines. It was in vitro only, with two healthy T-cell donors, and I found no control arm showing the model beat other ways of picking drugs. `V(PDF)`
5. **Community audits in the first three days are mostly negative on gene-specific skill.** They report chance-level target recovery, no gain from LoRA fine-tuning, and possible decoder sign inversion. All are single-author and unreplicated. `V(web)`
6. **The biggest open validity question is pretraining leakage.** The report checks cross-dataset leakage between fine-tuning sets but, as far as I can find, never says the pretraining corpora (CELLxGENE, HCA, scBaseCount) were screened against the evaluation sets. HF discussion #17 asks this, and I see no answer. `V(PDF)` for the absence
7. **The white space is auditing, not another interface.** The strongest projects are a decoder and sign-inversion audit, a leakage audit, and an independent cancer benchmark against linear and State baselines. Section 10 ranks seven ideas.

---

## 2. What the chatbot notes (`idea.txt`) got right and wrong

| Claim in idea.txt | Verdict | Detail |
|---|---|---|
| Repo is `google/cellgemma-e4b` | **Correct** | Apache-2.0, ungated. [HF API](https://huggingface.co/api/models/google/cellgemma-e4b) `V(web)` |
| DeepMind screened more than a million virtual perturbations | **Correct, with a caveat** | ">1M predicted perturbation profiles" across 3 cell lines, 19,880 gene knockdowns and 15,000 compounds, with repeats. It is not 1M distinct experiments. `V(PDF)` |
| Candidates validated in the lab, with improved CAR T activity in two of three cell lines | **True for one compound only** | NVP-BHG712 improved killing in B-CPAP and IHH-4, but not TPC-1. Marimastat and DMH-1 helped only B-CPAP. `V(PDF)` |
| Expression decoders are dataset-specific | **Correct** | 13 decoders ship in the repo, and the card says they do not transfer across assays. `V(web)` |
| Datasets: Tahoe-100M, SciPlex | **Correct, but these are training data** | Both are in CellGemma's fine-tuning set. Using them as independent benchmarks risks leakage. |
| Datasets: TCGA, CPTAC | **Not supported as model inputs** | The clinical training data is TISCH2. TCGA and CPTAC are not listed anywhere in the model card. `V(web)` and `V(PDF)` |
| "State-Tahoe" | **Not an official name** | The closest is Arc's `arcinstitute/ST-Tahoe` repo. `U` |
| Research paper at the cited URL | **Exists** | Report PDF, dated 2026-12-01. No arXiv or bioRxiv copy found. |

---

## 3. What CellGemma is

### Specification

| Item | Value | Tag |
|---|---|---|
| Model ID | `google/cellgemma-e4b` | V(web) |
| Base model | `google/gemma-4-E4B-it` (Gemma 4 E4B) | V(web) |
| Architecture | `Gemma4ForCausalLM`, 42 layers, hidden size 2560 | V(web) |
| Parameters | Card: 8B with embeddings, 4.5B "effective". HF safetensors count: 7,730,531,370 in BF16 (about 15.5 GB of weights, my arithmetic) | V(web) |
| Context | 16,384 tokens (training packing length). `config.json` says 131072, probably inherited from the base model (my inference, `U`) | V(PDF) |
| Vocabulary | 262,144 base tokens plus 19,881 gene tokens. Config reports 282,240, most likely padding (`U`) | V(PDF) |
| Modality | Text only | V(web) |
| License | Apache 2.0, not gated. No Gemma Terms of Use note on the README or card | V(web) |
| Training data | About 564M cells and 500B tokens: 445M cell sentences in continued pretraining plus 118M residual fine-tuning profiles; 15,905 perturbations; 235 cell lines; 20 lineages | V(PDF) |
| Hardware | "Single modern workstation GPU". No VRAM minimum is stated anywhere | V(web) |

### How it works

- **Stage 1** is the language model. The input is a fixed-format text prompt containing the perturbation, the top 1,000 baseline genes, and a ranked "Mean Global" prediction. The output is a ranked list of `+GENE` and `-GENE` tokens, meaning genes pushed up or down relative to a mean-shift prediction. It does not output an expression matrix. `V(web)`
- **Stage 2** is a dataset-specific MLP decoder (`ExpressionDecoder`) that converts the ranked gene list into expression and log-fold-change vectors. `V(web)`
- **Decoders in the repo (13):** dong, emeraldbay, hepg2, jurkat, k562, l1000, norman, parse, rpe1, sciplex, tahoe, tisch, vcc. The model card names "nadig/replogle" as one decoder, but the repo splits it into hepg2, jurkat, k562 and rpe1. `V(web)`
- **Consequence:** applying CellGemma to a new assay, including any cancer dataset not on that list, needs a new decoder trained for that assay.
- **Sampling in the examples:** `do_sample=True`, `temperature=0.7`, `max_new_tokens=8192`. Non-conversational: no system prompt and no thinking mode.

### Training and fine-tuning data (from the model card)

- **Pretraining:** CZ CELLxGENE Discover and Human Cell Atlas (717 curated public datasets, 45% of the mix), scBaseCount (45%), WikiCrow gene summaries (10%). `V(PDF)`
- **Fine-tuning, small molecules:** Tahoe-100M, SciPlex 3, EmeraldBay, LINCS L1000.
- **Fine-tuning, genetic:** Norman CRISPRa, Nadig and Replogle Perturb-seq (HepG2, Jurkat, K562, RPE1), Virtual Cell Challenge.
- **Fine-tuning, cytokine and clinical:** Parse 10M PBMC, Dong PBMC, TISCH2 clinical cohorts.
- **Evaluation:** 10 benchmarks and 32 held-out splits.

### Stated limitations

From the report's limitations section (`V(PDF)`, report lines 1142 to 1149 of the text extraction) and the model card (`V(web)`):

- Not for clinical use. Research only. Predictions need experimental validation.
- Population priors depend on training coverage, and unseen perturbations or contexts may rely on less informative priors.
- The truncated residual representation limits continuous ranking across genes outside the generated sequence.
- Training data is concentrated in cancer cell lines and immune cells. Generalization to other tissues and diseases is insufficiently characterized.
- Prospective experiments were only in established tumor cell lines.
- Decoders do not transfer across normalization or sequencing technology. Changing the prompt format can degrade predictions.

---

## 4. The Google announcement and the GPNMB experiment

**Primary sources**
- Blog post, 2026-12-01 (authors Shekoofeh Azizi and Joelle Barral): <https://blog.google/innovation-and-ai/models-and-research/google-deepmind/cellgemma/> `V(web)`
- Product page: <https://deepmind.google/models/gemma/cellgemma/> `V(web)`
- Preprint "Predicting Transcriptional Responses to Diverse Perturbations with CellGemma", 2026-12-01: <https://storage.googleapis.com/deepmind-media/gemma/cellgemma-report.pdf> (18 MB; the fetch tool's 10 MB cap blocks a direct read, so the text was extracted locally)
- Model card: <https://gemma.ai/models/cellgemma/model-card/> `V(web)`
- Hacker News: [thread 1, 579 points](https://news.ycombinator.com/item?id=50726701) and [thread 2, 304 points](https://news.ycombinator.com/item?id=50717614). Skeptical comments covered baselines, comparator fairness and the wet-lab bottleneck. Summarized by a model from the first thread only. `U`

### What the experiment did `V(PDF)`

1. Ran virtual knockdowns of 19,880 genes and virtual treatments with 15,000 compounds in three GPNMB-low or negative thyroid cancer lines: B-CPAP (low), IHH-4 and TPC-1 (negative). FTC-133 served as a GPNMB-positive reference. The goal was to find perturbations that raise surface GPNMB, an antigen that GPNMB CAR T cells can target.
2. Filtered candidates before choosing: a replicate Z-score; predicted GPNMB log-fold-change above zero; concordance between the gene and drug screens; removal of cytotoxic compounds using DepMap PRISM and GDSC; exclusion of essential targets using DepMap CRISPR dependency. So the lift attributable to CellGemma alone is not isolated.
3. Tested 5 compounds "selected from the top ten concordance leads ... based on annotated target diversity, compound availability, and pathways of interest to the investigators": NVP-BHG712 (EPHA2, rank 1), tesaglitazar (PPARA, rank 2), TGX-221 (PIK3CB, rank 3), marimastat (MMP2, rank 7), DMH-1 (BMPR1B, rank 8).

### Results `V(PDF)`

| Compound | Surface GPNMB (flow cytometry, 48 h, 2 replicates) | CAR T killing |
|---|---|---|
| NVP-BHG712 (2.5 µM) | Raised in all 3 lines | Improved in B-CPAP, made IHH-4 susceptible; little extra benefit in TPC-1 |
| Marimastat (20 µM) | Raised in B-CPAP only | B-CPAP only |
| DMH-1 (10 µM) | Raised in B-CPAP only | B-CPAP only |
| Tesaglitazar | No discernible effect | n/a |
| TGX-221 | No discernible effect | n/a |

- CAR T experiments used two healthy donors, 48 h pretreatment with the drug then removed, and live-cell GFP imaging for about 49 h. In vitro only.
- The authors call it a proof of concept. The abstract says effects varied across cell lines. The blog says the drugs let CAR T cells eliminate tumor cells that "CAR T cells alone could not", without mentioning TPC-1 or the single-line effects of two drugs.
- **Validators:** groups at the University of Pennsylvania (Daniel Baker, Carl June, Zolt Arany). The blog says only "academic partners". Carl June and Penn hold CAR T patents and the preprint discloses company ties. `V(web)`
- GPNMB CAR T itself is prior work from the Penn group, not a CellGemma invention. CellGemma only proposed ways to raise the antigen.
- Related: the Penn Medicine press release on an AI framework nominating GPNMB as a CAR T target: <https://www.pennmedicine.org/news/ai-framework-aids-target-discovery-for-car-t-cell-therapy> `U`

### Media coverage

- Interesting Engineering, 2026-12-01: <https://interestingengineering.com/ai-robotics/google-cellgemma-cancer-drug-discovery>. Repeats the blog. `V(web)`
- Unite.AI, 2026-12-01: <https://www.unite.ai/google-deepmind-releases-cellgemma-for-virtual-cancer-drug-screens/>. Most detailed secondary source, with the cell lines and drug results that match the preprint. AI-bylined, no outside experts. `V(web)`
- I found no independent expert critique of the GPNMB experiment.

---

## 5. Benchmark results and how much to trust them

### The headline numbers `V(PDF)`

Metric is Pearson delta, which is correlation between predicted and observed change from control. "Normalized Recovery" rescales it so 0 is predicting no change and 1 is the empirical upper bound. **Always name the metric:** the report has several tables that look similar.

| Model | Normalized Recovery (Pearson delta) | Benchmark Score (Pearson delta) | Settings run |
|---|---|---|---|
| CellGemma | 0.489 | 0.426 | 32 |
| Mean-shift baseline | 0.327 | 0.285 | 32 |
| TxPert (best published) | 0.308 | 0.250 | 30 |
| Tx1-3B (frozen encoder) | 0.267 | n/a | partial |
| STATE-SE 600M plus retrained head | 0.269 | n/a | subset |
| GEARS | 0.259 | n/a | 16 |
| MLP baseline | 0.205 | n/a | n/a |
| C2S-Scale 27B (retrained) | 0.162 | n/a | 32 |
| scGPT | 0.128 | n/a | partial |
| Rhaister (summary-statistic baseline) | 0.429 on its 13 settings (CellGemma 0.505, mean shift 0.375 on the same 13) | 0.148 over all 32 | 13 |

- On other metrics the ordering changes. DEG R² at k=20: CellGemma 0.466, mean shift 0.389, TxPert −0.011. ROC-AUC: CellGemma 0.093, while Tx1-3B (0.400), scGPT (0.408), STATE-SE (0.374), MLP (0.311) and C2S (0.289) all score higher. The report itself notes the ordering "partially inverts" on ranking metrics.
- Win counts against mean shift on Pearson delta: CellGemma 32 of 32, Rhaister 12 of 13, TxPert 10 of 30, GEARS 0 of 16.
- The report says all seven published deep-learning and foundation models fall below the mean-shift baseline on magnitude metrics.
- Another worker's summary mislabelled TxPert's 0.308 as a Benchmark Score. It is the Normalized Recovery column, and TxPert's Benchmark Score is 0.250.
- The blog's "nearly 50% more true signal than a simple average" is a loose reading of 48.9% versus 32.7%. That is about 1.5x in relative terms, or +16 points absolute.

### Caveats on the comparison `V(PDF)`

- Every baseline was retrained by the CellGemma authors in their own framework on a shared 19,881-gene vocabulary. Encoders for Tx1-3B, STATE-SE 600M and scGPT were frozen with retrained heads. scGPT scores strongly negative in some tables, which is likely a retraining artifact (`U`).
- **State was not run as released.** The "STATE" baseline is the frozen State Embedder SE-600M with a retrained State Transition head. No released State or ST-Tahoe perturbation checkpoint appears in the tables. So the claim "CellGemma beats State" is not supported.
- **TxPert used public GO and STRING graphs**, not the proprietary graphs, which the report says may affect its performance.
- Other models were run on only 11 to 30 of the 32 settings, and the baselines overlap on only six cytokine settings.
- **Per-setting weak spots (Table A.9):** Rhaister beats CellGemma on L1000 unseen perturbation/cell (.392 vs .375) and Parse unseen perturbation/cell (.334 vs .295), and ties on Parse unseen donor (.200). CellGemma is not significantly better than the strongest competitor in about 8 or 9 settings. Small margins over mean shift include L1000 unseen cell line (.146 vs .128), Dong unseen cell type (.529 vs .502) and Norman one-gene-seen (.493 vs .454).
- The model card's mean-shift baseline differs from Table A.9 in 19 of 32 rows (HF discussion #10, `V(web)`).
- Nobody has published an independent evaluation of CellGemma. Queries used: "CellGemma benchmark independent evaluation", "CellGemma criticism vs State virtual cell", "CellGemma DeepMind reproduce OR reanalysis OR mean baseline OR skeptical Pearson delta".

### Leakage controls `V(PDF)`

- **Described:** cross-dataset holdout harmonization for the fine-tuning sets. Held-out compounds and cell lines in one screen are moved to test in all other screens. VCC and Norman test targets plus the Nadig/Replogle held-out pool are quarantined across all four Nadig/Replogle lines. TISCH2 is split by cohort.
- **Disclosed exception:** ARID1A, PTPN1 and TGFBR2 from the public VCC CRISPRi training split were kept in Norman CRISPRa. This affects 4 of 89 Norman one-gene-seen conditions, and excluding them moves Pearson delta from 0.493 to 0.495.
- **Gemma 4 overlap check:** a 13-gram check found zero overlap between CellGemma's data and Gemma 4's own pretraining corpus.
- **Not found:** any statement that the continued-pretraining corpora were screened against the evaluation datasets. I could not determine whether CELLxGENE Census or scBaseCount contain Norman, Replogle, Tahoe, sci-Plex, Parse or Dong. Norman and Replogle are 10x data in public archives, so scBaseCount could plausibly contain them (my inference, `U`).

---

## 6. Hugging Face and GitHub ecosystem

### Official artifacts

| Artifact | URL | Notes |
|---|---|---|
| Model | <https://huggingface.co/google/cellgemma-e4b> | Apache-2.0, ungated, 15.6 GB, 6,108 downloads and 461 likes at time of check, last modified 2026-12-01 |
| Space "CellGemma Perturbation Studio" | <https://huggingface.co/spaces/google/cellgemma> | Running, 117 to 118 likes |
| Docs repo | <https://github.com/google-gemma/docs> | Generic Gemma docs site; has CellGemma docs and a Colab notebook. Contents not read in full |
| Model card | <https://gemma.ai/models/cellgemma/model-card/> | |
| Discussions | <https://huggingface.co/google/cellgemma-e4b/discussions> | 23 threads, 22 open, none with a Google reply |

- There is only one official variant (E4B). No PyPI package (`cellgemma` and `cell-gemma` both return 404). The Gemma cookbook has no CellGemma content.
- Unrelated: 2025 "CellGemma-3B" community models, and vandijklab's [C2S-Scale-Gemma-2-27B](https://huggingface.co/vandijklab/C2S-Scale-Gemma-2-27B) (Cell2Sentence, Gemma-2 based, Oct 2025). Do not confuse them with this release.
- **Pitfall:** arXiv 2602.23199 shows up in searches as a "CellGemma report" but is an unrelated paper (SC-Arena).

### Community artifacts (all days old; license and fidelity mostly unchecked)

- **GGUF:** [galinilin/cellgemma-e4b-GGUF](https://huggingface.co/galinilin/cellgemma-e4b-GGUF) (about 7.8k downloads), [Omega-Factory/CellGemma-E4B-Turbo-GGUF](https://huggingface.co/Omega-Factory/CellGemma-E4B-Turbo-GGUF), [tenzro/cellgemma-e4b-gguf](https://huggingface.co/tenzro/cellgemma-e4b-gguf) (ships a `stage2_decode.py`).
- **MLX, WebGPU and other quantizations:** about 24 HF models in total, including [lhemerly/cellgemma-e4b-q4-webgpu](https://huggingface.co/lhemerly/cellgemma-e4b-q4-webgpu). Whether Stage-2 decoding stays correct on quantized or non-transformers runtimes is unverified.
- **Fine-tunes:** [abhimanyu12/cellgemma-pairing-qc](https://huggingface.co/abhimanyu12/cellgemma-pairing-qc) (adapter for RNA/protein pairing QC) and one Adamson-based adapter.
- **GitHub:** 73 search hits for "cellgemma", about 35 seen. Notable: [moritztng/tt-bio](https://github.com/moritztng/tt-bio) (136 stars, Tenstorrent runtime), [ghchinoy/cellgemma](https://github.com/ghchinoy/cellgemma), [Fazmin/cellgemma-workbench](https://github.com/Fazmin/cellgemma-workbench), [samctensen/cellgemma-kit](https://github.com/samctensen/cellgemma-kit).

### Minimal run recipe (from the README; not executed)

1. `pip install -U transformers torch accelerate safetensors huggingface_hub`
2. Load `AutoTokenizer` and `AutoModelForCausalLM` from `google/cellgemma-e4b` with `device_map="auto"` and bfloat16.
3. Download `decoders/<dataset>/{config.json, model.safetensors, mean_delta_global.json}`, plus `controls_sample.json` and `kg_sentences.json`. Define the README's `ExpressionDecoder` MLP class.
4. Build the prompt in the fixed order: preamble, perturbation text, `Source:` (top 1,000 baseline genes), `Mean Global prediction:`, `Target:`. Wrap in Gemma 4 turn format and tokenize with `add_special_tokens=False`.
5. Generate with `temperature=0.7` and `max_new_tokens=8192`, parse the `+GENE` and `-GENE` tokens, feed ranks to the decoder, and add the residual to the baseline.

Input preprocessing is pseudobulking, protein-coding genes only, library-size normalization, log1p and uppercase HGNC symbols. **UNVERIFIED:** no one on this project ran it. There is no official vLLM recipe. The README and model card mention only transformers, and the generic gemma.ai deployment menu lists other runtimes without a decoder step.

---

## 7. Datasets

### Overlap with CellGemma's training data

"IN" means named in the model card as training or evaluation data. Reusing an IN dataset as an independent benchmark is invalid unless you use the exact held-out split, and the split manifests are not published (HF discussion #1). Cell lines shared across datasets (K562, A549, MCF7) also carry cross-dataset risk.

| Dataset | Modality and cancer relevance | Scale and size | License and access | CellGemma overlap | URL | Tag |
|---|---|---|---|---|---|---|
| Tahoe-100M | scRNA, drug perturbation, 50 cancer cell lines | 100M+ profiles, 429 GB | CC0, ungated | **IN** | <https://huggingface.co/datasets/tahoebio/Tahoe-100M> | V(web) |
| Tahoe EmeraldBay | scRNA plus cell-count phenotype, anticancer agents | 1.8M+ profiles, 52 lines, 91 treatments, 115 GB | CC-BY-4.0, ungated | **IN** | <https://huggingface.co/datasets/tahoebio/EmeraldBay> | V(web) |
| sci-Plex (GSE139944) | sci-RNA-seq compound screen in A549, MCF7, K562 | 4 sub-experiments | GEO, no explicit license | **IN** (SciPlex 3) | <https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE139944> | V(web) |
| Replogle genome-wide Perturb-seq | CRISPRi in K562 and RPE1 | K562 GWPS 65.8 GB; essential 10.7 GB; RPE1 8.7 GB | CC BY 4.0, open | **IN** (as Nadig/Replogle) | <https://api.figshare.com/v2/articles/20029387> | V(web) |
| Norman 2019 (GSE133344) | CRISPRa combinatorial in K562 | 16 GEO samples | GEO, no explicit license | **IN** | <https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE133344> | V(web) |
| LINCS L1000 (GSE92742, GSE70138) | Bulk signatures, many cancer lines | 1.32M and 354k profiles | GEO, no explicit license | **IN** | <https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE92742> | V(web) |
| Parse 10M PBMC, Dong PBMC | Cytokine response, immune cells | not read | not read | **IN** | n/a | U |
| TISCH2 | Tumor microenvironment scRNA, treatment cohorts | 190 datasets, 6.3M cells | No terms stated | **IN** (clinical source) | <http://tisch.compbio.cn/> | V(web) |
| Virtual Cell Challenge (Arc) | CRISPRi in H1 hESC, not cancer | Derived DE set 125.6 MB on HF | mixed; one atlas file tagged cc-by-nc-sa-4.0 | **IN** | <https://huggingface.co/arcinstitute> | V(web) |
| CELLxGENE Census | Atlas including tumor and disease tissue | LTS 2025-11-08: 1,845 datasets, 162.0M human cells | License not stated on the docs page; open on S3 | **IN** (pretraining) | <https://chanzuckerberg.github.io/cellxgene-census/cellxgene_census_docsite_data_release_info.html> | V(web) |
| Human Cell Atlas | scRNA atlas, mostly healthy | 532 projects | not read | **IN** (pretraining) | <https://service.azul.data.humancellatlas.org/index/projects> | V(web) |
| scBaseCount (Arc) | Mined public 10x data, 27 organisms | 500M+ cells reported | not read | **IN** (pretraining) | <https://github.com/ArcInstitute/arc-virtual-cell-atlas> | U |
| scPerturb | Harmonised perturbation datasets | 26.9 GB, 38 files | CC BY 4.0, open | Aggregates Norman, Replogle, sci-Plex; expect overlap | <https://zenodo.org/records/7041849> | V(web) |
| Adamson 2016 (GSE90546) | CRISPRi Perturb-seq in K562 | 17 GEO samples | GEO, no explicit license | Not listed | <https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE90546> | V(web) |
| Frangieh 2021 (SCP1064) | Perturb-CITE-seq, melanoma and T-cell co-culture | 218,331 cells, about 750 perturbations | Not stated (Broad terms); sign-in required | Not listed | <https://singlecell.broadinstitute.org/single_cell/study/SCP1064> | V(web) |
| OP3 / Open Problems (GSE279945) | PBMC small-molecule screen, weak cancer relevance | 102 GEO samples | GEO, no explicit license | Not listed | <https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE279945> | V(web) |
| TCGA via GDC | Bulk multi-omics, pan-cancer | 33 projects, 11,428 cases; GDC release 46.0 (2026-08-10) | Open and controlled tiers | Not listed | <https://api.gdc.cancer.gov/status> | V(web) |
| CPTAC via GDC | Proteogenomics | CPTAC-2: 342 cases; CPTAC-3: 1,866 cases | GDC tiers | Not listed | <https://api.gdc.cancer.gov/projects> | V(web) |
| PRISM repurposing | Pooled viability, cancer lines | Primary: 4,518 compounds; secondary: 1,448 compounds | Page states no license; files on figshare | Used inside the GPNMB filtering only | <https://depmap.org/repurposing> | V(web) |
| DepMap (CRISPR dependency, expression, drug; includes CCLE) | Cancer lines | Releases 25Q3, 26Q1 (2026-04-01); the homepage reportedly lists 26Q3 | 26Q1 page says only "Copyright Broad Institute". CC BY 4.0 comes from a forum post and the Bioconductor package, so treat as likely but unconfirmed | Used inside the GPNMB filtering only | <https://forum.depmap.org/t/announcing-the-26q1-release/4606> | V(web) for 26Q1; license U |
| GDSC | Drug sensitivity, cancer lines | Release 8.5 (Oct 2023) latest seen | No license text found; bulk download returns HTTP 410 | Used inside the GPNMB filtering only | <https://www.cancerrxgene.org/> | U |
| CLUE | L1000 portal | n/a | Account required, academic non-profit only, no redistribution; tools retired 2026-01-31, data stay on GEO | n/a | <https://clue.io/data> | V(web) |
| PerturBase | Perturbation catalogue | not read | Connection refused | n/a | <https://www.perturbase.cn/> | U |

### Takeaways for dataset choice

- **Tahoe-100M is the strongest cancer fit and is already in training.** Treat it as in-distribution. Use only held-out splits, which Google has not published as manifests (HF #1).
- **Best low-overlap cancer benchmark candidates:** Frangieh (melanoma immune evasion) and Adamson. Neither is named in the model card. Both need a new decoder, because there is no matching one in the repo. Check that neither is hidden inside TISCH2, scBaseCount or scPerturb-derived data.
- **Bulk and clinical sets** (TCGA, CPTAC, PRISM, L1000) sit outside CellGemma's single-cell design unless you train a new decoder.
- **License note:** CellGemma's clinical fine-tuning data came from TISCH2, which states no terms. That is an open question for any derivative work.
- Not researched: pan-cancer single-cell atlases.

---

## 8. Competitor and baseline models

| Model | Architecture | Scale | Perturbations | License | Tag |
|---|---|---|---|---|---|
| CellGemma | Gemma 4 decoder LM with gene tokens | 564M cells pretraining, 10 fine-tuning sets | Drug, CRISPR, cytokine, clinical | Apache 2.0 | V(PDF) |
| [C2S-Scale 27B](https://huggingface.co/vandijklab/C2S-Scale-Gemma-2-27B) | Gemma-2 27B on "cell sentences" | 57M+ cells, 800+ datasets | Prompted perturbation, drug-context screen | Weights CC-BY-4.0, code Apache 2.0 | V(web) |
| [State](https://github.com/ArcInstitute/state) (Arc) | SE embedder plus ST set transformer | About 170M observational and 100M+ perturbed cells | Drug, cytokine, genetic | Code CC BY-NC-SA 4.0, weights non-commercial | V(web) |
| ST-Tahoe | State ST trained on Tahoe-100M | n/a | Drugs | Non-commercial | repo exists, card not read (U) |
| [scGPT](https://github.com/bowang-lab/scGPT) | Masked-expression transformer | 33M human cells | Perturbation in the paper | MIT | V(web) |
| [Geneformer](https://huggingface.co/ctheodoris/Geneformer) | Rank-value encoder | 30M to 104M cells | In silico perturbation | Apache-2.0 | V(web) |
| [scFoundation](https://github.com/biomap-research/scFoundation) | xTrimoGene, 100M parameters | 50M+ cells | Embeddings, used by others | Code Apache-2.0, weights separate | V(web) |
| [UCE](https://github.com/snap-stanford/UCE) | 4- and 33-layer encoders | not stated | None documented | MIT | V(web) |
| [GEARS](https://github.com/snap-stanford/GEARS) | Gene-graph neural network | Small | Single and multi-gene genetic | MIT | V(web) |
| [CPA](https://github.com/theislab/cpa) | Conditional autoencoder | Small | Drug and gene combinations, dose | BSD-3 | V(web) |
| [scGen](https://github.com/theislab/scgen) | VAE | Small | Drug and cell-type response | GPL-3.0 | V(web) |
| [TxPert](https://arxiv.org/abs/2505.14919) | GNN over knowledge graphs | not fetched | Unseen genetic perturbations and cell lines | Article CC BY-NC-SA; no code link found | abstract V(web); rest U |
| [LPM](https://arxiv.org/abs/2503.23535) | Decoder-only large perturbation model | not fetched | Genetic and chemical | not found | U |
| [Tahoe-x1](https://huggingface.co/tahoebio/Tahoe-x1) | scGPT-style encoder, 70M to 3B | 266M cells | Drug-trained | Apache 2.0 | U |
| [TranscriptFormer](https://pypi.org/project/transcriptformer/) | Generative transformer | 112M cells, 12 species | None documented | MIT | V(web) |

### Independent evidence on these models

- The only independent paper that covers several of them is Ahlmann-Eltze, Huber and Anders (Nature Methods 2025): scGPT, scFoundation, GEARS and CPA did not beat additive, no-change or linear baselines. It predates State, TxPert and CellGemma. <https://pmc.ncbi.nlm.nih.gov/articles/PMC12328236/> `V(web)`
- Arc's State claims (50% better discrimination on Tahoe-100M, about 2x differentially expressed gene accuracy) are Arc's own: <https://arcinstitute.org/news/virtual-cell-model-state>. The State README has no benchmarks and no CellGemma mention.
- **C2S-Scale and silmitasertib (Google and Yale, 2025-10-15):** a 27B Gemma model screened 4,000+ drugs and predicted that silmitasertib (a CK2 inhibitor) amplifies antigen presentation under low interferon, with roughly 50% higher antigen presentation in vitro in neuroendocrine cell models. Same organization family as CellGemma, so not independent. <https://blog.google/innovation-and-ai/products/google-gemma-ai-cancer-therapy-discovery/> `V(web)`

---

## 9. Benchmarks and failure modes of the field

| Benchmark or paper | Finding | URL | Tag |
|---|---|---|---|
| Ahlmann-Eltze et al., Nature Methods 2025 | On Norman doubles, all deep models had error well above the additive baseline; no model beat "no change" at predicting genetic interactions; a linear model with pretrained perturbation embeddings was best | <https://pmc.ncbi.nlm.nih.gov/articles/PMC12328236/> | V(web) |
| PerturBench (NeurIPS 2025 D&B) | Simple models are competitive; some models match random on rank metrics despite good RMSE (mode collapse); DEG recall near zero for all models | <https://arxiv.org/html/2408.10609v4> | V(web), first half read |
| Systema (Nat Biotechnol 2025) | Perturbed-mean baselines match or beat state-of-the-art on 10 datasets; control-referenced metrics are inflated by systematic variation | <https://brbiclab.epfl.ch/projects/systema> | V(web), lab page only |
| Delta Gap (arXiv 2611.10658, 2026) | GEARS on Replogle K562 scores 0.977 global Pearson but 0.076 delta Pearson, against 0.267 for a trivial mean-delta baseline. Single-author preprint | <https://arxiv.org/abs/2611.10658> | V(web), abstract |
| Arc Virtual Cell Challenge 2025 | 1,200+ teams; almost all scored worse than the mean prediction on MAE; hybrid deep-learning plus statistics models won | <https://arcinstitute.org/news/virtual-cell-challenge-2025-wrap-up> | V(web) |
| PertEval-scFM (ICML 2025) | Zero-shot single-cell foundation model embeddings give limited gains over simple baselines under distribution shift | <https://proceedings.mlr.press/v267/wenteler25a.html> | V(web), qualitative |
| scPerturBench (Nature Methods 2026) | 27 methods on 29 datasets; the repo notes CPA results are invalid and being rerun | <https://github.com/bm2-lab/scPerturBench> | V(web), scope only |
| VCBench (arXiv 2604.27646, 2026) | Complex models do not consistently beat linear baselines on broad trends; ranking depends on the metric | <https://arxiv.org/abs/2604.27646> | V(web), qualitative |
| Csendes et al., BMC Genomics 2025 | Mean-of-training baseline beat scGPT and scFoundation | <https://doi.org/10.1186/s12864-025-11600-2> | U |
| Mejia et al. (arXiv 2506.22641) | With DEG-weighted metrics and calibrated null and positive baselines, real models are rewarded and the mean baseline drops to null | <https://arxiv.org/html/2506.22641v1> | U |

### Recommended evaluation protocol

1. Always include no-change, perturbed-mean, additive, and a linear model with pretrained embeddings.
2. Report Pearson delta against both the control reference and the perturbed-mean reference, plus the global-versus-delta gap.
3. Use DEG-weighted R² or weighted MSE with negative (mean) and positive (technical replicate) calibration.
4. Add rank and discrimination metrics to expose mode collapse, and report DEG recall.
5. Hold out by perturbation, mechanism, cell line and donor, with confidence intervals. Run every model on identical splits, not subsets.
6. Test on an external dataset from another lab or assay.

---

## 10. Existing use cases and community findings

### What exists

| Item | Date | URL | What it shows | Tag |
|---|---|---|---|---|
| Google blog, GPNMB screen | 2026-12-01 | <https://blog.google/innovation-and-ai/models-and-research/google-deepmind/cellgemma/> | The only official cancer use case (section 4) | V(web) |
| `pranay7863/cellgemma-audit` | Dec 2026 | <https://github.com/pranay7863/cellgemma-audit> | 665 simulations in A549 and K562; zero-shot CRISPR-to-drug target recovery at chance (AUROC 0.503 and 0.517); the GPNMB hit from one drug was a 1-seed artifact (0 of 10); "repurposing" hits are in silico only | V(web), README |
| `raphaelhauser/cellgemma-brain` (HF #19) | Dec 2026 | <https://github.com/raphaelhauser/cellgemma-brain> | Pre-registered LoRA on 24 brain Perturb-seq cohorts. No variant beat the mean-of-other-perturbations baseline. 30 of 64 checks failed. Predictions scored the same when assigned to the wrong target. Single author, not independently run | V(web) |
| `di-omics/cellgemma-knockdown-check` | Dec 2026 | <https://github.com/di-omics/cellgemma-knockdown-check> | 20 K562 knockdowns on a quantized model. Right-gene minus wrong-gene advantage +0.027 (CI −0.031 to +0.097, fail). n=20, so low power | V(web) |
| `antoine-olivier/cellgemma-xray` (HF #9) | Dec 2026 | <https://github.com/antoine-olivier/cellgemma-xray> | Decoder weights alone give negative residuals to `+GENE` tail tokens on all 13 decoders. Fix not validated on held-out data | V(web) |
| `ZhaojieC/cellgemma-bench` | Dec 2026 | <https://github.com/ZhaojieC/cellgemma-bench> | 34 questions x 16 draws; 42 of 192 answers truncated; CD47 predicted up in 6 draws and down in 9 | V(web) |
| `vivmuk/cellgemma-nerve-repair` | Dec 2026 | <https://github.com/vivmuk/cellgemma-nerve-repair> | Not cancer. Only 5 of 15 CRISPRi targets showed on-target knockdown. 900 draws cost about USD 4.74 on L40S GPUs | V(web) |
| `cweekiat/cellgemma-lab` | Dec 2026 | <https://github.com/cweekiat/cellgemma-lab> | Lymphoma pipeline scaffold; no biological results yet | V(web) |
| `TheMemeticist/cellgemma-open-repurposing` | Dec 2026 | <https://github.com/TheMemeticist/cellgemma-open-repurposing> | Many repurposing "hits", no validation; low credibility | V(web) |
| MindStudio tutorial | 2026-12-03 | <https://www.mindstudio.ai/blog/google-cellgemma-local-cancer-research> | Local-run walkthrough, about 16 GB VRAM. Low authority | V(web) |

### HF discussion threads worth reading (all unanswered by Google)

- [#9](https://huggingface.co/google/cellgemma-e4b/discussions/9): Kekulé versus canonical SMILES changes outputs; 15% to 29% of runs hit the 8,192-token cap with no end-of-sequence; drug-pair order changes residual cosine from 0.594 to 0.408; sign-inversion reports. `V(web)`
- [#14](https://huggingface.co/google/cellgemma-e4b/discussions/14): the card's direction and rank encoding differs from the report's (0/1 and 0-based versus ±1 and 1-based). A candidate cause for #9. `V(web)`
- [#17](https://huggingface.co/google/cellgemma-e4b/discussions/17): were held-out responses seen during pretraining? No reply. `V(web)`
- [#19](https://huggingface.co/google/cellgemma-e4b/discussions/19): the negative LoRA result above. `V(web)`
- [#23](https://huggingface.co/google/cellgemma-e4b/discussions/23): greedy decoding collapses to `+` genes only in 3.6% of runs. `V(web)`
- [#10](https://huggingface.co/google/cellgemma-e4b/discussions/10), [#1](https://huggingface.co/google/cellgemma-e4b/discussions/1), [#12](https://huggingface.co/google/cellgemma-e4b/discussions/12), [#6](https://huggingface.co/google/cellgemma-e4b/discussions/6): baseline mismatch, missing split manifests, sample controls for only 2 of 13 decoders, an off-by-one gene index in SciPlex 3 preprocessing. Titles only for some. `U`

### Not found anywhere

CellGemma papers on drug resistance, synthetic lethality, or patient-derived data; third-party wet-lab validation; fine-tuning tutorials; papers citing the report; Reddit or X threads; a Vertex AI Model Garden listing. Searches: "CellGemma tutorial fine-tune", "CellGemma drug resistance / synthetic lethality / repurposing", "cites CellGemma", "CellGemma Vertex AI Model Garden".

### Related work on resistance prediction and reversal (all snippet-level, `U`)

| Work | What it did | Relation to a CellGemma pipeline |
|---|---|---|
| [scTherapy](https://pmc.ncbi.nlm.nih.gov/articles/PMC11450203) (Nat Commun 2024) | Ranks patient-tailored drug combinations in AML from scRNA-seq | Predicts response class, not transcriptional perturbation |
| [PRnet](https://ideas.repec.org/a/nat/natcom/v15y2024i1d10.1038_s41467-024-53457-1.html) (Nat Commun 2024) | Generative model of compound responses; validated candidates in SCLC and colorectal lines | Closest competitor for in silico drug screens with wet-lab validation |
| [scDrugMap](https://arxiv.org/abs/2505.05612) | Benchmark of single-cell foundation models for drug response, 36 datasets | An independent harness CellGemma has not been run on |
| [DrugFormer](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11516065/) | Graph-enhanced language model for single-cell resistance prediction | Prediction only, no reversal |
| [scATD](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12159290/) | Single-cell cancer drug resistance prediction | Classifier |
| [scPPDM / scTREAT](https://arxiv.org/abs/2510.11726v1) | Latent diffusion on Tahoe-100M, compared with scGPT and STATE | Methodological comparator; CellGemma not included |
| [bioRxiv 2025.09.04.674202](https://www.biorxiv.org/content/10.1101/2025.09.04.674202.full.pdf) | Resistant-line differentially expressed genes queried against L1000 for reversal perturbagens | The signature-reversal baseline any CellGemma reversal pipeline must beat |

I found no paper that combines a perturbation foundation model, explicit resistant-state reversal and held-out or wet-lab validation. The search was shallow, so treat that absence as unverified. CRISPR resistance screens and CellOracle-style work were not searched effectively.

---

## 11. Project ideas that challenge the field

Compute figures are **ESTIMATE**, extrapolated from the community cost datapoint (900 draws for about USD 4.74 on L40S GPUs), the 8,192-token cap, and about 15.5 GB of weights. Real cost depends on prompt length and sampling count.

The pattern behind the ranking: the model is days old, the community is already finding problems, and the strongest unfilled need is **independent, reproducible evaluation**, not another interface. Every idea carries scoop risk, so start with idea 1.

| Rank | Project | Verdict | Why it is open | Estimated cost |
|---|---|---|---|---|
| 1 | Sign-inversion and decoder audit | Go | Reported by two parties in HF #9 and reproduced on all 13 decoders, no Google reply, cause unknown, fix unvalidated on held-out data | 1 to 2 days, one 24 to 48 GB GPU, USD 30 to 150 |
| 2 | Pretraining-leakage audit | Go | HF #17 unanswered; the report documents only fine-tuning splits | Metadata matching on CPU in days; membership probes USD 50 to 300 |
| 3 | Independent cancer benchmark vs linear, State and mean baselines | Go | No independent CellGemma benchmark exists; the field's linear-baseline findings suggest the result is not obvious | 1 to 2 weeks, USD 300 to 1,500 |
| 4 | GPNMB lift test: does the model beat simple rankings? | Go | The flagship experiment has no random-compound control arm; test retrospectively on held-out measured data | USD 150 to 600 |
| 5 | Decoder transfer and calibration audit | Conditional go | The card says decoders do not transfer; nobody has quantified it or trained a cancer-specific decoder | USD 100 to 500 plus decoder training |
| 6 | Resistance-reversal pipeline with held-out validation | Conditional go | Real white space (section 10), but needs paired resistant and parental single-cell data, which is scarce, and a new decoder | 1 to 3 months, USD 300 to 1,000 |
| 7 | Cancer-specific LoRA | No-go as a headline | HF #19 reports a pre-registered negative result; run only as a null-capable arm | USD 100 to 500 per run |

### Detail

**1. Sign-inversion and decoder audit.**
- *Data:* the 13 decoders, Tahoe-100M (CC0), Norman, Replogle (CC BY 4.0), the 2 sample-control sets, and split definitions reconstructed from the report's appendix.
- *Validation:* reproduce on greedy and T=0.7 sampling; stratify by output length and clean-stop versus token-cap; decode ground-truth ranked residuals (an oracle Stage 1) to separate decoder bugs from language-model errors; test the direction-encoding mismatch from #14; pre-register a held-out comparison of sign clamping against none.
- *Risks:* it may be user error in the README code; Google may patch it quickly; community fixes written with AI assistance are unreliable.

**2. Pretraining-leakage audit.**
- *Data:* CELLxGENE Census manifests, scBaseCount accession lists, HCA, and the evaluation datasets. Optionally zero-shot membership probes using the model's perplexity on held-out cell sentences against matched unseen ones.
- *Validation:* dataset-ID and accession matching, expression-fingerprint hashing on subsets, and correlating per-setting leakage with the CellGemma-versus-mean gap.
- *Risks:* the scBaseCount corpus is not fully inspectable, and a null result is likely, but a documented null is still publishable. Membership inference is weak for language models.

**3. Independent cancer benchmark.**
- *Data:* Tahoe cancer lines and EmeraldBay (both IN, so held-out splits only), held-out Replogle K562, plus Frangieh and Adamson (not in the card, but they need a new decoder, which ties to idea 5).
- *Baselines:* no-change, perturbed mean, additive, a linear model with pretrained embeddings, State (non-commercial licence), GEARS, TxPert if code is obtainable.
- *Metrics:* section 9's protocol.
- *Risks:* the authors' splits are unavailable; State's license limits use; the community will do this soon; the choice of metric can decide the winner.

**4. GPNMB lift test.**
- *Data:* held-out Tahoe and EmeraldBay cell lines and compounds with measured per-gene log-fold-changes; comparators are mean shift, DepMap-only filters and random ranking.
- *Validation:* top-k enrichment and AUROC for compounds that truly raise a target gene, a pre-registered target list, and bootstrap confidence intervals.
- *Risks:* the gap between surface protein and transcript, which the report itself notes; no wet lab; Tahoe overlaps training, so only held-out splits count.

**5. Decoder transfer and calibration audit.**
- *Validation:* cross-apply each of the 13 decoders to the others and to a new assay; calibration curves of predicted against observed magnitude; dose-response monotonicity; sensitivity to SMILES format and drug order (#9).
- *Risks:* the decoder training recipe is incomplete in the repo, though the report's appendix may suffice; assay differences confound results.

**6. Resistance-reversal pipeline.** This is the direction your `idea.txt` recommended. It stays viable but needs honest framing.
- *Validation:* define a reversal score on held-out cell lines using measured Tahoe or L1000 profiles (not wet lab), compare against a signature-reversal baseline, and hold out drug classes.
- *Risks:* cell-line resistance models are weak surrogates; transcriptional reversal does not imply restored drug sensitivity; it could be a null result.

**7. Cancer LoRA.** Pre-register thresholds like #19 did, include a wrong-target control and a mean-of-other-perturbations baseline. The report says full-weight pretraining updated all parameters jointly, so LoRA may be underpowered.

### Suggested bundle

Combine ideas 1, 2 and 3 into one reproducibility paper, with idea 4 as the discovery-oriented follow-up. It uses open data and a cheap GPU budget, and it directly answers the question the community is asking in the first week.

### On `idea.txt`'s recommended platform

The "Cancer Response Intelligence Platform" in `idea.txt` is feasible as engineering but is a weak research bet *today*. It leans on per-gene and per-cell-population predictions, which the community audits find unreliable, and on resistance data the model was not trained on. Starting with the audits (ideas 1 to 3) tells you whether the platform's core predictions deserve trust before building on them.

---

## 12. What could not be verified and open gaps

**Not verified in this exploration**
- No code was run by me. The recipe in section 6, quantized-model fidelity, and every community repo's code are unexecuted.
- The fetch tool summarizes pages with a small model. Treat all `V(web)` items as summaries, not quotations.
- The report PDF was read through a text extraction by grep and targeted sections, not line by line (about 7,000 lines). Table bolding is lost in extraction, so "best other" entries in Table A.9 are inferred from the numbers.
- Whether CELLxGENE Census, HCA or scBaseCount contain the evaluation datasets (the Cell paper on scBaseCount returned HTTP 403).
- Whether Google replied anywhere. As of the fetches, no discussion thread has a Google reply.
- DepMap's file-level license, GDSC's license and current download URL, TISCH2 terms, PerturBase, CCLE as its own page, and the 2026 Virtual Cell Challenge outcome.
- LPM, TxPert, Tahoe-x1 and ST-Tahoe: scale, code and license from snippets only.
- About 38 of 73 GitHub search hits were not read.
- Whether the Gemma 4 base license adds restrictions beyond the Apache-2.0 declaration.

**Conflicts between sources, resolved or left open**
- *Context length:* the card says 16K, `config.json` says 131072. Resolved to 16,384 as the supported length; the config value is likely inherited (inference).
- *Parameters:* 4.5B "effective" versus 7.73B counted. Probably different counting conventions (inference).
- *vLLM:* one worker reported it in the README; another found no mention. Re-read: the README documents only transformers.
- *Normalized Recovery versus Benchmark Score:* resolved in section 5.

**Remaining targeted tasks before any public or wet-lab claim**
1. Match CELLxGENE Census and scBaseCount dataset identifiers against Norman, Replogle, Tahoe, sci-Plex, Parse, Dong and TISCH2.
2. Read the report's Section M.2 to reconstruct split definitions, since manifests are not published.
3. Confirm DepMap and PRISM licenses from the primary Downloads page, once it is reachable.
4. Re-check bioRxiv and arXiv for independent CellGemma evaluations in early 2027.
5. Run the minimal recipe and ideally the sign-inversion check yourself before building on either.

**Responsible-use limits.** CellGemma is a computational research model, not a diagnostic tool and not a source of clinically effective treatments. Any biological claim needs validation on independent experimental data and, ultimately, laboratory work.

---

## Appendix: how the research was run

- **Workstreams:** WS1 core model; WS2 Google announcements and GPNMB; WS3 Hugging Face and GitHub; WS4 cancer datasets; WS5 competitor models; WS6 benchmarks and failure modes; WS7 use cases and community; WS8 project ideas (written by the supervisor).
- **Supervisor round 1:** audited all seven reports against a 13-point rubric, resolved conflicts using the PDF text, read HF discussions #9, #17 and #19, and ranked the ideas.
- **Round 2:** R2A per-setting results and leakage, R2B README, docs and community repos, R2C DepMap, State and resistance prior work.
- **Process note:** one worker downloaded the 18 MB report PDF and extracted its text without first asking for permission. It came from the Google URL you cited. Nothing else was downloaded: weights, datasets and archives were not fetched.
- **Intermediate reports** (`ws1.md` to `ws7.md`, `supervisor.md`, `r2a.md` to `r2c.md`, and the PDF extract) are in the session scratchpad, which a reboot or cleanup can clear.
