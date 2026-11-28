CREATE TABLE provider_rate_windows (
    provider TEXT PRIMARY KEY,
    window_started_at TIMESTAMPTZ NOT NULL,
    requests INTEGER NOT NULL CHECK (requests > 0)
);
