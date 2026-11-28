import json
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_sre_agent import otel_faults
from ai_sre_agent.connectors import BoundedHTTP, ConnectorError, Connectors
from ai_sre_agent.otel_benchmark import compare, summarize
from ai_sre_agent.otel_stack import PORTS, configure
from ai_sre_agent.otel_testing import verify_recovery


def test_native_jaeger_retains_spans_services_time_and_identity(settings):
    timestamp = int(datetime.now(timezone.utc).timestamp() * 1e6)

    def respond(request):
        assert request.url.path == "/jaeger/ui/api/traces"
        assert request.url.params["service"] == "ad"
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "traceID": "a" * 32,
                        "processes": {"p1": {"serviceName": "ad"}},
                        "spans": [
                            {"processID": "p1", "startTime": timestamp, "operationName": "GetAds"}
                        ],
                    }
                ]
            },
        )

    settings.jaeger_url = "http://localhost:16687/jaeger/ui"
    rows = Connectors(settings, BoundedHTTP(transport=httpx.MockTransport(respond))).jaeger(
        {"service": "ad"}
    )
    assert rows[0].source == "jaeger" and not rows[0].synthetic
    assert rows[0].source_url.endswith("/api/traces/" + "a" * 32)
    assert abs(rows[0].observed_at.timestamp() - timestamp / 1e6) < 0.001


@pytest.mark.parametrize(
    "data",
    [
        {"data": [], "errors": ["query failed"]},
        {"traces": []},
        {"data": [{"traceID": "a" * 32, "processes": {"p1": {"serviceName": "wrong"}}}]},
    ],
)
def test_jaeger_rejects_incompatible_or_wrong_service(settings, data):
    settings.jaeger_url = "http://localhost:16687"
    with pytest.raises(ConnectorError):
        Connectors(
            settings,
            BoundedHTTP(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))),
        ).jaeger({"service": "ad"})


@pytest.mark.parametrize(
    "timestamp", ["2026-11-04T08:18:37.592521+00:00", "2026-11-04T08:18:37.592521352Z"]
)
def test_opensearch_uses_ss4o_query_and_actual_log_time(settings, timestamp):

    def respond(request):
        body = json.loads(request.content)
        assert request.method == "POST" and request.url.path == "/otel-logs-*/_search"
        assert body["query"]["bool"]["filter"][0] == {
            "term": {"resource.service.name.keyword": "ad"}
        }
        assert "@timestamp" in body["query"]["bool"]["filter"][1]["range"]
        return httpx.Response(
            200,
            json={
                "hits": {
                    "hits": [
                        {
                            "_index": "otel-logs-2026-11-04",
                            "_id": "doc1",
                            "_source": {
                                "@timestamp": timestamp,
                                "resource": {"service.name": "ad"},
                                "body": "error observed",
                            },
                        }
                    ]
                }
            },
        )

    settings.opensearch_url = "http://localhost:19200"
    rows = Connectors(settings, BoundedHTTP(transport=httpx.MockTransport(respond))).opensearch(
        {"service": "ad"}
    )
    assert rows[0].observed_at == datetime(2026, 11, 4, 8, 18, 37, 592521, tzinfo=timezone.utc)
    assert rows[0].source_url.endswith("/_doc/doc1")


def test_partial_opensearch_results_are_errors(settings):
    settings.opensearch_url = "http://localhost:19200"
    with pytest.raises(ConnectorError):
        Connectors(
            settings,
            BoundedHTTP(
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(200, json={"timed_out": True, "hits": {"hits": []}})
                )
            ),
        ).opensearch({"service": "ad"})


