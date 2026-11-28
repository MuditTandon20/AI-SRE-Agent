import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_sre_agent.app import create_app
from ai_sre_agent.benchmarks import import_artifact, summaries
from ai_sre_agent.connectors import BoundedHTTP, ConnectorError, Connectors
from ai_sre_agent.dependencies import dependency_graph
from ai_sre_agent.domain import Analysis, Evidence, utcnow
from ai_sre_agent.evaluate import evaluate
from ai_sre_agent.migrate import apply_migrations
from ai_sre_agent.providers import (
    CompatibleProvider,
    analysis_schema,
    insufficient,
    ollama_analysis_schema,
)
from ai_sre_agent.rate_limits import admit
from ai_sre_agent.safety import BudgetExceeded


def test_abstention_cannot_retain_a_causal_hypothesis():
    with pytest.raises(ValueError, match="cannot retain"):
        Analysis(
            summary="Unknown cause",
            outcome="insufficient_evidence",
            hypotheses=[
                {
                    "cause": "Unverified cause",
                    "reasoning": "A claim alongside an abstention is contradictory",
                    "supporting_evidence": ["log-1"],
                    "contradicting_evidence": [],
                    "confidence": "low",
                }
            ],
            missing_evidence=["Independent measurements"],
            recommendations=[],
        )


def test_model_generation_schema_only_admits_retrieved_citation_ids(settings):
    evidence = Connectors(settings).fixture({"service": "demo-service"}, "database_pool")
    schema = analysis_schema(evidence)
    properties = schema["$defs"]["Hypothesis"]["properties"]
    for name in ("supporting_evidence", "contradicting_evidence"):
        assert properties[name]["items"]["enum"] == [evidence[0].id]
    assert analysis_schema([])["properties"]["hypotheses"]["maxItems"] == 0


def test_ollama_grammar_cannot_combine_abstention_with_hypotheses(settings):
    evidence = Connectors(settings).fixture({"service": "demo-service"}, "database_pool")
    branches = ollama_analysis_schema(evidence)["anyOf"]
    positive, negative = (item["properties"] for item in branches)
    assert positive["outcome"]["const"] == "hypotheses"
    assert positive["hypotheses"]["minItems"] == 1
    assert negative["outcome"]["const"] == "insufficient_evidence"
    assert negative["hypotheses"]["maxItems"] == 0
    assert negative["missing_evidence"]["minItems"] == 1
    empty = ollama_analysis_schema([])["properties"]
    assert empty["outcome"]["const"] == "insufficient_evidence"


def test_local_provider_sends_bounded_schema_without_external_fallback(settings):
    settings.llm_provider = "ollama"
    settings.inference_url = "http://localhost:11434/v1"
    settings.openai_model = "qwen2.5:0.5b"

    def handler(request):
        assert str(request.url) == "http://localhost:11434/v1/chat/completions"
        body = json.loads(request.content)
        assert body["response_format"]["json_schema"]["strict"]
        assert body["stream"] is False
        assert "tools" not in body
        assert body["model"] == "qwen2.5:0.5b"
        assert "sensitive-value" not in body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": insufficient().model_dump_json(),
                        },
                    }
                ],
                "usage": {"prompt_tokens": 12},
            },
        )

    provider = CompatibleProvider(settings, BoundedHTTP(transport=httpx.MockTransport(handler)))
    analysis, usage = provider.analyze({"password": "sensitive-value"}, [])
    assert analysis.outcome == "insufficient_evidence"
    assert usage["prompt_tokens"] == 12


def test_historical_replay_import_preserves_unknown_cost_and_accuracy_denominator():
    result = summaries(
        {
            "dataset_id": "held-out-reviewed",
            "dataset_sha256": "a" * 64,
            "provenance": "Frozen reviewed examples",
            "limitations": ["Labels require review"],
            "models": {
                "local-model": {
                    "runs": 2,
                    "root_cause_accuracy": {"successes": 1, "total": 2, "rate": 0.5},
                    "p95_inference_seconds": 1.2,
                    "total_cost_usd": None,
                }
            },
        }
    )
    assert result[0].accuracy == 0.5
    assert result[0].cases == 2
    assert result[0].cost_usd is None


def test_otlp_dependency_graph_links_services_in_the_same_trace():
    evidence = Evidence(
        kind="traces",
        source="tempo",
        observed_at=utcnow(),
        query="test",
        resource="frontend",
        content=json.dumps(
            {
                "resourceSpans": [
                    {
                        "resource": {
                            "attributes": [
                                {"key": "service.name", "value": {"stringValue": "frontend"}}
                            ]
                        },
                        "scopeSpans": [{"spans": [{"traceId": "t", "spanId": "parent"}]}],
                    },
                    {
                        "resource": {
                            "attributes": [
                                {"key": "service.name", "value": {"stringValue": "checkout"}}
                            ]
                        },
                        "scopeSpans": [
                            {
                                "spans": [
                                    {"traceId": "t", "spanId": "child", "parentSpanId": "parent"}
                                ]
                            }
                        ],
                    },
                ]
            }
        ),
    )
    graph = dependency_graph([evidence])
    assert graph["edges"] == [
        {"source": "frontend", "target": "checkout", "evidence_ids": [evidence.id]}
    ]


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"choices": []},
        {"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]},
        {"choices": [{"finish_reason": "stop", "message": {"content": "{}", "tool_calls": [{}]}}]},
    ],
)
def test_local_provider_rejects_incomplete_or_tool_responses(settings, response):
    settings.inference_url = "http://localhost:11434/v1"
    provider = CompatibleProvider(
        settings,
        BoundedHTTP(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response))),
    )
    with pytest.raises((ConnectorError, ValueError)):
        provider.analyze({}, [])


