"""Hosted workspaces: invited developers send their own alerts; nobody sees anyone else's."""

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest
from conftest import statement_timeout
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool
from pydantic import SecretStr
from test_agent_and_public_demo import FakeGroq, pool_exhaustion

from ai_sre_agent.app import create_app
from ai_sre_agent.config import ConfigurationError, Settings
from ai_sre_agent.connectors import Connectors
from ai_sre_agent.database import ScopedPool, workspace_scope
from ai_sre_agent.migrate import apply_migrations
from ai_sre_agent.secrets_box import (
    hash_password,
    new_invite_token,
    seal,
    unseal,
    verify_password,
)

TOKEN = "console-to-api-token"
DATA_KEY = base64.b64encode(bytes(range(32))).decode()
LOGS = (
    "14:02:11 ERROR checkout.db PoolAcquisitionTimeout: pool of size 20 exhausted\n"
    "14:02:12 ERROR checkout.api POST /checkout 503 after 30004ms"
)
INCIDENT = {
    "title": "Checkout 503s",
    "service": "checkout-api",
    "symptom": "5xx ratio above 5%",
    "evidence": [
        {"kind": "logs", "content": LOGS, "source": "loki"},
        {"kind": "metrics", "content": "db connections in use: 20 of 20"},
    ],
}


@pytest.fixture
def hosted(settings, isolated_database):
    """The API as deployed: a login that row-level security restricts to one workspace."""
    url, schema, conn = isolated_database
    apply_migrations(conn)
    options = f"-c search_path={schema} -c statement_timeout={statement_timeout()}"
    tenant = ConnectionPool(
        url,
        kwargs={"options": options + " -c role=sre_tenant"},
        min_size=1,
        max_size=4,
        timeout=5,
        open=False,
    )
    settings.api_token = SecretStr(TOKEN)
    settings.public_demo = True
    settings.hosted_workspaces = True
    settings.data_key = SecretStr(DATA_KEY)
    settings.llm_provider = "groq"
    settings.llm_agent_loop = True
    settings.llm_daily_call_cap = 50
    pool = ScopedPool(tenant)
    with TestClient(create_app(settings, pool_factory=lambda _: pool)) as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        yield client, conn, settings


def invite(conn, expires=timedelta(days=7)):
    token, digest = new_invite_token()
    conn.execute(
        "INSERT INTO invites(token_hash,expires_at) VALUES (%s,%s)",
        (digest, datetime.now(timezone.utc) + expires),
    )
    return token


def sign_up(client, conn, username="asha"):
    reply = client.post(
        "/auth/invite",
        json={
            "token": invite(conn),
            "username": username,
            "password": "long enough password",
            "workspace_name": username + "'s team",
        },
    )
    assert reply.status_code == 201, reply.text
    workspace = reply.json()["workspace_id"]
    member = {"X-Workspace-Id": str(workspace), "X-Member": username}
    key = client.post("/workspace/ingest-key", headers=member).json()["key"]
    return workspace, member, {"Authorization": "Bearer " + key}


def as_tenant(conn, workspace):
    """Run the next statements as the hosted API login, for one workspace."""
    conn.execute("SET ROLE sre_tenant")
    conn.execute("SELECT set_config('app.workspace_id', %s, false)", (str(workspace),))


@pytest.mark.integration
def test_invited_developer_sends_an_incident_and_reads_the_report(hosted):
    client, conn, _ = hosted
    workspace, member, ingest = sign_up(client, conn)
    reply = client.post("/v1/incidents", json=INCIDENT, headers=ingest)
    assert reply.status_code == 202, reply.text
    run = reply.json()["investigation_id"]
    # The test client runs the after-reply investigation before returning.
    items = client.get("/console/incidents", headers=member).json()["items"]
    assert [(x["title"], x["latest_run_status"]) for x in items] == [("Checkout 503s", "completed")]
    report = client.get(f"/investigations/{run}/report", headers=member).json()
    assert (report["mode"], report["provider"]) == ("provided", "deterministic")
    assert report["analysis"]["hypotheses"][0]["cause"] == "database pool exhaustion"
    sent = {item["source"]: item["content"] for item in report["evidence"]}
    assert sent["sent:loki"] == LOGS and not any(x["synthetic"] for x in report["evidence"])
    view = client.get("/workspace", headers=member).json()
    assert view["usage"]["incidents"] == 1 and view["has_groq_key"] is False
    assert view["id"] == workspace and view["ingest_key_prefix"].startswith("sre_")


