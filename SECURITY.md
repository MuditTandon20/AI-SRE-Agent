# Security reporting

This is development software. Static bearer tokens separate operator, webhook, approver and executor roles; the local fixture demo may run without tokens. Named-user RBAC, production identity integration and deployment hardening remain release gates. Use trusted local environments and synthetic data while evaluating it.

Do not post credentials, sensitive logs, exploit details or private incident data in public issues. Use the repository's Security tab to report a vulnerability privately if private reporting is enabled. If that option is unavailable, open an issue requesting a private reporting channel without disclosing vulnerability details. No response-time guarantee is offered at this stage.

## Known dependency risk

`orjson` 3.13.0 has four published memory-safety and key-confusion bugs (PYSEC-2026-4403 to 4406) and no fixed release as of 22 December 2026. LangGraph's packages install it. This application does not use it: the test suite fails if any tested code calls it. Setting LangSmith tracing variables would start using it, so do not. Update when a fix is published, then remove the exceptions in `.github/workflows/security.yml`.

Never give the agent production write credentials. See [the project plan](PROJECT_PLAN.md) for the future approval/execution boundary.
