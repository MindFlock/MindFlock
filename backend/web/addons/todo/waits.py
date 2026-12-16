"""To-dos that wait on an event and check themselves.

An agent files "after PR #3931 merges, confirm the cron fires" with a
``wait`` (``store.py``: ``{on: pr_merged | live | time, pr_url?, at?,
delay_min?, state, since, …}``). This module is the watcher: every
:data:`TICK_SECONDS` (the loop :func:`run_loop`, started by the addon, off
under pytest) it looks at the open items still ``waiting`` — and does nothing
else when there are none:

* ``time``: met once the local time ``at`` has come.
* ``pr_merged``: met once the PR is merged. The PR is read by its URL, with
  no session needed (``github_pr.pr_by_url``: ``gh``, then REST with the
  app's token) at most once per :data:`PR_EVERY_S` per PR, shared by every
  item on it. A PR closed without merging leaves the wait ``waiting`` with
  ``error`` set and makes the item the person's, once.
* ``live``: met ``delay_min`` minutes after the merge (absent: Verify's
  deploy delay, ``test_plans.resolve_deploy_delay``).

Met = ``store.wait_met`` flips the wait to ``met`` on disk FIRST, under the
store lock, so no later tick, restart or second server on the same file acts
on it twice. Then exactly one of:

* no ``approval`` on the item (its action only looks: ``store._gate`` asks
  for one otherwise, here too): the agent check starts (``check.check``)
  with its own head — "MindFlock started this check by itself because
  <seen>. Nobody asked you to act." — and the verify-only
  ``check.UNASKED_RULES``, never the person's-click rule. A start that
  fails is written on the item (``check.state`` ``stopped`` + a line) and
  the item is the person's; no retry. An approved one gets
  ``check.approved_rules``: that one action, nothing else.
* an ``approval`` not yet given: NO session starts. The item becomes
  needs-you with "Ready: <seen>. Approve to have an agent <what>." and
  ``todo.approval_wanted`` is emitted. ``POST …/approve`` starts the check
  (:func:`start_approved`), its text naming exactly that one action.

Every tick also times out agent checks that never reported
(:data:`CHECK_TIMEOUT_MIN`): ``stopped``, the item the person's,
``todo.checked``; and it marks the orphans — a wait met more than
:data:`ORPHAN_AFTER_S` ago that should have started a check but has none
(the server went down between the flip to met and the start). An orphan is
never started late (that could double a start that did begin): it gets
``check.state`` ``stopped`` with "the check didn't start (the server
restarted)", a thread line, ``kind: needs_you`` and ``todo.checked``, once.
So a met wait always ends in a started check or a visible reason. A
``starting`` claim older than 5 minutes is marked the same way, with its
own reason ("… nothing reported back within 5 minutes"); if that start
does come back later, its session is adopted (``store.start_check``).

The GitHub read, the check start and the clock are module attributes the
tests replace (:data:`fetch_pr`, :data:`start_check`, :data:`clock`): no
test talks to GitHub.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import os
import time
from typing import Awaitable, Callable, Dict, List, Optional, Tuple

from . import store

TICK_SECONDS = 60
#: One PR is read at most this often, whatever number of items wait on it.
PR_EVERY_S = 120
#: A PR whose read kept failing (handed to the person: ``flagged_at``) is
#: read only this often after that.
PR_BACKOFF_S = 30 * 60
#: At most this many PRs are read per tick (the one read longest ago
#: first): a read can take 30 s. The sweeps and the time waits run before
#: any read (:func:`tick`), so they never wait behind them.
MAX_LOOKUPS_PER_TICK = 10
#: An agent check that has not reported after this long is stopped.
CHECK_TIMEOUT_MIN = 180
#: A met wait with no check this long after it was met is an orphan
#: (``store.mark_orphans``): the start never happened.
ORPHAN_AFTER_S = 5 * 60.0
#: The thread line's lead of a check the watcher started.
OPENER = "It happened, so an agent checks this"


# --------------------------------------------------------------------------- #
# Seams (tests replace these)
# --------------------------------------------------------------------------- #
async def _fetch_pr(url: str) -> dict:
    from backend.web.core import github_pr

    return await github_pr.pr_by_url(url)


async def _start_check(
    tid: str, extra: str, opener: str, rules: str, approved: str = ""
) -> dict:
    """Start the agent check of ``tid`` → its ``check.check`` result row
    (``{ok, session, how, …}`` or ``{ok: false, code, error}``).
    ``approved``: the approval token ``POST …/approve`` checked (the one
    way past an unapproved approval)."""
    from . import check as _check

    out = await _check.check(
        [tid], None, {tid: extra}, opener, rules, {tid: approved} if approved else None
    )
    return out["results"][0]


#: ``async (url) -> {"state", "merged_at", "number"} | {"error"}``.
fetch_pr: Callable[[str], Awaitable[dict]] = _fetch_pr
#: ``async (id, extra text, thread-line lead, rules, approved="") -> row``.
start_check: Callable[..., Awaitable[dict]] = _start_check
#: The watcher's clock (epoch seconds).
clock: Callable[[], float] = time.time

#: ``url key -> (read at, answer)``: one read per PR per :data:`PR_EVERY_S`.
_PR_CACHE: Dict[str, Tuple[float, dict]] = {}
#: ``url key -> when first seen merged``: a merge time when GitHub gave none.
_MERGED_SEEN: Dict[str, float] = {}


def reset() -> None:
    """Forget the PR reads (tests)."""
    _PR_CACHE.clear()
    _MERGED_SEEN.clear()


def _key(url: str) -> str:
    return str(url or "").strip().rstrip("/").lower()


def _ttl(item: dict) -> float:
    """How often ``item``'s PR may be read: every :data:`PR_EVERY_S`, or
    :data:`PR_BACKOFF_S` once its failing read was handed to the person."""
    return PR_BACKOFF_S if item["wait"].get("flagged_at") else PR_EVERY_S


async def _read(url: str, now: float) -> dict:
    """Read ``url`` now (no cache check) and remember the answer."""
    key = _key(url)
    try:
        got = await fetch_pr(url)
    except Exception as err:  # noqa: BLE001 — a read that failed is an error, not met
        got = {"error": "can't read the PR: %s" % err}
    if not isinstance(got, dict):
        got = {"error": "can't read the PR"}
    _PR_CACHE[key] = (now, got)
    return got


def _deploy_delay_min() -> float:
    try:
        from backend.web.core import test_plans

        return test_plans.resolve_deploy_delay("") / 60.0
    except Exception:  # noqa: BLE001 — Verify's own default
        return 5.0


def _hhmm(epoch: float) -> str:
    try:
        return _dt.datetime.fromtimestamp(float(epoch)).strftime("%H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def _pr_name(pr: dict, url: str) -> str:
    n = pr.get("number")
    if isinstance(n, int) and not isinstance(n, bool):
        return "PR #%d" % n
    return "the PR (%s)" % url


# --------------------------------------------------------------------------- #
# One wait (pure but for the PR read)
# --------------------------------------------------------------------------- #
def _judge(item: dict, now: float, pr: Optional[dict]) -> Tuple[str, str]:
    """Where ``item``'s waiting wait stands → ``(seen, error)``: ``seen``
    non-empty = met (what was seen, in words); ``error`` = what stops it
    (``""``: nothing). ``pr``: the PR's last read (None for a time wait)."""
    wait = item["wait"]
    on = wait["on"]
    if on == "time":
        at = store.due_epoch({"due": wait.get("at", "")})
        if at and now >= at:
            return "the time came (%s)" % wait["at"].replace("T", " "), ""
        return "", ""
    url = wait.get("pr_url", "")
    pr = pr or {}
    if pr.get("error"):
        return "", str(pr["error"])
    state = str(pr.get("state") or "").upper()
    if state == "CLOSED":
        return "", store.CLOSED_UNMERGED
    if state != "MERGED":
        return "", ""
    merged = float(pr.get("merged_at") or 0.0)
    if not merged:
        merged = _MERGED_SEEN.setdefault(_key(url), now)
    name = _pr_name(pr, url)
    if on == "pr_merged":
        return "%s merged %s" % (name, _hhmm(merged)), ""
    delay = wait.get("delay_min")
    minutes = float(delay) if delay is not None else _deploy_delay_min()
    live_at = merged + minutes * 60.0
    if now >= live_at:
        return "%s merged %s, live from %s" % (name, _hhmm(merged), _hhmm(live_at)), ""
    return "", ""


