# TradeBot SUPREME — Phase 1: evidence foundation

This is an incremental research extension of the original TradeBot. It is
not a replacement application, not a live strategy, and not a deployment.
Nothing imports the live monolith, starts workers, changes settings, or sends
broker orders. No production dataset or credentials belong in GitHub.

## Current reusable evidence

- The original SQLite store contains trade and closed-trade accounting,
  V2 setup decisions and forward outcomes, V179 blocked-decision audits,
  V4 market DNA, V5 replay, V6 brain observations, V9 rich market memory,
  V10 evidence lineage and trade replay points.
- V2 outcome records are estimated-cost research labels, not actual fills.
- A whole-history report does not prove independent performance.
- Treat tiny accounting fragments separately, retain original records,
  and distinguish manually placed trades from bot-owned trades.
- SIP and IEX outcomes are reported separately. Validate market-bar coverage,
  historical symbol/issuer identity, actual costs and ownership before using
  this dataset for predictive modelling.

## Safe operator workflow

1. Outside the trading session, an authorised operator can use the snapshot
   helper with a read-only source connection and a private destination.
   Do not run `cp` on an active WAL database. Do not expose the database or
   report via an unauthenticated endpoint. Ensure the destination has free
   disk space and private access; abort if the source is busy or the backup
   exceeds its budget. The helper refuses to overwrite an output. It has not
   been run against production; access to the Render persistent disk is needed.

   Example (paths are examples; use an existing private directory on the
   authorised host, and change source if production uses another path):

   ```sh
   python -m backend.supreme.snapshot /var/data/trades.db /private/supreme-snapshot.db
   ```

2. Securely transfer the closed backup to an isolated analysis environment,
   not to GitHub. Run the evidence auditor there:

   ```sh
   python -m backend.supreme.evidence /private/supreme-snapshot.db --horizon-hours 24
   ```

   It emits aggregate JSON to stdout with the SHA-256 fingerprint. Store that
   privately. The default checkpoint tolerance is deliberately strict:
   no before-due bars, no more than 15 minutes late, and 0.02 percentage-point
   return arithmetic tolerance. Report exclusions rather than silently
   repairing the live database. Use the same fixed horizon for comparisons.
   Separate crypto research from equity research. Half-hour deduplication
   reduces repeated scans but is not a guarantee of statistical independence.

3. Inspect inventory, data gaps, invalid reasons, checkpoint feed coverage,
   sub-cent trade fragments and point-in-time feature coverage. V9 coverage
   is diagnostic only until capture times and lineage prove availability
   at the moment of decision. Rejected gate outcome metrics are only
   released for the training partition.

4. The provisional split groups whole UTC dates in chronological 60/20/20
   proportions and removes observations whose target reaches the next split.
   Test outcomes are not reported. This history may already have informed
   legacy research; reserve fresh forward sessions for an independent final
   holdout. A nonempty split is only a structural check, not sufficient sample
   size, adequate market-regime coverage, or approval to deploy.

## Next engineering gates

- Independently reconcile broker fills, fees/FX, bot ownership, source feeds
  and observed-at timestamps. Evaluate a fixed, time-stamped market universe.
- Establish a replay baseline of the original bot under the same portfolio,
  execution, spread/slippage and cash assumptions as its challengers.
- Compare existing V6 brains on training data first; freeze the selection
  before validation. Model confidence calibration, rank candidates by
  after-cost expected risk-adjusted return, and compare with simple baselines.
- Integrate validated advisory evidence behind a read-only interface; no
  production changes or live broker calls during development.
- Reserve fresh sessions, stress test crash recovery, duplicate orders and
  protection of manual holdings. Explicit human approval is necessary before
  changing live trading behaviour. No automated strategy promotion.

## Tests

```sh
python -m unittest discover -s tests -p 'test_supreme_*.py' -v
```

Only synthetic fixture data is used. No external dependencies.

## Phase 4 — selective research extract (preferred for the 32.8 GB store)

The production audit on 20 Dec 2026 found 66,599 decisions and 266,396
outcomes (260,365 complete), covering 768 decision symbols. The 24-hour
outcomes had 64,650 named-source checkpoints within 15 minutes after due.
This is not the number of model-ready observations. All research costs
were fixed estimates (0.1 percentage point), not broker costs. Recent and
early 300-row rich-memory samples showed different indicator coverage.
Do not interpret null as zero.

Use a private directory (mode 0700), outside the production persistent disk.
Run only during an authorised maintenance window, with free disk space.
The extractor reads the source in a single read-only transaction with a
30-second default deadline, 500k row and 128 MiB output budgets. It aborts
without publishing a partial extract if a budget or required schema fails.
A reader may transiently affect writer/checkpoint performance: monitor the
service and do not retry in a loop. Optional rich fields are copied for
coverage diagnostics only, not used in model features.

```sh
python -m backend.supreme.extract /var/data/trades.db /private/research/raw.db
# In a separate research environment, after approved private transfer:
python -m backend.supreme.dataset /private/research/raw.db /private/research/clean24.db
```

The narrow extract intentionally covers research decisions, all four outcome
horizons (including incomplete outcomes) and rich memory only; it excludes
financial-account records, fills, replay points and other payloads. The
cleaner uses a single fixed horizon, verifies arithmetic and chronological
alignment, deduplicates symbol/time buckets, and purges crossing labels.
The output separates numeric model inputs, outcome targets and training-only
legacy decisions. The partitions are logical, not security boundaries:
the analyst must not access test targets until the candidate is frozen.
No production data or private extract is committed. A real snapshot/export
and separate reconciled broker fills/fees and continuous bar evidence remain
required before model comparison or live approval.

## Bounded batches and session-aware audit (research only)

The full live source extraction timed out at its 30-second cap. Use keyset
batches with a fixed rowid high-water per table, atomic local checkpoints,
and a 5-second per-call source budget. Resume only the same private output.
The output spans multiple read transactions, not a point-in-time snapshot.
The cleaner refuses it until mutable outcomes are independently reconciled.
Never run a tight retry loop on a live service.

```sh
python -m backend.supreme.batch_export /var/data/trades.db /private/research/batched.db --rows 2000 --seconds 5
```

Legacy `_v2_session_due_at` (production commit 1958935, lines 2975–3011)
uses one market hour or one/three/five trading sessions, not elapsed hours.
It carries a stale same-day close across an after-close rollover in the
one-hour branch. The observed 18 Dec 2026 21:00:01 UTC pilot checkpoint
for a one-hour label was 25 Dec 09:00 UTC; quarantine rather than rewrite.
Legacy calendar logic skips weekends but does not explicitly skip holidays.
Supply an independently verified complete session CSV (columns
`open_utc,close_utc`) to the offline dataset builder, e.g. `--calendar /private/sessions.csv`.
Without a calendar, output is provisional elapsed-only research. The
calendar checker fails closed if dates are unavailable or the intended
checkpoint lands outside a shortened session; it doesn't fabricate prices.
No live scheduler changes were made.
