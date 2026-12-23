# Architecture and integration contracts

For a guided explanation of every layer and the file reading order, use the [Hinglish codebase walkthrough](codebase-walkthrough.md).

## Processes and trust boundaries

```mermaid
flowchart TB
    subgraph Browser[Engineer browser]
        UI[React console; signed HTTP-only session]
    end
    subgraph Investigator[Self-hosted investigator]
        Proxy[Next.js server: session + origin + path allowlist]
        API[FastAPI: identity + role + scope]
        DB[(PostgreSQL: incidents / queue / checkpoints / reports / outbox)]
        Worker[Worker: collect -> analyze -> report, or agent loop]
        Checks[Schema / citation / budget validation]
    end
    subgraph Evidence[Operator-configured read sources]
        Metrics[Prometheus]
        Logs[Loki or OpenSearch]
        Traces[Tempo or Jaeger]
        Context[Runbooks / history / GitHub / Kubernetes]
    end
    subgraph Inference[Selected inference boundary]
        Local[Deterministic baseline or local compatible model]
        External[Optional external OpenAI / Jev]
    end
    UI --> Proxy --> API --> DB
    Alerts[Alertmanager with separate webhook token] --> API
    DB -->|Lease and fencing token| Worker
    Metrics & Logs & Traces & Context -->|Bounded evidence reads| Worker
    Worker -->|Redacted data; no executable tools| Local & External
    Local & External --> Checks --> DB
    DB --> Dispatcher[Optional outbox dispatcher]
    API --> Proposal[Immutable local-demo proposal]
    Approver[Independent approver] -->|Approve exact digest| Proposal
    Proposal --> Executor[Separate credentialed executor]
    Executor --> Demo[Allowlisted demo reset only]
```

The local inference endpoint is operator-configured. Selecting `custom_endpoint` does not establish that the destination is physically local or private; the installation owner controls data egress. The model has no database/executor credentials, no arbitrary query destination and no shell capability in the investigation workflow. The historical replay CLI separately runs trusted operator-configured adapter commands; incident input cannot choose those commands.

### Hosted workspaces, accounts and payments

```mermaid
flowchart LR
    Visitor[Visitor or member] --> Web[Next.js: public pages, session, path allowlist]
    Web -->|API token + member + session version| API[FastAPI: plan limits]
    Alerts[Member's alert source] -->|Workspace key| API
    API -->|sre_tenant; row-level security| DB[(PostgreSQL)]
    API -->|Create or cancel subscription| Razorpay
    Visitor -->|Pays on Razorpay's page| Razorpay
    Razorpay -->|Signed webhook| API
```

- **Sessions.** A member's cookie carries a session version, which the API compares with `members.session_version` on every request. Changing or resetting a password raises it, which ends every other session.
- **Limits.** The plan sets them. The database counts daily and monthly runs under the queue lock, so parallel requests cannot exceed them. The monthly count is kept in `workspace_usage`, so deleting old incidents does not give runs back.
- **Restricted login.** `sre_tenant` cannot change passwords, subscriptions or workspaces directly. It calls functions from migration 009, and those for passwords and deletion act only on the request's own workspace.
- **Public endpoints.** Besides `/health`, only `/webhooks/razorpay` works without the API token or a workspace key. It accepts only bodies signed with the webhook secret.
- **Browser policy.** `web/proxy.ts` gives each page a new nonce, and only scripts carrying it run.
- **Themes.** `web/app/themes.css` holds the colours of each theme. The choice is a cookie read on the server, so a page never flashes the wrong theme. Animations stop when the device asks for reduced motion.

See [plans and payments](billing.md).

## Data model and lifecycles

```mermaid
erDiagram
    incidents ||--o{ alert_occurrences : receives
    incidents ||--o{ investigations : investigates
    investigations ||--o{ workflow_checkpoints : resumes
    investigations ||--o{ evidence : collects
    investigations ||--o| reports : produces
    incidents ||--o{ timeline_events : records
    reports ||--o{ notification_outbox : queues
    investigations ||--o{ investigation_reviews : reviewed
    incidents ||--o{ historical_documents : archived
    incidents ||--o{ remediation_proposals : proposes
    workspaces ||--o{ incidents : owns
    workspaces ||--o{ members : has
    workspaces ||--o{ workspace_usage : counts
    workspaces ||--o{ subscriptions : pays
```

