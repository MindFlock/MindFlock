"""The scheduler and the check runners.

Every :data:`TICK_SECONDS` the loop (:func:`run_loop`, started by the addon,
off under pytest) does two things:

* **fires the due checks** — :func:`store.claim_due` flips them to checking
  under the store lock FIRST, so two ticks (or two servers on one file) never
  start one check twice; then each runs in its mode:

  - ``agent``: the origin session gets the check prompt as a MindFlock
    message when it is still here and awake (it has the context), else a new
    read-only session ``check-<slug>`` starts in ``repo_path`` with it —
    quiet (core.quiet_sessions: no pane, no rail row; it closes itself once
    its verdict is recorded). The agent answers with ``report_check`` (or
    the REST route).
  - ``command``: ``sh -c`` in a thread, 600 s; exit 0 = worked.
  - ``you``: the reminder comes due — verdict ``due``.

* **times out the silent ones** — a check running past ``timeout_min`` gets
  the server's ``stalled`` verdict, so a crashed agent never leaves a
  follow-up "checking" forever.

The session work goes through the server's own paths (the ``/messages`` route
function, ``session_create.create_result``), imported lazily: the server
imports the addons, not the other way round. Each is a module attribute the
tests replace (:data:`deliver`, :data:`start_session`, :data:`run_command`,
:data:`origin_state`).
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import os
import re
import subprocess
import time
from typing import Awaitable, Callable, List, Optional, Tuple

from backend.words import wait_word as _wait_word

from . import store

TICK_SECONDS = 20
COMMAND_TIMEOUT_S = 600
EVIDENCE_TAIL = 4000
#: The check prompt goes through the mailbox, whose cap is 20 000 characters.
PROMPT_MAX = 18000
#: Earlier checks in the prompt: the newest few, each cut short.
PROMPT_CHECKS = 10
PROMPT_EVIDENCE = 600


# --------------------------------------------------------------------------- #
# The check prompt (pure)
# --------------------------------------------------------------------------- #
def _when_text(at) -> str:
    try:
        return _dt.datetime.fromtimestamp(float(at)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def check_prompt(row: dict, port: int) -> str:
    """The prompt a check agent gets: everything it needs to answer the
    question without asking, the earlier checks, and exactly how to report.
    Pure — the tests read it."""
    fid = row["id"]
    lines = [
        "MindFlock follow-up check (id %s)." % fid,
        "",
        "Something was made a while ago and the owner needs to know whether it "
        "worked. Investigate and report a verdict.",
        "",
        "What was made: %s" % row["title"],
        "Question: %s" % row["question"],
    ]
    for label, key in (
        ("Success looks like", "success"),
        ("Baseline (before)", "baseline"),
        ("How to check", "how"),
    ):
        if row.get(key):
            lines.append("%s: %s" % (label, row[key]))
    context = []
    for label, key in (
        ("session", "session"),
        ("repo", "repo_path"),
        ("branch", "branch"),
        ("PR", "pr_url"),
    ):
        if row.get(key):
            context.append("- %s: %s" % (label, row[key]))
    for link in row.get("links") or []:
        context.append("- link: %s" % link)
    if row.get("created_at"):
        context.append("- made: %s" % _when_text(row["created_at"]))
    if context:
        lines += ["", "Context:"] + context
    checks = row.get("checks") or []
    if checks:
        lines += ["", "Earlier checks (oldest first):"]
        if len(checks) > PROMPT_CHECKS:
            lines.append("- (%d older checks left out)" % (len(checks) - PROMPT_CHECKS))
        for c in checks[-PROMPT_CHECKS:]:
            lines.append(
                "- #%s %s: %s — %s"
                % (
                    c.get("n", "?"),
                    _when_text(c.get("at")),
                    c.get("verdict", "?"),
                    c.get("summary", ""),
                )
            )
            ev = str(c.get("evidence") or "").strip()
            if ev:
                if len(ev) > PROMPT_EVIDENCE:
                    ev = ev[:PROMPT_EVIDENCE] + " …"
                lines.append("  evidence: %s" % ev.replace("\n", " "))
    lines += [
        "",
        "Investigate WITHOUT changing any files (read, query, run read-only "
        "commands). Then call the MindFlock MCP tool report_check exactly once "
        "with:",
        "- id: %s" % fid,
        "- verdict: worked | didnt_work | inconclusive | not_yet "
        "(not_yet = too early: still running, not enough data)",
        "- summary: 1-3 sentences",
        "- evidence: the numbers you saw and what you ran",
        "- next_check: for not_yet, when to look again (like 'in 6h' or "
        "'tomorrow 9am')",
        "If the MindFlock MCP tools are missing, POST the same JSON "
        '({"verdict", "summary", "evidence", "next_check"}) to '
        "http://127.0.0.1:%d/api/followups/%s/checks instead." % (port, fid),
    ]
    text = "\n".join(lines)
    if len(text) > PROMPT_MAX:
        # Trim the middle (the long free text), never the reporting steps.
        tail = "\n".join(lines[-10:])
        text = text[: PROMPT_MAX - len(tail) - 20] + "\n…\n\n" + tail
    return text


def check_title(title: str, taken: Callable[[str], bool]) -> str:
    """``check-<slug>`` from the follow-up's title, ``-2``, ``-3``… while
    ``taken``."""
    words = re.sub(r"[^a-z0-9]+", " ", str(title or "").lower()).split()
    # Four words read as a name in the sidebar; a whole title gets cut mid-word.
    slug = "-".join(words[:4])[:32].strip("-")
    base = "check-" + (slug or "followup")
    name, n = base, 2
    while taken(name):
        name = "%s-%d" % (base, n)
        n += 1
    return name


# --------------------------------------------------------------------------- #
# The server's paths (lazy; tests replace these attributes)
# --------------------------------------------------------------------------- #
def _server():
    from backend.web import server

    return server


def _origin_state(title: str) -> str:
    """``"ok"`` when ``title`` can take a message now; else why not
    (``gone`` / ``asleep`` / ``offline``)."""
    if not title:
        return "gone"
    try:
        srv = _server()
        if title not in srv.ENGINE.instances:
            return "gone"
        from backend.web.core import sleep as _sleep

        if _sleep.is_sleeping(title):
            return "asleep"
        if srv._snapshot_activity(title) == "offline":
            return "offline"
        return "ok"
    except Exception:  # noqa: BLE001
        return "gone"


async def _deliver(title: str, text: str) -> Tuple[bool, str]:
    """Leave ``text`` for ``title``'s agent through the ``/messages`` route
    function itself (mailbox + delivery lane, exactly as the MCP's
    send_message does) → ``(ok, error)``."""
    srv = _server()
    resp = await srv.post_message(title, {"text": text, "delivery": "auto"})
    if resp.status_code == 201:
        return True, ""
    try:
        import json

        return False, str(json.loads(resp.body).get("error") or resp.status_code)
    except Exception:  # noqa: BLE001
        return False, "status %s" % resp.status_code


async def _start_session(payload: dict) -> Tuple[int, dict]:
    """A new session through the create path every automatic start uses
    (the launch gate may queue it: 202 ``queued`` still counts)."""
    from backend.web.core import session_create

    return await session_create.create_result(payload, auto="schedule")


def _title_taken(title: str) -> bool:
    try:
        return title in _server().ENGINE.instances
    except Exception:  # noqa: BLE001
        return False


def _run_command(command: str, cwd: str) -> Tuple[int, str]:
    """``sh -c command`` in ``cwd`` → ``(exit code, combined output)``; a
    timeout is exit 124 with a note (like ``timeout(1)``)."""
    try:
        proc = subprocess.run(
            ["sh", "-c", command],
            cwd=cwd or None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            timeout=COMMAND_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as err:
        out = err.output or b""
        text = out.decode("utf-8", "replace") if isinstance(out, bytes) else str(out)
        return 124, text + "\n[timed out after %d s]" % COMMAND_TIMEOUT_S
    except OSError as err:
        return 127, "couldn't run it: %s" % err
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace")


def _port() -> int:
    try:
        from backend.web.core import mobile_access

        return mobile_access._server_port()
    except Exception:  # noqa: BLE001
        return 8765


def _mark_quiet(title: str, fid: str) -> None:
    """Note which follow-up the quiet check session ``title`` is for (the
    create marked it quiet): it closes itself once that follow-up's check
    has its result (core.quiet_sessions)."""
    from backend.web.core import quiet_sessions as _quiet

    try:
        _quiet.mark(title, "followup_check", followup_id=fid)
    except Exception:  # noqa: BLE001 — the check started; the note is extra
        pass


origin_state: Callable[[str], str] = _origin_state
deliver: Callable[[str, str], Awaitable[Tuple[bool, str]]] = _deliver
start_session: Callable[[dict], Awaitable[Tuple[int, dict]]] = _start_session
title_taken: Callable[[str], bool] = _title_taken
run_command: Callable[[str, str], Tuple[int, str]] = _run_command
port: Callable[[], int] = _port
mark_quiet: Callable[[str, str], None] = _mark_quiet


# --------------------------------------------------------------------------- #
# Session context (create: fill repo_path / branch / pr_url from the session)
# --------------------------------------------------------------------------- #
def session_context(title: str) -> dict:
    """``{repo_path, branch, pr_url}`` of a local session (``{}`` when it
    isn't here). ``repo_path`` is the repository root when it is known — a
    check agent should not run in a worktree that may be gone by then — else
    the worktree."""
    if not title:
        return {}
    try:
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
    except Exception:  # noqa: BLE001
        return {}
    if inst is None:
        return {}
    out = {}
    root = ""
    try:
        root = inst.GetGitWorktree().GetRepoPath() or ""
    except Exception:  # noqa: BLE001 — raises before Start finished
        root = ""
    if not root:
        try:
            root = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001
            root = ""
    if not root:
        root = str(getattr(inst, "Path", "") or "")
    if root:
        out["repo_path"] = root
    branch = str(getattr(inst, "Branch", "") or "")
    if branch:
        out["branch"] = branch
    try:
        from backend.web.core import events as _events

        for row in _events.sessions_snapshot():
            if row.get("title") == title and row.get("pr_url"):
                out["pr_url"] = str(row["pr_url"])
                break
    except Exception:  # noqa: BLE001
        pass
    return out


# --------------------------------------------------------------------------- #
# The runners
# --------------------------------------------------------------------------- #
async def _fail(row: dict, why: str) -> None:
    """A check that couldn't even start is a stalled one — the person hears
    of it now, not after ``timeout_min``."""
    await asyncio.to_thread(
        store.record_server_verdict,
        row["id"],
        "stalled",
        store.START_FAILED + why,
        only_if_checking=True,
    )


async def run_agent(row: dict) -> None:
    prompt = check_prompt(row, port())
    origin = row.get("session") or ""
    if row.get("prefer_origin", True) and origin_state(origin) == "ok":
        ok, err = await deliver(origin, prompt)
        if ok:
            await asyncio.to_thread(store.set_checking, row["id"], "origin", origin)
            return
    repo = row.get("repo_path") or ""
    if not repo or not os.path.isdir(repo):
        await _fail(
            row,
            "no folder to run a check agent in (repo_path %s)"
            % ("is missing" if not repo else "%s doesn't exist" % repo),
        )
        return
    title = check_title(row["title"], title_taken)
    payload = {
        "title": title,
        "repo_path": repo,
        "prompt": prompt,
        "program": "claude",
        "in_place": True,
        # Quiet (core.quiet_sessions): no pane, no rail row; it closes itself
        # once its verdict is recorded and it is idle.
        "quiet": "followup_check",
    }
    status, body = await start_session(dict(payload))
    if status >= 400:
        # In place can be refused for this folder (another session runs in
        # it, or it is not a plain checkout): a worktree is just as read-only
        # for an agent told not to change files.
        payload.pop("in_place", None)
        status, body = await start_session(dict(payload))
    if status >= 400:
        await _fail(row, str(body.get("error") or "status %d" % status))
        return
    started = str(body.get("title") or title)
    await asyncio.to_thread(mark_quiet, started, row["id"])
    await asyncio.to_thread(store.set_checking, row["id"], "new", started)


def command_summary(code: int, out: str) -> str:
    """What a command check says on its card: pass/fail and the output's
    last line — the line a person would read first — not the command."""
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    last = lines[-1][:240] if lines else "no output"
    if code == 0:
        return "Passed: %s" % last
    if code == 124:
        return "Timed out after %d s: %s" % (COMMAND_TIMEOUT_S, last)
    return "Exit %d: %s" % (code, last)


def _command_waits(command: str, cwd: str) -> str:
    """Why ``command`` may not run in ``cwd`` yet, "" when it may. A folder
    whose code isn't the person's (someone else's pull request) runs it only
    once they approved it with exactly that code
    (:func:`backend.web.core.setup_trust.ask_command`); the check is stalled
    with this sentence, and checking again after the approval runs it.
    Blocking; can't tell = it waits."""
    try:
        from backend.web.core import setup_trust as _trust

        req = _trust.ask_command(
            command,
            cwd,
            what="This follow-up's check",
            then=" the next time you check it; declining leaves it unrun",
        )
    except Exception as err:  # noqa: BLE001
        return "MindFlock couldn't check whose code is in %s: %s" % (cwd, err)
    return "" if req is None else str(req.get("why") or "it waits for your approval")


async def run_command_check(row: dict) -> None:
    cwd = os.path.expanduser(row.get("cwd") or row.get("repo_path") or "~")
    await asyncio.to_thread(store.set_checking, row["id"], "command", "")
    if not os.path.isdir(cwd):
        # Nothing was measured, so this is not "it didn't work": say why.
        await _fail(row, "the folder %s doesn't exist" % cwd)
        return
    held = await asyncio.to_thread(_command_waits, row["command"], cwd)
    if held:
        # Stalled until a person answers its card in Needs you: said so.
        await asyncio.to_thread(
            store.record_server_verdict,
            row["id"],
            "stalled",
            "%s: %s" % (_wait_word("approval"), held),
            only_if_checking=True,
        )
        return
    code, out = await asyncio.to_thread(run_command, row["command"], cwd)
    verdict = "worked" if code == 0 else "didnt_work"
    summary = command_summary(code, out)
    await asyncio.to_thread(
        store.record_server_verdict,
        row["id"],
        verdict,
        summary,
        by="command",
        via="command",
        evidence=(out or "")[-EVIDENCE_TAIL:],
        only_if_checking=True,
    )


async def run_you(row: dict) -> None:
    await asyncio.to_thread(
        store.record_server_verdict,
        row["id"],
        "due",
        "Time to check this yourself.",
        by="server",
        only_if_checking=True,
    )


_RUNNERS = {"agent": run_agent, "command": run_command_check, "you": run_you}


async def fire(row: dict) -> None:
    """Run one claimed check; an unexpected error is a stalled verdict."""
    try:
        await _RUNNERS.get(row.get("mode"), run_agent)(row)
    except asyncio.CancelledError:
        raise
    except Exception as err:  # noqa: BLE001
        try:
            await _fail(row, str(err) or type(err).__name__)
        except Exception:  # noqa: BLE001
            pass


async def tick(now: Optional[float] = None) -> List[str]:
    """One pass: stall the silent checks, claim and fire the due ones →
    the ids fired. Command checks run in the background (they take up to
    ten minutes); the rest are awaited."""
    now = time.time() if now is None else now
    for fid, minutes in await asyncio.to_thread(store.stalled_ids, now):
        await asyncio.to_thread(
            store.record_server_verdict,
            fid,
            "stalled",
            "No report within %d minutes of the check starting." % minutes,
            now,
            only_if_checking=True,
        )
    claimed = await asyncio.to_thread(store.claim_due, now)
    for row in claimed:
        if row.get("mode") == "command":
            _spawn(fire(row))
        else:
            await fire(row)
    return [r["id"] for r in claimed]


_BACKGROUND: set = set()


def _spawn(coro) -> None:
    task = asyncio.get_running_loop().create_task(coro)
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)


def kick() -> None:
    """Run a tick now (Check now) without waiting for the loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:  # no running loop (a sync caller): the loop gets it
        return
    _spawn(tick())


async def run_loop() -> None:
    """Forever: :func:`tick` every :data:`TICK_SECONDS`."""
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 — one bad tick never stops it
            try:
                from backend import log

                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("follow-up tick failed: %v", err)
            except Exception:  # noqa: BLE001
                pass
        await asyncio.sleep(TICK_SECONDS)
