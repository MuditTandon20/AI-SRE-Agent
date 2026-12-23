# Codebase samjho: alert se reviewed report tak

Yeh guide current implementation explain karti hai. Pehle actual flow samjho, phir files padho. Saare modules ek saath yaad karna zaroori nahi.

## 1. Project solve kya karta hai?

Suppose checkout service errors de rahi hai. Engineer ko metrics, logs aur traces alag systems mein dekhne padte hain. Yeh application alert ko durable incident mein convert karti hai, configured sources se evidence leti hai, aur cited hypotheses wala report banati hai. Engineer report review karta hai.

Teen separate components hain: **monitored workload** jisme failure hai; **investigator** (API, database, worker); aur **console**, jahan engineer result dekhta hai. Workload alag hai taaki uske failure se investigator khud disable na ho.

## 2. Exact request journey

```mermaid
sequenceDiagram
    participant E as Engineer / Alertmanager
    participant A as FastAPI
    participant D as PostgreSQL
    participant W as Worker
    participant T as Telemetry backends
    participant M as Analyst
    E->>A: Incident + investigation, or alert webhook
    A->>A: Authentication, validation and scope check
    A->>D: Transactional enqueue / occurrence deduplication
    A-->>E: Accepted investigation ID
    W->>D: Claim work; issue lease token
    W->>D: Reserve tool budget
    W->>T: Fixed bounded queries
    T-->>W: Evidence with provenance
    W->>D: Save collect checkpoint
    W->>M: Redacted evidence + incident
    M-->>W: Structured hypotheses or abstention
    W->>W: Validate schema and citations
    W->>D: Save analysis checkpoint
    W->>D: Atomically save report + optional outbox
    E->>A: Fetch report / submit review
    A-->>E: Evidence, limitations and audit history
```

Manual flow mein `POST /incidents` aur investigation start two API calls hain. Alert ingestion apne transaction mein occurrence aur queued investigation save karta hai. Dono flows ko same atomic operation mat samajhna.

### Example: database pool contention

Eight concurrent checkout requests demo ke two-connection pool ko compete karte hain. Kuch requests connection acquire nahi kar paati aur `PoolAcquisitionTimeout` log karti hain. Prometheus counters errors capture karte hain; Loki actual logs return karta hai. Analyst pool contention ka candidate de sakta hai. Pool utilization aur acquisition wait measurements ke bina production root cause verified nahi hota.

## 3. Pehle yeh files padho

| Order | File | Kya samajhna hai |
| --- | --- | --- |
| 1 | `main.py` | Compatibility entrypoint; `create_app()` call |
| 2 | `ai_sre_agent/config.py` | Environment -> validated settings; secret handling |
| 3 | `ai_sre_agent/app.py` | Lifespan, pool, middleware, health and incident endpoints |
| 4 | `ai_sre_agent/routes.py` | Webhook, enqueue, report, cancellation and history |
| 5 | `ai_sre_agent/store.py` | Queue, transactions, fencing, budgets and checkpoints |
| 6 | `ai_sre_agent/worker.py` | Worker loop and notification dispatch |
| 7 | `ai_sre_agent/workflow.py` | Actual graph: fixed line, or decide/act agent loop |
| 8 | `ai_sre_agent/connectors.py` | Bounded HTTP and evidence adapters |
| 9 | `ai_sre_agent/providers.py` | Signature baseline and model adapters |
| 10 | `ai_sre_agent/domain.py` | Evidence/analysis/report schemas and invariants |
| 11 | `ai_sre_agent/console.py` | Console APIs, diagnostics, reviews and overview |
| 12 | `web/components/report.tsx` | Report rendering, evidence tabs and human review |

## 4. API layer

`create_app()` import ke time database connect nahi karta. Lifespan startup par pool open hota hai aur shutdown par close. Imports aur test configuration predictable rehte hain.

`/health` process liveness hai. `/ready` database access, migration records/checksums aur schema verify karta hai. Readiness ka matlab telemetry backend/model available hona nahi hai.

Middleware request size bound karta hai, protected routes authorize karta hai aur named-account mutations ka actor record karta hai. Route handlers input schema validate karke repository/store call karte hain. SQL values parameterized hain; dynamic identifiers ke liye `psycopg.sql.Identifier` use hota hai.

Normal FastAPI `def` handlers sync database operations thread pool mein run karte hain. Middleware se blocking auth/database operations `run_in_threadpool` se offload hote hain. `async def` likhne se blocking driver automatically async nahi ban jaata.

## 5. Database ka role CRUD se bada hai

