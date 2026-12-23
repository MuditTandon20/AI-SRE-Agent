# Reliability console

The console adds the PRD v2 user journey to the existing FastAPI/LangGraph backend. It uses Next.js, TypeScript and Tailwind, with a server-side proxy for authenticated API access. The supplied HTML flow informs the layout; its illustrative incidents, counts and success states are not copied into live application data.

## Start locally

Use Node.js 22.18+ and the existing Python environment. Start PostgreSQL, then migrate and run the API and worker as described in the full-stack guide:

```powershell
python -m ai_sre_agent.migrate
python -m uvicorn main:app --port 8010
# In a separate terminal:
python -m ai_sre_agent.worker
```

Prepare the console in another terminal:

```powershell
Copy-Item web/.env.example web/.env.local
# Edit web/.env.local privately before starting.
Set-Location web
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. Set these **server-only** variables in `web/.env.local`:

| Variable | Value |
| --- | --- |
| `API_BASE_URL` | Backend origin; defaults to `http://127.0.0.1:8010` |
| `API_TOKEN` | Backend operator token; the same value used by the CLI. Never use the webhook, approver or delivery token. |
| `CONSOLE_PASSWORD` | Independent private passphrase used for the human login |
| `SESSION_SECRET` | Random signing secret with at least 32 characters |
| `COOKIE_SECURE` | `false` for local HTTP; `true` behind HTTPS |
| `CONSOLE_ORIGIN` | Exact browser origin when a reverse proxy changes the public scheme/host |

Generate a session secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and place it in the private environment file. No variable uses the `NEXT_PUBLIC_` prefix. A fresh console refuses login until its password and signing secret are configured.

If bootstrap generated `.demo/lab.env`, its `API_TOKEN` overrides the root environment in the lab containers. Use that operator token when connecting a native console to the lab API. Do not print or copy the other role credentials into the console.

## Compose profile

The console is optional. Add `CONSOLE_PASSWORD` and `SESSION_SECRET` to the private root `.env`, then run:

```powershell
python -m ai_sre_agent.bootstrap
docker compose --env-file .env -f infra/compose.yml --profile demo --profile console up -d --build
```

The console binds to loopback port 3000 and connects to `api:8000` on the Compose network. API and console containers use the same lab operator token. The console image runs as the unprivileged Node user; runtime secrets are excluded from image build context. No hosted deployment is created by this profile.

For native access to the container API, migrations are performed by the Compose `migrate` service. Do not independently point the native migration command at a different database.

## First investigation

1. Sign in and open Getting started. Review fixture versus live mode.
2. Keep the deterministic analyst for a first sample without paid credentials.
3. Run the database-pool fixture sample. A separate worker processes its durable queue entry.
4. Open the report, follow citations into stored evidence, and inspect unknowns, limitations and tool calls.
5. Choose a fix and approve it, or reject them all with a reason. Then record a review or archive the report as unverified history.
6. Configure deployment telemetry URLs and run integration data-access tests before using live mode. Empty query results are degraded, even if an endpoint responds.

Setup progress is shared, persisted operator review. It does not certify source health. Live mode intentionally disables the fixture sample action; use the existing live-lab instructions to inject a known failure.

## Decide on a fix

A completed report lists up to three fixes for its leading cause, best first. If the cause cites a recent change, undoing that change comes first. Each fix states what to do, its risk, how to check it and how to undo it.

The fixes come from a reviewed list in `ai_sre_agent/fixes.py`, not from the model, so a report cannot suggest an invented command. The order is a general rule, not a measurement of your system. A report has no fixes when the evidence is insufficient, confidence is low or the cause is not on the list, and it says which.

Approving a fix records your name, the time and your note in the audit log. It does not run anything: your team makes the change. This is separate from the local-demo executor, which has its own approver token. You can change a decision later; the earlier one stays in the audit log. If someone else decides while you are reading, the console shows their decision before it accepts yours.

## Access and safety

The console supports one shared operator workspace. A signed, expiring, HttpOnly, SameSite=Strict cookie authenticates browser requests. Mutation routes require a matching origin. Login attempts have a process-local rate limit. Use HTTPS and `COOKIE_SECURE=true` when serving beyond local development; put shared deployments behind an appropriate access gateway and edge rate limiter.

The proxy attaches the operator token server-side and permits only listed operations. It cannot proxy webhook callbacks, approval credentials, arbitrary endpoints, shell execution or remediation. Changing the signing secret invalidates sessions; changing only the console password does not revoke existing sessions before their eight-hour expiry. This release does not provide per-person identities or role administration.

Reports render retrieved content as text. Evidence URLs accept HTTP(S) only, reject embedded credentials, and open with opener isolation. The backend retains its redaction and prompt-injection defenses. Operators must still configure source-specific redaction for personal or application-sensitive data.

Audit views show server events without claiming verified integrity or immutability. New tool events include server durations, outcome, attempt, error category, response size and evidence IDs. Existing events may lack these fields; the console does not invent them.

## Verification and limits

Run `npm test`, `npm run typecheck`, `npm run lint`, `npm run build` and `npm run test:e2e` inside `web`. Build before the browser tests, which run the production build. They use a real Next.js server and controlled API fixtures; they do not prove a database-backed journey. On Windows, the browser suite uses installed Microsoft Edge. On Linux CI, install Chromium with `npx playwright install --with-deps chromium`.

Backend integration tests use disposable PostgreSQL schemas through `TEST_DATABASE_URL`. CI includes the new console API tests, frontend checks and browser flows. A hosted CI run is not implied by editing the workflow.

Ollama, vLLM and custom model endpoints remain unavailable. OpenAI/Jev, external Slack/SES delivery, Kubernetes deployment, backup/restore, shared-network authorization review and real-world diagnostic accuracy remain separate acceptance gates. Benchmark comparison and dependency visualization are later roadmap work; no dependency edges or production accuracy are inferred from fixture data.