async def _reads(items: List[dict], now: float) -> Dict[str, Optional[dict]]:
    """The PR reads this tick → ``{url key: answer}`` for every PR wait that
    may be judged now (a fresh enough cached answer, or a read made now).

    A PR closed without merging is not read again (``POST …/wait`` re-arms
    it). The PRs due a read are read oldest-read first, at most
    :data:`MAX_LOOKUPS_PER_TICK`: the rest wait for a later tick."""
    ttl: Dict[str, float] = {}
    url_of: Dict[str, str] = {}
    for item in items:
        wait = item["wait"]
        if wait["on"] not in store.WAIT_ON_PR:
            continue
        if wait.get("error") == store.CLOSED_UNMERGED:
            continue  # stops being polled
        key = _key(wait.get("pr_url", ""))
        url_of.setdefault(key, wait.get("pr_url", ""))
        ttl[key] = min(ttl.get(key, PR_BACKOFF_S), _ttl(item))
    out: Dict[str, Optional[dict]] = {}
    due = []
    for key, limit in ttl.items():
        hit = _PR_CACHE.get(key)
        if hit is not None and now - hit[0] < limit:
            out[key] = hit[1]
        else:
            due.append((hit[0] if hit else 0.0, key))
    for _, key in sorted(due)[:MAX_LOOKUPS_PER_TICK]:
        out[key] = await _read(url_of[key], now)
    return out


