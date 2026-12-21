# Broad development results — 2026-12-21

Code commit 95d5d232e679f2e476c5e1651855e3445190177d. Frozen cohort 4c96dd43c76b68a6e405163368ce193b4f7f821a83495ca37d3e951313bf8209, 1,925 decisions across 16 research symbols; 491 extra decisions; 44,958 additional SIP bars fetched, 8,346 required points retained. 1,924 feature-ready, 1,923 label-ready, 1,922 both. Tests: 81 passed. Remote research result hash 0f29b2292d6139810ca3eb7bace594abf16c94ea2362588f5ab37c79265c9505; raw files retained in private Render temporary research directory. Isolated Neon saved the frozen cohort, results, gate, 117 selected endpoint pairs, scores and memberships, and uncertainty summary. Endpoint prices independently recomputed from the observed output; evaluator manually transported, not a direct repository deployment.

| Strategy | Selections | Mean return at 0.2% estimated cost | Mean at 0.5% estimated cost |
|---|---:|---:|---:|
| Matched original | 18 | -0.255468% | -0.555468% |
| Broad ridge | 117 | -0.186052% | -0.486052% |
| Causal concentration cap | 66 | +0.066446% | -0.233554% |
| Cap + volatility gate | 42 | +0.150550% | -0.149450% |

Cap-only passes the count, days (27), both active folds and symbol concentration (17/66 = 25.76%), and base net return. It fails stress-cost net return. Volatility gate accepts September only and fails sample count, day count, active folds and stress cost. Neither promotes. October cap-only -0.080735% base net; September +0.150550%. Cap only gross break-even estimated cost approximately 0.266446%. 10,000 resampled selected-day bootstrap percentile interval for cap-only net mean [-0.352407%, +0.488382%]; zero inside. Descriptive uncertainty only: serial dependence, model selection and overlapping development cohorts not accounted for. These are simulated price-path observations, not actual fills or verified fees, not portfolio equity returns.

Neon run IDs: broad_spaced_cohort_v3, broad_spaced_development_v3, broad_spaced_gate_v3, broad_spaced_uncertainty_v3. November/December unopened in this run. No production changes or orders. Next work: reconstruct executable bid/ask references and test entry/exit timing using earlier training periods only, freeze all policy parameters before further independent evaluation. Do not loosen stress gate or claim profitability from the small positive mean.
