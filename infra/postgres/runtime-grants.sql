-- Run as the schema owner AFTER migrations in a dedicated installation database.
-- These NOLOGIN roles contain no credentials. Grant them to separate deployment
-- logins using your secret manager. Never grant a runtime login the owner role.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ai_sre_api') THEN CREATE ROLE ai_sre_api NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ai_sre_worker') THEN CREATE ROLE ai_sre_worker NOLOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ai_sre_executor') THEN CREATE ROLE ai_sre_executor NOLOGIN; END IF;
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ai_sre_api, ai_sre_worker, ai_sre_executor;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ai_sre_api;
GRANT INSERT, UPDATE, DELETE ON incidents, alert_occurrences, investigations,
  historical_documents, notification_outbox, remediation_proposals,
  console_settings, investigation_reviews, provider_rate_windows, llm_spend TO ai_sre_api;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ai_sre_api;
GRANT INSERT ON timeline_events TO ai_sre_api;
GRANT SELECT ON schema_migrations, incidents, investigations, console_settings,
  historical_documents, workflow_checkpoints, timeline_events, evidence, reports,
  notification_outbox, provider_rate_windows, worker_heartbeats, llm_spend TO ai_sre_worker;
GRANT INSERT, UPDATE ON investigations, workflow_checkpoints,
  evidence, reports, notification_outbox, provider_rate_windows, worker_heartbeats, llm_spend TO ai_sre_worker;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ai_sre_worker;
GRANT INSERT ON timeline_events TO ai_sre_worker;
GRANT SELECT ON schema_migrations, incidents, remediation_proposals TO ai_sre_executor;
GRANT INSERT ON timeline_events TO ai_sre_executor;
GRANT UPDATE ON remediation_proposals TO ai_sre_executor;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ai_sre_executor;
-- Reapply reviewed grants after upgrades. No broad default privileges are added.
