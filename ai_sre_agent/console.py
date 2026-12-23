"""Authenticated console contracts. Deployment secrets are never browser configuration."""

import time
from datetime import date
from importlib.resources import files
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_sre_agent.connectors import ConnectorError, Connectors
from ai_sre_agent.domain import Report, utcnow
from ai_sre_agent.incidents import SCOPE_PATTERN
from ai_sre_agent.providers import CompatibleProvider, OpenAIProvider, deterministic_analysis
from ai_sre_agent.safety import Budget, BudgetExceeded, authorize, redact
from ai_sre_agent.store import FIX_DECISION, QueueFull, Store


def console_operator(request: Request):
    return authorize(request)


router = APIRouter(dependencies=[Depends(console_operator)])


@router.get("/console/benchmarks")
def benchmark_results(request: Request):
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT id,body,created_at FROM benchmark_summaries ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    return {"items": [{"id": r["id"], "created_at": r["created_at"], **r["body"]} for r in rows]}


@router.get("/console/comparison")
def analyst_comparison(request: Request):
    from ai_sre_agent.comparison import compare
    from ai_sre_agent.spend import spend_view

    settings = request.app.state.settings
    with request.app.state.pool.connection() as conn:
        return {**compare(conn, settings), "spend": spend_view(conn, settings)}


@router.get("/console/dependencies")
def observed_dependencies(request: Request, service: str = "", environment: str = ""):
    from ai_sre_agent.accounts import scope_conditions
    from ai_sre_agent.dependencies import dependency_graph
    from ai_sre_agent.domain import Evidence

    clauses, params = scope_conditions(request, "i.")
    clauses += ["(%s='' OR i.service=%s)", "(%s='' OR i.environment=%s)"]
    params += [service, service, environment, environment]
    with request.app.state.pool.connection() as conn:
        rows = conn.execute(
            "SELECT r.body FROM reports r JOIN investigations v ON v.id=r.investigation_id "
            "JOIN incidents i ON i.id=v.incident_id WHERE "
            + " AND ".join(clauses)
            + " ORDER BY r.created_at DESC LIMIT 100",
            params,
        ).fetchall()
    evidence = [
        Evidence.model_validate(e)
        for row in rows
        for e in row[0]["evidence"]
        if e.get("kind") == "traces"
    ]
    return {**dependency_graph(evidence), "reports_sampled": len(rows)}


class AIConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["deterministic", "openai", "ollama", "vllm", "custom_endpoint"]
    model: str = Field(default="gpt-6.1-sol", min_length=1, max_length=150, pattern=r"^[\w./:-]+$")
    confirm_external: bool = False


def effective_settings(pool, settings):
    with pool.connection() as conn:
        row = conn.execute("SELECT body FROM console_settings WHERE name='ai'").fetchone()
    if not row:
        return settings
    config = AIConfiguration.model_validate(row[0])
    return settings.model_copy(
        update={"llm_provider": config.provider, "openai_model": config.model}
    )


def ai_view(settings):
    return {
        "provider": settings.llm_provider,
        "model": settings.openai_model,
        "credential_configured": bool(settings.openai_api_key),
        "decision_provider": settings.decision_provider,
        "runtime": "built-in"
        if settings.llm_provider == "deterministic"
        else settings.llm_provider,
        "health": "healthy" if settings.llm_provider == "deterministic" else "unknown",
        "supported": ["deterministic", "openai", "ollama", "vllm", "custom_endpoint"],
        "unavailable": [],
        "inference_configured": bool(settings.inference_url),
        "secret_storage": "Deployment OPENAI_API_KEY; never returned or modified through the console",
        "external_fallback": False,
    }


@router.get("/settings/ai")
def get_ai(request: Request):
    result = ai_view(effective_settings(request.app.state.pool, request.app.state.settings))
    with request.app.state.pool.connection() as conn:
        row = conn.execute(
            "SELECT body FROM console_settings WHERE name='ai-diagnostics'"
        ).fetchone()
    result["last_diagnostics"] = row[0] if row else None
    return result


