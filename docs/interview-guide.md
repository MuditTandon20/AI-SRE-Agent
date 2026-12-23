# AI SRE Agent: 100 interview questions with answers

Answers Hinglish mein hain so mechanisms samajh aayein. Interview mein apni language use karo, relevant code dikhao, aur verified result hi quote karo. Fresh test/model/demo results [code review](code-review.md) mein hain. Yeh broad preparation list hai; every possible interviewer question predict nahi kiya ja sakta.

## Project understanding and ownership

### 1. Project ko 60 seconds mein explain karo.

“AI SRE Agent ek self-hosted incident investigation platform hai. Alert ko PostgreSQL mein persist karke separate worker bounded metrics, logs aur traces collect karta hai. Deterministic ya configured model analyst evidence-linked hypotheses deta hai, aur engineer console mein evidence, limitations aur review inspect karta hai. Main reliability, validation aur explicit uncertainty ko central rakhta hoon; production remediation supported nahi hai.”

### 2. Kaunsi problem solve hoti hai?

Alert aane ke baad engineers multiple telemetry systems se context collect karte hain. Project collection, provenance aur review ko one workflow mein organize karta hai. Actual investigation-time improvement abhi independently measure nahi hua, isliye quantified time-saving claim nahi karunga.

### 3. Normal chatbot se different kaise hai?

Chatbot mostly prompt/response hota hai. Yahan durable accepted work, configured read operations, persisted evidence, budgets, checkpoints, validation, role checks aur review history hain. Model workflow ka bounded component hai.

### 4. Isse “agent” kyun bolte ho?

System incident ke liye orchestration aur evidence collection perform karta hai. Default graph fixed collect/analyze/report pipeline hai. Agent mode (OpenAI/Groq) mein model har turn par agla read-only evidence tool chunta hai, fixed budgets ke andar; multi-agent investigation nahi. Broad agent label ke saath actual control flow explicitly explain karunga.

### 5. Kya already working hai?

API, console, PostgreSQL queue, worker, telemetry adapters, structured reports, reviews, local inference adapters, role scopes, benchmarks aur restore tooling implemented hain. Tested behavior aur optional adapter contract ko live external acceptance se separate rakhunga. Current status document aur fresh artifacts evidence hain.

### 6. Kya production ready hai?

Abhi nahi. Held-out diagnostic quality, repeated live scenario acceptance, clean cluster deployment, broader load/security evidence aur external trials remaining hain. Local end-to-end success useful evidence hai, complete production guarantee nahi.

### 7. Tumhara strongest engineering decision kya hai?

Accepted work ko request lifecycle se separate karke PostgreSQL queue mein durable banana. Isse API fast acceptance de sakti hai aur worker recovery/state inspectable rehte hain. Cost: queue semantics, lease fencing aur backpressure carefully implement karne padte hain.

### 8. Sabse difficult bug kya tha?

Actual encountered bug choose karunga: collector timestamps ki nanosecond precision, non-finite Prometheus samples ko valid baseline samajhna, ya local model ka connector timeout inherit karna. Symptom, root cause, regression check aur fix explain karunga. Fictional incident apna experience bolkar present nahi karunga.

### 9. AI coding assistance use ki?

Honest answer: “Haan, assistance use hui. Meri responsibility architecture understand karna, generated changes review karna, behavior reproduce karna aur limitations explain karna hai.” Jo code explain nahi kar sakta uska independent authorship claim nahi karunga. Apna exact contribution personal history ke hisaab se describe karunga.

### 10. Aur kya improve karoge?

Pehle held-out quality cases aur repeated live acceptance. Phir measured bottlenecks ke basis par store/connector modules split, provider scheduling aur deployment hardening. Sirf tool count badhana ya unnecessary framework add karna priority nahi.

## Architecture and API design

### 11. Major components kya hain?

Next.js console -> server-side proxy -> FastAPI -> PostgreSQL. Separate worker queue claim karke telemetry aur selected analyst call karta hai. Optional notification dispatcher aur separately credentialed demo executor alag authority boundaries hain.

### 12. FastAPI kyun?

Typed request validation, generated OpenAPI aur Python ecosystem fit. Existing backend Python tha, so extra language/service boundary ki need nahi thi. Framework choice reliability provide nahi karti; database transactions aur workflow policy separately implemented hain.

