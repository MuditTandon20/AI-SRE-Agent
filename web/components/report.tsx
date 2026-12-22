"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Download,
  ExternalLink,
  FileSearch,
  X,
} from "lucide-react";
import { api, date, mutation } from "@/lib/api-client";
import {
  analystUsageSchema,
  type AuditEvent,
  type Evidence,
  type Report,
  type Run,
  reportSchema,
  runLabel,
  safeSource,
} from "@/lib/schemas";
import { useDemoMode, useMember } from "./demo-mode";
import { Pipeline } from "./pipeline";
import { Badge, Events, Head, State, useApi } from "./shared";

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
  const [tab, setTab] = useState("Overview");
  const [selected, setSelected] = useState<Evidence | null>(null);
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const parsed = result.data ? reportSchema.safeParse(result.data) : undefined;
  const report = parsed?.success ? parsed.data : undefined;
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
        eyebrow="Investigation report"
        title={
          report
            ? `${report.service} investigation`
            : `Investigation ${id.slice(0, 8)}`
        }
        description="An inspectable assessment with its sources, uncertainty and execution history."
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
      {run.data && (
        <div className="reporthero">
          <div className="row between">
            <span className="mono tiny">{id}</span>
            <div className="row">
              <Badge>{run.data.mode}</Badge>
              <Badge>{runLabel(run.data, report)}</Badge>
            </div>
          </div>
          <h2>
            {report?.analysis.summary ||
              (active
                ? "Gathering bounded evidence…"
                : run.data.status === "failed"
                  ? "The investigation failed."
                  : run.data.status === "cancelled"
                    ? "The investigation was cancelled."
                    : "Waiting for the report.")}
          </h2>
          <p>
            {run.data.mode === "fixture"
              ? "Synthetic fixture evidence · This run does not describe production telemetry."
              : run.data.mode === "provided"
                ? "Evidence sent with the alert · The agent saw only what was sent; check coverage before acting."
                : "Live connector evidence · Check provenance and coverage before acting."}
          </p>
          <div className="reportmetrics">
            <div>
              <small>Created</small>
              <b>{date(run.data.created_at)}</b>
            </div>
            <div>
              <small>Provider / model</small>
              <b>
                {report
                  ? `${report.provider} / ${report.model || "signature baseline"}`
                  : "Not reported yet"}
              </b>
            </div>
            <div>
              <small>Reserved tool calls</small>
              <b>{run.data.budget?.tool_calls ?? "Not recorded"}</b>
            </div>
            <div>
              <small>Finished</small>
              <b>{date(run.data.finished_at)}</b>
            </div>
          </div>
          {run.data.error && <p>Error category: {run.data.error}</p>}
        </div>
      )}
      {run.data && active && (
        <Pipeline run={run.data} events={events.data?.items ?? []} />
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
          <ReportOverview report={report} select={setSelected} />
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
function Citation({
  id,
  report,
  select,
  against = false,
}: {
  id: string;
  report: Report;
  select: (e: Evidence) => void;
  against?: boolean;
}) {
  const evidence = report.evidence.find((e) => e.id === id);
  return evidence ? (
    <button
      className={`citation ${against ? "against" : ""}`}
      title={evidence.source}
      onClick={() => select(evidence)}
    >
      <FileSearch size={12} />
      {id.slice(0, 8)}
      <span className="sr-only">Open evidence {id}</span>
    </button>
  ) : (
    <Badge>Invalid citation: {id}</Badge>
  );
}
function ReportOverview({
  report,
  select,
}: {
  report: Report;
  select: (e: Evidence) => void;
}) {
  return (
    <div className="grid cols2">
      <div className="stack">
        <div className="card">
          <div className="cardhead">
            <h2>Ranked hypotheses</h2>
            <Badge>{report.analysis.outcome}</Badge>
          </div>
          {report.analysis.hypotheses.map((h, index) => (
            <article
              key={index}
              className={`hypothesis ${index === 0 ? "leading" : ""}`}
            >
              <div className="row between">
                <span className="eyebrow">
                  {index === 0 ? "Leading candidate" : `Candidate ${index + 1}`}
                </span>
                <Badge>{h.confidence} confidence</Badge>
              </div>
              <h3>{h.cause}</h3>
              <p className="muted">{h.reasoning}</p>
              <p className="tiny">
                <b>Supporting evidence</b>
              </p>
              <div className="row wrap">
                {h.supporting_evidence.map((id) => (
                  <Citation key={id} id={id} report={report} select={select} />
                ))}
              </div>
              <p className="tiny">
                <b>Contradictory evidence</b>
              </p>
              {h.contradicting_evidence.length ? (
                <div className="row wrap">
                  {h.contradicting_evidence.map((id) => (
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
                <p className="tiny muted">
                  No counter-evidence cited. This does not establish the absence
                  of contradictions.
                </p>
              )}
            </article>
          ))}
          {!report.analysis.hypotheses.length && (
            <div className="callout warning">
              <b>Insufficient evidence</b>
              <p>
                The analyst abstained. Collect the missing operational signals
                before drawing a conclusion.
              </p>
            </div>
          )}
          <p className="tiny muted">
            Confidence is qualitative and uncalibrated. No probability of
            correctness is implied.
          </p>
        </div>
        <div className="card">
          <h2>Suggested next checks</h2>
          <p className="tiny muted">
            Recommendations only · No actions executed
          </p>
          {report.analysis.recommendations.map((text, i) => (
            <div className="nextcheck" key={i}>
              <CheckCircle2 size={17} />
              <span>{text}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="stack">
        <AnalystCard report={report} />
        <div className="card uncertainty">
          <div className="cardhead">
            <h2>Unknowns & missing evidence</h2>
            <Badge>Review required</Badge>
          </div>
          {report.analysis.missing_evidence.map((text, i) => (
            <p className="bullet" key={i}>
              {text}
            </p>
          ))}
        </div>
        <div className="card">
          <h2>Limitations</h2>
          {report.limitations.map((text, i) => (
            <p className="tiny muted bullet" key={i}>
              {text}
            </p>
          ))}
        </div>
        <div className="card">
          <h2>Report provenance</h2>
          <dl>
            <dt>Service</dt>
            <dd>{report.service}</dd>
            <dt>Environment</dt>
            <dd>{report.environment}</dd>
            <dt>Generated</dt>
            <dd>{date(report.generated_at)}</dd>
            <dt>Evidence records</dt>
            <dd>{report.evidence.length}</dd>
            <dt>Usage</dt>
            <dd>
              <pre>{JSON.stringify(report.usage, null, 2)}</pre>
            </dd>
          </dl>
          <Link href={`/incidents/${report.incident_id}`}>
            Open incident INC-{report.incident_id} →
          </Link>
        </div>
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
            <b>{e.source}</b>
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
  const source = safeSource(item.source_url);
  return (
    <dialog
      ref={ref}
      className="drawer"
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="drawer-inner">
        <div className="cardhead">
          <div>
            <p className="eyebrow">Stored evidence</p>
            <h2>{item.source}</h2>
          </div>
          <button aria-label="Close evidence" onClick={close}>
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
