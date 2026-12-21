# SUPREME V9 — fixed-clock relative momentum and volume (development only)

## Predeclared protocol

Frozen source commit a54bfe757d1c7f90af67ea6210c27cd864f6a314 before querying October outcomes. Five decisions per weekday at 10:05–14:05 New York time; ten archive stocks, not a point-in-time market-wide universe. No dependence on old scanner accept/reject decisions. Require exact 15 completed minutes (t-16 through t-2) and prior equal window (t-31 through t-17); minimum eight complete stocks. Primary: positive breadth >=50%, momentum >=0.2%, outperformance of median other-stock momentum >=0.15pp, volume ratio >=1.5 and mean minute dollar volume >=$100k. Select largest relative momentum, alphabetic ties. Fixed controls pick highest momentum or all valid stocks (per-reference mean, not equal-weight portfolio return). No training, parameter selection or future reference in admission; exact t+1 and t+61 bar opens for entry/exit, missing entry recorded, missing exit locks capital. Bar opens not executable quotes. Cost assumptions 0.2/0.5pp total round trip; not broker-confirmed. These thresholds and universe are research choices rather than proven optimal.

## October results

Found 1,100 stock-time references, 110 clock slots, 1,092 complete features; 22 weekdays. Original archive SHA 53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6. Evidence SHA a102c4bdb654a24233b82d8ce8fe35f715234cfb22514d1d28ac2f60f22d2148. First 6 days initial diagnostic; remaining 16 days (Oct 9–30) forward development, not independent holdout. Selected/resolved same.

| Rule | Forward resolved | Gross mean | 0.2pp net | 0.5pp net | Simulated $1k P&L 0.2pp / 0.5pp |
|---|---:|---:|---:|---:|---:|
| Relative volume | 7 | +0.11413% | -0.08587% | -0.38587% | -$1.20 / -$5.40 |
| Momentum only | 80 | -0.10134% | -0.30134% | -0.60134% | -$49.81 / -$94.21 |
| Equal universe | 793 | -0.03878% | -0.23878% | -0.53878% | -$88.86 / -$204.66 |

Portfolio: $1,000 fixed five $200 slots, no leverage, no simultaneous same-symbol holdings, strictly earlier settlement. Controls have different selection counts; alphabetical tie ordering when simultaneous; not matched causal comparison. All paths settled. Primary only 7 days, 42.86% maximum symbol concentration, one winning trade at 0.2pp. Development gate FAILED: not enough trades/days, concentration, negative base/stress and bar-only reference. No holdout, actual fills or actual fees.

## Earlier archive collection — breakthrough and remaining import

Existing Render shell, bounded one read-only daily SIP historical request per weekday, no retries/fallback, private /tmp, low process priority, 240 second timeout, no change to live logic or deployment. 66 weekday requests July 1–Sept 30, 64 dates with bars, 249,999 validated regular-session minute bars. Daily raw SHA verification and duplicate/chronology/OHLCV checks performed on Render. Two weekday dates no bars; no inference of guaranteed fill or independent provider. Raw manifest SHA 64b562f61d8049564a7400bf91ae3a171b5a54cfdf5d1ec9fc4a195e6d00afc8. CSV SHA 79ac9618e2fb1403f74811bfc172b6e3ab37317be72306b3676260e5ecb32dbf. Same V9 thresholds replayed verbatim in standalone Render replay script; raw manifest verified locally on Render, not yet reproduced against Neon. Earlier dates are developmental, not independent validation.

| Month | Bars | Complete features | Primary resolved | Gross | 0.2pp net | 0.5pp net |
|---|---:|---:|---:|---:|---:|---:|
| July | 85,953 | 1,079 | 17 | +0.21353% | +0.01353% | -0.28647% |
| August | 81,989 | 1,021 | 15 | +0.09455% | -0.10545% | -0.40545% |
| September | 82,057 | 1,033 | 15 | -0.29213% | -0.49213% | -0.79213% |
| October (all 22 days) | 145,838 archived | 1,092 | 12 | +0.01549% | -0.18451% | -0.48451% |

No threshold changes. Negative stress each month. Earlier aggregate recorded in Neon, raw import still pending credential entry, not a completed database import. On Render instance 765ht, private directory `/tmp/supreme-v9-history-47MIlS` contains fetch.py, replay.py, replay.json, manifest.json, daily gzip files, verified bars.csv, prepare_import.py, import.sql and import.sh. Run `bash /tmp/supreme-v9-history-47MIlS/import.sh` on that Render shell, enter existing Neon database password directly at its prompt (never in chat). Guard requires current_database()=supreme_research and existing V9 run record. Single transaction, only isolated research tables, no permanent deletion; verifies exact 249,999 rows before commit. Same connection host as earlier successful import. No credential stored in the script. Temp cache is ephemeral; persist soon.

## Persistence and next step

137 local SUPREME tests passed. October reproducible via `python -m backend.supreme.momentum_v9 .research-private/v9_evidence.json`, reconstruct array by concatenating metrics.rows in order from 22 Neon records momentum_evidence_v9_00 through 21. Summary and primary paths momentum_development_v9; earlier observed monthly summary momentum_earlier_v9 (pending raw import). All promotion_eligible=false. After raw import verify counts and rederive exact monthly features in Neon. Use substantially broader development data for purged chronological models and explicit execution-quality tests; preserve November–December unopened. No new accounts or live orders.
