"use client";
import { useState } from "react";
import {
  BrainCircuit,
  CheckCircle2,
  LockKeyhole,
  Plug,
  ShieldCheck,
} from "lucide-react";
import { date, mutation } from "@/lib/api-client";
import type { AI } from "@/lib/schemas";
import { Badge, Head, State, useApi } from "./shared";
interface Diagnostics {
  valid: boolean;
  provider: string;
  model: string;
  checked_at: string;
  latency_ms: number;
  checks: { name: string; status: string; detail?: string }[];
}
export function AISetup() {
  const { data, error, isLoading, mutate } = useApi<AI>("/settings/ai");
  const [provider, setProvider] = useState("deterministic");
  const [model, setModel] = useState("gpt-6.1-sol");
  const [external, setExternal] = useState(false);
  const [result, setResult] = useState<Diagnostics | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [editing, setEditing] = useState(false);
  async function submit(activate = false) {
    setBusy(true);
    setMessage("");
    try {
      const body = { provider, model, confirm_external: external };
      if (activate) {
        await mutation("/settings/ai", body, "PUT");
        await mutate();
        setMessage(
          "Configuration activated for newly started runs. Already running investigations keep their settings.",
        );
        setEditing(false);
      } else {
        setResult(
          await mutation<Diagnostics>("/settings/ai/diagnostics", body),
        );
      }
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "Configuration request failed",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Head
        eyebrow="AI & Models"
        title="Configure the analyst."
        description="Choose a supported provider, validate a controlled sample and review the data boundary."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data && (
        <div className="card space-bottom">
          <div className="row between">
            <div className="row">
              <BrainCircuit size={22} />
              <h2>Active configuration</h2>
            </div>
            <Badge>{data.health}</Badge>
          </div>
          <dl className="inline-dl">
            <div>
              <dt>Analyst</dt>
              <dd>{data.provider}</dd>
            </div>
            <div>
              <dt>Runtime</dt>
              <dd>{data.runtime}</dd>
            </div>
            <div>
              <dt>Model</dt>
              <dd>
                {data.provider === "deterministic"
                  ? "Signature baseline"
                  : data.model}
              </dd>
            </div>
            <div>
              <dt>Decision provider</dt>
              <dd>{data.decision_provider}</dd>
            </div>
          </dl>
          <button
            onClick={() => {
              setProvider(data.provider);
              setModel(data.model);
              setResult(null);
              setEditing(true);
            }}
          >
            Edit configuration
          </button>
          <p className="tiny muted space">
            Last validation:{" "}
            {data.last_diagnostics
              ? `${data.last_diagnostics.provider} / ${data.last_diagnostics.model} · ${date(data.last_diagnostics.checked_at)} · ${data.last_diagnostics.valid ? "passed" : "failed"} · ${data.last_diagnostics.latency_ms} ms`
              : "Not recorded"}
            . A past validation does not guarantee current availability.
          </p>
        </div>
      )}
      <div className="grid cols2">
        <form
          className="card"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <p className="eyebrow">Step 1 · Provider</p>
          <h2>Where should inference run?</h2>
          <fieldset disabled={busy}>
            <legend className="sr-only">Analyst provider</legend>
            <label
              className={`provider ${provider === "deterministic" ? "selected" : ""}`}
            >
              <input
                type="radio"
                name="provider"
                value="deterministic"
                checked={provider === "deterministic"}
                onChange={() => {
                  setProvider("deterministic");
                  setResult(null);
                  setEditing(true);
                }}
              />
              <div>
                <b>Deterministic baseline</b>
                <small>
                  No model credentials. Recognizes known fixture signatures; no
                  general reasoning.
                </small>
              </div>
              <Badge>Implemented</Badge>
            </label>
            <label
              className={`provider ${provider === "openai" ? "selected" : ""}`}
            >
              <input
                type="radio"
                name="provider"
                value="openai"
                checked={provider === "openai"}
                onChange={() => {
                  setProvider("openai");
                  setResult(null);
                  setEditing(true);
                }}
              />
              <div>
                <b>OpenAI adapter</b>
                <small>
                  External API. Structured analysis using the deployment
                  credential.
                </small>
              </div>
              <Badge>Optional</Badge>
            </label>
            {(["ollama", "vllm", "custom_endpoint"] as const).map((name) => (
              <label
                key={name}
                className={`provider ${provider === name ? "selected" : ""}`}
              >
                <input
                  type="radio"
                  name="provider"
                  value={name}
                  checked={provider === name}
                  onChange={() => {
                    setProvider(name);
                    setModel(
                      name === "ollama" ? "qwen2.5:0.5b" : "local-model",
                    );
                    setResult(null);
                    setEditing(true);
                  }}
                />
                <div>
                  <b>
                    {name === "ollama"
                      ? "Ollama (local, no API fees)"
                      : name === "vllm"
                        ? "vLLM"
                        : "Compatible endpoint"}
                  </b>
                  <small>
                    Uses the inference endpoint configured by your
                    administrator.
                  </small>
                </div>
                <Badge>Optional</Badge>
              </label>
            ))}
          </fieldset>
          <p className="eyebrow space">Step 2 · Model & privacy</p>
          {provider !== "deterministic" ? (
            <>
              <label>
                Model identifier
                <input
                  value={model}
                  maxLength={150}
                  pattern="[a-zA-Z0-9_./:-]+"
                  required
                  onChange={(e) => {
                    setModel(e.target.value);
                    setResult(null);
                  }}
                />
              </label>
              <div className="callout">
                <LockKeyhole size={17} />
                <span>
                  {provider === "openai" ? (
                    <>
                      Credential:{" "}
                      {data?.credential_configured
                        ? "configured in deployment secret storage"
                        : "not configured"}
                      . Set OPENAI_API_KEY on the API and worker deployment.
                      Saved secrets are never returned.
                    </>
                  ) : (
                    <>
                      Set INFERENCE_URL on the API and worker, including /v1.
                      Optional authentication uses INFERENCE_API_KEY. Model
                      weights must already be available on that server.
                    </>
                  )}
                </span>
              </div>
              {provider === "openai" && (
                <label className="checkline">
                  <input
                    type="checkbox"
                    checked={external}
                    onChange={(e) => {
                      setExternal(e.target.checked);
                      setResult(null);
                    }}
                    required
                  />
                  I confirm synthetic diagnostics and future investigation
                  summaries may be sent to OpenAI.
                </label>
              )}
            </>
          ) : (
            <p className="callout success">
              The baseline runs locally without a model API key. It is useful
              for demos and tests.
            </p>
          )}
          <p className="tiny muted">
            External fallback is disabled. Browser-supplied endpoints are not
            accepted. Model tools are not enabled; backend tools remain bounded
            and read-only.
          </p>
          <div className="actions">
            <button
              className="primary"
              disabled={busy || (!external && provider === "openai")}
            >
              {busy ? "Running bounded checks…" : "Run diagnostics"}
            </button>
            <button
              type="button"
              disabled={busy || !result?.valid}
              onClick={() => {
                if (
                  window.confirm(
                    `Activate ${provider}${provider === "openai" ? ` / ${model}` : ""} for future investigations?`,
                  )
                )
                  void submit(true);
              }}
            >
              Activate configuration
            </button>
          </div>
          <p className="tiny muted">
            Activation reruns checks before persisting and recording an audit
            event.{editing ? " Unsaved selection." : ""}
          </p>
        </form>
        <div className="stack">
          <div className="card">
            <p className="eyebrow">Step 3 · Compatibility</p>
            <h2>Diagnostics & sample validation</h2>
            <p className="muted">
              Checks exercise the existing adapter with synthetic evidence. They
              do not measure general diagnostic accuracy.
            </p>
            {result ? (
              <>
                <div className="row between">
                  <Badge>{result.valid ? "valid" : "invalid"}</Badge>
                  <span className="tiny muted">
                    {result.latency_ms} ms · {date(result.checked_at)}
                  </span>
                </div>
                {result.checks.map((c) => (
                  <div className="checkresult" key={c.name}>
                    <div className="row between">
                      <b>{c.name}</b>
                      <Badge>{c.status}</Badge>
                    </div>
                    {c.detail && <p className="tiny muted">{c.detail}</p>}
                  </div>
                ))}
              </>
            ) : (
              <div className="empty">
                <CheckCircle2 size={27} />
                <p>
                  Run diagnostics to check schema, citations and abstention.
                </p>
              </div>
            )}
          </div>
          <div className="card">
            <ShieldCheck size={22} />
            <h2>Keep the boundary clear</h2>
            <p className="muted">
              The analyst proposes hypotheses. The decision adapter checks
              sufficiency. The inference runtime hosts the model. None
              authorizes production changes.
            </p>
            <p className="tiny muted">
              Real OpenAI/Jev access and external delivery remain
              deployment-specific release gates. CPU/GPU sizing cannot be
              inferred by this console.
            </p>
          </div>
          {message && (
            <p className="callout" role="status">
              {message}
            </p>
          )}
        </div>
      </div>
    </>
  );
}
interface Connector {
  name: string;
  configured: boolean;
  permissions: string[];
  operations: string[];
  last_check?: {
    state: string;
    checked_at: string;
    detail: string;
    latency_ms: number;
  };
}
export function Integrations() {
  const { data, error, isLoading, mutate } = useApi<{ items: Connector[] }>(
    "/console/connectors",
  );
  const [service, setService] = useState("demo-service");
  const [environment, setEnvironment] = useState("local");
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  return (
    <>
      <Head
        eyebrow="Data sources"
        title="Integrations"
        description="Verify useful read access. Endpoint reachability alone is not a healthy integration."
      />
      <div className="card space-bottom">
        <div className="filters">
          <label>
            Test service
            <input
              value={service}
              onChange={(e) => setService(e.target.value)}
              pattern="[a-zA-Z0-9_.:-]+"
              maxLength={100}
            />
          </label>
          <label>
            Environment
            <input
              value={environment}
              onChange={(e) => setEnvironment(e.target.value)}
              maxLength={100}
            />
          </label>
          <p className="tiny muted">
            Tests use deployment-configured endpoints. Configure URLs and
            credentials in the private deployment environment, then restart API
            and workers.
          </p>
        </div>
      </div>
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {message && (
        <p role="alert" className="callout error">
          {message}
        </p>
      )}
      <div className="grid cols3">
        {data?.items.map((c) => (
          <div className="card connector" key={c.name}>
            <div className="row between">
              <Plug size={22} />
              <Badge>
                {!c.configured
                  ? "not configured"
                  : c.last_check?.state || "configured · unverified"}
              </Badge>
            </div>
            <h2>{c.name}</h2>
            <p className="tiny muted">
              Granted scope: {c.permissions.join(", ")}
            </p>
            <p className="tiny">Operations: {c.operations.join(", ")}</p>
            {c.last_check ? (
              <>
                <p>{c.last_check.detail}</p>
                <p className="tiny muted">
                  {date(c.last_check.checked_at)} · {c.last_check.latency_ms} ms
                </p>
              </>
            ) : (
              <p className="muted">No data-access test recorded.</p>
            )}
            <button
              disabled={!!busy || !c.configured || !service || !environment}
              onClick={async () => {
                setBusy(c.name);
                setMessage("");
                try {
                  await mutation(`/console/connectors/${c.name}/test`, {
                    service,
                    environment,
                  });
                  await mutate();
                } catch (e) {
                  setMessage(
                    e instanceof Error ? e.message : "Connector test failed",
                  );
                } finally {
                  setBusy("");
                }
              }}
            >
              {busy === c.name ? "Testing read query…" : "Test data access"}
            </button>
          </div>
        ))}
      </div>
      <div className="callout space">
        <ShieldCheck size={20} />
        <span>
          Prometheus and Loki are recommended first. Tempo, GitHub and
          namespace-scoped Kubernetes are optional. Read-only tests do not
          change remote resources; runbooks are local context.
        </span>
      </div>
    </>
  );
}
