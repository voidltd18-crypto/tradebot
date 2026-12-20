-- Isolated supreme_research only. Never run on the production database.
CREATE TABLE IF NOT EXISTS supreme.alpaca_timing_diagnostics_v1 (
    sha256 text NOT NULL REFERENCES supreme.alpaca_bar_imports_v1(sha256),
    analysis_version text NOT NULL,
    code_sha256 text NOT NULL CHECK (code_sha256 ~ '^[a-f0-9]{64}$'),
    results jsonb NOT NULL,
    methodology jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (sha256, analysis_version)
);
