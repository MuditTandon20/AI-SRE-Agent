# Free local setup and verification

The deterministic analyst remains the default. Optional local inference never falls back to a paid provider. No cloud account is required.

## Local inference

Start the core stack with the optional Ollama override:

```powershell
docker compose --env-file .env -f infra/compose.yml -f infra/compose.local-ai.yml --profile local-ai up -d --build
docker compose --env-file .env -f infra/compose.yml -f infra/compose.local-ai.yml --profile local-ai exec ollama ollama pull qwen2.5:0.5b
```

Open AI & Models in the console, select Ollama, enter the downloaded model and run diagnostics before activation. The small example model minimizes download and memory use; it is not a recommendation for diagnostic quality. Test larger models against your own reviewed cases and hardware before adoption.

For native processes, set `INFERENCE_URL=http://localhost:11434/v1`. For containers, the override sets `http://ollama:11434/v1`. Optional authentication uses `INFERENCE_API_KEY`. vLLM and other compatible servers use the same structured chat adapter with separately installed infrastructure. Browser-supplied endpoint URLs are rejected.

The adapters follow the [Ollama compatibility contract](https://docs.ollama.com/api/openai-compatibility) and [vLLM structured output contract](https://docs.vllm.ai/en/stable/features/structured_outputs/). Output schema, refusal, completion and evidence references are validated. External OpenAI/Jev access remains a separate optional installation gate.

## Named accounts

```powershell
python -m ai_sre_agent.accounts --name alice --role admin
python -m ai_sre_agent.accounts --name oncall --role operator --services checkout --environments staging
```

Passwords are prompted privately. Set `OPERATOR_ACCOUNTS_FILE` on the API and `CONSOLE_USERS_FILE` on the console to the generated files under ignored `.demo/`. Container paths must point to separate read-only secret mounts. Keep the console file private: it holds password hashes and backend credentials. On Windows, restrict its ACL to the deployment account; Unix mode bits alone do not establish Windows ACLs.

Named mode replaces the shared operator API token and console password. Signed eight-hour browser sessions carry the account name. Removing a console account or disabling its API account revokes backend access on the next request.

Viewers can read. Operators can investigate and review within granted services/environments. Administrators can change analyst settings. The API filters incident lists, overview counts, services, audit queries and direct record access. Installation-wide operations without a scoped implementation fail closed for scoped users. Approver and delivery credentials remain distinct. This is installation identity, not enterprise SSO or multi-tenant isolation.

## Shared provider limits

`PROVIDER_REQUESTS_PER_MINUTE` defaults to 30. Workers and API diagnostics sharing a database reserve requests atomically using the database clock. Provider buckets are separate. Denial becomes an explicit limitation, with no paid fallback. This fixed-window cap does not implement token-per-minute scheduling or a concurrency scheduler. Standalone evaluation commands do not participate in the database cap.

## Benchmarks and trace dependencies

```powershell
python -m ai_sre_agent.evaluate --output artifacts/baseline.json
python -m ai_sre_agent.benchmarks artifacts/baseline.json
# Optional, using an already downloaded local model:
python -m ai_sre_agent.evaluate --provider ollama --model qwen2.5:0.5b --inference-url http://localhost:11434/v1 --output artifacts/ollama.json
python -m ai_sre_agent.benchmarks artifacts/ollama.json
```

The Benchmarks view groups summaries by dataset hash, shows provenance/limitations, and preserves unknown costs. Historical replay artifacts can also be imported. Importing is an administrator CLI operation; the browser cannot execute model adapter commands. Synthetic results do not establish real-world diagnostic accuracy.

Dependencies shows observed cross-service parent/child relationships extracted from saved OTLP or Jaeger trace evidence. Every relationship retains evidence IDs. Missing/truncated traces produce an incomplete view. Sampling is bounded to 100 reports, 500 services and 1,000 relationships; the display does not prove causation.

## Isolated end-to-end acceptance

Install Python dev requirements and the web dependencies, build the console, and install a Playwright browser. Linux uses Chromium (`npx playwright install chromium`); Windows uses installed Edge. Then:

```powershell
python scripts/verify_free_stack.py
```

The script starts a generated PostgreSQL container plus native API/worker/console, provisions private temporary accounts, and runs a real browser through login, investigation, report review and the new views. It verifies runtime database-role boundaries, exports a consistent snapshot, restores into a generated database and compares schema plus every table fingerprint. Its services and disposable databases are removed afterward. Existing application databases are not migrated or deleted. Private logs/dumps remain under ignored `.demo/`; the summary is `artifacts/free-stack-verification.json`.

It also measures 1,000 authenticated incident-list reads at concurrency eight. These measurements describe the local test dataset and hardware, not a production capacity guarantee.

For an explicitly configured database hosted in Docker:

```powershell
python -m ai_sre_agent.backup --container YOUR_POSTGRES_CONTAINER
```

The container must host that exact configured database and matching PostgreSQL tools. The login needs temporary database creation permission. Existing backup paths are preserved. Dumps contain application data and need private storage, encryption and retention appropriate to that data. Restore uses `--no-owner --no-acl`; reapply reviewed grants before operational use.

`infra/postgres/runtime-grants.sql` provides separate API, worker and executor NOLOGIN roles. Use distinct deployment logins and a separate schema-owning migration login. Apply reviewed grants after migrations. Kubernetes templates reference separate API, worker and migration Secrets; the templates do not create those secrets or deploy a cluster.

## Remaining release evidence

Local tests cannot supply held-out real incidents, independent human investigation timings, external account access or production acceptance. Live OpenAI/Jev, Slack/SES destinations, external Kubernetes access, clean-cluster deployment, production load limits and production remediation remain explicit gates. The supported executor still performs independently approved local-demo resets only.