@pytest.mark.integration
def test_a_slow_workspace_run_keeps_its_lease(hosted, monkeypatch):
    """Renewal happens on another thread, which must act for the same workspace."""
    client, conn, _ = hosted
    _, member, ingest = sign_up(client, conn)
    monkeypatch.setattr("ai_sre_agent.worker.RENEW_SECONDS", 0.1)
    original = Connectors.runbooks

    def slow(self, *args):
        conn.execute("UPDATE investigations SET lease_until=now()+interval '1 second'")
        time.sleep(1.5)
        return original(self, *args)

    monkeypatch.setattr(Connectors, "runbooks", slow)
    run = client.post("/v1/incidents", json=INCIDENT, headers=ingest).json()["investigation_id"]
    assert client.get(f"/investigations/{run}/report", headers=member).status_code == 200


@pytest.mark.integration
def test_workspaces_cannot_see_or_change_each_other(hosted):
    client, conn, _ = hosted
    first, member_a, ingest_a = sign_up(client, conn, "asha")
    second, member_b, _ = sign_up(client, conn, "bilal")
    sent = client.post("/v1/incidents", json=INCIDENT, headers=ingest_a).json()
    incident, run = sent["incident_id"], sent["investigation_id"]
    assert client.get("/console/incidents", headers=member_b).json()["items"] == []
    assert client.get("/console/overview", headers=member_b).json()["counts"]["reports"] == 0
    for path in (
        f"/incidents/{incident}",
        f"/investigations/{run}",
        f"/investigations/{run}/report",
        f"/investigations/{run}/evidence",
    ):
        assert client.get(path, headers=member_b).status_code == 404, path
        assert client.get(path, headers=member_a).status_code == 200, path
    assert client.get(f"/incidents/{incident}/timeline", headers=member_b).json()["items"] == []
    patch = client.patch(
        f"/incidents/{incident}/status", json={"status": "resolved"}, headers=member_b
    )
    assert patch.status_code == 404
    again = client.post(f"/workspace/incidents/{incident}/investigate", headers=member_b)
    assert again.status_code == 404
    choice = {"decision": "approved", "option_id": "pool-stop-holder"}
    decision, decisions = f"/investigations/{run}/decision", f"/investigations/{run}/decisions"
    assert client.post(decision, json=choice, headers=member_b).status_code == 404
    assert client.post(decision, json=choice).status_code == 403
    made = client.post(decision, json=choice, headers=member_a)
    assert made.status_code == 201 and made.json()["actor"] == "asha"
    assert len(client.get(decisions, headers=member_a).json()["items"]) == 1
    assert client.get(decisions, headers=member_b).json()["items"] == []
    assert client.get(decisions).status_code == 403
    # The public demo shows none of it either.
    public = client.get("/console/incidents").json()["items"]
    assert incident not in [x["id"] for x in public]
    assert client.get(f"/investigations/{run}/report").status_code == 404

    # The database refuses directly, whatever the query says.
    as_tenant(conn, second)
    assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM incident_evidence").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM workspaces").fetchone()[0] == 1
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO incidents(title,path,symptom,severity,workspace_id) "
            "VALUES ('x','/','x','SEV3',%s)",
            (first,),
        )
    assert conn.execute("UPDATE incidents SET status='resolved'").rowcount == 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM members")
    conn.execute("SELECT set_config('app.workspace_id', '', false)")
    assert conn.execute("SELECT count(*) FROM investigations").fetchone()[0] == 0
    # Workspace 1, the public demo, can be read but never changed.
    conn.execute("SELECT set_config('app.workspace_id', '1', false)")
    conn.execute("RESET ROLE")
    conn.execute(
        "INSERT INTO incidents(title,path,symptom,severity,workspace_id) "
        "VALUES ('demo','/','x','SEV3',1)"
    )
    conn.execute("SET ROLE sre_tenant")
    assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1
    assert conn.execute("UPDATE incidents SET status='resolved'").rowcount == 0
    assert conn.execute("DELETE FROM incidents").rowcount == 0
    conn.execute("RESET ROLE")


@pytest.mark.integration
def test_demo_runner_logins_see_only_the_public_demo(hosted):
    client, conn, _ = hosted
    _, _, ingest = sign_up(client, conn)
    client.post("/v1/incidents", json=INCIDENT, headers=ingest)
    conn.execute(
        "INSERT INTO incidents(title,path,symptom,severity) VALUES ('demo','/','x','SEV3')"
    )
    conn.execute(
        "DO $$ BEGIN EXECUTE format('GRANT USAGE ON SCHEMA %I TO sre_demo_only', "
        "current_schema()); END $$"
    )
    conn.execute("GRANT SELECT ON incidents, investigations TO sre_demo_only")
    conn.execute("SET ROLE sre_demo_only")
    # Even when it names another workspace.
    conn.execute("SELECT set_config('app.workspace_id', '2', false)")
    assert conn.execute("SELECT title FROM incidents").fetchall() == [("demo",)]
    assert conn.execute("SELECT count(*) FROM investigations").fetchone()[0] == 0
    conn.execute("RESET ROLE")


