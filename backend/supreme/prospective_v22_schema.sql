-- Additive, prospective research only. Never run on another database.
DO $$ BEGIN IF current_database() <> 'supreme_research' THEN
 RAISE EXCEPTION 'isolated database required'; END IF; END $$;
CREATE TABLE IF NOT EXISTS supreme.prospective_v22_claims (
 manifest_sha256 text NOT NULL CHECK (manifest_sha256='9ce9f55dc03ab7f4faf43e121b192751a67abf6a5112bc6a6d4a9849711a7245'),
 slot_at timestamptz NOT NULL CHECK (slot_at >= '2027-01-04T00:00:00Z' AND slot_at < '2027-01-30T00:00:00Z'),
 CHECK (extract(isodow FROM slot_at AT TIME ZONE 'UTC') BETWEEN 1 AND 5
   AND (slot_at AT TIME ZONE 'UTC')::date <> date '2027-01-18'
   AND extract(hour FROM slot_at AT TIME ZONE 'UTC') BETWEEN 15 AND 19
   AND extract(minute FROM slot_at AT TIME ZONE 'UTC')=5
   AND extract(second FROM slot_at AT TIME ZONE 'UTC')=0),
 phase text NOT NULL CHECK(phase IN ('entry','exit')),
 claimed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(manifest_sha256,slot_at,phase),
 CHECK (claimed_at >= slot_at + CASE WHEN phase='exit' THEN interval '29 minutes' ELSE interval '-2 minutes' END
    AND claimed_at < slot_at + CASE WHEN phase='exit' THEN interval '30 minutes 57 seconds' ELSE interval '-15 seconds' END)
);
CREATE TABLE IF NOT EXISTS supreme.prospective_v22_events (
 manifest_sha256 text NOT NULL,
 slot_at timestamptz NOT NULL,
 phase text NOT NULL,
 kind text NOT NULL,
 payload_sha256 text NOT NULL CHECK(payload_sha256 ~ '^[0-9a-f]{64}$'),
 payload jsonb NOT NULL,
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(manifest_sha256,slot_at,kind),
 FOREIGN KEY(manifest_sha256,slot_at,phase) REFERENCES supreme.prospective_v22_claims(manifest_sha256,slot_at,phase),
 CHECK ((phase='entry' AND kind IN ('bars','pre_quote','decisions','decision_commit','entry_quote'))
     OR (phase='exit' AND kind IN ('exit_quote','labels'))),
 CHECK (kind <> 'decision_commit' OR recorded_at < slot_at + interval '57 seconds'),
 CHECK (kind <> 'labels' OR recorded_at > slot_at + interval '31 minutes'),
 CHECK (recorded_at >= slot_at + CASE WHEN phase='entry' THEN interval '-20 seconds' ELSE interval '30 minutes 40 seconds' END
    AND recorded_at < slot_at + CASE WHEN phase='entry' THEN interval '3 minutes' ELSE interval '33 minutes' END)
);
