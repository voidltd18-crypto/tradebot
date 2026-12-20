# October 2026 execution timing diagnostic (exploratory)

Use the frozen October candidates in supreme.alpaca_checkpoint_evidence_v1.
No outcomes after October, no training or tuning on the reserved November and
December period. Results are stored in supreme.alpaca_timing_diagnostics_v1.
The Alpaca SIP data was separately fetched from the same provider, not an
independent provider. Bar opens are indicative trade prices, not executable
quotes or actual fills.

Run from repository root with a private JSON payload on stdin:

    python -m backend.supreme.timing < private-input.json

Key candidates is the list of evidence JSON objects. Key bars contains
symbol, bar_at (timezone-aware) and open, for offsets 1,5,15 minutes from the
decision minute floor and each entry plus 15,30,60 minutes. prior_bars
contains symbol, bar_at, close for the last completed bar at offset -1.
Do not commit raw data. All nine pairs use a retrospectively common,
regular-session, exact-bar matched cohort for the paired comparison.
Separate available-case counts expose omissions. This is exploratory, not a
portfolio replay, and the common-sample filter is not usable live.

The checkpoint decomposition compares the same re-fetched checkpoint close
against the recorded decision price, the next-minute entry, then the next
minute after the checkpoint. The prior-close bridge splits the entry effect
on the subset with a regular-session completed prior bar. This does not
establish quote age, stale data, or true order slippage.

Cost sensitivity: 0, 0.10, 0.20, 0.50 percentage points per simulated round
trip, not actual fees or a bid/ask estimate. No strategy promotion based on
this search. Before a final frozen holdout, obtain point-in-time quote and
signal source lineage, then evaluate a predeclared execution rule with
chronological portfolio constraints and realistic costs.
