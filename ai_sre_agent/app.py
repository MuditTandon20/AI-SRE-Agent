import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    GCCollector,
    Histogram,
    PlatformCollector,
    ProcessCollector,
    generate_latest,
)
from psycopg_pool import PoolClosed, PoolTimeout

from ai_sre_agent.accounts import scope_conditions
from ai_sre_agent.billing import OFFER_PATH, WEBHOOK_PATH
from ai_sre_agent.billing import router as billing_router
from ai_sre_agent.config import Settings
from ai_sre_agent.console import router as console_router
from ai_sre_agent.database import Scope, create_pool, workspace_scope
from ai_sre_agent.incidents import (
    Incident,
    IncidentCreate,
    IncidentCreated,
    IncidentPage,
    IncidentRepository,
)
from ai_sre_agent.migrate import SchemaError, check_schema
from ai_sre_agent.public_demo import readable
from ai_sre_agent.remediation import router as remediation_router
from ai_sre_agent.routes import router
from ai_sre_agent.safety import authorize
from ai_sre_agent.telemetry import WorkflowCollector
from ai_sre_agent.workspaces import AUTH_PATHS, DEMO_WORKSPACE, INGEST_PATHS
from ai_sre_agent.workspaces import access as workspace_access
from ai_sre_agent.workspaces import router as workspace_router

logger = logging.getLogger("ai_sre_agent")


def get_repository(request: Request) -> IncidentRepository:
    return IncidentRepository(request.app.state.pool)


Repository = Annotated[IncidentRepository, Depends(get_repository)]