def diagnose(settings, config, pool=None):
    if config.provider == "openai" and not config.confirm_external:
        raise HTTPException(422, "Confirm external inference before sending a synthetic sample")
    candidate = settings.model_copy(
        update={"llm_provider": config.provider, "openai_model": config.model}
    )
    checks = []
    started = time.monotonic()
    budget = Budget(min(60, settings.investigation_seconds), 0, settings.max_model_calls)
    try:
        incident = {"service": "demo-service", "environment": "local", "title": "Sample"}
        evidence = Connectors(candidate).fixture(incident, "database_pool")
        provider = (
            OpenAIProvider(candidate)
            if config.provider == "openai"
            else CompatibleProvider(candidate)
            if config.provider != "deterministic"
            else None
        )
        if provider and pool is not None:
            from ai_sre_agent.spend import SpendLedger

            provider.spend = SpendLedger(pool, candidate)

        def analyze(items):
            if provider:
                budget.consume("model")
                if pool is not None:
                    from ai_sre_agent.rate_limits import admit

                    admit(pool, candidate)
                provider.http.timeout = min(candidate.model_timeout_seconds, budget.remaining())
                response = provider.analyze(incident, items)[0]
                budget.remaining()
                return response
            return deterministic_analysis(items)

        analysis = analyze(evidence)
        Report(
            incident_id=1,
            investigation_id=str(uuid4()),
            mode="fixture",
            service="demo-service",
            environment="local",
            analysis=analysis,
            evidence=evidence,
            timeline=[],
            limitations=[],
            usage={},
            provider=config.provider,
        )
        checks.append({"name": "Structured report and evidence IDs", "status": "passed"})
        empty = analyze([])
        if empty.outcome != "insufficient_evidence" or empty.hypotheses:
            raise ValueError("Abstention failed")
        checks.append({"name": "Abstention without operational evidence", "status": "passed"})
    except (ConnectorError, BudgetExceeded, ValueError, TypeError, KeyError):
        checks.append(
            {
                "name": "Provider/schema/sample validation",
                "status": "failed",
                "detail": "Check deployment credential, model access, timeout and structured-output support.",
            }
        )
    checks.append(
        {
            "name": "Model tool calling",
            "status": "unavailable",
            "detail": "Not tested here. Only the OpenAI analyst with LLM_AGENT_LOOP=true lets the model choose read-only evidence tools.",
        }
    )
    return {
        "valid": not any(c["status"] == "failed" for c in checks),
        "checks": checks,
        "checked_at": utcnow(),
        "latency_ms": round((time.monotonic() - started) * 1000),
        "provider": config.provider,
        "model": config.model,
        "synthetic": True,
    }


@router.post("/settings/ai/diagnostics")
def diagnostics(body: AIConfiguration, request: Request):
    result = diagnose(request.app.state.settings, body, request.app.state.pool)
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        save_diagnostics(cur, result)
        Store.event(
            cur,
            None,
            "ai.diagnostics",
            {"actor": authorize(request), "valid": result["valid"], "provider": body.provider},
        )
    return result


def save_diagnostics(cur, result):
    cur.execute(
        "INSERT INTO console_settings(name,body) VALUES ('ai-diagnostics',%s) "
        "ON CONFLICT(workspace_id,name) DO UPDATE SET body=EXCLUDED.body,updated_at=now()",
        (Jsonb(jsonable_encoder(result)),),
    )


@router.put("/settings/ai")
def activate_ai(body: AIConfiguration, request: Request):
    result = diagnose(request.app.state.settings, body, request.app.state.pool)
    if not result["valid"]:
        raise HTTPException(422, "Diagnostics failed; configuration was not activated")
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        save_diagnostics(cur, result)
        cur.execute(
            "INSERT INTO console_settings(name,body) VALUES ('ai',%s) "
            "ON CONFLICT(workspace_id,name) DO UPDATE SET body=EXCLUDED.body,updated_at=now()",
            (Jsonb(body.model_dump()),),
        )
        Store.event(
            cur,
            None,
            "ai.activated",
            {"actor": authorize(request), "provider": body.provider, "model": body.model},
        )
    return {"status": "active", "diagnostics": result}


