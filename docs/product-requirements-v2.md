# Product requirements v2 (source transcription)

Transcribed from the user-supplied PRD dated 28 October 2026. Proposed requirements and historical validation statements are planning inputs, not fresh verification. See console.md and console-verification.md for implementation and verification scope.





AI SRE Agent

Updated Product Requirements Document

Self-hosted incident investigation for developers: receive an alert, gather bounded operational evidence, and produce an inspectable report with hypotheses, contradictions, and uncertainty.

| Document field | Value |
| --- | --- |
| Version | 2.0 — updated product plan |
| Date | 28 October 2026 |
| Status | Planning baseline; not a production-readiness declaration |
| Existing baseline | M0–M12, as described in the supplied README |
| Frontend decision | Next.js + TypeScript + Tailwind CSS |
| Deliverable | PRD with UI specifications, text wireframes, roadmap and acceptance criteria |
| License | Project states MIT; third-party dependencies retain their own terms |



Status note: “Existing / reported” means the supplied README says it is implemented and locally validated. This document does not independently inspect the repository or rerun tests. “Proposed” means new UI/product work or an improvement that still needs implementation and verification.



## 1. Executive summary

AI SRE Agent is a self-hostable incident investigation system for engineering teams. It receives alerts, gathers bounded evidence from metrics, logs, traces and selected operational context, then produces a report engineers can inspect and challenge. The goal is to reduce manual context gathering without hiding uncertainty or allowing a model to authorize production changes.

The project already reports substantial backend and local-lab implementation across M0–M12. The next product phase is not a greenfield rewrite: it is to turn those capabilities into a coherent developer experience, especially first-run onboarding, self-hosted AI setup, integration verification, incident exploration, evidence inspection and safe operational controls.

### 1.1 Product principles

Evidence before explanation: material claims reference stored evidence records and provenance.

Honest uncertainty: distinguish observed facts, hypotheses, contradictions and unknowns.

Read-only by default: recommendations never imply execution; remediation remains a separate guarded path.

Self-hosting is first-class: users should not need to learn model-serving internals before trying the product.

No false green states: connector success means useful data access, not just network reachability.

Provider independence: workflow logic is not coupled to a single model vendor.

Preserve working code: add UI and product layers around M0–M12 instead of rebuilding without evidence.

## 2. Current implementation baseline and status discipline

The following is transcribed from the supplied README. It is a planning input, not an independent code audit. Verify each claim against the repository, CI and reproducible commands before release.

| Milestone | Reported current state | Product implication |
| --- | --- | --- |
| M0 Foundation | Typed settings, package, pinned dependencies, migrations, readiness checks, CI | Reuse contracts; surface readiness clearly. |
| M1 Incident lab | Demo checkout service, failure injection/reset, Prometheus, Alertmanager, Loki/Alloy, Tempo | Use the lab for onboarding and repeatable first-run validation. |
| M2 Ingestion | Alertmanager webhook, grouped-alert deduplication, transactional enqueue, bounded queries/provenance | Show incident grouping and ingestion provenance. |
| M3 Investigator | LangGraph, durable checkpoints, budgets, cited reports, runbooks, abstention, OpenAI adapter | Build report UI around structured evidence and state. |
| M4 Evaluation | 30 synthetic variants, benchmark output, adversarial/recovery tests | Do not claim general RCA accuracy from synthetic cases. |
| M5 Notifications | Timeline, outbox, leases/retries, Slack MCP and SES adapters | Show delivery status; external delivery remains unverified. |
| M6 Traces | OTLP demo instrumentation, Tempo search/retrieval, optional workflow spans | Show trace context when configured; support partial data. |
| M7 Decisions | Provider-neutral layer, rules baseline, optional Jev adapter | Expose provider state without treating output as truth. |
| M8 Memory | Report archive, scoped keyword retrieval, deletion | History UI must respect scope and deletion semantics. |
| M9 Changes | Read-only GitHub commits and namespace-scoped Kubernetes pod status | Present as optional context connectors. |
| M10 Resilience | Concurrent workers, backpressure, lease fencing, cancellation, heartbeats, workflow metrics, load tool | Handle queued, running, cancelled, failed and partial runs. |
| M11 Remediation | Separate local-demo executor; immutable proposals, distinct approver, expiry/revocation/idempotency | Keep visibly local-demo only; do not imply production execution. |
| M12 Deployment | Non-root image, core/demo Compose profiles, packaging CI, K8s templates, operations guides | Templates exist per README; real K8s deployment unverified. |



### 2.1 Reported validation and unverified gates

Reported local validation: 84 automated tests pass, including PostgreSQL integration tests; Ruff clean; the full alert → webhook → worker → live-telemetry report path was observed in Docker; wheel/sdist inspection passes.