Operational incident state is `open -> acknowledged -> resolved`, changed by an engineer. Investigation state is `queued -> running -> completed/failed/cancelled`, with eligible failures/reclaimed leases returning to execution. A completed report does not resolve the operational incident. Provider/model selection is snapshotted at enqueue so later console activation does not silently change an accepted run.

The graph has two shapes. By default it is a fixed line: `START -> collect -> analyze -> report -> END`. With `LLM_AGENT_LOOP=true` and OpenAI or Groq it branches and loops:

```mermaid
flowchart LR
    S([START]) --> decide
    S -.->|resume: tool already chosen| act
    S -.->|resume: model had failed| collect
    decide -->|model chose a tool| act
    act --> decide
    decide -->|analysis submitted| report
    decide -->|model unavailable or budget used| collect
    collect --> analyze --> report --> E([END])
```

The model picks which fixed read-only tool runs next; it cannot write queries or choose targets. Multiple specialist agents are not implemented. Human approval of remediation is a separate API, not a graph step, because investigations are read-only.

`MODEL_TIMEOUT_SECONDS` independently bounds model/decision HTTP requests and is clamped to the remaining investigation/diagnostic budget. Telemetry reads retain `CONNECTOR_TIMEOUT_SECONDS`. These are application/network bounds, not a hard operating-system preemption guarantee. Interrupted external calls can still incur provider work or billing.

The API accepts incidents and grouped Alertmanager events. PostgreSQL persists accepted work transactionally. Separate workers claim investigations with `FOR UPDATE SKIP LOCKED`, 30-second leases and attempt tokens. A live worker renews its lease every 10 seconds, until 30 seconds after the investigation deadline at most, so a crashed worker's job can be claimed while time remains to finish it. Every checkpoint/report write checks the current token, status and lease while holding the investigation row lock. Cancellation invalidates the token. Calls are reserved in persisted budgets before requests, so a worker crash cannot reset call counts.

One LangGraph graph performs collection, analysis and reporting. Application-owned PostgreSQL checkpoints let retries reuse completed collection/analysis and enforce the same lease boundary as report persistence. The agent loop is saved after every `decide` and `act` step, so a new attempt keeps the evidence and conversation so far and repeats only the interrupted call. This is step recovery, not arbitrary mid-request resumption. Calls interrupted before their checkpoint can be repeated within the persisted budget. A process crash never guarantees exactly-once provider billing.

Both shapes use fixed reviewed read-only operations. Models receive redacted evidence and return structured hypotheses; they receive no shell, executor tool, arbitrary endpoint selection or write credentials. A report has a schema version, actual evidence IDs, source/query/resource/timestamps, contradictions, uncertainty, missing evidence, recommendations and mode. Citation validation proves a reference exists, not that a causal claim is true.

## Connector contract

`Connectors.capabilities` declares version, permission scope and operations. Add a typed method that returns `list[Evidence]`, a fixed configured destination, explicit query limits, and fixtures exercising success/failure/redaction. Use `BoundedHTTP` for bounded reads with redirects disabled and explicit TLS verification. Provider credentials must not be stored in evidence, exceptions or report content. Private observability endpoints are allowed only through operator configuration.

Current operations:

| Connector | Scope and limits |
| --- | --- |
| Prometheus | One service metric range query, bounded window and step; currently the demo request-counter template |
| Loki | Service/environment selector, at most 100 log entries |
| Tempo | TraceQL service search, at most five search results and two full traces |
| GitHub | Configured repository, at most five recent commits; correlation only |
| Kubernetes | Configured namespace, at most 20 pods selected by `app=<service>`; get/list only |
| Runbooks | Configured directory or bundled resources, bounded Markdown files, top-three keyword matches |
| History | Explicitly archived reports, keyword retrieval within service/environment, at most three matches; unverified context |

