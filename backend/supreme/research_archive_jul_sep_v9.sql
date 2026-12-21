-- Additive research-only archive. Apply only to supreme_research.
-- Original October archive constraint remains unchanged; no holdout dates allowed.
CREATE TABLE supreme.alpaca_bars_2026_jul_sep_v1 (
 sha256 text NOT NULL REFERENCES supreme.alpaca_bar_imports_v1(sha256),
 symbol text NOT NULL CHECK (symbol IN ('GOOG','KO','MSFT','INTC','F','MARA','SAIL','CMG','NFLX','PPL')),
 bar_at timestamptz NOT NULL CHECK (bar_at >= '2026-07-01T00:00:00Z'::timestamptz AND bar_at < '2026-10-01T00:00:00Z'::timestamptz),
 open numeric NOT NULL, high numeric NOT NULL, low numeric NOT NULL, close numeric NOT NULL, volume numeric NOT NULL,
 CHECK (low > 0 AND low <= LEAST(open,close) AND high >= GREATEST(open,close) AND volume >= 0),
 PRIMARY KEY (sha256,symbol,bar_at)
);

CREATE VIEW supreme.alpaca_development_bars_v1 AS SELECT sha256,symbol,bar_at,open,high,low,close,volume FROM supreme.alpaca_bars_2026_jul_sep_v1 UNION ALL SELECT sha256,symbol,bar_at,open,high,low,close,volume FROM supreme.alpaca_bars_v1 WHERE bar_at >= '2026-10-01T00:00:00Z'::timestamptz AND bar_at < '2026-11-01T00:00:00Z'::timestamptz;
