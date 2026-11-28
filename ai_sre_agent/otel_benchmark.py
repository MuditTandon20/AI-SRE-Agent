"""Reviewed benchmark aggregation with explicit denominators and missing cost values."""

import math
import statistics
from collections import Counter, defaultdict


def percentile(values, quantile):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * quantile) - 1)]


def summarize(records):
    statuses = Counter(row["status"] for row in records)
    reviewed = [row for row in records if row.get("score")]
    ranked = [
        row
        for row in reviewed
        if row.get("ground_truth", {}).get("flag")
        and isinstance(row["score"]["review"].get("ground_truth_rank"), int)
    ]
    citations = [
        item for row in reviewed for item in row["score"]["review"].get("citation_judgements", [])
    ]
    latencies = [
        row["first_useful_report_seconds"]
        for row in records
        if row.get("first_useful_report_seconds") is not None
    ]
    durations = [
        row["duration_seconds"] for row in records if row.get("duration_seconds") is not None
    ]
    tools = []
    for row in records:
        for event in row.get("timeline", {}).get("items", []):
            kind = event.get("kind", event.get("type", ""))
            if kind.startswith("tool."):
                tools.append(event)
    usage = [row.get("usage") or {} for row in records]
    costs = [item["cost_usd"] for item in usage if isinstance(item.get("cost_usd"), (int, float))]
    abstention_reviews = [
        row["score"]["review"]["abstention_appropriate"]
        for row in reviewed
        if type(row["score"]["review"].get("abstention_appropriate")) is bool
    ]
    by_scenario = defaultdict(list)
    for row in reviewed:
        by_scenario[row["scenario"]].append(row["score"]["total"])
    return {
        "schema_version": 1,
        "dataset": "otel-demo-reviewed-v1",
        "runs": len(records),
        "statuses": dict(statuses),
        "reviewed_runs": len(reviewed),
        "known_cause_reviewed_runs": len(ranked),
        "top1_accuracy": sum(row["score"]["review"]["ground_truth_rank"] == 1 for row in ranked)
        / len(ranked)
        if ranked
        else None,
        "top3_recall": sum(1 <= row["score"]["review"]["ground_truth_rank"] <= 3 for row in ranked)
        / len(ranked)
        if ranked
        else None,
        "reviewed_citations": len(citations),
        "citation_precision": sum(item["supports"] for item in citations) / len(citations)
        if citations
        else None,
        "completion_rate": statuses["complete"] / len(records) if records else None,
        "partial_report_rate": statuses["partial"] / len(records) if records else None,
        "latency_p50_seconds": statistics.median(latencies) if latencies else None,
        "latency_p95_seconds": percentile(latencies, 0.95),
        "duration_p50_seconds": statistics.median(durations) if durations else None,
        "duration_p95_seconds": percentile(durations, 0.95),
        "tool_calls": len(tools),
        "tool_error_rate": sum(
            event.get("kind", "") in {"tool.failed", "tool.timed_out"} for event in tools
        )
        / len(tools)
        if tools
        else None,
        "cost_usd": sum(costs) if len(costs) == len(records) and records else None,
        "known_cost_runs": len(costs),
        "abstention_reviewed_runs": len(abstention_reviews),
        "appropriate_abstention_rate": sum(abstention_reviews) / len(abstention_reviews)
        if abstention_reviews
        else None,
        "retry_runs": sum(row.get("investigation", {}).get("attempt", 0) > 1 for row in records),
        "input_tokens": sum(
            (item.get("provider_usage") or {}).get("input_tokens", 0) for item in usage
        )
        if any(item.get("provider_usage") for item in usage)
        else None,
        "output_tokens": sum(
            (item.get("provider_usage") or {}).get("output_tokens", 0) for item in usage
        )
        if any(item.get("provider_usage") for item in usage)
        else None,
        "score_variance": {
            name: statistics.pvariance(values) if len(values) > 1 else None
            for name, values in by_scenario.items()
        },
        "limitations": [
            "Human causal-support review required",
            "Small controlled lab dataset; not broad RCA accuracy",
            "Blocked runs are retained and never counted as passes",
            "Missing cost is unknown, not zero",
        ],
    }


def compare(current, baseline):
    if current["scenario"] != baseline["scenario"]:
        raise ValueError("Compare requires matching scenarios")
    deltas = {}
    for field in ("duration_seconds", "first_useful_report_seconds"):
        a, b = current.get(field), baseline.get(field)
        deltas[field] = a - b if a is not None and b is not None else None
    a, b = current.get("score"), baseline.get("score")
    deltas["score"] = a["total"] - b["total"] if a and b else None
    return {
        "scenario": current["scenario"],
        "current": current.get("score"),
        "baseline": baseline.get("score"),
        "deltas": deltas,
        "versions": [baseline.get("versions"), current.get("versions")],
        "statuses": [baseline["status"], current["status"]],
        "quality_regression": deltas["score"] < 0 if deltas["score"] is not None else None,
        "notes": "Report latency starts at alert submission; total duration includes fault settling. Compare matching settings and hardware",
    }
