"""Lab safety, honest scoring, connector compatibility, and webhook contract."""

import json
from contextlib import contextmanager

import httpx
import pytest

from ai_sre_agent import otel_testing as lab
from ai_sre_agent.connectors import BoundedHTTP, Connectors
from ai_sre_agent.domain import AlertWebhook


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://10.0.0.1:9090",
        "http://user:pass@localhost",
        "http://localhost?x=1",
    ],
)
def test_remote_and_credential_targets_rejected(url):
    with pytest.raises(ValueError):
        lab.local_url(url)


def test_empty_prometheus_never_passes(settings):
    def respond(request):
        return httpx.Response(200, json={"status": "success", "data": {"result": []}})

    connectors = Connectors(settings, BoundedHTTP(transport=httpx.MockTransport(respond)))
    assert connectors.prometheus({"service": "ad"})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lab, "Connectors", lambda _: connectors)
        result = lab.validate_connectors(settings, "ad")
    assert result["prometheus"]["status"] == "BLOCKED"
    assert result["loki"]["status"] == result["tempo"]["status"] == "BLOCKED"


def test_demo_query_uses_service_label_and_window(settings):
    def respond(request):
        query = request.url.params["query"]
        assert 'service_name="ad"' in query
        assert (
            "traces_span_metrics_calls_total" in query
            or "traces_span_metrics_duration_milliseconds_bucket" in query
        )
        assert float(request.url.params["end"]) > float(request.url.params["start"])
        return httpx.Response(200, json={"status": "success", "data": {"result": []}})

    settings.prometheus_profile = "otel_demo"
    Connectors(settings, BoundedHTTP(transport=httpx.MockTransport(respond))).prometheus(
        {"service": "ad"}
    )


@pytest.mark.parametrize(
    "value, expected",
    [("NaN", "BLOCKED"), ("+Inf", "BLOCKED"), ("0", "BLOCKED"), ("0.5", "PASSED")],
)
def test_baseline_requires_finite_latest_samples_and_traffic(
    settings, monkeypatch, value, expected
):
    def respond(request):
        return httpx.Response(
            200,
            json={
                "status": "success",
                "data": {"result": [{"metric": {}, "values": [[1, "1"], [2, value]]}]},
            },
        )

    settings.prometheus_profile = "otel_demo"
    connectors = Connectors(settings, BoundedHTTP(transport=httpx.MockTransport(respond)))
    monkeypatch.setattr(lab, "Connectors", lambda _: connectors)
    assert lab.validate_connectors(settings, "ad")["prometheus"]["status"] == expected


def review():
    return {
        "dimensions": {
            name: {"score": 2, "notes": "Reviewed evidence in saved report"}
            for name in lab.DIMENSIONS
        }
    }


def test_blocked_cannot_be_scored_as_pass():
    result = lab.score({"status": "blocked"}, review())
    assert result["total"] == 16
    assert result["gate"] == "blocked"
    result = lab.score({"status": "partial", "report": {"id": "report"}}, review())
    assert result["gate"] == "blocked"


def test_scoring_requires_evidence_notes_and_integer_values():
    body = review()
    body["dimensions"]["recovery"]["score"] = True
    with pytest.raises(ValueError):
        lab.score({"status": "partial"}, body)
    body["dimensions"]["recovery"] = {"score": 1, "notes": ""}
    with pytest.raises(ValueError):
        lab.score({"status": "partial"}, body)


def test_exclusive_lock_prevents_overlapping_runs(tmp_path):
    instance = lab.Lab(tmp_path)
    with instance.exclusive():
        with pytest.raises(FileExistsError):
            with instance.exclusive():
                pytest.fail("Concurrent run acquired lock")
    assert not (tmp_path / "run.lock").exists()


