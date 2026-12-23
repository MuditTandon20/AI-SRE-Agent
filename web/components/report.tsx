"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, Download, ExternalLink, X } from "lucide-react";
import { api, date, mutation } from "@/lib/api-client";
import {
  analystUsageSchema,
  type AuditEvent,
  type Decision,
  type Evidence,
  type Report,
  type Run,
  reportSchema,
  runLabel,
  safeSource,
} from "@/lib/schemas";
import { Citation, KindIcon } from "./citation";
import { FixOptions } from "./decision";
import { useDemoMode, useMember } from "./demo-mode";
import { Pipeline } from "./pipeline";
import { Badge, Events, Head, State, useApi } from "./shared";

const titles: Record<string, string> = {
  queued: "Waiting to start",
  running: "Investigating",
  failed: "The investigation stopped with an error",
  cancelled: "This investigation was stopped",
};
const sources: Record<string, string> = {
  fixture: "Synthetic fixture evidence",
  provided: "Uses only the evidence sent with the alert",
  live: "Evidence from your connected sources",
};
const allTabs = [
  "Overview",
  "Evidence",
  "Tool timeline",
  "Audit",
  "Human review",
];
export function InvestigationReport({ id }: { id: string }) {
  const demo = useDemoMode();
  const member = useMember();
  const tabs = demo ? allTabs.slice(0, -1) : allTabs;
  const run = useApi<Run>(`/investigations/${encodeURIComponent(id)}`, 3000);
  const completed = run.data?.status === "completed";
  const result = useApi<unknown>(
    completed ? `/investigations/${id}/report` : null,
  );
  const events = useApi<{ items: AuditEvent[] }>(
    run.data ? `/console/audit?investigation_id=${id}&limit=100` : null,
    completed ? 0 : 3000,
  );
  // Polling stops with the run, so fetch the events recorded since the last poll.
  const refreshEvents = events.mutate;
  useEffect(() => {
    if (completed) void refreshEvents();
  }, [completed, refreshEvents]);
  const canDecide = !demo || !!member;
  const decisions = useApi<{ items: Decision[] }>(
    completed && canDecide ? `/investigations/${id}/decisions` : null,
    15000,
  );
  const [tab, setTab] = useState("Overview");
  const [selected, setSelected] = useState<Evidence | null>(null);
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const parsed = result.data ? reportSchema.safeParse(result.data) : undefined;
  const report = parsed?.success ? parsed.data : undefined;
  const cause = report?.analysis.hypotheses.at(0)?.cause;
  const active = run.data && ["queued", "running"].includes(run.data.status);
  async function download(format: "json" | "markdown") {
    setActionError("");
    try {
      let content: string;
      if (format === "json")
        content = JSON.stringify(
          await api(`/investigations/${id}/report`),
          null,
          2,
        );
      else {
        const response = await fetch(
          `/api/backend/investigations/${id}/report?format=markdown`,
        );
        if (!response.ok) throw new Error("Report export failed");
        content = await response.text();
      }
      const url = URL.createObjectURL(
        new Blob([content], {
          type: format === "json" ? "application/json" : "text/markdown",
        }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = `investigation-${id}.${format === "json" ? "json" : "md"}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Export failed");
    }
  }
  return (
    <>
      <Head
        title={
          report
            ? (cause ?? "Not enough evidence to name a cause")
            : (titles[run.data?.status ?? ""] ??
              `Investigation ${id.slice(0, 8)}`)
        }
        description={report?.analysis.summary ?? ""}
        meta={
          run.data && (
            <>
              <Badge>{runLabel(run.data, report)}</Badge>
              {report && (
                <>
                  <Link href={`/incidents/${report.incident_id}`}>
                    INC-{report.incident_id}
                  </Link>
                  <span>
                    {report.service}, {report.environment}
                  </span>
                </>
              )}
              <span>{date(run.data.finished_at ?? run.data.created_at)}</span>
              {report && (
                <span>{report.model || "Rules baseline, no model"}</span>
              )}
              <span>{sources[run.data.mode]}</span>
            </>
          )
        }
      >
        {report && (
          <>
            <button onClick={() => void download("markdown")}>
              <Download size={14} />
              Markdown
            </button>
            <button onClick={() => void download("json")}>JSON</button>
            <button
              hidden={demo}
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await mutation(`/investigations/${id}/archive`);
                  setNotice("Archived as unverified historical context.");
                } catch (e) {
                  setActionError(
                    e instanceof Error ? e.message : "Archive failed",
                  );
                } finally {
                  setBusy(false);
                }
              }}
            >
              Archive report
            </button>
          </>
        )}
        {active && (!demo || member) && (
          <button
            className="danger"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await mutation(`/investigations/${id}/cancel`);
                await run.mutate();
                await events.mutate();
              } catch (e) {
                setActionError(
                  e instanceof Error ? e.message : "Cancellation failed",
                );
              } finally {
                setBusy(false);
              }
            }}
          >
            Cancel investigation
          </button>
        )}
      </Head>
      <State
        error={run.error}
        loading={run.isLoading}
        retry={() => void run.mutate()}
      />
      {actionError && (
        <p role="alert" className="callout error">
          {actionError}
        </p>
      )}
      {notice && (
        <p role="status" className="callout success">
          {notice}
        </p>
      )}
      {run.data?.error && (
        <p className="callout error">Error category: {run.data.error}</p>
      )}
      {run.data && (
        <Pipeline
          run={run.data}
          events={events.data?.items ?? []}
          report={report}
          decision={decisions.data && (decisions.data.items.at(0) ?? null)}
          canDecide={canDecide}
        />
      )}
      {active && (
        <div className="callout" role="status">
          <ActivityIndicator />
          This run refreshes every three seconds. A queued run needs a healthy
          worker. Refreshing this page does not start another run.
        </div>
      )}
      {completed && (
        <State
          error={
            result.error ||
            (parsed && !parsed.success
              ? new Error(
                  "Report schema is incompatible. Check matching frontend/backend versions.",
                )
              : undefined)
          }
          loading={result.isLoading}
          retry={() => void result.mutate()}
        />
      )}
      <div
        className="tabs"
        role="tablist"
        aria-label="Report sections"
        onKeyDown={(event) => {
          if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key))
            return;
          event.preventDefault();
          const index =
            event.key === "Home"
              ? 0
              : event.key === "End"
                ? tabs.length - 1
                : (tabs.indexOf(tab) +
                    (event.key === "ArrowRight" ? 1 : -1) +
                    tabs.length) %
                  tabs.length;
          setTab(tabs[index]);
          (event.currentTarget.children[index] as HTMLButtonElement).focus();
        }}
      >
        {tabs.map((t) => (
          <button
            key={t}
            role="tab"
            tabIndex={tab === t ? 0 : -1}
            aria-selected={tab === t}
            id={`tab-${t.replaceAll(" ", "-")}`}
            aria-controls="report-panel"
            className={t === tab ? "active" : ""}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>
      <div
        id="report-panel"
        role="tabpanel"
        aria-labelledby={`tab-${tab.replaceAll(" ", "-")}`}
      >
        {tab === "Overview" && report && (
          <ReportOverview report={report} select={setSelected}>
            {(!canDecide || decisions.data) && (
              <FixOptions
                key={id}
                report={report}
                decisions={decisions.data?.items ?? []}
                canDecide={canDecide}
                refresh={() =>
                  Promise.all([decisions.mutate(), events.mutate()])
                }
                select={setSelected}
              />
            )}
            <State
              error={decisions.error}
              retry={() => void decisions.mutate()}
            />
          </ReportOverview>
        )}
        {tab === "Overview" && !report && (
          <div className="card">
            <h2>Report not available</h2>
            <p className="muted">
              A report appears after the run completes. Tool activity and
              recorded audit events remain available in their tabs.
            </p>
          </div>
        )}
        {tab === "Evidence" && report && (
          <EvidenceList items={report.evidence} select={setSelected} />
        )}
        {tab === "Evidence" && !report && <State empty />}
        {(tab === "Tool timeline" || tab === "Audit") && (
          <div className="card">
            <div className="cardhead">
              <h2>
                {tab === "Audit" ? "Recorded audit events" : "Tool activity"}
              </h2>
              <span className="tiny muted">Latest 100 events · UTC</span>
            </div>
            <p className="muted tiny">
              {tab === "Audit"
                ? "Server event log; integrity and tamper evidence have not been verified. Missing actor/policy metadata is labelled explicitly."
                : "Server-recorded calls, outcomes and durations. Missing timing is not estimated by the browser."}
            </p>
            <State
              error={events.error}
              loading={events.isLoading}
              retry={() => void events.mutate()}
            />
            {events.data && (
              <Events
                items={
                  tab === "Audit"
                    ? events.data.items
                    : events.data.items.filter(
                        (e) =>
                          e.kind.startsWith("tool.") ||
                          e.kind.startsWith("model.") ||
                          /failed|cancel|budget|denied|retry/.test(e.kind),
                      )
                }
              />
            )}
          </div>
        )}
        {tab === "Human review" &&
          (report ? (
            <HumanReview id={id} />
          ) : (
            <div className="card">
              <p>Review is available when a persisted report exists.</p>
            </div>
          ))}
      </div>
      {selected && (
        <EvidenceDrawer item={selected} close={() => setSelected(null)} />
      )}
    </>
  );
}
function ActivityIndicator() {
  return <span className="pulse" aria-hidden="true" />;
}
function CitedEvidence({
  cause,
  report,
  select,
}: {
  cause: Report["analysis"]["hypotheses"][number];
  report: Report;
  select: (e: Evidence) => void;
}) {
  return (
    <div className="cited">
      <div>
        <span className="tiny muted">Supported by</span>
        <div className="row wrap">
          {cause.supporting_evidence.map((id) => (
            <Citation key={id} id={id} report={report} select={select} />
          ))}
        </div>
      </div>
      <div>
        <span className="tiny muted">Contradicted by</span>
        {cause.contradicting_evidence.length ? (
          <div className="row wrap">
            {cause.contradicting_evidence.map((id) => (
              <Citation
                key={id}
                id={id}
                report={report}
                select={select}
                against
              />
            ))}
          </div>
        ) : (
          <p className="tiny">Nothing cited, which does not rule it out</p>
        )}
      </div>
    </div>
  );
}
function ReportOverview({
  report,
  select,
  children,
}: {
  report: Report;
  select: (e: Evidence) => void;
  children: React.ReactNode;
}) {
  const [leading, ...others] = report.analysis.hypotheses;
  return (
    <div className="grid cols2">
      <div className="stack">
        <section className="card">
          {leading ? (
            <>
              <div className="cardhead">
                <h2>Why this cause</h2>
                <Badge>{leading.confidence} confidence</Badge>
              </div>
              <p>{leading.reasoning}</p>
              <CitedEvidence cause={leading} report={report} select={select} />
              <p className="tiny muted">
                The confidence is a judgement, not a measured probability.
              </p>
            </>
          ) : (
            <div className="callout warning">
              <b>Insufficient evidence</b>
              <p>
                The analyst named no cause. Collect the missing signals before
                drawing a conclusion.
              </p>
            </div>
          )}
        </section>
        {children}
        {!!others.length && (
          <section className="card">
            <h2>Other causes considered</h2>
            {others.map((cause, index) => (
              <article className="othercause" key={index}>
                <div className="row between">
                  <h3 className="causename">{cause.cause}</h3>
                  <Badge>{cause.confidence} confidence</Badge>
                </div>
                <p className="muted">{cause.reasoning}</p>
                <CitedEvidence cause={cause} report={report} select={select} />
              </article>
            ))}
          </section>
        )}
        <section className="card">
          <h2>What to check next</h2>
          {report.analysis.recommendations.map((text, i) => (
            <div className="nextcheck" key={i}>
              <ArrowRight size={16} />
              <span>{text}</span>
            </div>
          ))}
        </section>
      </div>
      <div className="stack">
        <section className="card uncertainty">
          <h2>Still unknown</h2>
          {report.analysis.missing_evidence.map((text, i) => (
            <p className="bullet" key={i}>
              {text}
            </p>
          ))}
        </section>
        <AnalystCard report={report} />
        <section className="card">
          <h2>About this report</h2>
          {report.limitations.map((text, i) => (
            <p className="tiny muted bullet" key={i}>
              {text}
            </p>
          ))}
          <details className="usage">
            <summary>Usage and limits recorded for this run</summary>
            <pre>{JSON.stringify(report.usage, null, 2)}</pre>
          </details>
        </section>
      </div>
    </div>
  );
}
function AnalystCard({ report }: { report: Report }) {
  const usage = analystUsageSchema.safeParse(report.usage.provider_usage);
  if (!usage.success) return null;
  const { steps, baseline, fallback } = usage.data;
  if (!steps?.length && !baseline && !fallback) return null;
  return (
    <div className="card">
      <h2>How this answer was reached</h2>
      {fallback && (
        <div className="callout warning">
          <b>Rules baseline used</b>
          <p>
            The {fallback.from} analyst was unavailable ({fallback.reason}), so
            the rules produced this report.
          </p>
        </div>
      )}
      {baseline && (
        <dl>
          <dt>LLM</dt>
          <dd>{report.analysis.hypotheses[0]?.cause || "Abstained"}</dd>
          <dt>Rules baseline</dt>
          <dd>{baseline.cause || "Abstained"}</dd>
        </dl>
      )}
      {steps?.map((step, i) => (
        <div className="agentstep" key={i}>
          <b>
            {i + 1}. {step.tool.replaceAll("_", " ")}
          </b>
          <p className="tiny muted">{step.reason}</p>
        </div>
      ))}
      {!!steps?.length && (
        <p className="tiny muted">
          The model chose each step and gave the reason shown.
        </p>
      )}
    </div>
  );
}
function EvidenceList({
  items,
  select,
}: {
  items: Evidence[];
  select: (e: Evidence) => void;
}) {
  const [filter, setFilter] = useState("");
  const filtered = items.filter((e) => !filter || e.kind === filter);
  return (
    <div className="card">
      <div className="cardhead">
        <h2>Evidence explorer</h2>
        <label>
          Source type
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">All types</option>
            {Array.from(new Set(items.map((e) => e.kind))).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
        </label>
      </div>
      <p className="tiny muted">
        Source observations are separate from the analyst’s interpretation.
        Retrieved content is untrusted data.
      </p>
      {filtered.map((e) => (
        <button className="evidencecard" key={e.id} onClick={() => select(e)}>
          <div className="row between">
            <b className="row">
              <KindIcon kind={e.kind} size={16} />
              {e.source}
            </b>
            <Badge>{e.synthetic ? "synthetic" : e.kind}</Badge>
          </div>
          <span className="mono tiny">{e.id}</span>
          <p>
            {e.content.slice(0, 240)}
            {e.content.length > 240 ? "…" : ""}
          </p>
          <span className="tiny muted">
            Observed {date(e.observed_at)} · {e.resource}
            {e.truncated ? " · Truncated" : ""}
          </span>
        </button>
      ))}
      {!filtered.length && <State empty />}
    </div>
  );
}
function EvidenceDrawer({
  item,
  close,
}: {
  item: Evidence;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  // The drawer slides out first; without motion it goes at once.
  function leave() {
    ref.current?.close();
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    setTimeout(close, calm ? 0 : 200);
  }
  const source = safeSource(item.source_url);
  return (
    <dialog
      ref={ref}
      className="drawer"
      onCancel={(e) => {
        e.preventDefault();
        leave();
      }}
      onClick={(e) => {
        if (e.target === ref.current) leave();
      }}
    >
      <div className="drawer-inner">
        <div className="cardhead">
          <div>
            <h2>{item.source}</h2>
          </div>
          <button aria-label="Close evidence" onClick={leave}>
            <X size={17} />
          </button>
        </div>
        <Badge>{item.synthetic ? "synthetic fixture" : item.kind}</Badge>
        <dl>
          <dt>Evidence ID</dt>
          <dd className="mono">{item.id}</dd>
          <dt>Resource</dt>
          <dd>{item.resource}</dd>
          <dt>Observed at</dt>
          <dd>{date(item.observed_at)}</dd>
          <dt>Retrieved at</dt>
          <dd>{date(item.retrieved_at)}</dd>
          <dt>Truncated</dt>
          <dd>{item.truncated ? "Yes; source context is incomplete" : "No"}</dd>
        </dl>
        <h3>Source observation</h3>
        <pre>{item.content}</pre>
        <h3>Query / provenance</h3>
        <pre>{item.query}</pre>
        <div className="actions">
          <button
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(item.id);
                setCopied(true);
              } catch {
                setCopied(false);
              }
            }}
          >
            {copied ? "Copied" : "Copy evidence ID"}
          </button>
          {source ? (
            <a
              className="button"
              href={source}
              target="_blank"
              rel="noopener noreferrer"
            >
              Source context <ExternalLink size={13} />
            </a>
          ) : (
            <span className="tiny muted">Source link unavailable</span>
          )}
        </div>
        <p className="tiny muted">
          A source observation alone does not prove causation. Displayed values
          are redacted by the backend; operators should review their source
          redaction policy.
        </p>
      </div>
    </dialog>
  );
}
interface SavedReview {
  id: string;
  disposition: string;
  note: string;
  actor: string;
  created_at: string;
}
function HumanReview({ id }: { id: string }) {
  const { data, error, mutate } = useApi<{ items: SavedReview[] }>(
    `/investigations/${id}/reviews`,
  );
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  return (
    <div className="grid cols2">
      <form
        className="card"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setMessage("");
          const form = e.currentTarget;
          const f = new FormData(form);
          try {
            await mutation(`/investigations/${id}/review`, {
              disposition: f.get("disposition"),
              note: f.get("note"),
            });
            form.reset();
            await mutate();
            setMessage("Review saved and recorded in the audit log.");
          } catch (e) {
            setMessage(e instanceof Error ? e.message : "Review failed");
          } finally {
            setBusy(false);
          }
        }}
      >
        <h2>Record your assessment</h2>
        <p className="muted">
          Feedback supports review; it is not diagnostic ground truth.
        </p>
        <fieldset>
          <legend>Disposition</legend>
          {[
            ["accepted", "Accept assessment"],
            ["rejected", "Reject assessment"],
            ["needs_evidence", "Need more evidence"],
          ].map(([value, label]) => (
            <label className="checkline" key={value}>
              <input name="disposition" type="radio" value={value} required />
              {label}
            </label>
          ))}
        </fieldset>
        <label>
          Review note
          <textarea
            name="note"
            minLength={1}
            maxLength={3000}
            required
            rows={5}
            placeholder="Explain your assessment and any independent evidence."
          />
        </label>
        <button className="primary" disabled={busy}>
          {busy ? "Saving…" : "Submit review"}
        </button>
        {message && <p role="status">{message}</p>}
      </form>
      <div className="card">
        <h2>Previous reviews</h2>
        <State error={error} retry={() => void mutate()} />
        {data?.items.map((r) => (
          <article className="hypothesis" key={r.id}>
            <Badge>{r.disposition}</Badge>
            <p>{r.note}</p>
            <small>
              {r.actor} · {date(r.created_at)}
            </small>
          </article>
        ))}
        {data && !data.items.length && <State empty />}
      </div>
    </div>
  );
}