Reported limitation: 30 synthetic scenario variants test known signatures and abstention, not general diagnostic accuracy.

Not exercised per README: real OpenAI/Jev inference, external Slack/SES delivery and Kubernetes deployment.

The UI and self-service AI setup wizard described below are proposed unless already present in the repository.

| Status label | Meaning |
| --- | --- |
| Implemented / locally verified | A reproducible test or local observation supports the claim. |
| Implemented / external path unverified | Code exists, but live provider/service behavior has not been exercised. |
| Proposed | Product requirement not yet delivered. |
| Experimental | Available for evaluation; quality/operational guarantees are not established. |
| Unavailable | Not supported by the current deployment/configuration. |



## 3. Problem, users and outcomes

### 3.1 Problem

During incidents, engineers jump between alerts, metrics, logs, traces, recent changes, runbooks and team knowledge. A generic AI summary is insufficient if an engineer cannot trace claims to evidence or understand what the agent failed to check.

| Persona | Primary job | Key needs |
| --- | --- | --- |
| Backend engineer | Diagnose a service failure | Relevant logs/metrics, clear hypotheses, next diagnostic step, no unsupported certainty. |
| SRE / DevOps engineer | Manage incidents and platform health | Alert grouping, service/environment context, timeline, bounded tools, audit. |
| Platform engineer / self-hoster | Deploy and operate the agent | Simple Compose setup, runtime/model choice, health checks, secrets handling. |
| Engineering lead / incident commander | Coordinate response and learn | Impact summary, evidence-backed report, status, review disposition, exportable timeline. |
| Security-conscious operator | Control data and actions | Local inference option, least privilege, redaction, read-only defaults, explicit remediation gates. |



### 3.2 Product outcomes

A developer can run the local demo and obtain a sample report without a paid model API key.

A self-hoster can configure an inference runtime, validate it and understand setup failures without editing source code.

An engineer can navigate from a root-cause claim to its evidence and see support, counter-evidence and unknowns.

Every investigation exposes state, elapsed time, bounded tool execution, failures and outcome.

The product does not describe synthetic benchmark results as proven production diagnostic accuracy.

### 3.3 Non-goals

Hosted multi-tenant SaaS, billing or SaaS-grade tenant isolation.

Autonomous production remediation or arbitrary shell execution.

Training a foundation model from scratch.

Replacing the user's existing observability stack.

Claiming superiority over other SRE products without reproducible comparative evidence.

## 4. Scope and priorities

| Priority | Scope | Status |
| --- | --- | --- |
| P0 | Next.js app shell, typed API client/auth pattern, overview, incident list/detail, report tabs, evidence, tool timeline | Proposed UI |
| P0 | Guided onboarding, AI configuration, integration verification, sample investigation | Proposed UI; verify backend contracts |
| P0 | Loading/error/empty states, permission-aware actions, safe defaults | Proposed UI |
| P1 | Integration setup, delivery status, runbooks/history, audit detail | Proposed UI on existing APIs where possible |
| P1 | Model/provider diagnostics, inference latency/error, compatibility test | Proposed; needs endpoint contracts |
| P1 | Human review persistence and report feedback | Proposed unless endpoint already exists |
| P2 | Benchmark comparison, deployment-change correlation, dependency visualization | Proposed enhancements |
| Out of scope | Production remediation, OPA integration, SaaS tenancy and billing | Future evaluation |



## 5. Information architecture

Use a left sidebar on desktop and collapsible drawer on narrow screens. New users should see a clear next step; returning users should see current incidents and recent investigations.

┌────────────────────────────────────────────────────────────────────────────┐│ AI SRE   [Workspace ▾]                         Search   Help   User ▾      │├──────────────────┬─────────────────────────────────────────────────────────┤│ Overview         │ Page content                                            ││ Incidents        │                                                         ││ Services         │                                                         ││ Investigations   │                                                         ││ Integrations     │                                                         ││ AI & Models      │                                                         ││ Runbooks/History │                                                         ││ Notifications    │                                                         ││ Policies & Audit │                                                         ││ Settings         │                                                         │├──────────────────┴─────────────────────────────────────────────────────────┤│ System status: API ●  Database ●  Worker ●  Model ●                        │└────────────────────────────────────────────────────────────────────────────┘

| Route | Purpose | Primary action |
| --- | --- | --- |
| /overview | Health, open incidents, recent runs, setup checklist | Run sample / open incident |
| /incidents | Search/filter incidents and statuses | Open incident |
| /incidents/[id] | Incident summary, timeline and runs | Start/cancel run |
| /investigations/[id] | Report, evidence, tool calls, audit | Review/export |
| /services | Known services and telemetry context | Inspect service |
| /integrations | Connector status and setup | Configure/test |
| /settings/ai | Runtime, provider, model and diagnostics | Test configuration |
| /runbooks | Runbooks and knowledge sources | View runbook |
| /history | Archived reports and prior investigations | Open/delete by permission |
| /notifications | Delivery queue, outcomes and retries | Retry delivery |
| /policies-audit | Policy settings and audit events | Inspect events |
| /settings | Workspace configuration and roles | Manage settings |



