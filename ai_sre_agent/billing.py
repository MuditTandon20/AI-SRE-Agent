"""Paid plans through Razorpay Subscriptions. Off until every RAZORPAY_* setting is present.

Card and UPI details are entered only on Razorpay's own page. A plan starts when Razorpay
reports a successful charge through the signed webhook, never because a browser said so, and
it ends by itself when the paid period runs out.
"""

import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from importlib.resources import files
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.rows import dict_row

from ai_sre_agent.database import workspace_scope
from ai_sre_agent.domain import StrictModel
from ai_sre_agent.store import Store

logger = logging.getLogger("ai_sre_agent.billing")
router = APIRouter()

API = "https://api.razorpay.com/v1"
WEBHOOK_PATH = "/webhooks/razorpay"
OFFER_PATH = "/plans"
CATALOG = json.loads(files("ai_sre_agent").joinpath("plans.json").read_text(encoding="utf-8"))
PLANS = CATALOG["plans"]
# A renewal that is a little late must not interrupt a paying workspace.
GRACE = "3 days"
CHECKOUT_MINUTES = 30
# Razorpay keeps charging these unless they are cancelled.
LIVE = ("authenticated", "active", "pending", "halted", "paused")


def enabled(settings) -> bool:
    return bool(
        settings.razorpay_key_id
        and settings.razorpay_key_secret
        and settings.razorpay_webhook_secret
        and settings.razorpay_plan_pro
        and settings.razorpay_plan_team
    )


def base_limits(base_plan, settings):
    if base_plan == "free":
        return PLANS["free"]["limits"]
    return {
        "runs_per_month": None,
        "runs_per_day": settings.workspace_runs_per_day,
        "alerts_per_hour": settings.workspace_alerts_per_hour,
        "incidents": settings.workspace_max_incidents,
        "retention_days": settings.workspace_retention_days,
        "model_requests_per_day": settings.llm_daily_call_cap,
    }


def plan_view(conn, settings, workspace):
    """The workspace's plan and limits. Paying never lowers a limit; None means no limit."""
    with conn.cursor(row_factory=dict_row) as cur:
        base = cur.execute("SELECT base_plan FROM workspaces WHERE id=%s", (workspace,)).fetchone()
        rows = cur.execute(
            "SELECT id,plan,status,paid_until,paid_until + %s::interval > now() AS paid "
            "FROM subscriptions WHERE workspace_id=%s ORDER BY created_at DESC",
            (GRACE, workspace),
        ).fetchall()
    base_plan = base["base_plan"] if base else "free"
    limits = dict(base_limits(base_plan, settings))
    paid = [row for row in rows if row["paid"]]
    current = max(paid, key=lambda row: PLANS[row["plan"]]["price"], default=None)
    if current:
        for name, value in PLANS[current["plan"]]["limits"].items():
            limits[name] = None if limits[name] is None else max(limits[name], value)
    live = next((row for row in rows if row["status"] in LIVE), None)
    shown = current or live
    return {
        "plan": current["plan"] if current else base_plan,
        "limits": limits,
        "subscription": shown
        and {
            "plan": shown["plan"],
            "status": shown["status"],
            "paid_until": shown["paid_until"],
            "renews": shown["status"] in LIVE,
        },
        "live_subscription": live and live["id"],
    }


def provider(settings, method, path, body=None):
    try:
        reply = httpx.request(
            method,
            API + path,
            json=body,
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret.get_secret_value()),
            timeout=15,
        )
    except httpx.HTTPError as exc:
        logger.warning("billing_unreachable error_type=%s", type(exc).__name__)
        raise HTTPException(502, "Razorpay could not be reached; try again") from None
    if reply.status_code >= 400:
        logger.warning("billing_refused path=%s status=%s", path, reply.status_code)
        raise HTTPException(502, "Razorpay refused the request; no change was made")
    try:
        return reply.json()
    except ValueError:
        raise HTTPException(502, "Razorpay sent an unreadable reply; try again") from None


def plan_id(settings, plan):
    return settings.razorpay_plan_pro if plan == "pro" else settings.razorpay_plan_team


def check_price(settings, plan):
    """The amount Razorpay will charge must be the amount the site shows."""
    remote = provider(settings, "GET", f"/plans/{plan_id(settings, plan)}")
    item = remote.get("item") or {}
    if (item.get("amount"), item.get("currency"), remote.get("period"), remote.get("interval")) != (
        PLANS[plan]["price"] * 100,
        CATALOG["currency"],
        "monthly",
        1,
    ):
        logger.error("billing_price_mismatch plan=%s", plan)
        raise HTTPException(503, "Checkout is paused: the plan price needs attention")


def billing_member(request: Request) -> int:
    from ai_sre_agent.workspaces import member_workspace

    workspace = member_workspace(request)
    if not enabled(request.app.state.settings):
        raise HTTPException(503, "Paid plans are not available yet")
    return workspace


@router.get(OFFER_PATH)
def offer(request: Request):
    """What a visitor can do right now, so the site never offers more than the API accepts."""
    settings = request.app.state.settings
    return {"open_signup": settings.open_signup, "paid_plans": enabled(settings)}


