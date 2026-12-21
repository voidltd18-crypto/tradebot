# SUPREME quote timing development V4 — results

Research only. Production unchanged; no order calls or live fills. November/December model outcomes remain reserved for independent validation.

## Evidence

Frozen cohort SHA-256: `daa89a8039d127efd5d3524d6cd9a9acf063ac5b317eefa61eda985cbfcf53b8`.
Quote evidence SHA-256: `8d50bfcfa2675fcd0669a48e50f7b5d4e0c303c90530387e7c9374830693b3ac`.
Remote result SHA-256: `098b5be6a3831609a731b459a7302bd733724627885e2658245dcf7ee89d7647`.
465 quote references requested, 452 valid, 13 missing. 93 selected across training and development. September/October development: 66 selected, 59 resolved, 7 unresolved, 27 distinct selected dates. Per-opportunity returns and metrics are saved in Neon isolated supreme_research, supreme.research_results_v3, run quote_timing_development_v4; raw endpoint quotes remain temporary in Render. Returns were reconstructed locally by matching all 66 decision IDs and checking the mean against the remote run. Raw bid/ask rows were not independently copied.

## Outcome

Both folds retained 1_61 (entry at +1-minute ask, exit at +61-minute bid relative to decision-minute floor). September chose it from earlier training; October defaulted to it because no rule passed stressed training. Six timing rules tested. No timing improvement. Paired difference vs identical baseline is zero. On the 59 resolved paired observations, previous bar gross average +0.2929385%, quote-reference gross +0.2077688%, difference -0.0851697 percentage points.

|Additional residual cost|Mean net return on resolved opportunities|Wins|
|---|---:|---:|
|0%|+0.2077688%|27|
|0.1%|+0.1077688%|25|
|0.2%|+0.0077688%|25|
|0.5%|-0.2922312%|20|

Bid/ask crossing is already included; residual assumptions are not actual booked fees. July–October explicit stock fees $9.15 on $575,353.17 turnover, 1,338 fills; roundtrip aggregate proxy 0.0031806551%, excluding spread and slippage.

Fixed $1,000 capital / 5 slots: at 0.2% residual, 55 simulated entries, 54 settled, 11 skipped, +$0.92 realized proxy P&L and $200 locked in one unvalued position. At 0.5% residual, 54 entries, 53 settled, 12 skipped, -$30.14 realized proxy P&L and $200 unvalued. Total portfolio return and drawdown unknown. No actual fills.

## Gate

FAIL: unresolved quote pairs, negative stressed mean. No promotion, deployment, or live change. Retain the original candidate rule as a research baseline only. Next: address missing quote coverage without using future quotes, investigate pre-decision spread/liquidity sensitivity and stronger point-in-time ranking using July–October only. Freeze before truly independent validation. Do not keep tuning the final holdout.

91 isolated software unit tests passed. Main at verification: 1958935a8168cdab3a416bbfbd02814dcf0b7385.
