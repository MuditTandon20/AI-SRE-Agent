# Real local-model investigation

This experiment runs actual local inference against telemetry from an actual running lab service. The workload and injected fault are controlled and synthetic; this is not a production incident or a held-out accuracy benchmark.

The runner creates a separate PostgreSQL database container, Prometheus, Loki, sample service, API and worker. Eight concurrent requests contend for the demo service's two-connection database pool. It checks healthy HTTP responses before injection, observed 503 acquisition failures during contention, retained metrics/log evidence, persisted model output and healthy responses after reset.

The log ingestion step reads the actual service log file and pushes those lines to Loki. It does not invent log messages, and it does not verify Alloy or automatic log shipping. Alert submission uses a real authenticated webhook but is manual, so automatic Prometheus/Alertmanager delivery is also outside this experiment.

## Reproduce

Activate the repository's installed Python development environment. Start a dedicated Ollama server with a persistent model cache:

```powershell
docker run -d --name ai-sre-portfolio-ollama -p 127.0.0.1:11435:11434 --memory 3g -e OLLAMA_NUM_PARALLEL=1 -v ai_sre_portfolio_models:/root/.ollama ollama/ollama:0.40.19
docker exec ai-sre-portfolio-ollama ollama pull qwen2.5:1.5b
python scripts/run_local_model_demo.py --inference-url http://127.0.0.1:11435/v1 --model qwen2.5:1.5b --log-samples 4
```

If that dedicated container already exists, inspect it and use `docker start ai-sre-portfolio-ollama` instead of creating another. Model download and cold loading are setup costs. These small models are used for modest hardware, not claimed diagnostic superiority. A downloaded alternative can be selected explicitly with `--model`. `--log-samples` bounds actual log lines forwarded to Loki; the default is four to keep this small-model experiment's context modest.

The runner only accepts a loopback inference URL. It removes only its own generated service/container names and preserves existing databases. It leaves private logs in `.demo/ai-sre-model-demo-<id>/`. The separate Ollama container/cache remains available for repeated runs; stop it afterward with `docker stop ai-sre-portfolio-ollama`. No paid provider fallback or external notification is enabled.

## Evidence to inspect

| File | Meaning |
| --- | --- |
| `artifacts/local-model-verification.json` | Actual run status, model, timings, control/fault/recovery counts, usage and limitations |
| `artifacts/local-model-report.json` | Persisted typed report with actual evidence IDs |
| `artifacts/local-model-report.md` | Readable rendering of that report |

`status=passed` means the specified pipeline/telemetry/recovery checks passed. It does not independently grade the causal diagnosis. A valid `insufficient_evidence` response is a successful inference/validation outcome, while diagnostic success must be assessed separately. A timeout, invalid schema, unsupported citation or missing model produces a failed experiment summary and must not be presented as a successful model diagnosis.

Timings cover this one local run and depend on concurrent workloads, CPU, memory, model warmness and evidence size. `cost_usd=null` means cost was not measured; a local model still consumes compute and electricity.

## Review the result honestly

Compare the leading hypothesis with known pool contention, then open each cited observation. Does it show acquisition failures, merely general latency, or only a runbook? Check missing-evidence statements and whether the recommendation requires independent measurements. Do not turn a plausible model answer into a verified production cause.

The current run's observed results are recorded in [the code-review verification report](code-review.md). Future reruns replace generated artifact filenames, so preserve a dated copy before comparing models.

The preserved 1.5B report illustrates why this review matters: pipeline checks passed, but the model added an unsupported configuration-change attribution. A working inference integration does not establish a dependable analyst. Failed attempts and the 1.5B record were preserved alongside the latest artifacts.

The exploratory 3B run failed structured model validation within its configured budget and is preserved separately. This was not a frozen benchmark comparison: prompt/schema revisions, log sample sizes and output budgets changed during debugging.