Queries are intentionally narrow. An existing stack must expose compatible metric names/labels or adapt the Prometheus query method. General arbitrary PromQL/LogQL generation, deployment-system connectors and additional vendors are extension work, not automatically supported.

## Provider contracts

`OpenAIProvider.analyze` uses Responses with a strict JSON schema and disabled response storage. The exact configured model is retained. Refusal, incomplete output, invalid schema and invalid citations become explicit analysis limitations/insufficient-evidence results. Input character limits, output token limits, persisted call counts and deadlines bound work. Dollar cost is unknown unless separately measured with verified prices; `null` never means free.

`DecisionAdapter.decide` is provider-neutral. The optional Jev adapter uses TypeSafe's System One Choice API for evidence sufficiency. Rules, model-only and model-plus-decision comparisons can be run through the evaluation command. A Jev decision cannot authorize an action or turn missing evidence into proof. Probabilities are retained as provider outputs and are not claimed to be calibrated for this incident dataset.

## Notifications

Report persistence and notification enqueue happen in one transaction. An outbox worker leases items, retries bounded failures and exposes accepted/failed state. Live delivery requires explicit mode and destination configuration. The current Slack MCP contract expects a tool taking `channel` and `text`; configure `SLACK_TOOL_NAME` for that schema or adapt `SlackMCP` for your server. JSON and bounded SSE responses are supported for Streamable HTTP. SES uses the standard AWS credential chain and records `MessageId` as acceptance.

External notification delivery is at-least-once in crash/timeout windows; Slack MCP and SES do not provide a shared exactly-once transaction with PostgreSQL. Failed attempts stop after three sends. `SES_MIN_SEVERITY` and `SLACK_MIN_SEVERITY` select which incidents reach each destination. An independent authenticated delivery relay can update an accepted notification through `/webhooks/delivery/{id}` using its exact provider ID; duplicate terminal events are idempotent. Verifying AWS SNS signatures and transforming provider-specific callbacks is the relay's responsibility. Operator-triggered `/notifications/{id}/retry` requeues only failed items after reconciliation. `delivered` is never inferred from acceptance.

## Approval/execution boundary

A report may list up to three fixes from the reviewed list in `ai_sre_agent/fixes.py`; the model only names the cause. A person approves or rejects them in the console, which appends a `fix.approved` or `fix.rejected` event to `timeline_events`. No executor reads those events.

Remediation is disabled by default. A separate executor supports only `reset_demo` for `demo-service/local`. A proposal is immutable and digested, expires, and includes an exact expected scenario. An independent approver token approves that digest. The executor reads persisted approval, checks expiry/digest/action/target/precondition, claims execution, resets the configured local lab, and verifies healthy state. Completed requests return the recorded result. An ambiguous `executing` state after a crash requires manual reconciliation; it is never blindly retried. Resetting a failed demo to healthy is the only supported effect; arbitrary shell, rollback of production changes, and production actions are absent.

Shared static tokens represent installation roles. Optional named operator accounts add viewer/operator/admin permissions with service/environment grants and signed console sessions; approver and delivery identities still use separate static roles. See [free local setup](free-local-setup.md). Database grant templates separate API, worker and executor capabilities from migration ownership. Enterprise SSO, named production approval identity and production acceptance still require further design and verification.

Approval endpoints use the API database role, which can modify approval records. Separate executor credentials constrain the investigation/model path but do not protect approval integrity against a compromised API database credential or schema owner. Stronger production approval storage/isolation is outside the supported demo-only executor boundary.

## Upstream references

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [Alertmanager webhook configuration](https://prometheus.io/docs/alerting/latest/configuration/)
- [Loki HTTP API](https://grafana.com/docs/loki/latest/reference/loki-http-api/)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses)
- [GPT-6.1 Sol model documentation](https://developers.openai.com/api/docs/models/gpt-6.1-sol)
- [TypeSafe System One API](https://docs.typesafe.ai/api/system-one) and [Choice schema](https://docs.typesafe.ai/primitives/choice)
- [MCP Streamable HTTP specification](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2025-03-26/basic/transports.mdx)
- [SES send-email API](https://docs.aws.amazon.com/botocore/latest/reference/services/sesv2/client/send_email.html)
