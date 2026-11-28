# Codebase review and portfolio verification

Review date: 28 November 2026. This report covers the reviewed implementation, including changes that existed before this review. Results describe local validation; they do not assert production deployment or external-provider acceptance. Selected demo assets and a sanitized verification summary accompany the source on GitHub.

## Assessment

The repository has a credible working local application and useful engineering boundaries. Lint/build success alone is not a complete security or maintainability audit. The backend is generally separated into configuration, persistence, orchestration, providers and connectors, while some console/connector/lab modules have grown large enough to deserve later decomposition.

Source/config/document inventory is recorded in ignored `artifacts/codebase-inventory.json`. Review included API/auth/proxy boundaries, queue claims and fencing, persisted budgets, graph stages, evidence/report schemas, provider behavior, connector destinations, migrations, packaging, tests and operational guides. Generated dependencies, model weights, private credentials and original databases were not treated as disposable source.

## Fixed findings

| Finding | Effect before change | Change |
| --- | --- | --- |
| Model calls inherited short telemetry timeout | CPU inference could fail under a connector-sized timeout | Added `MODEL_TIMEOUT_SECONDS`, bounded by remaining workflow/diagnostic budget; direct adapters use the same model setting |
| Contradictory abstention structure was accepted | `insufficient_evidence` could retain causal hypotheses | Analysis schema rejects that combination |
| Supporting and contradicting citation overlap reached final report validation | Invalid output could fail the run instead of producing a safe assessment | Reject overlap during analysis so normal insufficient-evidence handling applies |
| Small local model emitted inconsistent outcome/array combinations | Valid JSON could still violate the analysis invariant | Ollama generation grammar now encodes the two valid outcome shapes; post-generation validation still applies |
| Local token usage counters were over-redacted | `prompt_tokens`/`completion_tokens` disappeared from local-model usage | Preserve nonnegative numeric usage fields and recursively redact allowed detail containers; secret values still redact |
| Source package omitted operational SQL and replay Python example | A source install lacked referenced deployment/example resources | Added `infra/*.sql` and example Python files to manifest; package checks assert these and migration 005 |
| Package verification selected arbitrary matching archive | An old build could be inspected | Select most recently built wheel/source archive |
| Local inference and identity docs contradicted current code | Readers could mistake implemented features for future work | Updated provider guide and roadmap pointers; added current walkthrough and verification links |
| Duplicate example runbooks | Two copies could diverge | Removed three text-identical examples; canonical bundled runbooks remain |
| Obsolete root notes clutter | Root guide described pre-investigation repository | Moved unique historical content into `docs/archive/repository-guide-before-investigation.md` |
| Repeated environment setting | Duplicate provider-limit declaration obscured configuration | Kept one public declaration in `.env.example` |

Generated cache directories were identified (~750 MiB across npm/Next.js/Python caches), but automatic approval review blocked their recursive deletion. They were preserved. Runtime dependencies, private lab state, recordings, original databases and existing presentation assets were also preserved.

The two report-integrity cases and timeout boundary have meaningful regression coverage. The demo recorder and local-model experiment exercise actual process boundaries rather than returning mocked success.

## Fresh verification

| Check | Result |
| --- | --- |
| Python lint / formatting | Passed |
| Installed Python dependency consistency | Passed |
| PostgreSQL-enabled Python suite | **163 passed; no skips** in the final idle-inference run |
| Console TypeScript / ESLint | Passed |
| Console security unit tests | **7 passed** |
| Console production build | Passed |
| Browser UI flows | **4 passed** against a real Next.js server with controlled API fixtures |
| Captioned browser demo + review | Passed against actual API/worker/PostgreSQL; **3 minutes 20 seconds**, 1440×900 WebM |
| Snapshot restore / local read load | Passed; **1,000/1,000** authenticated reads at concurrency 8, p50 **113 ms**, p95 **265 ms** |
| Current wheel/source package inspection | Passed; source-only staging excluded generated dependency/build trees; SQL grants, replay example and migration 005 included |
| Actual local-model live-telemetry investigation | Final Ollama `qwen2.5:1.5b` pipeline passed in **28.766 seconds** with a valid `insufficient_evidence` response; diagnosis-quality findings below. The 3B exploratory run failed model validation |