def create_app(settings: Settings | None = None, *, pool_factory=create_pool) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configuration = settings or Settings.from_env()
        app.state.settings = configuration
        pool = pool_factory(configuration)
        app.state.pool = pool
        try:
            await run_in_threadpool(
                pool.open,
                wait=True,
                timeout=configuration.database_startup_timeout_seconds,
            )
            yield
        finally:
            await run_in_threadpool(pool.close)

    app = FastAPI(title="AI SRE Agent", version="0.1.0-dev", lifespan=lifespan)
    app.include_router(router)
    app.include_router(remediation_router)
    app.include_router(console_router)
    app.include_router(workspace_router)
    app.include_router(billing_router)
    public_paths = {
        "/",
        "/health",
        "/ready",
        "/metrics",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/openapi.json",
    }

    def openapi():
        if app.openapi_schema is None:
            schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
            schema.setdefault("components", {}).setdefault("securitySchemes", {})["BearerAuth"] = {
                "type": "http",
                "scheme": "bearer",
                "description": "Use the token for the route's operator, webhook, approver or delivery role.",
            }
            for path, operations in schema["paths"].items():
                if path not in public_paths:
                    for operation in operations.values():
                        if isinstance(operation, dict):
                            operation["security"] = [{"BearerAuth": []}]
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi

    def workspace_path(path):
        return (
            path in INGEST_PATHS
            or path in AUTH_PATHS
            or path in {OFFER_PATH, WEBHOOK_PATH}
            or path.startswith("/workspace")
        )

    @app.middleware("http")
    async def access_and_size(request: Request, call_next):
        settings = request.app.state.settings
        hosted = settings.public_demo and settings.hosted_workspaces
        if workspace_path(request.url.path) and not hosted:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if settings.public_demo and not hosted and not readable(request.method, request.url.path):
            # Decided before the body is read; covers docs, webhooks and every mutation.
            return JSONResponse(status_code=403, content={"detail": "Read-only public demo"})
        if request.method in {"POST", "PATCH", "PUT"}:
            chunks = bytearray()
            async for chunk in request.stream():
                chunks.extend(chunk)
                if len(chunks) > 262144:
                    return JSONResponse(
                        status_code=413, content={"detail": "Request body too large"}
                    )
            request._body = bytes(chunks)
        scope = None
        if hosted:
            # Workspace keys, members and the public demo each get their own scope.
            try:
                _, scope = await run_in_threadpool(workspace_access, request)
            except HTTPException as exc:
                return JSONResponse(
                    status_code=exc.status_code,
                    content={"detail": exc.detail},
                    headers=exc.headers,
                )
        elif settings.public_demo:
            scope = Scope(DEMO_WORKSPACE, read_only=True)
        # Without a private network, anonymous probes could keep the database busy.
        exposed = settings.demo_runner == "scheduled"
        is_approval = request.url.path.startswith("/remediation/") and request.url.path.endswith(
            ("/approve", "/revoke")
        )
        if (
            not hosted
            and (
                request.url.path not in public_paths or (exposed and request.url.path != "/health")
            )
            and not request.url.path.startswith("/webhooks/")
            and not is_approval
        ):
            try:
                await run_in_threadpool(authorize, request)
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        account = getattr(request.state, "account", None)
        if account and request.method not in {"GET", "HEAD"}:

            def audit_identity():
                from ai_sre_agent.store import Store

                with request.app.state.pool.connection() as conn, conn.cursor() as cur:
                    Store.event(
                        cur,
                        None,
                        "access.mutation_requested",
                        {
                            "actor": account.name,
                            "role": account.role,
                            "method": request.method,
                            "path": request.url.path,
                        },
                    )

            await run_in_threadpool(audit_identity)
        if scope is None:
            return await call_next(request)
        with workspace_scope(scope.workspace_id, read_only=scope.read_only):
            return await call_next(request)

    registry = CollectorRegistry()
    registry.register(WorkflowCollector(app))
    GCCollector(registry=registry)
    PlatformCollector(registry=registry)
    ProcessCollector(registry=registry)
    requests = Counter(
        "http_requests_total",
        "Total HTTP requests",
        ["method", "route", "status"],
        registry=registry,
    )
    latency = Histogram(
        "http_request_duration_seconds",
        "Request latency in seconds",
        ["method", "route"],
        buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
        registry=registry,
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            seconds = time.perf_counter() - start
            route = request.scope.get("route")
            route_path = route.path if route else "unmatched"
            requests.labels(request.method, route_path, str(status)).inc()
            latency.labels(request.method, route_path).observe(seconds)
            logger.info(
                "method=%s route=%s status=%s latency_ms=%.0f",
                request.method,
                route_path,
                status,
                seconds * 1000,
            )

    async def database_error(request: Request, exc: Exception):
        logger.warning("database_request_failed error_type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={"detail": "Database unavailable or schema not ready"},
        )

    for error_type in (psycopg.Error, PoolTimeout, PoolClosed, SchemaError):
        app.add_exception_handler(error_type, database_error)

    @app.get("/")
    def root():
        return {"message": "AI SRE Agent API is running"}

    @app.get("/auth/me")
    def identity(request: Request):
        actor = authorize(request)
        account = getattr(request.state, "account", None)
        return {
            "name": actor,
            "role": account.role if account else "legacy-operator",
            "services": account.services if account else ["*"],
            "environments": account.environments if account else ["*"],
        }

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready(request: Request):
        with request.app.state.pool.connection() as conn:
            check_schema(conn)
        return {"status": "ready"}

    @app.get("/crash")
    def crash():
        raise RuntimeError("Something went wrong")

    @app.get("/slow")
    async def slow():
        # Async sleep: concurrent calls must not exhaust the shared sync-endpoint threadpool.
        await asyncio.sleep(5)
        return {"status": "finally done"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/incidents", status_code=201, response_model=IncidentCreated)
    def create_incident(incident: IncidentCreate, repository: Repository):
        return repository.create(incident)

    @app.get("/incidents", response_model=IncidentPage)
    def list_incidents(
        request: Request,
        repository: Repository,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0, le=1000000)] = 0,
    ):
        clauses, params = scope_conditions(request)
        items = repository.list(limit, offset, clauses, params)
        return {"items": items, "limit": limit, "offset": offset}

    @app.get("/incidents/{incident_id}", response_model=Incident)
    def get_incident(incident_id: Annotated[int, Path(gt=0)], repository: Repository):
        incident = repository.get(incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found")
        return incident

    return app
