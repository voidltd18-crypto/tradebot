-- Apply only to the dedicated supreme_research database on the research branch.
-- Raw research archive: a manifest and ordered, allowlisted JSON arrays.
-- No account details, order IDs, balances, credentials or raw payloads.
CREATE SCHEMA supreme;
CREATE TABLE supreme.imports (
  snapshot_sha256 text PRIMARY KEY CHECK (snapshot_sha256 ~ '^[a-f0-9]{64}$'),
  imported_at timestamptz NOT NULL DEFAULT now(),
  manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest) = 'object'),
  row_count bigint NOT NULL CHECK (row_count BETWEEN 0 AND 500000)
);
CREATE TABLE supreme.records (
  snapshot_sha256 text NOT NULL REFERENCES supreme.imports(snapshot_sha256),
  source_table text NOT NULL CHECK (source_table IN ('v2_setup_decisions','v2_observation_outcomes','v9_market_memory')),
  ordinal bigint NOT NULL CHECK (ordinal > 0),
  values_json jsonb NOT NULL CHECK (jsonb_typeof(values_json) = 'array'),
  PRIMARY KEY (snapshot_sha256,source_table,ordinal)
);
