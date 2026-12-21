# SUPREME V18 — expanded development evidence

Scope: April 1–July 1 exclusive, 2026. November–December remains locked.
Production/live execution is out of scope. This branch is research only.

## Broker evidence
An uploaded confirmation ZIP yielded 924 unique executed equity fills from
620 orders, 127 dated/disclosed fee entries, and 55 distinct documents.
No duplicate execution IDs or cancellation pairs occurred in this window.
The isolated database stores sanitized rows in supreme.broker_v18_evidence
and verified aggregate metrics under broker_apr_jun_v18 in broker_audit_v1
and research_results_v3. The audit strips account names, numbers, free text
and raw identifiers; order and execution identifiers use the prior SHA-256
convention. The archive itself is not committed.

Every order matches an existing historical trades record by hashed ID,
symbol and side; each order's aggregate quantity agrees exactly and each
quantity-times-price notional agrees within USD 0.01. The imported sell
amount field is not a reliable sell notional, so reconstruct notional
instead. All matches are labelled alpaca_full_backfill, not evidence of
manual or bot ownership. The closed_trades FIFO matcher has 493 rows with
a matching sell order, 487 with both buy and sell matching this window.
Conditional zero-opening FIFO is not verified realized P&L: opening
inventory is unknown and some sell quantity is unmatched. Fee entries
are reported separately; no fee attribution to lots or invented slippage.
Individual cash totals and hashed rows are stored only in isolated Neon.

Evidence formats: fill array [execution_sha256, order_sha256, symbol,
side, abs_quantity, price, abs_gross, trade_date, executed_at, corrected];
fee array [date, category, gross_usd, date_basis]. No raw personal data.

## Frozen market evaluation
Collector: scripts/supreme_history_v18.py. Read-only Alpaca historical
SIP raw 1-minute regular-session bars, same 10-stock retrospective
basket as V10 plus SPY and QQQ. No trade/order/account endpoints.
Bounded daily pagination, content hashes, isolated transactional import,
month coverage checks. Uses existing Render market-data credentials;
does not create a service or subscription. No market bars have been
obtained in this research environment; credentials are unavailable here.

Freeze: backend/supreme/model_v18.py. One April-trained model evaluates
May; April+May train June. Same V10 ridge, 12 causal features, same
hourly 10:05–14:05 NY decisions, completed 15-minute windows through
t-2, next-minute open entry and t+61 open exit (hypothetical bar
references). Baseline comparisons and fixed 0.2% / 0.5% estimated
round-trip cost stress; a predeclared benchmark challenger selects
stress admissions with both SPY and QQQ 14-minute momentum positive.
No future benchmark outcomes enter ranking. No threshold search.
Portfolio simulation uses existing V10 mechanics; no executable price
claim. May prior gate governs June admissions; both stress folds must
qualify. Quotes, liquidity, point-in-time universe selection and
independent final holdout remain limitations. Promotion stays false.

After import, validate manifest and date/symbol coverage, query one
month at a time with model_v18.sql, concatenate ordered daily refs,
run evaluate and persist results before considering any further stage.
Do not use Nov–Dec to tune or choose the challenger.
