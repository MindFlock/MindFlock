"""Sent back — how often the PERSON told an agent its finished work was not
right, against how often they took it (the Workflow report's "Sent back"
card, ``GET /api/workflow/sent-back``).

A climbing share means the agents are handing over work that doesn't hold
up: tighten the checks (Verify steps, tests) before handing them bigger jobs.

What is recorded (one JSON line per event, ``kind``):

* rejected — the person said no:
  ``sent_back``    Ready to check → Send back (``addons/todo/review.set_verdict``;
                   the phone's review page posts the same route);
  ``not_verified`` a Verify waiting on a person answered "Not verified…" (or
                   with a step answered fail): the run settled ``failed``
                   (``POST /api/test-plans/{id}/confirm``);
  ``step_failed``  a person's Fail on a walkthrough step that turned the
                   checklist from not-failed to failed — once per transition,
                   like ``session.test_plan_step_failed``
                   (``POST /api/test-plans/{id}/result``).
* accepted — the person (or the merge) took it:
  ``looks_good``   Ready to check → Looks good;
  ``verified``     a Verify confirmed by a person (the confirm route, a
                   route's "Verified" / Done on its Verify stop), or a person's
                   last answer on a walkthrough that leaves it passed;
  ``merged``       the session's PR merged (``session.pr_state_changed`` →
                   MERGED, recorded by the Workflow extension).

NOT recorded: an agent's own retries, failed hooks, CI failures, and a
route's Retry after a failed check (the check said no, not the person; a
person's own Verify answer on a route is recorded above), and Dismiss.

Counting (:func:`summary`, pure): every rejection counts, except that two
rejections of the same Verify run (a step's Fail, then "Not verified" on that
run) count once. An acceptance counts once per round of work — the same work
(repo + branch, else the session when no branch is known) accepted again with no rejection in between
within :data:`ROUND_S` (Looks good, then the PR it ships merging) is one
acceptance, not two.

The file is ``~/.mindflock/rework.jsonl`` (mode 0600; ``$MINDFLOCK_REWORK_FILE``
redirects it, the home guard refuses the real one under pytest). Appends are
one write each; past :data:`_COMPACT_EVERY` appends the file is rewritten
atomically without rows older than :data:`RETENTION_S`. A session rename
rewrites its records' ``session`` (``core.rename_stores``), so the round rule
still sees one piece of work.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Dict, Iterable, List, Optional

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_text

__all__ = [
    "REJECTED",
    "ACCEPTED",
    "KINDS",
    "path",
    "append",
    "read",
    "record",
    "rename_session",
    "summary",
    "note_check_verdict",
    "note_verify",
    "note_step_failed",
    "note_verify_passed",
    "on_event",
]

FILE = "rework.jsonl"
REJECTED = ("sent_back", "not_verified", "step_failed")
ACCEPTED = ("looks_good", "verified", "merged")
KINDS = REJECTED + ACCEPTED
#: Where the person said it (``surface``).
SURFACES = ("check", "verify", "route", "pr")

#: Rows older than this are dropped at compaction.
RETENTION_S = 180 * 86400.0
_COMPACT_EVERY = 2000
MAX_NOTE = 500
MAX_FIELD = 300
WEEK_S = 7 * 86400.0
#: Below this many judged pieces of work in a 7-day span the share is not
#: worth a percentage (1 of 1 is not "100%") and no trend is drawn.
MIN_SAMPLE = 5
#: A change of at least this many points between the two 7-day spans is a
#: trend; less is flat.
TREND_POINTS = 0.10
#: Acceptances of the same work this close together, with no rejection in
#: between, are one round (Looks good → its PR merging days later).
ROUND_S = 14 * 86400.0
TOP_REPOS = 5
TOP_NOTES = 6

_LOCK = threading.Lock()
_appended = 0


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
def path() -> str:
    env = os.environ.get("MINDFLOCK_REWORK_FILE")
    if env:
        return guard(env, "sent-back store")
    return guard(os.path.join(GetConfigDir(), FILE), "sent-back store")


def _lines(rows: Iterable[dict]) -> str:
    return "".join(
        json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n" for r in rows
    )


def _parse(p: str) -> List[dict]:
    rows: List[dict] = []
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue  # a torn last line from a crash mid-write
                if isinstance(obj, dict) and obj.get("kind") in KINDS:
                    try:
                        obj["ts"] = float(obj.get("ts") or 0)
                    except (TypeError, ValueError):
                        continue
                    rows.append(obj)
    except OSError:
        return []
    return rows


def _rewrite_locked(p: str, rows: List[dict]) -> None:
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    atomic_write_text(p, _lines(rows), mode=0o600, prefix=".rework.")


def append(row: dict) -> None:
    """Append one record (one write, so a crash never leaves half of it)."""
    global _appended
    payload = _lines([row])
    with _LOCK:
        p = path()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(payload)
        _appended += 1
        if _appended >= _COMPACT_EVERY:
            cutoff = time.time() - RETENTION_S
            _rewrite_locked(p, [r for r in _parse(p) if r["ts"] >= cutoff])
            _appended = 0


def read(since: Optional[float] = None) -> List[dict]:
    """Every record (optionally since an epoch), oldest first."""
    with _LOCK:
        rows = _parse(path())
    if since is not None:
        rows = [r for r in rows if r["ts"] >= since]
    rows.sort(key=lambda r: r["ts"])
    return rows


def _clip(value, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def record(
    kind: str,
    session: str,
    *,
    repo: str = "",
    branch: str = "",
    note: str = "",
    surface: str = "",
    ref: str = "",
    now: Optional[float] = None,
) -> dict:
    """Append one event and return it. ``ValueError`` for an unknown kind;
    an unwritable file raises (callers go through the ``note_*`` helpers,
    which never do)."""
    if kind not in KINDS:
        raise ValueError("unknown kind %r" % kind)
    row = {
        "ts": float(time.time() if now is None else now),
        "kind": kind,
        "session": _clip(session, MAX_FIELD),
        "repo": _clip(repo, MAX_FIELD),
        "branch": _clip(branch, MAX_FIELD),
        "surface": surface if surface in SURFACES else "",
    }
    if note and kind in REJECTED:
        row["note"] = _clip(note, MAX_NOTE)
    if ref:
        row["ref"] = _clip(ref, MAX_FIELD)
    append(row)
    return row


def rename_session(old: str, new: str) -> None:
    """A session renamed: its records follow it (the round rule keys on it)."""
    if not old or not new or old == new:
        return
    with _LOCK:
        p = path()
        rows = _parse(p)
        hit = False
        for r in rows:
            if r.get("session") == old:
                r["session"] = new
                hit = True
        if hit:
            _rewrite_locked(p, rows)


# --------------------------------------------------------------------------- #
# The summary (pure)
# --------------------------------------------------------------------------- #
def _verdict(kind: str) -> str:
    return "rejected" if kind in REJECTED else "accepted"


def _work_key(r: dict) -> str:
    repo, branch = str(r.get("repo") or ""), str(r.get("branch") or "")
    if branch:
        return "b:%s\n%s" % (repo, branch)
    return "s:%s" % (r.get("session") or "")


def counted(records: Iterable[dict]) -> List[dict]:
    """The records that count, oldest first (see the module docstring):
    a Verify run's second rejection and an acceptance of work already accepted
    this round are dropped."""
    out: List[dict] = []
    seen_refs: set = set()
    #: work key -> ts of its counted acceptance, cleared by a rejection.
    accepted_at: Dict[str, float] = {}
    for r in sorted(
        (r for r in records if r.get("kind") in KINDS), key=lambda r: float(r["ts"])
    ):
        key = _work_key(r)
        if r["kind"] in REJECTED:
            ref = str(r.get("ref") or "")
            if ref:
                if ref in seen_refs:
                    continue
                seen_refs.add(ref)
            accepted_at.pop(key, None)
            out.append(r)
            continue
        last = accepted_at.get(key)
        if last is not None and float(r["ts"]) - last < ROUND_S:
            continue
        accepted_at[key] = float(r["ts"])
        out.append(r)
    return out


def _span(rows: List[dict], start: float, end: float) -> dict:
    rej = sum(1 for r in rows if start <= r["ts"] < end and r["kind"] in REJECTED)
    acc = sum(1 for r in rows if start <= r["ts"] < end and r["kind"] in ACCEPTED)
    judged = rej + acc
    return {
        "start": start,
        "end": end,
        "rejected": rej,
        "accepted": acc,
        "judged": judged,
        "rate": (rej / judged) if judged else None,
        "enough": judged >= MIN_SAMPLE,
    }


def _repo_name(repo: str) -> str:
    repo = str(repo or "").rstrip("/\\")
    return os.path.basename(repo.replace("\\", "/")) or repo


def summary(records: Iterable[dict], now: float, weeks: int = 8) -> dict:
    """The "Sent back" card's numbers (pure).

    ``weeks``: per 7-day span ending at ``now``, oldest first, each
    ``{start, end, rejected, accepted, judged, rate, enough}`` (``rate`` is
    rejected / judged, ``None`` with nothing judged). ``current`` is the last
    7 days, ``previous`` the 7 before. ``trend``: ``"up"`` / ``"down"`` when
    both spans judged at least :data:`MIN_SAMPLE` and the share moved by
    :data:`TREND_POINTS` or more, ``"flat"`` when it moved less,
    ``"too_little"`` otherwise. ``advise``: the share rose on a meaningful
    sample. ``repos``: the repos with the most sent back over the weeks shown.
    ``notes``: the person's own words when they sent work back, newest first.
    """
    weeks = max(1, int(weeks))
    lo = now - weeks * WEEK_S
    rows = [r for r in counted(records) if lo <= r["ts"] < now + 1.0]
    spans = [
        _span(rows, now - (weeks - i) * WEEK_S, now - (weeks - i - 1) * WEEK_S)
        for i in range(weeks)
    ]
    # The last span ends at ``now``: an event stamped this very second is in.
    spans[-1] = _span(rows, spans[-1]["start"], now + 1.0)
    spans[-1]["end"] = now
    current = spans[-1]
    previous = spans[-2] if weeks >= 2 else _span(rows, now - 2 * WEEK_S, now - WEEK_S)
    if current["enough"] and previous["enough"]:
        delta = current["rate"] - previous["rate"]
        if delta >= TREND_POINTS:
            trend = "up"
        elif delta <= -TREND_POINTS:
            trend = "down"
        else:
            trend = "flat"
    else:
        trend = "too_little"

    per: Dict[str, dict] = {}
    for r in rows:
        repo = str(r.get("repo") or "")
        if not repo:
            continue
        e = per.setdefault(
            repo,
            {"repo": repo, "name": _repo_name(repo), "rejected": 0, "accepted": 0},
        )
        e[_verdict(r["kind"])] += 1
    repos = []
    for e in per.values():
        e["judged"] = e["rejected"] + e["accepted"]
        e["rate"] = e["rejected"] / e["judged"] if e["judged"] else None
        repos.append(e)
    repos.sort(key=lambda e: (-e["rejected"], -e["judged"], e["name"]))

    notes = [
        {
            "ts": r["ts"],
            "kind": r["kind"],
            "session": r.get("session") or "",
            "repo": _repo_name(r.get("repo") or ""),
            "surface": r.get("surface") or "",
            "note": r["note"],
        }
        for r in reversed(rows)
        if r["kind"] in REJECTED and r.get("note")
    ][:TOP_NOTES]

    total_rej = sum(s["rejected"] for s in spans)
    total_acc = sum(s["accepted"] for s in spans)
    return {
        "now": now,
        "weeks": spans,
        "current": current,
        "previous": previous,
        "trend": trend,
        "advise": trend == "up",
        "total": {
            "rejected": total_rej,
            "accepted": total_acc,
            "judged": total_rej + total_acc,
        },
        "repos": [e for e in repos if e["rejected"]][:TOP_REPOS],
        "notes": notes,
        "min_sample": MIN_SAMPLE,
    }


# --------------------------------------------------------------------------- #
# Recording sites (each never raises: a recording failure never breaks the
# action it describes)
# --------------------------------------------------------------------------- #
def _log(msg: str, err: BaseException) -> None:
    try:
        from backend import log

        log.info("sent-back store: %s: %s", msg, err)
    except Exception:  # noqa: BLE001
        pass


def note_check_verdict(
    card: dict, state: str, note: str = "", surface: str = "check"
) -> None:
    """Ready to check: ``sent_back`` / ``looks_good`` on ``card`` (Dismiss is
    neither)."""
    if state not in ("sent_back", "looks_good"):
        return
    try:
        card = card if isinstance(card, dict) else {}
        record(
            state,
            str(card.get("session") or ""),
            repo=str(card.get("repo") or ""),
            branch=str(card.get("branch") or ""),
            note=note,
            surface=surface,
        )
    except Exception as err:  # noqa: BLE001
        _log("check verdict", err)


def _run_of(plan: dict) -> dict:
    runs = plan.get("runs") if isinstance(plan.get("runs"), list) else []
    return runs[-1] if runs and isinstance(runs[-1], dict) else {}


def _plan_ref(plan: dict) -> str:
    return "verify:%s:%s" % (plan.get("id") or "", _run_of(plan).get("at") or "")


def _plan_record(kind: str, plan: dict, note: str, surface: str) -> None:
    record(
        kind,
        str(plan.get("title") or plan.get("id") or ""),
        repo=str(plan.get("repo_root") or ""),
        branch=str(plan.get("branch") or ""),
        note=note,
        surface=surface,
        ref=_plan_ref(plan),
    )


def note_verify(plan: Optional[dict], note: str = "", surface: str = "verify") -> None:
    """A person confirmed a Verify: its newest run settled ``passed`` →
    ``verified``, ``failed`` → ``not_verified`` (anything else: nothing)."""
    try:
        if not isinstance(plan, dict):
            return
        outcome = _run_of(plan).get("outcome")
        if outcome == "passed":
            _plan_record("verified", plan, "", surface)
        elif outcome == "failed":
            _plan_record("not_verified", plan, note, surface)
    except Exception as err:  # noqa: BLE001
        _log("verify", err)


def note_step_failed(plan: Optional[dict], step_id: str, note: str = "") -> None:
    """A person's Fail turned a walkthrough from not-failed to failed."""
    try:
        if not isinstance(plan, dict):
            return
        text = note
        if not text:
            for st in plan.get("steps") or []:
                if isinstance(st, dict) and st.get("id") == step_id:
                    text = "Failed: %s" % (st.get("text") or "")
                    break
        _plan_record("step_failed", plan, text, "verify")
    except Exception as err:  # noqa: BLE001
        _log("step failed", err)


