# Use AI SRE Agent on your own alerts

Invited developers get a private workspace on the hosted site. When an alert fires on your system, you send it to the agent together with the evidence you already have: recent error log lines, the metric values that crossed the threshold, the last deploy. The agent investigates and writes a report with ranked causes, the evidence behind each one, and what is still unknown.

The agent never logs in to your systems. It reads only what you send.

## Get started

1. Open the invite link you were sent. Choose a username, a password (at least 10 characters) and a workspace name. Each link works once and expires after 7 days.
2. On **Connect alerts**, create an **ingest key**. Copy it straight away: it is shown once. It can only send alerts to your workspace; it cannot read anything. **Replace key** turns the old one off at once.
3. Optional: paste a free **Groq key** from <https://console.groq.com/keys>. The key is checked with Groq, stored encrypted, and never shown again. With a key, the AI agent investigates. Without one, a rules baseline answers, and it recognises only a few known error signatures.
4. Press **Send a test alert** to see a report on a made-up checkout outage.

## Send an incident

```bash
curl -X POST https://ai-sre-agent-api.vercel.app/v1/incidents \
  -H "Authorization: Bearer YOUR_INGEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Checkout API returning 503s",
    "service": "checkout-api",
    "environment": "production",
    "severity": "SEV2",
    "symptom": "5xx ratio above 5% for 10 minutes",
    "evidence": [
      {"kind": "logs", "source": "loki", "content": "ERROR db pool exhausted: timed out after 30s"},
      {"kind": "metrics", "content": "5xx ratio 0.2% -> 7.9%; db connections in use 20 of 20"},
      {"kind": "changes", "content": "13:58 deploy checkout-api v2.41"}
    ]
  }'
```

The reply is `202` with the incident and investigation IDs. The report usually appears on the site within a minute.

Evidence kinds are `logs`, `metrics`, `traces`, `changes` and `infrastructure`, with up to 20 items of 65,536 characters each. Without evidence the agent can only list what is missing.

## From Alertmanager

```yaml
receivers:
  - name: ai-sre-agent
    webhook_configs:
      - url: https://ai-sre-agent-api.vercel.app/v1/alerts
        http_config:
          authorization:
            credentials: YOUR_INGEST_KEY
        send_resolved: true
```

The normal Alertmanager webhook body works as it is. Add evidence in two ways:

- **Alert annotations:** annotations named `evidence_<kind>`, such as `evidence_metrics` or `evidence_logs`, become evidence items.
- **A top-level list:** an `evidence` list in the body, in the same format as above.

Repeats of the same alert are grouped into one incident.

## Limits

Limits depend on [your plan](billing.md#plans). A workspace made from an invite can send 30 alerts an hour and run 20 investigations a day, and keeps up to 500 incidents for 30 days each.

The request limit is 256 KB. The site shows your usage on **Plan & account**, where you can also change your password or delete the workspace.

Without a Groq key, only nine known error names are recognised, so most incidents end as "insufficient evidence".

## Your data

- Only members of your workspace can see it. The database enforces this with row-level security, so it holds even if the code has a bug.
- With a Groq key, alert text and evidence go to Groq under your key and their terms.
- Obvious secrets, such as passwords, tokens and keys in URLs, are masked before storage. Do not send secrets or personal data anyway.
- Reports only suggest causes. Nothing is ever changed on your systems.

## For the site owner

- Create an invite with `python scripts/invite.py --note "name"`. It prints a single-use link. See all invites with `--list`.
- Hosted workspaces need `HOSTED_WORKSPACES=true` and `DATA_KEY` on the API, `HOSTED_WORKSPACES=true` and `SESSION_SECRET` on the website, and the API logging in as the `app_tenant` login. `python scripts/setup_neon.py` creates all of these and writes them to the settings files. See [hosted demo](hosted-demo.md).
- Investigations run on the API right after it replies, so developers' data never passes through public GitHub Actions logs. Opening a workspace page restarts any run that stopped early.