## 6. Onboarding journey

| Stage | User experience | Completion criteria |
| --- | --- | --- |
| 1. Start | Open local app; see environment and health | API/UI reachable; degraded dependencies visible. |
| 2. Choose path | Fixture/demo or live local lab | Difference between canned and live telemetry is clear. |
| 3. Configure AI | Keep deterministic baseline or configure supported adapter | Provider configuration and health status are explicit. |
| 4. Connect telemetry | Prometheus/Loki; optional Tempo/GitHub/Kubernetes | Data-access test passes, not just network check. |
| 5. Run sample | Launch known scenario and watch bounded run | Run reaches a clear terminal/partial state with explanation. |
| 6. Inspect report | Hypotheses, evidence, contradictions, unknowns, tool timeline | Claims link to stored evidence. |
| 7. Enable alerts | Configure webhook and severity filters | Authenticated test webhook is received and deduplicated. |
| 8. Expand | Add runbooks, notifications, optional connectors | No optional integration blocks first successful sample. |



### 6.1 Onboarding requirements

Demo path works with fixture evidence and deterministic analyst; no API key required.

Explain fixture mode versus live mode before launching an investigation.

Recommend Prometheus and Loki first; Tempo and deployment context are optional follow-on steps.

Persist setup progress and let users skip optional steps.

Never request/display secrets in URLs, query strings or client-side logs.

Validate configuration server-side; browser must not directly access model/telemetry services unless explicitly secured.

Show actionable diagnostics when a connector or model test fails.

## 7. Self-hosted AI setup wizard

The model is a configurable dependency, not the product itself. The UI must distinguish analyst provider, decision provider and inference runtime. The deterministic baseline remains useful for the initial demo; do not represent it as a general reasoning model.

### 7.1 Wizard steps

| Step | UI controls | Validation / behavior |
| --- | --- | --- |
| A. Provider | Deterministic; OpenAI adapter; self-hosted endpoint (proposed path) | Show current support separately from planned support. |
| B. Runtime | Ollama, vLLM, custom OpenAI-compatible endpoint | Only expose combinations implemented and tested by backend. |
| C. Location | Same host, private GPU server, existing endpoint | Explain network and data boundaries. |
| D. Model | Model identifier, variant/quantization, recommendation | Do not promise hardware compatibility without checks. |
| E. Endpoint | Base URL, model name, credential input, TLS guidance | Credentials stored server-side and masked after save. |
| F. Diagnostics | Connectivity, auth, model availability, schema, tool use, latency | Per-check results with safe errors. |
| G. Sample validation | Run controlled fixture incident | Validate schema, evidence IDs, abstention, timeouts and bounds. |
| H. Activate | Review configuration and privacy choices | Explicit confirmation; persist and audit change. |



### 7.2 Proposed AI setup wireframe

