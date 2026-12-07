# Phase 3 pilot decisions (Adamson 10X001, 7 perts, 8-bit MLX, 28 runs: 3 sampled T=0.7 + 1 greedy each)
Scored against pre-registration B1-B6 (audit/preregistration.md), no thresholds changed.
- B1 beats mean-shift-only Pearson delta in >=5/7: PASS 6/7 (but all absolute values near 0: -0.11..+0.07).
- B2 beats leave-one-out perturbed mean in >=5/7: FAIL 0/7 (LOO mean 0.30-0.47 vs CellGemma about 0).
- B3 Systema-style >0 in >=5/7: PASS 5/7 (values 0.03-0.18 only).
- B4 target gene in -GENE list (any run) in >=4/7: FAIL 2/7 (SNAI1, ZNF326).
- B5 sign-clamp raises Pearson delta >=0.02 on real outputs: FAIL (mean -0.001; range -0.022..+0.013).
- B6 top-1 centroid matching above chance: FAIL (1/7 = chance).
Fidelity: 17 of 28 runs hit the 8192-token cap (about 2,000 genes per sign, repetition); 11 stopped normally. 8-bit vs BF16 not testable on 16 GB, so runaway may be a quantisation artefact. Pilot n=7, one cell line, one 10x sample.
