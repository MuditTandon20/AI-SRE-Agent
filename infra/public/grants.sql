-- Runs as the owner after every migration. The public API login can only read.
-- Demo logins see only workspace 1 (migration 008), whatever else they are granted.
GRANT sre_demo_only TO demo_api, demo_worker, demo_seed;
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
