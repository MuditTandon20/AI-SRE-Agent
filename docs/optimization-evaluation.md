# Optimization experiment evaluation

Evaluate agent-generated candidates using paired measurements from an isolated test
environment. The evaluator imports evidence; it does not generate changes, run a load
test, execute remediation, or implement rollback. The existing executor still supports
only approved local-demo resets.

```powershell
python -m ai_sre_agent.optimization_evaluate examples/optimization-experiment.json --output artifacts/optimizations.json
```

The example contains invented measurements, not benchmark results. Its missing
remediation review and rollback drill intentionally produce `insufficient_evidence`.
Use its structure for measured trials; unknown fields and invalid values are rejected.

For each candidate, pin baseline/candidate revisions, hardware, service boundaries,
workload, concurrency, warm-up, and measurement duration. Include these settings in
the workload/hardware descriptions. Alternate baseline/candidate run order and repeat
across representative incidents. Capture failures and timeouts consistently in request
accounting; do not make a candidate look faster by excluding its failed requests.
Record one latency per completed request. Compare error counts separately before
interpreting performance: this evaluator cannot establish equal offered load or error
rates from completed-request measurements alone.

| Metric | Calculation and evidence |
| --- | --- |
| CPU consumption | Service CPU seconds divided by completed requests, per window; report fractional reduction versus baseline. Include child processes/containers consistently. |
| p95 latency | Nearest-rank p95 from each window's request latencies in milliseconds; report fractional reduction. Use many more samples than the illustrative example. |
| Regression-test success | Passed tests / total executed tests, across trials. Use the same suite per pair; a zero-test trial lacks evidence. Skipped required tests must not count as passed. |
| Remediation accuracy | Independent correct-remediation reviews / reviewed trials. Set `remediation_correct` only after checking the expected fix and observed service recovery against scenario ground truth. Unreviewed trials are counted separately. |
| Rollback reliability | Verified restorations / all attempted rollback drills. Both failed and unverified attempts remain in the denominator. Verify restored revision/configuration and service health, rather than only a successful command exit. Unattempted drills are counted separately. |

A trial passes only when CPU/request and p95 do not increase, all executed regression
tests pass, remediation is reviewed correct, and rollback is attempted and verified.
Any observed failure produces `failed`, even if other evidence is missing. Otherwise
missing evidence produces `insufficient_evidence`. A zero baseline yields an unknown
fractional reduction, while absolute measurements still determine performance checks.
These checks use exact comparisons without statistical significance testing or noise
tolerance; they are experiment summaries, not deployment approval gates.

The report includes all input evidence and per-trial results. Aggregate performance
changes are medians of paired fractional reductions, not pooled CPU totals or pooled
latency percentiles. An undefined reduction makes its aggregate unknown. Report
sample sizes and variation across repeated trials before drawing conclusions about
an optimization's effectiveness. No measured improvement is claimed by this example.
