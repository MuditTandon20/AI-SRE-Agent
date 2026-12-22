"use client";
import { useState } from "react";
import { Badge, Head, State, useApi } from "./shared";
import { date } from "@/lib/api-client";

interface Benchmark {
  id: string;
  dataset_id: string;
  dataset_sha256: string;
  provenance: string;
  model: string;
  cases: number;
  accuracy: number | null;
  abstention: number | null;
  citation_validity: number | null;
  latency_p95_seconds: number | null;
  cost_usd: number | null;
  created_at: string;
  limitations: string[];
}
const percentage = (n: number | null) =>
  n === null ? "Unknown" : `${(n * 100).toFixed(1)}%`;
export function Benchmarks() {
  const { data, error, isLoading, mutate } = useApi<{ items: Benchmark[] }>(
    "/console/benchmarks",
  );
  const [dataset, setDataset] = useState("");
  const groups = Array.from(
    new Set(data?.items.map((b) => b.dataset_sha256) || []),
  );
  const selected = groups.includes(dataset) ? dataset : groups[0];
  const items = data?.items.filter((b) => b.dataset_sha256 === selected) || [];
  return (
    <>
      <Head
        eyebrow="Evaluation"
        title="Model comparisons"
        description="Compare measurements from the same version of an evaluation dataset."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      <div className="card space-bottom">
        <label>
          Dataset version
          <select
            value={selected || ""}
            onChange={(e) => setDataset(e.target.value)}
          >
            {groups.map((hash) => (
              <option key={hash} value={hash}>
                {data?.items.find((b) => b.dataset_sha256 === hash)?.dataset_id}{" "}
                · {hash.slice(0, 12)}
              </option>
            ))}
          </select>
        </label>
        <p className="muted">
          {items[0]?.provenance ||
            "No evaluation results have been imported yet."}
        </p>
        <p className="tiny muted">
          Import completed evaluation artifacts with the administrator CLI. This
          view does not start model inference.
        </p>
      </div>
      <div className="card tablewrap">
        <table>
          <thead>
            <tr>
              <th>Model / measured</th>
              <th>Cases</th>
              <th>Top-1 accuracy</th>
              <th>Correct abstention</th>
              <th>Valid citations</th>
              <th>p95 latency</th>
              <th>Total cost</th>
            </tr>
          </thead>
          <tbody>
            {items.map((b) => (
              <tr key={b.id}>
                <td>
                  <b>{b.model}</b>
                  <small>{date(b.created_at)}</small>
                </td>
                <td>{b.cases}</td>
                <td>{percentage(b.accuracy)}</td>
                <td>{percentage(b.abstention)}</td>
                <td>{percentage(b.citation_validity)}</td>
                <td>
                  {b.latency_p95_seconds === null
                    ? "Unknown"
                    : `${b.latency_p95_seconds.toFixed(3)} s`}
                </td>
                <td>
                  {b.cost_usd === null
                    ? "Unknown"
                    : `$${b.cost_usd.toFixed(4)}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && !items.length && <State empty />}
      {items.length > 0 && (
        <div className="card space">
          <h2>Measurement limits</h2>
          <ul>
            {Array.from(new Set(items.flatMap((b) => b.limitations))).map(
              (text) => (
                <li key={text}>{text}</li>
              ),
            )}
          </ul>
        </div>
      )}
    </>
  );
}

interface DependencyGraph {
  nodes: { id: string }[];
  edges: { source: string; target: string; evidence_ids: string[] }[];
  reports_sampled: number;
  limitations: string[];
}
export function Dependencies() {
  const [query, setQuery] = useState("");
  const { data, error, isLoading, mutate } = useApi<DependencyGraph>(
    `/console/dependencies?${query}`,
  );
  const points = new Map(
    data?.nodes.map((node, i, nodes) => {
      const angle = (2 * Math.PI * i) / nodes.length;
      return [
        node.id,
        { x: 400 + 260 * Math.cos(angle), y: 220 + 160 * Math.sin(angle) },
      ];
    }),
  );
  return (
    <>
      <Head
        eyebrow="Trace evidence"
        title="Observed dependencies"
        description="Service relationships recorded in saved investigation traces."
      />
      <form
        className="card filters space-bottom"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          setQuery(
            new URLSearchParams({
              service: String(form.get("service")),
              environment: String(form.get("environment")),
            }).toString(),
          );
        }}
      >
        <label>
          Investigated service
          <input
            name="service"
            maxLength={100}
            placeholder="All permitted services"
          />
        </label>
        <label>
          Environment
          <input
            name="environment"
            maxLength={100}
            placeholder="All permitted environments"
          />
        </label>
        <button>Filter traces</button>
      </form>
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data && (
        <div className="card">
          <div className="row between">
            <h2>Observed service calls</h2>
            <Badge>{data.reports_sampled} reports sampled</Badge>
          </div>
          {data.nodes.length > 0 && data.nodes.length <= 30 && (
            <svg
              viewBox="0 0 800 440"
              role="img"
              aria-label="Observed service dependency graph. Relationships and evidence IDs are listed in the table below."
            >
              <defs>
                <marker
                  id="dependency-arrow"
                  viewBox="0 0 10 10"
                  refX="30"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
                </marker>
              </defs>
              {data.edges.map((edge) => {
                const a = points.get(edge.source),
                  b = points.get(edge.target);
                return (
                  a &&
                  b && (
                    <line
                      key={`${edge.source}:${edge.target}`}
                      x1={a.x}
                      y1={a.y}
                      x2={b.x}
                      y2={b.y}
                      stroke="currentColor"
                      opacity="0.5"
                      markerEnd="url(#dependency-arrow)"
                    />
                  )
                );
              })}
              {data.nodes.map((node) => {
                const p = points.get(node.id)!;
                return (
                  <g key={node.id}>
                    <circle cx={p.x} cy={p.y} r="9" fill="var(--accent)" />
                    <text
                      x={p.x}
                      y={p.y + 28}
                      textAnchor="middle"
                      fill="currentColor"
                      fontSize="12"
                    >
                      {node.id}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
          {!data.edges.length && (
            <p className="muted">
              No cross-service parent/child spans are available. Collect full
              traces containing both services to show relationships.
            </p>
          )}
          {data.edges.length > 0 && (
            <div className="tablewrap">
              <table>
                <thead>
                  <tr>
                    <th>Parent service</th>
                    <th>Child service</th>
                    <th>Evidence IDs</th>
                  </tr>
                </thead>
                <tbody>
                  {data.edges.map((edge) => (
                    <tr key={`${edge.source}:${edge.target}`}>
                      <td>{edge.source}</td>
                      <td>{edge.target}</td>
                      <td className="tiny">{edge.evidence_ids.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {data.limitations.map((text) => (
            <p className="tiny muted" key={text}>
              {text}
            </p>
          ))}
        </div>
      )}
    </>
  );
}
