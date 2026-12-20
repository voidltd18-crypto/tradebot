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
