"""Ask for a secret without displaying it, and keep asking until it looks right.

Exiting on a bad paste would leave the user at a shell prompt, where the next paste
would be shown on screen and saved in the shell history.
"""

import getpass
import re
import subprocess
import sys


def ask(label, pattern, expected):
    while True:
        text = getpass.getpass(f"{label} (hidden, then press Enter): ")
        found = re.search(pattern, text)
        if found:
            discard_pending_input()
            return found.group()
        print(f"That does not look right: expected {expected}. Copy it and paste again.")


def from_clipboard(pattern, expected):
    """Use a value the user has just copied on Windows, so nothing has to be pasted."""
    copied = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
        capture_output=True,
        text=True,
        timeout=30,
    ).stdout
    found = re.search(pattern, copied)
    if not found:
        raise SystemExit(f"The clipboard does not hold {expected}. Copy it, then run this again.")
    return found.group()


def discard_pending_input():
    """Drop the rest of a multi-line paste so it does not reach the shell."""
    if sys.platform == "win32" and sys.stdin.isatty():
        import msvcrt

        while msvcrt.kbhit():
            msvcrt.getwch()
