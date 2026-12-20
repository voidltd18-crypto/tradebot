# Fixed pre-October research cohort

Frozen candidate IDs and legacy feature inputs are stored in isolated Neon
research_results_v3 under preoct_training_cohort_v1. Selection is the first
APPROVED or REJECTED signal per symbol and UTC day within the ten previously
selected stocks, before retrieving outcomes. July 17–Aug 31 is the training
partition; September is the chronological internal validation partition.
October was used for diagnostic exploration and is not fresh validation.
November and December are excluded from this analysis.

The target is the 60-minute gross change from the strictly next minute open,
regular-session only. The reference prices are independently retrieved from
the same Alpaca SIP provider, not an independent provider, not executable
quotes or actual fills. No label crosses its chronological boundary. Missing
prices are unvalued, never zero. The scanner feature capture timestamp itself
does not establish the underlying input event timestamps.

From repository root, in an authorized shell with existing Alpaca credentials:

    python -m backend.supreme.training_market < private-candidates.json > private-prices.json

Join the outputs privately into JSON with keys candidates and prices:

    python -m backend.supreme.training_labels < private-combined.json

Ridge uses the legacy fixed feature transforms, a fixed 0.05*n penalty
(excluding intercept), a clipped training target (±10 percentage points),
and fixed 0.2% gross score threshold. Cost stresses are 0.1%, 0.2%, and 0.5%
per round trip. No optimization on September metrics. A fixed-notional,
five-slot chronological simulation is diagnostic, not actual account
performance. A missing execution label locks the simulated position.
Do not commit private rows, raw quotes or credentials. These results cannot
authorize live deployment; feature provenance, executable entry/exit quotes,
broker costs and a genuinely new frozen holdout remain required.
