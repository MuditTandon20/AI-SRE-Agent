import type { AuditEvent, Run } from "@/lib/schemas";

const steps = [
  ["Queued", "Accepted and saved"],
  ["Collecting evidence", "Bounded, read-only"],
  ["Analysing", "Comparing causes"],
  ["Report", "With its sources"],
];
// The step a live run is on, from its status and recorded events.
export function pipelineStep(
  run: Pick<Run, "status">,
  events: { kind: string }[],
) {
  if (run.status === "completed") return steps.length;
  if (run.status === "queued") return 0;
  return events.some((e) => e.kind.startsWith("model.")) ? 2 : 1;
}
export function Pipeline({ run, events }: { run: Run; events: AuditEvent[] }) {
  if (!["queued", "running", "completed"].includes(run.status)) return null;
  const current = pipelineStep(run, events);
  return (
    <ol className="pipeline" aria-label="Investigation progress">
      {steps.map(([label, detail], index) => (
        <li
          key={label}
          className={index < current ? "done" : index === current ? "now" : ""}
          aria-current={index === current ? "step" : undefined}
        >
          {label}
          <small>{index < current ? "Done" : detail}</small>
        </li>
      ))}
    </ol>
  );
}