### 13. API aur worker separate kyun?

Inference/network work slow ho sakta hai. Request thread ko long investigation se tie karne ke bajay API accepted ID return karti hai; worker independently process/restart/scale ho sakta hai. Database accepted work retain karta hai.

### 14. Next.js console kyun?

UI plus server-side authenticated proxy ek application mein milte hain. Backend bearer token browser se hidden rehta hai. Trade-off: extra proxy hop aur separate console deployment/session configuration.

### 15. `main.py` sirf few lines kyun hai?

Backward-compatible `uvicorn main:app` entrypoint preserve karta hai. Actual app factory package mein hai. Entrypoint thin rakhne se tests alternate settings/pool inject kar sakte hain.

### 16. App factory aur lifespan ka benefit?

Import ke time DB connection side effect avoid hota hai. Startup/shutdown par resources initialize/close hote hain. Tests isolated app instances aur fake/real pool choose kar sakte hain.

### 17. Sync handlers aur async code mix kyun?

Database driver usage sync hai; normal `def` handlers thread pool mein execute hote hain. Middleware se blocking operations explicit thread offload use karte hain. Blocking I/O ko directly event loop par run karna concurrent requests stall kar sakta hai.

### 18. `/health` aur `/ready` mein difference?

Health process liveness hai. Readiness DB/schema availability check karti hai. Neither endpoint alone proves model or all connectors healthy; unke diagnostics separate hain.

### 19. Incident aur investigation separate entities kyun?

Incident operational problem hai. Investigation us problem ka ek assessment run hai; same incident ke multiple terminal runs ho sakte hain. Completed report ka matlab service recovered ya incident resolved nahi.

### 20. HTTP 202 kyun?

Investigation durable queue mein accepted hai, processing complete nahi. Client investigation ID se status poll karta hai. Completion se pehle report endpoint report unavailable return kar sakta hai.

### 21. Input validation kahan hoti hai?

Pydantic API schemas, settings models aur report/evidence models server par enforce hote hain. Console Zod schema se runtime response validate karta hai. Frontend TypeScript alone network input validate nahi karta.

### 22. Error response mein raw exception kyun nahi?

Provider/database exception URLs, credentials ya operational details carry kar sakti hai. User response sanitized category/message deta hai; private operational logs debugging support karte hain. Error category preserve karna useful hai, secret-bearing raw text persist karna risky hai.

## Database, queue and recovery

### 23. PostgreSQL queue kyun, Redis/Celery kyun nahi?

Incidents aur queue same database mein hone se transactional acceptance simple hai aur extra broker dependency nahi chahiye. Small self-hosted deployment ke liye useful trade-off. High throughput par lock contention/DB load measure karke dedicated broker consider karunga.

### 24. Atomic acceptance ka matlab?

Webhook occurrence, incident creation aur enqueue transactionally commit hote hain; halfway failure par partial accepted work commit nahi hota. Manual incident creation and later investigation start separate API calls hain, unhe one transaction claim nahi karunga.

### 25. Two workers same job claim kar sakte hain?

Claim query eligible row lock karke `SKIP LOCKED` use karti hai. Atomic update fresh lease token assign karta hai. Lease expire hone par replacement attempt possible hai; fencing old worker ke writes reject karti hai.

### 26. `FOR UPDATE SKIP LOCKED` explain karo.

`FOR UPDATE` selected rows lock karta hai. `SKIP LOCKED` another transaction ke locked rows ignore karke available work leta hai. Useful queue pattern hai, lekin global fairness/strict FIFO guarantee nahi.

### 27. Lease kya hai?

Time-limited processing ownership. Worker crash par lease expire hoti hai aur another worker eligible job reclaim kar sakta hai. Lease 30 seconds ki hai aur zinda worker har 10 seconds par renew karta hai, lekin investigation deadline ke 30 seconds baad tak hi; hung worker ko unlimited ownership nahi milti.

### 28. Lease token ki need kyun, timestamp enough nahi?

Old worker network delay ke baad resume ho sakta hai while new attempt already running ho. Unique token current owner distinguish karta hai. Token, running status aur expiry verify karke stale checkpoint/report writes fence hote hain.

