"""Regression tests for the codebase audit fixes (see docs/code-review.md)."""

import hashlib
import inspect
import json
import os
import stat
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from ai_sre_agent.accounts import authenticate
from ai_sre_agent.app import create_app
from ai_sre_agent.connectors import BoundedHTTP, ConnectorError, Connectors
from ai_sre_agent.domain import Alert
from ai_sre_agent.migrate import apply_migrations
from ai_sre_agent.safety import write_private_text
from ai_sre_agent.store import Store


def account(name, token, **extra):
    return {
        "name": name,
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "role": "operator",
        **extra,
    }


def request_with(path, token):
    settings = SimpleNamespace(operator_accounts_file=str(path))
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings)),
        headers={"authorization": "Bearer " + token},
    )


def test_cached_accounts_reload_when_file_changes(tmp_path):
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps([account("alice", "alice-token-0123456789")]), encoding="utf-8")
    assert authenticate(request_with(path, "alice-token-0123456789")).name == "alice"
    # Disabling an account must take effect without restarting the API.
    time.sleep(0.01)
    path.write_text(
        json.dumps([account("alice", "alice-token-0123456789", disabled=True)]),
        encoding="utf-8",
    )
    os.utime(path, ns=(time.time_ns(), time.time_ns() + 1_000_000))
    with pytest.raises(HTTPException) as denied:
        authenticate(request_with(path, "alice-token-0123456789"))
    assert denied.value.status_code == 401


def test_invalid_accounts_file_is_not_cached_as_valid(tmp_path):
    path = tmp_path / "accounts.json"
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(HTTPException) as failed:
        authenticate(request_with(path, "anything"))
    assert failed.value.status_code == 503


def test_private_secret_file_is_owner_only(tmp_path):
    path = tmp_path / "nested" / "secrets.env"
    write_private_text(path, "TOKEN=value\n")
    write_private_text(path, "TOKEN=replaced\n")
    assert path.read_text(encoding="utf-8") == "TOKEN=replaced\n"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_kubernetes_selector_rejects_non_label_service(settings):
    settings.kubernetes_url = "http://kubernetes.internal"
    seen = []
    transport = httpx.MockTransport(
        lambda request: seen.append(request) or httpx.Response(200, json={"items": []})
    )
    connectors = Connectors(settings, BoundedHTTP(transport=transport))
    with pytest.raises(ConnectorError, match="label value"):
        connectors.kubernetes({"service": "checkout,app!=x", "environment": "local"})
    assert seen == []
    assert connectors.kubernetes({"service": "checkout", "environment": "local"})
    assert seen[0].url.params["labelSelector"] == "app=checkout"


def test_non_object_event_stream_payload_is_a_connector_error():
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=b"data: [1, 2]\n"
        )
    )
    with pytest.raises(ConnectorError, match="no matching"):
        BoundedHTTP(transport=transport).json("POST", "http://mcp.internal", body={"id": 1})


def test_slow_endpoint_does_not_occupy_the_sync_threadpool():
    app = create_app()
    route = next(r for r in app.routes if getattr(r, "path", None) == "/slow")
    assert inspect.iscoroutinefunction(route.endpoint)


# --- PostgreSQL integration (skipped unless TEST_DATABASE_URL is set) ---


@pytest.fixture
def runtime(settings, database_pool):
    pool, conn = database_pool
    apply_migrations(conn)
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        yield client, Store(pool), conn, settings


def alert(**labels):
    return Alert(
        status="firing",
        labels={"alertname": "Error", **labels},
        startsAt=datetime.now(timezone.utc),
        fingerprint="audit-" + "-".join(sorted(labels.values())),
    )


@pytest.mark.integration
def test_alert_with_invalid_scope_label_is_ignored(runtime):
    client, store, conn, settings = runtime
    result = store.ingest_alerts(
        [alert(service="bad service,app!=x"), alert(service="checkout", scenario="rm -rf")],
        settings,
    )
    assert result[0] == {"ignored": "invalid service/environment label"}
    assert result[1]["duplicate"] is False
    # Unknown scenario labels are dropped rather than queued for a failing replay.
    assert conn.execute("SELECT scenario FROM investigations").fetchall() == [(None,)]


@pytest.mark.integration
def test_retention_removes_alert_created_incidents(runtime):
    client, store, conn, settings = runtime
    incident_id = store.ingest_alerts([alert(service="checkout")], settings)[0]["incident_id"]
    conn.execute("UPDATE investigations SET status='cancelled'")
    conn.execute(
        "UPDATE incidents SET status='resolved', detected_at=%s WHERE id=%s",
        (datetime.now(timezone.utc) - timedelta(days=60), incident_id),
    )
    assert store.retention(30) == 1
    assert conn.execute("SELECT count(*) FROM alert_occurrences").fetchone()[0] == 0


@pytest.mark.integration
def test_exhausted_lease_failure_is_audited(runtime):
    client, store, conn, settings = runtime
    store.ingest_alerts([alert(service="checkout")], settings)
    conn.execute(
        "UPDATE investigations SET status='running', attempt=%s, "
        "lease_until=now()-interval '1 second'",
        (settings.max_job_attempts,),
    )
    assert store.claim(settings) is None
    kinds = [row[0] for row in conn.execute("SELECT kind FROM timeline_events ORDER BY id")]
    assert kinds[-1] == "investigation.failed"
    assert conn.execute("SELECT status, error FROM investigations").fetchone() == (
        "failed",
        "attempts_exhausted",
    )


@pytest.mark.integration
def test_scoped_incident_list_uses_repository_filter(runtime, tmp_path):
    client, store, conn, settings = runtime
    for service in ("checkout", "billing"):
        client.post(
            "/incidents",
            json={
                "title": service,
                "path": "/",
                "symptom": "error",
                "severity": "SEV2",
                "service": service,
            },
        )
    path = tmp_path / "accounts.json"
    path.write_text(
        json.dumps([account("scoped", "scoped-token-0123456789", services=["checkout"])]),
        encoding="utf-8",
    )
    settings.operator_accounts_file = str(path)
    items = client.get(
        "/incidents", headers={"Authorization": "Bearer scoped-token-0123456789"}
    ).json()["items"]
    assert [item["service"] for item in items] == ["checkout"]