def test_dependency_edges_use_trace_identity_and_actual_parent_links():
    evidence = Evidence(
        kind="traces",
        source="jaeger",
        observed_at=utcnow(),
        query="test",
        resource="checkout",
        content=json.dumps(
            {
                "processes": {"a": {"serviceName": "checkout"}, "b": {"serviceName": "database"}},
                "spans": [
                    {"traceID": "trace", "spanID": "1", "processID": "a", "references": []},
                    {
                        "traceID": "trace",
                        "spanID": "2",
                        "processID": "b",
                        "references": [{"refType": "CHILD_OF", "traceID": "trace", "spanID": "1"}],
                    },
                    {
                        "traceID": "different",
                        "spanID": "3",
                        "processID": "b",
                        "references": [
                            {"refType": "CHILD_OF", "traceID": "different", "spanID": "1"}
                        ],
                    },
                ],
            }
        ),
    )
    graph = dependency_graph([evidence])
    assert graph["edges"] == [
        {"source": "checkout", "target": "database", "evidence_ids": [evidence.id]}
    ]
    evidence.content = "truncated json"
    assert dependency_graph([evidence])["edges"] == []
    for body in (
        {"resourceSpans": None},
        {"resourceSpans": [None, {"resource": None, "scopeSpans": [None]}]},
        {"processes": {}, "spans": [{"traceID": [], "spanID": {}}]},
    ):
        evidence.content = json.dumps(body)
        assert dependency_graph([evidence])["edges"] == []


@pytest.mark.integration
def test_shared_provider_limit_is_atomic_across_connections(settings, database_pool):
    pool, conn = database_pool
    apply_migrations(conn)
    settings.provider_requests_per_minute = 3
    pool.open(wait=True)

    def reserve(_):
        try:
            admit(pool, settings, "ollama")
            return True
        except BudgetExceeded:
            return False

    with ThreadPoolExecutor(max_workers=6) as executor:
        assert sum(executor.map(reserve, range(12))) == 3
    conn.execute("UPDATE provider_rate_windows SET window_started_at=now()-interval '2 minutes'")
    assert reserve(None)


@pytest.mark.integration
def test_named_roles_scope_lists_direct_access_and_audit(settings, database_pool, tmp_path):
    pool, conn = database_pool
    apply_migrations(conn)
    accounts = [
        {"name": "admin", "role": "admin", "services": ["*"], "environments": ["*"]},
        {
            "name": "oncall",
            "role": "operator",
            "services": ["checkout"],
            "environments": ["staging"],
        },
        {"name": "reader", "role": "viewer", "services": ["*"], "environments": ["*"]},
    ]
    for a in accounts:
        a["token_sha256"] = hashlib.sha256(a["name"].encode()).hexdigest()
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps(accounts))
    settings.operator_accounts_file = str(path)

    def headers(name):
        return {"Authorization": "Bearer " + name}

    payload = {
        "title": "Issue",
        "path": "/",
        "symptom": "slow",
        "severity": "SEV2",
        "service": "checkout",
        "environment": "staging",
    }
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        assert client.get("/incidents").status_code == 401
        assert client.post("/incidents", headers=headers("reader"), json=payload).status_code == 403
        allowed = client.post("/incidents", headers=headers("oncall"), json=payload)
        assert allowed.status_code == 201, allowed.text
        other = client.post(
            "/incidents", headers=headers("admin"), json={**payload, "environment": "production"}
        ).json()["id"]
        assert client.get(f"/incidents/{other}", headers=headers("oncall")).status_code == 404
        for endpoint in ("/incidents", "/console/incidents"):
            rows = client.get(endpoint, headers=headers("oncall")).json()["items"]
            assert len(rows) == 1 and rows[0]["environment"] == "staging"
        assert client.get("/console/audit", headers=headers("oncall")).status_code == 200
        assert (
            client.get("/console/overview", headers=headers("oncall")).json()["counts"][
                "open_incidents"
            ]
            == 1
        )
        assert len(client.get("/console/services", headers=headers("oncall")).json()["items"]) == 1
        assert (
            client.put(
                "/settings/ai", headers=headers("oncall"), json={"provider": "deterministic"}
            ).status_code
            == 403
        )
        run = client.post(
            f"/incidents/{allowed.json()['id']}/investigations", headers=headers("oncall"), json={}
        ).json()["id"]
        assert client.get(f"/investigations/{run}", headers=headers("oncall")).status_code == 200
        assert client.get("/auth/me", headers=headers("oncall")).json()["name"] == "oncall"
        assert (
            conn.execute(
                "SELECT count(*) FROM timeline_events WHERE details->>'actor'='oncall'"
            ).fetchone()[0]
            >= 2
        )
        accounts[1]["disabled"] = True
        path.write_text(json.dumps(accounts))
        assert client.get("/incidents", headers=headers("oncall")).status_code == 401


@pytest.mark.integration
def test_benchmark_import_is_validated_idempotent_and_readable(settings, database_pool, tmp_path):
    pool, conn = database_pool
    apply_migrations(conn)
    artifact = evaluate(settings)
    path = tmp_path / "benchmark.json"
    path.write_text(json.dumps(artifact))
    assert import_artifact(conn, path) == 1
    assert import_artifact(conn, path) == 0
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        result = client.get("/console/benchmarks")
        assert result.status_code == 200
        assert result.json()["items"][0]["cases"] == 30
        assert result.json()["items"][0]["cost_usd"] is None
        assert client.get("/console/dependencies").json()["edges"] == []
    artifact["top1_accuracy_nonambiguous"] = float("nan")
    with pytest.raises(ValueError):
        summaries(artifact)
