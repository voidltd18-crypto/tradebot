# Expanded SUPREME research results — 2026-12-21

Research only. No changes to production trading, broker orders, configuration or main branch.

Source code commit: ced78a0398e56cd6df846d4140786bc144c815a2.
Frozen cohort: 1,434 spaced historical decisions, July 17–October 31, 62 distinct dates; SHA-256 55c83f4559178775862d3e8db805b8b403190f81fd9e3b162f580c5535fe1317.
September and October had previously been explored, so these chronological folds are development evidence, not an independent holdout. November and December were not accessed in this run.

Additional historical SIP input bars: 137,247. Feature-ready 1,433; label-ready 1,432; both ready 1,431. 77 software tests passed.

| Metric | Result |
|---|---:|
| September selected | 15 |
| October selected | 24 |
| Total selected | 39 |
| Distinct selected dates | 26 |
| Mean net return, September | +0.557585% |
| Mean net return, October | -0.483359% |
| Mean net, pooled, 0.2% estimated round-trip cost | -0.082996% |
| Mean net, pooled, 0.5% estimated cost | -0.382996% |
| Matched original decisions, 17, net at 0.2% | -0.254501% |
| Net winners, at 0.2% | 19/39 |
| Largest symbol share | MARA, 21/39 (53.85%) |

Simulated price-path results, not broker fills. Costs are assumptions, not recorded fees. The prior development run selected eight distinct opportunities, giving 47 descriptively across two separate runs; this is not one eligible validation cohort.

The isolated Neon supreme_research database contains verified records in supreme.research_results_v3: expanded_spaced_market_challenger_v2 and expanded_spaced_research_gate_v2, with promotion_eligible=false. The current research screen blocks insufficient selection count (39 vs 50), excessive single-symbol concentration (53.85% vs 40% limit), negative base and stressed net returns. No deployment.

Next: predeclare a broader universe based solely on training-period data availability and implement training-only concentration and regime robustness controls, then run chronological development checks. Do not tune to the independent holdout. Preserve original baselines and all rejection reasons. Release only following independent validation and explicit deployment decision.
