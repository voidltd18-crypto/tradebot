# SUPREME V10 — Causal multivariate model development (not trading approval)

## Archive verified
After the original October-only constraint correctly rejected July prices, the separate July–September archive was created with exclusive October upper bound, and joined to the October archive in a development-only view. User import committed 249,999 records; Neon readback verified monthly counts 85,953 / 81,989 / 82,057 / 145,838 (total 395,837, 10 symbols, 86 trading dates). Both source manifests SIP, same provider. Earlier CSV SHA 79ac9618e2fb1403f74811bfc172b6e3ab37317be72306b3676260e5ecb32dbf, October SHA 53572cbd02c42029839dd0ea31db76fad90b3eedf2c4d980c34bba9ca221d9a6. No production modifications, orders or holdout access.

## Predeclared model and evidence
Model protocol committed e51f83c19675280d4b573554a4cbc3b558af7bb8 before V10 evidence extraction. Fixed 10:05–14:05 NY hourly grid, 4,400 symbol/time rows including two weekdays without bars; 4,225 valid feature rows. Evidence SHA256 56b9c22efcac9d747f480c6d00608e11c7ecc04020b7049aeb6b94d70f68a283. Exact source and timestamp SQL, 20 contiguous seven-day batches within months; later SQL was rewritten to use bounded lateral index lookups after timeouts, no feature or model changes. First successful batch originally used equivalent filtered join. Feature definitions: 14m and 5m recent returns, preceding 14m return, range and range position, log volume ratio and dollar volume, contemporaneous peer relative return, breadth and peer median return, two momentum interactions. Two exact 15-minute windows end at t-2 and t-17, >=8 complete peers. Stock basket is archive-only, not broad-market benchmark or point-in-time all-stock universe. No future prices in ranking. Reference entry t+1 and exit t+61; missing entry/exit not replaced. Bar prices, not actual executable quotes or fills.

Standardized ridge with fixed lambda 0.1*n, feature clipping ±5 standardized units and training target clipping ±10pp. Intercept unpenalized; no tuning against later months. July trains August (diagnostic/calibration); July–August trains September; July–September trains October. Only completed prior outcomes strictly before next month cutoff. Training n=1079/2098/3127. Top-one forced pick diagnostic, score >0.5pp stress diagnostic, gated only if prior month's stress diagnostic has >=15 entries, >=5 dates, <=40% stock concentration, zero missing/unresolved, positive stressed mean. Fixed controls top absolute momentum, V9 relative volume, all eligible. Costs 0.2/0.5pp total estimated round trip. No independent holdout: all development dates previously researched.

## Results
| September–October | Selected/resolved | Gross mean | Net 0.2pp | Net 0.5pp | Sim. $1k portfolio P&L 0.2pp/0.5pp |
|---|---:|---:|---:|---:|---:|
| Ridge top1 | 215/215 | -0.02916% | -0.22916% | -0.52916% | -$72.84 / -$186.24 |
| Ridge stress threshold | 1/1 | -4.05771% | -4.25771% | -4.55771% | -$8.52 / -$9.12 |
| Momentum control | 215/215 | -0.02190% | -0.22190% | -0.52190% | -$89.76 / -$207.36 |
| V9 | 27/27 | -0.15541% | -0.35541% | -0.65541% | -$19.19 / -$35.39 |
| All eligible | 2125/2121 | -0.00725% | -0.20725% | -0.50725% | -$222.56 / -$432.35 realized only |
| Gated | 0/0 | n/a | n/a | n/a | $0 / $0 |

Ridge top-one net 0.2pp by month Aug -0.20877%, Sep -0.06010%, Oct -0.39054%; ranking is not consistently profitable. Only one score>0.5pp in October, loss -4.25771% net base. Previous stress blocks admitted zero, so gated policy abstained; zero trades are not positive evidence. V9 exact selected counts and mean match earlier Render reproduction. Fixed $1k five $200 slots, no leverage, single symbol at once, strict earlier settlement, no mark-to-market drawdown; different selection counts/cash constraints mean P&L comparison is not causal. All-eligible diagnostic has missing references, no total return claim.

## Reproduction and gate
Run python -m backend.supreme.model_v10 .research-private/v10_evidence.json. Reconstruct rows from sql(a,b), concatenate day refs ordered by date and slot/symbol across seven-day month-bounded intervals. Raw archives durable; evidence digest, learned model coefficients, per-fold metrics, outer selected paths and portfolio saved to isolated Neon: model_development_v10, model_paths_v10_top1/stress/momentum/v9/gated. Separate momentum_earlier_import_verified_v9 records successful import without mutating historical pending record. 146 tests passed. All promotion_eligible=false.

Gate FAILED: insufficient admissions/dates, inactive folds, nonpositive cost-adjusted evidence, bar-only references. Do not retune thresholds against October or unlock Nov–Dec. Next meaningful research step: new hypothesis on pre-entry price path and downside/tail risk, or separate genuinely new development coverage and independent executable quote validation. No live deployment.
