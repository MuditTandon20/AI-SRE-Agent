"""Prepare a Neon database for the public demo and write the settings each host needs.

    python scripts/setup_neon.py

Uses the connection string that neon env pull wrote to .env, or asks for it without
displaying it. Then it applies the migrations, creates the logins (the API's, limited by
row-level security to one workspace per request, and the scheduled runner's, limited to the
public demo) and writes three files to .ai-sre-demo in your home folder. Safe to rerun:
existing passwords and keys are kept.
"""

import base64
import secrets
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from hidden_input import ask
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_sre_agent.config import Settings  # noqa: E402
from ai_sre_agent.migrate import apply_migrations, check_schema  # noqa: E402

OUTPUT = Path.home() / ".ai-sre-demo"
MODEL = {
    "PUBLIC_DEMO": "true",
    "DEMO_RUNNER": "scheduled",
    "DEMO_REPLAY_MINUTES": "180",
    "LLM_PROVIDER": "groq",
    "LLM_AGENT_LOOP": "true",
    "LLM_DAILY_CALL_CAP": "90",
    "OPENAI_MODEL": "openai/gpt-oss-20b",
    "HOSTED_WORKSPACES": "true",
    # Investigations run inside the request's function, after the reply.
    "INVESTIGATION_SECONDS": "120",
}


def write(name, values):
    path = OUTPUT / name
    path.touch(mode=0o600)
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
    return path


def owner_settings(url):
    try:
        parts = conninfo_to_dict(url)
        host = parts["host"].replace("-pooler.", ".")  # The pooler rejects session options.
        return Settings(
            postgres_host=host,
            postgres_port=int(parts.get("port") or 5432),
            postgres_db=parts["dbname"],
            postgres_user=parts["user"],
            postgres_password=parts["password"],
            postgres_sslmode="disable" if host in {"localhost", "127.0.0.1"} else "verify-full",
            postgres_sslrootcert="certifi",
            database_timeout_seconds=30,
            database_statement_timeout_ms=60000,
        )
    except (KeyError, ValueError, psycopg.Error):
        raise SystemExit("That is not a complete postgresql:// connection string.") from None


def prepare(conn, passwords):
    """Migrate, then create the demo logins. Grant lists are shared with the VM deployment."""
    apply_migrations(conn)
    existing = {row[0] for row in conn.execute("SELECT rolname FROM pg_roles")}
    for role in ("demo_api", "demo_worker", "demo_seed", "demo_runner", "app_tenant"):
        if role not in existing:
            conn.execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(role)))
    for role, password in passwords.items():
        conn.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
    conn.execute("ALTER ROLE demo_api SET default_transaction_read_only = on")
    conn.execute((ROOT / "infra/public/grants.sql").read_text(encoding="utf-8"))
    conn.execute("GRANT demo_worker, demo_seed TO demo_runner")
    conn.execute("GRANT sre_tenant TO app_tenant")
    conn.commit()


def main():
    OUTPUT.mkdir(mode=0o700, exist_ok=True)
    saved = dotenv_values(OUTPUT / "neon.env")
    pulled = dotenv_values(ROOT / ".env")
    url = pulled.get("DATABASE_URL_UNPOOLED") or pulled.get("DATABASE_URL")
    url = url or saved.get("OWNER_URL")
    url = url or ask(
        "Neon connection string",
        r"postgres(ql)?://[^\s'\"]+:[^\s'\"]+@[^\s'\"]+/[^\s'\"]+",
        "postgresql://user:password@host/database",
    )
    owner = owner_settings(url)
    saved = {
        "OWNER_URL": url,
        **{
            name: saved.get(name) or secrets.token_hex(32)
            for name in (
                "API_TOKEN",
                "DB_API_PASSWORD",
                "DB_RUNNER_PASSWORD",
                "DB_TENANT_PASSWORD",
                "SESSION_SECRET",
            )
        },
        "DATA_KEY": saved.get("DATA_KEY") or base64.b64encode(secrets.token_bytes(32)).decode(),
    }
    try:
        with psycopg.connect(**owner.connection_kwargs()) as conn:
            prepare(
                conn,
                {
                    "demo_api": saved["DB_API_PASSWORD"],
                    "demo_runner": saved["DB_RUNNER_PASSWORD"],
                    "app_tenant": saved["DB_TENANT_PASSWORD"],
                },
            )
        api = owner.model_copy(
            update={
                "postgres_user": "app_tenant",
                "postgres_password": type(owner.postgres_password)(saved["DB_TENANT_PASSWORD"]),
            }
        )
        with psycopg.connect(**api.connection_kwargs()) as conn:
            check_schema(conn)
    except psycopg.Error as exc:
        # Driver messages can contain the host and user, but never the password.
        raise SystemExit(f"Database setup failed ({type(exc).__name__}): {exc}") from None
    write("neon.env", saved)
    database = {
        "POSTGRES_HOST": owner.postgres_host,
        "POSTGRES_PORT": owner.postgres_port,
        "POSTGRES_DB": owner.postgres_db,
        "POSTGRES_SSLMODE": owner.postgres_sslmode,
        "POSTGRES_SSLROOTCERT": "certifi",
        "DATABASE_TIMEOUT_SECONDS": "10",
        "DATABASE_STARTUP_TIMEOUT_SECONDS": "30",
    }
    files = [
        write(
            "vercel-api.env",
            {
                **MODEL,
                **database,
                "POSTGRES_USER": "app_tenant",
                "POSTGRES_PASSWORD": saved["DB_TENANT_PASSWORD"],
                "API_TOKEN": saved["API_TOKEN"],
                "DATA_KEY": saved["DATA_KEY"],
            },
        ),
        write(
            "vercel-web.env",
            {
                "PUBLIC_DEMO": "true",
                "HOSTED_WORKSPACES": "true",
                "API_TOKEN": saved["API_TOKEN"],
                "SESSION_SECRET": saved["SESSION_SECRET"],
            },
        ),
        write(
            "github-secrets.env",
            {
                "DEMO_DB_HOST": owner.postgres_host,
                "DEMO_DB_NAME": owner.postgres_db,
                "DEMO_DB_PASSWORD": saved["DB_RUNNER_PASSWORD"],
            },
        ),
    ]
    print("Database ready: migrations applied and the API login works.")
    print("Settings written to:")
    for path in files:
        print(f"  {path}")


if __name__ == "__main__":
    main()
