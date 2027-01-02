"""Ready to check — the To-do dialog's check cards (docs/vision/todo.md
"Check cards").

A card says: this session's agent finished a piece of work that has NOT
shipped; here is what it claims it did (each claim with its evidence, or
"claim only"), here is how you check it yourself, and here are your verdict
buttons. One card per **top-level** session (no live parent) and branch:

* **discovery** — a ``session.turn_ended`` of a top-level session whose
  branch has commits not on its base branch and no merged PR files or
  refreshes its card (one git probe per turn end, off the event thread);
  so does an explicit ``report_result`` from a top-level session (the MCP
  posts ``POST /api/todo/review/report``). A slow scan (:func:`reconcile`)
  picks up idle sessions the server never saw end a turn (a restart), but
  only probes a session whose branch or diff stat moved since its last probe.
  Workers report to their parent and never get a card; neither does a
  session checking a card (below) or a Verify run session.
* **claims and steps** come from, in order: the session's ``report_result``
  (``claims`` / ``how_to_check``), its Verify plan for that branch
  (``core/test_plans.py``: agent steps → claims with the run's results as
  evidence, person steps → steps), else one claim = its last turn's summary
  with ``evidence.result = "none"``.
* **closing** — a verdict (``looks_good`` / ``dismissed``; ``sent_back``
  stays listed until the agent's next turn reopens it), its PR merging, its
  branch running out of unshipped commits, or the session closing with
  nothing unshipped. New work reopens a closed card (see :func:`_reopens`).

Actions: Works / Doesn't on a step; Looks good (carries the work as far as
the session's Fast-track level says — the ``/fast-track`` arm, the same ship
path as the button — else only marks it reviewed; never merges unless that
level is ``merge``); Send back (a MindFlock note through the mailbox, like
the To-do chat; refused with 400 ``note_required`` without the person's
note, SPEC §6.3); Have an agent check (a new session on a clean checkout of
the branch's head — ``check.py``'s create — whose ``report_result`` fills
each claim's evidence with ``by: "independent"``: the server knows the
checker by title, so it needs no extra tool).

The store is ``review.json`` next to ``todos.json`` (the Assistant's
directory), one lock, atomic writes. Every change emits ``todo.review``
(``new``: ``"ready"`` when a card (re)opens — the push rule keys on it —
else ``"changed"``; ``data: {reason, id, session, open}``).
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import os
import queue
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse

from backend.fsutil import atomic_write_text

from . import store

#: Verdict states (``open`` = waiting on the person).
VERDICTS = ("open", "looks_good", "sent_back", "dismissed")
#: The verdict a POST names → the state it stores.
VERDICT_ACTIONS = {
    "looks_good": "looks_good",
    "send_back": "sent_back",
    "dismiss": "dismissed",
    # Undo: a verdict that changed nothing outside the card (see
    # :func:`set_verdict`) goes back to waiting on the person.
    "reopen": "open",
}
STEP_RESULTS = ("works", "doesnt")
EVIDENCE_RESULTS = ("pass", "fail", "none")
EVIDENCE_BY = ("agent", "independent", "you")
#: An independent check: ``working`` until its report, ``done`` after,
#: ``stopped`` when its session went away first.
CHECK_STATES = ("working", "done", "stopped")
#: The Fast-track rungs Looks good may carry the work to.
SHIP_DEPTHS = ("commit", "push", "pr", "merge")

MAX_CLAIMS = 30
MAX_STEPS = 30
MAX_TEXT = 1000
MAX_HOW = 2000
MAX_OUTPUT = 4000
MAX_NOTE = 4000
MAX_SUMMARY = 4000
MAX_CARDS = 300
#: A closed card is kept this long (``?all=1`` shows it), then dropped.
KEEP_CLOSED_S = 14 * 86400.0
#: The slow scan: first pass, then every.
FIRST_RECONCILE_S = 20.0
RECONCILE_EVERY_S = 120.0
#: Git probes one scan may run (the rest wait for the next pass).
SCAN_PROBES = 6
#: The independent check's task (the mailbox-sized cap check.py uses).
TASK_MAX = 18000

WATCHED = frozenset(
    {
        "session.turn_ended",
        "session.turn_finishing",
        "session.deleted",
        "session.pr_state_changed",
        "session.autopilot_changed",
    }
)

_LOCK = threading.RLock()
#: title → the (branch, diff stat) the scan last probed it at.
_SEEN: Dict[str, tuple] = {}
#: Sessions whose Looks good started a ship that has not said how it ended:
#: their ``session.autopilot_changed`` events become the card's outcome
#: lines (:func:`on_autopilot`). In memory: the toast that shows them is too.
_FOLLOWING: set = set()
#: How long a ship's outcome is followed after the Looks good.
FOLLOW_S = 24 * 3600.0


class ReviewError(Exception):
    """A refused action: HTTP ``status``, a stable ``code``, a sentence."""

    def __init__(self, status: int, code: str, message: str, **extra) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        #: More for the caller (a changed carry's new ``far`` and ``words``).
        self.extra = extra

    def body(self) -> dict:
        out = {"error": self.message, "code": self.code}
        out.update(self.extra)
        return out


def _server():
    from backend.web import server

    return server


def _log(fmt: str, *args) -> None:
    try:
        from backend import log

        log.info(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
def review_path() -> Path:
    """``review.json``, next to ``todos.json`` (resolved at call time, like
    :func:`store.todos_path`, so a test's tmp dir is honoured)."""
    return store.todos_path().with_name("review.json")


#: The atomic writer (a module attribute so a test can make it fail).
_write_text = atomic_write_text


def _load() -> dict:
    """``{"cards": {id: card}, "checkers": {title: card id}}``; a missing or
    unreadable file reads as empty (cards are derived: the next turn end
    files them again)."""
    try:
        raw = json.loads(review_path().read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    cards = raw.get("cards") if isinstance(raw.get("cards"), dict) else {}
    checkers = raw.get("checkers") if isinstance(raw.get("checkers"), dict) else {}
    return {
        "cards": {k: v for k, v in cards.items() if isinstance(v, dict)},
        "checkers": {str(k): str(v) for k, v in checkers.items()},
    }


def _save(data: dict) -> None:
    path = review_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_text(path, json.dumps(data, indent=2) + "\n")


def _prune(data: dict, now: float) -> None:
    cards = data["cards"]
    for cid in [
        cid
        for cid, c in cards.items()
        if not _is_open(c) and now - _num(c.get("updated_at")) > KEEP_CLOSED_S
    ]:
        del cards[cid]
    if len(cards) > MAX_CARDS:
        order = sorted(
            cards, key=lambda k: (_is_open(cards[k]), _num(cards[k].get("updated_at")))
        )
        for cid in order[: len(cards) - MAX_CARDS]:
            del cards[cid]
    live = set(cards)
    for t in [t for t, cid in data["checkers"].items() if cid not in live]:
        del data["checkers"][t]


def _mutate(fn: Callable[[dict, float], Optional[Tuple[str, str, str]]]):
    """Run ``fn(data, now)`` under the lock; it returns ``(reason, card id,
    new)`` when it changed something (saved, then ``todo.review`` emitted
    after the lock), else ``None``."""
    with _LOCK:
        data = _load()
        now = time.time()
        change = fn(data, now)
        if change is None:
            return None
        _prune(data, now)
        _save(data)
        card = data["cards"].get(change[1])
        n = sum(1 for c in data["cards"].values() if _is_open(c))
    _emit(change[0], change[1], card or {}, change[2], n)
    return card


def _emit(reason: str, cid: str, card: dict, new: str, n: int) -> None:
    session = str(card.get("session") or "")
    data = {"reason": reason, "id": cid, "session": session, "open": n}
    if reason == "outcome":
        verdict = card.get("verdict") or {}
        data["outcome"] = str(verdict.get("outcome") or "")
        data["final"] = bool(verdict.get("outcome_final"))
    if new == "ready":
        data["detail"] = "%s finished “%s” on %s: ready for you to check." % (
            session,
            card.get("title") or session,
            card.get("branch") or "its branch",
        )
    try:
        from backend.web.core import events as _events

        _events.BUS.emit("todo.review", session=session, new=new, data=data)
    except Exception:  # noqa: BLE001 — clients refetch on the next event
        pass


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _num(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _clip(value, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _one_line(value, limit: int = MAX_TEXT) -> str:
    return _clip(" ".join(str(value or "").split()), limit)


def rename_session(old: str, new: str) -> None:
    """A session renamed (core.rename_stores): its cards follow it — their
    ``session``, their id (``rv_<session>-…``), a check in flight it runs,
    and the checker map. Quiet: the dialog refetches on the rename itself."""
    if not old or not new or old == new:
        return
    with _LOCK:
        data = _load()
        changed = False
        cards = data["cards"]
        for cid in list(cards):
            card = cards[cid]
            check = card.get("check") if isinstance(card.get("check"), dict) else None
            if check and check.get("session") == old:
                check["session"] = new
                changed = True
            if card.get("session") != old:
                continue
            card["session"] = new
            nid = card_id(new, str(card.get("branch") or ""))
            card["id"] = nid
            del cards[cid]
            cards[nid] = card
            for t, c in list(data["checkers"].items()):
                if c == cid:
                    data["checkers"][t] = nid
            changed = True
        if old in data["checkers"]:
            data["checkers"][new] = data["checkers"].pop(old)
            changed = True
        if old in _FOLLOWING:
            _FOLLOWING.discard(old)
            _FOLLOWING.add(new)
        if changed:
            _save(data)


def card_id(session: str, branch: str) -> str:
    """``rv_<session>-<6 hex of the branch>``: stable per session + branch."""
    tag = hashlib.sha1(str(branch or "").encode("utf-8")).hexdigest()[:6]
    return "rv_%s-%s" % (session, tag)


def _is_open(card: dict) -> bool:
    return (card.get("verdict") or {}).get("state") == "open" and not card.get("closed")


def _pr_number(url: str) -> Optional[int]:
    m = re.search(r"/pull/(\d+)", url or "")
    return int(m.group(1)) if m else None


# --------------------------------------------------------------------------- #
# Validation (report_result's claims / how_to_check, the REST bodies)
# --------------------------------------------------------------------------- #
def clean_claims(raw, by: str = "agent", at: Optional[float] = None) -> List[dict]:
    """``[{text, evidence?, how?, link?, result?}]`` → stored claims.

    ``evidence``: the proof (a string: the output, numbers, a URL) or an
    object ``{result?, output?, how?, link?}``. ``result``: ``pass`` /
    ``fail`` / ``none``; default ``pass`` when there is evidence or a how,
    else ``none`` (a claim only). Raises ``ValueError`` for a wrong type."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValueError("claims must be a list of {text, evidence?, how?, link?}")
    when = float(at if at is not None else time.time())
    out: List[dict] = []
    for i, item in enumerate(raw[:MAX_CLAIMS]):
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            raise ValueError("claims[%d] must be an object with text" % i)
        text = _one_line(item.get("text"))
        if not text:
            raise ValueError("claims[%d] needs text" % i)
        ev = item.get("evidence")
        output, how, link, result = "", "", "", ""
        if isinstance(ev, dict):
            output = _clip(ev.get("output"), MAX_OUTPUT)
            how = _clip(ev.get("how"), MAX_HOW)
            link = _one_line(ev.get("link"), 2000)
            result = str(ev.get("result") or "").strip().lower()
        elif ev not in (None, ""):
            if not isinstance(ev, str):
                raise ValueError("claims[%d].evidence must be a string" % i)
            output = _clip(ev, MAX_OUTPUT)
        how = _clip(item.get("how"), MAX_HOW) or how
        link = _one_line(item.get("link"), 2000) or link
        result = str(item.get("result") or result or "").strip().lower()
        if result not in EVIDENCE_RESULTS:
            result = "pass" if (output or how) else "none"
        evidence = {"result": result, "how": how, "by": by, "at": when}
        if link:
            evidence["link"] = link
        if output:
            evidence["output"] = output
        out.append({"text": text, "evidence": evidence})
    return out


def clean_steps(raw) -> List[dict]:
    """``[{text, expect}]`` → stored steps (``result: null``)."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ValueError("how_to_check must be a list of {text, expect}")
    out: List[dict] = []
    for i, item in enumerate(raw[:MAX_STEPS]):
        if isinstance(item, str):
            item = {"text": item}
        if not isinstance(item, dict):
            raise ValueError("how_to_check[%d] must be an object with text" % i)
        text = _one_line(item.get("text"))
        if not text:
            raise ValueError("how_to_check[%d] needs text" % i)
        out.append(
            {"text": text, "expect": _one_line(item.get("expect")), "result": None}
        )
    return out


# --------------------------------------------------------------------------- #
# What a session's work looks like right now (one git probe)
# --------------------------------------------------------------------------- #
def _row(title: str) -> dict:
    """The session's row in the published snapshot (in-memory)."""
    try:
        from backend.web.core import events as _events

        for row in _events.sessions_snapshot():
            if isinstance(row, dict) and row.get("title") == title:
                return row
    except Exception:  # noqa: BLE001
        pass
    return {}


def _git(wt: str, *args: str) -> Optional[str]:
    from backend.web.core import snapshot as _snap

    try:
        cp = _snap._git_run(
            ["git", "-C", wt] + list(args),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
    except Exception:  # noqa: BLE001
        return None
    if cp.returncode != 0:
        return None
    return cp.stdout.decode("utf-8", "replace").strip()


def _parent(title: str, inst, row: dict) -> str:
    if row.get("parent"):
        return str(row["parent"])
    parent = str(getattr(inst, "Parent", "") or "")
    if not parent or parent == title:
        return ""
    try:
        return parent if parent in _server().ENGINE.instances else ""
    except Exception:  # noqa: BLE001
        return ""


#: The longest task line a review card's title takes whole.
TITLE_MAX = 200


def short_name(line: str, limit: int = TITLE_MAX) -> str:
    """``line`` whole when it fits, else its first sentence (or clause up to
    a ";") when that fits, else "": a name, never a sentence chopped with
    "…" (the laptop's "Finished: <start of the task>… — does it look
    right?"; the whole task is the card's body)."""
    line = " ".join(str(line or "").split())
    if len(line) <= limit:
        return line
    first = re.split(r"(?<=[.!?;])\s+", line, maxsplit=1)[0].rstrip(";").strip()
    return first if 0 < len(first) <= limit and first != line else ""


def _headline(title: str, inst, row: dict) -> str:
    for cand in (row.get("task_headline"), getattr(inst, "Task", "") or ""):
        line = " ".join(str(cand or "").strip().split("\n")[0].split())
        if line:
            # Too long to say whole and no short first sentence: the
            # session's own title names it.
            return short_name(line) or title
    return title


def _repo_of(inst) -> str:
    try:
        root = inst.GetGitWorktree().GetRepoPath() or ""
    except Exception:  # noqa: BLE001 — raises before Start finished
        root = ""
    return str(root or "")


def on_base(p: dict) -> bool:
    """The session works directly on its base branch (an in-place session on
    ``main``): there is no branch to check before it ships, and Looks good
    would fast-track straight onto the base — so it gets no card."""
    branch = str(p.get("branch") or "")
    base = str(p.get("base") or "")
    for prefix in ("refs/heads/", "refs/remotes/", "origin/"):
        if base.startswith(prefix):
            base = base[len(prefix) :]
    return bool(branch) and branch == base


def _said(title: str, inst, row: dict) -> str:
    """The agent's last words for the card's claim, as they read: code,
    paths and commit ids kept (core.spoken.written_for). The row's
    ``last_say`` is the line for the ear, which drops them ("I committed the
    changes as on ."): only when nothing else is known."""
    try:
        from backend.web.core import spoken as _spoken

        return _spoken.written_for(title, inst) or str(row.get("last_say") or "")
    except Exception:  # noqa: BLE001
        return str(row.get("last_say") or "")


def probe(title: str) -> Optional[dict]:
    """The session's work: ``{session, parent, branch, base, ahead, head,
    diff, pr, merged, title, say, repo, folder}`` — ``None`` when it is not
    a local session with a readable worktree. Runs git (a few cheap calls):
    call it once per turn end / report, never per request."""
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return None
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt or not os.path.isdir(wt):
        return None
    row = _row(title)
    branch = _git(wt, "rev-parse", "--abbrev-ref", "HEAD") or ""
    if not branch or branch == "HEAD":
        branch = str(getattr(inst, "Branch", "") or "")
    try:
        base = str(srv._session_base_branch(inst) or "")
        fork = srv._session_fork_point(inst, wt)
    except Exception:  # noqa: BLE001
        base, fork = "", "HEAD"
    head = _git(wt, "rev-parse", "HEAD") or ""
    ahead = 0
    count = _git(wt, "rev-list", "--count", "%s..HEAD" % fork)
    if count and count.isdigit():
        ahead = int(count)
    diff = {"files": 0, "added": 0, "removed": 0}
    if ahead:
        from backend.web.core import snapshot as _snap

        stat = _snap._parse_shortstat(
            _git(wt, "diff", "--shortstat", fork, "HEAD") or ""
        )
        diff = {
            "files": stat["files"],
            "added": stat["additions"],
            "removed": stat["deletions"],
        }
    url = str(row.get("pr_url") or "")
    merged = bool(row.get("pr_merged"))
    pr = (
        {"number": _pr_number(url), "url": url, "state": "MERGED" if merged else "OPEN"}
        if url
        else None
    )
    return {
        "session": title,
        "parent": _parent(title, inst, row),
        "branch": branch,
        "base": base,
        "ahead": ahead,
        "head": head,
        "diff": diff,
        "pr": pr,
        "merged": merged,
        "title": _headline(title, inst, row),
        "say": _one_line(_said(title, inst, row), MAX_TEXT),
        "repo": _repo_of(inst) or wt,
        "folder": wt,
    }


def _verify_source(title: str, branch: str) -> Tuple[List[dict], List[dict]]:
    """``(claims, steps)`` from the session's Verify plan for ``branch``:
    agent steps are claims (the current run's results are their evidence),
    person steps are steps (a person's answer is their result)."""
    try:
        from backend.web.core import test_plans as _tp

        plan = _tp.get(title)
    except Exception:  # noqa: BLE001
        return [], []
    if not isinstance(plan, dict) or str(plan.get("branch") or "") != branch:
        return [], []
    try:
        run = _tp._current_run(plan) or {}
    except Exception:  # noqa: BLE001
        run = {}
    results = run.get("results") if isinstance(run.get("results"), dict) else {}
    claims: List[dict] = []
    steps: List[dict] = []
    for step in plan.get("steps") or []:
        if not isinstance(step, dict) or not step.get("text"):
            continue
        cell = results.get(str(step.get("id") or "")) or {}
        res = str(cell.get("result") or "")
        if step.get("actor") == "agent":
            text = _one_line(step["text"])
            if step.get("expect"):
                text = _one_line("%s — expect: %s" % (step["text"], step["expect"]))
            evidence = {
                "result": res if res in ("pass", "fail") else "none",
                "how": _clip(cell.get("note"), MAX_HOW),
                "by": "agent",
                "at": _num(cell.get("at")) or _num(run.get("at")),
            }
            claims.append({"text": text, "evidence": evidence})
        else:
            steps.append(
                {
                    "text": _one_line(step["text"]),
                    "expect": _one_line(step.get("expect")),
                    "result": {"pass": "works", "fail": "doesnt"}.get(res),
                }
            )
    return claims[:MAX_CLAIMS], steps[:MAX_STEPS]


def _sources(
    p: dict, report: Optional[dict], at: float
) -> Tuple[List[dict], List[dict], str]:
    """``(claims, steps, source)`` in the documented order."""
    claims = copy.deepcopy(list((report or {}).get("claims") or []))
    steps = copy.deepcopy(list((report or {}).get("how_to_check") or []))
    source = "report" if report else ""
    if not claims or not steps:
        v_claims, v_steps = _verify_source(p["session"], p["branch"])
        if not claims and v_claims:
            claims, source = v_claims, source or "verify"
        if not steps and v_steps:
            steps, source = v_steps, source or "verify"
    if not claims:
        text = _one_line((report or {}).get("summary") or p.get("say") or p["title"])
        claims = [
            {
                "text": text,
                "evidence": {"result": "none", "how": "", "by": "agent", "at": 0.0},
            }
        ]
        source = source or "turn"
    return claims, steps, source


# --------------------------------------------------------------------------- #
# Filing / refreshing a card
# --------------------------------------------------------------------------- #
def _blank_verdict() -> dict:
    return {"state": "open", "at": 0.0, "note": ""}


def _reopens(card: dict, why: str, head: str) -> bool:
    """Does new work reopen a card the person (or a ship) closed?

    ``sent_back``: the agent's next turn / report is its answer — reopen.
    ``dismissed``: only new commits. ``looks_good``: only a new report on new
    commits (a ship's own commit must not bring it back). A card closed
    because it shipped / merged reopens on new unshipped commits."""
    verdict = card.get("verdict") or {}
    state = verdict.get("state")
    moved = head and head != str(verdict.get("head") or card.get("head") or "")
    if state == "sent_back":
        return True
    if state == "dismissed":
        return bool(moved)
    if state == "looks_good":
        return why == "report" and bool(moved)
    if card.get("closed"):
        return bool(head and head != str(card.get("head") or ""))
    return False


def _carry(old: List[dict], new: List[dict], key: str, same_head: bool) -> None:
    """Keep the person's step answers / an independent claim's evidence
    across a refresh when the work did not move and the text is the same."""
    if not same_head:
        return
    by_text = {str(o.get("text")): o for o in old if isinstance(o, dict)}
    for item in new:
        prev = by_text.get(str(item.get("text")))
        if prev is None:
            continue
        if (
            key == "result"
            and prev.get("result") in STEP_RESULTS
            and item.get("result") is None
        ):
            item["result"] = prev["result"]
        if key == "evidence":
            ev = prev.get("evidence") or {}
            if ev.get("by") in ("independent", "you"):
                item["evidence"] = ev
                if prev.get("agent_evidence"):
                    item["agent_evidence"] = prev["agent_evidence"]


def file_card(
    p: dict, why: str, report: Optional[dict] = None, at: Optional[float] = None
):
    """File or refresh ``p``'s card (``why``: ``turn`` / ``report`` /
    ``scan`` / ``early``) → the stored card, or ``None`` when nothing changed.

    ``early`` (``session.turn_finishing``: the agent's own finish, before
    the dwell; newcomer walk N4) files only a card nobody has yet, marked
    ``early``, with no push (``new`` "changed"). The confirmed turn end or
    a report confirms it: ``early`` goes and the push (``new`` "ready")
    is sent then. :func:`withdraw_early` takes an unconfirmed one back."""
    when = float(at if at is not None else time.time())
    cid = card_id(p["session"], p["branch"])

    def fn(data: dict, now: float):
        if p["session"] in data["checkers"]:
            return None
        cards = data["cards"]
        old = cards.get(cid)
        # The last report keeps speaking for the branch until a new one.
        rep = report or (old or {}).get("report") or None
        claims, steps, source = _sources(p, rep, when)
        if old is not None and not _is_open(old) and not _reopens(old, why, p["head"]):
            return None
        if old is not None and why == "scan":
            return None  # the scan only files what nobody has seen yet
        if old is not None and why == "early":
            return None  # early files only a card nobody has yet
        same_head = old is not None and old.get("head") == p["head"]
        _carry((old or {}).get("steps") or [], steps, "result", same_head)
        _carry((old or {}).get("claims") or [], claims, "evidence", same_head)
        reopened = old is None or not _is_open(old)
        card = dict(old or {})
        card.update(
            {
                "id": cid,
                "session": p["session"],
                "title": p["title"],
                "branch": p["branch"],
                "base": p["base"],
                "ahead": p["ahead"],
                "diff": p["diff"],
                "pr": p["pr"],
                "head": p["head"],
                "repo": p["repo"],
                "claims": claims,
                "steps": steps,
                "source": source,
                "closed": "",
                "updated_at": now,
            }
        )
        if report:
            card["report"] = {
                "status": report.get("status") or "",
                "summary": _clip(report.get("summary"), MAX_SUMMARY),
                "claims": report.get("claims") or [],
                "how_to_check": report.get("how_to_check") or [],
                "at": when,
            }
        if reopened:
            card["verdict"] = _blank_verdict()
            card["finished_at"] = when
            card.setdefault("check", None)
            if old is not None and not same_head:
                card["check"] = None
        elif not same_head:
            card["finished_at"] = when
        card.setdefault("finished_at", when)
        card.setdefault("check", None)
        confirming = bool((old or {}).get("early")) and why != "early"
        if why == "early":
            card["early"] = True
        elif confirming:
            card.pop("early", None)
        if old is not None and _public(old) == _public(card) and not confirming:
            return None
        cards[cid] = card
        if why == "early":
            return ("early", cid, "changed")
        ready = reopened or confirming
        return ("ready" if ready else "refreshed", cid, "ready" if ready else "changed")

    return _mutate(fn)


def withdraw_early(title: str):
    """The agent worked again before its early finish was confirmed
    (``session.turn_finishing`` ``withdrawn``): its early card, untouched
    by the person (no verdict, no check), is taken back. The next card
    waits for the confirmed turn end."""

    def fn(data: dict, now: float):
        hit = ""
        for cid, c in list(data["cards"].items()):
            if (
                c.get("session") == title
                and c.get("early")
                and _is_open(c)
                and not c.get("check")
            ):
                del data["cards"][cid]
                hit = cid
        return ("withdrawn", hit, "changed") if hit else None

    return _mutate(fn)


def _close_session(
    title: str, reason: str, only_if: Callable[[dict], bool] = lambda c: True
):
    """Close ``title``'s open cards that ``only_if`` picks."""

    def fn(data: dict, now: float):
        hit = ""
        for cid, card in data["cards"].items():
            if card.get("session") != title or not _is_open(card) or not only_if(card):
                continue
            card["closed"] = reason
            card["updated_at"] = now
            hit = cid
        return ("closed", hit, "changed") if hit else None

    return _mutate(fn)


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
_PUBLIC = (
    "id",
    "session",
    "title",
    "branch",
    "base",
    "ahead",
    "diff",
    "pr",
    "finished_at",
    "claims",
    "steps",
    "verdict",
    "check",
    "source",
    "closed",
)


def _public(card: dict) -> dict:
    out = {k: card.get(k) for k in _PUBLIC}
    out["diff"] = out["diff"] or {"files": 0, "added": 0, "removed": 0}
    out["claims"] = out["claims"] or []
    out["steps"] = out["steps"] or []
    verdict = out["verdict"] or _blank_verdict()
    out["verdict"] = {k: verdict.get(k) for k in ("state", "at", "note")}
    out["verdict"]["shipping"] = verdict.get("shipping") or None
    out["verdict"]["outcome"] = verdict.get("outcome") or ""
    # A carry that stopped half way (core.carry): what was done, what is left.
    half = verdict.get("half")
    out["verdict"]["half"] = dict(half) if isinstance(half, dict) else None
    out["ahead"] = int(out["ahead"] or 0)
    out["finished_at"] = _num(out["finished_at"])
    out["closed"] = out["closed"] or None
    out["source"] = out["source"] or "turn"
    report = card.get("report") or {}
    out["status"] = report.get("status") or None
    out["summary"] = report.get("summary") or None
    return out


def list_cards(include_closed: bool = False) -> List[dict]:
    """The cards for ``GET /api/todo/review``: open ones (all with
    ``include_closed``), newest work first; ``live`` = its session is still
    here."""
    with _LOCK:
        cards = list(_load()["cards"].values())
    try:
        live = set(_server().ENGINE.instances.keys())
    except Exception:  # noqa: BLE001
        live = set()
    out = []
    for card in cards:
        if not include_closed and not _is_open(card):
            continue
        row = _public(card)
        row["live"] = row["session"] in live
        if _is_open(card):
            row["ship"] = ship_block(card, row["live"])
        out.append(row)
    out.sort(
        key=lambda c: (
            c["verdict"]["state"] != "open" or bool(c["closed"]),
            -c["finished_at"],
        )
    )
    return out


def open_count() -> int:
    """Open check cards (the badge's ``ready``)."""
    with _LOCK:
        return sum(1 for c in _load()["cards"].values() if _is_open(c))


def get_card(cid: str) -> Optional[dict]:
    with _LOCK:
        card = _load()["cards"].get(cid)
    return _public(card) if card else None


def _stored(cid: str) -> dict:
    with _LOCK:
        card = _load()["cards"].get(cid)
    if card is None:
        raise ReviewError(404, "not_found", "no such card")
    return card


# --------------------------------------------------------------------------- #
# report_result from a top-level session (or from a checker)
# --------------------------------------------------------------------------- #
def checker_card(title: str) -> str:
    with _LOCK:
        return _load()["checkers"].get(title, "")


def report(body: dict) -> dict:
    """``POST /api/todo/review/report`` (the MCP's ``report_result`` from a
    session with no parent) → ``{card, kind, detail}``.

    ``kind``: ``check`` (the caller is checking a card: its claims became
    that card's independent evidence), ``card`` (its card was filed or
    refreshed), ``none`` (no unshipped commits on its branch: nothing to
    check, no card). Blocking work — git — so call it off the loop."""
    if not isinstance(body, dict):
        raise ValueError("send {session, status, summary, claims?, how_to_check?}")
    session = str(body.get("session") or "").strip()
    if not session:
        raise ValueError("session is required")
    status = str(body.get("status") or "done").strip().lower()
    summary = _clip(body.get("summary"), MAX_SUMMARY)
    if body.get("details"):
        summary = _clip(summary + "\n\nDetails:\n" + str(body["details"]), MAX_SUMMARY)
    now = time.time()
    cid = checker_card(session)
    if cid:
        claims = clean_claims(body.get("claims"), by="independent", at=now)
        card = record_independent(cid, session, claims, summary, status)
        return {
            "kind": "check",
            "card": _public(card) if card else None,
            "detail": "Your check landed on the card %s." % cid,
        }
    claims = clean_claims(body.get("claims"), by="agent", at=now)
    steps = clean_steps(body.get("how_to_check"))
    # A top-level session's report reaches its project as a worker's does
    # (core.projects: a first report proposes the finish line). Never fails
    # the report.
    try:
        from backend.web.core import projects as _projects

        _projects.note_report(
            session,
            {
                "status": status,
                "claims": body.get("claims") or [],
                "how_to_check": body.get("how_to_check") or [],
            },
            summary,
        )
    except Exception:  # noqa: BLE001
        pass
    p = probe(session)
    if p is None:
        raise ReviewError(
            404,
            "not_found",
            "%s is not a local MindFlock session with a workspace here" % session,
        )
    if p["parent"]:
        raise ReviewError(
            409, "has_parent", "%s has a parent: report to it instead" % session
        )
    if p["ahead"] <= 0 or p["merged"] or on_base(p):
        return {
            "kind": "none",
            "card": None,
            "detail": (
                (
                    "You work directly on %s, its base branch: there is no "
                    "branch to check before it ships, so no card was filed. "
                    "Tell your person in chat, or add_todo for anything they "
                    "must do." % p["branch"]
                )
                if on_base(p)
                else (
                    "Nothing unshipped on %s (no commits beyond %s), so there "
                    "is nothing to check and no card was filed. Tell your "
                    "person in chat, or add_todo for anything they must do."
                    % (p["branch"] or "your branch", p["base"] or "its base")
                )
            ),
        }
    rep = {
        "status": status,
        "summary": summary,
        "claims": claims,
        "how_to_check": steps,
    }
    file_card(p, "report", rep, now)
    card = _stored(card_id(session, p["branch"]))
    return {
        "kind": "card",
        "card": _public(card),
        "detail": "Filed for your person in Needs you › To check.",
    }


def record_independent(
    cid: str, checker: str, claims: List[dict], summary: str, status: str
) -> Optional[dict]:
    """A checker's report: each of its claims fills the matching card
    claim's evidence (``by: "independent"``) — by position when the counts
    agree, else by text; anything new it found is added as a claim."""

    def fn(data: dict, now: float):
        card = data["cards"].get(cid)
        if card is None:
            return None
        mine = card.get("claims") or []
        same = len(claims) == len(mine)
        index = {str(c.get("text")).lower(): i for i, c in enumerate(mine)}
        for pos, found in enumerate(claims):
            i = pos if same else index.get(found["text"].lower())
            if i is None:
                mine.append({"text": found["text"], "evidence": found["evidence"]})
                continue
            prev = mine[i].get("evidence") or {}
            if prev.get("by") == "agent":
                mine[i]["agent_evidence"] = prev
            mine[i]["evidence"] = found["evidence"]
        card["claims"] = mine[: MAX_CLAIMS * 2]
        card["check"] = {
            "session": checker,
            "state": "done",
            "at": now,
            "status": status,
            "summary": summary,
        }
        card["updated_at"] = now
        return ("checked", cid, "changed")

    return _mutate(fn)


# --------------------------------------------------------------------------- #
# The person's actions
# --------------------------------------------------------------------------- #
def set_step(cid: str, index, result) -> dict:
    """Works / Doesn't (``None`` clears) on step ``index``."""
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError("index must be a step number (0-based)")
    if result in ("", None):
        result = None
    elif result not in STEP_RESULTS:
        raise ValueError('result must be "works", "doesnt" or null')
    box: dict = {}

    def fn(data: dict, now: float):
        card = data["cards"].get(cid)
        if card is None:
            raise ReviewError(404, "not_found", "no such card")
        steps = card.get("steps") or []
        if not 0 <= index < len(steps):
            raise ReviewError(400, "bad_step", "no step %d on this card" % index)
        box["card"] = card
        if steps[index].get("result") == result:
            return None
        steps[index]["result"] = result
        card["updated_at"] = now
        return ("step", cid, "changed")

    _mutate(fn)
    return _public(box["card"])


def _autopilot_depth(title: str) -> str:
    """The session's Fast-track rung (``""`` = none set)."""
    try:
        from backend.web.core import autopilot as _autopilot

        rec = _autopilot.get(title) or {}
    except Exception:  # noqa: BLE001
        return ""
    depth = str(rec.get("depth") or "")
    return depth if depth in SHIP_DEPTHS else ""


async def _ship(title: str, depth: str) -> Tuple[bool, str]:
    """Carry ``title`` to ``depth`` through ``POST /fast-track`` (the
    button's arm: arm-and-wait, the autopilot driver ships)."""
    srv = _server()
    resp = await srv.instance_fast_track(title, {"depth": depth})
    try:
        body = json.loads(bytes(resp.body).decode("utf-8") or "{}")
    except Exception:  # noqa: BLE001
        body = {}
    if resp.status_code >= 400:
        return False, str(body.get("error") or "status %d" % resp.status_code)
    return True, ""


#: What a Looks good says when it ships nothing (the session's Fast-track
#: has no rung): SPEC §6.3, OD-52 — never "is on its way".
NOTHING_SHIPS = "Marked reviewed — nothing ships"


def _into(card: dict) -> str:
    return str(card.get("base") or "") or "its base branch"


def _on_branch(card: dict) -> str:
    return str(card.get("branch") or "") or "its branch"


def ship_block(card: dict, live: bool) -> dict:
    """``{far, effect, label, rule}``: how far a Looks good carries this
    card's work now and the words its button says — core.carry's reach,
    read through ``core.decisions.review_now``, so the To-do card, the
    Needs you card and the press say and do one thing."""
    from backend.web.core import decisions as _decisions

    try:
        r = _decisions.review_now(dict(card, live=live))
    except Exception:  # noqa: BLE001 — never a card without its words
        return {"far": "", "effect": NOTHING_SHIPS, "label": "", "rule": ""}
    return {
        "far": r["far"],
        "effect": r["effect"],
        "label": r["label"],
        "rule": r["rule"],
    }


def _on_its_way(
    depth: str, card: dict, committed: bool = False, here: bool = False
) -> str:
    """The verdict's ``detail`` the moment a Looks good starts a ship; the
    outcome lines (:func:`outcome_line`) follow as each step lands.
    ``committed``: the agent had committed the work itself, so nothing is
    committed again (judge 10, daily 4). ``here``: a project with no remote,
    merged into main on this computer once committed (core.merge_here)."""
    if here:
        if committed:
            return "Marked reviewed. Already committed; merging %s into %s here" % (
                _on_branch(card),
                _into(card),
            )
        return "Marked reviewed. Committing %s, then merging it into %s here" % (
            _on_branch(card),
            _into(card),
        )
    if committed:
        if depth == "commit":
            return "Marked reviewed. Already committed on %s" % _on_branch(card)
        if depth == "push":
            return "Marked reviewed. Already committed; pushing %s" % _on_branch(card)
        if depth == "pr":
            return (
                "Marked reviewed. Already committed; pushing it and opening a PR "
                "into %s" % _into(card)
            )
        return (
            "Marked reviewed. Already committed; pushing it and opening a PR into "
            "%s; it merges when checks pass" % _into(card)
        )
    if depth == "commit":
        return "Marked reviewed. Committing it on %s" % _on_branch(card)
    if depth == "push":
        return "Marked reviewed. Committing and pushing %s" % _on_branch(card)
    if depth == "pr":
        return "Marked reviewed. Committing, pushing and opening a PR into %s" % (
            _into(card)
        )
    return (
        "Marked reviewed. Committing, pushing and opening a PR into %s; it "
        "merges when checks pass" % _into(card)
    )


def outcome_line(card: dict, data: dict) -> Tuple[str, bool]:
    """``(line, final)``: what a ship a Looks good started has really done,
    from one ``session.autopilot_changed`` event's data ("Committed on
    feat/x", "Pushed feat/x to origin", "PR #412 opened into main"). ``""``
    while there is nothing new to say; ``final`` once it finished or
    stopped."""
    verdict = card.get("verdict") or {}
    depth = str(verdict.get("shipping") or "")
    state = str(data.get("state") or "")
    step = str(data.get("step") or "")
    done = state == "done"
    if state == "halted":
        reason = _one_line(data.get("reason"), 200) or "it stopped"
        return "Stopped before it was done: %s" % reason, True
    url = str(data.get("url") or "") or str((card.get("pr") or {}).get("url") or "")
    num = _pr_number(url)
    pr = ("PR #%d" % num) if num else "A PR"
    if step == "merge":
        return "%s merged into %s" % (pr, _into(card)), True
    if step == "merge_here":
        # A project with no remote: merged into main on this computer
        # (core.merge_here).
        return "Merged into %s on this computer" % _into(card), True
    if step == "pr":
        before = str(verdict.get("pr_before") or "")
        verb = "is open into" if (before and before == url) else "opened into"
        return "%s %s %s" % (pr, verb, _into(card)), done or depth == "pr"
    if step == "push":
        return "Pushed %s to origin" % _on_branch(card), done
    if done:
        # Finished at the commit rung (or with nothing left to do there).
        if verdict.get("committed_before"):
            return "Already committed on %s" % _on_branch(card), True
        return "Committed on %s" % _on_branch(card), True
    return "", False


def _ahead_words(n: int) -> str:
    return "next" if n <= 0 else "%d ahead" % n


def sent_back_line(title: str) -> str:
    """What a Send back says once the note is left (judge 8 daily, finding
    6: "Sent back to api-docs." while api-docs slept behind a full slot, so
    the note waited in line). The note is left once, in the mailbox lane;
    this only says when it gets there:

    * waiting in the launch gate already: it gets the note as soon as it
      has a free slot, and how many are ahead;
    * asleep, and waking would wait (no room, or others queued first): the
      same, with how many are ahead;
    * asleep with room: it wakes and reads the note;
    * otherwise: sent back."""
    try:
        from backend.web.core import launch_gate as _gate
        from backend.web.core import sleep as _sleep
    except Exception:  # noqa: BLE001
        return "Sent back to %s." % title
    try:
        w = _gate.waiting(title)
    except Exception:  # noqa: BLE001
        w = None
    if w:
        ahead = max(0, int(w.get("position") or 1) - 1)
        return (
            "Sent back. %s waits for a free slot (%s): it gets your note as "
            "soon as it has one." % (title, _ahead_words(ahead))
        )
    try:
        asleep = _sleep.is_sleeping(title)
    except Exception:  # noqa: BLE001
        asleep = False
    if not asleep:
        return "Sent back to %s." % title
    try:
        queued = len(_gate.items())
        room = _gate.room()
    except Exception:  # noqa: BLE001
        queued, room = 0, None
    if queued or room == 0:
        return (
            "Sent back. %s is asleep and waits for a free slot (%s): it gets "
            "your note as soon as it has one." % (title, _ahead_words(queued))
        )
    return "Sent back. %s is asleep: it wakes and reads your note." % title


def send_back_text(card: dict, note: str, provider: str) -> str:
    """The MindFlock note Send back leaves for the session (one line)."""
    from backend.web.core import mailbox as _mailbox

    parts = [
        "Your person checked your work on %s (MindFlock To-do → Ready to "
        "check) and sent it back." % (card.get("branch") or "your branch")
    ]
    if note:
        parts.append("Their note: «%s»." % _mailbox.sanitize(note))
    failed = [s for s in card.get("steps") or [] if s.get("result") == "doesnt"]
    if failed:
        parts.append(
            "Steps that didn't work for them: %s."
            % "; ".join(
                "%s%s"
                % (
                    s["text"],
                    " (expected: %s)" % s["expect"] if s.get("expect") else "",
                )
                for s in failed
            )
        )
    bad = [
        c
        for c in card.get("claims") or []
        if (c.get("evidence") or {}).get("result") == "fail"
    ]
    if bad:
        parts.append(
            "Claims that failed a check: %s."
            % "; ".join(
                "%s (%s)"
                % (
                    c["text"],
                    _one_line(
                        (c["evidence"].get("output") or c["evidence"].get("how") or ""),
                        300,
                    )
                    or "no detail",
                )
                for c in bad
            )
        )
    parts.append(
        "Fix it and commit, then call %s again with claims (each backed by "
        "evidence: the command and its output) and how_to_check for anything "
        "only a person can verify." % _mailbox._tool(provider, "report_result")
    )
    return _mailbox.sanitize(" ".join(parts))


async def _reopen(cid: str, card: dict) -> dict:
    """Undo a verdict that changed nothing outside the card: a Dismiss, or a
    Looks good that shipped nothing. A Send back has typed its note into the
    agent and a Looks good with Fast-track on has started shipping: neither
    can be taken back, so both are 409 ``not_reversible``."""
    verdict = card.get("verdict") or {}
    was = verdict.get("state")
    if was == "open":
        return {"card": _public(card), "shipping": None, "detail": "Still open."}
    if was == "sent_back":
        raise ReviewError(
            409,
            "not_reversible",
            "It was sent back to the agent already, so it can't be undone",
        )
    if was == "looks_good" and verdict.get("shipping"):
        raise ReviewError(
            409,
            "not_reversible",
            "Fast-track has started carrying it on, so it can't be undone",
        )

    def fn(data: dict, now: float):
        stored = data["cards"].get(cid)
        if stored is None:
            raise ReviewError(404, "not_found", "no such card")
        stored["verdict"] = _blank_verdict()
        stored["updated_at"] = now
        return ("verdict", cid, "changed")

    out = await asyncio.to_thread(_mutate, fn)
    return {"card": _public(out), "shipping": None, "detail": "Back on your list."}


#: One press at a time per card: a second press waits, then finds it done.
_PRESS_LOCKS: Dict[str, asyncio.Lock] = {}


def _press_lock(cid: str) -> asyncio.Lock:
    lock = _PRESS_LOCKS.get(cid)
    if lock is None:
        if len(_PRESS_LOCKS) > 512:
            for k in [k for k, v in _PRESS_LOCKS.items() if not v.locked()]:
                del _PRESS_LOCKS[k]
        lock = _PRESS_LOCKS[cid] = asyncio.Lock()
    return lock


async def set_verdict(cid: str, verdict, note=None, far=None, words=None) -> dict:
    """Looks good / Send back / Dismiss → ``{card, shipping, detail}``;
    ``reopen`` takes a Dismiss or a Looks good that shipped nothing back
    (:func:`_reopen`).

    A Looks good carries the work as far as core.carry says now, and only
    if that is what the person saw: ``far`` (and ``words``, ``{label,
    effect}``) are what the pressed button showed. When how far it goes
    changed since, nothing is done (409 ``changed``, with the new words); a
    press that does not say how far is refused when the work would leave
    this computer (409 ``say_far``). Pressed twice, it is done once: the
    second press finds the verdict in and answers ``already``."""
    state = VERDICT_ACTIONS.get(str(verdict or ""))
    if state is None:
        raise ValueError(
            'verdict must be "looks_good", "send_back", "dismiss" or "reopen"'
        )
    if note is not None and not isinstance(note, str):
        raise ValueError("note must be a string")
    note = _clip(note, MAX_NOTE)
    if state == "looks_good":
        async with _press_lock(cid):
            return await _looks_good(cid, far, words, note)
    card = await asyncio.to_thread(_stored, cid)
    if state == "open":
        return await _reopen(cid, card)
    return await _decide(cid, card, state, note, "")


async def _looks_good(cid: str, far, words, note: str = "") -> dict:
    """The Yes (see :func:`set_verdict`), under the card's press lock."""
    from backend.web.core import carry as _carry
    from backend.web.core import decisions as _decisions

    card = await asyncio.to_thread(_stored, cid)
    if not _is_open(card):
        verdict = card.get("verdict") or {}
        return {
            "card": _public(card),
            "shipping": verdict.get("shipping") or None,
            "detail": verdict.get("outcome") or "Already answered.",
            "already": True,
        }
    title = str(card.get("session") or "")
    live = title in _server().ENGINE.instances
    now = await asyncio.to_thread(_decisions.review_now, dict(_public(card), live=live))
    merged = now.get("source") == "landed"
    if not merged and live:
        # Merged in a terminal before the Yes, and open work has not seen it
        # yet (judge 11, finding 2: "Shipping failed … without changing
        # anything" over merged work). Nothing is left to commit or send.
        from backend.web.core import work_open_driver as _wod

        merged = await asyncio.to_thread(_wod.merged_here, title)
    if merged:
        from backend.web.core import work_open_driver as _wod

        detail = await asyncio.to_thread(_wod.already_merged_line, title)
        return await _decide(cid, card, "looks_good", note, "", detail, committed=True)
    try:
        _carry.check_seen(now, far, words)
    except _carry.CarryError as err:
        raise ReviewError(err.status, err.code, err.message, **err.extra)
    depth = str(now.get("far") or "")
    committed = bool(now.get("committed")) and not now.get("half")
    shipping = ""
    here = bool(now.get("here")) and depth == "commit"
    if depth:
        ok, err = await _carry.ship(title, depth, here=here)
        if not ok:
            raise ReviewError(
                409,
                "ship_failed",
                "Nothing was sent: couldn't %s (%s)" % (_carry.FAR_WORDS[depth], err),
            )
        shipping = depth
        detail = _on_its_way(depth, card, committed, here=here)
        if now.get("half"):
            detail = "Doing the rest: %s" % _carry.rest_words(now["half"]["rest"])
    else:
        detail = NOTHING_SHIPS
    return await _decide(
        cid, card, "looks_good", note, shipping, detail, committed=committed
    )


async def _decide(
    cid: str,
    card: dict,
    state: str,
    note: str,
    shipping: str,
    detail: str = "",
    committed: bool = False,
) -> dict:
    """Record a verdict (and do what Send back does)."""
    title = str(card.get("session") or "")
    live = title in _server().ENGINE.instances
    if state == "looks_good":
        pass  # carried (or not) by _looks_good already
    elif state == "sent_back":
        if not live:
            raise ReviewError(
                409, "gone", "%s is closed, so it can't take it back" % title
            )
        if not note.strip():
            # A No that sends work back always carries a why (SPEC §6.3):
            # every surface (the card, the phone, the CLI) gets the same 400.
            raise ReviewError(
                400,
                "note_required",
                "Say why: %s reads your note, fixes it, and the card comes back"
                % title,
            )
        from . import ask as _ask

        await _ask.send_note(title, send_back_text(card, note, _ask.provider_of(title)))
        detail = await asyncio.to_thread(sent_back_line, title)
    else:
        detail = "Dismissed."

    def fn(data: dict, now: float):
        stored = data["cards"].get(cid)
        if stored is None:
            raise ReviewError(404, "not_found", "no such card")
        stored["verdict"] = {
            "state": state,
            "at": now,
            "note": note,
            "head": stored.get("head") or "",
            "shipping": shipping,
            "outcome": "" if shipping else detail if state == "looks_good" else "",
            # A PR that was open already is "open into", not "opened into".
            "pr_before": str((stored.get("pr") or {}).get("url") or ""),
        }
        if committed and shipping:
            # The agent committed it itself: the commit counts as done.
            stored["verdict"]["committed_before"] = True
        prev = (
            stored.get("_carried") if isinstance(stored.get("_carried"), dict) else {}
        )
        if prev.get("pr_before") is not None and shipping:
            # Doing the rest of a carry: the PR it opened is its own.
            stored["verdict"]["pr_before"] = prev["pr_before"]
        if shipping:
            stored["_carried"] = {
                "far": shipping,
                "at": now,
                "pr_before": stored["verdict"]["pr_before"],
            }
        stored["updated_at"] = now
        return ("verdict", cid, "changed")

    out = await asyncio.to_thread(_mutate, fn)
    if shipping:
        _FOLLOWING.add(title)
        # A ship that had nothing left to do may have finished already,
        # before anything was following it: read where it stands once.
        try:
            from backend.web.core import autopilot as _autopilot

            rec = _autopilot.get(title) or {}
        except Exception:  # noqa: BLE001
            rec = {}
        if rec:
            await asyncio.to_thread(on_autopilot, title, rec)
    # The Workflow report's "Sent back" share (never raises).
    from backend.web.core import rework as _rework

    await asyncio.to_thread(_rework.note_check_verdict, out or card, state, note)
    return {"card": _public(out), "shipping": shipping or None, "detail": detail}


# --------------------------------------------------------------------------- #
# Have an agent check (independent)
# --------------------------------------------------------------------------- #
def check_task(card: dict, provider: str) -> str:
    """The checking session's task: self-contained — the claims, how to
    verify them, the rules, how to report."""
    from backend.web.core import mailbox as _mailbox

    from .check import GUARDRAILS

    tool = _mailbox._tool(provider, "report_result")
    base = card.get("base") or "its base branch"
    lines = [
        "Independent check (MindFlock To-do → Ready to check, card %s)." % card["id"],
        "",
        "Session %s did work on branch %s (%d commit%s beyond %s). Your "
        "workspace is a clean checkout of that branch's head (%s) on a "
        "throwaway branch of its own. Its agent claims:"
        % (
            card.get("session"),
            card.get("branch"),
            int(card.get("ahead") or 0),
            "" if int(card.get("ahead") or 0) == 1 else "s",
            base,
            (card.get("head") or "")[:12] or "HEAD",
        ),
    ]
    claims = card.get("claims") or []
    for i, c in enumerate(claims, 1):
        ev = c.get("evidence") or {}
        said = ev.get("output") or ev.get("how") or ""
        lines.append(
            "%d. %s — its evidence: %s"
            % (i, c.get("text"), _one_line(said, 600) if said else "none (claim only)")
        )
    steps = card.get("steps") or []
    if steps:
        lines += ["", "It asked the person to check by hand (verify what you can):"]
        for s in steps:
            lines.append(
                "- %s%s"
                % (s["text"], " → expect: %s" % s["expect"] if s.get("expect") else "")
            )
    lines += [
        "",
        "Verify EACH claim yourself, from scratch, on this checkout: read the "
        "commits (git log/diff %s..HEAD), run the tests and commands that "
        "would prove or disprove it, and do not take the agent's evidence on "
        "trust. Do not commit, push or open a pull request: this checkout is "
        "throwaway." % (base if card.get("base") else "the base"),
        "",
        "Rules: " + GUARDRAILS,
        "",
        'Report once, when done, with %s: status="done", summary=your '
        "verdict in a few sentences, claims=[one entry per claim above, in "
        'the same order and with the same text: {text, result: "pass" | '
        '"fail" | "none" (couldn\'t tell), how: what you ran, evidence: '
        "the output that shows it}], plus a claim for anything broken you "
        "found that is not listed. Your person reads it on the card, not in "
        "this terminal." % tool,
    ]
    text = "\n".join(lines)
    if len(text) > TASK_MAX:
        text = text[: TASK_MAX - 2] + "\n…"
    return text


async def start_check(cid: str) -> dict:
    """Start an independent check of card ``cid`` → ``{card, session,
    detail}``; refusals raise :class:`ReviewError` (404, 409 ``busy`` /
    ``need_folder``, 502 ``start_failed``)."""
    from backend.web.addons.followup import runner as _fu
    from backend.web.core import session_create

    card = await asyncio.to_thread(_stored, cid)
    srv = _server()
    check = card.get("check") or {}
    if check.get("state") == "working" and check.get("session") in srv.ENGINE.instances:
        raise ReviewError(
            409, "busy", "%s is already checking this one." % check["session"]
        )
    ctx = await asyncio.to_thread(_fu.session_context, str(card.get("session") or ""))
    repo = str(ctx.get("repo_path") or card.get("repo") or "")
    if not repo or not os.path.isdir(repo):
        raise ReviewError(
            409, "need_folder", "The repository of %s is gone." % card.get("session")
        )
    title = _fu.check_title("review " + str(card.get("session") or ""), _fu.title_taken)
    try:
        program = str(srv.ENGINE.default_program() or "")
    except Exception:  # noqa: BLE001
        program = ""
    provider = os.path.basename(program.split()[0]) if program.split() else ""
    payload = {
        "title": title,
        "repo_path": repo,
        "prompt": check_task(card, provider),
        "base_ref": str(card.get("head") or card.get("branch") or ""),
    }
    if card.get("base"):
        payload["base_branch"] = str(card["base"])
    status, body = await session_create.create_result(payload)
    if status >= 400:
        raise ReviewError(
            502,
            "start_failed",
            "Couldn't start a session to check it: %s"
            % (body.get("error") or "status %d" % status),
        )
    title = str(body.get("title") or title)

    def fn(data: dict, now: float):
        stored = data["cards"].get(cid)
        if stored is None:
            return None
        data["checkers"][title] = cid
        stored["check"] = {"session": title, "state": "working", "at": now}
        stored["updated_at"] = now
        return ("checking", cid, "changed")

    out = await asyncio.to_thread(_mutate, fn)
    return {
        "card": _public(out) if out else None,
        "session": title,
        "detail": "Started %s to check it. Its findings show up on the card." % title,
    }


# --------------------------------------------------------------------------- #
# Events + the slow scan
# --------------------------------------------------------------------------- #
def on_turn_end(title: str, at: Optional[float] = None, why: str = "turn") -> None:
    """A session's turn ended: file / refresh / close its card."""
    if checker_card(title):
        return
    try:
        from backend.web.core import test_plans as _tp

        if _tp.find_by_run_session(title):
            return
    except Exception:  # noqa: BLE001
        pass
    p = probe(title)
    if p is None or p["parent"] or on_base(p):
        return
    if p["merged"]:
        _close_session(title, "merged")
        return
    if p["ahead"] <= 0:
        _close_session(title, "shipped", lambda c: c.get("branch") == p["branch"])
        return
    file_card(p, why, None, at)


def on_moved(title: str, where: str) -> None:
    """``title`` moved to the computer ``where``: its work, and the checking
    of it, went with it. Its open cards here close (its unshipped work is
    there now), so "Ready to review" is not left on a computer that no
    longer has the session."""
    _close_session(title, "moved to %s" % (where or "another computer"))


#: Why a card closed when its session was Deleted (not Closed): Reopen
#: brings exactly these back (:func:`on_reopened`).
DELETED = "session_deleted"


def on_deleted(title: str, deleted: bool = False) -> None:
    """A session ended: a checker that never reported leaves its card's check
    ``stopped``. Closed, its cards with nothing unshipped close. Deleted
    (``deleted``), every open card of it closes: the person is done with it,
    and a "does it look right?" whose Yes has nothing left to act on never
    stays in Needs you (the lead's ruling); Reopen brings them back."""

    def fn(data: dict, now: float):
        hit = ""
        cid = data["checkers"].pop(title, "")
        card = data["cards"].get(cid) if cid else None
        if card is not None:
            if (card.get("check") or {}).get("state") == "working":
                card["check"]["state"] = "stopped"
                card["updated_at"] = now
            hit = cid
        for k, c in data["cards"].items():
            if c.get("session") != title or not _is_open(c):
                continue
            pr = c.get("pr") or {}
            if deleted:
                c["closed"] = DELETED
                c["updated_at"] = now
                hit = k
            elif int(c.get("ahead") or 0) <= 0 or pr.get("state") == "MERGED":
                c["closed"] = "session_closed"
                c["updated_at"] = now
                hit = k
        return (
            ("closed", hit, "changed")
            if hit
            else (("checker", "", "changed") if cid else None)
        )

    _mutate(fn)
    _SEEN.pop(title, None)


def on_reopened(title: str) -> None:
    """``title`` was reopened: the cards its Delete closed are open again,
    as they were (their verdict was never given)."""

    def fn(data: dict, now: float):
        hit = ""
        for k, c in data["cards"].items():
            if c.get("session") == title and c.get("closed") == DELETED:
                c["closed"] = ""
                c["updated_at"] = now
                hit = k
        # A change, not "ready": the person who reopened it needs no notice.
        return ("reopened", hit, "changed") if hit else None

    _mutate(fn)


def on_pr_state(title: str, new: str, url: str = "") -> None:
    state = str(new or "").upper()

    def fn(data: dict, now: float):
        hit = ""
        for cid, card in data["cards"].items():
            if card.get("session") != title:
                continue
            pr = dict(card.get("pr") or {})
            if url:
                pr["url"] = url
                pr["number"] = _pr_number(url)
            if not pr.get("url"):
                continue
            if pr.get("state") == state:
                continue
            pr["state"] = state or "OPEN"
            card["pr"] = pr
            if state == "MERGED" and _is_open(card):
                card["closed"] = "merged"
            card["updated_at"] = now
            hit = cid
        return ("pr", hit, "changed") if hit else None

    _mutate(fn)


def on_autopilot(title: str, data: dict) -> None:
    """A Fast-track step landed for ``title``: when a Looks good started that
    ship, the card's ``verdict.outcome`` becomes what it really did and a
    ``todo.review`` event (``reason: "outcome"``, ``data.outcome``,
    ``data.final``) carries the line to the toast."""
    if title not in _FOLLOWING:
        return
    box = {"final": False, "line": ""}

    halted = str(data.get("state") or "") == "halted"
    rec: dict = {}
    if halted:
        # What really happened before it stopped (the event leaves out the
        # commit count): the whole record.
        try:
            from backend.web.core import autopilot as _autopilot

            rec = _autopilot.get(title) or {}
        except Exception:  # noqa: BLE001
            rec = {}

    def fn(data_: dict, now: float):
        from backend.web.core import carry as _carry

        hit = ""
        for cid, card in data_["cards"].items():
            verdict = card.get("verdict") or {}
            if (
                card.get("session") != title
                or verdict.get("state") != "looks_good"
                or not verdict.get("shipping")
                or verdict.get("outcome_final")
                or now - _num(verdict.get("at")) > FOLLOW_S
            ):
                continue
            line, final = outcome_line(card, data)
            if halted:
                # Half done: say which steps happened, and put the card back
                # with the rest on its one button (core.carry).
                far = str(verdict.get("shipping") or "")
                done = _carry.steps_done(
                    dict(rec, **{k: v for k, v in data.items() if v}),
                    str(verdict.get("pr_before") or ""),
                )
                if verdict.get("committed_before") and "commit" not in done:
                    done.insert(0, "commit")
                rest = _carry.rest_of(far, done)
                reason = _one_line(data.get("reason") or rec.get("reason"), 200)
                line = _carry.half_line(done, rest, reason)
                if rest:
                    card["verdict"] = dict(
                        _blank_verdict(),
                        half={
                            "far": far,
                            "done": done,
                            "rest": rest,
                            "reason": reason,
                            "at": now,
                        },
                        outcome=line,
                        outcome_final=True,
                    )
                    card["updated_at"] = now
                    box["line"], box["final"] = line, True
                    hit = cid
                    continue
            if not line or (line == verdict.get("outcome") and not final):
                continue
            verdict["outcome"] = line
            verdict["outcome_final"] = bool(final)
            card["updated_at"] = now
            box["line"], box["final"] = line, bool(final)
            hit = cid
        return ("outcome", hit, "changed") if hit else None

    card = _mutate(fn)
    if card is None:
        # Nothing new; stop following once no card is left waiting on it.
        with _LOCK:
            cards = list(_load()["cards"].values())
        now = time.time()
        if not any(
            c.get("session") == title
            and (c.get("verdict") or {}).get("shipping")
            and not (c.get("verdict") or {}).get("outcome_final")
            and now - _num((c.get("verdict") or {}).get("at")) <= FOLLOW_S
            for c in cards
        ):
            _FOLLOWING.discard(title)
    elif box["final"]:
        _FOLLOWING.discard(title)


def handle(env: dict) -> None:
    event = env.get("event")
    title = str(env.get("session") or "")
    if not title or "::" in title:
        return
    if event == "session.turn_ended":
        on_turn_end(title, _num(env.get("ts")) or None)
    elif event == "session.turn_finishing":
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        if data.get("withdrawn"):
            withdraw_early(title)
        else:
            on_turn_end(title, _num(env.get("ts")) or None, why="early")
    elif event == "session.deleted":
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        # core.session_end: a Close says {"closed": true}; a Delete does not.
        on_deleted(title, deleted=not data.get("closed"))
    elif event == "session.pr_state_changed":
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        on_pr_state(title, str(env.get("new") or ""), str(data.get("url") or ""))
    elif event == "session.autopilot_changed":
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        on_autopilot(title, data)


def _scan_key(row: dict) -> tuple:
    ds = row.get("diff_stat") if isinstance(row.get("diff_stat"), dict) else {}
    return (
        str(row.get("branch") or ""),
        ds.get("files"),
        ds.get("additions"),
        ds.get("deletions"),
        bool(row.get("pr_merged")),
    )


def reconcile(limit: int = SCAN_PROBES) -> int:
    """The slow pass: file a card for an idle top-level session with
    unshipped commits that no turn end announced (a restart, a session the
    server adopted). Probes only rows whose branch/diff moved since their
    last probe; returns how many it probed."""
    try:
        from backend.web.core import events as _events

        rows = list(_events.sessions_snapshot())
    except Exception:  # noqa: BLE001
        return 0
    with _LOCK:
        data = _load()
    have = {c.get("session") for c in data["cards"].values()}
    live = set()
    probed = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "")
        live.add(title)
        if not title or "::" in title or row.get("parent") or title in data["checkers"]:
            continue
        ds = row.get("diff_stat")
        if not isinstance(ds, dict) or not ds.get("files") or row.get("pr_merged"):
            continue
        if str(row.get("activity") or "") != "idle" or title in have:
            continue
        key = _scan_key(row)
        if _SEEN.get(title) == key:
            continue
        if probed >= limit:
            break
        _SEEN[title] = key
        probed += 1
        try:
            on_turn_end(title, None, why="scan")
        except Exception as err:  # noqa: BLE001
            _log("todo review: scan of %s failed: %s", title, err)
    for title in [t for t in _SEEN if t not in live]:
        _SEEN.pop(title, None)
    return probed


_STOP = object()


class ReviewSources:
    """Bus subscription + one daemon thread (events, then the slow scan)."""

    def __init__(self) -> None:
        self._q: "queue.Queue" = queue.Queue(maxsize=2000)
        self._thread: Optional[threading.Thread] = None
        self._unsub: Optional[Callable[[], None]] = None

    def on_event(self, env: dict) -> None:
        try:
            if isinstance(env, dict) and env.get("event") in WATCHED:
                self._q.put_nowait(env)
        except Exception:  # noqa: BLE001 — a full queue: the scan catches up
            pass

    def start(self, subscribe: Callable) -> None:
        if self._thread is not None:
            return
        self._unsub = subscribe("*", self.on_event)
        self._thread = threading.Thread(
            target=self._run, name="mf-todo-review", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        if self._unsub is not None:
            try:
                self._unsub()
            except Exception:  # noqa: BLE001
                pass
            self._unsub = None
        try:
            self._q.put_nowait(_STOP)
        except Exception:  # noqa: BLE001
            pass

    def _run(self) -> None:
        due = time.time() + FIRST_RECONCILE_S
        while True:
            try:
                env = self._q.get(timeout=max(0.1, due - time.time()))
            except queue.Empty:
                env = None
            if env is _STOP:
                return
            if env is not None:
                try:
                    handle(env)
                except Exception as err:  # noqa: BLE001 — never stop the worker
                    _log("todo review: %s failed: %s", env.get("event"), err)
            if time.time() >= due:
                try:
                    reconcile()
                except Exception as err:  # noqa: BLE001
                    _log("todo review: scan failed: %s", err)
                due = time.time() + RECONCILE_EVERY_S


# --------------------------------------------------------------------------- #
# Routes (mounted on the To-do router by __init__.py)
# --------------------------------------------------------------------------- #
def register(router) -> None:
    """Add the ``/review`` routes to the To-do router (prefix ``/api/todo``)."""

    def _err(status: int, message: str, code: str = "bad_request") -> JSONResponse:
        return JSONResponse({"error": message, "code": code}, status_code=status)

    async def _json(request: Request):
        try:
            return await request.json()
        except Exception:  # noqa: BLE001
            return None

    async def _guard(coro):
        try:
            return JSONResponse(await coro)
        except ValueError as err:
            return _err(400, str(err))
        except ReviewError as err:
            return JSONResponse(err.body(), status_code=err.status)
        except OSError as err:
            return _err(500, "couldn't save the card: %s" % err, "io")

    @router.get("/review")
    async def get_review(all: str = "") -> JSONResponse:
        wide = all.strip().lower() in ("1", "true", "yes")
        return JSONResponse({"cards": await asyncio.to_thread(list_cards, wide)})

    @router.post("/review/report")
    async def post_report(request: Request) -> JSONResponse:
        body = await _json(request)
        return await _guard(asyncio.to_thread(report, body))

    @router.post("/review/{cid}/step")
    async def post_step(cid: str, request: Request) -> JSONResponse:
        body = await _json(request)
        if not isinstance(body, dict):
            return _err(400, 'send {"index": 0, "result": "works"|"doesnt"|null}')

        async def run():
            card = await asyncio.to_thread(
                set_step, cid, body.get("index"), body.get("result")
            )
            return {"card": card}

        return await _guard(run())

    @router.post("/review/{cid}/verdict")
    async def post_verdict(cid: str, request: Request) -> JSONResponse:
        body = await _json(request)
        if not isinstance(body, dict):
            return _err(
                400,
                'send {"verdict": "looks_good"|"send_back"|"dismiss"|"reopen", '
                '"note"?, "far"?, "words"?}',
            )
        return await _guard(
            set_verdict(
                cid,
                body.get("verdict"),
                body.get("note"),
                far=body.get("far"),
                words=body.get("words"),
            )
        )

    @router.post("/review/{cid}/check")
    async def post_check(cid: str) -> JSONResponse:
        return await _guard(start_check(cid))