| Table | Responsibility |
| --- | --- |
| `schema_migrations` | Applied version + checksum |
| `incidents` | Operational issue, service/environment and human-managed status |
| `alert_occurrences` | Alert occurrence identity and repeat delivery deduplication |
| `investigations` | Queue item, mode, attempts, lease, budget, provider snapshot |
| `workflow_checkpoints` | Completed collect/analyze stages, and the agent loop after every step |
| `evidence`, `reports` | Saved observations and final typed report |
| `timeline_events` | Investigation and application audit activity |
| `notification_outbox` | Delivery leases, retries, acceptance and correlation |
| `historical_documents` | Explicitly archived reports as unverified context |
| `remediation_proposals` | Proposal digest, approval and execution state |
| `console_settings` | Analyst configuration, diagnostics and console state |
| `investigation_reviews` | Human assessment of a completed report |
| `worker_heartbeats` | Latest worker observation |
| `provider_rate_windows` | Shared fixed-window request counters |
| `benchmark_summaries` | Validated imported experiment summaries |

SQL migrations `001`–`005` introduce changes. `migrate.py` checks checksums: applied migration edit karne ke bajay next migration add karo. Readiness strict version matching use karti hai; arbitrary mixed-version rolling upgrades assume mat karo.

### Queue guarantees

- `FOR UPDATE SKIP LOCKED`: workers another eligible job claim kar sakte hain without waiting on a locked job.
- Partial unique index: ek incident ke liye ek active investigation.
- Advisory locks: enqueue races, occurrence deduplication and global queue bound coordinate hote hain. Global enqueue lock high ingestion par bottleneck ban sakta hai.
- Lease token: expired/cancelled worker checkpoint/report overwrite nahi kar sakta.
- Lease renewal: lease 30 seconds ki hai aur zinda worker har 10 seconds par renew karta hai. Crash ke baad job jaldi claimable hoti hai, deadline khatam hone se pehle.
- Persisted budgets: restart call allowance reset nahi karta.
- Checkpoint: completed stage, aur agent loop ka har completed step, reuse hota hai; in-flight network request ke beech se resume nahi hota.

Current total deadline original `started_at` se count hoti hai. Long crash ke baad job reclaim ho sakta hai, lekin execution budget khatam ho toh successful report recovery guaranteed nahi. External provider billing exactly once nahi hai.

## 6. LangGraph ka actual use

Graph ke do shapes hain:

- **Default:** `START -> collect -> analyze -> report -> END`. Yeh linear hai.
- **Agent mode** (`LLM_AGENT_LOOP=true` with OpenAI/Groq): `decide <-> act` loop, phir `report`. Model fail ho ya budget khatam ho to `collect -> analyze -> report` fallback.

Model sirf agla fixed read-only tool chunta hai; query ya target nahi likhta. Har `decide`/`act` step ke baad state save hoti hai, isliye crash ke baad naya attempt wahin se chalta hai aur sirf beech mein ruki call repeat hoti hai.

**Collect:** fixture mode synthetic scenario use karta hai. Live mode Prometheus, selected logs backend aur configured trace/change/infrastructure adapters query karta hai. Runbooks/history add hote hain. Evidence redact/truncate hota hai and aggregate context budget mein select hota hai. Failures explicit limitations bante hain.

**Analyze:** baseline signatures match karta hai. Model mode redacted evidence structured endpoint ko bhejta hai. Invalid schema/citations, conflicting citation roles, provider errors ya exhausted budgets safe abstention de sakte hain. Optional decision adapter sufficiency assess karta hai; action authorize nahi karta.

**Report:** typed report, actual evidence IDs, usage and limitations save hote hain. `Store.finish()` report aur optional outbox ek transaction mein persist karta hai.

LangGraph stage execution organize karta hai. PostgreSQL queue aur application-owned checkpoints durability provide karte hain. Graph library khud exactly-once processing provide nahi karti.

## 7. AI kahan hai, rules kahan hain?

| Analyst | Behavior |
| --- | --- |
| `deterministic` | Known signatures; missing/conflicting signals par abstention; no LLM call |
| `ollama`, `vllm`, `custom_endpoint` | Operator-configured compatible structured chat endpoint |
| `openai` | Responses adapter with strict output schema; explicit external credential |
| Optional Jev | Evidence-sufficiency decision; execution authority nahi |

Local model identifier internal compatibility field `openai_model` mein rehta hai. Actual local destination `INFERENCE_URL` hai; field name ka matlab OpenAI call nahi hai. Paid fallback nahi hai.

