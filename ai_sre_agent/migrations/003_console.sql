CREATE TABLE console_settings (
    name TEXT PRIMARY KEY,
    body JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE investigation_reviews (
    id UUID PRIMARY KEY,
    investigation_id UUID NOT NULL REFERENCES reports(investigation_id) ON DELETE CASCADE,
    disposition TEXT NOT NULL CHECK (disposition IN ('accepted','rejected','needs_evidence')),
    note TEXT NOT NULL,
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX reviews_run ON investigation_reviews(investigation_id,created_at);
CREATE TABLE worker_heartbeats (
    worker_id TEXT PRIMARY KEY,
    seen_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE investigations ADD COLUMN analyst_config JSONB;
