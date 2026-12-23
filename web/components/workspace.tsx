"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowRight, ArrowUpRight, Check } from "lucide-react";
import { date, mutation } from "@/lib/api-client";
import type { AuditEvent, Incident, Run, Status } from "@/lib/schemas";
import {
  Badge,
  Events,
  Head,
  IncidentTable,
  Runs,
  State,
  useApi,
} from "./shared";
import { CountUp } from "./count-up";
import { useDemoMode, useMember } from "./demo-mode";

interface OverviewData {
  counts: {
    open_incidents: number;
    active_runs: number;
    failed_runs: number;
    reports: number;
    awaiting_decision: number;
  };
  recent_runs: Run[];
}
export function SampleButton({ disabled = false }: { disabled?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const router = useRouter();
  return (
    <div>
      <button
        className="primary"
        disabled={busy || disabled}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            const run = await mutation<Run>("/console/sample", {
              scenario: "database_pool",
            });
            router.push(`/investigations/${run.id}`);
          } catch (e) {
            setError(e instanceof Error ? e.message : "Sample failed");
            setBusy(false);
          }
        }}
      >
        {" "}
        {busy ? "Queueing sample…" : "Run fixture sample"}
        <ArrowRight size={15} />
      </button>
      {error && (
        <p role="alert" className="error tiny">
          {error}
        </p>
      )}
    </div>
  );
}
const steps = [
  [
    "mode",
    "Understand execution mode",
    "Fixtures use canned evidence; live mode queries your configured telemetry.",
    "/onboarding",
  ],
  [
    "ai",
    "Review your analyst",
    "Start with the deterministic baseline. No paid API key required.",
    "/settings/ai",
  ],
  [
    "telemetry",
    "Connect telemetry",
    "Verify Prometheus and Loki data access before investigating live services.",
    "/integrations",
  ],
  [
    "sample",
    "Run a sample investigation",
    "Watch a bounded fixture run and inspect the outcome.",
    "/onboarding",
  ],
  [
    "report",
    "Inspect the evidence",
    "Follow citations, contradictions and missing evidence.",
    "/investigations",
  ],
  [
    "alerts",
    "Configure alert ingestion",
    "Use the separate authenticated Alertmanager webhook.",
    "/onboarding",
  ],
] as const;
export function SetupChecklist({ editable = false }: { editable?: boolean }) {
  const { data, error, mutate } = useApi<{ completed: string[] }>(
    "/console/onboarding",
  );
  const [saveError, setSaveError] = useState("");
  return (
    <div className="card">
      <div className="cardhead">
        <h2>Setup checklist</h2>
        <Badge>
          {data ? `${data.completed.length} of 7 reviewed` : "Loading"}
        </Badge>
      </div>
      <State error={error} retry={() => void mutate()} />
      {steps.map(([id, title, desc, href], index) => (
        <div className="setupstep" key={id}>
          <div
            className={`stepicon ${data?.completed.includes(id) ? "done" : ""}`}
          >
            {data?.completed.includes(id) ? <Check size={14} /> : index + 1}
          </div>
          <div className="steptext">
            <Link href={href}>{title}</Link>
            <small>{desc}</small>
          </div>
          {editable && data && (
            <input
              aria-label={`Mark ${title} reviewed`}
              type="checkbox"
              checked={data.completed.includes(id)}
              onChange={async (e) => {
                const completed = e.target.checked
                  ? [...data.completed, id]
                  : data.completed.filter((x) => x !== id);
                try {
                  await mutation("/console/onboarding", { completed }, "PUT");
                  await mutate();
                } catch (e) {
                  setSaveError(e instanceof Error ? e.message : "Save failed");
                }
              }}
            />
          )}
        </div>
      ))}
      {editable && data && (
        <label className="checkline">
          <input
            type="checkbox"
            checked={data.completed.includes("optional")}
            onChange={async (e) => {
              try {
                await mutation(
                  "/console/onboarding",
                  {
                    completed: e.target.checked
                      ? [...data.completed, "optional"]
                      : data.completed.filter((x) => x !== "optional"),
                  },
                  "PUT",
                );
                await mutate();
              } catch {
                setSaveError("Could not save setup progress");
              }
            }}
          />
          Skip optional integrations for now
        </label>
      )}
      {saveError && (
        <p role="alert" className="error">
          {saveError}
        </p>
      )}
      <p className="tiny muted">
        Progress records operator review; connector health is checked
        separately.
      </p>
    </div>
  );
}
export function Overview() {
  const demo = useDemoMode();
  const member = useMember();
  const { data, error, isLoading, mutate } = useApi<OverviewData>(
    "/console/overview",
    10000,
  );
  const incidents = useApi<{ items: Incident[] }>(
    "/console/incidents?limit=5",
    10000,
  );
  const status = useApi<Status>("/console/status", 15000);
  const workspace = useApi<{ has_groq_key: boolean }>(
    member ? "/workspace" : null,
  );
  // A member's runs use the member's own key; the site's status describes the demo.
  const analyst = !member
    ? status.data?.ai.provider
    : workspace.data &&
      (workspace.data.has_groq_key ? "Groq" : "Rules baseline");
  const counts = data?.counts;
  const canDecide = !demo || !!member;
  const plural = (n: number, one: string, many: string) =>
    `${n} ${n === 1 ? one : many}`;
  const title = !counts
    ? "Overview"
    : canDecide && counts.awaiting_decision
      ? `${plural(counts.awaiting_decision, "fix needs", "fixes need")} your decision`
      : counts.open_incidents
        ? plural(
            counts.open_incidents,
            "incident is open",
            "incidents are open",
          )
        : "No open incidents";
  const metrics = [
    ["Open incidents", counts?.open_incidents, "Not resolved yet"],
    ["Running now", counts?.active_runs, "Queued or being investigated"],
    canDecide
      ? [
          "Waiting for a decision",
          counts?.awaiting_decision,
          "Fixes to approve or reject",
        ]
      : [
          "Reports",
          counts?.reports,
          `${counts?.failed_runs ?? 0} runs stopped with an error`,
        ],
    ["Analyst", analyst, "Names causes from evidence"],
  ] as const;
  return (
    <>
      <Head
        title={title}
        description="Alerts come in, the agent weighs the evidence, and a person decides on the fix."
      >
        {member ? (
          <Link className="button" href="/setup">
            Connect alerts <ArrowRight size={14} />
          </Link>
        ) : demo ? (
          <Link className="button" href="/comparison">
            Compare LLM and rules <ArrowRight size={14} />
          </Link>
        ) : (
          <>
            <Link className="button" href="/integrations">
              Connect source <ArrowUpRight size={14} />
            </Link>
            <SampleButton disabled={status.data?.mode !== "fixture"} />
          </>
        )}
      </Head>
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      <div className="stats">
        {metrics.map(([label, value, foot]) => (
          <div className="stat" key={label}>
            <span className="statlabel">{label}</span>
            <div className="statvalue">
              {typeof value === "number" ? (
                <CountUp value={value} />
              ) : (
                (value ?? "—")
              )}
            </div>
            <p className="tiny muted">{foot}</p>
          </div>
        ))}
      </div>
      <div className={demo ? "" : "grid cols2"}>
        <div className="card">
          <div className="cardhead">
            <h2>Recent incidents</h2>
            <Link href="/incidents">View all →</Link>
          </div>
          <State
            error={incidents.error}
            loading={incidents.isLoading}
            retry={() => void incidents.mutate()}
          />
          {incidents.data && <IncidentTable items={incidents.data.items} />}
        </div>
        {!demo && <SetupChecklist />}
      </div>
      <div className="card space">
        <div className="cardhead">
          <h2>Recent investigations</h2>
          <span className="tiny muted">Refreshes by itself</span>
        </div>
        {data && <Runs items={data.recent_runs} />}
      </div>
    </>
  );
}
export function IncidentList() {
  const [q, setQ] = useState("");
  const [severity, setSeverity] = useState("");
  const [environment, setEnvironment] = useState("");
  const [state, setState] = useState("");
  const [offset, setOffset] = useState(0);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const params = new URLSearchParams({
    q,
    severity,
    environment,
    state,
    offset: String(offset),
    limit: "20",
  });
  if (fromDate) params.set("from_date", fromDate);
  if (toDate) params.set("to_date", toDate);
  const { data, error, isLoading, mutate } = useApi<{ items: Incident[] }>(
    `/console/incidents?${params}`,
    10000,
  );
  return (
    <>
      <Head
        title="Incidents"
        description="Track operational lifecycle separately from each investigation attempt."
      />
      <div className="card">
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault();
            setOffset(0);
          }}
        >
          <label>
            Search
            <input
              placeholder="Service, title or incident ID"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setOffset(0);
              }}
            />
          </label>
          <label>
            Severity
            <select
              value={severity}
              onChange={(e) => {
                setSeverity(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All severities</option>
              {["SEV1", "SEV2", "SEV3"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Environment
            <input
              placeholder="All environments"
              value={environment}
              onChange={(e) => {
                setEnvironment(e.target.value);
                setOffset(0);
              }}
            />
          </label>
          <label>
            Lifecycle
            <select
              value={state}
              onChange={(e) => {
                setState(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All states</option>
              {["open", "acknowledged", "resolved"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            From date (UTC)
            <input
              type="date"
              value={fromDate}
              max={toDate || undefined}
              onChange={(e) => {
                setFromDate(e.target.value);
                setOffset(0);
              }}
            />
          </label>
          <label>
            To date (UTC)
            <input
              type="date"
              value={toDate}
              min={fromDate || undefined}
              onChange={(e) => {
                setToDate(e.target.value);
                setOffset(0);
              }}
            />
          </label>
        </form>
        <State error={error} loading={isLoading} retry={() => void mutate()} />
        {data && <IncidentTable items={data.items} />}
        <div className="pagination">
          <button
            disabled={!offset}
            onClick={() => setOffset(Math.max(0, offset - 20))}
          >
            Previous
          </button>
          <span className="tiny muted">Page {offset / 20 + 1}</span>
          <button
            disabled={!data || data.items.length < 20}
            onClick={() => setOffset(offset + 20)}
          >
            Next
          </button>
        </div>
      </div>
    </>
  );
}
export function IncidentDetail({ id }: { id: string }) {
  const demo = useDemoMode();
  const member = useMember();
  const incident = useApi<Incident>(
    `/incidents/${encodeURIComponent(id)}`,
    10000,
  );
  const runs = useApi<{ items: Run[] }>(
    `/incidents/${encodeURIComponent(id)}/investigations`,
    5000,
  );
  const events = useApi<{ items: AuditEvent[] }>(
    `/console/audit?incident_id=${encodeURIComponent(id)}`,
    5000,
  );
  const status = useApi<Status>("/console/status");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const active = runs.data?.items.some((r) =>
    ["queued", "running"].includes(r.status),
  );
  return (
    <>
      <Head
        eyebrow={`Incident INC-${id}`}
        title={incident.data?.title || "Incident details"}
        description="Operational state, investigation history and recorded activity."
      >
        {(!demo || member) && (
          <button
            className="primary"
            disabled={busy || active || !incident.data}
            onClick={async () => {
              setBusy(true);
              try {
                const run = member
                  ? await mutation<Run>(
                      `/workspace/incidents/${id}/investigate`,
                    )
                  : await mutation<Run>(
                      `/incidents/${id}/investigations`,
                      status.data?.mode === "fixture"
                        ? { scenario: "ambiguous" }
                        : {},
                    );
                router.push(`/investigations/${run.id}`);
              } catch (e) {
                setError(
                  e instanceof Error ? e.message : "Could not start run",
                );
                setBusy(false);
              }
            }}
          >
            {member ? "Investigate again" : "Start investigation"}{" "}
            <ArrowRight size={14} />
          </button>
        )}
      </Head>
      <State
        error={incident.error}
        loading={incident.isLoading}
        retry={() => void incident.mutate()}
      />
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {incident.data && (
        <div className="card">
          <div className="row between">
            <h2>
              {incident.data.service} / {incident.data.environment}
            </h2>
            <Badge>{incident.data.severity}</Badge>
          </div>
          <p>{incident.data.symptom}</p>
          <p className="tiny muted">
            First seen {date(incident.data.detected_at)}
            {!demo &&
              " · Fixture runs started here use the ambiguous scenario."}
          </p>
          <label>
            Incident lifecycle
            <select
              value={incident.data.status}
              disabled={demo && !member}
              onChange={async (e) => {
                try {
                  await mutation(
                    `/incidents/${id}/status`,
                    { status: e.target.value },
                    "PATCH",
                  );
                  await incident.mutate();
                  await events.mutate();
                } catch (e) {
                  setError(e instanceof Error ? e.message : "Update failed");
                }
              }}
            >
              {["open", "acknowledged", "resolved"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      <div className="card space">
        <h2>Investigations</h2>
        <State error={runs.error} retry={() => void runs.mutate()} />
        {runs.data && <Runs items={runs.data.items} />}
      </div>
      <div className="card space">
        <h2>Incident audit · latest 50 events</h2>
        <State error={events.error} retry={() => void events.mutate()} />
        {events.data && <Events items={events.data.items} />}
      </div>
    </>
  );
}
export function Investigations() {
  const { data, error, isLoading, mutate } = useApi<OverviewData>(
    "/console/overview",
    5000,
  );
  return (
    <>
      <Head
        title="Recent investigations"
        description="The ten most recent bounded runs. Open an incident for its full run history."
      />
      <div className="card">
        <State error={error} loading={isLoading} retry={() => void mutate()} />
        {data && <Runs items={data.recent_runs} />}
      </div>
    </>
  );
}
export function Onboarding() {
  const { data } = useApi<Status>("/console/status");
  return (
    <>
      <Head
        title="Get started with evidence."
        description="Try a fixture, inspect a report, then connect your own telemetry."
      />
      <div className="grid cols2">
        <div className="stack">
          <div className="reporthero">
            <p className="eyebrow">Choose your path</p>
            <h2>Start small. See every source.</h2>
            <p>
              Fixture mode uses canned synthetic observations. Live mode queries
              configured telemetry and needs working read permissions.
            </p>
            <Badge>{data?.mode || "unknown"} mode</Badge>
          </div>
          <div className="card">
            <h2>1. Run the fixture sample</h2>
            <p className="muted">
              A database-pool signature, the deterministic analyst and bounded
              tools. No paid key is needed. The worker must be running.
            </p>
            <SampleButton disabled={data?.mode !== "fixture"} />
            {data?.mode === "live" && (
              <p>
                Samples are disabled in live mode. Use the local lab
                instructions to inject a known failure.
              </p>
            )}
          </div>
          <div className="card">
            <h2>2. Connect the live lab</h2>
            <p className="muted">
              Configure Prometheus and Loki in deployment settings, start the
              demo stack, then run read-query tests for the actual service
              labels.
            </p>
            <Link href="/integrations">Verify integrations →</Link>
          </div>
          <div className="card">
            <h2>3. Enable alerts</h2>
            <p className="muted">
              Point Alertmanager at the backend{" "}
              <code>/webhooks/alertmanager</code> route. Supply the deployment
              WEBHOOK_TOKEN as a bearer credential in its private configuration.
            </p>
            <p className="tiny muted">
              Webhook credentials are separate from browser and operator
              credentials. See docs/full-stack-quickstart.md for the
              authenticated live-lab flow.
            </p>
          </div>
        </div>
        <SetupChecklist editable />
      </div>
    </>
  );
}