# --------------------------------------------------------------------------- #
# The tick
# --------------------------------------------------------------------------- #
def _emit(event: str, item: dict, data: dict) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            event,
            session=str((item.get("check") or {}).get("session") or ""),
            data=dict({"id": item.get("id", ""), "text": item.get("text", "")}, **data),
        )
    except Exception:  # noqa: BLE001 — the list shows it on its next fetch
        pass


async def _start(
    item: dict, extra: str, opener: str, rules: str, approved: str = ""
) -> dict:
    """Start the check of ``item``; a failed start is written on it (no
    retry). An agent already on it (``busy``), or an approval it waits for
    (``needs_approval``), is left alone."""
    tid = item["id"]
    try:
        if approved:
            row = await start_check(tid, extra, opener, rules, approved)
        else:
            row = await start_check(tid, extra, opener, rules)
    except Exception as err:  # noqa: BLE001 — written on the item, never raised
        row = {"id": tid, "ok": False, "code": "start_failed", "error": str(err)}
    if not row.get("ok") and row.get("code") not in (
        "busy",
        "done",
        "not_found",
        "needs_approval",
    ):
        await asyncio.to_thread(
            store.check_failed, tid, str(row.get("error") or "it could not start")
        )
    return row


async def tick(now: Optional[float] = None) -> Dict[str, List[str]]:
    """One pass → ``{"met", "started", "asked", "stopped"}`` (to-do ids):
    stop the checks that never reported, mark the starts that never
    happened, judge the time waits, then read the PRs (re-reading the clock
    after them) and judge the PR waits. ``now`` judges WAITS only (when a
    time comes, when a merge is live, how old a met wait is): a claim or a
    working check is aged by the store's own clock, the one it was stamped
    by, so a caller's ``now`` can never make a fresh claim look stale."""
    explicit = now is not None
    now = clock() if now is None else now
    out: Dict[str, List[str]] = {"met": [], "started": [], "asked": [], "stopped": []}
    try:
        stale = await asyncio.to_thread(
            store.stop_stale_checks, CHECK_TIMEOUT_MIN * 60.0
        )
    except store.StoreError:
        return out
    for item in stale:
        out["stopped"].append(item["id"])
        _emit(
            "todo.checked",
            item,
            {
                "state": "stopped",
                "detail": "The check of “%s” never reported: it needs you."
                % item.get("text", ""),
            },
        )
    # A met wait whose check never started (the server went down between
    # the flip to met and the start): never started late — it could double a
    # start that did begin — but marked, so the person sees why.
    for item in await asyncio.to_thread(store.mark_orphans, now, ORPHAN_AFTER_S):
        out["stopped"].append(item["id"])
        _emit(
            "todo.checked",
            item,
            {
                "state": "stopped",
                "detail": "The check of “%s” didn't start (%s): it needs you."
                % (
                    item.get("text", ""),
                    str((item.get("check") or {}).get("error") or "")
                    .replace("the check didn't start (", "")
                    .rstrip(")")
                    or "it never began",
                ),
            },
        )
    items = [i for i in await asyncio.to_thread(store.list_items) if store.waiting(i)]
    # The clock's waits first: they never wait behind a PR read.
    for item in items:
        if item["wait"]["on"] == "time":
            await _settle(item, now, None, out)
    pr_items = [i for i in items if i["wait"]["on"] in store.WAIT_ON_PR]
    if pr_items:
        reads = await _reads(pr_items, now)
        if not explicit:
            now = clock()  # the reads may have taken a while
        for item in pr_items:
            key = _key(item["wait"].get("pr_url", ""))
            if key in reads:  # else closed unmerged, or read on a later tick
                await _settle(item, now, reads[key], out)
    return out


