# SUPREME V11 — adverse-excursion research, not trading approval

## Frozen protocol
Commit 91d92bf96a9569ac8717c142001491440ade12c6 before path extraction. V10 frozen evidence SHA256 56b9c22efcac9d747f480c6d00608e11c7ecc04020b7049aeb6b94d70f68a283; V11 additional path digest 86c09f7c3bfa34b37a7e0e0cc40c6ca2b49c1ce121791bee9934c1064aef7ebe. Same 4,400 fixed clock grid, 4,225 pre-feature-eligible and 4,134 complete risk labels. Exact 30 completed minute bars from t-31 through t-2: range, distance from observed high and fraction of down candles added to 12 existing V10 causal features. Label minimum low across exact 60 minute bars t+1 through t+60 plus exit open t+61; entry open t+1. Event = >=1% adverse excursion from entry reference; no claim of stop execution, price path order within bar or broker fill. Missing path bars or missing entry/exit mean unknown, never selection exclusion. All data historical bar references from the two verified archive SHA manifests; 10 stocks only. No holdout access, live orders or production modification.

Fixed standardized logistic model (L2 .1, deterministic 150 steps, step .2, standardized feature clamp ±5). V10 return ridge unchanged. July→August, July–August→September, July–September→October; settled prior paths only. Risk veto rejects original top1 if predicted P(tail)>25%; forced risk-adjusted pick maximizes predicted gross return minus 1pp times predicted tail probability. Stress candidate requires risk-adjusted return score >0.5pp and predicted risk <=25%; actual gate requires preceding month stress sample support, positive 0.5pp net, no unknown tails and better Brier than training-prevalence benchmark plus AUC>0.5. All thresholds exploratory, frozen before these outcomes, not optimized. Repeated use of existing development months means not independent validation.

## Risk discrimination
| Month | Prior labeled n | Test risk labels | AUC | Brier | Training-prevalence Brier |
|---|---:|---:|---:|---:|---:|
| Aug | 1,055 | 990 | .84855 | .08706 | .10514 |
| Sep | 2,045 | 1,012 | .84605 | .08029 | .09656 |
| Oct | 3,057 | 1,077 | .82532 | .09122 | .10417 |

AUC is discrimination, not percentage correct or trading success. Brier smaller is better. Both improve on constant-rate baseline; estimates are conditional on complete outcomes and this universe. No confidence intervals or independence claim; same-stock, same-time and same-day correlations exist.

## September–October comparison
| Rule | Selected | Tail known | Tail events | Tail rate | Mean MAE | Net 0.2pp | Net 0.5pp |
|---|---:|---:|---:|---:|---:|---:|---:|
| V10 top1 | 215 | 211 | 54 | 25.59% | -0.71658% | -0.22916% | -0.52916% |
| Risk veto | 170 | 168 | 34 | 20.24% | -0.56093% | -0.18977% | -0.48977% |
| Risk-adjusted top1 | 215 | 215 | 18 | 8.37% | -0.37646% | -0.24973% | -0.54973% |
| Stress | 0 | 0 | 0 | n/a | n/a | n/a | n/a |
| Gated | 0 | 0 | 0 | n/a | n/a | n/a | n/a |

Exact same-clock paired complete-path subset 211: 54 vs 18 tail events (25.59% vs 8.53%, 66.67% relative reduction), 134 changed symbols, mean gross return difference -0.02059pp. Not matched same-stock; not a causal attribution, nor evidence of positive returns. Four original paths lack exact complete risk labels; no fills excluded. Risk-veto selection differs, descriptive only. Worst known MAE original -6.16776%, veto -2.36297%, adjusted -2.03922%; not portfolio max drawdown. Portfolio fixed $1k and five fixed $200 slots, no borrowing, no simultaneous same symbol, earlier settlement: realized base/stress P&L original -$72.84/-$186.24, veto -$57.71/-$151.31, adjusted -$97.43/-$213.83, stress/gated zero with no trades. Not actual fills, fees, market impact or portfolio mark-to-market.

## Reproduction and decision
153 local tests passed. Exact path evidence reconstructible with sql(a,b) in seven-day batches split by month using immutable two source archive hashes. Run python -m backend.supreme.downside_v11 .research-private/v10_evidence.json .research-private/v11_evidence.json. Six Neon records: downside_development_v11 plus downside_paths_v11_top1/risk_veto/risk_adjusted/stress/gated; model coefficients, metrics and selected path references and digest retained. All promotion_eligible=false. Gate failed: no stress or gated admissions, insufficient dates, inactive folds, nonpositive net evidence, bar-only references. Keep November–December sealed. Risk feature deserves further research as a risk component rather than standalone alpha. Do not retune the same development data to force a pass. Next: predeclare a path-dependent exit/payoff hypothesis and conservative quote execution replay on new development evidence where possible; evaluate joint expectancy, not only tail rate.
