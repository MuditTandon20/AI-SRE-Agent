# AI SRE Agent

Self-hosted incident investigation for developers: receive an alert, gather bounded operational evidence, and produce an inspectable report with hypotheses and uncertainty.

**Development status:** a working local application with a Next.js console, FastAPI API, PostgreSQL queue and LangGraph worker. The default analyst is a deterministic signature baseline. Ollama/vLLM local inference, OpenAI reasoning and Jev decisions are optional adapters. With OpenAI or Groq, an optional agent loop lets the model choose which read-only evidence tool to call next, within fixed call, time and spending limits. This is not a production-ready release. See [implementation status](docs/implementation-status.md) for verified behavior and outstanding gates.

[Try the live demo](https://ai-sre-agent-tau.vercel.app) · [Watch the 90-second tour](https://github.com/MuditTandon20/AI-SRE-Agent/raw/refs/heads/main/docs/demo/product-tour.webm) · [Testing and accuracy](docs/testing.md) · [Architecture](docs/architecture.md)

![Report naming database pool exhaustion as a likely cause, with its evidence, limitations and missing data](docs/assets/console-demo.png)

The tour and screenshot show the real website, API and database analysing the built-in sample alert with the rules baseline, not a language model. Local checks on 22 December 2026 passed **261 Python tests**, **22 frontend unit tests** and **10 browser flows**. These counts are local evidence, not hosted CI or diagnostic-accuracy claims.

## Start here

| What you want | Guide |
| --- | --- |
| Understand the whole codebase, step by step | [Hinglish walkthrough](docs/codebase-walkthrough.md) |
| Understand components and trust boundaries | [Architecture](docs/architecture.md) |
| Offer plans, sign-up and payments | [Plans and payments](docs/billing.md) |
| See what was tested, and accuracy on real faults | [Testing and accuracy](docs/testing.md) |
| Send your own alerts to the hosted agent (invite only) | [Use it on your system](docs/use-on-your-system.md) |
| Put a read-only demo on the internet | [Free hosting without a card](docs/hosted-demo.md) or [one VM](docs/public-demo.md) |
| Present a reliable 3–5 minute demo | [Demo script and recording](docs/portfolio-demo.md) |
| Run a real local model on live lab telemetry | [Local-model experiment](docs/local-model-investigation.md) |
| Prepare for interviews | [Questions with answers](docs/interview-guide.md) |
| Inspect cleanup and fresh verification | [Code review](docs/code-review.md) |

For the separate Astronomy Shop testing workflow, see the [OpenTelemetry testing lab](docs/otel-testing.md): pinned demo setup, controlled faults, connector validation, ground truth, report capture, review scoring, and JSON exports. Live acceptance checks and unsupported backends are tracked explicitly.

## Quickstart

Requires Python 3.10+, Docker and Compose v2. In PowerShell, from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -c constraints.txt -r requirements-dev.txt
python -m pip install --no-deps -e .
python -m ai_sre_agent.bootstrap
docker compose --env-file .env -f infra/compose.yml --profile demo up -d --build
python -m ai_sre_agent.cli investigate --scenario database_pool
```

On Linux/macOS, activate with `source .venv/bin/activate`. Bootstrap preserves existing database configuration and creates private local lab tokens under ignored `.demo/`. The default fixture report needs no paid API key. The lab uses its own database volume and does not migrate an existing root Compose database automatically.

Read [the full-stack guide](docs/full-stack-quickstart.md) for actual failure injection, live local metrics/logs/traces, existing-stack setup and authentication. API health is at `http://localhost:8010/health`; Prometheus is at `http://localhost:9091`.

For optional free local inference, named/scoped accounts, benchmark comparisons, observed trace dependencies and a real browser/backup acceptance check, see [free local setup](docs/free-local-setup.md). The deterministic baseline remains the default; Ollama never falls back to a paid provider.

The PRD v2 **Next.js reliability console** adds onboarding, incidents, cited reports, evidence inspection, tool/audit activity, provider diagnostics, integration tests and report reviews. Follow [console setup](docs/console.md) for the native app or optional Compose `console` profile on port 3000. Apply migrations before starting the updated API and worker. Browser credentials and the operator token stay separate; the console does not enable production remediation or unimplemented inference runtimes.

## Implemented workflow

```mermaid
flowchart LR
    Human[Engineer] --> UI[Next.js console]
    UI -->|Signed session and server-side token proxy| B[FastAPI]
    A[Alertmanager or developer] -->|Authenticated ingestion| B
    B --> C[(PostgreSQL durable queue)]
    C -->|Claim with lease and fencing token| D[Bounded LangGraph worker]
    E[Metrics / logs / traces / runbooks] --> D
    D --> Analyst[Deterministic / local model / optional OpenAI]
    Analyst --> F[Validate schema and evidence citations]
    F -->|Report and optional outbox transaction| C
    C --> B
    B --> UI
    C --> G[Optional notification dispatcher]
```

- Validated incidents, grouped alert deduplication, separate operational/investigation states and audit timeline.
- Read-only Prometheus/Loki evidence, optional Tempo/GitHub/Kubernetes context, local runbooks and scoped historical reports.
- Persisted call budgets, deadlines, bounded responses, worker leases, cancellation and stage recovery.
- Ranked hypotheses with actual evidence IDs, contradictions, missing evidence and an insufficient-evidence outcome.
- Up to three fix options for the leading cause, from a reviewed list, with risk, check and undo steps. A person approves or rejects them; the decision is recorded and nothing is executed.
- Optional OpenAI analyst, single-pass or as an agent loop, with daily and total spending caps and a labelled fallback to the rules.
- A side-by-side comparison of the LLM and the rules on the 30 synthetic incidents.
- Optional Jev sufficiency evaluation, Slack MCP and AWS SES adapters.
- A separate, disabled-by-default executor supporting only approved local-demo resets.

No production remediation, arbitrary shell execution, hosted SaaS or multi-tenant isolation is provided.

## Record the portfolio demo

With the Python environment active, install Node.js 22+ and run `npm ci` then `npm run build` from `web/`. On Windows install Microsoft Edge; on Linux/macOS install Chromium with `npx playwright install chromium` from `web/` (Linux may need `--with-deps`). From the repository root:

```powershell
python scripts/verify_free_stack.py --record-demo
```

The runner starts its own temporary database, API, worker and console, records a captioned walkthrough, verifies human review, measures local read load, rehearses backup/restore and removes its generated services. It preserves existing application databases. Recording: `artifacts/portfolio-demo.webm`; report: `artifacts/portfolio-demo-report.json`; acceptance: `artifacts/free-stack-verification.json`. Setup/download time is separate from the 3–5 minute presentation. [Demo guide](docs/portfolio-demo.md).

## Developer commands

```powershell
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m ai_sre_agent.evaluate --output artifacts/benchmark.json
```

For paired CPU, p95 latency, regression-test, remediation and rollback measurements,
see the [optimization experiment evaluator](docs/optimization-evaluation.md).

For identical historical incident replays across LLMs, see the
[model comparison harness](docs/incident-replay.md): diagnosis accuracy, tool-call
success, cost per resolved incident, p95 inference latency and simulated
remediation safety/reliability, with provider-neutral command adapters.

Set `TEST_DATABASE_URL` privately for PostgreSQL integration tests; otherwise they skip. Thirty synthetic scenario variants test known signatures and abstention, not general diagnostic accuracy. On 215 real injected faults, the rules baseline named no cause; [a model is needed](docs/testing.md#accuracy-on-real-faults). CI runs database tests and a container build without paid model credentials.

For native development, run `python -m ai_sre_agent.migrate`, `python -m uvicorn main:app --reload`, and `python -m ai_sre_agent.worker` with configured PostgreSQL credentials. See [native setup](docs/getting-started.md).

## Documentation

- [Full-stack quickstart](docs/full-stack-quickstart.md)
- [Architecture and connector contracts](docs/architecture.md)
- [Operations, recovery and Kubernetes deployment gates](docs/operations.md)
- [PRD implementation status](docs/implementation-status.md)
- [Reliability console setup](docs/console.md)
- [Frontend API contracts](docs/frontend-api-contract.md)
- [Analyst setup and limitations](docs/self-hosted-ai-setup.md)
- [Complete project plan](PROJECT_PLAN.md)
- [Contributing](CONTRIBUTING.md), [conduct](CODE_OF_CONDUCT.md), [security](SECURITY.md), [changelog](CHANGELOG.md)

Licensed under [MIT](LICENSE). Dependencies and external services retain their own licenses and terms.