@pytest.mark.integration
def test_keys_invites_and_sign_in_are_checked(hosted):
    client, conn, _ = hosted
    workspace, member, ingest = sign_up(client, conn)
    anonymous = {"Authorization": ""}
    assert client.post("/v1/incidents", json=INCIDENT, headers=anonymous).status_code == 401
    wrong = {"Authorization": "Bearer sre_not-a-real-key"}
    assert client.post("/v1/incidents", json=INCIDENT, headers=wrong).status_code == 401
    # The console token is not an ingest key, and an ingest key does not open the console.
    assert client.post("/v1/incidents", json=INCIDENT).status_code == 401
    assert client.get("/workspace", headers=ingest).status_code == 403
    replaced = client.post("/workspace/ingest-key", headers=member).json()["key"]
    assert client.post("/v1/incidents", json=INCIDENT, headers=ingest).status_code == 401
    fresh = {"Authorization": "Bearer " + replaced}
    assert client.post("/v1/incidents", json=INCIDENT, headers=fresh).status_code == 202

    # Member headers count only with the console's API token, for a real member.
    stolen = {**member, "Authorization": "Bearer guess"}
    assert client.get("/workspace", headers=stolen).status_code == 401
    impostor = {**member, "X-Member": "someone"}
    assert client.get("/workspace", headers=impostor).status_code == 401
    demo = {**member, "X-Workspace-Id": "1"}
    assert client.get("/workspace", headers=demo).status_code == 403
    # Members get their workspace, not the operator's controls.
    for method, path in (
        ("PUT", "/settings/ai"),
        ("POST", f"/incidents/{workspace}/investigations"),
        ("POST", "/webhooks/alertmanager"),
        ("GET", "/notifications"),
        ("POST", "/console/sample"),
    ):
        assert client.request(method, path, headers=member).status_code == 403, path
    assert client.get("/workspace").status_code == 403  # The public demo has no workspace.

    used = invite(conn)
    signup = {"token": used, "username": "carol", "password": "long enough password"}
    assert client.post("/auth/invite", json={**signup, "workspace_name": "c"}).status_code == 201
    again = {**signup, "username": "dev2", "workspace_name": "c"}
    assert client.post("/auth/invite", json=again).status_code == 410
    expired = {**again, "token": invite(conn, timedelta(seconds=-1))}
    assert client.post("/auth/invite", json=expired).status_code == 410
    taken = {**again, "token": invite(conn), "username": "carol"}
    assert client.post("/auth/invite", json=taken).status_code == 409
    weak = {**again, "token": invite(conn), "password": "short"}
    assert client.post("/auth/invite", json=weak).status_code == 422
    assert client.post("/auth/invite", json=again, headers=anonymous).status_code == 401

    good = {"username": "asha", "password": "long enough password"}
    assert client.post("/auth/login", json=good).json()["workspace_id"] == workspace
    assert client.post("/auth/login", json={**good, "username": "nobody"}).status_code == 401
    for _ in range(10):
        bad = client.post("/auth/login", json={**good, "password": "wrong password"})
        assert bad.status_code == 401
    # A locked account answers exactly like a wrong password or an unknown name.
    locked = client.post("/auth/login", json=good)
    unknown = client.post("/auth/login", json={**good, "username": "nobody"})
    assert (locked.status_code, locked.json()) == (401, unknown.json())
    conn.execute("UPDATE members SET locked_until=now()")
    assert client.post("/auth/login", json=good).status_code == 200


