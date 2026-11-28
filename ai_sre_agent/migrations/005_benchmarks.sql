CREATE TABLE benchmark_summaries (
    id UUID PRIMARY KEY,
    artifact_sha256 TEXT NOT NULL,
    model TEXT NOT NULL,
    body JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(artifact_sha256, model)
);
