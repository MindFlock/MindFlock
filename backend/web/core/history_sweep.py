"""Retry the shared-history steps that wait for a session to let go.

A person's Yes to "Share conversation history" (or turning it off) is saved
at once, but an account's own history moves only while no agent holds the
account (``profile_home._busy_reason``): an agent launched on it, an agent
whose launch account is unknown (every tmux session alive at an update has
no ``@mindflock-profile`` record yet), or a sign-in window for it. Those
entries read ``busy``. Without this sweep they waited for the next launch on
that account or a re-toggle, which with long-lived sessions may never come.

**What it does**: every :data:`INTERVAL_S` (60 s), on the ticks' own pool,
:func:`backend.providers.profile_home.retry_busy_histories`, which runs
``ensure`` for each account with a ``busy`` entry. ``ensure`` probes the
holders again and moves nothing while any of them is live, so the sweep only
finishes what the person already said yes to.

**Cost when nothing waits**: the account list (the settings cache) and one
small ``.mindflock-home.json`` read per CLI account; no tmux call, no write.
With an account waiting, one ``ensure`` for it: a tmux probe per agent
session (``has-session`` and ``show-options``) and one ``list-sessions`` for
the sign-in windows.

Off under pytest (``ENGINE`` is the developer's real state there) and with
``MINDFLOCK_HISTORY_SWEEP=0``. Never raises.
"""

from __future__ import annotations

import asyncio
import os
from typing import Optional

#: Between passes (seconds).
INTERVAL_S = 60.0
#: The first pass, after boot.
FIRST_DELAY_S = 90.0

#: Test seam: None = on except under pytest / MINDFLOCK_HISTORY_SWEEP=0.
ENABLED: Optional[bool] = None


def enabled() -> bool:
    if ENABLED is not None:
        return bool(ENABLED)
    if os.environ.get("MINDFLOCK_HISTORY_SWEEP", "1") == "0":
        return False
    from backend.web.core import restart as _restart

    return not _restart._under_pytest()


def pass_once() -> dict:
    """One sweep: ``{profile_id: ensure result}`` of the accounts retried."""
    from backend.providers import profile_home as ph

    return ph.retry_busy_histories()


async def run_loop(srv, first_delay: float = FIRST_DELAY_S) -> None:
    """:func:`pass_once` after ``first_delay`` and then every
    :data:`INTERVAL_S`, on the ticks' own pool (``srv._in_bg_pool``)."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            await srv._in_bg_pool(pass_once)
        except Exception:  # noqa: BLE001 — the sweep must never die
            pass
        await asyncio.sleep(INTERVAL_S)