@pytest.mark.integration
def test_limits_and_redaction(hosted):
    client, conn, settings = hosted
    workspace, member, ingest = sign_up(client, conn)
    settings.workspace_alerts_per_hour = 2
    secret = {"kind": "logs", "content": "db password=hunter2 auth Bearer abc.def.ghi"}
    first = client.post("/v1/incidents", json={**INCIDENT, "evidence": [secret]}, headers=ingest)
    assert first.status_code == 202
    stored = conn.execute("SELECT content FROM incident_evidence").fetchone()[0]
    assert "hunter2" not in stored and "abc.def" not in stored and "[REDACTED]" in stored
    assert client.post("/v1/incidents", json=INCIDENT, headers=ingest).status_code == 202
    limited = client.post("/v1/incidents", json=INCIDENT, headers=ingest)
    assert limited.status_code == 429 and "2 alerts an hour" in limited.json()["detail"]
    settings.workspace_alerts_per_hour, settings.workspace_runs_per_day = 30, 2
    assert client.post("/workspace/test-alert", headers=member).status_code == 429
    big = {**INCIDENT, "evidence": [{"kind": "logs", "content": "x" * 65537}]}
    assert client.post("/v1/incidents", json=big, headers=ingest).status_code == 422
    huge = {**INCIDENT, "symptom": "x" * 262145}
    assert client.post("/v1/incidents", json=huge, headers=ingest).status_code == 413
    # Incidents past the retention period are removed when new alerts arrive.
    settings.workspace_runs_per_day = 30
    conn.execute("UPDATE incidents SET detected_at=now()-interval '31 days'")
    assert client.post("/v1/incidents", json=INCIDENT, headers=ingest).status_code == 202
    assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1


@pytest.mark.integration
def test_alertmanager_payload_with_evidence_in_annotations(hosted):
    client, conn, _ = hosted
    _, member, ingest = sign_up(client, conn)
    alert = {
        "status": "firing",
        "labels": {"alertname": "CheckoutErrors", "service": "checkout-api"},
        "annotations": {
            "summary": "Checkout errors",
            "evidence_metrics": "5xx ratio 0.079",
            "evidence_logs": LOGS,
        },
        "startsAt": "2026-12-21T14:02:00Z",
        "fingerprint": "abc123",
    }
    payload = {"version": "4", "receiver": "sre-agent", "alerts": [alert]}
    first = client.post("/v1/alerts", json=payload, headers=ingest).json()["events"]
    assert first[0]["duplicate"] is False
    # Alertmanager repeats notifications; the occurrence is recognised.
    assert client.post("/v1/alerts", json=payload, headers=ingest).json()["events"][0]["duplicate"]
    kinds = conn.execute("SELECT kind FROM incident_evidence ORDER BY kind").fetchall()
    assert kinds == [("logs",), ("metrics",)]
    report = client.get(
        f"/investigations/{first[0]['investigation_id']}/report", headers=member
    ).json()
    assert report["analysis"]["outcome"] == "hypotheses"
    # Another workspace may send the very same alert and gets its own incident.
    _, _, other = sign_up(client, conn, "bilal")
    assert (
        client.post("/v1/alerts", json=payload, headers=other).json()["events"][0]["duplicate"]
        is False
    )


@pytest.mark.integration
def test_own_groq_key_is_sealed_and_used_only_for_that_workspace(hosted, monkeypatch):
    client, conn, settings = hosted
    workspace, member, ingest = sign_up(client, conn)
    key = "gsk_" + "a" * 40
    monkeypatch.setattr("ai_sre_agent.workspaces.groq_key_works", lambda supplied: False)
    rejected = client.put("/workspace/groq-key", json={"key": key}, headers=member)
    assert rejected.status_code == 422
    monkeypatch.setattr("ai_sre_agent.workspaces.groq_key_works", lambda supplied: True)
    assert (
        client.put("/workspace/groq-key", json={"key": "sk-x"}, headers=member).status_code == 422
    )
    saved = client.put("/workspace/groq-key", json={"key": key}, headers=member)
    assert saved.json() == {"has_groq_key": True}
    sealed = conn.execute("SELECT groq_key_cipher FROM workspaces WHERE id=%s", (workspace,))
    sealed = sealed.fetchone()[0]
    assert key not in sealed and unseal(settings.data_key, workspace, sealed) == key
    with pytest.raises(ValueError):
        unseal(settings.data_key, workspace + 1, sealed)
    view = client.get("/workspace", headers=member)
    assert view.json()["has_groq_key"] and key not in view.text

    api = FakeGroq(["logs", "metrics", "conclude"], pool_exhaustion)
    seen = []
    original = api.json

    def record(method, url, *, headers=None, **kwargs):
        seen.append(headers["Authorization"])
        return original(method, url, headers=headers, **kwargs)

    api.json = record
    monkeypatch.setattr(
        "ai_sre_agent.workflow.Connectors", lambda scoped: Connectors(scoped, http=api)
    )
    run = client.post("/v1/incidents", json=INCIDENT, headers=ingest).json()["investigation_id"]
    report = client.get(f"/investigations/{run}/report", headers=member).json()
    assert (report["provider"], report["model"]) == ("groq", "openai/gpt-oss-20b")
    assert report["analysis"]["hypotheses"][0]["cause"] == "database pool exhaustion"
    assert seen == ["Bearer " + key] * 3
    # Only evidence that was sent is offered to the model.
    offered = json.dumps(api.bodies[0]["response_format"])
    assert '"logs"' in offered and '"traces"' not in offered
    calls = conn.execute("SELECT workspace_id,calls FROM llm_spend").fetchall()
    assert calls == [(workspace, 3)]
    assert client.delete("/workspace/groq-key", headers=member).json() == {"has_groq_key": False}