class Checkout(StrictModel):
    plan: Literal["pro", "team"]


@router.post("/workspace/billing/checkout", status_code=201)
def checkout(body: Checkout, request: Request):
    workspace = billing_member(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    with pool.connection() as conn:
        view = plan_view(conn, settings, workspace)
        waiting = conn.execute(
            "SELECT id,plan,checkout_url FROM subscriptions WHERE status='created' "
            "AND created_at > now() - make_interval(mins => %s) ORDER BY created_at DESC",
            (CHECKOUT_MINUTES - 5,),
        ).fetchall()
    if view["live_subscription"]:
        raise HTTPException(409, "Cancel the current plan first; it stays active until it ends")
    for subscription, plan, url in waiting:
        if plan == body.plan:
            return {"checkout_url": url}
        # Two open payment pages could otherwise both be paid.
        provider(
            settings,
            "POST",
            f"/subscriptions/{subscription}/cancel",
            {"cancel_at_cycle_end": False},
        )
        record(pool, subscription, "cancelled", None, datetime.now(timezone.utc))
    check_price(settings, body.plan)
    created = provider(
        settings,
        "POST",
        "/subscriptions",
        {
            "plan_id": plan_id(settings, body.plan),
            "total_count": 60,
            "quantity": 1,
            "customer_notify": True,
            "expire_by": int(time.time()) + CHECKOUT_MINUTES * 60,
        },
    )
    subscription, url = created.get("id"), created.get("short_url")
    if not isinstance(subscription, str) or not str(url).startswith("https://"):
        raise HTTPException(502, "Razorpay sent an unreadable reply; try again")
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO subscriptions(id,plan,checkout_url) VALUES (%s,%s,%s)",
            (subscription, body.plan, url),
        )
        Store.event(
            cur, None, "billing.checkout", {"actor": request.state.member, "plan": body.plan}
        )
    return {"checkout_url": url}


def stop_renewal(pool, settings, workspace, *, now=False):
    """Stop future charges. Returns False when nothing would have renewed."""
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id,status FROM subscriptions WHERE workspace_id=%s AND "
            "(status=ANY(%s) OR (%s AND status='created'))",
            (workspace, list(LIVE), now),
        ).fetchall()
    for subscription, status in rows:
        # Only a running billing cycle can be cancelled at its end.
        at_end = status == "active" and not now
        provider(
            settings,
            "POST",
            f"/subscriptions/{subscription}/cancel",
            {"cancel_at_cycle_end": at_end},
        )
        record(
            pool,
            subscription,
            "cancelling" if at_end else "cancelled",
            None,
            datetime.now(timezone.utc),
        )
    return bool(rows)


@router.post("/workspace/billing/cancel")
def cancel(request: Request):
    workspace = billing_member(request)
    pool = request.app.state.pool
    if not stop_renewal(pool, request.app.state.settings, workspace):
        raise HTTPException(409, "There is no plan to cancel")
    with pool.connection() as conn, conn.cursor() as cur:
        Store.event(cur, None, "billing.cancelled", {"actor": request.state.member})
    return {"renews": False}


def record(pool, subscription, status, paid_until, event_at):
    with pool.connection() as conn:
        return conn.execute(
            "SELECT apply_subscription_event(%s,%s,%s,%s)",
            (subscription, status, paid_until, event_at),
        ).fetchone()[0]


def signed(settings, body: bytes, signature: str) -> bool:
    expected = hmac.new(
        settings.razorpay_webhook_secret.get_secret_value().encode(), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


async def raw_body(request: Request) -> bytes:
    return await request.body()


@router.post(WEBHOOK_PATH)
def razorpay_webhook(request: Request, body: bytes = Depends(raw_body)):
    """Called by Razorpay. The signature covers the exact bytes that were sent."""
    settings, pool = request.app.state.settings, request.app.state.pool
    if not enabled(settings):
        raise HTTPException(404, "Not Found")
    if not signed(settings, body, request.headers.get("x-razorpay-signature", "")):
        raise HTTPException(401, "Invalid signature")
    try:
        event = json.loads(body)
        kind = str(event["event"])
        if not kind.startswith("subscription."):
            return {"status": "ignored"}
        entity = event["payload"]["subscription"]["entity"]
        event_at = datetime.fromtimestamp(int(event["created_at"]), timezone.utc)
        subscription, status = str(entity["id"]), str(entity["status"])
        # Only a successful charge pays for time; other events can name an unpaid cycle.
        paid_until = (
            datetime.fromtimestamp(int(entity["current_end"]), timezone.utc)
            if kind == "subscription.charged"
            else None
        )
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise HTTPException(422, "Unexpected event") from None
    workspace = record(pool, subscription, status, paid_until, event_at)
    if workspace is None:
        return {"status": "ignored"}
    with workspace_scope(workspace), pool.connection() as conn, conn.cursor() as cur:
        Store.event(cur, None, "billing." + kind.removeprefix("subscription."), {"status": status})
    return {"status": "recorded"}
