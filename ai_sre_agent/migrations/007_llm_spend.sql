-- Spend ledger: reserved before each paid call, settled from reported usage afterwards.
CREATE TABLE llm_spend (
    day DATE PRIMARY KEY,
    usd NUMERIC(14, 8) NOT NULL DEFAULT 0 CHECK (usd >= 0),
    calls INTEGER NOT NULL DEFAULT 0 CHECK (calls >= 0)
);
