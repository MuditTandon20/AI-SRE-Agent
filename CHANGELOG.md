# Changelog

## Unreleased — 0.1.0 development

### Security and reliability audit (December 2026)

- Migration 006: alert occurrences now cascade with their incident, so `maintenance --apply` no longer fails on alert-created incidents; adds indexes for per-incident run lookups, report joins, audit filters and cascading deletes. Run `python -m ai_sre_agent.migrate` after upgrading.
- Alertmanager labels: invalid `service`/`environment` values are ignored (they reach scoped access checks and connector queries); unknown `scenario` labels are dropped. The Kubernetes connector only accepts valid label values in its selector.
- Operator accounts are parsed once per file version instead of on every request; edits still apply immediately.
- Secret files from account provisioning and lab bootstrap are created owner-only from the first byte.
- Leases that exhaust their attempts now record an `investigation.failed` audit event; `/slow` no longer holds a request thread; the backup restore cleanup guard no longer relies on `assert`.
- Removed a duplicate scoped incident query and minor dead code; added `tests/test_audit_fixes.py`.

- Add a self-hosted API/worker and isolated Docker incident lab with metrics, alerting, logs and traces.
- Persist grouped alert identity, incident state, leased investigations, budgets, stage checkpoints, evidence, reports and audit timeline.
- Add deterministic fixture/live telemetry modes, a structured OpenAI adapter and optional TypeSafe Jev sufficiency evaluation.
- Add local runbooks, scoped historical retrieval, GitHub commit and Kubernetes pod-status connectors.
- Add a notification outbox with fixture, Slack MCP and SES adapters.
- Add a separate, disabled-by-default executor for explicitly approved local demo resets.
- Add synthetic benchmarks, integration/adversarial/recovery tests, CI, runtime constraints, packaging workflow and Kubernetes templates.

This is not a published release. Real-provider account access, quality/cost measurements and production deployment gates remain as described in the implementation status.
# PRD v2 console update

- Added the Next.js/TypeScript/Tailwind reliability console, secure server-side API proxy and optional Compose console profile.
- Added onboarding, incident search/detail, reports with evidence links, uncertainty, tool/audit activity, exports and human reviews.
- Added supported-provider diagnostics/activation, persisted setup and connector data tests, worker health and queued analyst snapshots through migration 003.
- Kept deployment-managed secrets, disabled production remediation and explicitly unavailable self-hosted inference runtimes. Database-backed and external-service release checks remain separately documented.

## Local hardening and portfolio review — 28 November 2026

- Add compatible Ollama/vLLM inference, shared request admission, named/scoped installation accounts, benchmark summaries and observed trace dependencies.
- Separate model/telemetry timeouts, constrain generation citations to retrieved IDs, version the revised prompt and reject contradictory abstention/overlapping citation output safely.
- Add an isolated captioned browser demo, a real local-model/live-telemetry experiment runner, a Hinglish code walkthrough and 100 interview questions with answers.
- Remove duplicate example runbooks, archive obsolete root notes and include operational SQL/replay examples in source packages.
- Record current local checks in `docs/code-review.md`; external and production acceptance remain separate.
