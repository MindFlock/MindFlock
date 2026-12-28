"""Drive watch (WSL): once a minute, check that every Windows drive mount
still answers and remount one that has gone bad (:mod:`backend.wsl_drvfs`),
so it is fixed before an agent launch walks into it.

A drive that is broken and could not be repaired gets ONE needs-you To-do
(key ``wsl-drive:<letter>``) saying what is wrong and what to do; it is closed
by itself once the drive answers again. The repair helper not being installed
is said there too, with the one command that installs it.

The helper itself is watched as well (:func:`check_helper`): while it is
missing, older than the bundled one, unsafe, or sudo asks for a password to
run it, ONE needs-you To-do (key ``wsl-drive:helper``) says so, with the
command to run in a terminal. It is raised when the server starts and closed
by itself once the helper is ready, so nobody first hears of it on the day
the drive breaks.

Off WSL :func:`run_loop` returns at once.
"""

from __future__ import annotations

import asyncio
from typing import List, Optional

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
HELPER_KEY = TODO_KEY + "helper"
#: What :func:`check_helper` last found (``wsl_drvfs.helper_problem``); None
#: before the first check of this server run.
_HELPER_SAID: Optional[str] = None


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


def helper_todo_item(problem: str) -> dict:
    """The needs-you To-do for a repair helper that is not ready."""
    title = {
        wsl_drvfs.MISSING: "Install MindFlock's Windows drive repair (WSL)",
        wsl_drvfs.OUTDATED: "Update MindFlock's Windows drive repair (WSL)",
    }.get(problem, "Fix MindFlock's Windows drive repair (WSL)")
    parts = [
        wsl_drvfs.helper_sentence(problem),
        wsl_drvfs.install_ask(),
        "This closes by itself once that is done.",
    ]
    return {
        "text": title,
        "details": "\n\n".join(p for p in parts if p),
        "kind": "needs_you",
        "source": "restore",
        "key": HELPER_KEY,
    }


def check_helper() -> str:
    """Keep the helper's To-do in step with the helper → the problem found
    (``""``: ready, or not WSL). It is raised once per problem per server
    run, so one a person closed by hand comes back only when the server
    restarts or the problem changes. Blocking (``sudo -n -l``). Never
    raises."""
    global _HELPER_SAID
    if not wsl_drvfs.applies():
        return ""
    try:
        # Once a problem is known, ask sudo again each time: the person may
        # have run the install a moment ago.
        problem = wsl_drvfs.helper_problem(fresh=bool(_HELPER_SAID))
    except Exception as err:  # noqa: BLE001
        _info("drive watch: could not check the repair helper: %v", err)
        return ""
    if problem == _HELPER_SAID:
        return problem
    try:
        from backend.web.addons.todo import store as _todos

        if problem:
            _todos.add_items([helper_todo_item(problem)])
            _info("drive watch: the repair helper is not ready: %s", problem)
        else:
            for item in _todos.list_items():
                if (
                    isinstance(item, dict)
                    and not item.get("done")
                    and item.get("key") == HELPER_KEY
                ):
                    _todos.patch_item(item["id"], {"done": True})
        _HELPER_SAID = problem
    except Exception as err:  # noqa: BLE001
        _info("drive watch: could not update the repair helper To-do: %v", err)
    return problem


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
            await asyncio.to_thread(check_helper)
            await asyncio.to_thread(tick)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _info("drive watch: %v", err)
        await asyncio.sleep(INTERVAL_S)
