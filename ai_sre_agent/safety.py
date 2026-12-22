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


PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,30}PRIVATE KEY-----|\Z)", re.S
)
# Credentials recognisable by shape alone, wherever they appear in a log line.
KNOWN_KEYS = re.compile(
    r"\b(?:"
    r"sk-[A-Za-z0-9_-]{8,}"  # OpenAI, Anthropic
    r"|gsk_[A-Za-z0-9]{20,}"  # Groq
    r"|sre_[A-Za-z0-9_-]{30,}"  # this product's ingest keys
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{16,}"
    r"|xox[abeoprs]-[A-Za-z0-9-]{10,}"  # Slack
    r"|(?:sk|rk|pk|rzp)_(?:live|test)_[A-Za-z0-9]{10,}"  # Stripe, Razorpay
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|AIza[A-Za-z0-9_-]{30,}"  # Google
    r"|npg_[A-Za-z0-9]{8,}"  # Neon
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]*"  # JWT
    r")"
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
    value = PRIVATE_KEY.sub("[REDACTED]", value)
    value = re.sub(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}", r"\1 [REDACTED]", value)
    value = KNOWN_KEYS.sub("[REDACTED]", value)
    value = re.sub(
        r"(?i)((?:password|passwd|secret|token|api[_-]?key|access[_-]?key)(?:[_-]?key)?)"
        r"([\"']?\s*[:=]\s*[\"']?)[^\s,;\"']+",
        r"\1\2[REDACTED]",
        value,
    )
    # Connection strings of any kind, including redis://:password@host.
    value = re.sub(r"\b([a-z][a-z0-9+.-]{1,20}://)[^/@\s:]*:[^/@\s]+@", r"\1[REDACTED]@", value)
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
