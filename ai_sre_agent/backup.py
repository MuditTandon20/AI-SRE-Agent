"""Snapshot backup and restore rehearsal into a new, disposable database."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from ai_sre_agent.config import Settings
from ai_sre_agent.migrate import check_schema


def fingerprints(conn):
    tables = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname=current_schema() ORDER BY tablename"
    ).fetchall()
    result = {}
    for (name,) in tables:
        checksum, count = hashlib.sha256(), 0
        with conn.cursor(name="verify_" + uuid4().hex) as cur:
            cur.execute(
                sql.SQL(
                    "SELECT row_to_json(t)::text FROM {} t ORDER BY row_to_json(t)::text"
                ).format(sql.Identifier(name))
            )
            for (row,) in cur:
                encoded = row.encode()
                checksum.update(str(len(encoded)).encode() + b":" + encoded)
                count += 1
        result[name] = {"rows": count, "sha256": checksum.hexdigest()}
    return result


def rehearse(settings, container, dump_path):
    """The container must host the configured database and matching PostgreSQL tools."""
    target = "ai_sre_restore_" + uuid4().hex
    source = settings.connection_kwargs()
    # Normalize textual representations identically on source and restored connections.
    source["options"] += " -c timezone=UTC -c datestyle=ISO,YMD"
    created = False
    dump_path = Path(dump_path).resolve()
    dump_path.parent.mkdir(parents=True, exist_ok=True)
    if dump_path.exists():
        raise ValueError("Choose a new backup path; existing files are preserved")
    try:
        with psycopg.connect(**source) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            check_schema(conn)
            snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
            expected = fingerprints(conn)
            with dump_path.open("xb") as output:
                completed = subprocess.run(
                    [
                        "docker",
                        "exec",
                        container,
                        "pg_dump",
                        "-U",
                        settings.postgres_user,
                        "-d",
                        settings.postgres_db,
                        "--format=custom",
                        "--no-owner",
                        "--no-acl",
                        "--snapshot",
                        snapshot,
                    ],
                    stdout=output,
                    stderr=subprocess.PIPE,
                    timeout=300,
                )
            dump_path.chmod(0o600)
            if completed.returncode:
                raise RuntimeError(
                    "Snapshot dump failed; check container/database/tool compatibility"
                )
        with psycopg.connect(**source, autocommit=True) as admin:
            admin.execute(
                sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(target))
            )
            created = True
        with dump_path.open("rb") as backup:
            restored = subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    container,
                    "pg_restore",
                    "-U",
                    settings.postgres_user,
                    "-d",
                    target,
                    "--exit-on-error",
                    "--no-owner",
                    "--no-acl",
                ],
                stdin=backup,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=300,
            )
        if restored.returncode:
            raise RuntimeError("Restore failed; source database was not modified")
        with psycopg.connect(**{**source, "dbname": target}) as conn:
            check_schema(conn)
            actual = fingerprints(conn)
        if actual != expected:
            raise RuntimeError("Restored table contents differ from the exported snapshot")
        return {
            "status": "passed",
            "tables": actual,
            "backup": str(dump_path),
            "restore_target": target,
            "source_modified": False,
        }
    finally:
        # Explicit guard (not assert, which `python -O` strips) before a destructive DROP.
        if created and target.startswith("ai_sre_restore_") and len(target) == 47:
            with psycopg.connect(**source, autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(target)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", required=True)
    parser.add_argument(
        "--backup", type=Path, default=Path(".demo/backups") / (uuid4().hex + ".dump")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/restore-verification.json"))
    args = parser.parse_args()
    try:
        result = rehearse(Settings.from_env(), args.container, args.backup)
    except (OSError, ValueError, RuntimeError, psycopg.Error, subprocess.TimeoutExpired) as exc:
        parser.exit(
            1,
            f"Backup rehearsal failed ({type(exc).__name__}); inspect private database/tool configuration.\n",
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        "Backup restored successfully; schema and every table fingerprint match. Disposable restore database removed."
    )


if __name__ == "__main__":
    main()
