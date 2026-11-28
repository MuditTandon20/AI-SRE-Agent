# Analyst setup

The application is self-hosted. Its default analyst is a deterministic baseline; optional reasoning adapters support Ollama, vLLM, an operator-configured compatible endpoint, and OpenAI. Hosting the application yourself does not automatically keep inference local: the configured provider/destination determines where evidence is sent.

## Deterministic first run

Keep `LLM_PROVIDER=deterministic`. This baseline recognizes known signatures and abstains on missing/conflicting data. It does not perform general LLM reasoning. Fixture mode is explicitly synthetic; live mode reads configured telemetry sources.

## Local inference

Install/run a compatible inference server separately and download a model. For the bundled Ollama Compose override and named-account setup, follow [free local setup](free-local-setup.md). For a complete controlled experiment with live metrics/logs, use [the local-model runner](local-model-investigation.md).

Configure the API and worker with `INFERENCE_URL` including `/v1`; set `INFERENCE_API_KEY` only if the server requires authentication. For native processes use a host-reachable address such as `http://127.0.0.1:11435/v1`; containers need an address reachable inside their network. The browser cannot set arbitrary endpoint URLs.

Open **AI & Models**, choose the provider and downloaded model, run diagnostics and activate. Diagnostics check the structured schema, evidence IDs and abstention without evidence. They use synthetic samples and do not prove diagnostic accuracy. Activation repeats validation and persists the provider/model; newly enqueued investigations snapshot that selection.

Model calls use `MODEL_TIMEOUT_SECONDS` (default 60), bounded by the remaining investigation/diagnostic budget. Telemetry reads retain their separate connector timeout. Slow CPU inference may need an explicit larger model timeout and total `INVESTIGATION_SECONDS`; larger limits do not compensate for insufficient RAM or an incapable model. Diagnostics retain a separate 60-second total budget.

## Optional OpenAI

Set `OPENAI_API_KEY` privately on API and worker processes. In the console choose OpenAI/model and explicitly acknowledge external inference. Actual investigations send bounded, redacted evidence to the configured provider. Redaction is best effort, not proof that arbitrary source content contains no sensitive information.

Refusal, incomplete responses, invalid schema/citations and timeouts fail validation or yield an explicit insufficient-evidence report. No model-driven tool calls or paid fallback are enabled. To revert, activate the deterministic baseline.

Credentials remain deployment-managed. API responses expose configuration presence, not secret values. There is no browser credential editor, runtime installer, GPU detector, model hardware-fit guarantee or enterprise identity integration.
