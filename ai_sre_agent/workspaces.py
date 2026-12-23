"""Private workspaces for developers, next to the read-only public demo.

A developer's monitoring sends alerts, with recent logs and metric values attached, to
/v1/alerts or /v1/incidents using the workspace's ingest key. The agent investigates them
right after the reply, using only that evidence and the developer's own Groq key, and the
console shows the report. Nothing here logs in to the developer's systems.

Who acts for which workspace is decided once, in access(); PostgreSQL row-level security
then keeps every query inside that workspace.
"""

import logging
import re
import time
from datetime import datetime
from typing import Annotated, Literal

import httpx
import psycopg
from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Request
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, SecretStr

from ai_sre_agent.billing import OFFER_PATH, WEBHOOK_PATH, enabled, plan_view, stop_renewal
from ai_sre_agent.database import Scope, current_workspace, workspace_scope
from ai_sre_agent.domain import AlertWebhook, StrictModel
from ai_sre_agent.incidents import SCOPE_PATTERN
from ai_sre_agent.public_demo import readable
from ai_sre_agent.safety import redact
from ai_sre_agent.secrets_box import (
    hash_password,
    new_ingest_key,
    seal,
    token_hash,
    unseal,
    verify_password,
)
from ai_sre_agent.spend import spend_view
from ai_sre_agent.store import QueueFull, Store

logger = logging.getLogger("ai_sre_agent.workspaces")
router = APIRouter()

DEMO_WORKSPACE = 1
GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
GROQ_KEY = re.compile(r"gsk_[A-Za-z0-9]{20,100}")
INGEST_PATHS = {"/v1/alerts", "/v1/incidents"}
AUTH_PATHS = {"/auth/login", "/auth/invite", "/auth/signup"}
# Vercel stops a function after 300 seconds; leave room for the reply and cleanup.
DRAIN_SECONDS = 270

UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
ID = r"[1-9][0-9]{0,17}"
MEMBER_ROUTES = {
    "GET": re.compile(
        "|".join(
            [
                r"/workspace",
                rf"/incidents/{ID}/timeline",
                rf"/investigations/{UUID}/(?:evidence|decisions)",
            ]
        )
    ),
    "POST": re.compile(
        "|".join(
            [
                r"/workspace/(?:ingest-key|test-alert|drain|password|delete)",
                r"/workspace/billing/(?:checkout|cancel)",
                rf"/workspace/incidents/{ID}/investigate",
                rf"/investigations/{UUID}/(?:cancel|decision)",
            ]
        )
    ),
    "PUT": re.compile(r"/workspace/groq-key"),
    "DELETE": re.compile(r"/workspace/groq-key"),
    "PATCH": re.compile(rf"/incidents/{ID}/status"),
}


def member_may(method: str, path: str) -> bool:
    """Members read what the public demo shows, for their own workspace, and manage it."""
    if readable(method, path):
        return True
    pattern = MEMBER_ROUTES.get(method)
    return bool(pattern and pattern.fullmatch(path))


def access(request: Request):
    """Decide who the request acts for. Returns (kind, scope); raises HTTPException.

    kinds: "ingest" (workspace ingest key), "member" (signed-in developer, through the
    console), "auth" (sign-in and sign-up, through the console), "public" (demo) and "provider"
    (the payment webhook, whose signature its route checks).
    """
    from ai_sre_agent.safety import authorize

    method, path = request.method, request.url.path
    pool = request.app.state.pool
    if path in INGEST_PATHS and method == "POST":
        supplied = request.headers.get("authorization", "")
        if not supplied.startswith("Bearer sre_"):
            raise HTTPException(401, "Use the workspace ingest key as a Bearer token")
        with pool.connection() as conn:
            workspace = conn.execute(
                "SELECT workspace_for_key(%s)", (token_hash(supplied[7:]),)
            ).fetchone()[0]
        if workspace is None:
            raise HTTPException(401, "Unknown or replaced ingest key")
        return "ingest", Scope(workspace)
    header = request.headers.get("x-workspace-id")
    if header is not None:
        authorize(request)  # Only the console holds the API token.
        member = request.headers.get("x-member", "")
        if not re.fullmatch(ID, header) or int(header) == DEMO_WORKSPACE:
            raise HTTPException(403, "Not a member workspace")
        with pool.connection() as conn:
            row = conn.execute("SELECT member_session(%s,%s)", (int(header), member))
            version = row.fetchone()[0]
        # A console that predates session versions sends none; those sessions are version 1.
        if version is None or str(version) != request.headers.get("x-member-session", "1"):
            raise HTTPException(401, "Session ended")
        if not member_may(method, path):
            raise HTTPException(403, "Not available to workspace members")
        request.state.member = member
        return "member", Scope(int(header))
    if path in AUTH_PATHS and method == "POST":
        authorize(request)
        return "auth", None
    if path == WEBHOOK_PATH and method == "POST":
        return "provider", None
    if not readable(method, path) and (method, path) != ("GET", OFFER_PATH):
        raise HTTPException(403, "Read-only public demo")
    if path != "/health":
        authorize(request)
    return "public", Scope(DEMO_WORKSPACE, read_only=True)


