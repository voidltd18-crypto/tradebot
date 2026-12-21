-- Research-only descriptive context, not verified execution slippage.
-- Isolated Neon: supreme_research. Exact frozen April-June archive digest.
-- Signed previous-close distance mixes price movement and execution effects.
-- Later bar opens are descriptive markouts, never actual exits/returns.
WITH fills AS (
 SELECT value->>2 AS symbol, value->>3 AS side, (value->>8)::timestamptz AS at,
 (value->>5)::numeric AS price, (value->>6)::numeric AS gross
 FROM supreme.broker_v18_evidence WHERE kind='fill'
), joined AS (
 SELECT f.*,p.close AS prev_close,b.open AS minute_open,b.low,b.high,
 e5.open AS ref5,e15.open AS ref15,e60.open AS ref60
 FROM fills f
 LEFT JOIN supreme.alpaca_bars_2026_apr_jun_v18 p ON p.sha256='23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164' AND p.symbol=f.symbol AND p.bar_at=date_trunc('minute',at)-interval '1 minute'
 LEFT JOIN supreme.alpaca_bars_2026_apr_jun_v18 b ON b.sha256='23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164' AND b.symbol=f.symbol AND b.bar_at=date_trunc('minute',at)
 LEFT JOIN supreme.alpaca_bars_2026_apr_jun_v18 e5 ON e5.sha256='23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164' AND e5.symbol=f.symbol AND e5.bar_at=date_trunc('minute',at)+interval '6 minutes'
 LEFT JOIN supreme.alpaca_bars_2026_apr_jun_v18 e15 ON e15.sha256='23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164' AND e15.symbol=f.symbol AND e15.bar_at=date_trunc('minute',at)+interval '16 minutes'
 LEFT JOIN supreme.alpaca_bars_2026_apr_jun_v18 e60 ON e60.sha256='23826bbf61a156a8f00fc93339d0795d57af46794eb68af7a9a4ad3155d99164' AND e60.symbol=f.symbol AND e60.bar_at=date_trunc('minute',at)+interval '61 minutes'
), refs AS (
 SELECT *, (CASE WHEN side='buy' THEN 1 ELSE -1 END)*10000*(price-prev_close)/NULLIF(prev_close,0) AS signed_prev_bps,
 (CASE WHEN side='buy' THEN 1 ELSE -1 END)*10000*(price-minute_open)/NULLIF(minute_open,0) AS signed_open_bps,
 (CASE WHEN side='buy' THEN 1 ELSE -1 END)*100*(ref5/price-1) AS direction5_pct,
 (CASE WHEN side='buy' THEN 1 ELSE -1 END)*100*(ref15/price-1) AS direction15_pct,
 (CASE WHEN side='buy' THEN 1 ELSE -1 END)*100*(ref60/price-1) AS direction60_pct
 FROM joined WHERE minute_open IS NOT NULL
)
SELECT side,count(*) AS exact_minute, count(DISTINCT symbol) AS symbols,
 count(*) FILTER(WHERE price BETWEEN low AND high) AS within_reported_range,
 count(*) FILTER(WHERE price<low OR price>high) AS outside_reported_range,
 count(signed_prev_bps) AS previous_close_refs,round(avg(signed_prev_bps),4)::text AS signed_previous_close_mean_bps,
 round(percentile_cont(0.5) WITHIN GROUP (ORDER BY signed_prev_bps)::numeric,4)::text AS signed_previous_close_median_bps,
 round(percentile_cont(.1) WITHIN GROUP(ORDER BY signed_prev_bps)::numeric,4)::text AS signed_previous_close_p10_bps,
 round(percentile_cont(.9) WITHIN GROUP(ORDER BY signed_prev_bps)::numeric,4)::text AS signed_previous_close_p90_bps,
 round(avg(signed_open_bps),4)::text AS signed_current_minute_open_mean_bps,
 count(direction5_pct) AS refs5,round(avg(direction5_pct),5)::text AS direction5_mean_pct,
 count(direction15_pct) AS refs15,round(avg(direction15_pct),5)::text AS direction15_mean_pct,
 count(direction60_pct) AS refs60,round(avg(direction60_pct),5)::text AS direction60_mean_pct
 FROM refs GROUP BY side ORDER BY side;
