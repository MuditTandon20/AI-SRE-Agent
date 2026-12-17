"""Synthetic metrics, traces, changes and pod state behind the agent's fixture tools.

The log line for each incident stays in scenarios.py. Nothing here contains a baseline
signature or a cause label, so the agent has to interpret the observations.
"""

from ai_sre_agent.scenarios import BASE_CASES

TOOLS = {
    "query_metrics": "metrics",
    "query_traces": "traces",
    "list_recent_changes": "change",
    "get_pod_status": "infrastructure",
}

QUIET = {
    "query_metrics": "http_5xx_ratio=0.00 p95_latency_ms=310 cpu=0.31 memory=0.48 db_pool=1/5 in use",
    "query_traces": "checkout spans complete; no failing or unusually slow child span in the sample",
    "list_recent_changes": "no deployment or configuration change in the last 24 hours",
    "get_pod_status": "3/3 pods Running and Ready; restart_count=0",
}

OBSERVED = {
    "application_error": {
        "query_metrics": "http_5xx_ratio=0.22 on /checkout; p95_latency_ms=180; cpu=0.35 memory=0.50; db_pool=1/5 in use",
        "query_traces": "checkout handler span ends in error after 40 ms; all downstream child spans succeeded",
    },
    "downstream_timeout": {
        "query_metrics": "http_504_ratio=0.31; p95_latency_ms=3050; cpu=0.28 memory=0.47; db_pool=2/5 in use",
        "query_traces": "span checkout -> payments POST /charge open for 3000 ms then cancelled by the client deadline",
    },
    "database_pool": {
        "query_metrics": "http_5xx_ratio=0.18; db_pool=5/5 in use for 6 minutes; db_pool_waiting=12; cpu=0.40 memory=0.52",
        "query_traces": "checkout spans spend 2900 ms waiting before the first SQL statement; SQL itself takes 8 ms",
    },
    "configuration_error": {
        "query_metrics": "http_5xx_ratio=1.00 since 10:02 UTC; request volume normal; cpu=0.05 memory=0.30",
        "list_recent_changes": "10:01 UTC environment variables edited for demo-service; no code release",
        "query_traces": "requests fail during startup checks before any downstream call",
    },
    "high_cpu": {
        "query_metrics": "cpu=0.99 for 120 s; cpu_throttled_ratio=0.62; p95_latency_ms=2400; memory=0.49; db_pool=1/5 in use",
        "query_traces": "every span is proportionally slower, including in-process work; no single slow dependency",
    },
    "memory_pressure": {
        "query_metrics": "memory working set climbed from 0.60 to 1.00 of limit in 25 minutes, then reset; cpu=0.41",
        "get_pod_status": "1/3 pods last terminated with exit code 137; restart_count=1; container memory limit 512 MiB",
    },
    "crash_loop": {
        "query_metrics": "available_replicas=0 of 3; http_503_ratio=1.00; memory=0.22 of limit",
        "get_pod_status": "0/3 pods Ready; restart_count=8; exit code 1 within 3 s of start; back-off 5m0s",
    },
    "deployment_regression": {
        "query_metrics": "http_5xx_ratio=0.00 before 14:10 UTC, 0.19 after; traffic mix unchanged; cpu=0.36 memory=0.51",
        "list_recent_changes": "14:09 UTC demo-service v1 -> v2 rolled out to 3/3 pods",
        "get_pod_status": "3/3 pods Running and Ready on image v2; restart_count=0",
    },
    "network_failure": {
        "query_metrics": "http_502_ratio=0.40; p95_latency_ms=45 for failed requests; cpu=0.25 memory=0.46",
        "query_traces": "span checkout -> payments fails in 2 ms while opening the TCP connection; no request was sent",
    },
    "ambiguous": {
        "query_metrics": "p95_latency_ms rose from 300 to 520; http_5xx_ratio=0.00; cpu, memory and db_pool unchanged",
        "query_traces": "trace sampling was off during the window; no spans available",
    },
}


def observation(scenario, tool):
    base = scenario.removesuffix("_missing").removesuffix("_conflicting")
    if base not in BASE_CASES or tool not in TOOLS:
        raise ValueError("Unknown fixture observation")
    if scenario.endswith("_missing"):
        if tool == "query_metrics":
            return "only an aggregate latency gauge is available (p95 up 40%); per-service series missing"
        return "no data returned for this service and time window"
    text = OBSERVED[base].get(tool, QUIET[tool])
    if scenario.endswith("_conflicting") and tool == "query_metrics":
        return "replica A reports: " + text + " | replica B, same window, reports: " + QUIET[tool]
    return text
