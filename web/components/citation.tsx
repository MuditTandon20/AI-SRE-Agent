import {
  BookOpen,
  ChartLine,
  FileSearch,
  GitCommitHorizontal,
  History,
  ScrollText,
  Server,
  Waypoints,
} from "lucide-react";
import type { Evidence, Report } from "@/lib/schemas";
import { Badge } from "./shared";

const icons: Record<string, typeof FileSearch> = {
  logs: ScrollText,
  metrics: ChartLine,
  traces: Waypoints,
  change: GitCommitHorizontal,
  infrastructure: Server,
  runbook: BookOpen,
  history: History,
};
export function KindIcon({ kind, size = 14 }: { kind: string; size?: number }) {
  const Icon = icons[kind] ?? FileSearch;
  return <Icon size={size} aria-hidden="true" />;
}
export function Citation({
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
      type="button"
      className={`citation ${against ? "against" : ""}`}
      title={evidence.source}
      onClick={() => select(evidence)}
    >
      <KindIcon kind={evidence.kind} />
      {evidence.kind}
      <span className="sr-only">Open evidence {id}</span>
    </button>
  ) : (
    <Badge>Invalid citation: {id}</Badge>
  );
}
