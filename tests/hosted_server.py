"""Serve the API as it is hosted, for browser tests: python tests/hosted_server.py

Uses a throwaway schema in TEST_DATABASE_URL and removes it on a normal exit. Payments go to a
stand-in inside this process, or are off with HOSTED_PAYMENTS=off, as on the live site;
nothing here contacts Razorpay or Groq.
"""

import os
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import uvicorn
from psycopg import sql
from psycopg_pool import ConnectionPool
from pydantic import SecretStr

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from test_billing import SECRET, Razorpay  # noqa: E402
from test_workspaces import DATA_KEY  # noqa: E402

from ai_sre_agent import billing  # noqa: E402
from ai_sre_agent.app import create_app  # noqa: E402
from ai_sre_agent.config import Settings  # noqa: E402
from ai_sre_agent.database import ScopedPool  # noqa: E402
from ai_sre_agent.migrate import apply_migrations  # noqa: E402
from ai_sre_agent.public_demo import seed  # noqa: E402

PORT = 8019
PAYMENTS = {
    "razorpay_key_id": "rzp_test_key",
    "razorpay_key_secret": SecretStr("key-secret"),
    "razorpay_webhook_secret": SecretStr(SECRET),
    "razorpay_plan_pro": "plan_PRO",
    "razorpay_plan_team": "plan_TEAM",
}


def main():
    url = os.environ["TEST_DATABASE_URL"]
    schema = "test_sre_" + uuid4().hex
    settings = Settings(
        postgres_db="test",
        postgres_user="test",
        postgres_password="test-only-password",
        api_token=os.environ["API_TOKEN"],
        public_demo=True,
        hosted_workspaces=True,
        data_key=DATA_KEY,
        llm_provider="groq",
        llm_agent_loop=True,
        llm_daily_call_cap=50,
        open_signup=True,
        **({} if os.environ.get("HOSTED_PAYMENTS") == "off" else PAYMENTS),
    )
    billing.httpx.request = Razorpay().request
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with psycopg.connect(url, autocommit=True, options=f"-c search_path={schema}") as owner:
                apply_migrations(owner)
                seed(owner)
            tenant = ConnectionPool(
                url,
                kwargs={"options": f"-c search_path={schema} -c role=sre_tenant"},
                max_size=6,
                open=False,
            )
            app = create_app(settings, pool_factory=lambda _: ScopedPool(tenant))
            uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


if __name__ == "__main__":
    main()
