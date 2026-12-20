# SUPREME independent-validation stop report (20 December 2026)

Research only. Production main and Render live deployment remained at
1958935a8168cdab3a416bbfbd02814dcf0b7385. No broker order, service configuration,
or production database changes. Never deploy these research modules as a bot.

## Evidence
- Bounded mutable extracts: 399,594 core rows / 22 batches; 428,584 execution
  rows / 26 batches, including 399,971 replay points. Not a point-in-time snapshot.
- 1,873 FIFO closure records, recorded gross GBP P&L -264.99; 701 positive,
  879 negative, 293 zero. Hashed order IDs internal matches, not independently
  certified broker fills. No actual fee fields. Simulated crypto 22,250 rows;
  602 live-crypto records all pending_new, not confirmed filled trades.
- 268 matched closed buys following APPROVED decisions: recorded gross -GBP17.
  BOUGHT is retrospective, not used as a predictor.
- Historical rich memory is unsafe as as-of features: none of 36,651
  training-period records were captured at or before the observation.
- Chronological ridge training before 1 October; October validation,
  November and December reserved (not entirely blind because historical
  aggregate data was inspected previously). Future unseen data required.
- October mean hypothetical 24h net return after estimated 0.20 pp:
  original approval -1.6154%; ridge -1.1824%; all-first -0.6833%.
  Ridge selection originally included blocked decisions; portfolio audit
  excludes BLOCKED and separately restricts to APPROVED.
- No tuning after October validation; no reserved outcome evaluation in this stage.

## Provisional portfolio audit
Five equal fixed initial 200-unit slots; initial 1,000 units; no leverage,
no repeated open symbol, no future outcome-based entry selection. Equal
timestamp settlements cannot fund new entries. Missing or late labels lock
capital. Full fixed slot needed; no downsizing. Scanner prices and sourced
checkpoint returns are proxies, not real fills. REJECTED diagnostic signals
are not verified tradable; no independent stock eligibility, quote or
calendar evidence. 0.10/0.20/0.50 percentage-point round-trip costs are
estimates, not actual fees. Intra-hold equity and true drawdown unknown.
Results at 0.20 pp:

|Rule|Chosen|Entered|Settled|Unvalued|Realized P&L units|
|---|---:|---:|---:|---:|---:|
|Original approval|211|63|59|4|-162.41|
|Ridge nonblocked|402|47|43|4|-114.44|
|Ridge approved only|30|22|20|2|-90.94|

Do not compare these as complete portfolio returns: unvalued positions
and different exposure prevent that. Every cost scenario has negative
realized P&L. Data completeness/tradability gate fails.

## Exit audit
70 closed replay sessions with usable, symbol-matched, in-window market-open
quotes after dropping conflicting same-timestamp prices. First gross +2.2%
observed trigger for a hypothetical +2% less estimated 0.20 pp cost; 11
triggered, 9 had a strictly later quote within 60 seconds. That selected
nine-session subset averaged +2.9460% hypothetical net versus +1.4783%
at recorded exits using the same assumed cost. Small selected subset,
not independent liquidity/market data, not a causal comparison, not a
whole-portfolio improvement. No extrapolation to other sessions.

## Run audit again
Query only the isolated Neon supreme_research database. SQL below is bounded
to October for entry model evaluation; exit audit is descriptive over
historical replay records. Use a transaction with statement_timeout=30s
and enable_nestloop=off.

Entry export (JSON rows from query, private, never commit):
```sql
with scored as materialized (select f.*, (select sum(f.x[i]*p.coefficients[i]) from generate_subscripts(f.x,1) i) score from supreme.entry_features_v2 f cross join supreme.entry_ridge_policy_v2 p where p.model_id='entry_ridge_v2' and f.decision_at >= '2026-10-01 UTC' and f.decision_at < '2026-11-01 UTC' and f.original_decision in ('APPROVED','REJECTED')), candidates as (select 'approval' rule,* from scored where original_decision='APPROVED' union all select 'ridge_nonblocked' rule,* from scored where score>0.2 union all select 'ridge_approved' rule,* from scored where score>0.2 and original_decision='APPROVED'), chosen as materialized (select distinct on (rule,symbol,(decision_at at time zone 'UTC')::date) rule,decision_id,decision_at,symbol from candidates order by rule,symbol,(decision_at at time zone 'UTC')::date,decision_at,decision_id), labels as materialized (select decision_id,gross_return_pct,outcome_bar_at from supreme.validation_24h_v1 where split='VALIDATION' and label_known_by_split_end) select c.*,l.gross_return_pct,l.outcome_bar_at from chosen c left join labels l using(decision_id) order by rule,decision_at,decision_id;
```
Python: `python -m backend.supreme.portfolio < candidates.json`.
Exit estimate:
```sql
with s as materialized (select values_json->>0 id, values_json->>1 symbol,(values_json->>2)::numeric entry, (values_json->>4)::timestamptz started,(values_json->>5)::timestamptz ended,(values_json->>6)::numeric exit from supreme.execution_records where source_table='trade_replay_sessions' and values_json->>8='CLOSED' and (values_json->>2)::numeric>0 and (values_json->>6)::numeric>0), q as materialized (select s.*, (r.values_json->>3)::timestamptz t,min((r.values_json->>4)::numeric) price from supreme.execution_records r join s on r.values_json->>1=s.id and r.values_json->>2=s.symbol where r.source_table='trade_replay_points' and r.values_json->>16='1' and (r.values_json->>4)::numeric>0 and (r.values_json->>3)::timestamptz between s.started and s.ended group by s.id,s.symbol,s.entry,s.started,s.ended,s.exit,(r.values_json->>3)::timestamptz having count(distinct r.values_json->>4)=1), points as (select *,lead(t) over w next_t,lead(price) over w next_price from q window w as (partition by id order by t)), triggers as (select distinct on(id) * from points where price/entry>=1.022 order by id,t) select (select count(distinct id) from q) sessions_with_points,count(*) triggered,count(*) filter(where next_t>t and next_t<=t+interval '60 seconds') next_quote_60s,round(avg(100*(next_price/entry-1)-0.2) filter(where next_t>t and next_t<=t+interval '60 seconds'),4) hypothetical_net_pct,round(avg(100*(exit/entry-1)-0.2) filter(where next_t>t and next_t<=t+interval '60 seconds'),4) recorded_exit_net_estimate_pct from triggers;
```
Aggregate results are preserved in supreme.research_results_v3,
run_id october_checkpoint_portfolio_exit_v1.

## Remaining evidence required
1. Independent quote history for decisions and exits, from a different
   source or independently controlled export, including UTC timestamp, bid,
   ask, symbol; bars, exchange calendar, symbol mapping and corporate actions
   for full return reconciliation. Confirm coverage and licensing first.
2. Broker fill/order activity with stable hashed order identifiers,
   timestamp, quantity, price, currency, fee item IDs and actual billed fees
   (explicit zeros), including FX/adjustments where applicable. Do not share
   credentials. Reconcile partial fills and order ownership separately.
3. Reconstruct actual historical as-of features and label availability.
   Preserve missingness, embargo label overlap. Only then train renewed
   candidate and lock parameters; compare to baseline on fresh holdout.
4. Require positive out-of-sample results after realistic execution costs,
   sufficient independent time periods and risk/portfolio evidence, with
   uncertainty and adverse scenarios, before any isolated shadow/live decision.
   No production change without explicit decision. No promised profitability.