def require_workspace() -> int:
    workspace = current_workspace()
    if workspace is None or workspace == DEMO_WORKSPACE:
        raise HTTPException(403, "Workspace access required")
    return workspace


def workspace_settings(pool, settings):
    """Settings for this workspace's jobs: its own Groq key, otherwise the rules baseline."""
    workspace = require_workspace()
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT groq_key_cipher,groq_model FROM workspaces WHERE id=%s", (workspace,)
        ).fetchone()
        limits = plan_view(conn, settings, workspace)["limits"]
    key = None
    if row and row[0]:
        try:
            key = unseal(settings.data_key, workspace, row[0])
        except ValueError:
            logger.warning("workspace_key_unreadable workspace=%s", workspace)
    update = {
        "execution_mode": "provided",
        "notification_mode": "disabled",
        "decision_provider": "disabled",
        "openai_api_key": None,
        "inference_api_key": None,
        "llm_daily_call_cap": limits["model_requests_per_day"],
        "workspace_runs_per_month": limits["runs_per_month"],
        "workspace_runs_per_day": limits["runs_per_day"],
        "workspace_alerts_per_hour": limits["alerts_per_hour"],
        "workspace_max_incidents": limits["incidents"],
        "workspace_retention_days": limits["retention_days"],
    }
    if key:
        update |= {
            "llm_provider": "groq",
            "groq_api_key": SecretStr(key),
            "openai_model": row[1] or GROQ_MODEL,
            "llm_agent_loop": True,
        }
    else:
        update |= {"llm_provider": "deterministic", "groq_api_key": None, "llm_agent_loop": False}
    return settings.model_copy(update=update)


def drain(pool, settings, workspace_id, *, seconds=DRAIN_SECONDS, clock=time.monotonic):
    """Run this workspace's queued investigations; called after the reply is sent."""
    from ai_sre_agent.worker import run_once

    done = 0
    try:
        with workspace_scope(workspace_id):
            scoped = workspace_settings(pool, settings)
            store = Store(pool)
            last_start = clock() + seconds - (scoped.investigation_seconds + 30)
            while clock() <= last_start and run_once(store, scoped):
                done += 1
    except (psycopg.Error, HTTPException) as exc:
        logger.warning("workspace_drain_failed error_type=%s", type(exc).__name__)
    logger.info("workspace_drain processed=%s", done)
    return done


def check_limits(pool, settings, alerts=1):
    """The plan's alert and storage limits, from workspace_settings(). Old incidents are
    removed first. Investigation limits are enforced when a run is queued (store.py)."""
    with pool.connection() as conn:
        conn.execute(
            "DELETE FROM incidents WHERE detected_at < now() - make_interval(days => %s)",
            (settings.workspace_retention_days,),
        )
        recent, stored = conn.execute(
            "SELECT count(*) FILTER (WHERE detected_at > now() - interval '1 hour'),count(*) "
            "FROM incidents"
        ).fetchone()
    if recent + alerts > settings.workspace_alerts_per_hour:
        raise HTTPException(429, f"Limit: {settings.workspace_alerts_per_hour} alerts an hour")
    if stored + alerts > settings.workspace_max_incidents:
        raise HTTPException(429, f"Limit: {settings.workspace_max_incidents} stored incidents")


class SentEvidence(StrictModel):
    kind: Literal["logs", "metrics", "traces", "changes", "infrastructure"]
    content: str = Field(min_length=1, max_length=65536)
    source: str = Field(default="sent with alert", min_length=1, max_length=200)
    observed_at: datetime | None = None


class WorkspaceAlerts(AlertWebhook):
    """An Alertmanager webhook, optionally with evidence for every alert in it."""

    evidence: list[SentEvidence] = Field(default_factory=list, max_length=20)


