# V20 — calibrated risk-normalized ranking correction

Research only, frozen before evaluation at ceca01a00ac7cfe6f971e599909780fcee2d1c17.
No production changes, orders, deployment, new data subscription, or
November–December holdout access. April–October are reused development
dates, not independent validation. This experiment may diagnose but cannot
establish an edge or promote a strategy.

## Mechanism
V18 ranker produced increasingly confident scores without demonstrated
positive conditional returns. May original top-1 concentration was 67% in
one stock (INTC); June top-1 score versus gross outcome correlation -0.2277.
The May one high-score signal returned -3.5813% gross; June nine high
signals averaged -1.0156%. Do not reverse the score or change thresholds
post-hoc on these findings.

One predeclared challenger uses the same ridge features/regularization,
but predicts returns in units of the already-observed 15-minute range
(floor 0.10 percentage points; target clipped to +/-10 range units by
the existing model). Rank on normalized score, translate it to implied
gross via that known range, require implied gross >0.5pp inherited stress
cost. Caps two admitted opportunities per stock per date, with no
substitution. This cap is not a portfolio exposure limit; pooled
concentration independently checked. All calibration is prequential:
only earlier monthly model scores and resolved outcomes strictly before
the current monthly cutoff can be used. Require >=50 prior intended
high-score picks, >=15 resolved New York dates, zero unresolved entries or
exits, <=40% prior symbol share, and mean gross minus 1.96 date-cluster
standard errors strictly greater than 0.5pp. This is a conservative
descriptive bound, not a guarantee or independently calibrated
probability. Missing outcomes count against calibration. Current outcomes
are never used to rank or admit.

## Evidence and results
Exact V18/V10 raw-reference hashes
4ed43d80f32c1ea4e085da102a5385274e0cef7759ae056a67439880ab5a47dc
and 56b9c22efcac9d747f480c6d00608e11c7ecc04020b7049aeb6b94d70f68a283.
7,247 prepared stocks across April–October; six chronological test months
May–October, 635 hourly opportunities across 127 dates. Expanding training
uses only elapsed resolved outcomes. Baseline refit on the expanded
archive differs from original V10 alone. No test-period price used in
ranking features.

| Rule | Selected / resolved | Gross average | Net .2pp | Net .5pp |
|---|---:|---:|---:|---:|
| Original top1 | 635 / 634 | -.05123% | -.25123% | -.55123% |
| Normalized top1 | 635 / 634 | -.07040% | -.27040% | -.57040% |
| Original high score | 11 / 11 | -1.34944% | -1.54944% | -1.84944% |
| Normalized high score | 63 / 63 | -.18432% | -.38432% | -.68432% |
| Per-day cap | 63 / 63 | -.18432% | -.38432% | -.68432% |
| Calibrated | 0 / 0 | N/A | N/A | N/A |

High-score average loss narrowed, but the sample differs, so not a
matched causal improvement; count increased and portfolio proxy loss
also increased. Unrestricted normalized rank worsened average return and
overall symbol concentration (39.69% vs 33.07%); forecast/outcome
correlations also remained negative (-.1163 vs -.0943).
Two-per-day cap did not bind for these high-score paths. Pooled high
concentration still 57.14%; the prior cohort gate correctly blocked all
six folds. October calibration used 61 earlier high references, 49
dates, prior concentration 59.02%, prior mean -0.15951%, descriptive
lower gross -0.61279%, insufficient after costs.

Proxy portfolio high-score baseline at .2pp/.5pp -2.36865%/-2.96865%;
normalization high -3.62993%/-7.10993%. Both top1 paths have unresolved
open exposure so total return is unknown (not zero). Calibrated path
unchanged cash with no trades, not profitable. These are hypothetical
bar references, not executable quotes or broker returns.

## Decision
Ranking hypothesis did not fix profitability; do not promote. The
implemented calibration independently blocks unsupported or concentrated
scores, and rejects missed outcomes rather than assuming them zero.
Keep production unchanged and no November–December. No threshold search
on reused dates. The V19 prospective January capture remains the next
meaningful source of decision-time quote and availability evidence;
capture-only, no market subscription or production change. Further
development should be driven by new evidence, not relaxing safeguards.
Stored exactly in isolated Neon research_results_v3
calibrated_rank_development_v20 (promotion_eligible=false).
