"""Give a hosted member a new temporary password when they are locked out.

    python scripts/reset_password.py asha

Confirm who is asking first. You type the temporary password, which is never shown; the
member should change it on Plan & account. Every signed-in session of theirs ends. Connects like scripts/invite.py.
"""

import argparse
import getpass
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from invite import owner_url  # noqa: E402

from ai_sre_agent.secrets_box import hash_password  # noqa: E402


def reset(conn, username, password):
    """Whether there is such a member."""
    changed = conn.execute(
        "UPDATE members SET password_hash=%s, session_version=session_version+1, "
        "failed_logins=0, locked_until=NULL WHERE username=%s",
        (hash_password(password), username.strip().lower()),
    ).rowcount
    return changed == 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("username")
    username = parser.parse_args().username
    password = getpass.getpass("Temporary password (hidden, 10 characters or more): ")
    if not 10 <= len(password) <= 200:
        raise SystemExit("Use 10 to 200 characters.")
    if getpass.getpass("Again: ") != password:
        raise SystemExit("The two entries differ. Nothing was changed.")
    try:
        with psycopg.connect(owner_url(), connect_timeout=30) as conn:
            found = reset(conn, username, password)
    except psycopg.Error as exc:
        raise SystemExit(f"Database error ({type(exc).__name__})") from None
    if not found:
        raise SystemExit("No member has that username.")
    print("Password changed. Their old sessions have ended.")


if __name__ == "__main__":
    main()