async def _settle(
    item: dict, now: float, pr: Optional[dict], out: Dict[str, List[str]]
) -> None:
    """Judge one waiting wait and act on it: record a lookup's result, or
    flip it to met and start its check / ask for its approval."""
    tid = item["id"]
    wait = item["wait"]
    since = store.num(wait.get("since"))
    seen, error = _judge(item, now, pr)
    if not seen:
        if error or wait.get("error") or wait.get("flagged_at"):
            await asyncio.to_thread(store.lookup_result, tid, since, error, now)
        return
    claimed = await asyncio.to_thread(store.wait_met, tid, since, seen, now)
    if claimed is None:
        return  # someone else got there first (or it changed meanwhile)
    after, nxt = claimed
    out["met"].append(tid)
    approval = after.get("approval") or {}
    if nxt == "ask":
        out["asked"].append(tid)
        _emit(
            "todo.approval_wanted",
            after,
            {
                "what": approval.get("what", ""),
                "seen": seen,
                "detail": "Ready: %s. Approve to have an agent %s."
                % (seen, approval.get("what", "")),
            },
        )
        return
    if nxt != "check":
        return
    from . import check as _check

    # Nobody clicked: verify and report only — unless the person already
    # approved this to-do's one action (then that action, nothing else).
    rules = (
        _check.approved_rules(approval.get("what", ""))
        if approval.get("approved_at")
        else _check.UNASKED_RULES
    )
    extra = (
        _check.seen_text(seen)
        if approval.get("approved_at")
        else _check.unasked_reason(seen)  # the head of an unasked check
    )
    row = await _start(after, extra, OPENER, rules)
    if row.get("ok"):
        out["started"].append(tid)


async def start_approved(item: dict, early: bool = False) -> dict:
    """``POST …/approve``: the person approved ``item``'s one action
    (``store.approve_check`` checked it; ``item`` carries its
    ``approval.token``) → the check start's result row, with ``approved``:
    whether the approval was stamped. ``store.mark_approved`` stamps it —
    and marks an early approval's wait met — only once the check started
    and only if the to-do still says what was approved; a busy or failed
    start leaves the to-do (and its wait) untouched, to approve again."""
    from . import check as _check

    approval = item.get("approval") or {}
    wait = item.get("wait") or {}
    seen = str(wait.get("seen") or "") if wait.get("state") == "met" else ""
    extra = _check.seen_text(seen) if seen and seen != "approved early" else ""
    row = await _start(
        item,
        extra,
        "You approved it, so an agent does it",
        _check.approved_rules(approval.get("what", "")),
        str(approval.get("token") or ""),
    )
    if row.get("ok"):
        got = await asyncio.to_thread(
            store.mark_approved,
            item["id"],
            str(approval.get("token") or ""),
            str(row.get("session") or ""),
            early,
            store.num(approval.get("declined_at")),
        )
        row = dict(row, approved=bool(got and got[1]))
    return row


def enabled() -> bool:
    """The watcher runs unless ``MINDFLOCK_TODO_WAITS`` is ``0`` (the UI
    preview sets it: its sample PRs are invented)."""
    return os.environ.get("MINDFLOCK_TODO_WAITS", "1").strip() not in ("0", "false")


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
                    log.ErrorLog.Printf("to-do waits tick failed: %v", err)
            except Exception:  # noqa: BLE001
                pass
        await asyncio.sleep(TICK_SECONDS)
