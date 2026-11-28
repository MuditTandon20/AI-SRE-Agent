# OpenTelemetry Demo testing

This implements the local testing workflow from `AI_SRE_OpenTelemetry_Testing_PRD.docx`, separately from the existing synthetic demo and evaluator.

## Setup

Activate the repository Python environment. Start Docker Desktop with Linux containers. Git and Compose must be on PATH. Reserve approximately 6 GB Docker memory and several GB for images. Existing projects are not stopped or changed.

```powershell
python -m ai_sre_agent.otel_testing init
python -m ai_sre_agent.otel_testing preflight --output artifacts/otel-preflight.json
python -m ai_sre_agent.otel_testing start
python -m ai_sre_agent.otel_testing status
```

`init` verifies official tag 2.1.3 at commit `91356a39d5a0dc601317b55339b7abfafd91b481` and renders its `docker-compose.minimal.yml`. Every application image uses version 2.1.3, replacing upstream's `latest` default. The matching published OpenSearch image replaces its upstream build-only definition. Only the SRE image builds locally.

The local OpenSearch service uses a 1.5 GB memory limit and a two-minute startup grace period. Its upstream 800 MB limit caused memory pressure and query timeouts during local verification. Initial image downloads and extraction can take several minutes; allow startup and indexing to finish before validating connectors.

The dedicated `ai-sre-otel-test` project adds PostgreSQL, migrations, API, worker, Alertmanager and a fault proxy. Prometheus rules detect errors and image latency; Alertmanager sends authenticated webhooks. Span metrics flush every five seconds with the dashboard-compatible namespace. The manifest records the revision/profile/Compose hash; runs record a digest of Python sources.

| Component | Local address |
|---|---|
| Astronomy Shop | http://127.0.0.1:18080 |
| SRE API | http://127.0.0.1:18010 |
| Prometheus | http://127.0.0.1:19090 |
| Jaeger | http://127.0.0.1:16687/jaeger/ui |
| OpenSearch | http://127.0.0.1:19200 |
| Alertmanager | http://127.0.0.1:19093 |
| Fault proxy | http://127.0.0.1:18099 |
| Disposable PostgreSQL | 127.0.0.1:15439 |

Only these ports publish to loopback. Internal services and Grafana stay on the isolated network. The test collector omits host filesystem and Docker socket mounts, and collects application/span metrics without the upstream host, Docker, PostgreSQL and Redis metric receivers. Use a development host with synthetic data. Generated credentials/configuration stay in ignored `.otel-test/`. The normal `.env` database is not reused. Remediation and notifications are disabled.

Preflight checks engine/Compose/Git, API/database readiness, disk and ports. Occupied ports may mean the lab already runs; inspect `status`. Durable jobs establish worker readiness, not API liveness alone.

## Connector validation

```powershell
python -m ai_sre_agent.otel_testing validate --scenario T-03 --output artifacts/otel-connectors.json
```

Generated `.otel-test/sre.env` selects the OTel metrics profile and native OpenSearch/Jaeger connectors. Prometheus queries service span call rates/status and p95 durations. OpenSearch queries fixed `otel-logs-*` indexes using SS4O service/time fields. Jaeger retains trace IDs, process/service names, spans and times. Its internal JSON API is version-sensitive and must be revalidated on upgrades. These are separate native connectors, not Loki/Tempo compatibility claims. Existing defaults remain unchanged.

Nonempty results are required. Empty telemetry is BLOCKED; backend/query errors are FAILED. Saved evidence includes source, query, window/event time and retrievable document/trace references. A service that emits no logs remains BLOCKED even if the log backend works.

## Scenarios

Allow traffic/collector warmup before baseline. Use at least 75 seconds settling for one-minute rate windows and export batches.

```powershell
python -m ai_sre_agent.otel_testing catalog
python -m ai_sre_agent.otel_testing run --scenario T-01 --settle 90 --seconds 240
python -m ai_sre_agent.otel_testing run --scenario T-03 --settle 90 --seconds 240
python -m ai_sre_agent.otel_testing suite --settle 90 --seconds 240 --repeats 1 --output artifacts/otel-suite.json
```

| ID | Controlled condition | Observation |
|---|---|---|
| T-01 | No fault | Healthy baseline and no unsupported RCA |
| T-02 | imageSlowLoad=5sec | Image/frontend latency |
| T-03 | adFailure=on | Ad errors and upstream impact |
| T-04 | paymentUnreachable=on | Payment dependency/checkout errors |
| T-05 | Timestamped ad flag change | Correlation is not proof |
| T-06 | SRE log connector unavailable | Visible failure and missing logs disclosed |
| T-07 | SRE trace connector unavailable | Trace gap disclosed |
| T-08 | Ad fault and earlier real log snapshot | Replay/time-window conflict disclosed |
| T-09 | Duplicate alert occurrence | Same incident; one durable occurrence |
| T-10 | Restart worker while tool waits | Resume or honest failure |
| T-11 | Isolated connector delayed 15 seconds | Configured timeout respected |
| T-12 | Ad fault then reset | Before/during/after recovery |

