# SUPREME V8 — Longer holding period research (development only)

## Scope and evidence

The separate Neon `supreme_research` contains 145,838 imported historical SIP minute bars for 10 stocks, 1–30 October 2026, source import SHA256 `53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6`. No July–September raw full-session bars in that table. A separate 24-hour recorded-outcome coverage query did not complete; those labels were not used. No requests to market-data providers or live accounts, no November–December outcomes, orders or production modifications.

Frozen 1,925-opportunity original development cohort; sample takes earliest session-eligible candidate per symbol/date, restricted to the 10 archive symbols, without outcomes. 134 candidates across 20 dates, digest `6117522f3236c89ce6bd2ae80a64e41c6d36216929a83062f9b7401a846d2c5f`. Exact indexed join on source SHA, symbol and timestamp; past floor-16 and floor-2 closes, entry floor+1 open, four scheduled exit opens, restricted to October. Evidence SHA256 `802940963f17855b7a3fbea9338d5356b42ef6759964fe8d68e438f00bbd60f0`. Source import manifest was verified, but full raw file not rehashed during V8. Exact reference prices are persisted in Neon; these are bar opens, not executable bid/ask or broker fills. NY regular weekday calendar assumption; next session skips weekends and no target outside October is allowed.

## Hypothesis and chronology

Predeclared longer-hold modes: 60 minutes (baseline), 120 minutes, 15:59 New York session-end bar open, next regular session 09:45 open. For longer modes test prior 14-minute momentum >=+0.2% or reversal <=-0.2% using only completed prior bars. Require 15 resolved, 5 dates, zero unresolved, <=40% symbol concentration and strictly positive estimated 0.5pp cost-stressed mean in training before selecting a rule. Deterministic highest stressed training mean only. First train 1–8 October, evaluate 9–21; train earlier dates through 21, evaluate 22–30. Outcomes at/after next fold start excluded from training; evaluation positions may settle in next fold, but never enter its training until settled strictly earlier. Missing selected exit unresolved, missing observable entry skipped. Scheduled impossibility known in advance (e.g. after session close, next target November) is skipped. Costs 0.2/0.5 percentage points total assumed round trip; unlike V7 quote-crossing replay this includes spread since opens are bar references, not actual prices paid.

## Results

101 evaluation candidates across 15 dates, 47 and 54 in the two folds. All admitted diagnostic outcomes resolved. No ranked rule qualifies: initial next-open reversal had +0.1971% stressed mean but only 13 resolved across four dates; in later training its stressed mean was -0.8977%. Do not change thresholds after inspecting results.

| Diagnostic | Resolved | Gross bar mean | Net mean 0.2pp | Net mean 0.5pp |
|---|---:|---:|---:|---:|
| 60 minutes | 101 | +0.17205% | -0.02795% | -0.32795% |
| 120 minutes | 92 | +0.10659% | -0.09341% | -0.39341% |
| Session end | 101 | -0.05444% | -0.25444% | -0.55444% |
| Next open | 93 | -0.31453% | -0.51453% | -0.81453% |
| Ranked | 0 | n/a | n/a | n/a |

Matched same-entry comparisons with 60-minute reference: 120min -0.03583pp (92), session end -0.22650pp (101), next open -0.50833pp (93). These are descriptive conditional means, not proof of a causal or statistically significant effect. Previously examined development dates, not an independent holdout. Simulated $1,000 five-slot long-only fixed $200 allocation, same-symbol overlap blocked, no leverage: base/stress realised P&L 60min -$21.84/-$66.24, 120min -$32.95/-$70.75, session end -$38.27/-$74.27, next open -$107.21/-$140.81. No actual fills or fees; no true mark-to-market drawdown available. No trades ranked, not evidence of profit.

## Decision and persistence

127 SUPREME tests passed locally. Run `python -m backend.supreme.horizon_v8 .research-private` with frozen broad cohort and `v8_evidence.json` reconstructed from Neon `horizon_evidence_v8`. Seven Neon records in `supreme.research_results_v3`: `horizon_development_v8`, `horizon_evidence_v8`, five `horizon_paths_v8_*` records with all 101 evaluation decisions per rule. Each promotion_eligible=false.

Gate fails: no ranked admissions, no dates or active folds, no positive cost-adjusted outcome; bar-only evidence cannot unlock executable quote gate. November–December remains sealed. Next research should obtain broader earlier full-session bar coverage and predeclare a materially different signal or new development window before training; do not keep optimizing the same October returns. No live changes authorized.