def note_verify_passed(plan: Optional[dict]) -> None:
    """A person's last answer on a walkthrough left it passed."""
    try:
        if not isinstance(plan, dict):
            return
        run = _run_of(plan)
        # A self-verify's run settles an ``outcome``; a walk a person did on
        # their own has only the steps' ``verdict``.
        outcome = run.get("outcome") or (
            "passed" if run.get("verdict") == "pass" else ""
        )
        if outcome == "passed":
            _plan_record("verified", plan, "", "verify")
    except Exception as err:  # noqa: BLE001
        _log("verify passed", err)


def _instance_facts(title: str) -> tuple:
    """``(repo root, branch)`` of a live session, ``("", "")`` when unknown."""
    try:
        from backend.web import server

        inst = server.ENGINE.instances.get(title)
        if inst is None:
            return "", ""
        branch = str(getattr(inst, "Branch", "") or "")
        try:
            repo = str(inst.GetGitWorktree().GetRepoPath() or "")
        except Exception:  # noqa: BLE001 — raises before Start finished
            repo = ""
        return repo, branch
    except Exception:  # noqa: BLE001
        return "", ""


def on_event(env: dict) -> None:
    """A bus envelope: a local session's PR merged → ``merged``. Never raises."""
    try:
        if str(env.get("event") or "") != "session.pr_state_changed":
            return
        if str(env.get("new") or "").upper() != "MERGED":
            return
        title = str(env.get("session") or "")
        if not title or "::" in title:  # a peer's session is its own device's
            return
        repo, branch = _instance_facts(title)
        record(
            "merged",
            title,
            repo=repo,
            branch=branch,
            surface="pr",
            now=float(env.get("ts") or 0) or None,
        )
    except Exception as err:  # noqa: BLE001
        _log("merge", err)
