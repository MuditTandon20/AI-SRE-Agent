import { z } from "zod";
export const evidenceSchema = z.object({
  id: z.string(),
  source: z.string(),
  kind: z.string(),
  observed_at: z.string(),
  retrieved_at: z.string(),
  query: z.string(),
  resource: z.string(),
  content: z.string(),
  source_url: z.string().nullable(),
  truncated: z.boolean(),
  synthetic: z.boolean(),
});
export const fixSchema = z.object({
  id: z.string(),
  title: z.string(),
  kind: z.enum(["undo", "mitigate", "fix"]),
  action: z.string(),
  why: z.string(),
  risk: z.enum(["low", "medium", "high"]),
  risk_note: z.string(),
  rollback: z.string(),
  verify: z.string(),
  evidence: z.array(z.string()),
});
export const reportSchema = z.object({
  investigation_id: z.string(),
  incident_id: z.number(),
  mode: z.enum(["fixture", "live", "provided"]),
  service: z.string(),
  environment: z.string(),
  generated_at: z.string(),
  provider: z.string(),
  model: z.string().nullable(),
  analysis: z.object({
    summary: z.string(),
    outcome: z.enum(["hypotheses", "insufficient_evidence"]),
    hypotheses: z.array(
      z.object({
        cause: z.string(),
        reasoning: z.string(),
        confidence: z.string(),
        supporting_evidence: z.array(z.string()),
        contradicting_evidence: z.array(z.string()),
      }),
    ),
    missing_evidence: z.array(z.string()),
    recommendations: z.array(z.string()),
  }),
  // Best first. Reports stored before fix options existed have none.
  fixes: z.array(fixSchema).default([]),
  fix_note: z.string().nullish(),
  evidence: z.array(evidenceSchema),
  limitations: z.array(z.string()),
  usage: z.record(z.string(), z.unknown()),
  timeline: z.array(z.record(z.string(), z.unknown())),
});
export const analystUsageSchema = z.object({
  steps: z.array(z.object({ tool: z.string(), reason: z.string() })).optional(),
  baseline: z
    .object({ outcome: z.string(), cause: z.string().nullable() })
    .optional(),
  fallback: z.object({ from: z.string(), reason: z.string() }).optional(),
});
export type Report = z.infer<typeof reportSchema>;
export type Evidence = z.infer<typeof evidenceSchema>;
export type FixOption = z.infer<typeof fixSchema>;
export interface Decision {
  id: number;
  created_at: string;
  decision: "approved" | "rejected";
  option_id: string | null;
  title: string | null;
  note: string;
  actor: string;
}
export interface Incident {
  id: number;
  title: string;
  service: string;
  environment: string;
  severity: string;
  status: string;
  detected_at: string;
  symptom: string;
  latest_run_status?: string;
  latest_run_id?: string;
}
export interface Run {
  id: string;
  incident_id?: number;
  status: string;
  mode: string;
  created_at: string;
  started_at?: string;
  finished_at?: string;
  error?: string;
  budget?: Record<string, number>;
  outcome?: string;
  // Null when the run has no fix options to decide on.
  decision?: "waiting" | "approved" | "rejected" | null;
}
export interface AuditEvent {
  id: number;
  incident_id?: number;
  investigation_id?: string;
  kind: string;
  created_at: string;
  details: Record<string, unknown>;
}
export interface AI {
  last_diagnostics?: {
    checked_at: string;
    provider: string;
    model: string;
    valid: boolean;
    latency_ms: number;
  } | null;
  provider: string;
  model: string;
  credential_configured: boolean;
  decision_provider: string;
  runtime: string;
  health: string;
  unavailable: string[];
}
export interface Status {
  api: string;
  database: string;
  worker: string;
  worker_last_seen: string | null;
  mode: string;
  ai: AI;
  notifications: string;
  remediation: string;
  retention_days: number;
  budgets: Record<string, number>;
}
export function runLabel(run: Run, report?: Report) {
  if (run.status !== "completed") return run.status;
  if (
    report?.analysis.outcome === "insufficient_evidence" ||
    run.outcome === "insufficient_evidence"
  )
    return "abstained";
  return report?.limitations.some((x) =>
    /unavailable|budget|truncat|could not/i.test(x),
  )
    ? "partial"
    : "completed";
}
export function safeSource(value?: string | null) {
  if (!value) return undefined;
  try {
    const u = new URL(value);
    return ["http:", "https:"].includes(u.protocol) &&
      !u.username &&
      !u.password
      ? u.href
      : undefined;
  } catch {
    return undefined;
  }
}
