"""Bounded single-orchestrator graph with durable, fenced stage checkpoints."""

import json
import time
from collections import defaultdict, deque
from typing import TypedDict
from uuid import UUID, uuid5

from langgraph.graph import END, START, StateGraph

from ai_sre_agent import agent
from ai_sre_agent.connectors import ConnectorError, Connectors
from ai_sre_agent.domain import Analysis, Evidence, Report, utcnow
from ai_sre_agent.fixes import fix_options
from ai_sre_agent.fixture_evidence import TOOLS as FIXTURE_TOOLS
from ai_sre_agent.incidents import IncidentRepository
from ai_sre_agent.providers import (
    PROMPT_VERSION,
    JevDecisionAdapter,
    RuleDecisionAdapter,
    analyst_provider,
    check_citations,
    deterministic_analysis,
    insufficient,
)
from ai_sre_agent.safety import Budget, BudgetExceeded, redact
from ai_sre_agent.spend import SpendLedger, usage_cost

# Kept back from model calls so a slow provider still leaves time for the rules fallback.
FALLBACK_SECONDS = 15

# Hosted workspaces: each agent tool reads one kind of evidence sent with the alert.
PROVIDED_TOOLS = {
    "query_metrics": "metrics",
    "query_logs": "logs",
    "query_traces": "traces",
    "list_recent_changes": "changes",
    "get_pod_status": "infrastructure",
}
EVIDENCE_KIND = {"changes": "change"}


class InvestigationState(TypedDict, total=False):
    evidence: list[dict]
    limitations: list[str]
    analysis: dict
    provider_usage: dict
    report: dict
    provider: str
    model: str | None
    # Agent loop only.
    transcript: list[dict]
    steps: list[dict]
    pending: dict | None
    counts: dict
    fallback: str


def rules_view(analysis):
    return {
        "outcome": analysis.outcome,
        "cause": analysis.hypotheses[0].cause if analysis.hypotheses else None,
    }


