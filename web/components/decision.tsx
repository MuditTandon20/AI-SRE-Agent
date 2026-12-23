"use client";
import { useEffect, useRef, useState } from "react";
import { ApiError, date, mutation } from "@/lib/api-client";
import type { Decision, Evidence, FixOption, Report } from "@/lib/schemas";
import { Citation } from "./citation";
import { Badge } from "./shared";

const kinds = {
  undo: "Undoes the change",
  mitigate: "Stops the impact",
  fix: "Removes the cause",
};

function Mark({ approved }: { approved: boolean }) {
  return (
    <svg className="mark" viewBox="0 0 48 48" aria-hidden="true">
      <circle cx="24" cy="24" r="21" pathLength={1} />
      <path
        d={approved ? "M14 25l7 7 13-15" : "M16 16l16 16M32 16L16 32"}
        pathLength={1}
      />
    </svg>
  );
}
function Steps({ option }: { option: FixOption }) {
  return (
    <dl className="fixsteps">
      <dt>Do this</dt>
      <dd>{option.action}</dd>
      <dt>Check it worked</dt>
      <dd>{option.verify}</dd>
      <dt>To undo it</dt>
      <dd>{option.rollback}</dd>
    </dl>
  );
}
function Decided({
  decision,
  option,
  change,
  focus,
}: {
  decision: Decision;
  option?: FixOption;
  change?: () => void;
  focus: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const approved = decision.decision === "approved";
  useEffect(() => {
    // The button that was pressed is gone, so the result takes over the focus.
    if (focus) box.current?.focus();
  }, [focus]);
  return (
    <div
      ref={box}
      tabIndex={-1}
      role="status"
      className={`decided ${decision.decision}`}
    >
      <Mark approved={approved} />
      <div>
        <h2>
          {approved ? `Approved: ${decision.title}` : "All fixes rejected"}
        </h2>
        <p className="muted">
          By {decision.actor}, {date(decision.created_at)}.{" "}
          {approved &&
            "Nothing has been run. Make the change the way your team normally does."}
        </p>
        {decision.note && <blockquote>{decision.note}</blockquote>}
        {approved && option && <Steps option={option} />}
        {change && <button onClick={change}>Change decision</button>}
      </div>
    </div>
  );
}

export function FixOptions({
  report,
  decisions,
  canDecide,
  refresh,
  select,
}: {
  report: Report;
  decisions: Decision[];
  canDecide: boolean;
  refresh: () => Promise<unknown>;
  select: (e: Evidence) => void;
}) {
  const latest = decisions.at(0);
  const [chosen, setChosen] = useState(report.fixes[0]?.id);
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [decidedHere, setDecidedHere] = useState(false);
  const noteField = useRef<HTMLTextAreaElement>(null);

  if (!report.fixes.length)
    return (
      <section className="card">
        <h2>No fix to approve</h2>
        <p className="muted">
          {report.fix_note ||
            "This report is older than fix options. Investigate again to get them."}
        </p>
      </section>
    );
  if (latest && !changing)
    return (
      <>
        {error && (
          <p role="alert" className="callout warning">
            {error}. Your choice was not saved.
          </p>
        )}
        <Decided
          key={latest.id}
          decision={latest}
          option={report.fixes.find((x) => x.id === latest.option_id)}
          change={
            canDecide
              ? () => {
                  setError("");
                  setChanging(true);
                }
              : undefined
          }
          focus={decidedHere}
        />
      </>
    );

  async function decide(decision: Decision["decision"]) {
    setError("");
    if (decision === "rejected" && !note.trim()) {
      setError("Say why you reject them, so the next person knows.");
      noteField.current?.focus();
      return;
    }
    setBusy(true);
    try {
      await mutation(`/investigations/${report.investigation_id}/decision`, {
        decision,
        note,
        ...(decision === "approved" && { option_id: chosen }),
        replaces: latest?.id ?? null,
      });
      setDecidedHere(true);
      setChanging(false);
      setNote("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "The decision was not saved");
      // Show the decision this person had not seen before they choose again.
      if (e instanceof ApiError && e.status === 409) setChanging(false);
    } finally {
      await refresh();
      setBusy(false);
    }
  }
  return (
    <section className="card fixes">
      <h2>Choose a fix</h2>
      <p className="muted">{report.fix_note}</p>
      <fieldset>
        <legend className="sr-only">Fix options, best first</legend>
        {report.fixes.map((option, index) => {
          const on = option.id === chosen;
          return (
            <div className={`fix ${on ? "on" : ""}`} key={option.id}>
              <label>
                <input
                  type="radio"
                  name="fix"
                  checked={on}
                  onChange={() => setChosen(option.id)}
                />
                <span>
                  <b>{option.title}</b>
                  <small>
                    {kinds[option.kind]}
                    {index === 0 && ". Suggested first"}
                  </small>
                </span>
                <Badge>{`${option.risk} risk`}</Badge>
              </label>
              <div className="fixbody" inert={!on}>
                <div>
                  <p>{option.why}</p>
                  <Steps option={option} />
                  <p className="fixrisk">
                    <b>Risk:</b> {option.risk_note}
                  </p>
                  <div className="row wrap">
                    <span className="tiny muted">Based on</span>
                    {option.evidence.map((id) => (
                      <Citation
                        key={id}
                        id={id}
                        report={report}
                        select={select}
                      />
                    ))}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </fieldset>
      {canDecide ? (
        <>
          <label>
            Note (needed to reject)
            <textarea
              ref={noteField}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={3000}
              rows={2}
              placeholder="What you checked, or why none of these fit"
            />
          </label>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <div className="actions">
            <button
              className="primary"
              disabled={busy}
              onClick={() => void decide("approved")}
            >
              {busy ? "Saving…" : "Approve this fix"}
            </button>
            <button disabled={busy} onClick={() => void decide("rejected")}>
              Reject all
            </button>
            {changing && (
              <button disabled={busy} onClick={() => setChanging(false)}>
                Keep the decision
              </button>
            )}
          </div>
          <p className="tiny muted fixnote">
            Approving records your decision. It does not change your systems.
          </p>
        </>
      ) : (
        <p className="callout">
          In a workspace of your own, you approve one of these or reject them
          all.
        </p>
      )}
    </section>
  );
}
