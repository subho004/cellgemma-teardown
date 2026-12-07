# Phase 2 notes: pretraining-leakage audit (metadata only)

Run 2026-12-04 with `scripts/audit_pretraining_overlap.py`. Tags: VERIFIED(fetched) = read from the source during this run; UNVERIFIED = memory, inference, or not reachable.

## Question
Do the continued-pretraining (CPT) corpora named in the model card (CZ CELLxGENE Discover, Human Cell Atlas, scBaseCount) contain datasets that CellGemma was fine-tuned or evaluated on? The report controls leakage between fine-tuning sets and against Gemma 4, not against the CPT corpora (HF discussion 17, UNVERIFIED: not re-read here).

## Method
1. Identifier table (`phase2_eval_datasets.csv`): DOIs checked against Crossref, GEO series checked via GEO brief text (title, PMID, per-sample SRX list), HF and figshare entries checked by API. Replogle has no GEO series I could find; its BioProject PRJNA831566 was found via ENA by title and used to list its SRX experiments (VERIFIED(fetched) for the title match; that CellGemma's "Replogle" is this release is inferred).
2. CELLxGENE Discover: public curation API, all 410 collections and their 2,302 datasets (collection list plus per-collection detail, cached in 11 chunks under `data/census_manifest/`). Match by DOI (collection DOI, links, dataset citations), GSE accession, title phrase. No matrices fetched.
3. Human Cell Atlas: Azul `/index/projects`, all 532 projects (11 cached pages under `data/hca_manifest/`). Same matching using project accessions, publication DOIs, titles.
4. scBaseCount: Arc public GCS bucket, human `sample_metadata.parquet` for releases 2025-02-25 (16,077 samples) and 2026-01-12 (35,263 samples), about 0.5 MB and 3 MB. Match by intersecting each study's SRX list (from GEO or ENA) with `srx_accession`, plus `czi_collection_id` / name for NRX rows.
5. Match types: exact = DOI, accession, or SRX overlap; probable = distinctive title phrase; possible = weak keyword rule. No weak rule fired after I removed generic cytokine+PBMC keywords for Parse and Dong (they only matched unrelated studies).

## Results (VERIFIED(fetched) unless marked)
| Dataset | Result |
|---|---|
| sci-Plex 3 | exact in CELLxGENE Discover: collection 00109df5-7810-4542-8db5-2288c46e0424 (DOI 10.1126/science.aax6234), A549/K562/MCF7 sci-Plex datasets, 581,777 cells in total, published 2020. None in HCA. Its 4 SRX are absent from both scBaseCount tables. |
| Replogle 2022 (K562 GWPS/essential, RPE1) | exact in scBaseCount 2026-01-12: 6,237 of 7,883 experiments of PRJNA831566 are listed (about 84.0M cells; K562 4,398 and RPE1 1,620 samples). Not in the 2025-02-25 release, CELLxGENE, or HCA. |
| Nadig 2025 (HepG2, Jurkat) | exact in scBaseCount 2026-01-12: 2,063 of 2,240 SRX of GSE264667 (about 21.9M cells). Not in the 2025-02-25 release, CELLxGENE, or HCA. |
| Norman 2019 | none found: 0 of 16 GSE133344 SRX in either scBaseCount release; no DOI or accession hit in CELLxGENE or HCA. |
| Tahoe-100M, EmeraldBay, VCC | none found, but weakly tested (see limits). Tahoe-100M and VCC are hosted in the same Arc Virtual Cell Atlas bucket, separately from scBaseCount (README, VERIFIED(fetched)). Whether CellGemma's "scBaseCount" includes Arc's other atlas folders is UNVERIFIED. |
| Parse 10M PBMC, Dong PBMC, TISCH2, L1000 | none found, weakly tested. L1000 is bulk and not expected in single-cell corpora. |

Table A.9 correlation (plan step 4) was not done: the report text file was missing from the scratchpad, and only two settings families have confirmed overlap.

## Limits (what could not be inspected)
- **CPT selection is unknown.** The report describes 717 curated datasets (from the task brief, UNVERIFIED here); that list is not public. A match means the dataset was available to the pipeline, not that it was used. A "none" means nothing was found by these rules.
- **CELLxGENE:** I inspected the current Discover collections (410 collections, 2,302 datasets), not the Census LTS snapshot the model may have used (docs list 1,845 datasets for 2025-11-08, UNVERIFIED here). Datasets added or removed since are not distinguishable. Expression data not read.
- **HCA:** all 532 project records read (titles, accessions, publication DOIs); no file manifests or matrices.
- **scBaseCount:** only human sample tables (SRX level) were read, 2 of the releases, and only the `GeneFull_Ex50pAS` quantification. The 26 other organisms, the cell-level `obs_metadata.parquet` files (0.9 to 6 GB), the h5ad matrices (39.5 TiB), and the HF `Stack-scBaseCount189M` shards were not inspected. Which release the CPT used is unknown, so the two columns are separate.
- **No identifier means weak testing:** Tahoe-100M, EmeraldBay, VCC, Parse 10M and Dong (GEO series not found) can only be tested by title/DOI text in Census/HCA and by an SRX list in scBaseCount, which does not exist for them. TISCH2's source cohorts were not enumerated, so cohort-level overlap with scBaseCount (which mines public GEO/SRA) is untested and plausible (inference). Raw-data absence from SRA could also explain Norman and sci-Plex misses (scBaseCount only processes SRA reads, inference).
- Dong's source paper (CINEMA-OT) is a best guess, UNVERIFIED.
- Even an exact accession match does not say whether a matched cell falls in a CellGemma held-out split; manifests are unpublished. Treat exact-match datasets (sci-Plex 3 in Census; Replogle and Nadig in scBaseCount 2026) as not clean held-out benchmarks for the CPT-leakage question until Google states the CPT screening.

## Files
`audit/results/phase2_eval_datasets.csv`, `phase2_overlap.csv` (with `test_strength`), `phase2_cache_stats.json`, `docs/figures/phase2_overlap_matrix.png`. Raw caches: `data/census_manifest/`, `data/hca_manifest/`, `data/arc_manifest/`, `data/phase2_cache/` (all gitignored, rerun resumes).

## Addendum: candidate benchmark datasets (2026-12-04)
Added to `EVAL_DATASETS` in `scripts/audit_pretraining_overlap.py` and rerun with the same method and caches (Discover 410 collections, HCA 532 projects, scBaseCount human sample tables 2025-02-25 and 2026-01-12; metadata only). These are candidate benchmarks, not CellGemma eval sets. DOIs (Crossref) and GEO series (title and PMID) VERIFIED(fetched). SRX lists from GEO brief text, or ENA for Replogle.

| Dataset | Identifiers | Discover | HCA | scBaseCount 2025-02-25 | scBaseCount 2026-01-12 | Test strength |
|---|---|---|---|---|---|---|
| Adamson 2016 | GSE90546, 10.1016/j.cell.2016.11.048 | none | none | 0/17 SRX | 0/17 SRX | identifier (strong) |
| Dixit 2016 | GSE90063, 10.1016/j.cell.2016.11.038 | none | none | 0/6 SRX | 0/6 SRX | identifier (strong, human table only; series includes mouse cells) |
| Frangieh 2021 | SCP1064, 10.1038/s41588-021-00779-1 | none | none | not testable | not testable | Discover/HCA: identifier; scBaseCount: title-only (weak) |
| Papalexi 2021 | GSE153056, 10.1038/s41588-021-00778-2 | none | none | 0/14 SRX | exact, 8/14 SRX (8 THP-1 5' GEX samples, 89,598 cells) | identifier (strong) |
| Shifrut 2018 | GSE119450, 10.1016/j.cell.2018.10.024 | none | none | 0/8 SRX | 0/8 SRX | identifier (strong) |
| Replogle 2022 RPE1 only | PRJNA831566, ENA sample_title matches RPE1 | none | none | 0/1,848 SRX | exact, 1,698/1,848 SRX (91.9%) | identifier (strong) |

- **Frangieh has no GEO series.** The paper (PMC8376399, data availability) gives processed data on Broad SCP1064 and raw data via Broad DUOS (controlled access). So there is no SRX list and scBaseCount (which mines SRA) cannot contain it by accession. "none" there rests on Discover/HCA DOI, SCP1064 and title phrase only; a copy deposited under another identifier would not be seen.
- **Papalexi:** the 6 absent SRX are probably the ADT/HTO/GDO libraries of the same series (GEO sample titles list cDNA, ADT, HTO and GDO libraries); this is inference, not checked per SRX.
- **Replogle RPE1** is a subset of the existing Replogle row (same BioProject), selected by regex `rpe-?1` on the ENA `sample_title`; the 1,698 SRX are experiment-level (lanes), not samples, so they do not equal the 1,620 RPE1 samples quoted for the Replogle row above.
- The "none" results for Adamson, Dixit, Shifrut mean none of the SRX are in the two human release tables; other releases, other organisms (Dixit BMDC are mouse), and non-SRX routes (CPT used its own 717-dataset list) are not covered. Adamson/Dixit/Shifrut also show 0 hits in Discover and HCA by DOI/GSE/title.
- Same caveats as above: a match means availability to the pipeline, not use; no match against any held-out CellGemma split was possible.
