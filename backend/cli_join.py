"""``mindflock join CODE`` — the CLI twin of Join your flock (SPEC §10.1,
§13.1.2; T-145).

The command itself has lived in :mod:`backend.cli` since it learned to
route every kind of code (``_cmd_join``; ``devices join`` keeps working).
This module is what T-145 adds to it: the last lines after a join made with
a code say what the web page says — "You're in. 3 projects, 4 routes and
your settings came along. Sign in to Claude Code on this computer to
start." — read from the join's own answer (``along``, sent by the computer
that made the code: counts and an agent name, never a login) and from this
computer's own agent logins (the same reader ``mindflock init`` uses; it
looks at files and PATH only).
"""

from __future__ import annotations

from typing import Optional


def _signed_in(agent: str) -> bool:
    """Whether ``agent`` has a login on THIS computer (False when that
    can't be read: the line then asks for the sign-in, which is harmless)."""
    if not agent:
        return False
    try:
        from backend.web.core import setup_steps

        for login in setup_steps.provider_logins():
            if login.get("name") == agent:
                return login.get("logged_in") is True
    except Exception:  # noqa: BLE001 — no web extras: ask for the sign-in
        return False
    return False


def youre_in_lines(st: dict) -> Optional[str]:
    """The lines to print after a joined ``join_status()`` that carries
    ``along`` (a join with a code); None otherwise (an approved request, an
    older MindFlock on the other side)."""
    from backend.web.core import join_flock

    if st.get("state") != "joined" or not isinstance(st.get("along"), dict):
        return None
    along = join_flock.clean_along(st["along"]) or {}
    signed = _signed_in(along.get("agent") or "")
    # The join stands even when settings sync didn't start: then nothing
    # has come along yet, and the line says that instead.
    synced = not (st.get("sync_error") or st.get("error"))
    line = join_flock.youre_in(along, signed, synced)
    if signed:
        return line
    return line + "\nOpen MindFlock on this computer and choose Sign in."
