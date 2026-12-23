"""Named installation identities with explicit service/environment grants."""

import argparse
import getpass
import hashlib
import json
import re
import secrets
import threading
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ai_sre_agent.safety import write_private_text


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    token_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    role: Literal["viewer", "operator", "admin"]
    services: list[str] = Field(default_factory=lambda: ["*"], min_length=1)
    environments: list[str] = Field(default_factory=lambda: ["*"], min_length=1)
    disabled: bool = False

    @model_validator(mode="after")
    def admin_scope(self):
        if self.role == "admin" and self.scoped:
            raise ValueError("Administrators require installation-wide scope")
        return self

    @property
    def scoped(self):
        return "*" not in self.services or "*" not in self.environments

    def permits(self, service, environment):
        return ("*" in self.services or service in self.services) and (
            "*" in self.environments or environment in self.environments
        )


_cache: dict = {}
_cache_lock = threading.Lock()


def load_accounts(path) -> list[Account]:
    """Parse once per file version; edits (e.g. disabling an account) apply on the next request."""
    stat = Path(path).stat()
    version = (str(path), stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        if _cache.get("version") == version:
            return _cache["accounts"]
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    accounts = [Account.model_validate(x) for x in raw]
    if len({a.name for a in accounts}) != len(accounts):
        raise ValueError("Duplicate identities")
    if len({a.token_sha256 for a in accounts}) != len(accounts):
        raise ValueError("Duplicate credentials")
    with _cache_lock:
        _cache.update(version=version, accounts=accounts)
    return accounts


def authenticate(request):
    try:
        accounts = load_accounts(request.app.state.settings.operator_accounts_file)
    except (OSError, ValueError, TypeError):
        raise HTTPException(503, "Operator accounts configuration is invalid") from None
    supplied = request.headers.get("authorization", "")
    hashed = hashlib.sha256(supplied.removeprefix("Bearer ").encode()).hexdigest()
    account = next((a for a in accounts if secrets.compare_digest(a.token_sha256, hashed)), None)
    if not supplied.startswith("Bearer ") or account is None or account.disabled:
        raise HTTPException(401, "Invalid credentials")
    return account


def check_access(request, account):
    path, method = request.url.path, request.method
    if account.role == "viewer" and method not in {"GET", "HEAD"}:
        raise HTTPException(403, "Viewer access is read-only")
    if method not in {"GET", "HEAD"} and path.startswith(("/settings/", "/remediation/")):
        if account.role != "admin":
            raise HTTPException(403, "Administrator access required")
    if not account.scoped:
        return
    if path in {
        "/auth/me",
        "/incidents",
        "/console/incidents",
        "/console/dependencies",
        "/console/overview",
        "/console/status",
        "/console/services",
        "/console/audit",
    }:
        if method == "GET":
            return
        if path == "/incidents" and method == "POST":
            try:
                body = json.loads(request._body)
            except (ValueError, AttributeError):
                raise HTTPException(422, "Invalid incident body") from None
            if not isinstance(body, dict):
                raise HTTPException(422, "Invalid incident body")
            if account.permits(
                body.get("service", "demo-service"), body.get("environment", "local")
            ):
                return
    incident = re.fullmatch(
        r"/incidents/([1-9][0-9]*)(?:/(?:timeline|investigations|status))?", path
    )
    investigation = re.fullmatch(
        r"/investigations/([a-fA-F0-9-]{36})(?:/(?:report|evidence|reviews|review|decisions|decision|cancel|archive))?",
        path,
    )
    row = None
    with request.app.state.pool.connection() as conn:
        if incident:
            row = conn.execute(
                "SELECT service,environment FROM incidents WHERE id=%s", (int(incident[1]),)
            ).fetchone()
        elif investigation:
            from uuid import UUID

            try:
                run_id = UUID(investigation[1])
            except ValueError:
                raise HTTPException(404, "Record not found") from None
            row = conn.execute(
                "SELECT i.service,i.environment FROM incidents i JOIN investigations r "
                "ON r.incident_id=i.id WHERE r.id=%s",
                (run_id,),
            ).fetchone()
        else:
            raise HTTPException(403, "This installation-wide operation requires unscoped access")
    if not row or not account.permits(*row):
        raise HTTPException(404, "Record not found")


def scope_conditions(request, prefix=""):
    account = getattr(request.state, "account", None)
    clauses, params = [], []
    if account:
        for column, values in (
            ("service", account.services),
            ("environment", account.environments),
        ):
            if "*" not in values:
                clauses.append(f"{prefix}{column}=ANY(%s)")
                params.append(values)
    return clauses, params


def main():
    parser = argparse.ArgumentParser(
        description="Provision a named local account; password is prompted privately"
    )
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", choices=["viewer", "operator", "admin"], default="operator")
    parser.add_argument("--services", nargs="+", default=["*"])
    parser.add_argument("--environments", nargs="+", default=["*"])
    parser.add_argument("--accounts", default=".demo/operator-accounts.json")
    parser.add_argument("--console-users", default=".demo/console-users.json")
    args = parser.parse_args()
    password = getpass.getpass("New console password (at least 12 characters): ")
    if len(password) < 12 or password != getpass.getpass("Repeat password: "):
        parser.error("Passwords must match and contain at least 12 characters")
    token, salt = secrets.token_urlsafe(48), secrets.token_hex(16)
    hashed = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=64
    ).hex()
    account = Account(
        name=args.name,
        role=args.role,
        services=args.services,
        environments=args.environments,
        token_sha256=hashlib.sha256(token.encode()).hexdigest(),
    )
    destinations = [Path(args.accounts).resolve(), Path(args.console_users).resolve()]
    if destinations[0] == destinations[1]:
        parser.error("API and console accounts require separate files")
    for path, item in zip(
        destinations,
        [
            account.model_dump(),
            {
                "name": args.name,
                "password_hash": f"scrypt${salt}${hashed}",
                "api_token": token,
            },
        ],
    ):
        rows = json.loads(path.read_text()) if path.exists() else []
        rows = [x for x in rows if x["name"] != args.name] + [item]
        write_private_text(path, json.dumps(rows, indent=2))
    print(
        "Account provisioned. Mount accounts on the API and console-users on the console; keep both private."
    )


if __name__ == "__main__":
    main()
