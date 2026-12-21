"""Anonymous read-only demo: route policy, fixture seeding and scheduled replays.

Visitors can only read. Investigations are started here on a timer, never by a request,
so traffic cannot trigger model spending. Run with python -m ai_sre_agent.public_demo, or
with --once from a cron job, which also investigates what it queued.
"""

import argparse
import logging
import os
import re
import signal
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from ai_sre_agent.config import ConfigurationError, Settings
from ai_sre_agent.database import create_pool
from ai_sre_agent.migrate import check_schema
from ai_sre_agent.scenarios import scenario_names
from ai_sre_agent.spend import spend_view
from ai_sre_agent.store import QueueFull, Store
from ai_sre_agent.worker import run_once

logger = logging.getLogger("ai_sre_agent.public_demo")

UUID = "[0-9a-fA-F-]{36}"
READABLE = re.compile(
    "|".join(
        [
            r"/(?:health|ready|metrics)",
            r"/console/(?:status|overview|incidents|comparison|runbooks|audit)",
            r"/incidents/[1-9][0-9]{0,17}(?:/investigations)?",
            rf"/investigations/{UUID}(?:/report)?",
        ]
    )
)
KEEP_RUNS = 3


def readable(method, path):
    return method in {"GET", "HEAD"} and READABLE.fullmatch(path) is not None


def seed(conn):
    """One neutral incident per scenario; titles never reveal the expected answer."""
    incidents = {}
    for number, scenario in enumerate(scenario_names(), 1):
        path = f"/checkout?case={number:02d}"
        row = conn.execute(
            "SELECT id FROM incidents WHERE environment='public-demo' AND path=%s", (path,)
        ).fetchone()
        if not row:
            row = conn.execute(
                "INSERT INTO incidents(title,path,symptom,severity,service,environment) "
                "VALUES (%s,%s,%s,'SEV2','demo-service','public-demo') RETURNING id",
                (
                    f"Checkout degraded (case {number:02d})",
                    path,
                    "Customers report that checkout is failing or slow. Cause unknown.",
                ),
            ).fetchone()
        incidents[row[0]] = scenario
    return incidents


def prune(conn):
    """Keep recent runs, plus each incident's latest LLM report.

    Otherwise rules fallbacks after the spending cap would push out every LLM result.
    """
    conn.execute(
        "DELETE FROM investigations WHERE id IN (SELECT id FROM (SELECT v.id,row_number() OVER "
        "(PARTITION BY v.incident_id ORDER BY v.created_at DESC) AS n FROM investigations v "
        "JOIN incidents i ON i.id=v.incident_id WHERE i.environment='public-demo' "
        "AND v.status IN ('completed','failed','cancelled')) ranked WHERE n>%s) "
        "AND id NOT IN (SELECT DISTINCT ON (v.incident_id) v.id FROM investigations v "
        "JOIN reports r ON r.investigation_id=v.id WHERE r.body->>'provider'<>'deterministic' "
        "ORDER BY v.incident_id,v.created_at DESC)",
        (KEEP_RUNS,),
    )


def tick(pool, settings, *, starting=False, batch=None):
    """Queue incidents that never ran, otherwise replay the one that ran longest ago.

    At startup also queue incidents with no LLM report yet, so adding a model key or
    recovering from an outage does not take 30 replay intervals to show. With a batch,
    queue exactly that many: first incidents without an LLM report, then the oldest.
    """
    with pool.connection() as conn:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(7824601005)")
            incidents = seed(conn)
            prune(conn)
        last_run = dict(
            conn.execute(
                "SELECT incident_id,max(created_at) FROM investigations "
                "WHERE incident_id=ANY(%s) GROUP BY incident_id",
                (list(incidents),),
            ).fetchall()
        )
        answered = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT v.incident_id FROM investigations v LEFT JOIN reports r "
                "ON r.investigation_id=v.id WHERE v.incident_id=ANY(%s) "
                "AND (v.status IN ('queued','running') OR r.body->>'provider'<>'deterministic')",
                (list(incidents),),
            )
        }
    missing = starting and settings.llm_provider != "deterministic"
    new = [
        incident
        for incident in incidents
        if incident not in last_run or (missing and incident not in answered)
    ]
    due = new or [min(incidents, key=lambda incident: last_run[incident])]
    if batch is not None:
        never = datetime.min.replace(tzinfo=timezone.utc)
        ordered = sorted(
            incidents, key=lambda incident: (incident in answered, last_run.get(incident, never))
        )
        due = ordered[:batch]
    store = Store(pool)
    for incident in due:
        store.enqueue(incident, settings, incidents[incident])
    return len(due)


def affordable(pool, settings, batch):
    """Shrink a batch to what the daily request cap allows in the worst case."""
    if settings.llm_provider == "deterministic" or settings.llm_daily_call_cap is None:
        return batch
    with pool.connection() as conn:
        used = spend_view(conn, settings)["today_calls"]
    remaining = settings.llm_daily_call_cap - used
    return max(0, min(batch, remaining // settings.max_model_calls))


def beat(pool):
    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO worker_heartbeats(worker_id) VALUES ('scheduled-demo') "
            "ON CONFLICT(worker_id) DO UPDATE SET seen_at=now()"
        )


def run_batch(pool, settings, batch, *, seconds=1800, connectors=None, clock=time.monotonic):
    """One cron run: queue a batch, then investigate until the queue or the time is used up.

    A job starts only if its whole time budget fits before the deadline. A job cut off by the
    host would fail for good on its next claim, because its deadline counts from the first start.
    """
    beat(pool)
    size = affordable(pool, settings, batch)
    if not size:
        logger.info("demo_skipped reason=daily_request_cap")
        return 0
    tick(pool, settings, batch=size)
    store, completed = Store(pool), 0
    last_start = clock() + seconds - (settings.investigation_seconds + 30)
    while clock() <= last_start and run_once(store, settings, connectors):
        completed += 1
    beat(pool)
    logger.info("demo_batch processed=%s", completed)
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="run one batch and exit")
    parser.add_argument("--batch", type=int, default=3, choices=range(1, 31), metavar="1-30")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        settings = Settings.from_env()
    except ConfigurationError as exc:
        raise SystemExit(str(exc)) from None
    if not settings.public_demo:
        raise SystemExit("Set PUBLIC_DEMO=true; this service seeds and prunes demo data")
    if args.once:
        with create_pool(settings) as pool:
            pool.wait(settings.database_startup_timeout_seconds)
            with pool.connection() as conn:
                check_schema(conn)
            run_batch(pool, settings, args.batch)
        return
    stopped = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    heartbeat = Path(os.environ.get("WORKER_HEARTBEAT_FILE", ".demo/demo-heartbeat"))
    heartbeat.parent.mkdir(parents=True, exist_ok=True)
    with create_pool(settings) as pool:
        pool.wait(settings.database_startup_timeout_seconds)
        with pool.connection() as conn:
            check_schema(conn)
        due, starting = 0.0, True
        while not stopped.is_set():
            heartbeat.write_text(str(time.time()))
            if time.monotonic() >= due:
                try:
                    logger.info("demo_replay queued=%s", tick(pool, settings, starting=starting))
                    starting = False
                    due = time.monotonic() + settings.demo_replay_minutes * 60
                except (psycopg.Error, QueueFull) as exc:
                    logger.warning("demo_replay_failed error_type=%s", type(exc).__name__)
                    due = time.monotonic() + 60
            stopped.wait(30)


if __name__ == "__main__":
    main()
