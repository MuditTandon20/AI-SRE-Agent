"""Evidence-gathering loop in which the model picks each next read-only tool.

The loop is deliberately narrow: tools take no target, query or credential from the
model, each tool runs at most once, and the caller reserves every model and tool call
against persisted budgets. When a budget runs out the model must submit its analysis.
"""

import json

from ai_sre_agent.domain import Analysis
from ai_sre_agent.providers import INSTRUCTIONS, SIGNATURES, analysis_schema
from ai_sre_agent.safety import redact

PROMPT_VERSION = "agent-1"
SUBMIT = "submit_analysis"

DESCRIPTIONS = {
    "query_logs": "Recent log lines for the affected service.",
    "query_metrics": "Error ratio, latency and resource saturation for the affected service.",
    "query_traces": "Sampled request traces, including downstream calls and their timing.",
    "list_recent_changes": "Recent deployments and configuration changes. Timing alone is not proof.",
    "get_pod_status": "Pod readiness, restarts and last termination state.",
    "search_runbooks": "Team runbooks for this kind of symptom. Guidance only, never proof.",
    "search_history": "Unverified notes from earlier incidents. Context only, never proof.",
}

AGENT_INSTRUCTIONS = (
    INSTRUCTIONS.replace("Return only the requested JSON object. ", "")
    + " You start with no evidence. Call one evidence tool at a time, choosing the one most"
    " likely to confirm or rule out your current best explanation, and stop as soon as the"
    f" evidence is sufficient. Finish by calling {SUBMIT}. Support each hypothesis with at"
    " least one metrics, logs, traces or infrastructure item. If sources contradict each"
    " other, or nothing identifies a specific cause, submit insufficient_evidence."
)


def opening(incident):
    visible = ("title", "symptom", "severity", "service", "environment", "path")
    body = {"incident": {key: incident[key] for key in visible if key in incident}}
    return [{"role": "user", "content": json.dumps(redact(body), default=str)}]


def evidence_tool(name):
    return {
        "type": "function",
        "name": name,
        "description": DESCRIPTIONS[name],
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "description": "One short sentence: what this should confirm or rule out.",
                }
            },
            "required": ["reason"],
            "additionalProperties": False,
        },
    }


def submit_tool(evidence, closed_labels):
    schema = analysis_schema(evidence)
    if closed_labels:
        # Fixture runs use the baseline's labels so both analysts are scored identically.
        schema["$defs"]["Hypothesis"]["properties"]["cause"] = {
            "type": "string",
            "enum": sorted(SIGNATURES.values()),
        }
    return {
        "type": "function",
        "name": SUBMIT,
        "description": "Submit the final analysis. Ends the investigation.",
        "strict": True,
        "parameters": schema,
    }


def choose(provider, transcript, available, evidence, *, final, closed_labels):
    """One model turn: (tool name, arguments, output items to replay, usage)."""
    tools = [submit_tool(evidence, closed_labels)]
    if not final:
        tools = [evidence_tool(name) for name in available] + tools
    call, output, usage = provider.call_tool(
        AGENT_INSTRUCTIONS,
        transcript,
        tools,
        {"type": "function", "name": SUBMIT} if final else "required",
    )
    if call["name"] not in {tool["name"] for tool in tools}:
        raise ValueError("Model requested an unavailable tool")
    arguments = json.loads(call["arguments"])
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    return call, arguments, output, usage


def tool_result(call, items, error):
    body = {
        "evidence": [
            item.model_dump(
                mode="json", include={"id", "kind", "source", "observed_at", "content", "truncated"}
            )
            for item in items
        ]
    }
    if error:
        body["error"] = error
    return {
        "type": "function_call_output",
        "call_id": call["call_id"],
        "output": json.dumps(redact(body)),
    }


def submitted(arguments):
    return Analysis.model_validate(arguments)