### 29. Fencing check aur write transaction mein kyun?

Separate check aur later write ke beech ownership change ho sakta hai. Row lock held transaction mein validation/write karne se that race prevent hoti hai. `Store.fence()` is boundary ka key part hai.

### 30. Worker model call ke baad crash ho toh?

If analysis checkpoint saved tha, reuse possible hai. Agar response aaya but checkpoint save nahi hua, call repeat ho sakti hai and external compute/billing duplicate ho sakta hai. Persisted reservation call budget reset hone se rokta hai, exactly-once billing guarantee nahi deta.

### 31. Checkpointing kis granularity par hai?

Completed collect/analyze stages, aur agent loop mein har `decide`/`act` step. Crash ke baad evidence aur transcript wapas milte hain; sirf interrupted call repeat hoti hai aur budget mein dobara count hoti hai. Mid-stream provider response ya arbitrary Python instruction se resume nahi hota. PostgreSQL checkpoint writes same lease policy follow karte hain.

### 32. Crash recovery ki current limitation?

Overall deadline original `started_at` se count hoti hai. Crash hui job lagbhag 30 seconds mein claimable hoti hai, isliye chhota crash recover ho sakta hai. Long outage ke baad ownership reclaim ho sakta hai but useful execution budget already expire ho sakta hai. Recovery ka matlab har outage ke baad successful report guaranteed nahi.

### 33. Cancellation kaise work karti hai?

Investigation status/token invalidate hota hai; future fenced writes fail. Already in-flight external HTTP request necessarily immediately stop nahi hoti. UI cancelled state aur external request cancellation ko same guarantee mat samjho.

### 34. Duplicate alerts kaise handle hote hain?

Fingerprint aur occurrence start identity repeat delivery distinguish karte hain. Transaction/advisory lock same occurrence ke concurrent inserts coordinate karte hain. New occurrence same fingerprint ke saath distinct incident create kar sakti hai.

### 35. One active run invariant kahan enforce hai?

Application enqueue check ke saath database partial unique index queued/running rows par enforce hota hai. Database constraint concurrency mein last line of defense hai. Terminal old run ke baad new investigation allowed hai.

### 36. Backpressure kya hai?

Configured active queue bound exceed ho toh API new work reject karti hai rather than unbounded growth accept karna. Existing accepted work durable rehta hai. Bound concurrency race se bypass na ho isliye enqueue coordination necessary hai.

### 37. Advisory lock aur row lock mein difference?

Row lock actual selected database row protect karta hai. Advisory lock application-defined logical operation coordinate karta hai, including cases where target row abhi exist nahi karta. Lock ordering consistent rakhna deadlock avoidance ke liye important hai.

### 38. Global enqueue lock ka downside?

Different incidents ka enqueue bhi serialize ho sakta hai. Small deployment mein simple queue bound/deduplication reasonable hai. High ingestion par throughput measure karke admission strategy redesign karunga.

### 39. Migration checksums kyun?

Already-applied SQL silently change ho toh two installations same version naam ke under different schema rakh sakte hain. Checksum mismatch explicit failure deta hai. Applied migration edit karne ke bajay new version add karna safer hai.

### 40. SQL injection kaise avoid ki?

User values bind parameters ke through pass hote hain. Dynamic identifiers ki cases mein `psycopg.sql.Identifier` use hota hai. Internal fixed fragments ko arbitrary user query strings se substitute nahi kiya jaata.

### 41. Connection pooling kyun?

Every request ke liye fresh database connection expensive hai. Bounded pool reuse aur connection count control karta hai. Too-small pool concurrency timeouts de sakta hai; too-large pool DB overwhelm kar sakta hai, so load evidence matters.

### 42. Backup success kaise prove karte ho?

Consistent snapshot export, restore into newly generated database, schema validation aur every table row-count/hash compare. Dump command exit zero alone enough nahi. Grants/ownership restore `--no-owner --no-acl` ke baad separately reapply karne padte hain.

## Models, evidence and evaluation

### 43. LangGraph kyun use kiya?

