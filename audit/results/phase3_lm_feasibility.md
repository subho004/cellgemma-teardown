# Phase 3: can CellGemma-E4B run locally? (feasibility, 2026-12-04)

## Verdict: FEASIBLE WITH CAVEATS

An official-weights 8-bit MLX build runs end to end on this Mac (M4, 16 GB): about 8.5 GB peak, 18 tokens/s, about 80 s per sample, valid `+GENE/-GENE` output. Caveats: BF16 cannot run here, so fidelity to the reference cannot be measured directly; 4-bit visibly changes output length and gene content (see Q4); a single prompt was tested, so all stats are n=1.

## Environment and versions
- Throwaway venv `data/envs/mlx` (not in pyproject): Python 3.12.12, mlx 0.32.5, mlx-lm 0.32.2, transformers 5.26.0, tokenizers 0.23.3. Host: Apple M4, 16 GiB; MLX reports `max_recommended_working_set_size` 11.84 GiB.
- Official source: `google/cellgemma-e4b` at revision `6212145e0131d3744171739ea5232afc6aaa7c76`, license Apache-2.0, ungated. The 3 shards (14.4 GiB, 15.46 GB) were downloaded with resumable `huggingface_hub.snapshot_download`; sha256 of each shard matches the Hub LFS oid.