def test_proxy_control_authentication_and_read_only_routes(monkeypatch):
    monkeypatch.setenv("OTEL_FAULT_TOKEN", "local-control")
    with TestClient(otel_faults.app) as client:
        assert (
            client.post("/mode", json={"source": "logs", "mode": "unavailable"}).status_code == 401
        )
        assert (
            client.post(
                "/mode",
                headers={"Authorization": "Bearer local-control"},
                json={"source": "logs", "mode": "unavailable"},
            ).status_code
            == 200
        )
        assert client.post("/logs/otel-logs-*/_search", json={}).status_code == 503
        assert client.post("/logs/otel-logs-2026/_delete_by_query", json={}).status_code == 404
        assert client.get("/traces/http://example.com").status_code == 404
        client.post(
            "/mode",
            headers={"Authorization": "Bearer local-control"},
            json={"source": "logs", "mode": "healthy"},
        )


def snapshot(errors, latency):
    return {
        "prometheus": {
            "evidence": [
                {
                    "query": "calls_total",
                    "content": json.dumps(
                        {
                            "result": [
                                {
                                    "metric": {"status_code": "STATUS_CODE_ERROR"},
                                    "values": [[1, str(errors)]],
                                },
                                {"metric": {}, "values": [[1, str(10 - errors)]]},
                            ]
                        }
                    ),
                },
                {
                    "query": "histogram_quantile",
                    "content": json.dumps(
                        {"result": [{"metric": {}, "values": [[1, str(latency)]]}]}
                    ),
                },
            ]
        }
    }


def test_recovery_requires_observed_fault_and_return_to_baseline():
    before, during, after = snapshot(0, 10), snapshot(5, 2000), snapshot(0, 12)
    assert verify_recovery(before, during, after, True)["status"] == "PASSED"
    assert verify_recovery(before, during, during, True)["status"] == "BLOCKED"
    assert verify_recovery(before, before, after, True)["status"] == "BLOCKED"
    assert verify_recovery({}, during, after, True)["status"] == "BLOCKED"


def test_benchmark_missing_reviews_and_costs_are_unknown():
    result = summarize([{"status": "blocked", "scenario": "T-03"}])
    assert result["top1_accuracy"] is None and result["cost_usd"] is None
    assert result["completion_rate"] == 0


def test_benchmark_uses_reviewed_causes_and_citation_support():
    review = {
        "ground_truth_rank": 2,
        "citation_judgements": [{"supports": True}, {"supports": False}],
    }
    row = {
        "status": "partial",
        "scenario": "T-03",
        "ground_truth": {"flag": "adFailure"},
        "score": {"total": 12, "review": review},
        "duration_seconds": 2,
        "first_useful_report_seconds": 1,
    }
    result = summarize([row])
    assert result["top1_accuracy"] == 0 and result["top3_recall"] == 1
    assert result["citation_precision"] == 0.5
    baseline = {**row, "duration_seconds": 1, "score": {"total": 14, "review": review}}
    assert compare(row, baseline)["quality_regression"]


def test_generated_stack_pins_images_uses_separate_db_and_loopback(tmp_path):
    prom = tmp_path / "demo/src/prometheus"
    prom.mkdir(parents=True)
    (prom / "prometheus-config.yaml").write_text("global: {scrape_interval: 60s}\n")
    config = {
        "services": {
            name: {"image": "ghcr.io/open-telemetry/demo:latest-" + name, "build": {"context": "."}}
            for name in (
                "frontend-proxy",
                "prometheus",
                "jaeger",
                "opensearch",
                "otel-collector",
                "load-generator",
            )
        }
    }
    result = configure(tmp_path, config)
    credentials = result["credentials"]
    assert config["services"]["frontend-proxy"]["image"].endswith(":2.1.3-frontend-proxy")
    assert "build" not in config["services"]["opensearch"]
    for service in config["services"].values():
        for port in service.get("ports", []):
            assert port["host_ip"] == "127.0.0.1"
    environment = config["services"]["sre-worker"]["environment"]
    assert environment["REMEDIATION_ENABLED"] == "false"
    assert environment["POSTGRES_HOST"] == "sre-db"
    assert environment["POSTGRES_DB"] == "otel_test"
    assert environment["LOGS_BACKEND"] == "opensearch"
    assert configure(tmp_path, config)["credentials"] == credentials
    assert str(PORTS["database"]) in (tmp_path / "sre.env").read_text()
