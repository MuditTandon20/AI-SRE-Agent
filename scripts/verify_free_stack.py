"""Free isolated acceptance: real browser -> console -> API -> worker -> PostgreSQL.

Requires the Python dev environment, Docker, a built web console and Playwright browser.
Uses a generated container and private temporary credentials. No paid provider or delivery.
"""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg

from ai_sre_agent.backup import rehearse
from ai_sre_agent.benchmarks import import_artifact
from ai_sre_agent.config import Settings
from ai_sre_agent.evaluate import evaluate
from ai_sre_agent.migrate import apply_migrations

ROOT = Path(__file__).resolve().parents[1]


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url, process, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Service exited; inspect private verification logs")
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError("Service readiness deadline exceeded")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record-demo", action="store_true", help="Record a narrated-caption browser walkthrough"
    )
    args = parser.parse_args()
    container = "ai-sre-verify-" + uuid4().hex
    private = ROOT / ".demo" / container
    private.mkdir(parents=True)
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    db_password, api_token, login_password = (secrets.token_urlsafe(32) for _ in range(3))
    db_port, api_port, web_port = port(), port(), port()
    name, salt = "acceptance-admin", secrets.token_hex(16)
    password_hash = hashlib.scrypt(
        login_password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=64
    ).hex()
    api_accounts = private / "accounts.json"
    console_users = private / "console-users.json"
    api_accounts.write_text(
        json.dumps(
            [
                {
                    "name": name,
                    "role": "admin",
                    "services": ["*"],
                    "environments": ["*"],
                    "token_sha256": hashlib.sha256(api_token.encode()).hexdigest(),
                }
            ]
        )
    )
    console_users.write_text(
        json.dumps(
            [
                {
                    "name": name,
                    "api_token": api_token,
                    "password_hash": f"scrypt${salt}${password_hash}",
                }
            ]
        )
    )
    for path in (api_accounts, console_users):
        path.chmod(0o600)
    env = {
        **os.environ,
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": str(db_port),
        "POSTGRES_USER": "postgres",
        "POSTGRES_DB": "acceptance",
        "POSTGRES_PASSWORD": db_password,
        "POSTGRES_SSLMODE": "disable",
        "EXECUTION_MODE": "fixture",
        "LLM_PROVIDER": "deterministic",
        "DECISION_PROVIDER": "disabled",
        "NOTIFICATION_MODE": "fixture",
        "REMEDIATION_ENABLED": "false",
        "OPERATOR_ACCOUNTS_FILE": str(api_accounts),
        "CONSOLE_USERS_FILE": str(console_users),
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "CONSOLE_ORIGIN": f"http://127.0.0.1:{web_port}",
        "API_BASE_URL": f"http://127.0.0.1:{api_port}",
        "WORKER_HEARTBEAT_FILE": str(private / "heartbeat"),
        "SRE_LIVE_BASE_URL": f"http://127.0.0.1:{web_port}",
        "SRE_LIVE_USERNAME": name,
        "SRE_LIVE_PASSWORD": login_password,
        "NEXT_TELEMETRY_DISABLED": "1",
        "COOKIE_SECURE": "false",
        "SRE_RECORD_DEMO": "1" if args.record_demo else "0",
    }
    settings = Settings(
        postgres_host="127.0.0.1",
        postgres_port=db_port,
        postgres_db="acceptance",
        postgres_user="postgres",
        postgres_password=db_password,
        postgres_sslmode="disable",
    )
    processes, logs, created = [], [], False
    result = {"status": "failed", "paid_services_used": False}
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                container,
                "-p",
                f"127.0.0.1:{db_port}:5432",
                "-e",
                "POSTGRES_PASSWORD=" + db_password,
                "-e",
                "POSTGRES_DB=acceptance",
                "postgres:16.6",
            ],
            check=True,
            capture_output=True,
        )
        created = True
        for attempt in range(60):
            try:
                with psycopg.connect(**settings.connection_kwargs()) as conn:
                    apply_migrations(conn)
                break
            except psycopg.OperationalError:
                if attempt == 59:
                    raise
                time.sleep(0.5)
        benchmark = artifacts / "free-baseline.json"
        benchmark.write_text(json.dumps(evaluate(settings), indent=2))
        with psycopg.connect(**settings.connection_kwargs()) as conn:
            import_artifact(conn, benchmark)

        def start(label, command, cwd):
            log = (private / (label + ".log")).open("w", encoding="utf-8")
            logs.append(log)
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            processes.append(process)
            return process

        api = start(
            "api",
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
            ],
            ROOT,
        )
        wait_http(env["API_BASE_URL"] + "/ready", api)
        start("worker", [sys.executable, "-m", "ai_sre_agent.worker"], ROOT)
        standalone = ROOT / "web/.next/standalone"
        shutil.copytree(ROOT / "web/.next/static", standalone / ".next/static", dirs_exist_ok=True)
        if (ROOT / "web/public").exists():
            shutil.copytree(ROOT / "web/public", standalone / "public", dirs_exist_ok=True)
        env["HOSTNAME"], env["PORT"] = "127.0.0.1", str(web_port)
        web = start(
            "console",
            [
                "node",
                str(standalone / "server.js"),
            ],
            ROOT / "web",
        )
        wait_http(env["SRE_LIVE_BASE_URL"] + "/login", web)
        browser = subprocess.run(
            [
                "node",
                "node_modules/@playwright/test/cli.js",
                "test",
                "--config",
                "playwright.live.config.ts",
            ],
            cwd=ROOT / "web",
            env=env,
            capture_output=True,
            text=True,
            timeout=360 if args.record_demo else 180,
        )
        (private / "browser.log").write_text(browser.stdout + browser.stderr, encoding="utf-8")
        if browser.returncode:
            raise RuntimeError("Live browser acceptance failed; inspect private browser.log")
        result["browser_api_worker_database"] = "passed"
        if args.record_demo:
            result["demo_video"] = "artifacts/portfolio-demo.webm"
        load = subprocess.run(
            [
                sys.executable,
                "scripts/load_test.py",
                "--url",
                env["API_BASE_URL"],
                "--requests",
                "1000",
                "--concurrency",
                "8",
            ],
            cwd=ROOT,
            env={**env, "API_TOKEN": api_token},
            capture_output=True,
            text=True,
            timeout=180,
            check=True,
        )
        result["read_load"] = json.loads(load.stdout)
        if result["read_load"]["successes"] != 1000:
            raise RuntimeError("Local read load test did not complete every request successfully")
        # Verify schema ownership and executor isolation in this disposable cluster.
        with psycopg.connect(**settings.connection_kwargs()) as conn:
            conn.execute((ROOT / "infra/postgres/runtime-grants.sql").read_text())
            for role in ("ai_sre_api", "ai_sre_worker", "ai_sre_executor"):
                with conn.transaction():
                    from psycopg import sql

                    conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
                    conn.execute("SELECT count(*) FROM incidents").fetchone()
                    can_create = conn.execute(
                        "SELECT has_schema_privilege(current_user,'public','CREATE')"
                    ).fetchone()[0]
                    if can_create:
                        raise RuntimeError("Runtime role unexpectedly owns schema creation")
                    if role == "ai_sre_worker":
                        can_execute = conn.execute(
                            "SELECT has_table_privilege(current_user,'remediation_proposals','UPDATE')"
                        ).fetchone()[0]
                        if can_execute:
                            raise RuntimeError("Worker unexpectedly has executor write privileges")
                    conn.execute("RESET ROLE")
            result["database_role_separation"] = "passed"
        result["backup_restore"] = rehearse(settings, container, private / "backup.dump")["status"]
        result["status"] = "passed"
        print(
            "Free acceptance passed: named browser login, actual worker report/review, benchmark views and snapshot restore."
        )
    finally:
        for process in reversed(processes):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for log in logs:
            log.close()
        if created:
            assert container.startswith("ai-sre-verify-") and len(container) == 46
            database_log = subprocess.run(
                ["docker", "logs", container], capture_output=True, text=True, timeout=30
            )
            (private / "database.log").write_text(
                database_log.stdout + database_log.stderr, encoding="utf-8"
            )
            subprocess.run(["docker", "rm", "-f", container], check=True, capture_output=True)
        result["private_logs"] = str(private)
        (artifacts / "free-stack-verification.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
