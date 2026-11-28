"use client";
import Link from "next/link";
import { useState } from "react";
import { date, mutation } from "@/lib/api-client";
import type { AuditEvent, Status } from "@/lib/schemas";
import { Badge, Events, Head, State, useApi } from "./shared";

export function Audit() {
  const [offset, setOffset] = useState(0);
  const { data, error, isLoading, mutate } = useApi<{
    items: AuditEvent[];
    integrity: string;
  }>(`/console/audit?limit=50&offset=${offset}`, 10000);
  return (
    <>
      <Head
        eyebrow="Policies & Audit"
        title="Every recorded step."
        description="Inspect server-generated activity and configuration changes. This event log has no verified tamper-evidence guarantee."
      />
      <div className="policystrip">
        <Badge>Read-only defaults</Badge>
        <Badge>Bounded tools</Badge>
        <Badge>Production remediation unavailable</Badge>
        <Badge>Integrity not verified</Badge>
      </div>
      <div className="card">
        <State error={error} loading={isLoading} retry={() => void mutate()} />
        {data && <Events items={data.items} />}
        <div className="pagination">
          <button
            disabled={!offset}
            onClick={() => setOffset(Math.max(0, offset - 50))}
          >
            Previous
          </button>
          <span className="tiny muted">Page {offset / 50 + 1}</span>
          <button
            disabled={!data || data.items.length < 50}
            onClick={() => setOffset(offset + 50)}
          >
            Next
          </button>
        </div>
      </div>
    </>
  );
}
interface Notification {
  id: string;
  investigation_id: string;
  channel: string;
  destination: string;
  mode: string;
  state: string;
  attempt: number;
  provider_id?: string;
  error?: string;
}
export function Notifications() {
  const { data, error, isLoading, mutate } = useApi<{ items: Notification[] }>(
    "/notifications",
    10000,
  );
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  return (
    <>
      <Head
        eyebrow="Delivery operations"
        title="Notifications"
        description="Latest 100 delivery records. Provider acceptance is distinct from confirmed delivery."
      />
      <div className="callout space-bottom">
        Fresh deployments keep notifications disabled. Configure destinations
        and severity filters in deployment settings. Retrying can send a real
        external message.
      </div>
      <div className="card">
        <State error={error} loading={isLoading} retry={() => void mutate()} />
        {message && (
          <p role="status" className="callout">
            {message}
          </p>
        )}
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Report / channel</th>
                <th>Destination</th>
                <th>State</th>
                <th>Mode / attempts</th>
                <th>Provider / error</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((n) => (
                <tr key={n.id}>
                  <td>
                    <Link href={`/investigations/${n.investigation_id}`}>
                      {n.investigation_id.slice(0, 8)} →
                    </Link>
                    <small>{n.channel}</small>
                  </td>
                  <td>{n.destination}</td>
                  <td>
                    <Badge>
                      {n.state === "accepted"
                        ? "accepted · delivery unverified"
                        : n.state}
                    </Badge>
                  </td>
                  <td>
                    {n.mode}
                    <small>{n.attempt} attempts</small>
                  </td>
                  <td>
                    {n.provider_id || "No provider ID"}
                    <small>{n.error || "No error recorded"}</small>
                  </td>
                  <td>
                    {n.state === "failed" ? (
                      <button
                        disabled={!!busy}
                        onClick={async () => {
                          if (
                            !window.confirm(
                              `Retry delivery to ${n.destination}? Reconcile provider acceptance first to avoid duplicate messages.`,
                            )
                          )
                            return;
                          setBusy(n.id);
                          try {
                            await mutation(`/notifications/${n.id}/retry`);
                            await mutate();
                            setMessage(
                              "Retry queued. Provider delivery is not yet confirmed.",
                            );
                          } catch (e) {
                            setMessage(
                              e instanceof Error ? e.message : "Retry failed",
                            );
                          } finally {
                            setBusy("");
                          }
                        }}
                      >
                        Retry delivery
                      </button>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data && !data.items.length && <State empty />}
      </div>
    </>
  );
}
interface Historical {
  id: string;
  title: string;
  content: string;
  source: string;
  created_at: string;
}
export function HistoryPage() {
  const [query, setQuery] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState("");
  const { data, error, isLoading, mutate } = useApi<{ items: Historical[] }>(
    query ? `/history?${query}` : null,
  );
  return (
    <>
      <Head
        eyebrow="Scoped knowledge"
        title="Report history"
        description="Archived reports are unverified historical context, never proof of a current cause."
      />
      <form
        className="card filters space-bottom"
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setQuery(
            new URLSearchParams({
              service: String(f.get("service")),
              environment: String(f.get("environment")),
              q: String(f.get("q")),
            }).toString(),
          );
        }}
      >
        <label>
          Service
          <input
            name="service"
            defaultValue="demo-service"
            required
            maxLength={100}
          />
        </label>
        <label>
          Environment
          <input
            name="environment"
            defaultValue="local"
            required
            maxLength={100}
          />
        </label>
        <label>
          Search terms
          <input
            name="q"
            placeholder="Database timeout"
            required
            maxLength={300}
          />
        </label>
        <button className="primary">Search history</button>
      </form>
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {message && (
        <p role="status" className="callout">
          {message}
        </p>
      )}
      {!query && (
        <div className="empty">
          Search within a service and environment to retrieve prior context.
        </div>
      )}
      {data?.items.map((h) => (
        <article className="card space" key={h.id}>
          <div className="cardhead">
            <h2>{h.title}</h2>
            <Badge>Unverified history</Badge>
          </div>
          <p className="tiny muted">{date(h.created_at)}</p>
          <pre>{h.content}</pre>
          <p className="tiny muted">Source reference: {h.source}</p>
          <button
            className="danger"
            disabled={!!busy}
            onClick={async () => {
              if (
                !window.confirm(
                  "Delete this historical index entry? The source report and audit events remain.",
                )
              )
                return;
              setBusy(h.id);
              try {
                await mutation(`/history/${h.id}`, {}, "DELETE");
                await mutate();
                setMessage(
                  "Historical index entry deleted. Source report retained.",
                );
              } catch (e) {
                setMessage(e instanceof Error ? e.message : "Delete failed");
              } finally {
                setBusy("");
              }
            }}
          >
            Delete history entry
          </button>
        </article>
      ))}
      {data && !data.items.length && <State empty />}
    </>
  );
}
export function Runbooks() {
  const { data, error, isLoading, mutate } = useApi<{
    items: { name: string; content: string }[];
  }>("/console/runbooks");
  return (
    <>
      <Head
        eyebrow="Operational knowledge"
        title="Runbooks"
        description="Bundled reference material. These documents provide context and do not establish a current root cause."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data?.items.map((r) => (
        <details className="card space" key={r.name}>
          <summary>
            <b>{r.name}</b>
            <span className="tiny muted"> · Bundled reference</span>
          </summary>
          <pre>{r.content}</pre>
        </details>
      ))}
      <p className="tiny muted">
        Custom runbook directories are configured by the deployment operator.
        This view lists bundled runbooks only.
      </p>
    </>
  );
}
export function Services() {
  const { data, error, isLoading, mutate } = useApi<{
    items: {
      service: string;
      environment: string;
      incidents: number;
      open_incidents: number;
    }[];
  }>("/console/services");
  return (
    <>
      <Head
        eyebrow="Service context"
        title="Services"
        description="Services observed in stored incidents. Counts do not imply live service health or a dependency graph."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      <div className="grid cols3">
        {data?.items.map((s) => (
          <article className="card" key={`${s.service}/${s.environment}`}>
            <Badge>{s.environment}</Badge>
            <h2 className="space">{s.service}</h2>
            <p>
              {s.open_incidents} open / {s.incidents} total incidents
            </p>
            <Link href="/incidents">Explore incidents →</Link>
          </article>
        ))}
      </div>
      {data && !data.items.length && <State empty />}
    </>
  );
}
export function SettingsPage() {
  const { data, error, isLoading, mutate } = useApi<Status>(
    "/console/status",
    15000,
  );
  return (
    <>
      <Head
        eyebrow="Workspace configuration"
        title="Settings & system status"
        description="Deployment-backed configuration and distinct dependency health states."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data && (
        <>
          <div className="stats">
            {[
              ["API", data.api],
              ["Database", data.database],
              ["Worker", data.worker],
              ["Model", data.ai.health],
            ].map(([label, state]) => (
              <div className="card" key={label}>
                <h2>{label}</h2>
                <p>
                  <Badge>{state}</Badge>
                </p>
              </div>
            ))}
          </div>
          <div className="grid cols2">
            <div className="card">
              <h2>Operational boundaries</h2>
              <dl>
                <dt>Execution mode</dt>
                <dd>
                  <Badge>{data.mode}</Badge>
                </dd>
                <dt>Worker last seen</dt>
                <dd>{date(data.worker_last_seen)}</dd>
                <dt>Notifications</dt>
                <dd>{data.notifications}</dd>
                <dt>Remediation</dt>
                <dd>{data.remediation}</dd>
                <dt>Report retention</dt>
                <dd>
                  {data.retention_days} days · Run the documented maintenance
                  job
                </dd>
              </dl>
              <h3>Investigation budgets</h3>
              <pre>{JSON.stringify(data.budgets, null, 2)}</pre>
            </div>
            <div className="card">
              <h2>Access & configuration</h2>
              <p className="muted">
                This release provides one shared operator workspace. Browser
                sessions use a separate console password. Operator, webhook,
                approver and delivery credentials remain server-side deployment
                settings.
              </p>
              <p className="muted">
                Role assignment and workspace renaming are unavailable. Use the
                private deployment environment for connector URLs, secret
                rotation, notification filters and retention settings.
              </p>
              <Link className="button" href="/settings/ai">
                Configure analyst →
              </Link>
              <h3 className="space">Retention semantics</h3>
              <p className="tiny muted">
                Deleting a history entry removes its retrieval index; it retains
                the original report. Audit events follow incident
                lifecycle/cascade rules. Telemetry source retention is
                controlled by each external system.
              </p>
            </div>
          </div>
        </>
      )}
    </>
  );
}
