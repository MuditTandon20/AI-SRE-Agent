-- Retention deletes resolved incidents; alert deduplication rows must cascade with them.
ALTER TABLE alert_occurrences DROP CONSTRAINT IF EXISTS alert_occurrences_incident_id_fkey;
ALTER TABLE alert_occurrences ADD CONSTRAINT alert_occurrences_incident_id_fkey
    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS alert_occurrences_incident ON alert_occurrences(incident_id);
-- Latest-run lookups per incident (console list LATERAL join, incident run history).
CREATE INDEX IF NOT EXISTS investigations_incident ON investigations(incident_id, created_at DESC);
-- Foreign-key columns used by joins, audit filters and cascading deletes.
CREATE INDEX IF NOT EXISTS reports_incident ON reports(incident_id);
CREATE INDEX IF NOT EXISTS timeline_investigation ON timeline_events(investigation_id);
CREATE INDEX IF NOT EXISTS evidence_investigation ON evidence(investigation_id);
