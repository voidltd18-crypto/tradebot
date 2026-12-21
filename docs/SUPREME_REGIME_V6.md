# SUPREME V6 — development research, NOT approved for live trading

## Scope and reproducibility

Only the frozen July–October 2026 cohort (1,925 records) and existing Render cached SIP bar/quote references were used. No November–December outcomes were accessed by V6; no new historical market requests, orders, or production configuration changes. Cases: 27 July/August inner training, 42 September evaluation, 24 October evaluation. October training uses completed September observations. Quote timings match V4. 452 of 465 endpoint references valid, 13 missing. All original references were verified against V4's coverage, positive noncrossed bid/ask and sizes, and five-second freshness rule on Render before export. The compact extract preserves exact bid/ask values, regime category and breadth count, not raw provider timestamps or sizes. No independent raw broker-fill verification for these simulated paths. Provider and live quote availability limitations remain.

Reproduce using `python -m backend.supreme.regime_replay_v6 <private-input-directory>` from repository root. Required input: `broad_cohort.json` (ordered original 1,925 records from existing Neon broad_spaced_rows_v3 records) and `v6_compact_inner.txt`, `v6_compact_sep.txt`, `v6_compact_oct.txt` written byte-for-byte from the compact JSON strings in Neon. Replay checks frozen cohort and outer ID hashes, each compact SHA256, fold membership and exact coverage. It does not independently recalculate raw bar features or raw quote age. Do not commit private inputs, account statements, or credentials. Tests: `python -m unittest discover -s tests -p 'test_supreme*.py' -q` (105 passing locally on the assembled research modules).

## Frozen research rules

- Regime proxy: median preceding 14-minute returns from at least five distinct other symbols observed strictly before decision time and no more than 15 minutes old. Rising >= +0.1%, falling <= -0.1%, sideways otherwise; unknown if insufficient coverage. This is scanner breadth, not an index regime or a fully representative market measure.
- Fixed diagnostic: +1 minute ask to +61 minute bid. Initial missing quotes skip; chosen exit missing locks capital.
- Dynamic: check +1 spread <=0.15%; consider +5 entry only at ask <= +1 ask * 1.003, spread <=0.15%. At +16 observe bid mark relative to entry; <= -0.25% or >= +0.70% triggers +31 exit reference, otherwise +61. Missing checkpoint defaults to scheduled +61, missing chosen exit stays unresolved. These are discrete reference quotes, not executable limit fills or stop guarantees.
- Cost-aware scoring: training-only dynamic paths, regime mean shrunk toward pooled mean with five pseudo observations. Global eligibility requires >=15 resolved paths, >=5 dates, zero unresolved, and gross mean >0.5%; regime requires >=5 resolved and positive expected return under 0.5pp stress. Unknown always abstains. Score is a regime-level conditional expectation, not an individual-symbol predictive model. Equal-time portfolio paths use deterministic ID order.
- Portfolio: arbitrary $1,000 starting capital, five $200 fixed initial slots, long only, no leverage or duplicate open symbol, strict prior settlement required. Residual assumed costs 0.2 and 0.5 percentage points after crossing observed bid/ask; not booked fees. Settlement-only equity drawdown is not actual mark-to-market drawdown.
- Development gate inherited from V4: >=50 admitted, >=15 dates, two active folds, max symbol share <=40%, no unresolved, positive mean at both residual-cost levels. No promotion without later independent validation. Rules were not retuned after seeing this replay.

## Chronological findings

| Policy (Sep–Oct) | Admitted | Resolved | Mean after spread | After +0.2pp | After +0.5pp |
|---|---:|---:|---:|---:|---:|
| Fixed diagnostic | 61 | 59 | +0.20777% | +0.00777% | -0.29223% |
| Dynamic | 40 | 40 | +0.08711% | -0.11289% | -0.41289% |
| Regime-ranked | 0 | 0 | n/a | n/a | n/a |

Dynamic September: 26 resolved, -0.04768% at +0.2pp; October: 14 resolved, -0.23401%. 13 price-ceiling, 8 initial-spread and 5 missing-initial skips; 16 loss checkpoints, 2 profit checkpoints and 22 time exits. No missing dynamic exit among the admitted set. Comparisons are descriptive, different admitted sets. Ranked policy abstains in both folds (training unresolved and later stress negative); zero trades is not proof of profitability.

Context unknown for 14/27 training and 46/66 evaluation cases. Initial spread medians among available quotes: July/August 0.05882%, September 0.07388%, October 0.12277%; 8 evaluation quotes exceed 0.15%. Liquidity diagnostics limited to spread/freshness and valid quoted sizes at extraction, no executable market-depth or impact model.

| Portfolio | Entered/settled | +0.2pp realized P&L | +0.5pp realized P&L |
|---|---:|---:|---:|
| Fixed | 57/56 | -$1.19 | -$34.79 |
| Dynamic | 40/40 | -$9.03 | -$33.03 |
| Ranked | 0/0 | $0 | $0 |

Fixed has $200 unvalued locked capital (no total return claim). Dynamic total -0.90% / -3.30%; settlement-equity drawdown 2.56% / 4.24%, not true intratrade drawdown. Actual live fills, fees and market-impact are not modeled.

## Persistence and decision

Neon database `supreme_research`, table `supreme.research_results_v3`:
- `regime_quote_development_v6`: fold metrics, training model, coverage, liquidity, portfolio and gate.
- `regime_quote_evidence_v6`: compact data and evidence hashes.
- `regime_quote_paths_v6_fixed`, `regime_quote_paths_v6_dynamic`, `regime_quote_paths_v6_ranked`: all 66 evaluation outcomes per policy, including skips and unresolved.

All promotion_eligible=false. Dynamic fails count and both cost gates; ranked fails counts, dates, folds and both cost gates. Neither qualifies for independent final holdout. Keep November–December sealed. Next research needs a broader point-in-time cross-sectional regime dataset, more complete executable quote references and size/impact evidence from July–October (or a separately predeclared new development interval), then a frozen strategy with net-positive development evidence. Avoid retuning this repeatedly inspected cohort or using the untouched interval for development. No production integration/deployment is authorized.
