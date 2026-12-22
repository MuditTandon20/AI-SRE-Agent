"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Copy, KeyRound, Send, ShieldCheck, Trash2 } from "lucide-react";
import { mutation } from "@/lib/api-client";
import type { PlanName } from "@/lib/plans";
import { Badge, Head, State, useApi } from "./shared";

export type Workspace = {
  id: number;
  name: string;
  member: string;
  ingest_key_prefix: string | null;
  has_groq_key: boolean;
  groq_model: string;
  endpoints: { alerts: string; incidents: string };
  plan: PlanName | "invited";
  subscription: {
    plan: PlanName;
    status: string;
    paid_until: string | null;
    renews: boolean;
  } | null;
  billing: { available: boolean; test_mode: boolean };
  usage: {
    runs_this_month: number;
    alerts_last_hour: number;
    runs_last_day: number;
    incidents: number;
    model_requests_today: number;
  };
  limits: {
    runs_per_month: number | null;
    alerts_per_hour: number;
    runs_per_day: number;
    incidents: number;
    model_requests_per_day: number | null;
    retention_days: number;
    request_bytes: number;
    evidence_item_chars: number;
  };
};

const KEY = "YOUR_INGEST_KEY";

function Snippet({ title, text }: { title: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="space">
      <div className="row between">
        <b>{title}</b>
        <button
          className="iconbutton"
          aria-label={`Copy ${title}`}
          title="Copy"
          onClick={async () => {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          <Copy size={15} />
        </button>
      </div>
      <pre>{text}</pre>
      {copied && <p className="tiny muted">Copied</p>}
    </div>
  );
}

function examples(endpoints: Workspace["endpoints"]) {
  const curl = `curl -X POST ${endpoints.incidents} \\
  -H "Authorization: Bearer ${KEY}" \\
  -H "Content-Type: application/json" \\
  -d '{
    "title": "Checkout API returning 503s",
    "service": "checkout-api",
    "environment": "production",
    "severity": "SEV2",
    "symptom": "5xx ratio above 5% for 10 minutes",
    "evidence": [
      {"kind": "logs", "source": "loki",
       "content": "ERROR db pool exhausted: timed out after 30s waiting for a connection"},
      {"kind": "metrics", "source": "prometheus",
       "content": "5xx ratio 0.2% -> 7.9%; db connections in use 20 of 20"},
      {"kind": "changes", "content": "13:58 deploy checkout-api v2.41"}
    ]
  }'`;
  const python = `import requests  # pip install requests

# Attach what you already have when the alert fires: recent error logs,
# the metric values that crossed the threshold, the last deploy.
requests.post(
    "${endpoints.incidents}",
    headers={"Authorization": "Bearer ${KEY}"},
    json={
        "title": "Checkout API returning 503s",
        "service": "checkout-api",
        "symptom": "5xx ratio above 5% for 10 minutes",
        "evidence": [
            {"kind": "logs", "content": recent_error_lines},
            {"kind": "metrics", "content": "5xx ratio 7.9%, p95 30s"},
        ],
    },
    timeout=10,
).raise_for_status()`;
  const alertmanager = `# alertmanager.yml
receivers:
  - name: ai-sre-agent
    webhook_configs:
      - url: ${endpoints.alerts}
        http_config:
          authorization:
            credentials: ${KEY}
        send_resolved: true

# In a Prometheus alert rule, annotations named evidence_<kind>
# (logs, metrics, traces, changes, infrastructure) become evidence:
#   annotations:
#     summary: Checkout 5xx ratio is high
#     evidence_metrics: "5xx ratio {{ $value | humanizePercentage }}"`;
  return { curl, python, alertmanager };
}

function IngestKey({
  workspace,
  refresh,
}: {
  workspace: Workspace;
  refresh: () => void;
}) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="card">
      <div className="cardhead">
        <h2>
          <KeyRound size={17} /> 1. Your ingest key
        </h2>
        <Badge>
          {workspace.ingest_key_prefix
            ? `${workspace.ingest_key_prefix}…`
            : "not created"}
        </Badge>
      </div>
      <p className="muted">
        Your monitoring sends it as a Bearer token. It can only send alerts to
        this workspace; it cannot read anything.
      </p>
      {key ? (
        <div className="callout warning">
          <b>Copy it now. It is shown only once.</b>
          <Snippet title="Ingest key" text={key} />
        </div>
      ) : (
        <button
          className="primary"
          disabled={busy}
          onClick={async () => {
            if (
              workspace.ingest_key_prefix &&
              !window.confirm(
                "The current key stops working at once. Replace it?",
              )
            )
              return;
            setBusy(true);
            setError("");
            try {
              setKey(
                (await mutation<{ key: string }>("/workspace/ingest-key")).key,
              );
              refresh();
            } catch (e) {
              setError(
                e instanceof Error ? e.message : "Could not create a key",
              );
            }
            setBusy(false);
          }}
        >
          {workspace.ingest_key_prefix ? "Replace key" : "Create key"}
        </button>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  );
}

function GroqKey({
  workspace,
  refresh,
}: {
  workspace: Workspace;
  refresh: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="card">
      <div className="cardhead">
        <h2>3. Your Groq key (optional)</h2>
        <Badge>{workspace.has_groq_key ? "saved" : "rules only"}</Badge>
      </div>
      <p className="muted">
        With a key, the AI agent investigates ({workspace.groq_model}). Without
        one, a rules baseline answers, which only recognises known error
        signatures. Get a free key at{" "}
        <a
          href="https://console.groq.com/keys"
          target="_blank"
          rel="noreferrer"
        >
          console.groq.com/keys
        </a>
        . It is checked with Groq, stored encrypted and never shown again.
      </p>
      <form
        className="row"
        onSubmit={async (event) => {
          event.preventDefault();
          const form = event.currentTarget;
          setBusy(true);
          setError("");
          try {
            await mutation(
              "/workspace/groq-key",
              { key: new FormData(form).get("key") },
              "PUT",
            );
            form.reset();
            refresh();
          } catch (e) {
            setError(e instanceof Error ? e.message : "Could not save the key");
          }
          setBusy(false);
        }}
      >
        <input
          name="key"
          type="password"
          autoComplete="off"
          placeholder="gsk_…"
          aria-label="Groq API key"
          required
        />
        <button className="primary" disabled={busy}>
          {busy ? "Checking…" : workspace.has_groq_key ? "Replace" : "Save"}
        </button>
        {workspace.has_groq_key && (
          <button
            type="button"
            className="iconbutton"
            aria-label="Remove Groq key"
            title="Remove key"
            disabled={busy}
            onClick={async () => {
              await mutation("/workspace/groq-key", {}, "DELETE").catch(
                () => undefined,
              );
              refresh();
            }}
          >
            <Trash2 size={15} />
          </button>
        )}
      </form>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  );
}

export function Setup() {
  const router = useRouter();
  const { data, error, isLoading, mutate } = useApi<Workspace>("/workspace");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const snippets = data && examples(data.endpoints);
  return (
    <>
      <Head
        eyebrow="Connect alerts"
        title="Send your alerts to the agent."
        description="When an alert fires, send it with the logs and metric values you already have. The agent reads only what you send; it never logs in to your systems."
      >
        <button
          className="primary"
          disabled={sending || !data}
          onClick={async () => {
            setSending(true);
            setSendError("");
            try {
              const run = await mutation<{ investigation_id: string }>(
                "/workspace/test-alert",
              );
              router.push(`/investigations/${run.investigation_id}`);
            } catch (e) {
              setSendError(e instanceof Error ? e.message : "Could not send");
              setSending(false);
            }
          }}
        >
          <Send size={14} /> {sending ? "Sending…" : "Send a test alert"}
        </button>
      </Head>
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {sendError && (
        <p role="alert" className="error">
          {sendError}
        </p>
      )}
      {data && snippets && (
        <>
          <IngestKey workspace={data} refresh={() => void mutate()} />
          <div className="card space">
            <h2>2. Send an incident</h2>
            <p className="muted">
              Replace {KEY} with your key. Evidence kinds: logs, metrics,
              traces, changes, infrastructure; up to 20 items of{" "}
              {data.limits.evidence_item_chars.toLocaleString()} characters
              each. Plain Alertmanager alerts work too, but without logs or
              metrics the agent can only say what is missing.
            </p>
            <Snippet title="curl" text={snippets.curl} />
            <Snippet title="Python" text={snippets.python} />
            <Snippet title="Alertmanager" text={snippets.alertmanager} />
          </div>
          <div className="space">
            <GroqKey workspace={data} refresh={() => void mutate()} />
          </div>
          <div className="grid cols2 space">
            <div className="card">
              <div className="cardhead">
                <h2>Your limits</h2>
                <Link href="/account">Plan &amp; account →</Link>
              </div>
              <ul>
                <li>
                  Alerts this hour: {data.usage.alerts_last_hour} of{" "}
                  {data.limits.alerts_per_hour}
                </li>
                <li>
                  Investigations in 24 hours: {data.usage.runs_last_day} of{" "}
                  {data.limits.runs_per_day}
                </li>
                <li>
                  Stored incidents: {data.usage.incidents} of{" "}
                  {data.limits.incidents}; removed after{" "}
                  {data.limits.retention_days} days
                </li>
                {data.limits.model_requests_per_day && (
                  <li>
                    Model requests today: {data.usage.model_requests_today} of{" "}
                    {data.limits.model_requests_per_day}
                  </li>
                )}
              </ul>
            </div>
            <div className="card">
              <h2>
                <ShieldCheck size={17} /> Your data
              </h2>
              <ul>
                <li>Only you can see this workspace.</li>
                <li>
                  With a Groq key, alert text and evidence go to Groq under your
                  key and terms.
                </li>
                <li>
                  Obvious secrets (passwords, tokens, keys in URLs) are masked
                  before storage, but do not send secrets or personal data.
                </li>
                <li>
                  Reports suggest causes; nothing is ever changed on your
                  systems.
                </li>
              </ul>
            </div>
          </div>
        </>
      )}
    </>
  );
}
