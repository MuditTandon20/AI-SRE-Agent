import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

_USAGE_COUNTERS = {
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cached_tokens",
    "reasoning_tokens",
    "prompt_tokens",
    "completion_tokens",
    "audio_tokens",
    "accepted_prediction_tokens",
    "rejected_prediction_tokens",
}
_USAGE_DETAILS = {
    "input_tokens_details",
    "output_tokens_details",
    "prompt_tokens_details",
    "completion_tokens_details",
}


def _usage_metadata(key, value):
    name = str(key).lower()
    return (name in _USAGE_COUNTERS and type(value) is int and value >= 0) or (
        name in _USAGE_DETAILS and isinstance(value, dict)
    )


def redact(value):
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]"
            if re.search(r"password|secret|token|authorization|api.?key", str(k), re.I)
            and not _usage_metadata(k, v)
            else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(x) for x in value]
    if not isinstance(value, str):
        return value
    value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", value)
    value = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}", "[REDACTED]", value)
    value = re.sub(r"\bAKIA[A-Z0-9]{16}\b", "[REDACTED]", value)
    value = re.sub(
        r"(?i)(password|secret|token|api[_-]?key)([\"']?\s*[:=]\s*[\"']?)[^\s,;\"']+",
        r"\1\2[REDACTED]",
        value,
    )
    value = re.sub(r"(https?://)[^/@\s]+:[^/@\s]+@", r"\1[REDACTED]@", value)
    return value


def write_private_text(path, text: str) -> None:
    """Create/replace a secrets file that is owner-only from its first byte (POSIX)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    try:
        path.chmod(0o600)  # Tighten a pre-existing file; best effort on Windows.
    except OSError:
        pass


def digest(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def configured_url(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Connector requires an HTTP(S) URL without embedded credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("Connector base URL cannot contain query or fragment")
    return url.rstrip("/")


def authorize(request: Request, role: str = "api") -> str:
    settings = request.app.state.settings
    if role == "api" and settings.operator_accounts_file:
        from ai_sre_agent.accounts import authenticate, check_access

        if not hasattr(request.state, "account"):
            account = authenticate(request)
            check_access(request, account)
            request.state.account = account
        return request.state.account.name
    configured = getattr(
        settings,
        {
            "api": "api_token",
            "webhook": "webhook_token",
            "approver": "approver_token",
            "delivery": "delivery_token",
        }[role],
    )
    # Read-only local fixture demo can be started without a token.
    if configured is None:
        if role in {"approver", "delivery"} or settings.execution_mode == "live":
            raise HTTPException(503, f"{role} authentication is not configured")
        return "local-demo"
    supplied = request.headers.get("authorization", "")
    if not secrets.compare_digest(supplied, "Bearer " + configured.get_secret_value()):
        raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Bearer"})
    return {
        "api": "operator",
        "webhook": "alertmanager",
        "approver": "approver",
        "delivery": "delivery-relay",
    }[role]


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Budget:
    seconds: float
    max_tools: int
    max_models: int
    usage: dict = field(default_factory=dict)
    started: float = field(default_factory=time.monotonic)

    def remaining(self):
        left = self.seconds - (time.monotonic() - self.started)
        if left <= 0:
            raise BudgetExceeded("Investigation deadline exceeded")
        return left

    def consume(self, kind: str):
        self.remaining()
        key, limit = (
            ("tool_calls", self.max_tools) if kind == "tool" else ("model_calls", self.max_models)
        )
        if self.usage.get(key, 0) >= limit:
            raise BudgetExceeded(f"{kind} call budget exceeded")
        self.usage[key] = self.usage.get(key, 0) + 1
