"""Generate a dedicated SRE stack beside the official pinned demo configuration."""

import secrets
from pathlib import Path

import yaml

PORTS = {
    "shop": 18080,
    "prometheus": 19090,
    "jaeger": 16687,
    "opensearch": 19200,
    "api": 18010,
    "database": 15439,
    "alertmanager": 19093,
    "faults": 18099,
}


def configure(root, config):
    root = Path(root)
    credentials_path = root / "credentials.json"
    import json

    if credentials_path.exists():
        credentials = json.loads(credentials_path.read_text())
    else:
        credentials = {
            name: secrets.token_urlsafe(32) for name in ("password", "api", "webhook", "faults")
        }
        credentials_path.write_text(json.dumps(credentials), encoding="utf-8")
        credentials_path.chmod(0o600)
    services = config["services"]
    for service in services.values():
        service.pop("ports", None)
        service.pop("build", None)
        image = service.get("image", "")
        if image.startswith("ghcr.io/open-telemetry/demo:"):
            service["image"] = image.replace(":latest-", ":2.1.3-")
        # The release publishes this build-only service as well.
    services["opensearch"]["image"] = "ghcr.io/open-telemetry/demo:2.1.3-opensearch"
    # The published image needs headroom beyond its JVM heap while indexing logs.
    services["opensearch"].setdefault("deploy", {}).setdefault("resources", {}).setdefault(
        "limits", {}
    )["memory"] = "1536M"
    services["opensearch"].setdefault("healthcheck", {})["start_period"] = "120s"
    services["load-generator"].setdefault("environment", {})["LOCUST_BROWSER_TRAFFIC_ENABLED"] = (
        "true"
    )
    services["load-generator"]["environment"]["LOCUST_USERS"] = "3"
    services["load-generator"].setdefault("deploy", {}).setdefault("resources", {})["limits"] = {
        "memory": "768M",
        "cpus": "2",
    }
    collector_extra = root / "collector-extra.yml"
    collector_extra.write_text(
        yaml.safe_dump(
            {
                "connectors": {
                    "spanmetrics": {
                        "namespace": "traces.span.metrics",
                        "metrics_flush_interval": "5s",
                    }
                },
                "processors": {"resourcedetection": {"detectors": ["env", "system"]}},
                "receivers": {"hostmetrics": {"root_path": "/"}},
                "service": {
                    "pipelines": {
                        "metrics": {
                            "receivers": [
                                "httpcheck/frontend-proxy",
                                "nginx",
                                "otlp",
                                "spanmetrics",
                            ]
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    services["otel-collector"]["volumes"] = [
        mount
        for mount in services["otel-collector"].get("volumes", [])
        if mount.get("target")
        not in {"/etc/otelcol-config-extras.yml", "/hostfs", "/var/run/docker.sock"}
    ] + [
        {
            "type": "bind",
            "source": str(collector_extra),
            "target": "/etc/otelcol-config-extras.yml",
            "read_only": True,
        }
    ]
    for name, target, port in [
        ("frontend-proxy", 8080, PORTS["shop"]),
        ("prometheus", 9090, PORTS["prometheus"]),
        ("jaeger", 16686, PORTS["jaeger"]),
        ("opensearch", 9200, PORTS["opensearch"]),
    ]:
        services[name]["ports"] = [
            {"target": target, "published": str(port), "host_ip": "127.0.0.1", "protocol": "tcp"}
        ]
    # Keep upstream collector config, adding only the alert delivery config at a new mount.
    prometheus_path = root / "prometheus.yml"
    upstream = yaml.safe_load((root / "demo/src/prometheus/prometheus-config.yaml").read_text())
    upstream["alerting"] = {
        "alertmanagers": [{"static_configs": [{"targets": ["sre-alertmanager:9093"]}]}]
    }
    upstream["rule_files"] = ["/etc/prometheus/otel-test-alerts.yml"]
    prometheus_path.write_text(yaml.safe_dump(upstream), encoding="utf-8")
    rules_path = root / "alerts.yml"
    expression = 'sum by (service_name) (rate(traces_span_metrics_calls_total{status_code="STATUS_CODE_ERROR"}[1m])) > 0.02'
    latency = (
        "histogram_quantile(0.95, sum by (le, service_name) "
        '(rate(traces_span_metrics_duration_milliseconds_bucket{service_name="frontend-proxy"}[1m]))) > 2000'
    )
    rules = {
        "groups": [
            {
                "name": "otel-test",
                "interval": "10s",
                "rules": [
                    {
                        "alert": "OTelServiceErrors",
                        "expr": expression,
                        "for": "10s",
                        "labels": {
                            "service": "{{ $labels.service_name }}",
                            "environment": "otel-test",
                            "severity": "warning",
                        },
                        "annotations": {
                            "summary": "Service error increase",
                            "description": "Errors in {{ $labels.service_name }} spans",
                        },
                    },
                    {
                        "alert": "OTelServiceLatency",
                        "expr": latency,
                        "for": "10s",
                        "labels": {
                            "service": "{{ $labels.service_name }}",
                            "environment": "otel-test",
                            "severity": "warning",
                        },
                        "annotations": {
                            "summary": "Service latency increase",
                            "description": "Elevated span duration",
                        },
                    },
                ],
            }
        ]
    }
    rules_path.write_text(yaml.safe_dump(rules), encoding="utf-8")
    mounts = services["prometheus"].get("volumes", [])
    mounts = [mount for mount in mounts if mount.get("target") != "/etc/prometheus/prometheus.yml"]
    # Inspect the upstream command rather than assuming the mounted filename.
    for mount in mounts[:]:
        if "prometheus-config" in mount.get("target", ""):
            mounts.remove(mount)
    services["prometheus"]["command"] = [
        "--config.file=/etc/prometheus/prometheus.yml",
        "--web.enable-otlp-receiver",
        "--enable-feature=exemplar-storage",
        "--storage.tsdb.retention.time=2h",
    ]
    services["prometheus"]["volumes"] = mounts + [
        {
            "type": "bind",
            "source": str(prometheus_path),
            "target": "/etc/prometheus/prometheus.yml",
            "read_only": True,
        },
        {
            "type": "bind",
            "source": str(rules_path),
            "target": "/etc/prometheus/otel-test-alerts.yml",
            "read_only": True,
        },
    ]
    alertmanager = {
        "global": {"resolve_timeout": "1m"},
        "route": {
            "receiver": "local-sre",
            "group_by": ["alertname", "service"],
            "group_wait": "1s",
            "group_interval": "10s",
            "repeat_interval": "5m",
        },
        "receivers": [
            {
                "name": "local-sre",
                "webhook_configs": [
                    {
                        "url": "http://sre-api:8000/webhooks/alertmanager",
                        "send_resolved": True,
                        "http_config": {"authorization": {"credentials": credentials["webhook"]}},
                    }
                ],
            }
        ],
    }
    am_path = root / "alertmanager.yml"
    am_path.write_text(yaml.safe_dump(alertmanager), encoding="utf-8")
    environment = {
        "POSTGRES_DB": "otel_test",
        "POSTGRES_USER": "otel_test",
        "POSTGRES_PASSWORD": credentials["password"],
        "POSTGRES_HOST": "sre-db",
        "POSTGRES_PORT": "5432",
        "API_TOKEN": credentials["api"],
        "WEBHOOK_TOKEN": credentials["webhook"],
        "EXECUTION_MODE": "live",
        "PROMETHEUS_PROFILE": "otel_demo",
        "PROMETHEUS_URL": "http://prometheus:9090",
        "LOGS_BACKEND": "opensearch",
        "TRACES_BACKEND": "jaeger",
        "OPENSEARCH_URL": "http://sre-faults:8099/logs",
        "JAEGER_URL": "http://sre-faults:8099/traces",
        "LLM_PROVIDER": "deterministic",
        "REMEDIATION_ENABLED": "false",
        "NOTIFICATION_MODE": "disabled",
        "CONNECTOR_TIMEOUT_SECONDS": "5",
        "MAX_RESPONSE_BYTES": "1048576",
        "MAX_QUERY_MINUTES": "3",
        "MAX_INPUT_CHARS": "100000",
    }
    source = Path(__file__).resolve().parent.parent
    app = {
        "image": "ai-sre-otel-test-sre:local",
        "build": {"context": str(source), "dockerfile": "Dockerfile"},
        "environment": environment,
        "restart": "unless-stopped",
    }
    services["sre-db"] = {
        "image": "postgres:16.6",
        "environment": {
            k: v
            for k, v in environment.items()
            if k in {"POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"}
        },
        "ports": [{"target": 5432, "published": str(PORTS["database"]), "host_ip": "127.0.0.1"}],
        "volumes": [{"type": "volume", "source": "sre-data", "target": "/var/lib/postgresql/data"}],
        "healthcheck": {
            "test": ["CMD-SHELL", "pg_isready -U otel_test -d otel_test"],
            "interval": "3s",
            "retries": 20,
        },
    }
    services["sre-migrate"] = {
        **app,
        "restart": "no",
        "command": ["python", "-m", "ai_sre_agent.migrate"],
        "depends_on": {"sre-db": {"condition": "service_healthy"}},
    }
    services["sre-api"] = {
        **app,
        "depends_on": {"sre-migrate": {"condition": "service_completed_successfully"}},
        "ports": [{"target": 8000, "published": str(PORTS["api"]), "host_ip": "127.0.0.1"}],
        "healthcheck": {
            "test": [
                "CMD",
                "python",
                "-c",
                "import urllib.request; urllib.request.urlopen('http://localhost:8000/ready')",
            ],
            "interval": "5s",
            "retries": 30,
        },
    }
    services["sre-worker"] = {
        **app,
        "command": ["python", "-m", "ai_sre_agent.worker"],
        "depends_on": {"sre-migrate": {"condition": "service_completed_successfully"}},
    }
    services["sre-faults"] = {
        **app,
        "environment": {"OTEL_FAULT_TOKEN": credentials["faults"]},
        "command": [
            "python",
            "-m",
            "uvicorn",
            "ai_sre_agent.otel_faults:app",
            "--host",
            "0.0.0.0",
            "--port",
            "8099",
        ],
        "ports": [{"target": 8099, "published": str(PORTS["faults"]), "host_ip": "127.0.0.1"}],
    }
    services["sre-alertmanager"] = {
        "image": "prom/alertmanager:v0.28.1",
        "command": ["--config.file=/etc/alertmanager/alertmanager.yml"],
        "volumes": [
            {
                "type": "bind",
                "source": str(am_path),
                "target": "/etc/alertmanager/alertmanager.yml",
                "read_only": True,
            }
        ],
        "ports": [
            {"target": 9093, "published": str(PORTS["alertmanager"]), "host_ip": "127.0.0.1"}
        ],
    }
    config.setdefault("volumes", {})["sre-data"] = {"name": "ai-sre-otel-test-sre-data"}
    for service in services.values():
        service.setdefault("labels", {})["ai-sre.lab"] = "ai-sre-otel-test"
    host_environment = {
        **environment,
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": str(PORTS["database"]),
        "PROMETHEUS_URL": f"http://127.0.0.1:{PORTS['prometheus']}",
        "OPENSEARCH_URL": f"http://127.0.0.1:{PORTS['faults']}/logs",
        "JAEGER_URL": f"http://127.0.0.1:{PORTS['faults']}/traces",
    }
    (root / "sre.env").write_text(
        "".join(f"{key}={value}\n" for key, value in host_environment.items()), encoding="utf-8"
    )
    return {"ports": PORTS, "profile": "official-minimal-with-sre", "credentials": credentials}