@router.get("/console/status")
def console_status(request: Request):
    settings = effective_settings(request.app.state.pool, request.app.state.settings)
    with request.app.state.pool.connection() as conn:
        worker = conn.execute("SELECT max(seen_at) FROM worker_heartbeats").fetchone()[0]
    stale_after = 180
    if settings.demo_runner == "scheduled":
        stale_after = 3 * settings.demo_replay_minutes * 60  # Cron jobs can start late.
    ai = ai_view(settings)
    if settings.public_demo:
        ai = {key: ai[key] for key in ("provider", "model", "health", "runtime")}
    return {
        "api": "healthy",
        "database": "healthy",
        "public_demo": settings.public_demo,
        "agent_loop": settings.llm_agent_loop and settings.llm_provider in {"openai", "groq"},
        "worker": "unknown"
        if worker is None
        else ("healthy" if (utcnow() - worker).total_seconds() < stale_after else "degraded"),
        "worker_last_seen": worker,
        "mode": settings.execution_mode,
        "ai": ai,
        "notifications": settings.notification_mode,
        "remediation": "local-demo only" if settings.remediation_enabled else "disabled",
        "retention_days": settings.retention_days,
        "budgets": {
            "seconds": settings.investigation_seconds,
            "tool_calls": settings.max_tool_calls,
            "model_calls": settings.max_model_calls,
        },
        "timezone": "UTC",
    }


@router.get("/console/overview")
def overview(request: Request):
    from ai_sre_agent.accounts import scope_conditions

    clauses, params = scope_conditions(request)
    scoped = (
        "WITH scoped AS (SELECT id,status FROM incidents WHERE "
        + (" AND ".join(clauses) or "true")
        + ") "
    )
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        counts = cur.execute(
            scoped
            + "SELECT (SELECT count(*) FROM scoped WHERE status!='resolved') AS open_incidents, "
            "count(*) FILTER (WHERE r.status IN ('queued','running')) AS active_runs, "
            "count(*) FILTER (WHERE r.status='failed') AS failed_runs, "
            "(SELECT count(*) FROM reports p JOIN scoped s ON s.id=p.incident_id) AS reports, "
            # Only an open incident's newest report still needs a person's decision.
            "(SELECT count(*) FROM (SELECT DISTINCT ON (s.id) "
            f"{FIX_DECISION} AS decision FROM scoped s JOIN investigations i ON i.incident_id=s.id "
            "JOIN reports r ON r.investigation_id=i.id WHERE s.status!='resolved' "
            "ORDER BY s.id,i.created_at DESC) newest WHERE decision='waiting') AS awaiting_decision "
            "FROM investigations r JOIN scoped s ON s.id=r.incident_id",
            params,
        ).fetchone()
        runs = cur.execute(
            scoped + "SELECT i.id,i.incident_id,i.status,i.mode,i.created_at,i.finished_at, "
            f"r.body->'analysis'->>'outcome' AS outcome,{FIX_DECISION} AS decision "
            "FROM investigations i "
            "JOIN scoped s ON s.id=i.incident_id "
            "LEFT JOIN reports r ON r.investigation_id=i.id ORDER BY i.created_at DESC LIMIT 10",
            params,
        ).fetchall()
    return {"counts": counts, "recent_runs": runs}


