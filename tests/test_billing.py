"""Plans, payments and account controls for hosted workspaces. Razorpay is never contacted."""

import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from pydantic import SecretStr
from test_workspaces import DATA_KEY, INCIDENT, as_tenant, sign_up

# The hosted fixture is shared with the workspace tests.
from test_workspaces import hosted as hosted

from ai_sre_agent.billing import PLANS
from ai_sre_agent.config import Settings

SECRET = "webhook-test-secret"
PASSWORD = "long enough password"


class Razorpay:
    """Answers the four calls billing.py makes, as Razorpay's API reference describes them."""

    def __init__(self):
        self.calls = []
        self.price = {name: plan["price"] * 100 for name, plan in PLANS.items()}
        self.fail = False

    def request(self, method, url, *, json=None, auth=None, timeout=None):
        path = url.removeprefix("https://api.razorpay.com/v1")
        self.calls.append((method, path, json))
        assert auth == ("rzp_test_key", "key-secret") and timeout
        if self.fail:
            return httpx.Response(400, json={"error": {"code": "BAD_REQUEST_ERROR"}})
        if path.startswith("/plans/"):
            name = path.removeprefix("/plans/plan_").lower()
            item = {"amount": self.price[name], "currency": "INR"}
            return httpx.Response(200, json={"period": "monthly", "interval": 1, "item": item})
        if path == "/subscriptions":
            number = sum(call[1] == path for call in self.calls)
            reply = {"id": f"sub_{number}", "short_url": f"https://rzp.io/i/{number}"}
            return httpx.Response(200, json=reply)
        return httpx.Response(200, json={"status": "cancelled"})


@pytest.fixture
def paid(hosted, monkeypatch):
    client, conn, settings = hosted
    settings.razorpay_key_id = "rzp_test_key"
    settings.razorpay_key_secret = SecretStr("key-secret")
    settings.razorpay_webhook_secret = SecretStr(SECRET)
    settings.razorpay_plan_pro, settings.razorpay_plan_team = "plan_PRO", "plan_TEAM"
    settings.open_signup = True
    razorpay = Razorpay()
    monkeypatch.setattr("ai_sre_agent.billing.httpx.request", razorpay.request)
    return client, conn, settings, razorpay


def free_member(client, username="ravi"):
    account = {"username": username, "password": PASSWORD, "workspace_name": "Ravi's shop"}
    reply = client.post("/auth/signup", json=account)
    assert reply.status_code == 201, reply.text
    workspace = reply.json()["workspace_id"]
    return workspace, {"X-Workspace-Id": str(workspace), "X-Member": username}


def notify(client, kind, subscription="sub_1", status="active", *, days=30, at=None, secret=SECRET):
    now = int(time.time())
    entity = {"id": subscription, "status": status, "current_end": now + days * 86400}
    body = json.dumps(
        {
            "event": "subscription." + kind,
            "created_at": at or now,
            "payload": {"subscription": {"entity": entity}},
        }
    ).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    # Razorpay does not hold the console's API token.
    headers = {"X-Razorpay-Signature": signature, "Authorization": ""}
    return client.post("/webhooks/razorpay", content=body, headers=headers)


def plan(client, member):
    view = client.get("/workspace", headers=member).json()
    return view["plan"], view["limits"]["runs_per_month"], view["subscription"]


@pytest.mark.integration
def test_a_plan_starts_only_with_a_signed_charge_and_ends_with_the_paid_period(paid):
    client, conn, _, razorpay = paid
    workspace, member = free_member(client)
    assert plan(client, member) == ("free", 30, None)

    reply = client.post("/workspace/billing/checkout", json={"plan": "pro"}, headers=member)
    assert reply.json() == {"checkout_url": "https://rzp.io/i/1"}
    again = client.post("/workspace/billing/checkout", json={"plan": "pro"}, headers=member)
    assert again.json() == reply.json()  # Reopening the page does not start a second one.
    assert plan(client, member)[0] == "free"

    assert notify(client, "charged", secret="forged").status_code == 401
    assert notify(client, "authenticated", status="authenticated").status_code == 200
    assert notify(client, "activated").status_code == 200
    assert plan(client, member)[0] == "free"  # Authorised is not paid.

    assert notify(client, "charged").json() == {"status": "recorded"}
    name, runs, subscription = plan(client, member)
    assert (name, runs, subscription["renews"]) == ("pro", 300, True)
    # A repeated or late event changes nothing.
    before = conn.execute("SELECT status,paid_until FROM subscriptions").fetchone()
    old = int(time.time()) - 86400
    notify(client, "pending", status="pending", at=old)
    notify(client, "charged", days=1, at=old)
    assert conn.execute("SELECT status,paid_until FROM subscriptions").fetchone() == before

    second = client.post("/workspace/billing/checkout", json={"plan": "team"}, headers=member)
    assert second.status_code == 409
    assert client.post("/workspace/billing/cancel", headers=member).json() == {"renews": False}
    assert razorpay.calls[-1] == (
        "POST",
        "/subscriptions/sub_1/cancel",
        {"cancel_at_cycle_end": True},
    )
    name, _, subscription = plan(client, member)
    assert (name, subscription["renews"]) == ("pro", False)  # Already paid for.
    conn.execute("UPDATE subscriptions SET paid_until=now()-interval '4 days'")
    assert plan(client, member)[:2] == ("free", 30)
    actions = [
        r[0]
        for r in conn.execute(
            "SELECT kind FROM timeline_events WHERE workspace_id=%s", (workspace,)
        )
    ]
    assert {"billing.checkout", "billing.charged", "billing.cancelled"} <= set(actions)


