# Phase 3 Adamson scale-up (greedy, 8-bit MLX, 35 scored gene perturbations; UPR-arm labels and genes outside the k562 vocabulary excluded)
Thresholds from audit/preregistration.md were written for n=7 (>=5/7 = 71%); applied here as the same fraction.
- B1 beats mean-shift-only: FAIL 9/35 (CellGemma mean Pearson delta 0.182 vs mean-shift-only 0.222).
- B2 beats leave-one-out perturbed mean: FAIL 8/35 (LOO mean 0.442).
- B3 Systema-style >0: 22/35 = 63%, below the 71% bar: FAIL (marginal), mean values small.
- B4 target in -GENE list: 17/35 = 49%, below 57% bar: FAIL (but well above what chance would give for a 1-2k gene list is not established).
- B5 sign-clamp gain >=0.02: PASS marginally (+0.0205 mean); the pilot gave -0.001, so treat as inconclusive.
- B6 top-1 centroid matching above chance: 2/35 = 5.7% vs chance 1/81 = 1.2%; nominally above chance, 2 hits only.
Fidelity: 19/35 runs hit the 8192-token cap. Capped runs score no better than stopped ones (0.200 vs 0.161 Pearson delta).
Caveat: Pearson delta here is dominated by the shared stress/essential-gene response, which mean-shift-only already captures at 0.22 on this larger set.