Agent mode ke liye: `decide` ke baad teen raaste hain (tool chalao, report banao, ya rules fallback), `act` se wapas loop hai, aur crash ke baad graph beech ke step se start ho sakta hai. Conditional edges yeh routing explicit rakhte hain. Default pipeline linear hai; uske liye ordinary functions kaafi hote, aur loop bhi while-loop se ban sakta tha. LangGraph ka checkpointer use nahi kiya: checkpoints PostgreSQL mein lease check ke saath save hote hain, taaki purana worker naye attempt ka state overwrite na kare. Human approval graph ka hissa nahi, alag API hai, kyunki investigation read-only hai.

### 44. Exact graph kya hai?

Default: `START -> collect -> analyze -> report -> END`. Agent mode: `START -> decide <-> act`, phir `decide -> report`, ya model fail/budget khatam hone par `decide -> collect -> analyze -> report`. Specialist subagents nahi hain. Model tool chunta hai, query ya target nahi.

### 45. Default model kaunsa hai?

Default LLM nahi, deterministic signature baseline hai. Recognized current log/trace/infrastructure signatures se candidate cause banata hai; ambiguous/conflicting input par abstain karta hai. UI/report baseline mode disclose karte hain.

### 46. Local inference kaise integrate hoti hai?

Compatible provider operator-configured `/v1/chat/completions` endpoint use karta hai with JSON schema. `LLM_PROVIDER`, `INFERENCE_URL` aur selected model determine routing. Paid external fallback implemented nahi.

### 47. `OPENAI_MODEL` local model ke liye kyun?

Existing configuration field backward compatibility ke liye reuse hua. Actual provider/destination routing separate hai, so local request OpenAI par nahi jaati. Future cleanup neutral model-field alias introduce kar sakta hai with migration/deprecation path.

### 48. Structured output hallucinations solve karta hai?

Nahi. Schema correct format enforce karti hai, factual correctness nahi. Report confidence qualitative/uncalibrated hai; evidence support aur causal validity independently assess karni padti hai.

### 49. Citation validation kya checks karti hai?

Evidence IDs actual retrieved items mein exist karte hain; duplicates/unknown references invalid hain. Supporting evidence mein current operational observation chahiye, aur same hypothesis ka same evidence support aur contradict dono nahi ho sakta. Semantic causal support automated ID check se prove nahi hota.

### 50. Insufficient evidence useful kyun?

Missing/conflicting signals par fabricated certainty se better explicit abstention hai. Engineer ko missing measurements aur next steps milte hain. Validation contradictory output—abstention ke saath causal hypotheses—reject karti hai.

### 51. Runbook ko evidence kyun nahi maante?

Runbook general historical knowledge hai; current service mein specific failure prove nahi karta. Current hypothesis ko logs/metrics/traces/infrastructure observation support karna chahiye. History bhi explicitly unverified context hai.

### 52. RAG use hua hai?

Bounded keyword retrieval runbooks aur explicitly archived scoped historical reports se hota hai. Embeddings/vector database current implementation ka required component nahi. Vector search tab add karunga jab evaluated retrieval benefit mile.

### 53. Prompt injection kaise handle karte ho?

Telemetry/runbooks ko untrusted data treat karte hain and prompt mein bhi state karte hain. Stronger boundary fixed read operations, operator-configured URLs, no executable model tools, least privilege aur output validation hai. Prompt statement alone security solution nahi.

### 54. Context window kaise bound hota hai?

Per-item truncation, aggregate evidence character budget, provider input bound aur output-token bound use hote hain. Multiple evidence kinds round-robin selection se representation retain karte hain. Truncation explicit limitation hai; unlimited completeness claim nahi.

### 55. Timeouts aur budgets ka difference?

Timeout individual operation ko time bound deta hai. Overall deadline whole investigation ko; persisted call counters number of allowed tool/model attempts bound karte hain. Model timeout telemetry timeout se separate hai, but remaining total budget se clamp hota hai.

### 56. Provider rate limit kaise shared hai?

API diagnostics aur workers same PostgreSQL fixed-window counter atomically reserve karte hain, database clock use hota hai. Per-provider buckets hain. Token-per-minute scheduler, distributed concurrency scheduler aur standalone evaluator admission current scope mein nahi.

### 57. Provider selection run ke beech change ho toh?