@pytest.mark.integration
def test_checkout_refuses_a_price_the_site_does_not_show(paid):
    client, conn, _, razorpay = paid
    _, member = free_member(client)
    razorpay.price["pro"] += 100
    body = {"plan": "pro"}
    assert client.post("/workspace/billing/checkout", json=body, headers=member).status_code == 503
    razorpay.fail = True
    assert client.post("/workspace/billing/checkout", json=body, headers=member).status_code == 502
    assert conn.execute("SELECT count(*) FROM subscriptions").fetchone()[0] == 0
    free = client.post("/workspace/billing/checkout", json={"plan": "free"}, headers=member)
    assert free.status_code == 422


@pytest.mark.integration
def test_changing_your_mind_closes_the_first_payment_page(paid):
    client, _, _, razorpay = paid
    _, member = free_member(client)
    for name in ("pro", "team"):
        reply = client.post("/workspace/billing/checkout", json={"plan": name}, headers=member)
        assert reply.status_code == 201
    cancelled = ("POST", "/subscriptions/sub_1/cancel", {"cancel_at_cycle_end": False})
    assert cancelled in razorpay.calls
    notify(client, "charged", "sub_2")
    assert plan(client, member)[:2] == ("team", 1500)


@pytest.mark.integration
def test_webhook_ignores_what_it_does_not_know(paid):
    client, conn, settings, _ = paid
    assert notify(client, "charged", "sub_unknown").json() == {"status": "ignored"}
    body = b'{"event":"subscription.charged"}'
    signature = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-Razorpay-Signature": signature}
    assert client.post("/webhooks/razorpay", content=body, headers=headers).status_code == 422
    settings.razorpay_key_id = None
    assert notify(client, "charged").status_code == 404


@pytest.mark.integration
def test_a_workspace_cannot_grant_itself_a_plan_or_touch_another(paid):
    client, conn, _, _ = paid
    mine, member = free_member(client)
    other, _ = free_member(client, "meera")
    client.post("/workspace/billing/checkout", json={"plan": "pro"}, headers=member)
    as_tenant(conn, mine)
    try:
        for statement in (
            "UPDATE subscriptions SET paid_until=now()+interval '1 year'",
            "INSERT INTO subscriptions(id,plan,checkout_url,paid_until) "
            "VALUES ('sub_mine','team','https://x',now()+interval '1 year')",
            "UPDATE workspaces SET base_plan='invited'",
            f"INSERT INTO subscriptions(id,plan,checkout_url,workspace_id) "
            f"VALUES ('sub_other','team','https://x',{other})",
            "SELECT password_hash FROM members",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
        deleted = conn.execute("SELECT delete_workspace(%s)", (other,)).fetchone()[0]
        changed = conn.execute("SELECT change_password(%s,'meera','x')", (other,)).fetchone()[0]
        assert (deleted, changed) == (False, None)
    finally:
        conn.execute("RESET ROLE")


@pytest.mark.integration
def test_monthly_limit_holds_under_parallel_requests_and_after_retention(paid, monkeypatch):
    client, conn, _, _ = paid
    monkeypatch.setattr("ai_sre_agent.workspaces.drain", lambda *args, **kwargs: 0)
    limits = {**PLANS["free"]["limits"], "runs_per_month": 3}
    monkeypatch.setitem(PLANS["free"], "limits", limits)
    _, member = free_member(client)
    key = client.post("/workspace/ingest-key", headers=member).json()["key"]
    ingest = {"Authorization": "Bearer " + key}

    def send(_):
        return client.post("/v1/incidents", json=INCIDENT, headers=ingest).status_code

    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(send, range(8))) == [202] * 3 + [429] * 5
    # A refused request leaves nothing behind and is not counted.
    assert conn.execute("SELECT count(*) FROM incidents").fetchone()[0] == 3
    conn.execute("DELETE FROM incidents")
    assert send(0) == 429
    assert client.get("/workspace", headers=member).json()["usage"]["runs_this_month"] == 3


