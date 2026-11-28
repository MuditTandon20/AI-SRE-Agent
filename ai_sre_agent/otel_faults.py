"""Local lab-only telemetry proxy with fixed read-only routes and bounded fault modes."""

import json
import os
import re
import secrets
import threading
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

MODES = {"logs": "healthy", "traces": "healthy"}
CACHED_LOGS = None
LOCK = threading.Lock()


class Mode(BaseModel):
    source: Literal["logs", "traces"]
    mode: Literal["healthy", "unavailable", "timeout", "replay"]


app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ready"}


@app.post("/mode")
def mode(body: Mode, request: Request):
    token = os.environ.get("OTEL_FAULT_TOKEN")
    if not token or not secrets.compare_digest(
        request.headers.get("authorization", ""), "Bearer " + token
    ):
        raise HTTPException(401, "Invalid lab control credential")
    with LOCK:
        MODES[body.source] = body.mode
    return {"source": body.source, "mode": body.mode}


@app.api_route("/{source}/{path:path}", methods=["GET", "POST"])
async def proxy(source: str, path: str, request: Request):
    global CACHED_LOGS
    # No caller-controlled hosts or write operations are accepted.
    targets = {
        ("logs", "otel-logs-*/_search", "POST"): "http://opensearch:9200/otel-logs-*/_search",
        ("logs", "_cluster/health", "GET"): "http://opensearch:9200/_cluster/health",
        ("traces", "api/traces", "GET"): "http://jaeger:16686/jaeger/ui/api/traces",
        ("traces", "api/services", "GET"): "http://jaeger:16686/jaeger/ui/api/services",
    }
    target = targets.get((source, path, request.method))
    if (
        request.method == "GET"
        and source == "traces"
        and re.fullmatch(r"api/traces/[0-9a-fA-F]{16,32}", path)
    ):
        target = "http://jaeger:16686/jaeger/ui/" + path
    if (
        request.method == "GET"
        and source == "logs"
        and re.fullmatch(r"otel-logs-[A-Za-z0-9._-]+/_doc/[A-Za-z0-9_-]+", path)
    ):
        target = "http://opensearch:9200/" + path
    if not target:
        raise HTTPException(404, "Read-only route unavailable")
    with LOCK:
        current = MODES[source]
        cached = CACHED_LOGS
    if current == "replay" and source == "logs" and path.endswith("/_search"):
        if not cached:
            raise HTTPException(503, "No real baseline logs captured for replay")
        return Response(json.dumps(cached), media_type="application/json")
    if current == "unavailable":
        raise HTTPException(503, "Injected isolated connector failure")
    if current == "timeout":
        import asyncio

        await asyncio.sleep(15)
        raise HTTPException(504, "Injected isolated connector timeout")
    body = await request.body()
    if len(body) > 65536:
        raise HTTPException(413, "Request exceeds lab budget")
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            async with client.stream(
                request.method,
                target,
                params=request.query_params,
                content=body,
                headers={"Content-Type": "application/json"},
            ) as response:
                result = bytearray()
                async for chunk in response.aiter_bytes():
                    result.extend(chunk)
                    if len(result) > 1048576:
                        raise HTTPException(502, "Upstream exceeds lab budget")
                if source == "logs" and path.endswith("/_search") and response.status_code == 200:
                    parsed = json.loads(result)
                    parsed["lab_replay"] = {
                        "query": json.loads(body),
                        "note": "Real earlier log snapshot, replayed only in conflict test mode",
                    }
                    with LOCK:
                        CACHED_LOGS = parsed
                return Response(
                    bytes(result), status_code=response.status_code, media_type="application/json"
                )
    except httpx.HTTPError:
        raise HTTPException(502, "Lab telemetry backend unavailable") from None
