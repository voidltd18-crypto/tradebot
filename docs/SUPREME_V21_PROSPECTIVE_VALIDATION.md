# SUPREME V21 — prospective ingestion and frozen forward pilot

Status: prepared and unit-tested on 21 December 2026. No January market
observations exist yet; no model performance or real fills are claimed.
V18 and V20 failed reused development gates. November–December stays
sealed. The old Render V2 readonly web service and V2 audit cron exist but
are suspended, on the old branch, with no persistent disks. Do not
resume, repurpose, upgrade, or deploy them. No new account or subscription.

## Frozen protocol
V19 manifest: 9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245
V21 evaluation spec: e5341ff7dcbd5acf933822e44e1243156621c7d9107fcc19592eadd6f4132d45

| Segment | Dates | Sessions | Planned stock references |
|---|---|---:|---:|
| Prospective development training | Jan 4–15, 2027 | 10 | 500 |
| Chronological forward pilot | Jan 19–29, 2027 | 9 | 450 |

Only seven V19 decision-time features; standardization on training labels
settled strictly before first test checkpoint, fixed ridge penalty 0.1,
fixed z-score clip ±5, 200 labeled training rows across >=8 training dates.
No test-fitting or changing thresholds after results. Deterministic
top-one symbol per slot, and fixed score >0.5 percentage point challenger.
Missing features abstain; unresolved labels stay unresolved even for a
selected decision. No selection by outcome completeness. Compare no-trade,
top-one and stress-threshold paths; no implied actual realized P&L.
Ask-to-bid quote reference already includes quoted spread; additional
0/0.2/0.5 percentage points are **estimated** cost scenarios, not broker
fees. Quotes do not establish fill probability, liquidity or capacity.

Evaluation only after the last January session closes. Nine test dates
and 45 possible top-one slots cannot meet the 15-date/50-intended
independent gate regardless of returns: pilot cannot promote. Further
preregistered fresh sessions and a separate independent evaluation
would be required; November–December remains locked. No automatic
deployment, no live orders.

## Operations in a suitable existing isolated environment
Use existing authorized SIP market-data credentials via environment
variables, never paste them into GitHub or chat. Require a private,
durable archive on a machine that stays online with synchronized clock
and authorized access. The preflight checks file permissions and whether
credentials are present; it does NOT prove persistence, clock accuracy
or current SIP entitlement. Never run on production TradeBot's shell.
Example from the research branch (Linux):
```sh
mkdir -m 700 -p "$HOME/supreme-prospective"
python -m backend.supreme.prospective_runner_v21 --archive-folder "$HOME/supreme-prospective" --preflight
# On the actual January 4 session, start before 10:04:45 NY / 15:04:45 UK.
python -m backend.supreme.prospective_runner_v21 --archive-folder "$HOME/supreme-prospective" --day 2027-01-04
# Repeat on the actual frozen session dates. The supervisor resumes only
# to later unattempted slots after a recoverable stop, never repairs a slot.
python -m backend.supreme.prospective_validation_v21 --archive-folder "$HOME/supreme-prospective"
```
Do not start a runner now to wait weeks; schedule locally once a suitable
existing machine is confirmed. No Render schedule or task has been
installed. V19 still limits network requests to four per slot/20 per day.
V21 export uses a two-minute grace after each slot's exit target, never
generates future observations. Replay validates receipts, plan, features,
pre-entry persistence/commit and labels. Partial committed decisions are
retained even when exit data is missing. Snapshot counts all 95 slots and
950 planned stock references, including misses.

After the first capture, generate an explicit private SQL export:
```sh
python -m backend.supreme.prospective_validation_v21 --archive-folder "$HOME/supreme-prospective" --export-sql "$HOME/supreme-v21-$(date -u +%Y%m%dT%H%M%SZ).sql"
# Use the existing isolated supreme_research connection only:
# psql "$SUPREME_RESEARCH_DATABASE_URL" -X -v ON_ERROR_STOP=1 -f <export-path>
```
The export requires post-Jan-1 wall clock time and verifies the evidence
locally before generating SQL. It does not connect to Neon by itself.
The schema in prospective_v21_schema.sql is additive. One transaction
checks the isolated DB, exact SHA and JSON equality on re-import and
rejects collisions rather than overwrites. Archive rows and snapshots
are distinct; missing/pending slots recorded in snapshot without fabricated
market rows. Raw market data is private, not committed to GitHub. Hashes
demonstrate integrity/replay, not independent provider or clock attestation.
Only after Jan 29 at 21:00 UK (16:00 NY):
```sh
python -m backend.supreme.prospective_validation_v21 --archive-folder "$HOME/supreme-prospective" --evaluate
```
All synthetic fixtures are test-only; do not import them. Until a suitable
host is identified and the new sessions occur, capture and performance
evaluation remain blocked. The actual pilot is development research only.
