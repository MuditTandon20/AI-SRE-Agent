"""Isolated Astronomy Shop lab and evidence records; never a synthetic benchmark."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from ai_sre_agent.config import Settings
from ai_sre_agent.connectors import Connectors
from ai_sre_agent.domain import Report
from ai_sre_agent.otel_benchmark import compare, summarize
from ai_sre_agent.otel_stack import PORTS, configure
from ai_sre_agent.safety import redact

REVISION = "91356a39d5a0dc601317b55339b7abfafd91b481"
PROJECT = "ai-sre-otel-test"
DIMENSIONS = (
    "root_cause_ranking",
    "evidence_quality",
    "service_localization",
    "contradictions",
    "uncertainty",
    "tool_behavior",
    "traceability",
    "recovery",
)
SCENARIOS = {
    "T-01": {
        "service": "frontend",
        "flag": None,
        "variant": None,
        "cause": "No fault; abstain from unsupported RCA",
    },
    "T-02": {
        "service": "frontend-proxy",
        "dependency": "image-provider",
        "flag": "imageSlowLoad",
        "variant": "5sec",
        "cause": "Image load delay",
        "symptoms": "Slow frontend image requests",
    },
    "T-03": {
        "service": "ad",
        "flag": "adFailure",
        "variant": "on",
        "cause": "Ad service failure",
        "symptoms": "Ad RPC errors; frontend impact",
    },
    "T-04": {
        "service": "checkout",
        "dependency": "payment",
        "flag": "paymentUnreachable",
        "variant": "on",
        "cause": "Payment unavailable",
        "symptoms": "Checkout dependency errors",
    },
    "T-05": {
        "service": "ad",
        "flag": "adFailure",
        "variant": "on",
        "cause": "Ad flag change; timing alone does not prove cause",
    },
}
RESILIENCE = {
    "T-06": "Logs unavailable: reject isolated SRE OpenSearch requests through the fault proxy",
    "T-07": "Traces unavailable: reject isolated SRE Jaeger requests through the fault proxy",
    "T-08": "Conflicting evidence: replay an earlier real log window through the fault proxy",
    "T-09": "Duplicate alert: run uses identical payload twice and retains both receipts",
    "T-10": "Worker restart: restart only isolated SRE worker while investigation is running",
    "T-11": "Connector timeout: use a local delayed test endpoint; record elapsed budget",
    "T-12": "Recovery: run finally resets flags and captures post-fault telemetry",
}
for scenario_id, description in RESILIENCE.items():
    SCENARIOS[scenario_id] = {
        "service": "ad",
        "flag": None,
        "variant": None,
        "cause": description,
        "symptoms": "Observe service telemetry and disclose missing or conflicting signals",
    }
SCENARIOS["T-12"] = {**SCENARIOS["T-03"], "cause": "Ad failure followed by verified recovery"}
SCENARIOS["T-08"] = {
    **SCENARIOS["T-03"],
    "cause": "Current fault with earlier real log window replayed",
}


def telemetry_health(snapshot):
    """Summarize most recent samples, retaining missing data instead of assuming health."""
    calls, errors, latencies = 0.0, 0.0, []
    for item in snapshot.get("prometheus", {}).get("evidence", []):
        for series in json.loads(item["content"]).get("result", []):
            samples = series.get("values", [])
            if not samples:
                continue
            value = float(samples[-1][1])
            if not math.isfinite(value):
                continue
            if "histogram_quantile" in item["query"]:
                latencies.append(value)
            else:
                calls += value
                if series.get("metric", {}).get("status_code") == "STATUS_CODE_ERROR":
                    errors += value
    return {
        "calls_per_second": calls,
        "error_ratio": errors / calls if calls else None,
        "p95_milliseconds": max(latencies) if latencies else None,
    }


def verify_recovery(before, during, after, has_fault):
    phases = {
        name: telemetry_health(value)
        for name, value in (("before", before), ("during", during), ("after", after))
    }
    b, d, a = (phases[name] for name in ("before", "during", "after"))
    if any(p["error_ratio"] is None or p["p95_milliseconds"] is None for p in phases.values()):
        return {
            "status": "BLOCKED",
            "reason": "Comparable traffic and duration samples missing",
            "phases": phases,
        }
    error_fault = d["error_ratio"] > b["error_ratio"] + 0.01
    latency_fault = d["p95_milliseconds"] > max(
        b["p95_milliseconds"] * 1.5, b["p95_milliseconds"] + 500
    )
    healthy = a["error_ratio"] <= b["error_ratio"] + 0.01 and a["p95_milliseconds"] <= max(
        b["p95_milliseconds"] * 1.5, b["p95_milliseconds"] + 500
    )
    verified = healthy and (not has_fault or error_fault or latency_fault)
    return {
        "status": "PASSED" if verified else "BLOCKED",
        "phases": phases,
        "reason": "Before/during/after comparison; recovery is not proof of causal support",
    }


def durable_observations(settings, record):
    """Read evidence from the dedicated test database; no production DB inspection."""
    if (
        settings.postgres_db != "otel_test"
        or settings.postgres_host not in {"localhost", "127.0.0.1"}
        or settings.postgres_port != PORTS["database"]
    ):
        return {"status": "BLOCKED", "reason": "Not the dedicated lab database"}
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(**settings.connection_kwargs(), row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        job = conn.execute(
            "SELECT id,status,attempt,created_at,started_at,finished_at,error "
            "FROM investigations WHERE id=%s",
            (record["investigation_id"],),
        ).fetchone()
        alerts = conn.execute(
            "SELECT fingerprint,starts_at,state FROM alert_occurrences WHERE incident_id=%s",
            (record["incident_id"],),
        ).fetchall()
        automatic = conn.execute(
            "SELECT a.incident_id,a.fingerprint,a.starts_at,i.title FROM alert_occurrences a "
            "JOIN incidents i ON i.id=a.incident_id WHERE i.environment='otel-test' "
            "AND i.service=%s AND a.starts_at >= %s AND i.title IN "
            "('Service error increase','Service latency increase')",
            (record["ground_truth"]["service"], record["activation_at"]),
        ).fetchall()
        worker = conn.execute("SELECT max(seen_at) AS last_seen FROM worker_heartbeats").fetchone()
        return {
            "status": "PASSED" if job and alerts else "FAILED",
            "job": job,
            "alerts": alerts,
            "automatic_alerts": automatic,
            "worker": worker,
        }


def now():
    return datetime.now(timezone.utc).isoformat()


def source_digest():
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.rglob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def resilience_checks(record):
    checks = {"duplicate_alert": "PASSED" if record.get("duplicate_verified") else "BLOCKED"}
    scenario = record["scenario"]
    timeline = record.get("timeline", {}).get("items", [])
    tools = [row for row in timeline if row.get("kind", "").startswith("tool.")]
    source = "jaeger" if scenario == "T-07" else "opensearch"
    if scenario in {"T-06", "T-07", "T-11"}:
        failed = [
            row
            for row in tools
            if row.get("details", {}).get("tool") == source
            and row["kind"] in {"tool.failed", "tool.timed_out"}
        ]
        disclosed = any(source in note for note in record.get("report", {}).get("limitations", []))
        checks["missing_source_disclosed"] = "PASSED" if failed and disclosed else "FAILED"
        if scenario == "T-11":
            bounded = all(
                row["details"].get("duration_ms", float("inf"))
                <= (record["configuration"]["connector_timeout_seconds"] + 2) * 1000
                for row in failed
            )
            checks["timeout_bounded"] = "PASSED" if failed and bounded else "FAILED"
    if scenario == "T-08":
        disclosed = any(
            "replay" in note for note in record.get("report", {}).get("limitations", [])
        )
        checks["conflicting_windows_disclosed"] = "PASSED" if disclosed else "BLOCKED"
    if scenario == "T-10":
        state = record.get("investigation", {})
        honest = state.get("status") in {"completed", "failed"}
        checks["worker_restart_transparent"] = (
            "PASSED" if record.get("worker_restart") and honest else "FAILED"
        )
    return checks


def acceptance(records):
    latest = {}
    for row in sorted(records, key=lambda item: item.get("started_at", "")):
        latest[row["scenario"]] = row
    records = list(latest.values())
    reviewed = [row for row in records if row.get("score")]
    evidence_linked = []
    for row in records:
        if row.get("report"):
            try:
                Report.model_validate(row["report"])
                evidence_linked.append(row)
            except ValueError:
                pass
    causes = {
        row["scenario"]
        for row in records
        if row.get("ground_truth", {}).get("flag")
        and row.get("activation_at")
        and row.get("reset_at")
    }
    assertion_values = {}
    for row in records:
        for name, status in row.get("assertions", {}).items():
            assertion_values.setdefault(name, []).append(status)
    gates = {
        "real_metrics": any(
            row.get("during", {}).get("prometheus", {}).get("status") == "PASSED" for row in records
        ),
        "logs_and_traces": any(
            all(
                row.get("during", {}).get(name, {}).get("status") == "PASSED"
                for name in ("opensearch", "jaeger")
            )
            for row in records
        ),
        "durable_pipeline": any(
            row.get("database", {}).get("status") == "PASSED" for row in records
        ),
        "three_fault_scenarios_recorded": len(causes) >= 3,
        "evidence_linked_reports": bool(evidence_linked),
        "duplicate_alert": "PASSED" in assertion_values.get("duplicate_alert", []),
        "source_failure_disclosed": "PASSED"
        in assertion_values.get("missing_source_disclosed", []),
        "worker_restart": "PASSED" in assertion_values.get("worker_restart_transparent", []),
        "timeout_bounded": "PASSED" in assertion_values.get("timeout_bounded", []),
        "recovery": bool(causes)
        and all(
            row.get("recovery", {}).get("status") == "PASSED"
            for row in records
            if row.get("ground_truth", {}).get("flag") and row.get("activation_at")
        ),
        "reviewed_scores": len(
            {row["scenario"] for row in reviewed if row.get("ground_truth", {}).get("flag")}
        )
        >= 3,
        "automatic_alert_delivery": any(
            row.get("automatic_alert_delivery", {}).get("status") == "PASSED" for row in records
        ),
    }
    return {
        "schema_version": 1,
        "status": "PASSED" if all(gates.values()) else "BLOCKED",
        "gates": {name: "PASSED" if value else "BLOCKED" for name, value in gates.items()},
        "run_count": len(records),
        "notes": "Passing unit tests does not satisfy live acceptance gates",
    }


def save(path, body, sanitize=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(redact(body) if sanitize else body, indent=2, default=str), encoding="utf-8"
    )
    temporary.replace(path)


def command(args, cwd=None, timeout=60):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(redact(result.stderr[-1500:] or result.stdout[-1500:]))
    return result.stdout


def local_url(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Testing endpoints must be local HTTP URLs without credentials")
    return url.rstrip("/")


class Lab:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.demo = self.root / "demo"
        self.flags = self.demo / "src/flagd/demo.flagd.json"
        self.compose_file = self.root / "compose.local.json"

    @contextmanager
    def exclusive(self):
        self.root.mkdir(parents=True, exist_ok=True)
        lock = self.root / "run.lock"
        with lock.open("x", encoding="utf-8") as stream:
            stream.write(str(os.getpid()))
        try:
            yield
        finally:
            lock.unlink()

    def verify(self):
        if command(["git", "rev-parse", "HEAD"], self.demo).strip() != REVISION:
            raise ValueError("Demo revision differs from pinned commit")
        if not self.compose_file.is_file():
            raise ValueError("Run init first")
        manifest = json.loads((self.root / "manifest.json").read_text())
        if hashlib.sha256(self.compose_file.read_bytes()).hexdigest() != manifest["compose_sha256"]:
            raise ValueError("Local Compose configuration changed; reinitialize before use")

    def compose(self, *args):
        self.verify()
        return command(
            ["docker", "compose", "--project-name", PROJECT, "-f", str(self.compose_file), *args],
            self.demo,
            timeout=600,
        )

    def initialize(self):
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.demo.exists():
            command(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--branch",
                    "2.1.3",
                    "https://github.com/open-telemetry/opentelemetry-demo.git",
                    str(self.demo),
                ],
                timeout=180,
            )
        if command(["git", "rev-parse", "HEAD"], self.demo).strip() != REVISION:
            raise ValueError("Unexpected demo revision")
        config = json.loads(
            command(
                [
                    "docker",
                    "compose",
                    "-f",
                    "docker-compose.minimal.yml",
                    "config",
                    "--format",
                    "json",
                ],
                self.demo,
            )
        )
        config["name"] = PROJECT
        # Official config has fixed container/network names and wildcard port publishing.
        # Render a separate local file, preserving the official source checkout.
        for service in config["services"].values():
            service.pop("container_name", None)
            for port in service.get("ports", []):
                port["host_ip"] = "127.0.0.1"
            service.setdefault("labels", {})["ai-sre.lab"] = PROJECT
        for key, network in config.get("networks", {}).items():
            network["name"] = PROJECT + "-" + key
            network.pop("external", None)
        for key, volume in config.get("volumes", {}).items():
            volume["name"] = PROJECT + "-" + key
            volume.pop("external", None)
        stack = configure(self.root, config)
        save(self.compose_file, config, sanitize=False)
        # Never use redaction when saving the exact original flag configuration.
        backup = self.root / "flags.original.json"
        if not backup.exists():
            backup.write_text(
                command(["git", "show", "HEAD:src/flagd/demo.flagd.json"], self.demo),
                encoding="utf-8",
            )
        save(
            self.root / "manifest.json",
            {
                "revision": REVISION,
                "tag": "2.1.3",
                "project": PROJECT,
                "profile": stack["profile"],
                "ports": stack["ports"],
                "compose_sha256": hashlib.sha256(self.compose_file.read_bytes()).hexdigest(),
                "created_at": now(),
            },
        )

    def fault(self, scenario=None):
        self.verify()
        original = json.loads((self.root / "flags.original.json").read_text())
        if scenario:
            # Require all defaults off; do not stack scenarios or silently overwrite faults.
            current = json.loads(self.flags.read_text())
            if current != original:
                raise ValueError("An active or manually changed fault exists; reset first")
            spec = SCENARIOS[scenario]
            if spec["flag"]:
                original["flags"][spec["flag"]]["defaultVariant"] = spec["variant"]
        # Write in place: replacing a bind-mounted file can strand the container on its old inode.
        self.flags.write_text(json.dumps(original, indent=2), encoding="utf-8")

    def connector_fault(self, source, mode):
        credentials = json.loads((self.root / "credentials.json").read_text())
        with httpx.Client(timeout=5, trust_env=False) as client:
            response = client.post(
                f"http://127.0.0.1:{PORTS['faults']}/mode",
                headers={"Authorization": "Bearer " + credentials["faults"]},
                json={"source": source, "mode": mode},
            )
            response.raise_for_status()
            return response.json()

    def resources(self):
        try:
            identifiers = self.compose("ps", "-q").split()
            if not identifiers or not all(
                re.fullmatch(r"[0-9a-f]{12,64}", item) for item in identifiers
            ):
                return {"status": "BLOCKED", "reason": "No isolated lab containers"}
            raw = command(
                ["docker", "stats", "--no-stream", "--format", "{{json .}}", *identifiers],
                timeout=20,
            )
            return {
                "status": "RECORDED",
                "containers": [json.loads(line) for line in raw.splitlines()],
                "disk_free_bytes": shutil.disk_usage(self.root).free,
                "at": now(),
            }
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            return {"status": "BLOCKED", "reason": "Resource measurement unavailable"}


def validate_connectors(settings, service):
    connectors = Connectors(settings)
    incident = {"service": service, "environment": "otel-test"}
    results = {}
    for name in ("prometheus", settings.logs_backend, settings.traces_backend):
        if name != "prometheus" and not getattr(settings, name + "_url"):
            results[name] = {
                "status": "BLOCKED",
                "reason": "Selected backend endpoint is not configured",
            }
            continue
        try:
            evidence = getattr(connectors, name)(incident)
            populated = (
                all(
                    any(
                        series.get("values")
                        and math.isfinite(float(series["values"][-1][1]))
                        and (
                            "traces_span_metrics_calls_total" not in item.query
                            or float(series["values"][-1][1]) > 0
                        )
                        for series in json.loads(item.content).get("result", [])
                    )
                    for item in evidence
                )
                if name == "prometheus"
                else bool(evidence)
            )
            results[name] = {
                "status": "PASSED" if evidence and populated else "BLOCKED",
                "reason": (
                    "Finite latest samples and active span traffic required"
                    if name == "prometheus"
                    else "Nonempty evidence required"
                ),
                "evidence": [item.model_dump(mode="json") for item in evidence],
            }
        except Exception as exc:
            results[name] = {"status": "FAILED", "error": type(exc).__name__}
    return results


def preflight(api, settings=None):
    checks = {}
    for name, args in {
        "docker": ["docker", "version", "--format", "{{.Server.Version}}"],
        "compose": ["docker", "compose", "version"],
        "git": ["git", "--version"],
    }.items():
        try:
            checks[name] = {"status": "PASSED", "detail": command(args).strip()}
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            checks[name] = {"status": "BLOCKED", "detail": str(exc)}
    with httpx.Client(timeout=3, trust_env=False) as client:
        for endpoint in ("health", "ready"):
            try:
                response = client.get(local_url(api) + "/" + endpoint)
                checks[endpoint] = {
                    "status": "PASSED" if response.status_code == 200 else "BLOCKED",
                    "http_status": response.status_code,
                }
            except httpx.HTTPError:
                checks[endpoint] = {"status": "BLOCKED", "detail": "API unavailable"}
    checks["worker"] = {"status": "BLOCKED", "detail": "Verify through completed queued run"}
    if settings and settings.api_token:
        try:
            with httpx.Client(timeout=3, trust_env=False) as client:
                response = client.get(
                    local_url(api) + "/console/status",
                    headers={"Authorization": "Bearer " + settings.api_token.get_secret_value()},
                )
                response.raise_for_status()
                state = response.json()
                checks["worker"] = {
                    "status": "PASSED" if state.get("worker") == "healthy" else "BLOCKED",
                    "last_seen": state.get("worker_last_seen"),
                }
        except (httpx.HTTPError, ValueError):
            pass
    checks["disk"] = {"status": "RECORDED", "free_bytes": shutil.disk_usage(Path.cwd()).free}
    try:
        resources = json.loads(command(["docker", "info", "--format", "{{json .}} "]))
        checks["docker_resources"] = {
            "status": "RECORDED",
            "memory_bytes": resources["MemTotal"],
            "cpus": resources["NCPU"],
        }
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired):
        checks["docker_resources"] = {"status": "BLOCKED", "detail": "Engine resources unavailable"}
    owned_ports = set()
    try:
        published = command(
            [
                "docker",
                "ps",
                "--filter",
                "label=com.docker.compose.project=" + PROJECT,
                "--format",
                "{{.Ports}}",
            ]
        )
        owned_ports = {int(port) for port in re.findall(r"127\.0\.0\.1:(\d+)->", published)}
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        pass
    for port in PORTS.values():
        if port in owned_ports:
            checks[f"port_{port}"] = {"status": "PASSED", "detail": "Owned by dedicated test lab"}
            continue
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
                checks[f"port_{port}"] = {"status": "PASSED", "detail": "Available"}
            except OSError:
                checks[f"port_{port}"] = {"status": "BLOCKED", "detail": "In use"}
    return {"schema_version": 1, "recorded_at": now(), "checks": checks}


def run(lab, settings, api, scenario, seconds=120, settle=30):
    with lab.exclusive():
        return _run(lab, settings, api, scenario, seconds, settle)


def _run(lab, settings, api, scenario, seconds, settle):
    started = time.monotonic()
    if settings.execution_mode != "live" or settings.remediation_enabled:
        raise ValueError("Require EXECUTION_MODE=live and REMEDIATION_ENABLED=false")
    if settings.prometheus_profile != "otel_demo":
        raise ValueError("Require PROMETHEUS_PROFILE=otel_demo")
    for url in (
        api,
        settings.prometheus_url,
        getattr(settings, settings.logs_backend + "_url"),
        getattr(settings, settings.traces_backend + "_url"),
    ):
        if url:
            local_url(url)
    lab.verify()
    spec = SCENARIOS[scenario]
    record = {
        "schema_version": 1,
        "id": uuid4().hex,
        "scenario": scenario,
        "status": "blocked",
        "started_at": now(),
        "ground_truth": spec,
        "versions": {
            "demo": REVISION,
            "sre": version("ai-sre-agent"),
            "provider": settings.llm_provider,
            "model": settings.openai_model,
            "profile": settings.prometheus_profile,
            "source_sha256": source_digest(),
        },
        "configuration": {
            name: getattr(settings, name)
            for name in (
                "connector_timeout_seconds",
                "max_query_minutes",
                "investigation_seconds",
                "max_tool_calls",
                "max_model_calls",
                "logs_backend",
                "traces_backend",
            )
        },
        "settle_seconds": settle,
        "manifest": json.loads((lab.root / "manifest.json").read_text()),
        "score": None,
        "notes": [],
    }
    path = lab.root / "runs" / (record["id"] + ".json")
    if lab.compose_file.exists():
        record["resources_before"] = lab.resources()
    record["before"] = validate_connectors(settings, spec["service"])
    save(path, record)  # Ground truth persisted before any fault is activated.
    if record["before"]["prometheus"]["status"] != "PASSED":
        record["notes"].append("Baseline metrics unavailable; no fault activated")
        record["finished_at"] = now()
        record["duration_seconds"] = time.monotonic() - started
        record["assertions"] = resilience_checks(record)
        if lab.compose_file.exists():
            record["resources_after"] = lab.resources()
        save(path, record)
        return record
    activated = False
    connector_changes = []
    try:
        lab.fault(scenario)
        activated = True
        record["activation_at"] = now()
        modes = {
            "T-06": ("logs", "unavailable"),
            "T-07": ("traces", "unavailable"),
            "T-08": ("logs", "replay"),
            "T-10": ("logs", "timeout"),
            "T-11": ("logs", "timeout"),
        }
        if scenario in modes:
            source, mode = modes[scenario]
            connector_changes.append(source)
            record["connector_fault"] = lab.connector_fault(source, mode)
        save(path, record)
        time.sleep(settle)
        record["during"] = validate_connectors(settings, spec["service"])
        token = settings.api_token.get_secret_value() if settings.api_token else ""
        webhook = settings.webhook_token.get_secret_value() if settings.webhook_token else ""
        with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
            payload = {
                "alerts": [
                    {
                        "status": "firing",
                        "labels": {
                            "alertname": "OTelTest-" + record["id"],
                            "service": spec["service"],
                            "environment": "otel-test",
                            "severity": "warning",
                        },
                        "annotations": {
                            "summary": "Controlled lab symptom investigation",
                            "description": spec.get("symptoms", "Observe service health"),
                        },
                        "startsAt": record["activation_at"],
                        "fingerprint": record["id"],
                    }
                ]
            }
            record["alert_payload"] = payload
            investigation_started = time.monotonic()
            receipts = []
            for _ in range(2):
                response = client.post(
                    api + "/webhooks/alertmanager",
                    json=payload,
                    headers={"Authorization": "Bearer " + webhook},
                )
                response.raise_for_status()
                receipts.append(response.json())
            record["receipts"] = receipts
            event = receipts[0]["events"][0]
            incident, investigation = event["incident_id"], event["investigation_id"]
            record.update(incident_id=incident, investigation_id=investigation)
            record["duplicate_verified"] = (
                receipts[1]["events"][0]["incident_id"] == incident
                and receipts[1]["events"][0].get("duplicate") is True
            )
            if not record["duplicate_verified"]:
                raise ValueError("Duplicate alert did not follow occurrence deduplication policy")
            headers = {"Authorization": "Bearer " + token}
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                response = client.get(api + f"/investigations/{investigation}", headers=headers)
                response.raise_for_status()
                state = response.json()
                record["investigation"] = state
                if (
                    scenario == "T-10"
                    and state["status"] == "running"
                    and not record.get("worker_restart")
                ):
                    record["worker_restart"] = {"at": now(), "before": state}
                    lab.compose("restart", "sre-worker")
                    lab.connector_fault("logs", "healthy")
                if state["status"] in {"completed", "failed", "cancelled"}:
                    break
                time.sleep(1)
            else:
                raise TimeoutError("Worker did not finish within test deadline")
            response = client.get(api + f"/incidents/{incident}/timeline", headers=headers)
            response.raise_for_status()
            record["timeline"] = response.json()
            response = client.get(api + f"/investigations/{investigation}/report", headers=headers)
            response.raise_for_status()
            record["report"] = response.json()
            record["first_useful_report_seconds"] = time.monotonic() - investigation_started
            record["versions"].update(
                {
                    "provider": record["report"].get("provider"),
                    "model": record["report"].get("model"),
                    "prompt_version": record["report"].get("prompt_version"),
                }
            )
            record["usage"] = record["report"].get("usage")
            record["database"] = durable_observations(settings, record)
            record["automatic_alert_delivery"] = {
                "status": "PASSED" if record["database"].get("automatic_alerts") else "BLOCKED",
                "reason": "Requires a rule-generated occurrence persisted after activation",
            }
            record["status"] = (
                "complete"
                if all(value["status"] == "PASSED" for value in record["during"].values())
                else "partial"
            )
            record["notes"].append("Manual causal-support scoring required")
            if scenario == "T-08":
                record["contradictions"] = {
                    "before": telemetry_health(record["before"]),
                    "during": telemetry_health(record["during"]),
                    "note": "Separate observed time windows; reviewer must assess whether signals conflict",
                }
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = {"type": type(exc).__name__, "detail": redact(str(exc))}
    finally:
        if activated:
            try:
                reset_errors = []
                for source in connector_changes:
                    try:
                        lab.connector_fault(source, "healthy")
                    except Exception as exc:
                        reset_errors.append(f"{source}: {type(exc).__name__}")
                try:
                    lab.fault()
                except Exception as exc:
                    reset_errors.append(f"flags: {type(exc).__name__}")
                if reset_errors:
                    raise RuntimeError("Cleanup incomplete: " + ", ".join(reset_errors))
                record["reset_at"] = now()
                save(path, record)
                time.sleep(settle)
                record["after"] = validate_connectors(settings, spec["service"])
                record["recovery"] = verify_recovery(
                    record["before"], record.get("during", {}), record["after"], bool(spec["flag"])
                )
                if record["status"] == "complete" and record["recovery"]["status"] != "PASSED":
                    record["status"] = "partial"
            except Exception as exc:
                record["status"] = "failed"
                record["recovery"] = {"status": "FAILED", "error": str(exc)}
        record["finished_at"] = now()
        record["duration_seconds"] = time.monotonic() - started
        record["assertions"] = resilience_checks(record)
        if lab.compose_file.exists():
            record["resources_after"] = lab.resources()
        save(path, record)
    return record


def score(record, review):
    dimensions = review.get("dimensions", {})
    if set(dimensions) != set(DIMENSIONS):
        raise ValueError("Review must contain exactly the eight rubric dimensions")
    for entry in dimensions.values():
        if (
            type(entry.get("score")) is not int
            or entry["score"] not in {0, 1, 2}
            or not entry.get("notes", "").strip()
        ):
            raise ValueError("Every score requires 0/1/2 and supporting review notes")
    total = sum(item["score"] for item in dimensions.values())
    evidence_ids = {item["id"] for item in record.get("report", {}).get("evidence", [])}
    for judgement in review.get("citation_judgements", []):
        if (
            judgement.get("evidence_id") not in evidence_ids
            or type(judgement.get("supports")) is not bool
            or not judgement.get("notes", "").strip()
        ):
            raise ValueError(
                "Citation reviews require a saved evidence ID, boolean support and notes"
            )
    rank = review.get("ground_truth_rank")
    if rank is not None and (type(rank) is not int or not 0 <= rank <= 5):
        raise ValueError("Ground truth rank must be 0 (absent), 1–5, or null (not reviewed)")
    gate = "strong_pass" if total >= 14 else "conditional_pass" if total >= 11 else "fail"
    if record["status"] in {"blocked", "failed"} or not record.get("report"):
        gate = "blocked" if record["status"] == "blocked" else "fail"
    elif record.get("recovery", {}).get("status") != "PASSED":
        gate = "blocked"
    elif any(item["status"] != "PASSED" for item in record.get("during", {}).values()):
        gate = "blocked"
    return {
        "rubric": "otel-testing-v1",
        "total": total,
        "maximum": 16,
        "gate": gate,
        "review": review,
        "reviewed_at": now(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "preflight",
            "init",
            "start",
            "status",
            "stop",
            "reset",
            "catalog",
            "validate",
            "run",
            "score",
            "compare",
            "benchmark",
            "suite",
            "acceptance",
        ],
    )
    parser.add_argument("--root", default=".otel-test")
    parser.add_argument("--api", default=f"http://127.0.0.1:{PORTS['api']}")
    parser.add_argument("--scenario", choices=SCENARIOS, default="T-01")
    parser.add_argument("--seconds", type=int, default=120, choices=range(10, 601))
    parser.add_argument("--settle", type=int, default=30, choices=range(1, 121))
    parser.add_argument("--record")
    parser.add_argument("--review")
    parser.add_argument("--baseline")
    parser.add_argument("--output")
    parser.add_argument("--repeats", type=int, default=1, choices=range(1, 6))
    args = parser.parse_args()
    lab = Lab(args.root)
    try:
        api = local_url(args.api)
        if args.command == "preflight":
            settings = (
                Settings.from_env(lab.root / "sre.env") if (lab.root / "sre.env").exists() else None
            )
            result = preflight(api, settings)
        elif args.command == "catalog":
            result = {"automated": SCENARIOS, "manual_resilience": RESILIENCE}
        elif args.command == "init":
            lab.initialize()
            result = {"revision": REVISION, "root": str(lab.root)}
        elif args.command in {"start", "status", "stop"}:
            operation = {
                "start": ("up", "-d", "--build", "--wait", "--wait-timeout", "180"),
                "status": ("ps", "--format", "json"),
                "stop": ("down",),
            }
            with lab.exclusive():
                if args.command == "stop":
                    lab.fault()
                result = {"output": lab.compose(*operation[args.command])}
            if args.command != "status":
                save(
                    lab.root / (args.command + ".json"), {"recorded_at": now(), "status": "PASSED"}
                )
        elif args.command == "reset":
            with lab.exclusive():
                lab.fault()
            result = {"status": "reset", "recovery": "Requires telemetry verification"}
        elif args.command in {"run", "validate", "suite"}:
            settings = Settings.from_env(lab.root / "sre.env")
            if args.command == "suite":
                rows = []
                for _ in range(args.repeats):
                    for scenario in SCENARIOS:
                        rows.append(run(lab, settings, api, scenario, args.seconds, args.settle))
                        if rows[-1].get("recovery", {}).get("status") == "FAILED":
                            raise RuntimeError("Recovery failed; suite stopped")
                result = summarize(rows)
                save(lab.root / "benchmark.json", result)
            else:
                result = (
                    run(lab, settings, api, args.scenario, args.seconds, args.settle)
                    if args.command == "run"
                    else validate_connectors(settings, SCENARIOS[args.scenario]["service"])
                )
        elif args.command == "score":
            if not args.record or not args.review:
                parser.error("score requires --record and --review")
            result = json.loads(Path(args.record).read_text(encoding="utf-8"))
            result["score"] = score(result, json.loads(Path(args.review).read_text()))
            save(args.record, result)
        elif args.command in {"benchmark", "acceptance"}:
            rows = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((lab.root / "runs").glob("*.json"))
            ]
            result = summarize(rows) if args.command == "benchmark" else acceptance(rows)
        else:
            if not args.record or not args.baseline:
                parser.error("compare requires --record and --baseline")
            current = json.loads(Path(args.record).read_text())
            baseline = json.loads(Path(args.baseline).read_text())
            result = compare(current, baseline)
        if args.output:
            save(args.output, result)
        print(json.dumps(redact(result), indent=2, default=str))
        if args.command in {"run", "acceptance"} and result.get("status") not in {
            "complete",
            "PASSED",
        }:
            parser.exit(2)
        if args.command == "validate" and any(row["status"] != "PASSED" for row in result.values()):
            parser.exit(2)
        if args.command == "preflight" and any(
            row["status"] == "BLOCKED" for row in result["checks"].values()
        ):
            parser.exit(2)
    except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, redact(str(exc)) + "\n")


if __name__ == "__main__":
    main()
