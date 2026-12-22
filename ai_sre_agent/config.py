"""Explicit configuration; imports never open database connections."""

import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, model_validator


class ConfigurationError(ValueError):
    """Invalid configuration, with input values excluded from the error."""


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    postgres_db: str = Field(min_length=1)
    postgres_user: str = Field(min_length=1)
    postgres_password: SecretStr = Field(min_length=1)
    postgres_host: str = Field(default="localhost", min_length=1)
    postgres_port: int = Field(default=5433, ge=1, le=65535)
    database_timeout_seconds: int = Field(default=3, ge=1, le=30)
    database_startup_timeout_seconds: int = Field(default=10, ge=1, le=60)
    database_statement_timeout_ms: int = Field(default=5000, ge=100, le=60000)
    api_token: SecretStr | None = None
    approver_token: SecretStr | None = None
    webhook_token: SecretStr | None = None
    # "provided" is set per job for hosted workspaces, whose evidence arrives with each alert.
    execution_mode: Literal["fixture", "live", "provided"] = "fixture"
    llm_provider: Literal[
        "deterministic", "openai", "groq", "ollama", "vllm", "custom_endpoint"
    ] = "deterministic"
    inference_url: str | None = None
    inference_api_key: SecretStr | None = None
    provider_requests_per_minute: int = Field(default=30, ge=1, le=10000)
    operator_accounts_file: str | None = None
    openai_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    openai_model: str = "gpt-6.1-sol"
    openai_reasoning_effort: Literal["low", "medium", "high"] | None = None
    # OpenAI and Groq only: the model chooses each evidence tool instead of a fixed collection pass.
    llm_agent_loop: bool = False
    llm_input_usd_per_mtok: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_output_usd_per_mtok: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_daily_usd_cap: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    llm_total_usd_cap: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    # For free plans limited by requests a day rather than by price.
    llm_daily_call_cap: int | None = Field(default=None, ge=0, le=100000)
    # Anonymous read-only fixture demo; refuses to start with anything riskier configured.
    public_demo: bool = False
    demo_replay_minutes: int = Field(default=60, ge=5, le=1440)
    # "scheduled": a cron job runs the demo, and the API itself is reachable from the internet.
    demo_runner: Literal["service", "scheduled"] = "service"
    # Invited developers get private workspaces next to the public demo (needs PUBLIC_DEMO).
    hosted_workspaces: bool = False
    # Base64 of 32 random bytes; encrypts each workspace's own model key. Never stored.
    data_key: SecretStr | None = None
    # Lets anyone create a Free workspace, up to a daily number; otherwise invites only.
    open_signup: bool = False
    signups_per_day: int = Field(default=25, ge=1, le=10000)
    # Paid plans (billing.py) stay off until all five are set.
    razorpay_key_id: str | None = Field(default=None, pattern=r"^rzp_(test|live)_[A-Za-z0-9]+$")
    razorpay_key_secret: SecretStr | None = None
    razorpay_webhook_secret: SecretStr | None = None
    razorpay_plan_pro: str | None = Field(default=None, pattern=r"^plan_[A-Za-z0-9]+$")
    razorpay_plan_team: str | None = Field(default=None, pattern=r"^plan_[A-Za-z0-9]+$")
    # Set per workspace job from its plan, not from the environment.
    workspace_runs_per_month: int | None = Field(default=None, ge=1)
    workspace_alerts_per_hour: int = Field(default=30, ge=1, le=10000)
    workspace_runs_per_day: int = Field(default=20, ge=1, le=10000)
    workspace_max_incidents: int = Field(default=500, ge=1, le=100000)
    workspace_retention_days: int = Field(default=30, ge=1, le=3650)
    prometheus_url: str = "http://localhost:9090"
    prometheus_profile: Literal["synthetic", "otel_demo"] = "synthetic"
    loki_url: str = "http://localhost:3100"
    tempo_url: str | None = None
    logs_backend: Literal["loki", "opensearch"] = "loki"
    traces_backend: Literal["tempo", "jaeger"] = "tempo"
    opensearch_url: str | None = None
    jaeger_url: str | None = None
    github_repository: str | None = None
    github_token: SecretStr | None = None
    connector_timeout_seconds: int = Field(default=10, ge=1, le=30)
    model_timeout_seconds: int = Field(default=60, ge=1, le=300)
    max_response_bytes: int = Field(default=65536, ge=1024, le=1048576)
    max_query_minutes: int = Field(default=15, ge=1, le=60)
    investigation_seconds: int = Field(default=120, ge=10, le=600)
    max_tool_calls: int = Field(default=10, ge=1, le=30)
    max_model_calls: int = Field(default=4, ge=1, le=10)
    max_input_chars: int = Field(default=48000, ge=1000, le=100000)
    max_output_tokens: int = Field(default=2000, ge=256, le=8000)
    worker_poll_seconds: float = Field(default=1, ge=0.1, le=60)
    max_job_attempts: int = Field(default=3, ge=1, le=5)
    queue_limit: int = Field(default=100, ge=1, le=10000)
    notification_mode: Literal["disabled", "fixture", "live"] = "disabled"
    delivery_token: SecretStr | None = None
    ses_min_severity: Literal["SEV1", "SEV2", "SEV3"] = "SEV3"
    slack_min_severity: Literal["SEV1", "SEV2", "SEV3"] = "SEV3"
    slack_mcp_url: str | None = None
    slack_mcp_token: SecretStr | None = None
    slack_channel: str | None = None
    slack_tool_name: str = "slack_send_message"
    ses_region: str = "us-east-1"
    ses_sender: str | None = None
    ses_recipient: str | None = None
    runbooks_path: str | None = None
    retention_days: int = Field(default=30, ge=1, le=3650)
    executor_url: str | None = None
    executor_token: SecretStr | None = None
    remediation_enabled: bool = False
    decision_provider: Literal["disabled", "rules", "jev"] = "disabled"
    typesafe_api_key: SecretStr | None = None
    jev_model: str = "jev-latest"
    kubernetes_url: str | None = None
    kubernetes_token: SecretStr | None = None
    kubernetes_namespace: str = Field(default="default", pattern=r"^[a-z0-9-]{1,63}$")
    kubernetes_ca_file: str | None = None
    postgres_sslmode: Literal[
        "disable", "allow", "prefer", "require", "verify-ca", "verify-full"
    ] = "prefer"
    # A CA file, or "certifi" for the bundled public CAs that hosted databases use.
    postgres_sslrootcert: str | None = None
    otel_enabled: bool = False

    @model_validator(mode="after")
    def safe_combinations(self):
        prices = (self.llm_input_usd_per_mtok, self.llm_output_usd_per_mtok)
        caps = (self.llm_daily_usd_cap, self.llm_total_usd_cap)
        if any(x is not None for x in caps) and None in prices:
            raise ValueError(
                "Spending caps require LLM_INPUT_USD_PER_MTOK and LLM_OUTPUT_USD_PER_MTOK"
            )
        if self.llm_agent_loop and self.llm_provider not in {"openai", "groq", "deterministic"}:
            raise ValueError("LLM_AGENT_LOOP supports LLM_PROVIDER openai or groq only")
        if self.execution_mode == "provided":
            raise ValueError("EXECUTION_MODE=provided is chosen per workspace job, not configured")
        if self.hosted_workspaces:
            if not self.public_demo:
                raise ValueError("HOSTED_WORKSPACES requires PUBLIC_DEMO=true")
            from ai_sre_agent.secrets_box import check_key

            check_key(self.data_key)
        billing = [
            self.razorpay_key_id,
            self.razorpay_key_secret,
            self.razorpay_webhook_secret,
            self.razorpay_plan_pro,
            self.razorpay_plan_team,
        ]
        if any(billing) and not all(billing):
            raise ValueError("Paid plans need all five RAZORPAY_* settings, or none")
        if (self.open_signup or any(billing)) and not self.hosted_workspaces:
            raise ValueError("OPEN_SIGNUP and RAZORPAY_* require HOSTED_WORKSPACES=true")
        if not self.public_demo:
            return self
        if self.execution_mode != "fixture":
            raise ValueError("PUBLIC_DEMO requires EXECUTION_MODE=fixture")
        if self.llm_provider not in {"openai", "groq", "deterministic"}:
            raise ValueError("PUBLIC_DEMO supports LLM_PROVIDER openai, groq or deterministic")
        if self.llm_provider == "groq" and self.llm_daily_call_cap is None:
            raise ValueError("PUBLIC_DEMO requires LLM_DAILY_CALL_CAP with LLM_PROVIDER=groq")
        if self.llm_provider == "openai" and None in caps:
            raise ValueError("PUBLIC_DEMO requires LLM_DAILY_USD_CAP and LLM_TOTAL_USD_CAP")
        if not self.api_token:
            raise ValueError("PUBLIC_DEMO requires API_TOKEN between the console and the API")
        if self.remediation_enabled or self.executor_url or self.executor_token:
            raise ValueError("PUBLIC_DEMO requires the executor and remediation to be off")
        if self.notification_mode != "disabled" or self.decision_provider == "jev":
            raise ValueError("PUBLIC_DEMO allows no external notifications or decision provider")
        risky = (
            "github_token",
            "kubernetes_token",
            "kubernetes_url",
            "slack_mcp_token",
            "typesafe_api_key",
            "approver_token",
            "delivery_token",
            "operator_accounts_file",
        )
        present = [name.upper() for name in risky if getattr(self, name)]
        if present:
            raise ValueError("PUBLIC_DEMO must run without: " + ", ".join(present))
        return self

    @classmethod
    def from_env(cls, env_file: str | Path | None = ".env") -> "Settings":
        values = dotenv_values(env_file) if env_file is not None else {}
        values.update(os.environ)
        fields = {name: values[name.upper()] for name in cls.model_fields if name.upper() in values}
        try:
            return cls.model_validate(fields)
        except ValidationError as exc:
            details = "; ".join(
                f"{error['loc'][0].upper() if error['loc'] else 'SETTINGS'}: {error['msg']}"
                for error in exc.errors()
            )
            raise ConfigurationError(f"Invalid configuration: {details}") from None

    def connection_kwargs(self) -> dict:
        root = self.postgres_sslrootcert
        if root == "certifi":
            import certifi

            root = certifi.where()
        return {
            **({"sslrootcert": root} if root else {}),
            "host": self.postgres_host,
            "port": self.postgres_port,
            "dbname": self.postgres_db,
            "user": self.postgres_user,
            "password": self.postgres_password.get_secret_value(),
            "connect_timeout": self.database_timeout_seconds,
            "sslmode": self.postgres_sslmode,
            "options": f"-c statement_timeout={self.database_statement_timeout_ms}",
        }