`INSTRUCTIONS` telemetry ko untrusted data declare karta hai. Prompt alone security boundary nahi: fixed operations, configured destinations, roles, network bounds aur separate executor authority restrict karte hain.

Valid JSON ka matlab correct diagnosis nahi. Citation ID exist karna aur cited observation se cause prove hona alag checks hain.

## 8. Console flow

Browser backend bearer token hold nahi karta. Login route password verify karke signed HTTP-only cookie set karta hai. Named accounts scrypt password hashes use karte hain.

Browser `/api/backend/...` call karta hai. Next server session, method/path allowlist aur mutation origin check karta hai; server token attach karke FastAPI ko call karta hai. Backend role aur service/environment grants enforce karta hai.

| Frontend file | Role |
| --- | --- |
| `app/(console)/layout.tsx`, `components/app-shell.tsx` | Navigation and header; they stay while the screen changes |
| `app/(console)/[...page]/page.tsx`, `components/console-page.tsx` | URL -> console screen |
| `app/page.tsx` | Home page, or a redirect into the console |
| `components/workspace.tsx` | Overview, incidents and investigation controls |
| `components/report.tsx` | Report/evidence/tool/audit/review UI |
| `components/decision.tsx` | Fix options, approve and reject |
| `components/configuration.tsx` | Analyst and connector screens |
| `components/operations.tsx` | History/activity/operations screens |
| `components/analysis.tsx` | Benchmarks and observed dependencies |
| `components/shared.tsx` | Reusable UI states and data hook |
| `lib/api-client.ts`, `lib/schemas.ts` | Fetch helpers and runtime Zod contracts |
| `lib/auth.ts`, `lib/accounts.ts` | Signed sessions and account/password handling |
| `lib/proxy-policy.ts` | Explicit browser method/path allowlist |
| `proxy.ts` | Har page ka naya script nonce (CSP) aur demo rate limit |
| `app/themes.css`, `lib/themes.ts`, `components/theme-picker.tsx` | Colour themes aur unka cookie |
| `components/landing.tsx`, `components/plan-cards.tsx`, `components/legal.tsx` | Public home, pricing aur legal pages |
| `components/account.tsx`, `app/api/account/route.ts` | Member ka plan, usage, password aur workspace delete |
| `app/api/session/route.ts` | Login/logout and process-local throttle |
| `app/api/backend/[...path]/route.ts` | Authenticated server-side API proxy |

Login throttle process-local hai; distributed protection nahi. Named installation accounts aur separate static approval tokens enterprise SSO/multi-tenancy nahi hain.

## 9. Baaki Python modules ka map

| Modules | Purpose |
| --- | --- |
| `incidents.py`, `database.py` | Incident repository/schemas and pool factory |
| `safety.py`, `accounts.py`, `rate_limits.py` | Redaction, URL/auth/budget policy, named scopes, shared admission |
| `workspaces.py`, `billing.py`, `plans.json` | Hosted workspaces, plan limits aur Razorpay subscriptions |
| `migrate.py`, `bootstrap.py`, `launch.py` | Schema migration, private local setup, API launcher |
| `demo.py`, `lab.py`, `cli.py` | Separate sample service, traffic/fault controls and developer client |
| `notifications.py` | Outbox and Slack MCP / SES adapters |
| `remediation.py`, `executor.py` | Proposals/approvals and separate demo-only executor |
| `maintenance.py`, `backup.py` | Retention and snapshot restore rehearsal |
| `telemetry.py` | HTTP/workflow metrics and optional spans |
| `evaluate.py`, `scenarios.py` | Thirty synthetic variants and evaluation |
| `replay.py` | Historical replay using operator-configured command adapters |
| `optimization_evaluate.py` | Paired CPU/latency/test/remediation/rollback evidence evaluator |
| `benchmarks.py` | Validate/import summaries; browser cannot execute adapters |
| `dependencies.py` | Edges from actual trace parent/child IDs |
| `otel_stack.py`, `otel_faults.py` | Pinned Astronomy Shop configuration and fault proxy |
| `otel_testing.py`, `otel_benchmark.py` | Scenario harness, acceptance, human scoring and summaries |
| `__init__.py` | Package boundary |

## 10. Supporting folders