Queued investigation provider/model snapshot save karti hai. Worker accepted snapshot use karta hai, latest UI selection nahi. Credentials endpoint deployment configuration se aate hain; snapshot complete runtime-environment immutability guarantee nahi.

### 58. Model failure par kya hota hai?

Timeout, refusal, invalid JSON/citations jaisi expected provider failures explicit model limitation aur insufficient-evidence assessment de sakti hain. Unhandled infrastructural failures job failure/retry policy follow karti hain. Silent paid fallback nahi.

### 59. Thirty-case benchmark kya prove karta hai?

Known synthetic signature variants aur abstention behavior ka regression contract. It does not prove held-out production diagnostic accuracy. Denominator, dataset hash, provenance aur limitations result ke saath report hote hain.

### 60. Real quality kaise evaluate karoge?

Freeze held-out incident set with ground truth, independent human causal-support rubric and missing/conflicting evidence variants. Measure diagnostic accuracy, correct abstention, causal support, latency and manually comparable investigation time. Prompts tune karne ke liye test set reuse nahi karunga.

### 61. Top-1 accuracy enough hai?

Nahi. Correct abstention, unsupported-claim frequency, citation/causal quality aur partial-evidence behavior matter karte hain. Easy positive cases ka high score unsafe confident errors hide kar sakta hai.

### 62. Manual MTTI baseline kaise establish karoge?

Same evidence/workload, defined start/end timestamps, comparable engineer experience aur repeated cases use karunga. Agent receipt-to-actionable-report timing engineer investigation timing se fairly compare karunga. Existing synthetic timings se productivity improvement infer nahi karunga.

### 63. Cost null kyun, zero kyun nahi?

Unmeasured cost unknown hai. Local inference electricity/hardware consume karti hai; external usage ko verified prices se map karna padta hai. Missing measurement ko zero display karna misleading hoga.

### 64. Replay harness kya karta hai?

Same frozen historical incident/tool fixtures configured models ko repeat karta hai, bounded turns/tool calls and comparable summaries ke saath. Command adapters trusted operator configuration hain; incident input arbitrary shell command select nahi kar sakta. Replay results production execution acceptance nahi.

### 65. Optimization evaluator agent ko faster banata hai?

Khud changes ya load tests execute nahi karta; recorded paired measurements evaluate karta hai. CPU/request, p95, regression results, remediation review aur rollback drills compare hote hain. Example invented values measured improvement nahi hain.

### 66. Real local-model run kya prove karega?

Actual local endpoint call, live lab metrics/logs, structured report persistence aur observed lab recovery. One controlled case broad accuracy prove nahi karega. Result aur independent diagnostic judgment separately report karunga.

## Observability and integrations

### 67. Metrics, logs aur traces ka difference?

Metrics aggregated numeric behavior dikhate hain, logs individual recorded events, traces request path/span relationships. Example: increased 503 rate, acquisition timeout event, aur affected checkout dependency path. Correlation causation ka automatic proof nahi.

### 68. Prometheus connector arbitrary queries generate karta hai?

Nahi. Configured service/profile ke reviewed query templates aur bounded time windows use hote hain. External installation ko compatible metric labels/names chahiye ya connector adaptation. Model ko unrestricted PromQL generation nahi di gayi.

### 69. Loki/OpenSearch aur Tempo/Jaeger support kaise hai?

Logs/traces backend settings adapter select karte hain. Each adapter fixed configured destination, bounded read contract aur provenance return karta hai. Contract tests se every real installation/access permission verified nahi ho jaati.

### 70. Connector unavailable ho toh?

Expected read failure missing evidence limitation ban sakti hai while other sources proceed within budget. Result partial ya insufficient-evidence ho sakta hai. Nonempty response automatically useful/finite evidence prove nahi karta.

### 71. NaN metrics important bug kyun hain?

Prometheus series exist kar sakti hai but samples NaN/non-finite ya no traffic hon. Aise data ko healthy baseline bolne se fault/recovery falsely pass ho sakti hai. OTEL acceptance finite relevant samples and positive traffic verify karti hai.

### 72. Dependency graph kaise banta hai?

