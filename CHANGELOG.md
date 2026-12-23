# Changelog

## Unreleased — 0.1.0 development

### Fix decisions and a new console design (December 2026)

- Reports list up to three fixes for the leading cause, best first. Each states its action, risk, how to check it and how to undo it, and cites evidence. They come from a reviewed list in `ai_sre_agent/fixes.py`, never from the model. There are none when evidence is insufficient, confidence is low or the cause is not on the list.
- A person approves one fix or rejects them all in the console. Name, time and reason go to the audit log. **An approval is a record: nothing is executed.** If someone else decided first, the later choice is refused until its author has seen the earlier one.
- The overview counts the reports that still need a decision. The public demo shows the fixes but no decisions.
- No migration is needed. Deploy the API before the console.
- New design for the home page and the console, with an animated example incident, a line from alert to decision, page and theme transitions. Motion stops when the device asks for less of it. No new dependencies.
- The console's navigation stays in place while pages change. Before, the whole screen was replaced by a loading card on every click.
- Signing in or out loads a fresh page, so nothing from the previous session stays in memory.
- The evidence panel now uses the colours of the chosen theme.

### Crash recovery (December 2026)

- Save the agent loop after every step. After a worker crash the next attempt keeps the evidence and conversation so far and repeats only the interrupted call.
- Worker leases last 30 seconds and are renewed while the worker is alive. Previously a crashed job could be claimed only after its own deadline had passed, so the retry always failed.
- Correct the docs, which described the graph as linear only.

### Product release (December 2026)

- **Apply migration 009 before deploying this API** (`python scripts/setup_neon.py`). It adds plans, monthly usage, subscriptions and session versions.
- Add Free, Pro and Team plans, optional open sign-up and Razorpay subscriptions. All are off by default, and while payments are off the site shows no prices. See `docs/billing.md`.
- Add public home, pricing, terms, privacy and refund pages, and a **Plan & account** page with usage, password change and workspace deletion.
- Add six colour themes plus one that follows the device, larger text and more animation. Reduced-motion settings are respected.
- Security: pages use a per-request script nonce instead of allowing inline scripts; changing a password ends other sessions; sign-in refusals no longer reveal whether a name exists or is locked; many more key and token formats are masked before storage; OpenTelemetry is updated for CVE-2026-126360.
- Self-hosted consoles no longer list **Connect alerts**, which only works in hosted workspaces.
- Add `scripts/reset_password.py`, the RCAEval benchmark, hosted browser tests, and CI for CodeQL, Bandit, pip-audit and Dependabot. Browser tests now use the production build. See `docs/testing.md`.
- Fix the tool timeline and audit tabs, which could miss the last events of a run until the page was reloaded.
- Replace the README screenshot and demo video with a 90-second tour of the new product (`npm run record:tour`).

### Public demo and LLM agent loop (December 2026)

- Add Groq as an agent-loop provider and `LLM_DAILY_CALL_CAP` for free plans limited by requests a day. Groq replies use strict structured outputs, because its tool calls are not held to a schema.
- Add a hosted demo on free plans: Vercel configuration, a Neon setup script and a scheduled GitHub Actions runner.
- Add an OpenAI agent loop (`LLM_AGENT_LOOP`): the model picks one read-only evidence tool per turn, within persisted call, time and spending limits. Steps and reasons are stored in the report.
- Add daily and total spending caps, reserved in PostgreSQL before each request (migration 007).
- If the OpenAI or local model is unavailable or a limit is reached, the rules baseline now writes the report and the report says so. Previously the run abstained.
- Add an "LLM vs rules" page for the 30 synthetic incidents. Malformed model answers count as wrong.
- Add `PUBLIC_DEMO`, a read-only mode enforced by the console and the API, and a hardened single-VM deployment in `infra/public`.
- `GET /investigations/{id}` no longer returns lease, retry and saved analyst configuration fields. The console sends a Content-Security-Policy in production.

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
