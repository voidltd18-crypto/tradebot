# SUPREME V7 — development evaluation (NOT approved for trading)

## Frozen data and scope

No orders, production change, deployment or November–December outcome access. Existing Render shell used only for temporary read-only historical Alpaca SIP requests, without new accounts or subscriptions. Frozen July–October scanner cohort of 1,925 records, excluding all 93 V4/V6 quote-tested IDs; SHA256 sample 42cfc337c55f3bf6efe7863a0cc153732f77ed7fcad8c9b47ea2d66a6d49b87e. Outcome-blind deterministic ID hash ordering, at most one symbol per date, round-robin over dates, 40 opportunities in each of July/August, September and October. Not representative of the entire market, and development dates have been inspected in prior research. November–December reserved untouched for independent evaluation.

120 x 5 historical quote references (+1,+5,+16,+31,+61 minutes); 580 valid (96.67%) and 20 missing. V4 original full validation checks IDs, exact as-of timestamp, age <=5 seconds, positive bid/ask and sizes, digest; new full quote hash 9d200f6a80afbd41350e4eec223135aa0ff6463fc56bbede6ecd6f483b395a96. All six compact extracts verified byte-for-byte locally. Full raw quotes and benchmark windows remain in temporary Render cache; Neon preserves exact compact bid/ask, context categories, manifest/digests and complete evaluation paths, not individual raw timestamps/sizes or raw benchmark sequences. No claim of actual fill, actual cost, market impact or independent provider corroboration.

## Market intelligence

Original broader 45-minute scanner context still unknown for 67/120 (47/80 outer), so before examining return results, added two benchmark ETFs SPY and QQQ: exact 15 completed one-minute bars from decision-minute floor-16 through floor-2. 62 bounded day-level requests. Both complete for all 120; median 14-minute return and median high/low range, volatile at >=0.4% range, otherwise rising >=0.1%, falling <=-0.1%, sideways. 86 sideways, 17 falling, 11 rising, 6 volatile. Benchmark raw hash 14d6b80743ad6ce56fba3d3ff084d426eea301364dc8a1fe2daf5bc4517f0fc1. Local per-stock regime uses lagged 14m return or >=0.8% range; no same-time scanner context leakage. Benchmark classification thresholds are exploratory frozen research choices, not demonstrated optimal. 100% coverage is not predictive accuracy.

Liquidity: +1 and +5 each 116/120 valid. Median spread 0.027828% and 0.023826%; 2 and 1 above 0.15%. Render median age 0.2625425s and 0.3135975s, median raw displayed bid/ask sizes 300/300 and 300/200 respectively. Displayed size is not guaranteed volume or fill. Existing July–October aggregate booked broker fee/turnover proxy 0.0031806551% round trip, not a per-order cost. In addition to observed spread (already crossed), residual stress assumptions 0.2 and 0.5 percentage points; fee-only diagnostic is not a realistic guaranteed all-in cost.

## Frozen models and evaluation

Fixed +1/+61, short +1/+31 with <=0.15% spread, delayed +5/+61 with <=0.15% spread and 0.3% price ceiling, existing V6 dynamic +5 with +16 checkpoint and +31/+61 exit. All use quote reference ask to bid. Missing chosen exit remains unresolved; never exclude based on future quote or substitute bar. No actual order. Candidate rank uses prior completed training paths only: shrunk pooled/stock/market/local-regime means (10 pseudo-observations, min 3 for subgroups); expected stressed return must be positive. Earlier half of training must have >=15 resolved and >=5 dates, no unresolved and positive stressed mean. Later training must have >=10 ranked resolved, >=5 dates, no unresolved and positive stressed mean. Select only a mode that qualifies both; then fit using only completed earlier folds, abstain if insufficient. July/August trains September; July–September trains October. No retune after evaluation. Fixed and dynamic are matched V6 diagnostics applied to the new disjoint sample; all policy comparisons have different admission sets.

| Sep–Oct policy | Admitted | Resolved | After spread | +0.2pp | +0.5pp |
|---|---:|---:|---:|---:|---:|
| Fixed | 76 | 74 | +0.07280% | -0.12720% | -0.42720% |
| Short | 75 | 72 | -0.00451% | -0.20451% | -0.50451% |
| Delayed | 69 | 67 | -0.05658% | -0.25658% | -0.55658% |
| Dynamic (V6 rules) | 69 | 68 | -0.06374% | -0.26374% | -0.56374% |
| Ranked | 0 | 0 | n/a | n/a | n/a |

All four early inner training policies negative under stress in both folds; none qualifies even before evaluation. Ranked correctly abstains. V6 earlier disjoint selected sample: fixed 59 resolved +0.00777% at +0.2pp, dynamic 40 resolved -0.11289%, ranked zero. New sample yields weaker timing results, not a causal head-to-head improvement comparison. Both September and October fixed and dynamic negative at +0.2pp.

Portfolio: arbitrary $1,000 five fixed $200 slots, no leverage, same-symbol overlap blocked, strictly earlier settlement. Realised P&L at +0.2pp/+0.5pp: fixed -$16.98/-$58.38 (two open unvalued), short -$29.57/-$70.37 (three open), delayed -$32.92/-$70.12 (two open), dynamic -$34.08/-$72.48 (one open), ranked $0/$0 (no trades). Fixed/dynamic/short/delayed total returns unavailable due to unvalued locked capital. Settlement-only drawdown is not true mark-to-market.

## Reproduction and persistence

Use `python -m backend.supreme.market_replay_v7 .research-private` with `broad_cohort.json`, V6 three compact files and six V7 compact files reconstructed from Neon evidence (exact strings, no newline). The replay revalidates source cohort and sample hash, compact digests, quote counts and classifications and evaluation chronology. Benchmark module can independently summarize full raw benchmark cache. Raw quote verification was done in Render, not independently rerun locally on full timestamps. 118 local SUPREME tests passed. Source files are offline-only and never imported into production. Neon isolated `supreme_research.supreme.research_results_v3`: `market_intelligence_development_v7`, `market_intelligence_evidence_v7`, five `market_intelligence_paths_v7_*` records, each with 80 paths. All promotion_eligible=false.

## Development gate

FAIL: zero ranked admissions, no distinct days or active folds, no positive base or stress result. Original >=50 admissions, >=15 trading days, two active folds, <=40% symbol concentration, zero unresolved paths and positive net base/stress gates unchanged. November–December remains sealed. Market context coverage blocker fixed; predictive edge remains absent. Do not relax thresholds or rerun until a new, predeclared causal hypothesis and appropriately broader development evidence exist; unresolved quote references and unknown actual fills/impact remain limitations. No live deployment decision.
