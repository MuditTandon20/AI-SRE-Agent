"use client";
import Link from "next/link";
import useSWR from "swr";
import { ApiError, api, date } from "@/lib/api-client";
import type { AuditEvent, Incident, Run } from "@/lib/schemas";
import { runLabel } from "@/lib/schemas";

export function useApi<T>(path: string | null, poll = 0) {
  return useSWR<T>(path, api<T>, {
    refreshInterval: poll,
    shouldRetryOnError: false,
    revalidateOnFocus: true,
  });
}
export function Badge({ children }: { children: React.ReactNode }) {
  const value = String(children).toLowerCase();
  const tone = /failed|invalid|sev1|rejected|denied|high risk/.test(value)
    ? "red"
    : /degraded|partial|abstain|unknown|unavailable|sev2|pending|queued|needs|fixture|waiting|medium risk/.test(
          value,
        )
      ? "amber"
      : /healthy|completed|delivered|passed|accepted|resolved|approved|low risk/.test(
            value,
          )
        ? "green"
        : "blue";
  const live = value === "running" ? "live" : "";
  return <span className={`badge ${tone} ${live}`}>{children}</span>;
}
export function State({
  error,
  loading,
  empty,
  retry,
}: {
  error?: Error;
  loading?: boolean;
  empty?: boolean;
  retry?: () => void;
}) {
  if (error)
    return (
      <div className="callout error" role="alert">
        <b>Unable to load this view</b>
        <p>{error.message}</p>
        {error instanceof ApiError && error.status === 401 ? (
          <Link href="/login">Sign in again →</Link>
        ) : (
          <button onClick={retry}>Try again</button>
        )}
      </div>
    );
  if (loading)
    return (
      <div className="skeleton" role="status">
        <span className="sr-only">Loading workspace data…</span>
        <i />
        <i />
        <i />
      </div>
    );
  if (empty)
    return (
      <div className="empty">
        <b>Nothing here yet</b>
        <p>
          Data will appear after an investigation or a configured source returns
          results.
        </p>
        <Link href="/onboarding">Open getting started →</Link>
      </div>
    );
  return null;
}
export function Head({
  eyebrow,
  title,
  description,
  meta,
  children,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  meta?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="pagehead">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1>{title}</h1>
        {description && <p className="muted">{description}</p>}
        {meta && <div className="meta">{meta}</div>}
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
// Table links are not prefetched: a page of rows would cost a request each, and visitors to
// the public demo have a request limit.
export function IncidentTable({ items }: { items: Incident[] }) {
  return (
    <div className="tablewrap">
      <table>
        <thead>
          <tr>
            <th>Incident</th>
            <th>Severity</th>
            <th>Service / environment</th>
            <th>First seen</th>
            <th>Lifecycle</th>
            <th>Latest run</th>
          </tr>
        </thead>
        <tbody>
          {items.map((i) => (
            <tr key={i.id}>
              <td>
                <Link
                  className="strong"
                  prefetch={false}
                  href={`/incidents/${i.id}`}
                >
                  {i.title}
                </Link>
                <small>INC-{i.id}</small>
              </td>
              <td>
                <Badge>{i.severity}</Badge>
              </td>
              <td>
                {i.service}
                <small>{i.environment}</small>
              </td>
              <td className="tiny">{date(i.detected_at)}</td>
              <td>
                <Badge>{i.status}</Badge>
              </td>
              <td>
                {i.latest_run_id ? (
                  <Link
                    prefetch={false}
                    href={`/investigations/${i.latest_run_id}`}
                  >
                    <Badge>{i.latest_run_status}</Badge>
                  </Link>
                ) : (
                  "No runs"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!items.length && <State empty />}
    </div>
  );
}
export function Runs({ items }: { items: Run[] }) {
  return (
    <div className="tablewrap">
      <table>
        <thead>
          <tr>
            <th>Investigation</th>
            <th>Outcome</th>
            <th>Fix decision</th>
            <th>Started</th>
            <th>Finished</th>
          </tr>
        </thead>
        <tbody>
          {items.map((r) => (
            <tr key={r.id}>
              <td>
                <Link
                  className="mono"
                  prefetch={false}
                  href={`/investigations/${r.id}`}
                >
                  {r.id.slice(0, 8)} →
                </Link>
                {r.incident_id && <small>INC-{r.incident_id}</small>}
              </td>
              <td>
                <Badge>{runLabel(r)}</Badge>
                <small>{r.mode}</small>
              </td>
              <td>
                {r.decision ? (
                  <Badge>{r.decision}</Badge>
                ) : (
                  <span className="muted">Nothing to decide</span>
                )}
              </td>
              <td className="tiny">{date(r.created_at)}</td>
              <td className="tiny">{date(r.finished_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!items.length && <State empty />}
    </div>
  );
}
export function Events({ items }: { items: AuditEvent[] }) {
  return (
    <div className="eventlist">
      {items.map((e) => (
        <details key={e.id} className="event">
          <summary>
            <span className="eventdot" />
            <span>
              <b>{e.kind}</b>
              <small>{date(e.created_at)}</small>
            </span>
            <Badge>
              {String(e.details.status || e.details.actor || "recorded")}
            </Badge>
          </summary>
          <dl>
            <dt>Event ID</dt>
            <dd>{e.id}</dd>
            <dt>Incident / run</dt>
            <dd>
              {e.incident_id || "workspace"} /{" "}
              {e.investigation_id || "not recorded"}
            </dd>
            <dt>Actor / policy</dt>
            <dd>
              {String(e.details.actor || "not recorded")} /{" "}
              {String(e.details.policy || "not recorded")}
            </dd>
          </dl>
          <pre>{JSON.stringify(e.details, null, 2)}</pre>
        </details>
      ))}
      {!items.length && <State empty />}
    </div>
  );
}
