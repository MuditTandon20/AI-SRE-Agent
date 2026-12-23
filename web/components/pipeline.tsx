import { Check, X } from "lucide-react";
import type { AuditEvent, Decision, Report, Run } from "@/lib/schemas";

const labels = [
  "Alert received",
  "Evidence",
  "Cause and fixes",
  "Your decision",
];
// The step a run is on, from its status and recorded events, never from a timer.
export function pipelineStep(
  run: Pick<Run, "status">,
  events: { kind: string }[],
  waiting = false,
) {
  if (run.status === "completed") return waiting ? 3 : labels.length;
  if (run.status === "queued") return 0;
  return events.some((e) => e.kind.startsWith("model.")) ? 2 : 1;
}
const count = (n: number, one: string, many = one + "s") =>
  `${n} ${n === 1 ? one : many}`;

// The line every incident follows, from the alert to a person's decision.
export function Pipeline({
  run,
  events,
  report,
  decision,
  canDecide,
}: {
  run: Run;
  events: AuditEvent[];
  report?: Report;
  // Null when nobody has decided, undefined while that is not known.
  decision?: Decision | null;
  canDecide: boolean;
}) {
  if (!["queued", "running", "completed"].includes(run.status)) return null;
  const waiting = !!report?.fixes.length && !decision;
  const current = pipelineStep(run, events, waiting);
  const read = events.filter((e) => e.kind === "tool.success").length;
  const causes = report?.analysis.hypotheses.length;
  const details = [
    current === 0
      ? "Waiting for a worker"
      : new Date(run.created_at).toISOString().slice(11, 16) + " UTC",
    report
      ? count(report.evidence.length, "source")
      : read
        ? `${count(read, "source")} read`
        : "Read-only and limited",
    !report
      ? "Comparing causes"
      : causes
        ? `${count(causes, "cause")}, ${count(report.fixes.length, "fix", "fixes")}`
        : "No cause supported",
    decision
      ? `${decision.decision === "approved" ? "Approved" : "Rejected"} by ${decision.actor}`
      : report && !waiting
        ? "Nothing to approve"
        : !canDecide
          ? "Left to a person"
          : decision === null
            ? "Waiting for you"
            : "",
  ];
  return (
    <ol className="path" aria-label="Investigation progress">
      {labels.map((label, index) => (
        <li
          key={label}
          style={{ "--step": index } as React.CSSProperties}
          className={index < current ? "done" : index === current ? "now" : ""}
          aria-current={index === current ? "step" : undefined}
        >
          <span className="pathdot" aria-hidden="true">
            {index < current &&
              (index === 3 && decision?.decision === "rejected" ? (
                <X size={13} strokeWidth={3} />
              ) : (
                <Check size={13} strokeWidth={3} />
              ))}
          </span>
          <b>{label}</b>
          <small>{index > current ? "" : details[index]}</small>
        </li>
      ))}
    </ol>
  );
}
