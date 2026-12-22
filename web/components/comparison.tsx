"use client";
import Link from "next/link";
import { CheckCircle2, XCircle } from "lucide-react";
import { Badge, Head, State, useApi } from "./shared";

interface Score {
  measured: number;
  invalid: number;
  correct: number;
  answerable: { cases: number; correct: number };
  should_abstain: { cases: number; correct: number };
}
interface Row {
  case: number;
  scenario: string;
  expected: string | null;
  rules: { cause: string | null };
  llm: {
    cause: string | null;
    invalid: boolean;
    model: string;
    investigation_id: string;
    tools: string[];
    cost_usd: number | null;
    model_seconds: number | null;
  } | null;
}
interface Comparison {
  items: Row[];
  rules: Score;
  llm: Score & {
    models: string[];
    cost_usd: number | null;
    fallback_runs_retained: number;
  };
  limitations: string[];
  spend: {
    today_calls: number;
    daily_call_cap: number | null;
    today_usd: number;
    total_usd: number;
    daily_cap_usd: number | null;
    total_cap_usd: number | null;
  };
}
const usd = (n: number | null) =>
  n === null ? "Unknown" : n === 0 ? "$0" : `$${n.toFixed(4)}`;
const score = (s: { cases: number; correct: number }) =>
  s.cases ? `${s.correct} / ${s.cases}` : "Not measured";

function Answer({
  cause,
  expected,
  invalid = false,
}: {
  cause: string | null;
  expected: string | null;
  invalid?: boolean;
}) {
  return (
    <span className="answer">
      {cause === expected && !invalid ? (
        <CheckCircle2 size={15} className="right" aria-label="Correct" />
      ) : (
        <XCircle size={15} className="wrong" aria-label="Wrong" />
      )}
      {invalid ? "Invalid answer" : cause || "Abstained"}
    </span>
  );
}
export function AnalystComparison() {
  const { data, error, isLoading, mutate } = useApi<Comparison>(
    "/console/comparison",
    30000,
  );
  return (
    <>
      <Head
        eyebrow="Evaluation"
        title="LLM analyst vs rules"
        description="The same 30 test incidents, answered by an LLM that gathers its own evidence and by a fixed rule set."
      />
      <State error={error} loading={isLoading} retry={() => void mutate()} />
      {data && (
        <>
          <div className="card tablewrap space-bottom">
            <table>
              <thead>
                <tr>
                  <th>Analyst</th>
                  <th>Incidents run</th>
                  <th>Correct cause</th>
                  <th>Correctly abstained</th>
                  <th>Overall</th>
                  <th>Model cost</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <b>LLM agent</b>
                    <small>{data.llm.models.join(", ") || "No runs yet"}</small>
                  </td>
                  <td>{data.llm.measured} / 30</td>
                  <td>{score(data.llm.answerable)}</td>
                  <td>{score(data.llm.should_abstain)}</td>
                  <td>
                    {score({
                      cases: data.llm.measured,
                      correct: data.llm.correct,
                    })}
                  </td>
                  <td>{data.llm.measured ? usd(data.llm.cost_usd) : "—"}</td>
                </tr>
                <tr>
                  <td>
                    <b>Rules baseline</b>
                    <small>Signature matching, no model</small>
                  </td>
                  <td>{data.rules.measured} / 30</td>
                  <td>{score(data.rules.answerable)}</td>
                  <td>{score(data.rules.should_abstain)}</td>
                  <td>
                    {score({
                      cases: data.rules.measured,
                      correct: data.rules.correct,
                    })}
                  </td>
                  <td>$0</td>
                </tr>
              </tbody>
            </table>
            <p className="tiny muted">
              {data.spend.daily_call_cap !== null &&
                `Model requests today: ${data.spend.today_calls} of ${data.spend.daily_call_cap} allowed. `}
              Model spend today {usd(data.spend.today_usd)}
              {data.spend.daily_cap_usd !== null &&
                ` of a $${data.spend.daily_cap_usd} daily cap`}
              , {usd(data.spend.total_usd)} in total
              {data.spend.total_cap_usd !== null &&
                ` of a $${data.spend.total_cap_usd} cap`}
              . At the cap, or if the API fails, the rules take over and the
              report says so.
              {data.llm.fallback_runs_retained > 0 &&
                ` Stored reports that used the rules instead: ${data.llm.fallback_runs_retained}. They are not counted as LLM results.`}
            </p>
          </div>
          <div className="card space-bottom">
            <h2>How to read this</h2>
            {data.limitations.map((text) => (
              <p className="tiny muted bullet" key={text}>
                {text}
              </p>
            ))}
          </div>
          <div className="card tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Correct answer</th>
                  <th>LLM agent</th>
                  <th>Rules</th>
                  <th>Evidence the LLM asked for</th>
                  <th>Cost / model time</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.case}>
                    <td>
                      <b>{String(row.case).padStart(2, "0")}</b>
                      <small>{row.scenario.replaceAll("_", " ")}</small>
                    </td>
                    <td>{row.expected || "Abstain"}</td>
                    <td>
                      {row.llm ? (
                        <>
                          <Answer
                            cause={row.llm.cause}
                            expected={row.expected}
                            invalid={row.llm.invalid}
                          />
                          <small>
                            <Link
                              prefetch={false}
                              href={`/investigations/${row.llm.investigation_id}`}
                            >
                              Open report →
                            </Link>
                          </small>
                        </>
                      ) : (
                        <Badge>Not measured</Badge>
                      )}
                    </td>
                    <td>
                      <Answer cause={row.rules.cause} expected={row.expected} />
                    </td>
                    <td className="tiny">
                      {row.llm?.tools
                        .map((tool) => tool.replaceAll("_", " "))
                        .join(" → ")}
                    </td>
                    <td className="tiny">
                      {row.llm && (
                        <>
                          {usd(row.llm.cost_usd)}
                          <small>
                            {row.llm.model_seconds === null
                              ? "Unknown"
                              : `${row.llm.model_seconds.toFixed(1)} s`}
                          </small>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