@pytest.mark.integration
def test_invited_members_keep_their_limits(paid):
    client, conn, _, _ = paid
    _, member, _ = sign_up(client, conn)
    view = client.get("/workspace", headers=member).json()
    assert (view["plan"], view["limits"]["runs_per_month"]) == ("invited", None)
    client.post("/workspace/billing/checkout", json={"plan": "pro"}, headers=member)
    notify(client, "charged")
    after = client.get("/workspace", headers=member).json()["limits"]
    assert after["runs_per_month"] is None
    assert all(after[k] >= v for k, v in view["limits"].items() if v is not None)


@pytest.mark.integration
def test_open_sign_up_can_be_closed_and_is_capped(paid):
    client, _, settings, _ = paid
    settings.signups_per_day = 1
    free_member(client)
    account = {"username": "extra", "password": PASSWORD, "workspace_name": "x"}
    assert client.post("/auth/signup", json=account).status_code == 429
    assert client.get("/plans").json() == {"open_signup": True, "paid_plans": True}
    settings.open_signup = False
    assert client.get("/plans").json()["open_signup"] is False
    assert client.post("/auth/signup", json=account).status_code == 403
    anonymous = {"Authorization": ""}
    assert client.get("/plans", headers=anonymous).status_code == 401
    assert client.post("/auth/signup", json=account, headers=anonymous).status_code == 401


@pytest.mark.integration
def test_changing_the_password_ends_other_sessions(paid):
    client, _, _, _ = paid
    _, member = free_member(client)
    change = {"current": "not my password", "new": "a different password"}
    assert client.post("/workspace/password", json=change, headers=member).status_code == 422
    change["current"] = PASSWORD
    reply = client.post("/workspace/password", json=change, headers=member)
    assert reply.json()["session_version"] == 2
    assert client.get("/workspace", headers=member).status_code == 401
    fresh = {**member, "X-Member-Session": "2"}
    assert client.get("/workspace", headers=fresh).status_code == 200
    login = {"username": "ravi", "password": PASSWORD}
    assert client.post("/auth/login", json=login).status_code == 401


@pytest.mark.integration
def test_deleting_a_workspace_stops_payment_and_leaves_nothing(paid):
    client, conn, _, razorpay = paid
    workspace, member = free_member(client)
    _, other = free_member(client, "meera")
    client.post("/workspace/test-alert", headers=member)
    client.post("/workspace/test-alert", headers=other)
    client.post("/workspace/billing/checkout", json={"plan": "pro"}, headers=member)
    notify(client, "charged")
    wrong = {"password": "not my password"}
    assert client.post("/workspace/delete", json=wrong, headers=member).status_code == 422
    razorpay.fail = True  # Never erase an account that would still be charged.
    right = {"password": PASSWORD}
    assert client.post("/workspace/delete", json=right, headers=member).status_code == 502
    assert client.get("/workspace", headers=member).status_code == 200
    razorpay.fail = False
    reply = client.post("/workspace/delete", json=right, headers=member)
    assert reply.json() == {"deleted": True}
    assert razorpay.calls[-1][2] == {"cancel_at_cycle_end": False}
    assert client.get("/workspace", headers=member).status_code == 401
    tables = conn.execute(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema=current_schema() AND column_name='workspace_id'"
    ).fetchall()
    assert len(tables) > 15
    for (table,) in tables:
        left = conn.execute(
            psycopg.sql.SQL("SELECT count(*) FROM {} WHERE workspace_id=%s").format(
                psycopg.sql.Identifier(table)
            ),
            (workspace,),
        ).fetchone()[0]
        assert left == 0, table
    assert client.get("/workspace", headers=other).json()["usage"]["incidents"] == 1


def test_payment_settings_are_all_or_nothing():
    base = dict(postgres_db="d", postgres_user="u", postgres_password="p")
    hosted = dict(
        base, public_demo=True, api_token="t" * 32, hosted_workspaces=True, data_key=DATA_KEY
    )
    with pytest.raises(ValueError, match="all five"):
        Settings(**hosted, razorpay_key_id="rzp_test_abc")
    with pytest.raises(ValueError, match="HOSTED_WORKSPACES"):
        Settings(**base, open_signup=True)
    assert not Settings(**hosted).open_signup


def test_prices_shown_by_the_console_match_the_api():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert (root / "web/lib/plans.json").read_text(encoding="utf-8") == (
        root / "ai_sre_agent/plans.json"
    ).read_text(encoding="utf-8")