def investigate(job, store, settings, connectors=None):
    if job["mode"] != settings.execution_mode:
        raise ValueError("Worker execution mode differs from queued investigation")
    incident = IncidentRepository(store.pool).get(job["incident_id"])
    connectors = connectors or Connectors(settings)
    remaining = settings.investigation_seconds - (utcnow() - job["started_at"]).total_seconds()
    budget = Budget(
        remaining, settings.max_tool_calls, settings.max_model_calls, dict(job["budget"])
    )

    reserved = dict(job["budget"])

    def model_provider():
        provider = analyst_provider(settings, connectors.http)
        provider.spend = SpendLedger(store.pool, settings)
        return provider

    def model_timeout():
        available = budget.remaining() - FALLBACK_SECONDS
        if available < 1:
            raise BudgetExceeded("No time left for a model call")
        return min(settings.model_timeout_seconds, available)

    def call(name, operation):
        started = utcnow()
        timer = time.monotonic()
        status, error_type, result = "success", None, []
        try:
            budget.remaining()
            reserved.update(store.reserve(job, "tool", settings))
            # A connector cannot receive a timeout longer than the investigation remainder.
            connectors.http.timeout = min(settings.connector_timeout_seconds, budget.remaining())
            result = operation()
            budget.remaining()
            return result, None
        except BudgetExceeded:
            status, error_type = "policy_denied", "BudgetExceeded"
            raise
        except (ConnectorError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            status = (
                "timed_out"
                if "timeout" in str(exc).lower() or "deadline" in str(exc).lower()
                else "failed"
            )
            error_type = type(exc).__name__
            return [], f"{name}: {type(exc).__name__}; evidence unavailable"
        finally:
            store.activity(
                job,
                "tool." + status,
                {
                    "actor": "investigation-worker",
                    "tool": name,
                    "status": status,
                    "started_at": started.isoformat(),
                    "finished_at": utcnow().isoformat(),
                    "duration_ms": round((time.monotonic() - timer) * 1000),
                    "attempt": job["attempt"],
                    "error_class": error_type,
                    "evidence_ids": [item.id for item in result],
                    "response_bytes": sum(len(item.model_dump_json().encode()) for item in result),
                },
            )

    def historical_context():
        rows = store.history(
            incident["service"],
            incident["environment"],
            incident["title"] + " " + incident["symptom"],
        )
        return [
            Evidence(
                source="history:" + str(row["id"]),
                kind="history",
                observed_at=row["created_at"],
                query="scoped keyword retrieval",
                resource=incident["service"],
                content="UNVERIFIED HISTORICAL CONTEXT: " + row["content"],
                source_url=row["source"],
            )
            for row in rows
        ]

    sent = store.provided_evidence(job["incident_id"]) if job["mode"] == "provided" else []

    def provided(kind):
        return [
            Evidence(
                # Stable within a run, distinct between runs of the same incident.
                id=str(uuid5(UUID(str(job["id"])), str(row["id"]))),
                source="sent:" + row["source"],
                kind=EVIDENCE_KIND.get(kind, kind),
                observed_at=row["observed_at"],
                query="sent with the alert",
                resource=incident["service"],
                content=row["content"],
            )
            for row in sent
            if row["kind"] == kind
        ]

    def agent_tools():
        """Tool name -> (fixed-pipeline operation it replaces, read-only operation)."""
        if job["mode"] == "provided":
            kinds = {row["kind"] for row in sent}
            tools = {
                name: ("sent:" + kind, lambda kind=kind: provided(kind))
                for name, kind in PROVIDED_TOOLS.items()
                if kind in kinds
            }
        elif job["mode"] == "fixture":
            tools = {
                "query_logs": ("fixture", lambda: connectors.fixture(incident, job["scenario"]))
            }
            for name in FIXTURE_TOOLS:
                tools[name] = (
                    name,
                    lambda name=name: connectors.fixture_tool(incident, job["scenario"], name),
                )
        else:
            logs, traces = settings.logs_backend, settings.traces_backend
            tools = {
                "query_metrics": ("prometheus", lambda: connectors.prometheus(incident)),
                "query_logs": (logs, lambda: getattr(connectors, logs)(incident)),
            }
            if getattr(settings, traces + "_url"):
                tools["query_traces"] = (traces, lambda: getattr(connectors, traces)(incident))
            if settings.github_repository:
                tools["list_recent_changes"] = ("github", lambda: connectors.github(incident))
            if settings.kubernetes_url:
                tools["get_pod_status"] = ("kubernetes", lambda: connectors.kubernetes(incident))
            tools["search_history"] = ("history", historical_context)
        tools["search_runbooks"] = ("runbooks", lambda: connectors.runbooks(incident))
        return tools

    def decide(state):
        """Model turn: choose the next evidence tool, or submit the analysis."""
        cached = store.load_checkpoint(job, "agent")
        if cached is not None:
            return cached
        steps = state.get("steps", [])
        transcript = state.get("transcript") or agent.opening(incident)
        evidence = [Evidence.model_validate(x) for x in state.get("evidence", [])]
        counts = dict(state.get("counts", {}))
        limitations = list(state.get("limitations", []))
        available = [name for name in agent_tools() if name not in {s["tool"] for s in steps}]
        timer = time.monotonic()
        try:
            budget.remaining()
            reserved.update(store.reserve(job, "model", settings))
            connectors.http.timeout = model_timeout()
            final = (
                not available
                or reserved.get("model_calls", 0) >= settings.max_model_calls
                or reserved.get("tool_calls", 0) >= settings.max_tool_calls
            )
            call_, arguments, output, usage = agent.choose(
                model_provider(),
                transcript,
                available,
                evidence,
                final=final,
                closed_labels=job["mode"] == "fixture",
            )
            cost = usage_cost(settings, usage)
            for key in ("input_tokens", "output_tokens"):
                counts[key] = counts.get(key, 0) + int(usage.get(key) or 0)
            counts["cost_usd"] = (
                None
                if cost is None or counts.get("cost_usd", 0) is None
                else counts.get("cost_usd", 0) + cost
            )
            counts["model_seconds"] = round(
                counts.get("model_seconds", 0) + time.monotonic() - timer, 3
            )
            tool = call_["name"]
            details = {"tool": tool, "turn": reserved.get("model_calls")}
            if tool != agent.SUBMIT:
                details["reason"] = str(redact(str(arguments.get("reason", ""))))[:300]
                record_decision("success", timer, details)
                return {
                    "transcript": transcript + output,
                    "counts": counts,
                    "pending": {"call": call_, **details},
                }
            analysis = agent.submitted(arguments)
            check_citations(analysis, evidence)
            record_decision("success", timer, {**details, "outcome": analysis.outcome})
        except (ConnectorError, BudgetExceeded) as exc:
            record_decision("failed", timer, {"error_class": type(exc).__name__})
            return {
                "fallback": type(exc).__name__,
                "counts": counts,
                "limitations": limitations,
            }
        except (ValueError, TypeError) as exc:
            record_decision("failed", timer, {"error_class": type(exc).__name__})
            analysis = insufficient(
                "Model analysis could not be validated; engineer review required"
            )
            limitations.append("model: " + type(exc).__name__)
            counts["invalid_answer"] = type(exc).__name__
        baseline = deterministic_analysis(
            connectors.fixture(incident, job["scenario"]) if job["mode"] == "fixture" else evidence
        )
        result = {
            "evidence": state.get("evidence", []),
            "limitations": limitations,
            "analysis": redact(analysis.model_dump(mode="json")),
            "provider_usage": {
                **counts,
                "analyst": "agent",
                "steps": steps,
                "baseline": rules_view(baseline),
            },
            "provider": settings.llm_provider,
            "model": settings.openai_model,
        }
        store.checkpoint(job, "agent", result)
        return result

    def record_decision(status, timer, details):
        store.activity(
            job,
            "model.decision" if status == "success" else "model.failed",
            {
                "actor": "investigation-worker",
                "provider": settings.llm_provider,
                "status": status,
                "duration_ms": round((time.monotonic() - timer) * 1000),
                **details,
            },
        )

    def act(state):
        """Run the one tool the model asked for and hand back its evidence."""
        pending = state["pending"]
        name = pending["tool"]
        limitations = list(state.get("limitations", []))
        try:
            items, error = call(name, agent_tools()[name][1])
        except BudgetExceeded:
            items, error = [], "Evidence budget exhausted; submit the analysis now"
        if error:
            limitations.append(error)
        kept, size, limit = [], 0, settings.max_input_chars // 8
        for item in items:
            if len(item.content) > limit // 2:
                item.content, item.truncated = item.content[: limit // 2], True
            item = Evidence.model_validate(redact(item.model_dump(mode="json")))
            if size + len(item.model_dump_json()) > limit:
                limitations.append(f"{name}: evidence truncated by per-tool limit")
                break
            size += len(item.model_dump_json())
            kept.append(item)
        step = {
            "tool": name,
            "reason": pending["reason"],
            "evidence_ids": [item.id for item in kept],
        }
        return {
            "pending": None,
            "steps": state.get("steps", []) + [step],
            "evidence": state.get("evidence", []) + [x.model_dump(mode="json") for x in kept],
            "limitations": limitations,
            "transcript": state["transcript"] + [agent.tool_result(pending["call"], kept, error)],
        }

    def collect(state):
        cached = store.load_checkpoint(job, "collect")
        if cached is not None:
            return cached
        # After an agent fallback, keep what it gathered and run only the missing operations.
        evidence = [Evidence.model_validate(x) for x in state.get("evidence", [])]
        limitations = list(state.get("limitations", []))
        done = {agent_tools()[s["tool"]][0] for s in state.get("steps", [])}
        operations = (
            [("fixture", lambda: connectors.fixture(incident, job["scenario"]))]
            if job["mode"] == "fixture"
            else [
                ("sent:" + kind, lambda kind=kind: provided(kind))
                for kind in PROVIDED_TOOLS.values()
                if any(row["kind"] == kind for row in sent)
            ]
            if job["mode"] == "provided"
            else [
                ("prometheus", lambda: connectors.prometheus(incident)),
                (
                    settings.logs_backend,
                    lambda: getattr(connectors, settings.logs_backend)(incident),
                ),
            ]
        )
        trace_backend = settings.traces_backend
        if job["mode"] == "live" and getattr(settings, trace_backend + "_url"):
            operations.append((trace_backend, lambda: getattr(connectors, trace_backend)(incident)))
        if job["mode"] == "live" and settings.github_repository:
            operations.append(("github", lambda: connectors.github(incident)))
        if job["mode"] == "live" and settings.kubernetes_url:
            operations.append(("kubernetes", lambda: connectors.kubernetes(incident)))
        operations.append(("runbooks", lambda: connectors.runbooks(incident)))
        if job["mode"] != "provided":
            operations.append(("history", historical_context))
        for name, operation in operations:
            if name in done:
                continue
            try:
                items, error = call(name, operation)
            except BudgetExceeded:
                limitations.append("Collection stopped at configured budget")
                break
            if error:
                limitations.append(error)
            evidence.extend(items)
            if any(item.source == "opensearch:replay" for item in items):
                limitations.append(
                    "Logs replay an earlier observed window in an isolated conflict test; timing differs from current metrics/traces"
                )
        # Bound total context, preserving an explicit truncation limitation.
        groups = defaultdict(deque)
        for item in evidence:
            if len(item.content) > settings.max_input_chars // 6:
                item.content = item.content[: settings.max_input_chars // 6]
                item.truncated = True
            groups[item.kind].append(item)
        ordered = []
        while any(groups.values()):
            for kind in (
                "metrics",
                "logs",
                "traces",
                "infrastructure",
                "change",
                "runbook",
                "history",
            ):
                if groups[kind]:
                    ordered.append(groups[kind].popleft())
        kept = []
        size = 0
        for item in ordered:
            item = Evidence.model_validate(redact(item.model_dump(mode="json")))
            length = len(item.model_dump_json())
            if size + length > settings.max_input_chars // 2:
                limitations.append("Evidence context truncated by aggregate limit")
                continue
            size += length
            kept.append(item.model_dump(mode="json"))
        result = {"evidence": kept, "limitations": limitations}
        store.checkpoint(job, "collect", result)
        return result

    def analyze(state):
        cached = store.load_checkpoint(job, "analyze")
        if cached is not None:
            return cached
        evidence = [Evidence.model_validate(x) for x in state["evidence"]]
        limitations = list(state["limitations"])
        usage = {}
        model_started = time.monotonic()
        model_status, model_error = "success", None
        provider, fallback = settings.llm_provider, state.get("fallback")
        if fallback:
            model_status, model_error = "failed", fallback
        elif provider != "deterministic":
            try:
                budget.remaining()
                store.reserve(job, "model", settings)
                connectors.http.timeout = model_timeout()
                analysis, usage = model_provider().analyze(incident, evidence)
                budget.remaining()
                check_citations(analysis, evidence)
                usage = {
                    **usage,
                    "cost_usd": usage_cost(settings, usage),
                    "model_seconds": round(time.monotonic() - model_started, 3),
                    "baseline": rules_view(deterministic_analysis(evidence)),
                }
            except (ConnectorError, BudgetExceeded) as exc:
                model_status, model_error = "failed", type(exc).__name__
                fallback = model_error
            except ValueError as exc:
                model_status, model_error = "failed", type(exc).__name__
                analysis = insufficient(
                    "Model analysis could not be validated; engineer review required"
                )
                limitations.append("model: " + type(exc).__name__)
                usage = {
                    **usage,
                    "cost_usd": usage_cost(settings, usage),
                    "invalid_answer": type(exc).__name__,
                }
        if fallback:
            # The report must name the analyst that really produced it.
            provider = "deterministic"
            usage = {
                **state.get("counts", {}),
                "fallback": {"from": settings.llm_provider, "reason": fallback},
                "steps": state.get("steps", []),
            }
            limitations.append(f"LLM analyst unavailable ({fallback}); rules baseline used instead")
        if provider == "deterministic":
            analysis = deterministic_analysis(evidence)
            limitations.append("Deterministic signature baseline; no LLM reasoning was performed")
        store.activity(
            job,
            "model." + model_status,
            {
                "actor": "investigation-worker",
                "provider": settings.llm_provider,
                "status": model_status,
                "error_class": model_error,
                "duration_ms": round((time.monotonic() - model_started) * 1000),
                "outcome": analysis.outcome,
            },
        )
        if settings.decision_provider != "disabled":
            try:
                if settings.decision_provider == "jev":
                    budget.remaining()
                    store.reserve(job, "model", settings, provider="jev")
                    connectors.http.timeout = min(
                        settings.model_timeout_seconds, budget.remaining()
                    )
                adapter = (
                    JevDecisionAdapter(settings, connectors.http)
                    if settings.decision_provider == "jev"
                    else RuleDecisionAdapter()
                )
                decision = adapter.decide(
                    "evidence_sufficiency",
                    ["sufficient", "insufficient"],
                    {
                        "hypotheses": analysis.model_dump(mode="json")["hypotheses"],
                        "evidence": [x.model_dump(mode="json") for x in evidence],
                    },
                )
                budget.remaining()
                usage["decision"] = decision
                if decision["choice"] == "insufficient":
                    analysis = insufficient(
                        "Decision layer flagged insufficient evidence; review required"
                    )
            except (ConnectorError, ValueError, BudgetExceeded) as exc:
                limitations.append("decision: " + type(exc).__name__ + "; baseline retained")
        result = {
            "analysis": redact(analysis.model_dump(mode="json")),
            "provider_usage": usage,
            "limitations": limitations,
            "provider": provider,
            "model": settings.openai_model if provider != "deterministic" else None,
        }
        store.checkpoint(job, "analyze", result)
        return result

    def report(state):
        budget.remaining()
        timeline = [
            {**event, "created_at": event["created_at"].isoformat()}
            for event in store.timeline(job["incident_id"])
        ]
        current = store.get_investigation(job["id"])
        analysis = Analysis.model_validate(state["analysis"])
        fixes, fix_note = fix_options(
            analysis, [Evidence.model_validate(item) for item in state["evidence"]]
        )
        result = Report(
            incident_id=job["incident_id"],
            investigation_id=str(job["id"]),
            mode=job["mode"],
            service=incident["service"],
            environment=incident["environment"],
            analysis=analysis,
            fixes=fixes,
            fix_note=fix_note,
            evidence=state["evidence"],
            timeline=timeline,
            limitations=state["limitations"]
            + [
                "Hypotheses require engineer review; no remediation executed",
                "Confidence labels are not calibrated probabilities",
            ],
            usage={
                **current["budget"],
                "provider_usage": state.get("provider_usage", {}),
                "cost_usd": state.get("provider_usage", {}).get("cost_usd"),
            },
            provider=state.get("provider", settings.llm_provider),
            model=state.get("model"),
            prompt_version="1"
            if state.get("provider", settings.llm_provider) == "deterministic"
            else agent.PROMPT_VERSION
            if state["provider_usage"].get("analyst") == "agent"
            else PROMPT_VERSION,
        )
        # Assert all report renderings remain within the configured report budget.
        if len(json.dumps(result.model_dump(mode="json"))) > settings.max_response_bytes * 2:
            raise BudgetExceeded("Report size budget exceeded")
        return {"report": result.model_dump(mode="json")}

    builder = StateGraph(InvestigationState)

    def traced(name, operation):
        def wrapped(state):
            from opentelemetry import trace

            with trace.get_tracer("ai_sre_agent.workflow").start_as_current_span(name) as span:
                span.set_attribute("investigation.id", str(job["id"]))
                span.set_attribute("incident.id", job["incident_id"])
                return operation(state)

        return wrapped

    def saved(operation):
        """Persist the loop after every step, so a new attempt continues where this one died."""

        def wrapped(state):
            update = operation(state)
            if "analysis" not in update:  # A finished loop has its own "agent" checkpoint.
                store.checkpoint(job, "agent_loop", {**state, **update}, event=False)
            return update

        return wrapped

    def route(state):
        if state.get("fallback"):
            return "collect"
        if state.get("analysis"):
            return "report"
        return "act" if state.get("pending") else "decide"

    initial = {}
    for name, node in [("collect", collect), ("analyze", analyze), ("report", report)]:
        builder.add_node(name, traced(name, node))
    if settings.llm_agent_loop and settings.llm_provider in {"openai", "groq"}:
        initial = store.load_checkpoint(job, "agent_loop") or {}
        builder.add_node("decide", traced("decide", saved(decide)))
        builder.add_node("act", traced("act", saved(act)))
        # A resumed run may start at the tool the model had already chosen, or at the fallback.
        builder.add_conditional_edges(START, route, ["decide", "act", "collect"])
        builder.add_conditional_edges("decide", route, ["act", "collect", "report"])
        builder.add_edge("act", "decide")
    else:
        builder.add_edge(START, "collect")
    builder.add_edge("collect", "analyze")
    builder.add_edge("analyze", "report")
    builder.add_edge("report", END)
    # Application-owned PostgreSQL checkpoints fence writes by lease, avoiding
    # a stale worker overwriting a newer attempt's graph state.
    output = builder.compile().invoke(
        initial, config={"recursion_limit": 8 + 2 * settings.max_model_calls}
    )
    return Report.model_validate(output["report"])
