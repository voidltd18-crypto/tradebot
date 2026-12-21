# V16 — same-horizon expectancy challenger

Research only. Original V2 symbol expectancy mixes actual/recorded closed-trade holding periods; V16 reconstructs a uniform 30-minute historical ask-to-bid reference from earlier completed opportunities. No legacy confidence, rich memory or historical profile used as predictors. No production integration, orders, deployment or November–December access.

## Frozen protocol
Code commit 4e3d9ba4791c2a77caefa5a209caa424ae722e93 before evaluation. Verify frozen broad scanner cohort hash, exact V6/V7 compact SHA manifests, V6 outer membership, V7 sample membership and V14 full evidence integrity. V6/V7 compact quotes are previously verified but timestamp and displayed sizes not retained; V14 full quote evidence SHA 5b2315392b190664dcb64da19dbfb25d0a31bcb70c8fcacf43e426bb4bebaa83. 393 disjoint scanner IDs (93 V6, 120 V7, 180 V14), deduplicate by earliest scanner event per symbol/New York date, never by outcome or completeness. 329 remaining (91/93/145), 64 duplicate symbol-days removed. Corpus SHA caaf28298137f2655ff0fb7d07e6b2c91cb8a95fe56ed391eb78dec2b4ed41d0; dedup SHA 52fcd48065bd7dc957f2e83f3786c7405136a7229e25d37428de451ced03e6c5.

Quote references floor(decision)+1m ask entry and +31m bid exit. Already includes observed spread; additional 0.2/0.5pp residual cost estimates are not verified broker fees or slippage. Missing entry recorded, missing exit unvalued, no substitute. July–August -> September; July–September -> October; only previously completed 30m reference outcomes strictly before cutoff; min 30 resolved observations over 10 dates. Symbol mean shrunk by ten global pseudo-observations, min five resolved prior symbol-days. Diagnostic support-only, raw symbol expectation >.5pp, shrunk >0; primary shrunk >.5pp. No tuning. Complete-case training reports unresolved, and missingness may bias estimates. Model is historical quote expectancy, not calibrated probabilities or actual fills.

## Development results
| Period | Dedup opportunities | Valid entry | Complete pairs |
|---|---:|---:|---:|
| Jul–Aug | 114 | 113 | 112 |
| Sep | 111 | 103 | 102 |
| Oct | 104 | 100 | 96 |
| Total | 329 | 316 | 310 |

| September–October policy | Intended/entered/resolved | Quote return mean | Net +0.2pp | Net +0.5pp | Realized portfolio P&L base/stress |
|---|---:|---:|---:|---:|---:|
| All | 215/203/198 | +0.06134% | -0.13866% | -0.43866% | -$54.06/-$160.84 (2 open) |
| Original scanner approved | 16/15/15 | -0.12796% | -0.32796% | -0.62796% | -$9.84/-$18.84 |
| Supported symbol | 172/167/166 | +0.08159% | -0.11841% | -0.41841% | -$44.10/-$141.29 (1 open) |
| Shrunk positive diagnostic | 90/85/84 | +0.03187% | -0.16813% | -0.46813% | -$25.25/-$73.25 (1 open) |
| Raw stress | 0/0/0 | n/a | n/a | n/a | $0/$0 |
| Shrunk stress primary | 0/0/0 | n/a | n/a | n/a | $0/$0 |

September training: 112 of 114 resolved, 21 dates, pooled quote mean +0.02596%. October training: 214 of 225 resolved, 42 dates, pooled +0.03418%. No supported symbol exceeded 0.5pp predicted quote return in either model, even unshrunk. Primary abstained; zero trades is not a profitable strategy. Positive diagnostic September quote mean +0.08589%, October -0.02214%, weaker than all opportunities pooled. Original approvals were deliberately oversampled in V14 and sparse here; not representative of all decisions or live fills. Fixed starting $1k, five fixed $200 slots, no overlapping same-symbol, strictly earlier settlements. Open positions make total returns unknown; realized P&L not mark-to-market.

Gate failed: insufficient selections/dates/folds, positive net return absent, reused development dates. This is a development-only comparison, not independent evidence, no further threshold reduction justified. 190 software tests passed. Neon records expectancy_development_v16 and expectancy_paths_v16_all/original_approved/supported/raw_stress/shrunk_positive/shrunk_stress, paths stored in column-order arrays with path_fields; all promotion_eligible=false. Reproduce python -m backend.supreme.expectancy_v16 .research-private. No new account or shell required. Next priority: quantify uncertainty and cost sensitivity of observed reference returns, then establish a decision-time evidence contract for genuinely fresh prospective research, not more strategy mining on these same dates.
