# Training-only market feature challenger

The existing AI contains useful research evidence; zero scanner feature values
are a coverage diagnostic, not evidence of incorrect calculations. The legacy
export does not identify the underlying quote or bar event timestamps for
those derived inputs. Compare a small market-only challenger without changing
the original bot.

The frozen July 17–August 31 cohort has 147 first symbol-day candidates,
22 dates and nine stocks. Do not read September or later labels for this fit.
For each candidate, take raw SIP one-minute bars with starts at decision
minute floor minus 16 through minus 2 inclusive. The last bar's close time
precedes the decision floor by a full minute. Require at least ten observed
bars and exact close anchors at minus 2, minus 7 and minus 16. Missing
anchors or insufficient coverage are unavailable, never filled with zeros.
Range uses only observed bars; premarket bars may be included where the
window precedes the regular open. Historical revisions and realized bar
availability at decision time remain unverified.

Use four bounded market features and intercept; fixed ridge penalty
0.10*n excluding intercept; target clipped +/-10 percentage points for
fit only. Entry remains the strictly next minute open, exit 60 minutes
later. Fixed threshold +0.20% gross; cost stresses 0.10/0.20/0.50 percentage
points. Two expanding folds train on first ten and first sixteen dates,
respectively; predict on subsequent six dates in each fold. No tuning on
fold outcomes. Results are per-signal simulated opportunities, not portfolio
returns. No-trade is the zero-return baseline. Compare only common
feature-available records and report coverage separately.

Run with private JSON keys rows (the existing reconstructed training labels)
and summaries (decision ID -> [count, close at -2, close at -7, close at -16,
maximum high, minimum low]). Source raw bars and manifest must be preserved
privately; no private records or keys in GitHub.

    python -m backend.supreme.market_features < private-training.json

This is within-training exploratory research, not an independent validation
or approval for deployment. No orders, no production source changes.