## Q1. Runtime support
- mlx-lm added Gemma 4 in v0.31.2 (2026-04-07, PR #1093 "Add gemma 4"; follow-up fixes for per-layer projection with quantization #1112 and KV-shared layers #1158 in v0.31.3). Installed 0.32.2 contains `mlx_lm/models/gemma4_text.py` implementing per-layer inputs (`embed_tokens_per_layer`, `per_layer_input_gate`, `per_layer_projection`), shared-KV layers, sliding/full attention. It loaded the official `gemma4_text` checkpoint without patches and generated sensible output. YES.
- llama.cpp: the installed Homebrew build (1.0.0, build 12359) contains `llama_model_gemma4` and a `gemma4_ple` graph input, so it also supports the architecture. Community GGUFs exist (`galinilin/cellgemma-e4b-GGUF`: BF16 15.5 GB, Q8_0 8.6 GB, Q6_K 6.8 GB, apache-2.0, sha `ccd291c8d81b5786a9416e3727b86a7231bad3db`). NOT downloaded or run (not needed); listed only as a fallback runtime.

## Q2. Quantized weights (provenance)
Converted ourselves from the official shards; no community build was used. Conversion fit in RAM: both conversions took 47 s total, peak memory footprint 12.9 GB (RSS 6.5 GB), no swap issue.
```
uv run python scripts/fetch_cellgemma_lm.py                       # -> data/cellgemma_lm (REVISION.txt)
data/envs/mlx/bin/python scripts/convert_cellgemma_mlx.py         # mlx_lm.convert, affine, group size 64
```
| Output | Size on disk | Bits | Provenance file |
|---|---|---|---|
| `data/cellgemma_mlx/8bit` | 7.65 GiB (8.21e9 B) | 8 | `PROVENANCE.txt` (source revision, mlx-lm/mlx versions) |
| `data/cellgemma_mlx/4bit` | 4.05 GiB (4.35e9 B) | 4 | same |

Community MLX repos exist (`pratikgx/cellgemma-e4b-MLX-8bit`/`-4bit`, `galinilin/cellgemma-e4b-MLX-8bit`, `bsisduck/cellgemma-e4b-mlx-4bit`/`-bf16`, `joeynyc/...`); not needed, not used.

## Q3. Smoke test (K562, control cell 0, `Gene knockdown: ` + MYC KG sentence, decoder `k562` mean deltas)
Prompt built exactly per README (preamble, top-1000 Source and Mean Global genes, `<bos><|turn>user\n...<turn|>\n<|turn>model\n`, `add_special_tokens=False`); stop on eos (id 1) and `<turn|>` (id 106). Prompt = 14,374 chars = 4,484 tokens. Sampling for T=0.7 also applies top_k=64 and top_p=0.95 from the official `generation_config.json` (HF `generate` would apply them too).

Tokenizer: every gene is one token (all 18,238 K562 genes encode to exactly 1 token, ids in the 262k-282k extended range, e.g. MYC=277135, TP53=278352, GAPDH=267394, RPL13A=278753, MT-CO1=277650, KRTAP19-1=269031). In running text each gene is `▁` + gene token (2 tokens per gene), and `+MYC` = `+`, `MYC`.

| Model | Mode | Gen tokens | Stop | Parsed up / down | Decode tok/s | Prefill tok/s | MLX peak mem | Wall |
|---|---|---|---|---|---|---|---|---|
| 8-bit | greedy | 1,279 | stop | 309 / 330 | 18.2 | 482 | 8.49 GB | 80 s |
| 8-bit | T=0.7 | 1,255 | stop | 301 / 326 | 18.0 | 528 | 8.49 GB | 78 s |
| 4-bit | greedy | 3,607 | stop | 532 / 1,261 | 32.6 | 615 | 4.89 GB | 118 s |
| 4-bit | T=0.7 | 8,192 | length (cap) | 2,021 / 2,033 | 30.8 | 596 | 4.89 GB | 273 s |

Model load: 8-bit 5.2 s (7.65 GB), 4-bit 2.9 s (4.05 GB). All emitted tokens parse as signed gene symbols from the K562 gene list (8-bit: 639/639 whitespace tokens known; 4-bit greedy 1,793/1,803; 4-bit sampled 4,054/4,098). Outputs interleave `+` and `-` genes (rank order alternating by magnitude), about 48% up.
- 8-bit greedy head: `+GYPB -VIM +BLVRB -WDR43 +HBZ -RRP1B +SLC25A37 -TSR1 +ALAS2 -PSMG1 +CRYM -NDUFAF2 ...`
- 8-bit greedy tail: `... -POLR1B -ISOC2 -NOL7 -NTHL1 -EEF1A1 -MRPS15 -PABPC1 -CCT4 -NDUFAB1 -LSM7 -IMPDH2 -ESD -DDX39A -TFRC`
- 4-bit greedy head: `+HBD -PAICS +GYPB -VIM +BLVRB -WDR43 +ALAS2 -TSR1 +HBZ -NOLC1 ...`; tail ends in a run of `-` genes (`... -RPL5 -ME2 -NASP -SLC1A5 -RNF126 -POLR3K -GAR1 -NSA2 -CDCA7 -NME1`).
Biology note (not evaluated): heme/erythroid genes (GYPB, HBZ, ALAS2, HBG2) predicted up and ribosome-biogenesis/nucleolar genes down for MYC knockdown, directionally plausible. Not a scientific validation.

## Q4. Fidelity, 8-bit vs 4-bit (BF16 not runnable: 15.5 GB weights exceed the 11.84 GiB GPU working-set limit and 16 GB RAM)
- Teacher-forced, same prompt, reference = first 400 tokens of the 8-bit greedy output: mean token log-prob 8-bit -1.172 vs 4-bit -1.364; mean |diff| per token 0.267 nats; Pearson r of per-token log-probs 0.914. So 4-bit assigns the 8-bit continuation noticeably lower probability (mean -0.19 nats/token).
- Jaccard of the first 200 unique genes in output order (signed gene identity identical to unsigned here):

| Pair | Jaccard top-200 |
|---|---|
| 8-bit greedy vs 4-bit greedy | 0.444 |
| 8-bit T=0.7 vs 4-bit T=0.7 | 0.389 |
| 8-bit greedy vs 8-bit T=0.7 (sampling noise, same model) | 0.351 |
| 4-bit greedy vs 4-bit T=0.7 | 0.394 |

  The 8-vs-4 overlap (0.44) is no lower than the same-model greedy-vs-sampled overlap (0.35-0.39), so within the sampling noise of n=1 the top-200 gene set is not distinguishably changed by 4-bit. Top-200 sets are dominated by sampling randomness; this is a weak test.
- Length behaviour differs markedly: 8-bit emits about 630 genes and stops (both modes); 4-bit emits 1,470-2,570 unique genes and in one sampled run hit the 8,192-token cap. Because the ExpressionDecoder takes list length as a feature (`len(up)`, `len(down)`), 4-bit is not a safe drop-in. Recommendation: 8-bit only for benchmarking.
- What must be true for fidelity claims: (1) 8-bit must be validated against BF16 on at least one machine with more memory or via a GGUF BF16 on a larger host, or accepted as a stated limitation; (2) the pilot should repeat several seeds/cells and check that list length and top-k overlap stay stable; (3) results need to be reported as "CellGemma 8-bit MLX (affine, gs64) at revision 6212145", not as the BF16 model.

## Q5. Throughput and pilot size
- Per sample (8-bit): prefill 4.5k tokens about 9 s plus about 1.3k decode tokens at 18 tok/s about 70 s, giving about 80 s. Throughput about 45 samples/hour; allow for outliers (cap 8,192 tokens = about 455 s) so plan on 35-45/hour. 4-bit would be about 2x faster per token but outputs are 3-6x longer, so no net gain and fidelity worse.
- Memory is not the bottleneck (8.5 GB peak); the machine also hosts other agents, so run one LM process at a time.
- Recommended pilot: 60 samples (about 1.5 h): one dataset (K562), 20 distinct perturbations x 3 cells each, greedy plus one sampled seed on a 10-sample subset; log list length per sample. Scale to 200+ only if the pilot shows stable lengths and a score above the mean-delta baseline. Budget disk: LM shards (14 GB) can be deleted after conversion to free space (regenerable via `fetch_cellgemma_lm.py`).

## Files
- `scripts/fetch_cellgemma_lm.py`, `scripts/convert_cellgemma_mlx.py`, `scripts/cellgemma_lm.py` (reusable: `build_prompt`, `load_model`, `generate_residual_genes(prompt, model, tokenizer, gene_set, temperature, max_new_tokens, seed)`, `teacher_forced_logprobs`, `parse_genes`), `scripts/lm_smoke_test.py`.
- Run with `data/envs/mlx/bin/python scripts/lm_smoke_test.py` (about 10 min cold; cached runs in `data/cellgemma_lm_runs/`). Raw numbers: `audit/results/phase3_lm_smoke.json`.
- Not done: llama.cpp run, BF16 reference, multi-sample statistics.
