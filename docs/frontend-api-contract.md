# Console API contracts

All console/backend routes use the existing operator authorization, including fixture deployments with `API_TOKEN` configured. The browser calls `/api/backend/*`; the Next.js server holds the operator token. Its allowlist excludes webhooks and remediation. Existing backend routes retain their shapes.

| Console capability | Backend route | Contract / limits |
| --- | --- | --- |
| Health and mode | `GET /console/status` | Distinct API/database/worker/model state; database-observed worker heartbeat; mode, budgets and deployment settings |
| Overview | `GET /console/overview` | Counts from persisted records, ten recent runs, report outcome and fix `decision`; `counts.awaiting_decision` covers the newest report of each open incident |
| Incident search | `GET /console/incidents` | `q`, `severity`, `environment`, `state`, inclusive UTC `from_date`/`to_date`, `limit` (1–100), `offset`; latest run via lateral join |
| Incident detail | `GET /incidents/{id}` | Existing incident schema; operational status independent of run state |
| Incident runs | `GET /incidents/{id}/investigations` | Latest 100 attempts; queued/running/completed/failed/cancelled; `decision` is `waiting`, `approved`, `rejected` or null when there is nothing to decide |
| Run control | `POST /incidents/{id}/investigations`, `POST /investigations/{id}/cancel` | Existing durable queue, lease fencing and cancellation |
| Report | `GET /investigations/{id}/report` | Canonical `Report`; JSON or `?format=markdown`; frontend validates report schema |
| Evidence | `GET /investigations/{id}/evidence` | Stored evidence with stable ID, observation/retrieval time, source, query, resource and truncation/synthetic flags |
| Audit | `GET /console/audit` | Optional incident/run filter, bounded pagination; server timestamps; `integrity=not_verified` |
| Reviews | `POST /investigations/{id}/review`, `GET /investigations/{id}/reviews` | `accepted`, `rejected`, `needs_evidence`; nonempty note ≤3,000 characters; transactional audit event; report must exist |
| Fix decisions | `GET /investigations/{id}/decisions`, `POST /investigations/{id}/decision` | `decision` is `approved` (with an `option_id` from the report's `fixes`) or `rejected` (with a `note`, ≤3,000 characters). `replaces` is the newest decision id the person saw, or null; otherwise 409. Stored in the audit log with the actor; nothing is executed. Not available to public demo visitors |
| AI read/update | `GET/PUT /settings/ai` | Supported provider/model only; deployment credential presence without value; activation reruns diagnostics and audits change |
| AI diagnostics | `POST /settings/ai/diagnostics` | Fixed endpoint, synthetic schema/citation/abstention tests, bounded provider requests; explicit consent for external inference; unavailable model tool calling is labelled |
| Connector capabilities | `GET /console/connectors` | Permission/operation registry, configured state, last persisted data-access test |
| Connector test | `POST /console/connectors/{name}/test` | Deployment-selected endpoint only; service/environment scope; bounded read operation; empty telemetry is degraded; safe errors |
| Sample | `POST /console/sample` | Fixture-only database-pool or ambiguous case; transactional incident + queue; active sample reused |
| Setup progress | `GET/PUT /console/onboarding` | Shared, persisted reviewed steps; optional steps can be skipped |
| Services | `GET /console/services` | Service/environment aggregates from incidents, not inferred service health |
| Runbooks | `GET /console/runbooks` | Bundled reviewed markdown as text; custom paths cannot be supplied by browser |
| Notifications | Existing list/retry routes | Preserve provider-accepted versus delivered; explicit confirmed retry for failed entries |
| History | Existing search/archive/delete routes | Required service/environment/query scope; unverified historical context; deletion removes index entry and records audit event, retaining source report |

The frontend derives `abstained` from `analysis.outcome=insufficient_evidence`. `partial` indicates a completed report with explicitly unavailable/truncated/budget-limited evidence. It never rewrites the backend run lifecycle. Unknown evidence IDs are visibly flagged. Confidence labels remain uncalibrated.

Migration `003_console.sql` adds console settings, report reviews, worker heartbeats and an analyst configuration snapshot on each new queue entry. The API and worker must run matching migrated code. Provider/model snapshots contain no credentials, so retries retain their queued selection while secrets remain deployment-managed.

Secrets are not part of update bodies. Endpoint URLs, runtime installation, notification destinations, severity thresholds and role credentials remain deployment configuration. Custom model URL input is rejected; this console does not create a new SSRF path or advertise unimplemented self-hosted inference.
