# V15 legacy AI feature lineage audit — diagnostic, not a new model

V14 quote result failed; no promotion. Do not repeatedly optimize rules on the same July–October observations. Read-only source investigation on isolated Neon found a previously missed precision issue: scanner candidate timestamps were serialized to milliseconds, while the source v2_setup_decisions timestamps retain microseconds. The initial exact timestamp join on V14 matches only 1/180; ID alone matches 180 but is not a sufficient identity check. Comparing exact date_trunc('milliseconds',source_ts) to candidate timestamp, together with exact decision ID, symbol and approval/rejection state, recovers 180/180 uniquely. No nearest-timestamp tolerance, no matching by symbol alone. Delta 0–997 microseconds, same minute and reference quote targets unchanged.

## Broader cohort
Frozen broad 1,925 candidate SHA 4c96dd43c76b68a6e405163368ce193b4f7f821a83495ca37d3e951313bf8209. Full 19-field decision manifest and 40-field rich memory manifest used; pilot rows excluded by shape. Identical source JSON copies are counted as one semantic record; different records would be ambiguous. Development only.

| Month | Cohort | Unique scanner match | Exact untruncated timestamp | Unique rich memory match | Rich memory captured <= decision | Positive historical sample count |
|---|---:|---:|---:|---:|---:|---:|
| July | 351 | 351 | 0 | 210 | 0 | 62 |
| August | 416 | 416 | 0 | 197 | 0 | 54 |
| September | 662 | 662 | 0 | 0 | 0 | 79 |
| October | 496 | 496 | 2 | 0 | 0 | 46 |
| Total | 1925 | 1925 | 2 | 407 | 0 | 241 |

This explains why the V5 exact-timestamp join appeared to have only two usable matching records, assuming the same candidate serialization. Does not retroactively validate V5 or modify its historical result. V14 subset: 44 unique matching V9 rich-memory observations, all recorded after decision; 15 captured before next-minute entry, not necessarily causally available at decision. Capture lag range 0.072591–843790.069008 seconds, 12 have relative volume, VWAP distance and ATR fields. Do not use these as decision-time features. It is possible that upstream inputs were available earlier, but not proven by captured records. V2 original scanner scores are recorded with the decision, not automatically proof all underlying features or historical statistics were point-in-time or unaffected by later recomputation. Only 241/1925 have positive recorded historical sample count; remaining historical metrics not usable as trained history.

## Descriptive score check (new matched source features, reused V14 outcomes)
Frozen diagnostic code commit a12f70ad52a823a9c1b9fa9e8448e810c32b6a4a prior to retrieving feature values. 180 legacy rows SHA ebf2311077b18499175abf1e874a3a654e0ee0f332925a18ddc582dc0cbf6efd; V14 quote evidence SHA 5b2315392b190664dcb64da19dbfb25d0a31bcb70c8fcacf43e426bb4bebaa83. September–October, 120 candidates, 112 resolved quote pairs. Spearman rank correlation with 30-minute ask-to-bid return (ties average rank): confidence -0.00569, quality +0.02163, momentum +0.01573. Historical stats require positive historical sample count; only 29 available, 27 resolved, historical win rate +0.13916, profit factor +0.31160, expectancy -0.01530. Profit-factor correlation on July–August subset was -0.20369, so no stable basis to promote. This is descriptive, not independent, no significance claim or guarantee, and may not match the original strategy horizon. Confidence score is not established to be a calibrated probability. Hypothetical 30-minute outcome is not actual fill.

| Confidence band | Candidates | Resolved | Mean quote return | Mean residual 0.5pp net |
|---|---:|---:|---:|---:|
| [0,.5) | 38 | 35 | +0.03509% | -0.46491% |
| [.5,.7) | 29 | 28 | -0.10993% | -0.60993% |
| [.7,.9) | 37 | 34 | +0.13534% | -0.36466% |
| [.9,1] | 16 | 15 | -0.22393% | -0.72393% |

No threshold chosen from these diagnostics, no proposal to replace original production confidence. Avoid data mining the small subgroups. 184 local unit tests passed. Persisted isolated result legacy_lineage_audit_v15, promotion_eligible=false. No holdout opened, no orders. Actual fees/fills remain separate evidence.

## Reproduction and next gate
In isolated research only, export legacy rows in frozen V14 plan ordinal order from full 19-field v2_setup_decisions records. Join id (index 0), trunc milliseconds of timestamp (1), symbol (2), decision (3). Retrieve confidence/quality/momentum/pullback/spread (6–10) and historical samples/win rate/profit factor/expectancy (15–18). Validate source manifest and date range July–October. Python -m backend.supreme.legacy_audit_v15 quote_evidence.json legacy.json verifies identity, hashes and returns aggregate diagnostics. Broad count same join for all frozen 1,925, memory id/observed_at/symbol/decision indices 0/1/14/15 and captured_at 13. Count distinct source JSON to avoid duplicate identical snapshots; do not impute unknown. Exact identity enables new original-score investigations; rich feature availability and upstream timestamp lineage remain blockers. Need genuinely new point-in-time features/independent development evidence before another promotion attempt. Do not unlock Nov–Dec simply because a join is repaired. No production deployment decision.