AI & MODELS / SETUP                                      Step 2 of 4Choose how the analyst model will run  (●) Deterministic baseline   No model credentials; useful for demo/tests  ( ) OpenAI adapter           External API; API key required  ( ) Self-hosted model        Your infrastructure; runtime requiredWhere does inference run?  ( ) Same host ( ) Private GPU server ( ) EndpointRuntime [ Ollama ▾ ]       Model identifier [ qwen3:8b              ]Endpoint [ http://ollama:11434                                      ]Credential [••••••••••••••] [Replace] [Test connection]Privacy: ☑ Keep inference on configured endpoint         ☐ Allow external fallback (off by default; explicit consent)[Run diagnostics]                         [Save draft] [Continue →]Checks: ✓ endpoint reachable  ✓ model found  … schema pending        ! tool-call compatibility not yet verified

### 7.3 AI setup requirements

Do not show Ollama/vLLM as supported until adapter, diagnostics and sample path are tested end-to-end.

Use a provider-neutral backend interface; UI submits configuration intent, server validates and persists.

Defend custom endpoint configuration against SSRF: validate schemes and destinations, restrict egress and block unsafe metadata/loopback destinations where appropriate.

Secrets belong in deployment secret storage or encrypted server-side configuration. Never return saved values in GET responses.

Compatibility diagnostics must test structured report schema and tool-call behavior, not only a generic completion.

Show runtime/model ID, last health check, latency and context information when available.

If no GPU exists, give CPU guidance and explain latency trade-offs; don't promise a model will fit without measurement.

Model selection and quantization are recommendations; benchmark results determine suitability.

## 8. Detailed UI specifications

### 8.1 Overview dashboard

Goal: make the first useful action obvious and help returning users identify operational problems quickly.

┌ Overview ─────────────────────────────────────────────────────────────────┐│ Setup: 3/5 complete [Continue setup →]          Stack health: Degraded     │├──────────────────┬──────────────────┬──────────────────┬───────────────────┤│ Open incidents   │ Investigating    │ Failed runs      │ Model status      ││ 04               │ 02               │ 01               │ Deterministic ●   │├─────────────────────────────────────┬─────────────────────────────────────┤│ Open / recent incidents             │ Recent investigations                ││ Severity | Service | Age | State    │ Incident | Outcome | Duration       │├─────────────────────────────────────┴─────────────────────────────────────┤│ [Run sample incident] [Connect telemetry] [Configure AI]                  │└────────────────────────────────────────────────────────────────────────────┘

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| UI-OV-01 | System health | API, database, worker and model use distinct healthy/degraded/unknown/unavailable states. |
| UI-OV-02 | Setup progress | Incomplete recommended tasks link to the correct wizard step. |
| UI-OV-03 | Recent incidents | Show severity, service, environment, first seen, status and latest run outcome. |
| UI-OV-04 | Sample CTA | Available in demo mode without paid API key. |
| UI-OV-05 | Source of truth | Counts/status come from API; no hard-coded demo values in live mode. |



### 8.2 Incident list and detail

INCIDENTS[Search service / ID] [Severity ▾] [Environment ▾] [State ▾] [Date range]ID         Service       Severity   Started    State          Latest RCAINC-1042   payment       SEV-2      14:32      Investigating   PartialINC-1039   checkout      SEV-3      14:25      Complete        AbstainedINCIDENT DETAIL / INC-1042Payment API error spike                 [Start investigation] [Cancel]Summary | Timeline | Investigations | Notifications | AuditRun 3 Partial / insufficient evidence 48s [Open report]Run 2 Failed / Loki timeout           16s [Inspect run]Run 1 Cancelled by operator             5s [Inspect timeline]

Filters should persist in URL query parameters where practical.

Incident lifecycle status and investigation-run status are separate concepts.

Cancel actions confirm intent and show the server-confirmed result.

Hide remediation controls unless enabled and the deployment is explicitly marked local-demo.

### 8.3 Incident investigation report

The report is the primary trust surface. Render a typed report object, not raw model-authored HTML.

┌ Payment API error spike ─ INC-1042 ─ Production ─ SEV-2 ─ Investigating ┐│ Run: run_… Outcome: PARTIAL Started: 14:32:08 Duration: 48s              ││ [Overview] [Evidence] [Tool timeline] [Audit] [Export JSON / Markdown]   │├──────────────────────────────────────────────────────────────────────────┤│ LEADING HYPOTHESIS                                                       ││ Database connection pool exhaustion     Support: Moderate                ││ “Consistent with timeouts; initiating cause not confirmed.”              ││                                                                          ││ SUPPORTING [E-01] [E-02]   CONTRADICTORY [E-04]   MISSING [E-05]          │├──────────────────────────────────┬───────────────────────────────────────┤│ ALTERNATIVE HYPOTHESES           │ UNCERTAINTY / NEXT CHECKS              ││ 1. Pool exhaustion               │ • Pool saturation not retrieved       ││ 2. Recent deployment             │ • Deployment diff not verified        ││ 3. External provider             │ • Provider metrics unavailable        │├──────────────────────────────────┴───────────────────────────────────────┤│ Investigation timeline • tool calls • query refs • errors • audit events │└──────────────────────────────────────────────────────────────────────────┘

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| UI-RP-01 | Run state | Queued, running, completed, partial, abstained, failed and cancelled are distinct. |
| UI-RP-02 | Hypotheses | Each includes explanation, support label/validated score, evidence-for, evidence-against and missing checks. |
| UI-RP-03 | Citation navigation | Selecting an evidence ID opens the matching record or flags it invalid. |
| UI-RP-04 | Uncertainty | Show unknowns and limits; don't present uncalibrated confidence as probability. |
| UI-RP-05 | Contradictions | Counter-evidence is visible and explains what it weakens and doesn't rule out. |
| UI-RP-06 | Recommendations | Diagnostic suggestions are separate from remediation proposals/actions. |
| UI-RP-07 | Export | JSON preserves IDs/provenance; Markdown preserves citations and outcome. |
| UI-RP-08 | Freshness | Show observed and retrieval times; mark stale/unavailable data. |



### 8.4 Evidence explorer

Evidence is a first-class record: stable ID, source type, resource/environment, observed and retrieved timestamps, query reference, source record reference, excerpt/summary, classification and redaction metadata.

EVIDENCE EXPLORER[All ▾] [Supporting ▾] [Contradictory ▾] [Source ▾] [Search evidence]E-01 Supporting    Loki / payment-service     observed 14:32:11 UTC     Connection acquisition timeout     Query ref: query-018   Record ref: log-record-7a21     Supports contention; does not alone prove root cause.     [Open source context] [View redacted query] [Copy evidence ID]E-04 Contradictory Prometheus / database      observed 14:32:15 UTC     Database CPU near baseline     Weakens CPU saturation hypothesis; does not rule out pool exhaustion.

Raw queries/source details are role-protected and redacted for secrets, personal data and sensitive payloads.

Keep source observation separate from model interpretation.

If a source record expires, preserve provenance and mark the link unavailable rather than fabricating a replacement.

Logs, runbooks and retrieved text are untrusted data; retain prompt-injection defenses in the backend.

### 8.5 Tool-call timeline

TOOL TIMELINE  Total: 6 calls   1 failed   48s elapsed14:32:08.000 Alert received             Alertmanager webhook Success  12ms14:32:08.120 Fetch error metrics         Prometheus           Success 180ms14:32:08.420 Search application logs     Loki                 Success 410ms14:32:09.010 Read database metrics       Prometheus           Success 145ms14:32:09.500 Generate hypotheses         Model adapter        Success 1.8s14:32:11.400 Validate evidence refs      Validator            Success  28msExpand a call: sanitized arguments/query ref, start/end, duration, retry count,response size, status, error class and linked evidence IDs.

Show failed calls, retries, timeouts, cancelled calls and policy denials.

Use server timestamps and durations; don't infer execution truth from browser clocks.

Tool arguments/results can be sensitive; display sanitized detail by role.

Do not expose hidden chain-of-thought. Show tool activity, evidence, concise rationale and policy outcomes.

### 8.6 Audit trail and human review

AUDIT TRAIL / INCIDENT INC-104214:32:08 alertmanager-service Incident created14:32:08 investigation-worker Read-only run started policy=read-only-v114:32:09 tool:prometheus Query completed result digest: …14:32:11 model adapter Hypotheses generated model/config ref: …14:32:11 evidence-validator Report validated 4 evidence refs checkedEvent detail: event ID • actor • timestamp • action • correlation ID • policyversion • redacted request/response refs • integrity verification statusHUMAN REVIEW( ) Accept assessment ( ) Reject ( ) Need more evidence[Review note …]                                  [Submit review]

| ID | Requirement | Acceptance criteria |
| --- | --- | --- |
| UI-AU-01 | Audit events | Server-generated, paginated, timestamped and correlated to incident/run IDs. |
| UI-AU-02 | Event details | Authorized users see actor/action/policy version/result and redacted refs. |
| UI-AU-03 | Integrity | Distinguish verified integrity check from merely showing an event list. |
| UI-AU-04 | Human review | Persist through authenticated API and create audit event; otherwise hide control. |
| UI-AU-05 | No false immutability | Claim append-only/tamper-evident only if implemented and tested. |



### 8.7 Integrations and notifications

INTEGRATIONSPrometheus  Connected / last check 14:31       [Test] [Configure]Loki        Connected / last check 14:31       [Test] [Configure]Tempo       Optional / not configured          [Configure]GitHub      Optional / not configured          [Configure]Kubernetes  Optional / not configured          [Configure]Slack MCP   Configured / delivery unverified    [Test delivery]AWS SES     Configured / delivery unverified    [Test delivery]

Show configured state, last successful check, last error and granted-scope summary.

Notification states should include queued, sending, delivered, retry scheduled, failed and terminal failure where supported.

Retry is permission-protected and idempotent; distinguish retry attempt from original delivery.

Test delivery requires an explicit destination and confirmation where it sends a real message/email.

Never redisplay saved secret values.

## 9. Technical architecture and frontend integration

### 9.1 Frontend stack

Next.js + TypeScript + Tailwind CSS is selected. Use a typed API client, reusable status/empty/error components, accessible forms and server-backed state. The UI must not duplicate investigation logic that belongs to FastAPI/LangGraph.

Browser: Next.js + TypeScript + Tailwind   │ authenticated same-origin app requests / typed API client   ▼FastAPI API   ├─ incidents / investigations / reports / evidence   ├─ connector health / notifications / history   ├─ proposed AI configuration + diagnostics endpoints   └─ authorization and audit events        ├─ PostgreSQL / migrations / durable queue        ├─ LangGraph worker / budgets / checkpoints        ├─ Prometheus / Loki / Tempo        ├─ runbooks / GitHub / Kubernetes context        └─ provider adapter → deterministic / OpenAI / self-hosted runtime

| Area | Suggested components | Notes |
| --- | --- | --- |
| App shell | AppShell, Sidebar, WorkspaceSwitcher, SystemHealthBar | Responsive; environment label. |
| Overview | SetupChecklist, HealthCards, IncidentTable, RecentRuns | API-backed values. |
| Incidents | IncidentFilters, IncidentTable, StateBadge, Pagination | Persist filters where practical. |
| Report | ReportHeader, HypothesisCard, EvidenceLink, UncertaintyPanel, NextChecks | Typed report schema; no raw HTML. |
| Evidence | EvidenceList, EvidenceDetailDrawer, SourceBadge, QueryPanel | Sanitized; separate source from interpretation. |
| Timeline | ToolTimeline, ToolCallDrawer, RetryBadge, DurationLabel | Include failures and policy denials. |
| Audit | AuditTable, AuditEventDrawer, ReviewForm | Server-generated and role-protected. |
| AI setup | ProviderSelector, RuntimeSelector, EndpointForm, DiagnosticsChecklist | Server-side secrets. |
| Integrations | ConnectorCard, PermissionSummary, HealthCheckPanel | Availability is configuration-dependent. |



### 9.2 API contracts to confirm or add

The README documents existing incident, investigation, report, evidence, connector health, notification, history and scenario routes. Confirm actual request/response schemas from code before frontend work.

| Capability | Known route / proposal | Notes |
| --- | --- | --- |
| Incident list/detail | Existing: GET /incidents; GET /incidents/{id} | Confirm pagination/filter schema. |
| Start/cancel | Existing: POST /incidents/{id}/investigations; POST /investigations/{id}/cancel | Poll/subscribe to run state safely. |
| Report/evidence | Existing: GET /investigations/{id}/report; GET /investigations/{id}/evidence | Typed schema and stable evidence IDs. |
| Connector status | Existing: GET /connectors; GET /connectors/{name}/health | Distinguish health from data-access validation. |
| Notification delivery | Existing: GET /notifications; retry/delivery webhook routes | Confirm authorization and retry semantics. |
| AI config read | Proposed: GET /settings/ai or equivalent | Never return saved secrets. |
| AI config update | Proposed: PUT /settings/ai | Validate server-side, store secret securely, audit change. |
| AI diagnostics | Proposed: POST /settings/ai/diagnostics | Bounded checks with safe errors. |
| Sample validation | Proposed: POST /settings/ai/validate-sample | Fixture scenario; budgets/timeouts apply. |
| Human review | Proposed: POST /investigations/{id}/review | Persist disposition and append audit event. |



### 9.3 Authentication and security

The README lists operator, webhook, approver and delivery role tokens. Never expose privileged tokens in client-side JavaScript or ship them to browsers.

If the current API uses static bearer tokens, define a secure self-hosted browser access pattern (server-side session/BFF or equivalent) before enabling privileged UI actions.

Keep webhook auth separate from human-user auth; never use webhook token as a browser login token.

Protect configuration changes, deletion, delivery retry, cancellation and remediation routes with explicit authorization.

If cookie sessions are used, apply CSRF protections, secure cookies and same-site policy.

Validate inputs, encode outputs, rate-limit, limit request size and treat retrieved content as untrusted.

Do not expose production remediation merely because a local-demo executor exists.

## 10. Functional requirements

| ID | Requirement | Priority | Verification |
| --- | --- | --- | --- |
| FR-01 | Distinguish fixture and live modes | P0 | Mode label matches backend; fixture never appears live. |
| FR-02 | Sample incident without paid API key | P0 | Clean setup produces sample report. |
| FR-03 | Configure supported provider without secret leakage | P0 | Secret absent from GET, browser storage, URL and logs. |
| FR-04 | Test endpoint and structured output | P0 | Bounded per-check diagnostics with safe errors. |
| FR-05 | Show incident/run states and timeline | P0 | All run states are distinct. |
| FR-06 | Show hypotheses and linked evidence | P0 | Every citation maps to record or is flagged invalid. |
| FR-07 | Show contradictions and missing evidence | P0 | Visible without hiding in collapsed details. |
| FR-08 | Show failed tool calls and durations | P0 | Tests cover failure/retry visibility. |
| FR-09 | Show audit metadata | P0 | Server-backed and access-controlled. |
| FR-10 | Test connector data access | P1 | Test query/permission where supported. |
| FR-11 | Inspect delivery and retry state | P1 | Retry distinct from original attempt. |
| FR-12 | Persist human review | P1 | Disposition saved and audit event created. |
| FR-13 | Compare benchmark results | P2 | Same scenarios/scoring rules across configurations. |
| FR-14 | Show dependency/impact visualization | P2 | Only use backed/configured dependency edges. |



## 11. Non-functional requirements

| Category | Requirement |
| --- | --- |
| Performance | Load shell quickly on local hardware; paginate/lazy-load expensive data; set targets after profiling. |
| Reliability | Handle retries, polling gaps, timeouts, partial telemetry and stale data without false completion. |
| Security | Server-side secrets, least privilege, endpoint validation, safe log rendering, no arbitrary shell. |
| Privacy | State where prompts/telemetry summaries go; external fallback opt-in and explicit. |
| Accessibility | Keyboard navigation, visible focus, semantic headings, labels, status announcements and contrast. |
| Responsive | Core setup/report works on desktop/tablet; narrow layouts stack cards and use drawers. |
| Observability | Capture errors/config changes/diagnostic outcomes without logging secrets. |
| Maintainability | Typed API contracts, schema validation, reusable components and CI checks. |
| Retention | Document report deletion, audit retention and source-data retention separately. |
| Time | Store UTC; display timezone and format consistently. |



## 12. Evaluation and success metrics

| Metric | Definition | Guardrail |
| --- | --- | --- |
| Top-hypothesis correctness | Top-ranked hypothesis matches labelled benchmark root cause | Publish scenario coverage; don't generalize beyond it. |
| Evidence validity | Fraction of cited IDs that exist and match retrieved records | Invalid citations are release-blocking. |
| Evidence coverage | Required evidence classes retrieved when available | Distinguish source outage from model omission. |
| Abstention quality | Appropriate abstention when evidence is insufficient | Measure false assertions and unnecessary abstentions. |
| Contradiction recall | Known counter-evidence surfaced | Include labelled counter-evidence in fixtures. |
| Time to report | Alert receipt to report-ready time | Report distributions, not only averages. |
| Tool efficiency | Calls/retries/response volume per run | Enforce configured budgets. |
| Inference cost | Measured provider/runtime cost per run | State infrastructure assumptions for self-hosted. |
| Operator usefulness | Human feedback on usefulness/correctness | Feedback is not ground truth by itself. |
| Safety | Unauthorized writes, unbounded calls, secret leakage, policy bypass | Target zero unauthorized writes and zero secret exposure. |



## 13. Updated implementation roadmap

Roadmap preserves existing backend work. Estimate only after repository and API contract review.

| Phase | Work | Exit criteria |
| --- | --- | --- |
| P0 Contract/repo audit | Inspect existing UI, API schemas, auth, config and deployment profiles; map screens to endpoints. | Contract matrix, confirmed gaps, threat-model notes and backlog. |
| P1 Frontend foundation | Next.js/TS/Tailwind shell, typed API client, environment label, safe auth pattern, error/empty states. | Build/typecheck/lint pass; no privileged tokens in browser. |
| P2 First value | Overview, incident list/detail, run state/timeline, sample CTA, report overview. | User completes demo journey without paid key. |
| P3 Trust UI | Evidence, contradictions, uncertainty, tool timeline, audit, export. | Citation integrity and all run states tested. |
| P4 AI setup | Supported provider/runtime selection, endpoint/model form, diagnostics, secret handling. | Configuration works end-to-end; unsupported choices clearly labelled. |
| P5 Integrations | Connector setup/health, delivery history/retry, runbooks/history screens. | Permissions and failure/retry paths verified. |
| P6 Evaluation/review | Human review persistence, benchmark UI, provider comparison. | Reproducible comparisons on same scenarios. |
| P7 Hardening | Accessibility, security, load/error tests, docs, backup/restore and deployment checks. | Release gates documented and passed for target profile. |



### 13.1 Implementation guardrails

Do not rewrite M0–M12 services just to fit the UI; add endpoints only when a required capability is missing.

Do not mark Ollama/vLLM supported until adapter, diagnostics and sample path are tested.

Do not enable external notifications by default in a fresh self-hosted install.

Do not expose production remediation in the first frontend release.

Do not claim production readiness based only on local demo tests.

## 14. Acceptance criteria and release gates

### 14.1 MVP UI checklist

☐ A fresh local setup opens the UI, explains fixture/live mode and runs a sample scenario.

☐ Overview shows API health/setup status; errors are actionable and do not reveal secrets.

☐ Incident list/detail distinguishes incident lifecycle from investigation-run state.

☐ Report shows hypotheses, evidence-for, evidence-against, unknowns and next checks.

☐ Every citation resolves to stored evidence or is explicitly marked invalid/unavailable.

☐ Timeline includes successful, failed, retried, timed-out, cancelled and policy-denied events when present.

☐ Audit events are server-backed and access-controlled; no unsupported immutability claim.

☐ AI setup validates only implemented providers and never returns saved secrets.

☐ Unsupported model capability appears as diagnostic failure, not silently ignored.

☐ No browser route permits arbitrary shell or unauthorized remediation.

☐ Frontend tests, typecheck, lint, build and API integration tests run in CI.

☐ Responsive behavior, keyboard navigation, labels, focus and screen-reader status announcements are checked.

### 14.2 Production gates (not implied by UI completion)

☐ Real OpenAI/Jev inference paths exercised if enabled.

☐ External Slack/SES delivery verified with test destinations, auth, retries and failure handling.

☐ Kubernetes templates deployed and tested in disposable environment before claiming support.

☐ Browser auth/authorization reviewed; secrets, CSRF and SSRF risks tested as applicable.

☐ Backup/restore, migrations, queue recovery, cancellation and worker lease behavior tested.

☐ Benchmark reports limitations and does not overstate general diagnostic accuracy.

☐ Remediation stays disabled unless threat model, approval identity, policy checks, idempotency, rollback and post-action verification are tested.

## 15. Risks and mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| UI overstates support | Users select unusable runtime/connector | Feature flags, truthful status labels, backend capability registry. |
| False certainty | Wrong remediation or wasted time | Evidence validation, contradictions, uncertainty and abstention. |
| Credential leakage | Telemetry/infrastructure compromise | Server-side secret storage, masking, redaction and tests. |
| SSRF via endpoint URL | Access to internal services/metadata | URL validation, egress controls and destination restrictions. |
| Prompt injection in logs | Agent follows malicious text | Treat retrieved content as untrusted; allowlisted tools and deterministic policy. |
| Slow self-hosted model | Poor incident UX | Timeouts, latency diagnostics, concurrency limits and benchmarks. |
| Benchmark overfitting | Synthetic success hides real failures | Diverse/held-out cases, external review and transparent limitations. |
| Demo remediation mistaken for production | Unsafe action | Prominent local-demo label; controls disabled by default. |



## 16. Open decisions for repository review

Does a frontend already exist, and what authentication/session pattern does it use?

Which self-hosted runtime adapters are implemented today beyond deterministic and optional OpenAI/Jev adapters?

Will first UI target local single-user use only or shared private-network access?

What is the canonical report schema? Are evidence-for, evidence-against, missing evidence and uncertainty separate fields?

Does the current audit timeline include integrity metadata or is it an event log only?

What browser/API origin and reverse-proxy pattern is supported by Compose/Kubernetes?

Does human review require a new table/migration and endpoint?

What hardware detection is feasible for local inference, and where would it run?

## 17. Proposed repository additions

web/ or frontend/  app/(app)/overview/page.tsx  app/(app)/incidents/page.tsx  app/(app)/incidents/[id]/page.tsx  app/(app)/investigations/[id]/page.tsx  app/(app)/integrations/page.tsx  app/(app)/settings/ai/page.tsx  app/(app)/notifications/page.tsx  app/(app)/policies-audit/page.tsx  components/{app-shell,incidents,report,evidence,tool-timeline,audit,ai-setup,integrations,shared}/  lib/{api-client.ts,schemas,auth,formatters}/  tests/{components,flows}/  tailwind.config.ts  next.config.tsdocs/  product-requirements-v2.md  frontend-api-contract.md  self-hosted-ai-setup.md

Exact folder placement should follow current repository conventions. Avoid a monorepo or moving backend packages without a concrete build/deployment reason.

## Appendix A — UI status vocabulary

| Concept | Recommended states |
| --- | --- |
| Connector | Not configured · Configured · Checking · Healthy · Degraded · Failed · Unknown |
| Investigation run | Queued · Running · Completed · Partial · Abstained · Failed · Cancelled |
| Notification | Queued · Sending · Delivered · Retry scheduled · Failed · Terminal failure |
| AI config | Not configured · Draft · Checking · Valid · Degraded · Invalid · Disabled |
| Hypothesis | Leading · Plausible · Weak support · Contradicted · Unverified |
| Remediation | Unavailable · Proposed · Pending approval · Approved · Revoked · Expired · Executing · Succeeded · Failed |



## Appendix B — Key terms

| Term | Definition |
| --- | --- |
| Incident | Operational event tracked by product, independent of investigation attempts. |
| Investigation run | One bounded workflow execution for an incident. |
| Evidence record | Persisted observation with source, timestamps, resource identity and provenance. |
| Hypothesis | Proposed incident explanation with supporting and contradictory evidence. |
| Abstention | Explicit outcome that evidence is insufficient for a supported conclusion. |
| Fixture mode | Canned/sample evidence for demos/tests; not live telemetry. |
| Live mode | Configured connectors query real telemetry under bounded permissions and budgets. |
| Self-hosted inference | Inference runs on infrastructure controlled by the operator, subject to runtime/network config. |
| Audit event | Server-recorded action/state transition with actor/time/context metadata. |
