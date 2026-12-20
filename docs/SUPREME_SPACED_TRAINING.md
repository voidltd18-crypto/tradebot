# Expanded training-only cohort (v1)

Frozen in isolated Neon supreme_research as training_spaced_cohort_v1.
463 decisions, 21 New York dates, nine observed stocks in prior ten-symbol
universe. First approved/rejected scanner decision in each fixed 15-minute
window starting 10:00, 11:30, 13:00 or 14:30 New York time. July 17–August 31
2026 only. Selection does not use outcomes; a minimum 75-minute separation
between same-symbol windows avoids overlapping 60-minute labels. Data from
September onward is not needed and must not be read. The old first-daily
sample had 53/147 unavailable features, concentrated in PPL, KO and CMG.
This expansion changes the sampling scheme, not the live scanner.

Use the ordered private JSON array saved under cohort, not a newly sampled
list. The module checks the frozen SHA256 and exact dates. In an authorized
research shell with existing Alpaca data access (no new keys or subscriptions):

    umask 077
    python -m backend.supreme.spaced_training fetch < cohort.json > evidence.json

Combine the cohort array and fetched evidence into a private JSON object
with keys rows and evidence, then:

    python -m backend.supreme.spaced_training evaluate < combined.json > results.json

Market data is same-provider SIP one-minute historical OHLCV, raw adjustment,
not executable quotes. Exact lagged feature anchors and 60-minute next-open
targets are re-derived from hashed raw bars. Missing prices are never imputed.
Fit and threshold unchanged from market-only challenger: ridge 0.10*n, fixed
+0.20% score threshold, 0.10/0.20/0.50 percentage-point cost stress. First
9 dates fit and next 6 evaluate; first 15 fit and last 6 evaluate. No
selection based on evaluation results, no holdout access. Report unresolved
selected labels separately; per-opportunity results are not portfolio or
actual trading returns. Store evidence and prediction rows privately; never
commit credentials, prices from private accounts, or broker identifiers.
