# V18 — verified April–June frozen evaluation

Research only. No production changes, no orders, no November–December
holdout access. The protocol and code were committed before evaluation
(commit 55e741278f8edf7148e6287b6d5764bc8c1f6e6d).

## Evidence and chronology

Neon supreme_research, table supreme.alpaca_bars_2026_apr_jun_v18:
289,871 rows, 12 symbols, 62 regular market sessions (21 April, 20 May,
21 June), 65 weekday checkpoints including three holidays. Coverage
289,871/290,160 expected symbol-minutes under the archived weekday
sessions; missing bars not imputed. All bars within Apr 1–Jul 1 exclusive.
Archive SHA-256:
23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164.

Frozen query yields 3,900 weekday grid rows including benchmarks and
holidays; 3,022 prepared stock observations across all three months,
2,020 eligible test observations (976 May, 1,044 June). Data reference
digest: 4ed43d80f32c1ea4e085da102a5385274e0cef7759ae056a67439880ab5a47dc.
Train April outcomes strictly before May 1: 1,000 resolved references.
Train April+May outcomes strictly before June 1: 1,976 resolved
references. Benchmark feature completeness on all eligible test
observations. No actual fills are used as hypothetical return labels.

## Frozen development results

Average hypothetical 60-minute return per selected/resolved observation.
Costs are assumed round-trip percentage points, not actual broker costs.
Both months are chronological development folds, NOT final independent
validation. Retrospectively chosen stock universe remains a limitation.

| Path | Selected | Gross mean | Net at .2pp | Net at .5pp |
|---|---:|---:|---:|---:|
| Ridge top-1 | 205 | +.04460% | -.15540% | -.45540% |
| Ridge stress | 10 | -1.27212% | -1.47212% | -1.77212% |
| Momentum top-1 | 205 | -.08028% | -.28028% | -.58028% |
| V9 fixed breakout | 31 | +.05855% | -.14145% | -.44145% |
| All eligible references | 2,020 | -.00085% | -.20085% | -.50085% |
| Benchmark-confirmed stress | 9 | -.89433% | -1.09433% | -1.39433% |
| Prior-gated path | 0 | N/A | N/A | N/A |

Top-1 May 100 observations +.29892% gross (+.09892% at .2pp,
-.20108% at .5pp); June 105 observations -.19762% gross
(-.39762% at .2pp, -.69762% at .5pp). May high-score stress chose one
losing observation; June nine also negative on average. Neither
qualified. May model top-1 concentration 67% in one symbol. May gate
failed, therefore June gated path remained empty. Zero admissions are
not profitability. All selected test labels resolved.

Bounded offline portfolio proxy (starting 1,000 USD, five fixed 200 USD
slots, no leverage, no same-timestamp exit reuse): top-1 took 160 of 205
opportunities and returned -3.21779% at .2pp and -12.81779% at .5pp.
V9 proxy -0.87698% and -2.73698%; stress -1.90412% and -2.44412%;
benchmark stress -0.92967% and -1.40967%. All are hypothetical,
not evidence of actual trading P&L or drawdown. Cash remains unchanged
on the inactive gated path.

## Broker fill context (post-hoc diagnostic only)

191/924 actual fills, 139 distinct orders and eight symbols overlap
the archived regular-session market basket. 188 prices fall within the
reported same-minute high/low; three are marginally outside (maximum
USD .003). Previous-minute close reference is available for 168 fills,
with 23 opening-minute sells correctly unresolved. This check does
not prove price execution quality or attribute ownership. Actual fills
are selected/clustered, not independent, and the previous bar close is
not the order decision quote. Future 6/16/61-minute bar-open references
from the floored fill minute are descriptive markouts, not realized
P&L. Full private aggregates saved to Neon broker_bar_context_v18.
No quote-based spread or broker decision-time slippage is verified.
Do not recalibrate actual cost from the markouts or replace the inherited
stress costs retrospectively. Raw account data and fill IDs not committed.

## Gate

FAIL / NO PROMOTION. Five recorded blockers: bar-reference-not-executable,
retrospective universe selection, stress-fold failure, gated-path failure,
insufficient independent admissions. Exact result read back in Neon
research_results_v3 run model_apr_jun_frozen_v18.
V10 July–October and V16/V17 quote research also failed their gates;
the wider date span does not establish an edge. Do not search for
post-hoc thresholds or open final holdout. Next meaningful evidence is
a frozen causal prospective decision-to-quote stream on genuinely new
dates and per-decision provenance, using the existing V17 contract.
Historical broker confirmations alone cannot reconstruct scanner decisions.
