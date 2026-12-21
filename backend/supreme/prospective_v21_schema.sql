-- Research-only additive schema. Run only in supreme_research.
DO $$ BEGIN IF current_database() <> 'supreme_research' THEN
    RAISE EXCEPTION 'isolated database required'; END IF; END $$;
CREATE TABLE IF NOT EXISTS supreme.prospective_v21_evidence (
    manifest_sha256 text NOT NULL CHECK (manifest_sha256 = '9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245'),
    slot_at timestamptz NOT NULL CHECK (slot_at >= '2027-01-01T00:00:00Z' AND slot_at < '2027-02-01T00:00:00Z'),
    evidence_sha256 text NOT NULL CHECK (evidence_sha256 ~ '^[0-9a-f]{64}$'),
    envelope jsonb NOT NULL CHECK (jsonb_typeof(envelope) = 'object'),
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (manifest_sha256,slot_at)
);
CREATE TABLE IF NOT EXISTS supreme.prospective_v21_audits (
    audit_sha256 text PRIMARY KEY CHECK (audit_sha256 ~ '^[0-9a-f]{64}$'),
    audit jsonb NOT NULL CHECK (jsonb_typeof(audit) = 'object' AND audit @> '{"promotion_eligible":false,"actual_fills":false,"actual_costs":false,"holdout_accessed":false}'::jsonb),
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