@pytest.mark.integration
def test_stalled_runs_resume_from_the_console(hosted, monkeypatch):
    client, conn, _ = hosted
    _, member, ingest = sign_up(client, conn)
    monkeypatch.setattr("ai_sre_agent.workspaces.drain", lambda *args, **kwargs: 0)
    run = client.post("/v1/incidents", json=INCIDENT, headers=ingest).json()["investigation_id"]
    monkeypatch.undo()
    assert client.get(f"/investigations/{run}", headers=member).json()["status"] == "queued"
    assert client.post("/workspace/drain", headers=member).json() == {"waiting": 1}
    assert client.get(f"/investigations/{run}", headers=member).json()["status"] == "completed"
    assert client.post("/workspace/drain", headers=member).json() == {"waiting": 0}


@pytest.mark.integration
def test_test_alert_shows_a_full_investigation(hosted):
    client, conn, _ = hosted
    _, member, _ = sign_up(client, conn)
    run = client.post("/workspace/test-alert", headers=member).json()["investigation_id"]
    report = client.get(f"/investigations/{run}/report", headers=member).json()
    assert report["analysis"]["hypotheses"][0]["cause"] == "database pool exhaustion"


@pytest.mark.integration
def test_public_demo_requests_cannot_write(hosted):
    client, conn, _ = hosted
    assert client.get("/console/overview").status_code == 200
    assert client.post("/incidents", json={}).status_code == 403
    pool = client.app.state.pool
    with workspace_scope(1, read_only=True), pool.connection() as tenant:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            tenant.execute(
                "INSERT INTO incidents(title,path,symptom,severity) VALUES ('x','/','x','SEV3')"
            )


def test_hosted_mode_needs_the_demo_and_a_data_key():
    base = dict(postgres_db="d", postgres_user="u", postgres_password="p")
    demo = dict(base, public_demo=True, api_token="t" * 32, hosted_workspaces=True)
    with pytest.raises(ValueError, match="DATA_KEY"):
        Settings(**demo)
    with pytest.raises(ValueError, match="32 random bytes"):
        Settings(**demo, data_key=base64.b64encode(b"short").decode())
    with pytest.raises(ValueError, match="PUBLIC_DEMO"):
        Settings(**dict(demo, public_demo=False), data_key=DATA_KEY)
    with pytest.raises(ValueError, match="per workspace"):
        Settings(**base, execution_mode="provided")
    assert Settings(**demo, data_key=DATA_KEY).hosted_workspaces
    assert issubclass(ConfigurationError, ValueError)


def test_passwords_and_sealed_keys():
    stored = hash_password("long enough password")
    assert verify_password("long enough password", stored)
    assert not verify_password("long enough passwork", stored)
    assert not verify_password("anything", None) and not verify_password("x", "scrypt$zz$zz")
    key = SecretStr(DATA_KEY)
    assert unseal(key, 7, seal(key, 7, "gsk_secret")) == "gsk_secret"
    other = SecretStr(base64.b64encode(bytes(32)).decode())
    with pytest.raises(ValueError):
        unseal(other, 7, seal(key, 7, "gsk_secret"))


def test_workspace_routes_do_not_exist_outside_hosted_mode(settings, fake_pool):
    settings.api_token = SecretStr(TOKEN)
    with TestClient(create_app(settings, pool_factory=lambda _: fake_pool)) as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        for path in ("/v1/incidents", "/v1/alerts", "/auth/login", "/workspace/test-alert"):
            assert client.post(path, json={}).status_code == 404


def test_owner_can_reset_a_forgotten_password(hosted, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from reset_password import reset

    client, conn, _ = hosted
    sign_up(client, conn)
    old = client.post("/auth/login", json={"username": "asha", "password": "long enough password"})
    password = "a temporary password"
    assert reset(conn, " Asha ", password)
    assert not reset(conn, "nobody", password)
    refused = client.post(
        "/auth/login", json={"username": "asha", "password": "long enough password"}
    )
    new = client.post("/auth/login", json={"username": "asha", "password": password})
    assert refused.status_code == 401 and new.status_code == 200
    assert new.json()["session_version"] == old.json()["session_version"] + 1