class SimpleIncident(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    service: str = Field(pattern=SCOPE_PATTERN)
    environment: str = Field(default="production", pattern=SCOPE_PATTERN)
    severity: Literal["SEV1", "SEV2", "SEV3"] = "SEV2"
    symptom: str = Field(min_length=1, max_length=10000)
    path: str = Field(default="/", max_length=2048)
    evidence: list[SentEvidence] = Field(default_factory=list, max_length=20)


def annotation_evidence(alert):
    """Alert rules can template values in, e.g. evidence_metrics: "5xx ratio {{ $value }}"."""
    return [
        SentEvidence(kind=kind, content=alert.annotations[key][:65536], source="alert annotation")
        for kind in ("logs", "metrics", "traces", "changes", "infrastructure")
        if (key := "evidence_" + kind) in alert.annotations and alert.annotations[key].strip()
    ]


def ingest_workspace(request: Request) -> int:
    workspace = require_workspace()
    if getattr(request.state, "member", None):
        raise HTTPException(403, "Send alerts with the workspace ingest key")
    return workspace


@router.post("/v1/alerts", status_code=202)
def receive_alerts(payload: WorkspaceAlerts, request: Request, tasks: BackgroundTasks):
    workspace = ingest_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    scoped = workspace_settings(pool, settings)
    firing = sum(alert.status == "firing" for alert in payload.alerts)
    if firing:
        check_limits(pool, scoped, firing)
    try:
        events = Store(pool).ingest_alerts(
            payload.alerts,
            scoped,
            lambda alert: annotation_evidence(alert) + payload.evidence,
        )
    except QueueFull as exc:
        raise HTTPException(429, str(exc)) from None
    if any(event.get("investigation_id") for event in events):
        tasks.add_task(drain, pool, settings, workspace)
    return {"events": events}


def open_incident(pool, scoped, body: SimpleIncident, source):
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        incident = cur.execute(
            "INSERT INTO incidents (title,path,symptom,severity,service,environment) "
            "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
            (
                redact(body.title),
                body.path,
                redact(body.symptom),
                body.severity,
                body.service,
                body.environment,
            ),
        ).fetchone()["id"]
        Store.event(cur, incident, "incident.received", {"source": source})
        Store.add_evidence(cur, incident, body.evidence)
        try:
            run = Store(pool)._enqueue(cur, incident, scoped)
        except QueueFull as exc:
            raise HTTPException(429, str(exc)) from None
    return {"incident_id": incident, "investigation_id": run["id"]}


@router.post("/v1/incidents", status_code=202)
def receive_incident(body: SimpleIncident, request: Request, tasks: BackgroundTasks):
    workspace = ingest_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    scoped = workspace_settings(pool, settings)
    check_limits(pool, scoped)
    result = open_incident(pool, scoped, body, "api")
    tasks.add_task(drain, pool, settings, workspace)
    return result


def member_workspace(request: Request) -> int:
    workspace = require_workspace()
    if not getattr(request.state, "member", None):
        raise HTTPException(403, "Sign in to the console")
    return workspace


@router.get("/workspace")
def workspace_view(request: Request):
    workspace = member_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT id,name,ingest_key_prefix,groq_key_cipher IS NOT NULL AS has_groq_key,"
            "groq_model,created_at FROM workspaces WHERE id=%s",
            (workspace,),
        ).fetchone()
        usage = cur.execute(
            "SELECT (SELECT count(*) FROM incidents "
            "WHERE detected_at > now() - interval '1 hour') AS alerts_last_hour,"
            "(SELECT count(*) FROM investigations "
            "WHERE created_at > now() - interval '1 day') AS runs_last_day,"
            "coalesce((SELECT runs FROM workspace_usage "
            "WHERE month=date_trunc('month', now() AT TIME ZONE 'UTC')::date), 0) "
            "AS runs_this_month,"
            "(SELECT count(*) FROM incidents) AS incidents"
        ).fetchone()
        model = spend_view(cur.connection, settings)
        plan = plan_view(conn, settings, workspace)
    host = request.headers.get("host", "localhost")
    local = host.split(":")[0] in {"localhost", "127.0.0.1"}
    base = ("http://" if local else "https://") + host
    return {
        **row,
        "member": request.state.member,
        "endpoints": {"alerts": base + "/v1/alerts", "incidents": base + "/v1/incidents"},
        "usage": {**usage, "model_requests_today": model["today_calls"]},
        "plan": plan["plan"],
        "subscription": plan["subscription"],
        "billing": {
            "available": enabled(settings),
            "test_mode": bool(settings.razorpay_key_id)
            and settings.razorpay_key_id.startswith("rzp_test_"),
        },
        "limits": {
            **plan["limits"],
            "request_bytes": 262144,
            "evidence_item_chars": 65536,
        },
    }


