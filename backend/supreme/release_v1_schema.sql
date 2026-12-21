-- SUPREME V1 integrated shadow release; research database only.
DO $$ BEGIN IF current_database() <> 'supreme_research' THEN
 RAISE EXCEPTION 'isolated database required'; END IF; END $$;
CREATE TABLE IF NOT EXISTS supreme.release_v1_model (
 manifest_sha256 text PRIMARY KEY CHECK (manifest_sha256='9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245'),
 spec_sha256 text NOT NULL CHECK(spec_sha256='e5341ff7dcbd5acf933822e44e1243156621c7d9107fcc19592eadd6f4132d45'),
 model_sha256 text NOT NULL CHECK(model_sha256 ~ '^[0-9a-f]{64}$'),
 envelope jsonb NOT NULL CHECK(envelope @> '{"promotion_eligible":false,"actual_fills":false,"holdout_accessed":false}'::jsonb),
 prepared_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK(prepared_at >= '2027-01-15T21:00:00Z' AND prepared_at < '2027-01-19T15:05:00Z')
);
CREATE TABLE IF NOT EXISTS supreme.release_v1_shadow (
 manifest_sha256 text NOT NULL CHECK (manifest_sha256='9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245'),
 slot_at timestamptz NOT NULL,
 decision_sha256 text NOT NULL CHECK(decision_sha256 ~ '^[0-9a-f]{64}$'),
 envelope_sha256 text NOT NULL CHECK(envelope_sha256 ~ '^[0-9a-f]{64}$'),
 envelope jsonb NOT NULL CHECK(envelope @> '{"actual_fills":false,"actual_costs":false,"promotion_eligible":false,"order_execution":false,"holdout_accessed":false}'::jsonb),
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(manifest_sha256,slot_at),
 CHECK(slot_at >= '2027-01-04T00:00:00Z' AND slot_at < '2027-01-30T00:00:00Z'),
 CHECK(recorded_at >= slot_at AND recorded_at < slot_at + interval '57 seconds')
);
