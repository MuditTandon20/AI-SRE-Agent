-- Runs as the owner after every migration. The public API login can only read.
\getenv api_password DB_API_PASSWORD
\getenv worker_password DB_WORKER_PASSWORD
\getenv seed_password DB_SEED_PASSWORD
SELECT 'CREATE ROLE ' || name || ' LOGIN'
  FROM (VALUES ('demo_api'), ('demo_worker'), ('demo_seed')) AS wanted(name)
  WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec
ALTER ROLE demo_api LOGIN PASSWORD :'api_password';
ALTER ROLE demo_worker LOGIN PASSWORD :'worker_password';
ALTER ROLE demo_seed LOGIN PASSWORD :'seed_password';
ALTER ROLE demo_api SET default_transaction_read_only = on;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM demo_api, demo_worker, demo_seed;
GRANT USAGE ON SCHEMA public TO demo_api, demo_worker, demo_seed;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO demo_worker, demo_seed;

GRANT SELECT ON schema_migrations, incidents, investigations, reports, timeline_events,
  console_settings, worker_heartbeats, llm_spend TO demo_api;

GRANT SELECT ON schema_migrations, incidents, console_settings, historical_documents,
  investigations, workflow_checkpoints, timeline_events, evidence, reports,
  notification_outbox, provider_rate_windows, worker_heartbeats, llm_spend TO demo_worker;
GRANT INSERT ON timeline_events, evidence, reports TO demo_worker;
GRANT UPDATE ON investigations TO demo_worker;
GRANT INSERT, UPDATE ON workflow_checkpoints, provider_rate_windows, worker_heartbeats,
  llm_spend TO demo_worker;
-- The outbox stays empty here, but its dispatcher locks rows while polling.
GRANT UPDATE ON notification_outbox TO demo_worker;

GRANT SELECT ON schema_migrations, incidents, investigations, reports, console_settings
  TO demo_seed;
GRANT INSERT ON incidents, investigations, timeline_events TO demo_seed;
GRANT DELETE ON investigations TO demo_seed;