@router.get("/console/incidents")
def filtered_incidents(
    request: Request,
    q: str = "",
    severity: str = "",
    environment: str = "",
    state: str = "",
    from_date: date | None = None,
    to_date: date | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
):
    query = (
        "SELECT i.*,r.status AS latest_run_status,r.id AS latest_run_id FROM incidents i "
        "LEFT JOIN LATERAL (SELECT id,status FROM investigations WHERE incident_id=i.id "
        "ORDER BY created_at DESC LIMIT 1) r ON true "
        "WHERE (%s='' OR i.title ILIKE %s OR i.service ILIKE %s OR i.id::text=%s) "
        "AND (%s='' OR i.severity=%s) AND (%s='' OR i.environment=%s) "
        "AND (%s='' OR i.status=%s) "
        "AND (%s::date IS NULL OR i.detected_at >= (%s::date::timestamp AT TIME ZONE 'UTC')) "
        "AND (%s::date IS NULL OR i.detected_at < ((%s::date+1)::timestamp AT TIME ZONE 'UTC')) "
        "{scope} ORDER BY i.id DESC LIMIT %s OFFSET %s"
    )
    from ai_sre_agent.accounts import scope_conditions

    clauses, scope_params = scope_conditions(request, "i.")
    query = query.format(scope=" AND " + " AND ".join(clauses) if clauses else "")
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            query,
            (
                q,
                "%" + q + "%",
                "%" + q + "%",
                q,
                severity,
                severity,
                environment,
                environment,
                state,
                state,
                from_date,
                from_date,
                to_date,
                to_date,
                *scope_params,
                limit,
                offset,
            ),
        ).fetchall()
    return {"items": rows, "limit": limit, "offset": offset}


@router.get("/console/audit")
def audit(
    request: Request,
    incident_id: int | None = None,
    investigation_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
):
    from ai_sre_agent.accounts import scope_conditions

    clauses, params = scope_conditions(request, "i.")
    scope = " AND " + " AND ".join(clauses) if clauses else ""
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT t.* FROM timeline_events t LEFT JOIN incidents i ON i.id=t.incident_id "
            "WHERE (%s::bigint IS NULL OR t.incident_id=%s) "
            "AND (%s::uuid IS NULL OR t.investigation_id=%s)"
            + scope
            + " ORDER BY t.id DESC LIMIT %s OFFSET %s",
            (incident_id, incident_id, investigation_id, investigation_id, *params, limit, offset),
        ).fetchall()
    return {"items": redact(rows), "integrity": "not_verified", "limit": limit, "offset": offset}


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    disposition: Literal["accepted", "rejected", "needs_evidence"]
    note: str = Field(min_length=1, max_length=3000)


@router.get("/investigations/{run_id}/reviews")
def reviews(run_id: UUID, request: Request):
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT * FROM investigation_reviews WHERE investigation_id=%s "
            "ORDER BY created_at DESC LIMIT 100",
            (run_id,),
        ).fetchall()
    return {"items": rows}


@router.post("/investigations/{run_id}/review", status_code=201)
def review(run_id: UUID, body: Review, request: Request):
    actor = authorize(request)
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        report = cur.execute(
            "SELECT incident_id FROM reports WHERE investigation_id=%s", (run_id,)
        ).fetchone()
        if not report:
            raise HTTPException(404, "Report not available for review")
        row = cur.execute(
            "INSERT INTO investigation_reviews(id,investigation_id,disposition,note,actor) "
            "VALUES (%s,%s,%s,%s,%s) RETURNING *",
            (uuid4(), run_id, body.disposition, redact(body.note), actor),
        ).fetchone()
        Store.event(
            cur,
            report["incident_id"],
            "report.reviewed",
            {"actor": actor, "disposition": body.disposition, "review_id": str(row["id"])},
            run_id,
        )
    return row