Same trace ke parent/child span IDs ko service identity se map karke cross-service edges bante hain. Evidence IDs retain hote hain. Missing/truncated samples incomplete topology de sakte hain; static invented map nahi dikhaya jaata.

### 73. GitHub recent commit se root cause confirm hota hai?

Nahi. Recent change temporal context hai. Deployment timing, affected code path, signals aur control cases se corroboration chahiye; coincidental change ko cause declare nahi karunga.

### 74. Kubernetes connector ki permissions?

Configured namespace ke bounded pod get/list context. Cluster-admin ya arbitrary mutations required nahi. Actual installation access/RBAC acceptance separate hai.

### 75. Agent khud observable kaise hai?

HTTP/workflow metrics, worker heartbeat, tool/model activity, evidence IDs, attempts aur timeline events available hain. Optional workflow spans collection/analyze/report stages expose karte hain. Metrics route labels bounded templates use karte hain to avoid unbounded cardinality.

### 76. Notifications ke liye outbox kyun?

Report save ho aur process send se pehle crash kare toh direct notification loss ho sakti hai. Same transaction mein outbox item create karne se durable send intent retain hota hai. Dispatcher leases/retries separately process karta hai.

### 77. Accepted aur delivered different kyun?

Provider ne send accept kiya, destination ne receive kiya necessarily nahi. Explicit authenticated delivery correlation event state update karta hai. Exactly-once external send shared DB transaction ke bina promise nahi kiya gaya.

## Security and permissions

### 78. Browser ko backend API token kyun nahi diya?

Server-side proxy token deployment/account files se attach karta hai. Browser signed session use karta hai, backend credential JavaScript bundle mein embed nahi hota. XSS/session compromise risk still consider karna padta hai.

### 79. Session encrypted hai?

Session payload signed HMAC se protected hai, encrypted nahi. It contains subject/expiry, not backend secret. HTTP-only cookie, expiry validation, same-site policy aur deployment HTTPS configuration separately matter karte hain.

### 80. CSRF defense kya hai?

Mutation proxy/login requests expected Origin aur cross-site metadata check karte hain; session cookie same-site strict hai. Server method/path allowlist additional boundary hai. Production origin correctly configure karna zaroori hai.

### 81. Authentication aur authorization difference?

Authentication identity establish karti hai; authorization permitted action/service/environment decide karti hai. Valid operator token ka matlab every scope/admin action permission nahi. Backend enforces actual grants even if UI button visible ho.

### 82. Viewer/operator/admin roles?

Viewer read-only; operator allowed scoped investigation/review operations; admin installation configuration changes kar sakta hai. Scoped installation-wide operations without scoped implementation fail closed. Approval/delivery credentials separate static roles hain.

### 83. Account revoke hone par active session?

Proxy account file re-read karta hai, and backend named credential/disabled state verify karta hai. Removed console account ya disabled API account next request deny kar sakta hai. Cookie expiry ka wait karna necessarily required nahi.

### 84. Password storage kaise hai?

Named console accounts salted scrypt hash retain karte hain. Backend file bearer token SHA-256 digest retain karti hai; console-side file backend credential rakhti hai and private mount chahiye. Windows ACLs deployment account tak restrict karne padte hain.

### 85. Login rate limiting production-grade hai?

Current throttle process-wide in-memory hai. Multiple console instances shared state nahi rakhte, and a global limiter legitimate users affect kar sakta hai. Production identity/rate controls dedicated deployment work hain.

### 86. SSRF kaise restrict karte ho?

Connector destinations operator configuration se aate hain, model/browser payload se nahi. URL policy embedded credentials/query fragments reject karti hai; redirects disabled hain. Explicitly configured private observability endpoints allowed hain, so blanket private-IP blocking appropriate nahi.

### 87. Secret redaction complete guarantee hai?

Nahi. Known key names/token patterns redact hote hain, but arbitrary free text mein sensitive data unrecognized form mein ho sakta hai. Least privilege, bounded evidence and explicit external-inference choice still necessary hain.

### 88. Audit log tamper-proof hai?

Application audit history hai with access boundaries, not cryptographically append-only ledger. Database owners can potentially alter stored data. Stronger integrity would need separate immutable storage/signing/verification design and acceptance.

### 89. Model production change execute kar sakta hai?

