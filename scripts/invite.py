"""Create a single-use invite link for one developer.

    python scripts/invite.py --note "Rahul"
    python scripts/invite.py --list

Connects as the database owner: OWNER_DATABASE_URL if set, otherwise the OWNER_URL that
setup_neon.py saved in .ai-sre-demo, otherwise .env from neon env pull. Only a hash of the
token is stored, so a lost link cannot be shown again; create another.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_sre_agent.secrets_box import new_invite_token  # noqa: E402

SITE = "https://ai-sre-agent-tau.vercel.app"


def owner_url():
    saved = dotenv_values(Path.home() / ".ai-sre-demo" / "neon.env")
    pulled = dotenv_values(ROOT / ".env")
    url = (
        os.environ.get("OWNER_DATABASE_URL")
        or saved.get("OWNER_URL")
        or pulled.get("DATABASE_URL_UNPOOLED")
        or pulled.get("DATABASE_URL")
    )
    if not url:
        raise SystemExit("Set OWNER_DATABASE_URL or run scripts/setup_neon.py first.")
    return url.replace("-pooler.", ".")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--note", default="", help="who it is for, for your own records")
    parser.add_argument("--days", type=int, default=7, choices=range(1, 31), metavar="1-30")
    parser.add_argument("--site", default=os.environ.get("CONSOLE_URL", SITE))
    parser.add_argument("--list", action="store_true", help="show invites and their state")
    args = parser.parse_args()
    try:
        with psycopg.connect(owner_url(), connect_timeout=30) as conn:
            if args.list:
                rows = conn.execute(
                    "SELECT i.note,i.created_at,i.expires_at,i.used_at,w.name FROM invites i "
                    "LEFT JOIN workspaces w ON w.id=i.workspace_id ORDER BY i.created_at"
                ).fetchall()
                now = datetime.now(timezone.utc)
                for note, created, expires, used, workspace in rows:
                    state = (
                        f"used -> {workspace}"
                        if used
                        else "expired"
                        if expires < now
                        else f"open until {expires:%Y-%m-%d}"
                    )
                    print(f"{created:%Y-%m-%d}  {note or '(no note)':<24} {state}")
                return
            token, digest = new_invite_token()
            conn.execute(
                "INSERT INTO invites(token_hash,note,expires_at) VALUES (%s,%s,%s)",
                (
                    digest,
                    args.note[:100],
                    datetime.now(timezone.utc) + timedelta(days=args.days),
                ),
            )
    except psycopg.Error as exc:
        raise SystemExit(f"Database error ({type(exc).__name__})") from None
    print(f"Invite for {args.note or 'a developer'}, valid {args.days} days, single use:")
    print(f"  {args.site.rstrip('/')}/invite#{token}")


if __name__ == "__main__":
    main()
