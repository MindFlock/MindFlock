"""Drive watch (WSL): once a minute, check that every Windows drive mount
still answers and remount one that has gone bad (:mod:`backend.wsl_drvfs`),
so it is fixed before an agent launch walks into it.

A drive that is broken and could not be repaired gets ONE needs-you To-do
(key ``wsl-drive:<letter>``) saying what is wrong and what to do; it is closed
by itself once the drive answers again. The repair helper not being installed
is said there too, with the one command that installs it.

Off WSL :func:`run_loop` returns at once.
"""

from __future__ import annotations

import asyncio
from typing import List

from backend import log, wsl_drvfs

#: Seconds between checks.
INTERVAL_S = 60.0
#: A broken drive is announced only after this many checks in a row, so a
#: repair that is retried a moment later never raises a To-do.
ANNOUNCE_AFTER = 2
TODO_KEY = "wsl-drive:"

#: letter -> checks in a row it was found not answering.
_BAD: dict = {}
#: letters with an open To-do of ours.
_OPEN: set = set()


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        logger.Printf(fmt, *args)


def todo_item(drive: "wsl_drvfs.Drive") -> dict:
    """The needs-you To-do for a Windows drive that isn't answering."""
    name = drive.letter.upper() + ":"
    parts = [
        "Windows drive %s (%s) isn't answering inside WSL%s. Agent CLIs that "
        "read it before they start (Claude Code reads its administrator policy "
        "there) refuse to start until it does."
        % (name, drive.mount, " (%s)" % drive.detail if drive.detail else ""),
        wsl_drvfs.repair_sentence(drive),
        "This closes by itself once the drive answers.",
    ]
    return {
        "text": "Windows drive %s isn't answering inside WSL" % name,
        "details": "\n\n".join(p for p in parts if p),
        "kind": "needs_you",
        "source": "restore",
        "key": TODO_KEY + drive.letter,
    }


def _raise_todo(drive: "wsl_drvfs.Drive") -> None:
    try:
        from backend.web.addons.todo import store as _todos

        _todos.add_items([todo_item(drive)])
        _OPEN.add(drive.letter)
    except Exception as err:  # noqa: BLE001
        _info("drive watch: could not raise the To-do for %s: %v", drive.letter, err)


def _close_todo(letter: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        for item in _todos.list_items():
            if (
                isinstance(item, dict)
                and not item.get("done")
                and item.get("key") == TODO_KEY + letter
            ):
                _todos.patch_item(item["id"], {"done": True})
    except Exception:  # noqa: BLE001
        pass
    _OPEN.discard(letter)


def tick() -> List["wsl_drvfs.Drive"]:
    """One check: probe, repair, and keep the To-dos in step. Blocking (a
    ``stat`` per drive, plus a remount when one is needed). Never raises."""
    try:
        drives = wsl_drvfs.ensure(force=True)
    except Exception as err:  # noqa: BLE001
        _info("drive watch: check failed: %v", err)
        return []
    for d in drives:
        if d.state == wsl_drvfs.REMOUNTED:
            _info(
                "drive watch: %s stopped answering; remounted (%s)", d.mount, d.detail
            )
        if d.ok:
            if _BAD.pop(d.letter, 0) or d.letter in _OPEN:
                _close_todo(d.letter)
            continue
        if d.state == wsl_drvfs.STALLED:
            # Not an error, a stall: it clears by itself (core.start_guard
            # holds launches meanwhile). Nothing to announce.
            continue
        n = _BAD.get(d.letter, 0) + 1
        _BAD[d.letter] = n
        if n == 1:
            _info(
                "drive watch: %s is not answering (%s); not repaired: %s",
                d.mount,
                d.detail,
                d.why or "unknown",
            )
        if n == ANNOUNCE_AFTER:
            _raise_todo(d)
    return drives


async def run_loop() -> None:
    """Check every :data:`INTERVAL_S` seconds, forever. Returns at once off
    WSL."""
    if not wsl_drvfs.applies():
        return
    while True:
        try:
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _info("drive watch: %v", err)
        await asyncio.sleep(INTERVAL_S)
