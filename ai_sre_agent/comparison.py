"""LLM analyst next to the rules baseline on the 30 synthetic incidents.

Both columns come from the same scenarios and the same cause labels. LLM rows are read
from persisted investigation reports, so every number links to an inspectable run.
"""

from psycopg.rows import dict_row

from ai_sre_agent.connectors import Connectors
from ai_sre_agent.providers import deterministic_analysis
from ai_sre_agent.scenarios import expected_outcome, scenario_names

LIMITATIONS = [
    "The 30 incidents are synthetic. This is not a measure of real-world diagnostic accuracy.",
    "Each log line contains an error name the rules were written to match, so the rules score "
    "perfectly by construction. The useful question is how close the LLM gets without being "
    "given those rules, and whether it abstains when the evidence is missing or contradictory.",
    "Both analysts choose from the same nine cause labels or abstain.",
    "LLM results are each incident's most recent completed LLM run and can change between runs.",
    "If the LLM's answer is malformed or cites evidence that does not exist, the report abstains, "
    "but this page counts it as wrong.",
    "Costs are upper bounds: cached input is priced as ordinary input.",
]


def case_number(scenario):
    return scenario_names().index(scenario) + 1


def baseline(settings, scenario):
    incident = {"service": "demo-service", "environment": "local"}
    analysis = deterministic_analysis(Connectors(settings).fixture(incident, scenario))
    return analysis.hypotheses[0].cause if analysis.hypotheses else None


def summary(rows, key):
    measured = [row for row in rows if row[key] is not None]
    positive = [row for row in measured if row["expected"] is not None]
    negative = [row for row in measured if row["expected"] is None]

    def count(items):
        # An unusable answer becomes a forced abstention in the report; never score it as right.
        return sum(
            row[key]["cause"] == row["expected"] and not row[key].get("invalid") for row in items
        )

    return {
        "measured": len(measured),
        "invalid": sum(bool(row[key].get("invalid")) for row in measured),
        "correct": count(measured),
        "answerable": {"cases": len(positive), "correct": count(positive)},
        "should_abstain": {"cases": len(negative), "correct": count(negative)},
    }


def compare(conn, settings):
    names = scenario_names()
    with conn.cursor(row_factory=dict_row) as cur:
        runs = cur.execute(
            "SELECT DISTINCT ON (v.scenario) v.scenario,v.id,v.incident_id,v.finished_at,"
            "r.body->>'model' AS model,r.body->'analysis' AS analysis,"
            "r.body->'usage'->'provider_usage' AS usage "
            "FROM investigations v JOIN reports r ON r.investigation_id=v.id "
            "WHERE v.mode='fixture' AND v.scenario=ANY(%s) "
            "AND r.body->>'provider'<>'deterministic' "
            "ORDER BY v.scenario,v.finished_at DESC",
            (names,),
        ).fetchall()
        fallbacks = cur.execute(
            "SELECT count(*) AS n FROM reports WHERE body->'usage'->'provider_usage' ? 'fallback'"
        ).fetchone()["n"]
    latest = {run["scenario"]: run for run in runs}
    rows = []
    for name in names:
        run, llm = latest.get(name), None
        if run:
            hypotheses, usage = run["analysis"]["hypotheses"], run["usage"] or {}
            llm = {
                "cause": hypotheses[0]["cause"] if hypotheses else None,
                "invalid": "invalid_answer" in usage,
                "model": run["model"],
                "investigation_id": run["id"],
                "finished_at": run["finished_at"],
                "tools": [step["tool"] for step in usage.get("steps", [])],
                "cost_usd": usage.get("cost_usd"),
                "model_seconds": usage.get("model_seconds"),
            }
        rows.append(
            {
                "case": case_number(name),
                "scenario": name,
                "expected": expected_outcome(name),
                "rules": {"cause": baseline(settings, name)},
                "llm": llm,
            }
        )
    costs = [row["llm"]["cost_usd"] for row in rows if row["llm"]]
    return {
        "items": rows,
        "rules": summary(rows, "rules"),
        "llm": {
            **summary(rows, "llm"),
            "models": sorted({row["llm"]["model"] for row in rows if row["llm"]}),
            "cost_usd": sum(costs) if costs and None not in costs else None,
            "fallback_runs_retained": fallbacks,
        },
        "limitations": LIMITATIONS,
    }