@router.post("/workspace/ingest-key", status_code=201)
def rotate_ingest_key(request: Request):
    """A new key replaces the old one at once. It is shown only in this reply."""
    workspace = member_workspace(request)
    key, digest, prefix = new_ingest_key()
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE workspaces SET ingest_key_hash=%s,ingest_key_prefix=%s WHERE id=%s",
            (digest, prefix, workspace),
        )
        Store.event(cur, None, "workspace.ingest_key", {"actor": request.state.member})
    return {"key": key, "prefix": prefix}


class GroqKey(BaseModel):
    key: SecretStr


def groq_key_works(key: str) -> bool:
    try:
        reply = httpx.get(GROQ_MODELS_URL, headers={"Authorization": "Bearer " + key}, timeout=10)
    except httpx.HTTPError:
        raise HTTPException(502, "Groq could not be reached; try again") from None
    return reply.status_code == 200


@router.put("/workspace/groq-key")
def save_groq_key(body: GroqKey, request: Request):
    """The key is checked with Groq, then kept sealed; it is never shown again."""
    workspace = member_workspace(request)
    key = body.key.get_secret_value().strip()
    if not GROQ_KEY.fullmatch(key):
        raise HTTPException(422, "That does not look like a Groq key (gsk_...)")
    if not groq_key_works(key):
        raise HTTPException(422, "Groq did not accept this key")
    sealed = seal(request.app.state.settings.data_key, workspace, key)
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE workspaces SET groq_key_cipher=%s WHERE id=%s", (sealed, workspace))
        Store.event(cur, None, "workspace.model_key", {"actor": request.state.member})
    return {"has_groq_key": True}


@router.delete("/workspace/groq-key")
def remove_groq_key(request: Request):
    workspace = member_workspace(request)
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE workspaces SET groq_key_cipher=NULL WHERE id=%s", (workspace,))
        Store.event(cur, None, "workspace.model_key_removed", {"actor": request.state.member})
    return {"has_groq_key": False}


SAMPLE = SimpleIncident(
    title="Checkout API returning 503s (sample alert)",
    service="checkout-api",
    environment="production",
    severity="SEV2",
    symptom="5xx ratio above 5% for 10 minutes on POST /checkout. Sent from the setup page.",
    path="/checkout",
    evidence=[
        SentEvidence(
            kind="metrics",
            source="sample prometheus",
            content=(
                "http 5xx ratio (POST /checkout): 0.2% -> 7.9% since 14:02 UTC\n"
                "p95 latency: 180ms -> 30.1s\n"
                "db connections in use: 20 of 20 (pool max) since 14:01 UTC\n"
                "postgres server cpu: 22%, postgres active sessions: 21"
            ),
        ),
        SentEvidence(
            kind="logs",
            source="sample application logs",
            content=(
                "14:02:11 ERROR checkout.db PoolAcquisitionTimeout: QueuePool limit of size 20 "
                "overflow 0 reached, connection timed out after 30s\n"
                "14:02:12 ERROR checkout.api POST /checkout 503 after 30004ms\n"
                "14:02:15 WARN checkout.reports long-running export holding 12 connections"
            ),
        ),
        SentEvidence(
            kind="changes",
            source="sample deploy log",
            content="13:58 UTC deploy checkout-api v2.41: nightly export moved into the API pod",
        ),
    ],
)


@router.post("/workspace/test-alert", status_code=202)
def test_alert(request: Request, tasks: BackgroundTasks):
    """A ready-made incident, so a new member sees a full investigation without any setup."""
    workspace = member_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    scoped = workspace_settings(pool, settings)
    check_limits(pool, scoped)
    result = open_incident(pool, scoped, SAMPLE, "setup page")
    tasks.add_task(drain, pool, settings, workspace)
    return result


@router.post("/workspace/incidents/{incident_id}/investigate", status_code=202)
def investigate_again(
    incident_id: Annotated[int, Path(gt=0)], request: Request, tasks: BackgroundTasks
):
    workspace = member_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    scoped = workspace_settings(pool, settings)
    check_limits(pool, scoped, alerts=0)
    try:
        row = Store(pool).enqueue(incident_id, scoped)
    except KeyError:
        raise HTTPException(404, "Incident not found") from None
    except QueueFull as exc:
        raise HTTPException(429, str(exc)) from None
    tasks.add_task(drain, pool, settings, workspace)
    return {"id": row["id"], "status": row["status"]}