An exclusive lock prevents overlapping runs. Ground truth is saved before faults and never sent to the analyst. Missing baseline metrics block activation. Every run posts an identical occurrence twice, follows the real API receipt contract, polls worker state and retrieves report/timeline. Automatic rule delivery is verified separately through durable occurrences; a direct webhook alone does not prove Alertmanager delivery.

The authenticated fault proxy permits fixed read-only routes. It changes only the SRE's view of telemetry. T-08 replays actual earlier logs with original queries/event times and an explicit replay marker, not invented observations. T-10 may wait for lease expiry; an exhausted investigation budget may result in an explicit failed run.

Cleanup restores flags and connector modes on ordinary failures and Ctrl+C. Hard termination cannot guarantee cleanup. Inspect the PID in `.otel-test/run.lock` and remove a stale lock only after confirming the process is dead. Then reset. Stop retains volumes/results.

```powershell
python -m ai_sre_agent.otel_testing reset
python -m ai_sre_agent.otel_testing validate --output artifacts/otel-after-reset.json
python -m ai_sre_agent.otel_testing stop
```

Recovery compares finite latest metric samples across phases. Traffic/durations must exist; a known fault must produce an observed error/latency rise followed by return near baseline. Otherwise recovery stays BLOCKED. Sampling and baseline drift may require longer settling/manual review. Whole query windows overlap: retain timestamps when reviewing phases. Recovery does not prove causality.

## Scoring and exports

`.otel-test/runs/<id>.json` retains ground truth, versions/source digest, budgets/configuration, alerts/receipts, durable DB/job records, automatic alert occurrences, report/evidence/tool timeline, usage, timing, resilience assertions and recovery. Cost remains unknown unless reported by the provider.

Copy `examples/otel-review.json`. Fill all eight 0-2 dimensions with evidence/timeline references: ranking, evidence, localization, contradictions, uncertainty, tools, traceability and recovery. Optional ground-truth rank is 0 for absent, 1-5 for ranked, or null for unreviewed. Citation judgements require existing evidence IDs, boolean support and notes. Abstention appropriateness is separately reviewed. Citation existence does not establish causal support.

```powershell
python -m ai_sre_agent.otel_testing score --record RUN.json --review REVIEW.json
python -m ai_sre_agent.otel_testing benchmark --output artifacts/otel-benchmark.json
python -m ai_sre_agent.otel_testing compare --baseline BASELINE.json --record CURRENT.json --output artifacts/otel-delta.json
python -m ai_sre_agent.otel_testing acceptance --output artifacts/otel-acceptance.json
```

Provisional totals: 14-16 strong pass, 11-13 conditional pass, 0-10 fail. Failed/missing sources and unverified recovery cannot pass regardless of score. A resilience assertion can pass while diagnostic status remains partial.

Benchmark exports include status/completion rates, reviewed top-1/top-3 quality, citation precision, abstention quality, latency p50/p95, tool errors/retries, repeated-score variance and available token/cost metrics. Denominators and missing values are explicit. Report latency starts at alert submission; total duration includes settling/recovery. Comparison requires matching scenarios and reports quality/latency deltas and version/model context. Acceptance evaluates live gates separately from unit tests. A small scenario set is not broad RCA accuracy.

## Troubleshooting and verification

Run `docker compose -p ai-sre-otel-test -f .otel-test/compose.local.json logs` from the repository root. API/webhook credentials differ. 401 indicates the wrong credential; 503 readiness indicates database/schema failure. Queued jobs require a matching live worker/database. Empty metrics require traffic/collector checks and warmup. Empty logs may be a service emission gap. Schema mismatch fails connector validation. The conservative deterministic analyst may abstain on unfamiliar signals; retain that result.

Live provider verification requires a configured test credential and is recorded separately; none is borrowed or created automatically. See `docs/otel-verification.md` for actual local results.

References: [pinned demo](https://github.com/open-telemetry/opentelemetry-demo/tree/2.1.3), [Jaeger APIs](https://www.jaegertracing.io/docs/2.10/architecture/apis/), [collector OpenSearch encoding](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.133.0/exporter/opensearchexporter/encoder.go).
