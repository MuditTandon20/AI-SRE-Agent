"""Database-clock request admission shared by API diagnostics and workers."""

from ai_sre_agent.safety import BudgetExceeded


def reserve_provider(cur, provider, limit):
    row = cur.execute(
        "INSERT INTO provider_rate_windows(provider,window_started_at,requests) "
        "VALUES (%s,clock_timestamp(),1) ON CONFLICT(workspace_id,provider) DO UPDATE SET "
        "window_started_at=CASE WHEN provider_rate_windows.window_started_at "
        "<=clock_timestamp()-interval '1 minute' THEN clock_timestamp() "
        "ELSE provider_rate_windows.window_started_at END, "
        "requests=CASE WHEN provider_rate_windows.window_started_at "
        "<=clock_timestamp()-interval '1 minute' THEN 1 "
        "ELSE provider_rate_windows.requests+1 END "
        "WHERE provider_rate_windows.window_started_at<=clock_timestamp()-interval '1 minute' "
        "OR provider_rate_windows.requests<%s RETURNING requests",
        (provider, limit),
    ).fetchone()
    if not row:
        raise BudgetExceeded("Shared provider request limit reached")


def admit(pool, settings, provider=None):
    with pool.connection() as conn, conn.cursor() as cur:
        reserve_provider(
            cur, provider or settings.llm_provider, settings.provider_requests_per_minute
        )