@router.post("/workspace/drain", status_code=202)
def resume(request: Request, tasks: BackgroundTasks):
    """Restart queued or stalled runs, e.g. after the host stopped a function early."""
    workspace = member_workspace(request)
    pool = request.app.state.pool
    with pool.connection() as conn:
        waiting = conn.execute(
            "SELECT count(*) FROM investigations WHERE mode='provided' AND "
            "((status='queued' AND next_attempt<=now()) OR "
            "(status='running' AND lease_until<now()))"
        ).fetchone()[0]
    if waiting:
        tasks.add_task(drain, pool, request.app.state.settings, workspace)
    return {"waiting": waiting}


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


WRONG_LOGIN = "Wrong username or password, or too many attempts. After ten, wait 15 minutes."


def signed_in(pool, workspace, username):
    with workspace_scope(workspace):
        with pool.connection() as conn:
            name = conn.execute("SELECT name FROM workspaces WHERE id=%s", (workspace,)).fetchone()
            version = conn.execute(
                "SELECT member_session(%s,%s)", (workspace, username)
            ).fetchone()[0]
    return {
        "workspace_id": workspace,
        "workspace_name": name[0],
        "username": username,
        "session_version": version,
    }


def check_password(pool, username, password, refusal=401):
    """The member's workspace id. Every refusal looks the same, so replies reveal neither
    which usernames exist nor whether a guess made during a lock was right."""
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT workspace_id,password_hash,locked FROM member_credentials(%s)", (username,)
        ).fetchone()
    valid = verify_password(password, row[1] if row else None)
    if row and not row[2]:
        with pool.connection() as conn:
            conn.execute("SELECT record_login(%s,%s)", (username, valid))
    if not valid or row[2]:
        raise HTTPException(refusal, WRONG_LOGIN)
    return row[0]


@router.post("/auth/login")
def login(body: Login, request: Request):
    pool = request.app.state.pool
    username = body.username.strip().lower()
    return signed_in(pool, check_password(pool, username, body.password), username)


class Account(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,31}$")
    password: str = Field(min_length=10, max_length=200)
    workspace_name: str = Field(min_length=1, max_length=60)

    @property
    def shown_name(self):
        return self.workspace_name.strip() or "My workspace"


class InvitedAccount(Account):
    token: str = Field(min_length=20, max_length=100)


@router.post("/auth/invite", status_code=201)
def accept_invite(body: InvitedAccount, request: Request):
    pool = request.app.state.pool
    try:
        with pool.connection() as conn:
            workspace = conn.execute(
                "SELECT redeem_invite(%s,%s,%s,%s)",
                (
                    token_hash(body.token),
                    body.username,
                    hash_password(body.password),
                    body.shown_name,
                ),
            ).fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That username is taken") from None
    if workspace is None:
        raise HTTPException(410, "This invite link was used already or has expired")
    return signed_in(pool, workspace, body.username)


@router.post("/auth/signup", status_code=201)
def sign_up(body: Account, request: Request):
    """A Free workspace for anyone, when OPEN_SIGNUP is on."""
    pool, settings = request.app.state.pool, request.app.state.settings
    if not settings.open_signup:
        raise HTTPException(403, "Accounts are by invite only")
    try:
        with pool.connection() as conn:
            workspace = conn.execute(
                "SELECT open_signup(%s,%s,%s,%s)",
                (
                    body.username,
                    hash_password(body.password),
                    body.shown_name,
                    settings.signups_per_day,
                ),
            ).fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That username is taken") from None
    if workspace is None:
        raise HTTPException(429, "Today's sign-ups are full; try again tomorrow")
    return signed_in(pool, workspace, body.username)


class PasswordChange(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=10, max_length=200)


@router.post("/workspace/password")
def change_password(body: PasswordChange, request: Request):
    """Ends every other session of this member; the reply carries the new session version."""
    workspace = member_workspace(request)
    pool, member = request.app.state.pool, request.state.member
    check_password(pool, member, body.current, refusal=422)
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT change_password(%s,%s,%s)", (workspace, member, hash_password(body.new))
        )
        Store.event(cur, None, "workspace.password", {"actor": member})
    return signed_in(pool, workspace, member)


class Confirmation(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/workspace/delete")
def delete_workspace(body: Confirmation, request: Request):
    """Stops any subscription, then erases the workspace, its members and all its data."""
    workspace = member_workspace(request)
    pool, settings = request.app.state.pool, request.app.state.settings
    check_password(pool, request.state.member, body.password, refusal=422)
    if enabled(settings):
        # Raises when Razorpay cannot confirm: never erase an account that is still charged.
        stop_renewal(pool, settings, workspace, now=True)
    with pool.connection() as conn:
        conn.execute("SELECT delete_workspace(%s)", (workspace,))
    logger.info("workspace_deleted")
    return {"deleted": True}
