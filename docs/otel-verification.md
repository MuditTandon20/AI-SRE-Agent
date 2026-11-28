# OpenTelemetry lab verification — 4 November 2026

Resumed the unfinished pinned Astronomy Shop lab setup from 3 November. Existing application changes and other Compose projects were preserved.

## Automated checks

- 122 Python tests passed, including PostgreSQL integration tests against generated disposable schemas in the dedicated lab database and the final baseline-validation regression cases. Results: `artifacts/resume-postgres-tests.log`.
- Ruff lint and formatting checks passed across the Python repository.
- Added coverage for the collector's actual nanosecond log timestamps. Python 3.10 rejected these before the connector normalized their fractional precision to microseconds; the original timestamp remains in the evidence content.

## Live observations

- Docker Desktop was stopped at resumption. The OpenSearch image download from the previous session was incomplete; it has now finished.
- OpenSearch reached its upstream 800 MB limit and queries timed out. The lab now permits 1.5 GB and a 120-second startup grace period. Reinitialized Compose configuration preserves these settings.
- Prometheus, OpenSearch and Jaeger all returned nonempty service evidence after startup and the timestamp fix. Results: `artifacts/otel-resume-connectors.json`.
- Initial T-01 baseline: real webhook ingestion, worker report, duplicate deduplication and healthy before/after traffic verified. Status remains `partial` because OpenSearch was unavailable during that run. Results: `artifacts/otel-resume-baseline.json`.
- Initial T-03 fault run: automatic Prometheus → Alertmanager → persisted occurrence delivery passed. The measured ad error ratio increased from zero to approximately 19% and returned to zero after reset. Recovery and duplicate checks passed. The overall run remains `partial` because its local connector validation preceded the timestamp fix. Results: `artifacts/otel-resume-ad-failure.json`.
- Repeated T-03 after the fix collected all three telemetry sources and produced a report in approximately 2.14 seconds from direct webhook submission. This single measurement excludes settling and recovery; it is not a performance benchmark. Results: `artifacts/otel-resume-ad-failure-final.json`.

The repeated run ultimately remained `partial`: recovery was `BLOCKED` because the before/after windows lacked comparable finite traffic and duration samples. Its during window also did not demonstrate the injected error increase. These results do not verify the repeat's fault activation or recovery. This exposed a validation weakness: nonempty Prometheus series could contain only `NaN` samples. Validation now requires finite latest samples and positive span traffic before fault activation; regression cases cover `NaN`, infinity, zero traffic and valid samples. Existing run records retain their original results.

A fresh connector check after that guard change passed all three sources: `artifacts/otel-resume-connectors-final.json`. Fault flags match their original values and no run lock remains. The lab is running. Acceptance remains `BLOCKED` in `artifacts/otel-resume-acceptance.json`; it considers the latest run per scenario, so the earlier automatic-delivery pass does not override the repeat's blocked delivery gate. Benchmark output retains all three runs in `artifacts/otel-resume-benchmark.json`.

The deterministic analyst returned `insufficient_evidence` for the repeated fault run. Successful ingestion, citations and connector execution do not establish successful root-cause diagnosis. No live LLM provider was tested. The repeated run did not record a new automatic alert occurrence after activation, so its automatic-delivery gate remains blocked; the earlier run separately verified delivery.

## Remaining acceptance work

The full twelve-scenario suite, repeated diagnostic evaluation, manual causal-support scoring, live model verification and external acceptance remain outstanding. Do not interpret passing unit tests or a complete harness run as acceptance of those gates. Run `acceptance` to inspect the individual gates; preserve partial and blocked runs in the benchmark denominator.

Run records and generated credentials remain in ignored `.otel-test/`; sanitized exports and test logs are in ignored `artifacts/`. No credentials were published, no repository push occurred, and no external notifications were sent.
