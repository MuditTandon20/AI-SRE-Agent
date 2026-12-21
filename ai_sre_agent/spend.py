"""Hard spending cap for paid model calls, enforced in PostgreSQL before each request.

Each call first reserves its worst-case price (every request byte billed as one token,
plus the full output allowance). Reported usage then replaces the reservation. A call
that fails or times out keeps its reservation, because the provider may have billed it.
"""

import json

from ai_sre_agent.safety import BudgetExceeded

# Tokens a provider may add around the serialized request (roles, tool framing).
FRAMING_TOKENS = 500


def price(settings, input_tokens, output_tokens):
    if settings.llm_input_usd_per_mtok is None or settings.llm_output_usd_per_mtok is None:
        return None
    return (
        input_tokens * settings.llm_input_usd_per_mtok
        + output_tokens * settings.llm_output_usd_per_mtok
    ) / 1_000_000


def usage_cost(settings, usage):
    """Upper bound: cached input is priced as ordinary input. None when usage is unreported."""
    counts = [usage.get("input_tokens"), usage.get("output_tokens")]
    if any(type(value) is not int or value < 0 for value in counts):
        return None
    return price(settings, *counts)


def capped(settings):
    return any(
        cap is not None
        for cap in (
            settings.llm_daily_usd_cap,
            settings.llm_total_usd_cap,
            settings.llm_daily_call_cap,
        )
    )


class SpendLedger:
    def __init__(self, pool, settings):
        self.pool = pool
        self.settings = settings

    def reserve(self, body):
        size = len(json.dumps(body, default=str).encode())
        usd = price(self.settings, size + FRAMING_TOKENS, self.settings.max_output_tokens)
        if usd is None:  # Settings allow this only when no USD cap is set.
            usd = 0
        with self.pool.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(7824601004)")
            day, today, total, calls = conn.execute(
                "SELECT (now() AT TIME ZONE 'UTC')::date,"
                "COALESCE(sum(usd) FILTER (WHERE day=(now() AT TIME ZONE 'UTC')::date),0),"
                "COALESCE(sum(usd),0),"
                "COALESCE(sum(calls) FILTER (WHERE day=(now() AT TIME ZONE 'UTC')::date),0) "
                "FROM llm_spend"
            ).fetchone()
            limit = self.settings.llm_daily_call_cap
            if limit is not None and calls >= limit:
                raise BudgetExceeded("Daily model request cap reached")
            for spent, cap in (
                (today, self.settings.llm_daily_usd_cap),
                (total, self.settings.llm_total_usd_cap),
            ):
                if cap is not None and float(spent) + usd > cap:
                    raise BudgetExceeded("Model spending cap reached")
            conn.execute(
                "INSERT INTO llm_spend(day,usd,calls) VALUES (%s,%s,1) ON CONFLICT(workspace_id,day) DO UPDATE "
                "SET usd=llm_spend.usd+EXCLUDED.usd,calls=llm_spend.calls+1",
                (day, usd),
            )
        return day, usd

    def settle(self, reservation, usage):
        actual = usage_cost(self.settings, usage)
        if actual is None:
            return
        day, reserved = reservation
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE llm_spend SET usd=GREATEST(0,usd+%s::numeric-%s::numeric) WHERE day=%s",
                (actual, reserved, day),
            )


def spend_view(conn, settings):
    today, total, calls = conn.execute(
        "SELECT COALESCE(sum(usd) FILTER (WHERE day=(now() AT TIME ZONE 'UTC')::date),0),"
        "COALESCE(sum(usd),0),"
        "COALESCE(sum(calls) FILTER (WHERE day=(now() AT TIME ZONE 'UTC')::date),0) FROM llm_spend"
    ).fetchone()
    return {
        "today_calls": int(calls),
        "daily_call_cap": settings.llm_daily_call_cap,
        "today_usd": float(today),
        "total_usd": float(total),
        "daily_cap_usd": settings.llm_daily_usd_cap,
        "total_cap_usd": settings.llm_total_usd_cap,
    }