def test_single_fault_and_reset_preserve_original(tmp_path, monkeypatch):
    instance = lab.Lab(tmp_path)
    instance.flags.parent.mkdir(parents=True)
    original = {"flags": {"adFailure": {"defaultVariant": "off"}}}
    instance.flags.write_text(json.dumps(original))
    (tmp_path / "flags.original.json").write_text(json.dumps(original))
    monkeypatch.setattr(instance, "verify", lambda: None)
    instance.fault("T-03")
    assert json.loads(instance.flags.read_text())["flags"]["adFailure"]["defaultVariant"] == "on"
    with pytest.raises(ValueError, match="active"):
        instance.fault("T-03")
    instance.fault()
    assert json.loads(instance.flags.read_text()) == original


@pytest.mark.parametrize("fail", [False, True])
def test_run_matches_api_contract_and_always_resets(tmp_path, settings, monkeypatch, fail):
    instance = lab.Lab(tmp_path)
    (tmp_path / "manifest.json").write_text('{"revision": "test"}')
    faults = []
    monkeypatch.setattr(instance, "verify", lambda: None)
    monkeypatch.setattr(instance, "fault", lambda scenario=None: faults.append(scenario))
    monkeypatch.setattr(lab.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        lab,
        "validate_connectors",
        lambda *_: {"prometheus": {"status": "PASSED"}, "loki": {"status": "BLOCKED"}},
    )
    settings.execution_mode = "live"
    settings.prometheus_profile = "otel_demo"
    posts = []

    def respond(request):
        if request.method == "POST":
            AlertWebhook.model_validate(json.loads(request.content))
            posts.append(json.loads(request.content))
            if fail:
                return httpx.Response(503)
            event = (
                {"incident_id": 1, "investigation_id": "test", "duplicate": False}
                if len(posts) == 1
                else {"incident_id": 1, "duplicate": True}
            )
            return httpx.Response(202, json={"events": [event]})
        if request.url.path.endswith("/report"):
            return httpx.Response(200, json={"provider": "deterministic", "model": None})
        if request.url.path.endswith("/timeline"):
            return httpx.Response(200, json={"items": []})
        return httpx.Response(200, json={"status": "completed"})

    client_type = httpx.Client

    @contextmanager
    def client(**kwargs):
        with client_type(transport=httpx.MockTransport(respond), **kwargs) as value:
            yield value

    monkeypatch.setattr(lab.httpx, "Client", client)
    result = lab.run(instance, settings, "http://localhost:8000", "T-03", settle=1)
    assert faults == ["T-03", None]
    assert result["status"] == ("failed" if fail else "partial")
    assert result["after"]
    if not fail:
        assert posts[0] == posts[1]
        assert result["duplicate_verified"]
        assert result["versions"]["provider"] == "deterministic"
    assert list((tmp_path / "runs").glob("*.json"))


def test_configuration_saving_does_not_redact_runtime_values(tmp_path):
    path = tmp_path / "compose.json"
    lab.save(path, {"POSTGRES_PASSWORD": "local-only"}, sanitize=False)
    assert json.loads(path.read_text())["POSTGRES_PASSWORD"] == "local-only"
    lab.save(path, {"POSTGRES_PASSWORD": "local-only"})
    assert json.loads(path.read_text())["POSTGRES_PASSWORD"] == "[REDACTED]"


def test_no_fault_when_baseline_telemetry_is_unavailable(tmp_path, settings, monkeypatch):
    instance = lab.Lab(tmp_path)
    (tmp_path / "manifest.json").write_text("{}")
    monkeypatch.setattr(instance, "verify", lambda: None)
    monkeypatch.setattr(instance, "fault", lambda *_: pytest.fail("Fault must not activate"))
    monkeypatch.setattr(
        lab, "validate_connectors", lambda *_: {"prometheus": {"status": "BLOCKED"}}
    )
    settings.execution_mode = "live"
    settings.prometheus_profile = "otel_demo"
    result = lab.run(instance, settings, "http://localhost:8000", "T-03")
    assert result["status"] == "blocked"
    assert "activation_at" not in result