The first database run on the busy host failed with pool/statement timeouts, and an initial temporary database startup failed. Those are retained as failures in private/generated logs. Successful database-enabled reruns followed temporary shutdown of this project's heavy Astronomy Shop test containers, with their volumes preserved. Other projects were left running. This is environment-specific local evidence, not a production throughput claim.

## Local-model findings

The first `qwen2.5:1.5b` full run reached real inference but was rejected by analysis validation. Subsequent adapter diagnostics exposed repetitive/truncated output and contradictory outcome/array combinations. Failed full-run evidence remains under `artifacts/local-model-*-attempt-1.*`; private raw diagnostic responses remain under `.demo/model-output-*.json`.

After the grammar fix, a fresh full 1.5B run passed: **8/8** healthy control responses, **259 HTTP 503s** under real two-connection pool contention, **1 metrics + 8 log + 2 runbook** evidence records, a persisted model report in **125.547 seconds**, and **8/8** healthy responses after reset. The record is `artifacts/local-model-verification-qwen-1.5b.json` with matching JSON/Markdown report files.

This is a pipeline success with a diagnostic-quality concern: the model recognized pool contention but added an unsupported **configuration change** attribution and high confidence. No such change was established by the retrieved evidence. Its contradictory-evidence list also needs semantic review. Valid schema/IDs did not prevent those weaknesses, so this case must not be advertised as a correct verified root-cause diagnosis. The report retains that output, and the review documents it rather than silently rewriting it.

These exploratory attempts changed prompts/schema and evidence sizes. They are not a controlled model comparison or an independently scored accuracy benchmark. Local-model inference used no paid fallback.

The exploratory `qwen2.5:3b` run returned an explicit model-validation limitation after **155.734 seconds** and did not pass pipeline acceptance. Its failed summary/report remain under `artifacts/local-model-*-qwen-3b.*`. A larger model was not automatically more reliable within this hardware/context/output budget. A final 1.5B rerun exercises the bounded four-line log sample and corrected usage counters; its result is retained in the default artifact filenames.

The final 1.5B rerun **passed pipeline acceptance**: 8 healthy control responses, 270 observed 503s during contention, 1 metrics + 3 log + 2 runbook evidence records, and 8 healthy responses after reset. Its real model response completed in the persisted report after **28.766 seconds**, with **1,858 prompt / 186 completion tokens** preserved. It chose `insufficient_evidence`, so no successful causal diagnosis is claimed. These checks verify actual inference, validation, persistence and lab recovery; the small model still needs independent quality evaluation.

## Remaining engineering debt and acceptance gates

- `otel_testing.py` (~987 lines), `console.py` (~571), `connectors.py` (~475) and `store.py` (~376) are decomposition candidates. Prefer measured, separately reviewable refactors over a broad rewrite mixed into demo work.
- Several boundaries use dynamic dictionaries and `Any`; stronger typed repository/protocol contracts could improve static checking. Python lint here is not a whole-program type proof.
- Fixed-window provider request caps do not schedule tokens/concurrency. A global enqueue advisory lock can become an ingestion bottleneck.
- Recovery retains the original investigation deadline; an expired total budget cannot promise successful post-outage completion. In-flight external calls may repeat across crash/checkpoint windows.
- Process-local login throttling, file-managed identities, deployment-managed secrets and static approver/delivery roles are installation features, not enterprise SSO or multi-tenant isolation.
- Approval routes currently share the API's database role, which can update proposal/approval records. The separate demo executor is not an isolation boundary against a compromised API database credential or schema owner; production approval isolation needs a stronger storage/service design.
- Body-size checks at the console happen after reading request text; deployment ingress limits remain relevant. The application audit trail is not cryptographically immutable.
- Model output validation establishes structure/reference integrity, not causal correctness. Held-out real incidents and independent human scoring remain necessary.
- Kubernetes templates, optional external adapters and a local restore rehearsal do not establish production deployment acceptance.

No additional features or production permissions are required to present the local portfolio demo. Remaining work should focus on repeated real-telemetry acceptance, independent model-quality evaluation and deployment evidence.

## Reproduce and inspect

Follow [the demo guide](portfolio-demo.md), [local-model experiment](local-model-investigation.md) and [walkthrough](codebase-walkthrough.md). Artifacts and private logs remain ignored; only deliberately selected, reviewed material should be published later.