| Path | Meaning |
| --- | --- |
| `tests/` | Unit, contract, adversarial and PostgreSQL integration tests |
| `web/tests/flows/` | Browser flows with controlled data boundaries |
| `web/tests/hosted/` | Hosted product: real API/database, stand-in payments |
| `web/tests/live/` | Actual browser/API/worker/database check |
| `web/tests/demo/` | Deliberately paced captioned recording |
| `infra/` | Compose, observability configs, runtime grants, Kubernetes templates |
| `examples/` | Webhook, replay and optimization/review input formats |
| `ai_sre_agent/runbooks/` | Canonical bundled Markdown runbooks |
| `scripts/` | Acceptance, local-model, smoke/load/package/dependency utilities |
| `docs/`, `.github/` | Guides/verification history and CI/contribution templates |
| `.env.example` | Public config template; actual `.env` private hai |
| `.demo/`, `.otel-test/` | Private credentials/logs/lab state; in-use state preserve karo |
| `artifacts/` | Generated recordings/reports/results, ignored by Git |
| `dist/`, `*.egg-info`, caches | Rebuildable outputs |
| `output/` | Existing presentation assets, application runtime nahi |

Root `docker-compose.yml` original database workflow ke liye hai. `infra/compose.yml` complete lab hai. `main.py` backward-compatible entrypoint hai. In files ko sirf old-looking hone ke basis par remove mat karo.

## 11. Debugging map

| Symptom | First checks |
| --- | --- |
| `/ready` fails | DB host/port and migration version/checksum |
| Queued forever | Worker process, mode, heartbeat, claim eligibility |
| Missing logs | Backend URL, service/environment labels and query window |
| Local model timeout | Model loaded? CPU/memory? Model timeout and remaining total deadline |
| Model becomes abstention | Schema/citations, `model.*` timeline and limitations |
| Console 401/403 | Session/account file, origin, allowlist and backend scope |
| Duplicate alerts | Fingerprint + occurrence start and transaction/index behavior |
| Old worker cannot finish | `Store.fence()`: token, status, expiry |
| Accepted notification missing | Provider correlation and delivery relay; acceptance != delivery |

## 12. Apni understanding check karo

Without notes, one incident browser click se SQL row, worker claim aur rendered report tak explain karo. Worker stop karke work enqueue karo; restart ke baad explain karo accepted work durable kyun hai. Missing-evidence case dikhao aur explain karo abstention useful kyun hai.

Phir [interview guide](interview-guide.md) padho. Answers ratne ke bajay relevant file mein mechanism verify karo. Apna contribution aur AI assistance honestly describe karo.

## 13. Terms ko simple language mein samjho

| Term | Meaning in this project |
| --- | --- |
| SRE | Software aur operational practices se service reliability improve karna |
| Incident | Service ka operational issue; ek alert ya investigation ke barabar nahi |
| Telemetry | Running system ke recorded observations: metrics, logs, traces |
| OTLP / OpenTelemetry | Instrumented services se standardized telemetry export ka ecosystem/protocol |
| Evidence provenance | Observation kahan se, kis query se, kab aayi aur kis resource ki hai |
| Hypothesis | Evidence se supported candidate explanation; verified cause necessarily nahi |
| Abstention | Available evidence se cause responsibly establish nahi hua |
| Durable queue | Work process memory ke bajay persistent database mein accepted hai |
| Lease | Job process karne ki time-limited ownership |
| Fencing | Expired owner ko newer owner's state overwrite karne se rokna |
| Idempotency | Repeated logical request se intended effect unnecessarily repeat na hona |
| Backpressure | Capacity bound par new work reject/defer karna rather than unlimited backlog |
| Checkpoint | Completed stage ka saved result, restart par reuse ke liye |
| Outbox | Main data transaction ke saath deferred delivery intent persist karna |
| Runtime schema | Real incoming data ko validate karna; compiler-only type se different |
| Least privilege | Component ko sirf required permissions dena |

## 14. Three exercises with expected behavior

**Duplicate webhook:** same occurrence payload twice bhejo. Expect same incident identity and only one active investigation. `Store.ingest_alerts`, enqueue locks aur partial unique index inspect karo. `startsAt` change karne par new occurrence distinct ho sakti hai.

**Missing telemetry:** dedicated test configuration mein logs backend unavailable karo. Expect explicit collection limitation and possibly insufficient evidence, fabricated log lines nahi. Shared running installation ki URL silently change karne ke bajay isolated configuration use karo.

**Model returns unknown citation:** existing regression test dekho. Provider output actual evidence IDs se match nahi karta toh normal report generation us unsupported claim ko preserve nahi karti. Expected result safe insufficient-evidence report with model validation limitation hai.

In exercises ko review karte waqt frontend symptom, API response, database state aur worker timeline ko saath correlate karo. Sirf UI text change hona backend persistence prove nahi karta.
