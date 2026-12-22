"""Give a hosted member a new temporary password when they are locked out.

    python scripts/reset_password.py asha

Confirm who is asking first. The password is printed once; the member should change it on
Plan & account. Every signed-in session of theirs ends. Connects like scripts/invite.py.
"""

import argparse
import secrets
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from invite import owner_url  # noqa: E402

from ai_sre_agent.secrets_box import hash_password  # noqa: E402


def reset(conn, username):
    """The temporary password, or None if there is no such member."""
    password = secrets.token_urlsafe(15)
    changed = conn.execute(
        "UPDATE members SET password_hash=%s, session_version=session_version+1, "
        "failed_logins=0, locked_until=NULL WHERE username=%s",
        (hash_password(password), username.strip().lower()),
    ).rowcount
    return password if changed else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("username")
    username = parser.parse_args().username
    try:
        with psycopg.connect(owner_url(), connect_timeout=30) as conn:
            password = reset(conn, username)
    except psycopg.Error as exc:
        raise SystemExit(f"Database error ({type(exc).__name__})") from None
    if not password:
        raise SystemExit("No member has that username.")
    print(f"Temporary password for {username}: {password}")


if __name__ == "__main__":
    main()
