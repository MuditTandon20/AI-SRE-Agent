from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ai_sre_agent.app import create_app
from ai_sre_agent.console import AIConfiguration, ai_view, diagnose
from ai_sre_agent.domain import Hypothesis
from ai_sre_agent.migrate import apply_migrations
from ai_sre_agent.providers import insufficient
from ai_sre_agent.store import Store
from ai_sre_agent.worker import run_once


def test_ai_view_never_serializes_credentials(settings):
    settings.openai_api_key = SecretStr("sk-private-secret-value")
    result = ai_view(settings)
    assert result["credential_configured"]
    assert "sk-private" not in str(result)
    assert result["unavailable"] == []
    assert "ollama" in result["supported"]


def test_deterministic_diagnostics_validate_schema_citations_and_abstention(settings):
    result = diagnose(settings, AIConfiguration(provider="deterministic"))
    assert result["valid"]
    assert [x["status"] for x in result["checks"]] == ["passed", "passed", "unavailable"]


def test_external_diagnostics_require_consent_and_missing_key_is_safe(settings):
    with pytest.raises(HTTPException) as error:
        diagnose(settings, AIConfiguration(provider="openai"))
    assert error.value.status_code == 422
    result = diagnose(settings, AIConfiguration(provider="openai", confirm_external=True))
    assert not result["valid"]
    assert "OPENAI_API_KEY" not in str(result)


def test_diagnostics_reject_unknown_evidence_and_do_not_return_provider_errors(
    settings, monkeypatch
):
    analysis = insufficient()
    analysis.outcome = "hypotheses"
    analysis.hypotheses = [
        Hypothesis(
            cause="Fake",
            reasoning="Unsupported",
            supporting_evidence=["invented"],
            contradicting_evidence=[],
            confidence="high",
        )
    ]
    provider = Mock()
    provider.analyze.return_value = (analysis, {})
    monkeypatch.setattr("ai_sre_agent.console.OpenAIProvider", lambda _: provider)
    result = diagnose(settings, AIConfiguration(provider="openai", confirm_external=True))
    assert not result["valid"]
    assert provider.analyze.call_count == 1


def test_console_routes_are_operator_protected_and_endpoints_cannot_be_submitted(
    settings, fake_pool
):
    settings.api_token = SecretStr("operator-secret")
    app = create_app(settings, pool_factory=lambda _: fake_pool)
    with TestClient(app) as client:
        for path in ["/console/status", "/console/overview", "/settings/ai", "/console/audit"]:
            assert client.get(path).status_code == 401
        headers = {"Authorization": "Bearer operator-secret"}
        response = client.post(
            "/settings/ai/diagnostics",
            headers=headers,
            json={"provider": "openai", "endpoint": "http://169.254.169.254"},
        )
        assert response.status_code == 422
        assert (
            client.post(
                "/settings/ai/diagnostics", headers=headers, json={"provider": "unknown"}
            ).status_code
            == 422
        )


@pytest.fixture
def console_runtime(settings, database_pool):
    pool, conn = database_pool
    apply_migrations(conn)
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        yield client, Store(pool), conn, settings


@pytest.mark.integration
def test_console_sample_review_filters_and_audit(console_runtime):
    client, store, conn, settings = console_runtime
    sample = client.post("/console/sample", json={"scenario": "database_pool"})
    assert sample.status_code == 202, sample.text
    run = sample.json()
    assert (
        client.post("/console/sample", json={"scenario": "database_pool"}).json()["id"] == run["id"]
    )
    assert (
        client.post(
            f"/investigations/{run['id']}/review", json={"disposition": "accepted", "note": "Test"}
        ).status_code
        == 404
    )
    assert run_once(store, settings)
    review = client.post(
        f"/investigations/{run['id']}/review",
        json={"disposition": "needs_evidence", "note": "Check independent metrics token=private"},
    )
    assert review.status_code == 201, review.text
    assert "private" not in review.text
    assert len(client.get(f"/investigations/{run['id']}/reviews").json()["items"]) == 1
    events = client.get(f"/console/audit?investigation_id={run['id']}").json()
    assert events["integrity"] == "not_verified"
    assert any(e["kind"] == "report.reviewed" for e in events["items"])
    calls = [e for e in events["items"] if e["kind"].startswith("tool.")]
    assert calls and all(e["details"]["duration_ms"] >= 0 for e in calls)
    assert client.get("/console/incidents?q=Fixture&severity=SEV3").json()["items"]
    assert not client.get("/console/incidents?q=' OR 1=1 --").json()["items"]
    assert client.get("/console/overview").json()["counts"]["reports"] == 1
    assert (
        client.put("/console/onboarding", json={"completed": ["mode", "sample"]}).status_code == 200
    )
    assert client.get("/console/onboarding").json()["completed"] == ["mode", "sample"]
    assert client.get("/console/status").json()["worker"] == "unknown"


@pytest.mark.integration
def test_ai_activation_persists_and_queued_run_keeps_snapshot(console_runtime):
    client, store, conn, settings = console_runtime
    config = {"provider": "deterministic", "model": "baseline-v1"}
    assert client.put("/settings/ai", json=config).status_code == 200
    run = client.post("/console/sample", json={}).json()
    assert client.put("/settings/ai", json={**config, "model": "baseline-v2"}).status_code == 200
    assert client.get("/settings/ai").json()["model"] == "baseline-v2"
    row = conn.execute(
        "SELECT analyst_config FROM investigations WHERE id=%s", (run["id"],)
    ).fetchone()
    assert row[0]["model"] == "baseline-v1"
    assert run_once(store, settings)


@pytest.mark.integration
def test_connector_empty_data_is_degraded_and_failed_queries_are_safe(console_runtime, monkeypatch):
    from ai_sre_agent.connectors import ConnectorError
    from ai_sre_agent.domain import Evidence, utcnow

    client, _, _, _ = console_runtime
    evidence = Evidence(
        source="prometheus",
        kind="metrics",
        observed_at=utcnow(),
        query="test",
        resource="demo-service",
        content='{"result": []}',
    )
    monkeypatch.setattr("ai_sre_agent.console.Connectors.prometheus", lambda *args: [evidence])
    response = client.post("/console/connectors/prometheus/test", json={})
    assert response.json()["state"] == "degraded"
    evidence.content = '{"result": [{"value": [0, "1"]}]}'
    assert client.post("/console/connectors/prometheus/test", json={}).json()["state"] == "healthy"

    def fail(*args):
        raise ConnectorError("password=do-not-expose")

    monkeypatch.setattr("ai_sre_agent.console.Connectors.prometheus", fail)
    response = client.post("/console/connectors/prometheus/test", json={})
    assert response.json()["state"] == "failed"
    assert "do-not-expose" not in response.text
    assert client.get("/console/connectors").json()["items"][0]["last_check"]["state"] == "failed"
