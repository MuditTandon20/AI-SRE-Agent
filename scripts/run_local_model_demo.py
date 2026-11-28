"""Reproduce one real local-model investigation against live lab metrics and logs.

Requires Docker and an Ollama-compatible server with an already downloaded model.
Only generated containers are removed. Existing stacks and databases are untouched.
"""

import argparse
import hashlib
import json
import math
import os
import secrets
import socket
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import psycopg

from ai_sre_agent.config import Settings
from ai_sre_agent.domain import Report, markdown_report, utcnow
from ai_sre_agent.migrate import apply_migrations

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(check, seconds, description):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except (httpx.HTTPError, psycopg.OperationalError):
            pass
        time.sleep(1)
    raise RuntimeError(description + " did not become ready")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inference-url", default="http://127.0.0.1:11435/v1")
    parser.add_argument("--model", default="qwen2.5:1.5b")
    parser.add_argument("--log-samples", type=int, choices=range(1, 21), default=4)
    args = parser.parse_args()
    endpoint = urlsplit(args.inference_url)
    if endpoint.hostname not in {"127.0.0.1", "localhost", "::1"} or endpoint.scheme != "http":
        parser.error("This local-only experiment requires a loopback HTTP inference endpoint")
    if endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
        parser.error("Use a base URL without embedded credentials, query or fragment")

    name = "ai-sre-model-demo-" + uuid4().hex
    private = ROOT / ".demo" / name
    private.mkdir(parents=True)
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    password, token, control = (secrets.token_urlsafe(32) for _ in range(3))
    db_port, demo_port, metrics_port, logs_port, api_port = (free_port() for _ in range(5))
    settings = Settings(
        postgres_host="127.0.0.1",
        postgres_port=db_port,
        postgres_user="postgres",
        postgres_db="model_demo",
        postgres_password=password,
        postgres_sslmode="disable",
    )
    env = {
        **os.environ,
        **{
            key.upper(): str(value)
            for key, value in settings.model_dump().items()
            if value is not None and key.startswith("postgres_") and key != "postgres_password"
        },
        "POSTGRES_PASSWORD": password,
        "EXECUTION_MODE": "live",
        "LLM_PROVIDER": "ollama",
        "OPENAI_MODEL": args.model,
        "INFERENCE_URL": args.inference_url,
        "INFERENCE_API_KEY": "",
        "API_TOKEN": token,
        "WEBHOOK_TOKEN": secrets.token_urlsafe(32),
        "OPERATOR_ACCOUNTS_FILE": "",
        "NOTIFICATION_MODE": "disabled",
        "DECISION_PROVIDER": "disabled",
        "REMEDIATION_ENABLED": "false",
        "INVESTIGATION_SECONDS": "300",
        "MODEL_TIMEOUT_SECONDS": "180",
        "CONNECTOR_TIMEOUT_SECONDS": "10",
        "MAX_QUERY_MINUTES": "1",
        "MAX_INPUT_CHARS": "16000",
        "MAX_OUTPUT_TOKENS": "2000",
        "PROMETHEUS_PROFILE": "synthetic",
        "LOGS_BACKEND": "loki",
        "PROMETHEUS_URL": f"http://127.0.0.1:{metrics_port}",
        "LOKI_URL": f"http://127.0.0.1:{logs_port}",
        "TEMPO_URL": "",
        "JAEGER_URL": "",
        "GITHUB_REPOSITORY": "",
        "KUBERNETES_URL": "",
        "DEMO_CONTROL_TOKEN": control,
        "DEMO_OTEL_ENABLED": "false",
        "DEMO_DATABASE_URL": "",
        "DEMO_LOG_DIR": str(private / "logs"),
        "WORKER_HEARTBEAT_FILE": str(private / "heartbeat"),
        "LANGSMITH_TRACING": "false",
        "OTEL_ENABLED": "false",
    }
    containers, processes, files = [], [], []
    summary = {
        "status": "failed",
        "started_at": utcnow().isoformat(),
        "model": args.model,
        "provider": "ollama",
        "mode": "live",
        "workload": "controlled local synthetic lab",
        "paid_services_used": False,
        "production_workload": False,
        "log_sample_limit": args.log_samples,
        "source_sha256": hashlib.sha256(
            b"".join(
                path.relative_to(ROOT).as_posix().encode()
                + b"\0"
                + path.read_bytes().replace(b"\r\n", b"\n")
                for path in sorted((ROOT / "ai_sre_agent").glob("*.py"))
            )
        ).hexdigest(),
        "limitations": [
            "One controlled lab case is not a real-world accuracy benchmark",
            "Logs are pushed from the actual demo log file; this is not collector acceptance",
            "Manual alert submission; automatic Alertmanager delivery is not tested here",
            "No trace diagnosis, production remediation or energy/cost measurement",
        ],
    }

    def docker(label, image, arguments):
        container = name + "-" + label
        subprocess.run(
            ["docker", "run", "-d", "--name", container, *arguments, image],
            check=True,
            capture_output=True,
            timeout=120,
        )
        containers.append(container)
        return container

    def start(label, module, port=None):
        log = (private / (label + ".log")).open("w", encoding="utf-8")
        files.append(log)
        command = [sys.executable, "-m", module]
        if port:
            command += [
                "--host",
                "0.0.0.0" if label == "demo" else "127.0.0.1",
                "--port",
                str(port),
            ]
        process = subprocess.Popen(
            command,
            env=env,
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        processes.append(process)
        return process

    try:
        with httpx.Client(timeout=10, trust_env=False) as client:
            available = client.get(args.inference_url.rstrip("/") + "/models")
            available.raise_for_status()
            if args.model not in {item["id"] for item in available.json().get("data", [])}:
                raise RuntimeError("Download the selected model before starting this experiment")
            print("Local model is available; creating isolated telemetry stack.", flush=True)
            docker(
                "db",
                "postgres:16.6",
                [
                    "-p",
                    f"127.0.0.1:{db_port}:5432",
                    "-e",
                    "POSTGRES_PASSWORD=" + password,
                    "-e",
                    "POSTGRES_DB=model_demo",
                ],
            )

            def migrate():
                with psycopg.connect(**settings.connection_kwargs()) as conn:
                    apply_migrations(conn)
                return True

            wait_for(migrate, 60, "Database")
            demo_log = (private / "demo.log").open("w", encoding="utf-8")
            files.append(demo_log)
            processes.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "ai_sre_agent.demo:app",
                        "--host",
                        "0.0.0.0",
                        "--port",
                        str(demo_port),
                    ],
                    cwd=ROOT,
                    env=env,
                    stdout=demo_log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            )
            demo = f"http://127.0.0.1:{demo_port}"
            wait_for(lambda: client.get(demo + "/health").status_code == 200, 60, "Demo")
            metrics_config = private / "prometheus.yml"
            metrics_config.write_text(
                "global:\n  scrape_interval: 2s\nscrape_configs:\n  - job_name: demo\n"
                f"    static_configs:\n      - targets: ['host.docker.internal:{demo_port}']\n",
                encoding="utf-8",
            )
            docker(
                "metrics",
                "prom/prometheus:v3.2.1",
                [
                    "-p",
                    f"127.0.0.1:{metrics_port}:9090",
                    "--add-host",
                    "host.docker.internal:host-gateway",
                    "-v",
                    str(metrics_config) + ":/etc/prometheus/prometheus.yml:ro",
                ],
            )
            docker("logs", "grafana/loki:3.4.2", ["-p", f"127.0.0.1:{logs_port}:3100"])
            wait_for(
                lambda: client.get(env["PROMETHEUS_URL"] + "/-/ready").status_code == 200,
                90,
                "Prometheus",
            )
            wait_for(lambda: client.get(env["LOKI_URL"] + "/ready").status_code == 200, 120, "Loki")
            baseline = [client.get(demo + "/checkout").status_code for _ in range(8)]
            if set(baseline) != {200}:
                raise RuntimeError("Healthy control failed")
            changed = client.post(
                demo + "/scenario",
                json={"scenario": "database_pool"},
                headers={"Authorization": "Bearer " + control},
            )
            changed.raise_for_status()
            statuses = []
            print("Injecting real pool contention; collecting 24 seconds of requests.", flush=True)
            with ThreadPoolExecutor(max_workers=8) as executor:
                deadline = time.monotonic() + 24
                while time.monotonic() < deadline:
                    statuses.extend(
                        executor.map(lambda _: client.get(demo + "/checkout").status_code, range(8))
                    )
                    time.sleep(0.25)
            if 503 not in statuses:
                raise RuntimeError("Injected pool contention did not produce acquisition failures")
            # Ingest only log entries produced by actual HTTP requests; no invented telemetry.
            rows = (private / "logs/demo.jsonl").read_text(encoding="utf-8").splitlines()
            values = []
            for line in rows[-args.log_samples :]:
                stamp = datetime.fromisoformat(json.loads(line)["timestamp"])
                values.append([str(int(stamp.timestamp() * 1e9)), line])
            pushed = client.post(
                env["LOKI_URL"] + "/loki/api/v1/push",
                json={
                    "streams": [
                        {
                            "stream": {"service": "demo-service", "environment": "local"},
                            "values": values,
                        }
                    ]
                },
            )
            pushed.raise_for_status()
            summary["requests"] = {
                "healthy": dict(Counter(baseline)),
                "fault": dict(Counter(statuses)),
            }
            start("api", "ai_sre_agent.launch", api_port)
            api = f"http://127.0.0.1:{api_port}"
            wait_for(lambda: client.get(api + "/ready").status_code == 200, 60, "API")
            start("worker", "ai_sre_agent.worker")
            headers = {"Authorization": "Bearer " + token}
            alert = {
                "status": "firing",
                "labels": {
                    "alertname": "PoolContentionDemo",
                    "service": "demo-service",
                    "environment": "local",
                    "severity": "warning",
                },
                "annotations": {"summary": "Checkout errors under concurrent traffic"},
                "startsAt": utcnow().isoformat(),
                "fingerprint": uuid4().hex,
            }
            accepted = client.post(
                api + "/webhooks/alertmanager",
                json={"alerts": [alert]},
                headers={"Authorization": "Bearer " + env["WEBHOOK_TOKEN"]},
            )
            accepted.raise_for_status()
            run_id = accepted.json()["events"][0]["investigation_id"]
            started = time.monotonic()
            print("Webhook accepted; worker is calling the real local model.", flush=True)

            def finished():
                response = client.get(api + f"/investigations/{run_id}", headers=headers)
                response.raise_for_status()
                state = response.json()["status"]
                if state in {"failed", "cancelled"}:
                    raise RuntimeError("Investigation ended without a report: " + state)
                return state == "completed"

            wait_for(finished, 330, "Investigation")
            response = client.get(api + f"/investigations/{run_id}/report", headers=headers)
            response.raise_for_status()
            report = Report.model_validate(response.json())
            summary.update(
                {
                    "investigation_id": run_id,
                    "incident_id": report.incident_id,
                    "report_seconds": round(time.monotonic() - started, 3),
                    "outcome": report.analysis.outcome,
                    "hypotheses": [item.cause for item in report.analysis.hypotheses],
                    "evidence_by_kind": dict(Counter(item.kind for item in report.evidence)),
                    "usage": report.usage,
                    "report_limitations": report.limitations,
                    "independent_diagnostic_accuracy": None,
                    "prompt_version": report.prompt_version,
                }
            )
            (artifacts / "local-model-report.json").write_text(
                report.model_dump_json(indent=2), encoding="utf-8"
            )
            (artifacts / "local-model-report.md").write_text(
                markdown_report(report), encoding="utf-8"
            )
            kinds = {item.kind for item in report.evidence}
            if not {"metrics", "logs"} <= kinds:
                raise RuntimeError("Report did not retain both live metrics and logs")
            if report.provider != "ollama" or report.model != args.model:
                raise RuntimeError("Unexpected provider/model in persisted report")
            if any("model:" in item for item in report.limitations):
                raise RuntimeError("Real model output did not pass workflow validation")
            metrics = [
                json.loads(item.content) for item in report.evidence if item.kind == "metrics"
            ]
            if not any(item.get("result") for item in metrics):
                raise RuntimeError("Prometheus returned no actual metric series")
            latest = [
                float(series["values"][-1][1])
                for item in metrics
                for series in item.get("result", [])
                if series.get("values")
            ]
            if not latest or not all(math.isfinite(value) for value in latest) or max(latest) <= 0:
                raise RuntimeError("Prometheus lacks finite latest samples with positive traffic")
            if not any(
                "PoolAcquisitionTimeout" in item.content
                for item in report.evidence
                if item.kind == "logs"
            ):
                raise RuntimeError("Report lacks the observed pool acquisition failures")
            reset = client.post(
                demo + "/scenario",
                json={"scenario": "healthy"},
                headers={"Authorization": "Bearer " + control},
            )
            reset.raise_for_status()
            recovery = [client.get(demo + "/checkout").status_code for _ in range(8)]
            summary.update(
                {
                    "status": "passed" if set(recovery) == {200} else "failed",
                    "recovery": dict(Counter(recovery)),
                }
            )
            print("Model investigation finished: " + report.analysis.outcome, flush=True)
    except Exception as exc:
        summary["error_class"] = type(exc).__name__
        if isinstance(exc, RuntimeError):
            summary["failure_reason"] = str(exc)
        print("Experiment incomplete; inspect private logs and the exported summary.", flush=True)
    finally:
        for process in reversed(processes):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for file in files:
            file.close()
        for container in reversed(containers):
            assert container.startswith(name + "-")
            subprocess.run(["docker", "rm", "-f", container], capture_output=True, timeout=60)
        summary["finished_at"] = utcnow().isoformat()
        (artifacts / "local-model-verification.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
    if summary["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
