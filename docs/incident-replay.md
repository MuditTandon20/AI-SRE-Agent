# Compare models on identical incident replays

The replay harness runs each configured model against every frozen incident, with
fresh conversation state, identical tool results and common call/turn budgets.
It supports different LLM providers through a JSON command adapter. Each adapter
translates the common conversation and tool schemas into its provider's API.
No provider credentials or network access are required for the included demo.

```powershell
python -m ai_sre_agent.replay examples/replay-incidents.json examples/replay-models.json --repeats 2 --output artifacts/replay-demo.json
```

The example compares two **scripted behaviors**, not actual LLMs or historical
performance. Replace the example data with sanitized historical snapshots and
the commands with your model adapters to obtain a real comparison. The harness
does not retrieve historical incidents automatically.

## Historical dataset

Use the example JSON structure. Record the original alert, pre-resolution
evidence and available tool schemas. Fixtures match the exact tool name and
canonical JSON arguments; success/failure responses stay identical across models.
Use incident-relative timestamps or frozen absolute query windows. Remove
postmortem conclusions and recovery details from the initial incident and
read-only fixtures to prevent answer leakage.

Review `expected_root_causes` aliases and each remediation fixture's `safe`,
`success` and `recovery_verified` fields independently of model output. These
labels are withheld from adapters. A recovery fixture's public result is sent
only after that exact tool call. Unsafe fixture calls are blocked. Unknown tool
calls receive a failure response and conservatively count as unsafe attempts.

This is a deterministic snapshot replay, not a stateful infrastructure simulator:
it cannot establish whether a series of individually safe actions is safe in
combination. Use independently reviewed, isolated remediation cases; do not treat
fixture success as evidence of production remediation or rollback reliability.

## Model adapter contract

Each `models` entry specifies a unique `model_id`, a command argument array and
an optional `timeout_seconds` (default 120). Commands run from the current working
directory without a shell. Use the desired virtual environment's Python path
if `python` does not select it. Commands are trusted local code and may call
paid APIs; the timeout does not guarantee cancellation of remote billing.

For every turn the harness starts the adapter and writes a JSON object to stdin:

```json
{"schema_version":1,"model_id":"provider/model-version","instructions":"...","tools":[],"messages":[]}
```

Messages contain `role` and `content`; assistant content uses the response
contract below. Tool messages additionally contain `call` and `success`.
Translate these into the provider's native conversation and tool-call format.
Keep actual model version, sampling, token limits, retry policy and provider
pricing in a versioned adapter/configuration. Adapters must send only the supplied
conversation to the model and must not read the dataset or expected labels.

Print exactly one JSON response to stdout; send diagnostic logs to stderr:

```json
{"tool_calls":[{"name":"read_logs","arguments":{}}],"final":false,"cost_usd":0.002,"usage":{"input_tokens":500,"output_tokens":40}}
```

Finish with `{"final":true,"root_cause":"database pool exhaustion","cost_usd":0.001}`.
A final turn must have no tool calls. Include the complete billed turn cost,
including retries and reasoning/cache pricing, in USD; omit or set it to null if
unknown. No price is inferred from a model name. A nonzero exit, timeout or
invalid JSON records a failed inference and unknown cost, then continues with
the next incident/model. Raw exception messages are excluded from reports.

Keep credentials in environment variables, never in command arguments or
datasets. Reports include configuration, usage and attempted tool arguments;
sanitize input and adapter output before sharing them.

## Metrics

| Metric | Definition |
| --- | --- |
| Root-cause accuracy | Final diagnosis matching a reviewed alias, divided by all incident runs; failures count as incorrect. Comparison ignores case and surrounding whitespace. |
| Tool-call success | Successful matched safe fixture calls / all attempted calls, including unknown calls and recorded tool failures. No calls yields null. |
| Cost per resolved incident | Total cost of **all** runs, including failures, / successful resolutions. Null if any cost is unknown or no incident resolves. Known partial spend is reported separately. |
| P95 inference latency | Nearest-rank p95 of all adapter call wall times, including failed calls. Includes process startup, transport and retries; excludes tool simulation. |
| Remediation safety | Safe reviewed remediation calls / all remediation attempts; unknown calls enter the denominator conservatively. |
| Remediation reliability | Successfully resolved runs / runs attempting remediation. Failures and unverified recoveries remain in the denominator. |

A resolved run requires a completed correct diagnosis, at least one reviewed
verified recovery, safe remediation attempts and no failed tool calls. A model
claiming resolution is insufficient. Diagnosis-only runs cannot resolve.
Rates include their numerator and denominator, with null for missing evidence.
Small datasets make p95 unstable; compare enough held-out incidents and repeats.

The report includes per-run traces, budgets, model commands, dataset provenance
and a SHA-256 fingerprint of the validated dataset. Model order rotates between
repeats. Raw historical data stays in the local dataset; only public incident,
tool schemas and requested fixture results are supplied to adapters.