Investigation model ke paas executable tools ya production write credentials nahi. Separate executor only allowlisted local-demo reset supports karta hai after independently validated approval. Recommendations authority to execute nahi hain.

Report leading cause ke liye up to three fixes bhi dikhati hai, lekin woh `fixes.py` ki reviewed list se aate hain, model se nahi. Engineer console mein approve ya reject karta hai; naam, time aur reason audit log mein jaate hain, execute kuch nahi hota.

### 90. Approval digest kya protect karta hai?

Approval exact immutable action body/digest ko bind karti hai. Body/target/parameters/expiry change ho toh approval invalid hoti hai. Executor independently digest, state, expiry, target and preconditions rechecks karta hai.

Boundary limitation bhi explain karunga: approval endpoints same API database role use karte hain. Compromised API DB credential approval record forge kar sakta hai; digest alone us attacker ko stop nahi karta. Production approval isolation ke liye stronger database/service boundary chahiye.

### 91. Executor crash during action ho toh?

Ambiguous executing state blind retry nahi hoti; external effect ho chuka ho sakta hai. Manual reconciliation needed hai. Successful recorded completed result idempotently return ho sakta hai; arbitrary production rollback implemented nahi.

### 92. Database roles separate kyun?

Migration owner schema change kar sakta hai; runtime API/worker/executor ko narrower grants chahiye. Worker ko executor proposal-write privileges dena unnecessary authority hoga. Templates and isolated grant checks production account provisioning replace nahi karte.

## Testing, delivery and practical follow-ups

### 93. Kaunse test layers hain?

Unit/contract tests schemas, redaction aur adapters test karte hain. PostgreSQL tests transactions, deduplication, leases, budgets and permissions exercise karte hain. Mocked UI flows aur actual browser/API/worker/database runner separate boundaries verify karte hain.

### 94. Mock tests enough kyun nahi?

Mock network contract match kar sakta hai while real DB migration, session proxy, worker process ya runtime config fail ho. End-to-end run integration boundaries verify karta hai. Live external destination/model quality still separate evidence chahiye.

### 95. Tests skipped ho toh kya report karoge?

Passed count ke saath skip count/reason clearly dunga. PostgreSQL URL absent hone par integration tests skip hote hain; unhe passed nahi bolunga. Final review mein actual database-enabled run result quote karunga.

### 96. Scale 10x kaise karoge?

First measure queue age, DB locks/pool waits, provider throughput, connector latency and CPU/memory. Worker concurrency, rate/concurrency scheduling and indexes tune karunga; then enqueue serialization or broker boundary revisit karunga. Architecture diagram alone capacity proof nahi.

### 97. Kubernetes YAML present ho toh deployed bol sakte ho?

Nahi. Templates reviewable configuration hain. Actual cluster apply, secrets/RBAC/network policy, probes, migration/rollback, restore and load checks ke baad supported deployment claim karunga.

### 98. Code cleanliness kaise assess ki?

Lint/format/type/build checks ke saath manual boundary review, meaningful regression tests, duplicate file/reference checks and package inspection. Passing lint good baseline hai, complete maintainability/security proof nahi. Large store/connectors/console/lab modules future decomposition candidates hain.

### 99. Resume par best claim kya hoga?

“Built a self-hosted incident investigation platform with a FastAPI API, PostgreSQL durable queue, LangGraph workflow, evidence-linked reports and a Next.js review console.” Fresh verified counts/results add kar sakte ho with context. Production-proven autonomous remediation ya unmeasured accuracy/time savings claim nahi karunga.

### 100. Interviewer live failure demo maange toh?

Pehle isolated deterministic walkthrough, phir local-model artifact/run show karunga. Agar live dependency fail kare toh actual failing boundary identify karke logs/acceptance status show karunga. Clearly labeled saved recording backup ho sakti hai; use live success ke naam par present nahi karunga.

## Last preparation exercise

Five mechanisms code ke saath explain karo: `Store.claim`, `Store.fence`, persisted `reserve`, workflow collect/analyze checkpoints, and console proxy authorization. Then missing evidence, model timeout and duplicate webhook ke behavior predict karo before running tests. Yeh exercise memorized answers se zyada interview confidence build karegi.