class Decision(BaseModel):
    """A person's answer to a report's fix options. It records a choice and runs nothing."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    option_id: str | None = Field(default=None, max_length=100)
    note: str = Field(default="", max_length=3000)
    # The newest decision the person had on screen, so nobody overrides one they have not seen.
    replaces: int | None = None

    @model_validator(mode="after")
    def complete(self):
        if (self.decision == "approved") != (self.option_id is not None):
            raise ValueError("Approve exactly one option, or reject them all")
        if self.decision == "rejected" and not self.note:
            raise ValueError("Say why the options were rejected")
        return self


DECISIONS = (
    "SELECT id,created_at,details FROM timeline_events WHERE investigation_id=%s "
    "AND kind IN ('fix.approved','fix.rejected') ORDER BY id DESC LIMIT 50"
)


def decision_row(row):
    fields = ("decision", "option_id", "title", "note", "actor")
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        **{key: row["details"].get(key) for key in fields},
    }


@router.get("/investigations/{run_id}/decisions")
def decisions(run_id: UUID, request: Request):
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(DECISIONS, (run_id,)).fetchall()
    return {"items": [decision_row(row) for row in rows]}


@router.post("/investigations/{run_id}/decision", status_code=201)
def decide(run_id: UUID, body: Decision, request: Request):
    # The audit log is the record: it is insert-only for the hosted API's database role.
    actor = getattr(request.state, "member", None) or authorize(request)
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"fix:{run_id}",))
        stored = cur.execute(
            "SELECT incident_id,body FROM reports WHERE investigation_id=%s", (run_id,)
        ).fetchone()
        if not stored:
            raise HTTPException(404, "Report not available for a decision")
        options = {option["id"]: option for option in stored["body"].get("fixes") or []}
        if not options:
            raise HTTPException(409, "This report has no fix options to decide on")
        if body.option_id is not None and body.option_id not in options:
            raise HTTPException(422, "The report does not offer this option")
        latest = cur.execute(DECISIONS, (run_id,)).fetchone()
        if (latest["id"] if latest else None) != body.replaces:
            raise HTTPException(409, "Someone else has decided since you opened this report")
        chosen = options.get(body.option_id)
        Store.event(
            cur,
            stored["incident_id"],
            f"fix.{body.decision}",
            {
                "actor": actor,
                "status": body.decision,
                "decision": body.decision,
                "option_id": body.option_id,
                "title": chosen and chosen["title"],
                "note": body.note,
                "executed": False,
            },
            run_id,
        )
        return decision_row(cur.execute(DECISIONS, (run_id,)).fetchone())


@router.get("/console/runbooks")
def runbooks():
    # Only bundled, reviewed files; custom paths are never accepted from browsers.
    return {
        "items": [
            {"name": p.name, "content": redact(p.read_text(encoding="utf-8"))}
            for p in files("ai_sre_agent").joinpath("runbooks").iterdir()
            if p.name.endswith(".md")
        ]
    }


@router.get("/console/services")
def services(request: Request):
    from ai_sre_agent.accounts import scope_conditions

    clauses, params = scope_conditions(request)
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT service,environment,count(*) AS incidents, "
            "count(*) FILTER (WHERE status!='resolved') AS open_incidents "
            "FROM incidents WHERE "
            + (" AND ".join(clauses) or "true")
            + " GROUP BY service,environment ORDER BY service LIMIT 100",
            params,
        ).fetchall()
    return {"items": rows}


class ConnectorTest(BaseModel):
    service: str = Field(default="demo-service", pattern=SCOPE_PATTERN)
    environment: str = Field(default="local", pattern=SCOPE_PATTERN)


@router.post("/console/connectors/{name}/test")
def test_connector(
    name: Literal["prometheus", "loki", "tempo", "github", "kubernetes", "runbooks"],
    body: ConnectorTest,
    request: Request,
):
    started = time.monotonic()
    try:
        incident = {
            **body.model_dump(),
            "title": "database application dependency",
            "symptom": "timeout error",
        }
        items = getattr(Connectors(request.app.state.settings), name)(incident)
        useful = any(item.content and item.content not in ("{}", "[]") for item in items)
        # Empty query results are reachable, but cannot demonstrate useful telemetry.
        if name in {"prometheus", "loki"}:
            import json

            useful = any(json.loads(item.content).get("result") for item in items)
        elif name == "tempo":
            import json

            useful = any(json.loads(item.content).get("traces") for item in items[:1])
        state = "healthy" if useful else "degraded"
        detail = (
            "Read query returned data; scope is limited to this test."
            if useful
            else "Query succeeded but returned no useful data. Check service labels and time window."
        )
    except (ConnectorError, ValueError, OSError, TypeError, KeyError, AttributeError):
        state, detail = (
            "failed",
            "Read query failed. Check deployment endpoint, permissions, labels and service availability.",
        )
    result = {
        "connector": name,
        "state": state,
        "detail": detail,
        "checked_at": utcnow().isoformat(),
        "latency_ms": round((time.monotonic() - started) * 1000),
    }
    with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO console_settings(name,body) VALUES (%s,%s) "
            "ON CONFLICT(workspace_id,name) DO UPDATE SET body=EXCLUDED.body,updated_at=now()",
            ("connector:" + name, Jsonb(result)),
        )
        Store.event(cur, None, "connector.tested", {**result, "actor": authorize(request)})
    return result


@router.get("/console/connectors")
def connector_states(request: Request):
    settings = request.app.state.settings
    with request.app.state.pool.connection() as conn:
        previous = dict(
            conn.execute(
                "SELECT name,body FROM console_settings WHERE name LIKE 'connector:%'"
            ).fetchall()
        )
    return {
        "items": [
            {
                "name": name,
                **capability,
                "configured": name in {"prometheus", "loki", "runbooks"}
                or bool(
                    getattr(
                        settings, {"github": "github_repository"}.get(name, name + "_url"), None
                    )
                ),
                "last_check": previous.get("connector:" + name),
            }
            for name, capability in Connectors.capabilities.items()
        ]
    }


@router.get("/console/onboarding")
def onboarding(request: Request):
    with request.app.state.pool.connection() as conn:
        row = conn.execute("SELECT body FROM console_settings WHERE name='onboarding'").fetchone()
    return row[0] if row else {"completed": []}


class Progress(BaseModel):
    completed: list[
        Literal["mode", "ai", "telemetry", "sample", "report", "alerts", "optional"]
    ] = Field(max_length=7)


@router.put("/console/onboarding")
def save_onboarding(body: Progress, request: Request):
    with request.app.state.pool.connection() as conn:
        conn.execute(
            "INSERT INTO console_settings(name,body) VALUES ('onboarding',%s) "
            "ON CONFLICT(workspace_id,name) DO UPDATE SET body=EXCLUDED.body,updated_at=now()",
            (Jsonb(body.model_dump()),),
        )
    return body


class Sample(BaseModel):
    scenario: Literal["database_pool", "ambiguous"] = "database_pool"


@router.post("/console/sample", status_code=202)
def sample(body: Sample, request: Request):
    settings = request.app.state.settings
    if settings.execution_mode != "fixture":
        raise HTTPException(
            409, "Fixture samples are unavailable in live mode; use the live lab guide"
        )
    # Create and enqueue atomically; repeated clicks reuse an active sample.
    with request.app.state.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT pg_advisory_xact_lock(7824601003)")
        row = cur.execute(
            "SELECT id FROM incidents WHERE service='demo-service' AND environment='local' "
            "AND title=%s ORDER BY id DESC LIMIT 1",
            ("Fixture sample: " + body.scenario,),
        ).fetchone()
        if not row:
            row = cur.execute(
                "INSERT INTO incidents(title,path,symptom,severity) VALUES (%s,'/checkout','Synthetic sample','SEV3') RETURNING id",
                ("Fixture sample: " + body.scenario,),
            ).fetchone()
        try:
            run = Store(request.app.state.pool)._enqueue(cur, row["id"], settings, body.scenario)
        except QueueFull:
            raise HTTPException(429, "Investigation queue is full") from None
    return {"id": run["id"], "incident_id": row["id"], "status": run["status"], "mode": "fixture"}
