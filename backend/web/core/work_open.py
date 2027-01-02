"""Open work: every session's branch until it is really done (wave 1.28).

A piece of WORK is one session's branch. Merged is not done: in a project
that runs somewhere, work is done once it was checked there and it works.
This module keeps the list (``work_open.json`` in the MindFlock home) and
holds the one function that decides where a piece of work stands
(:func:`decide`). The side effects (noticing a merge, seeing the deploy,
starting the live check, reading its answer) are
``core.work_open_driver``'s; the two Needs you cards are
``core.work_open_cards``'s; the HTTP routes are ``routes/work_open.py``.

``GET /api/work-open`` answers :func:`listing`::

    {"items": [{id, title, task, repo, project, branch, device, pr_url,
                stage, since, line, why, session_open, evidence, check_id,
                card_id, actions}],
     "counts": {building, you, deploy, checking, failed},
     "ask_project": [{slug, project}],
     "set_aside": [item + set_aside_at]}

THE STORE. 0600, written atomically under its own lock, read again on every
call (two servers on one home agree), and survives restarts. A file that
cannot be read as the store is set aside as ``work_open.json.corrupt-<ts>``
and the list starts empty: never fatal. The store's first write records
``baseline_at``; the sessions already merged at that moment are remembered in
``ignored`` and never listed, so someone updating from 0.24 is not flooded
with work that was finished before the update.

WHERE A PROJECT RUNS lives in the project's existing Verify settings
(``repository.verify_repo_settings[<slug>].environments``, the ``live``
environment), never in a second store: ``production`` ("runs", "nothing",
"later"), ``reach`` (where it runs), ``ready`` ("minutes", "github", "url"),
``deploy_minutes`` and ``version_url``. See :func:`production` and
:func:`set_production`.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from backend.fsutil import atomic_write_json, read_json

#: The stages, in the order the list shows them.
STAGES = ("you", "failed", "checking", "deploy", "building", "done")
#: The stages counted in ``counts`` (everything not done).
OPEN_STAGES = ("building", "you", "deploy", "checking", "failed")
ACTIONS = (
    "check_now",
    "works",
    "wrong",
    "set_aside",
    "open",
    "reopen",
    "keep_waiting",
    "send_back",
    "resend",
)
#: What a project can answer to "where does it run once it's merged?".
PRODUCTION_KINDS = ("runs", "nothing", "later")
READY_KINDS = ("minutes", "github", "url")
#: A done item is kept this long, then dropped.
DONE_KEEP_S = 7 * 24 * 3600
#: The most DONE items the store keeps (oldest go first). Open work is never
#: dropped: closed work that never merged stays listed with its age.
MAX_ITEMS = 500
#: A deploy not seen this long after the merge (or four times what is usual
#: in that project, whichever is longer) becomes a card.
DEPLOY_PATIENCE_S = 2 * 3600
#: A live check that has not answered this long becomes a card.
CHECK_PATIENCE_S = 3600
#: "Not now" asks again after the project's next merge, this long after the
#: answer at the earliest, and at most :data:`ASK_MAX` times in all.
ASK_AGAIN_S = 7 * 24 * 3600
ASK_MAX = 3
NOTE_MAX = 2000
EVIDENCE_MAX = 4000

# The lines the UI shows as they are (the wave contract).
LINE_NOT_CHECKED = "Merged, not checked live yet"
LINE_DEPLOY = "Waiting for the deploy"
LINE_CHECKING = "Checking it live"
LINE_FAILED = "Live check failed: "
LINE_WORKS = "Checked live, it works"
LINE_MERGED = "Merged"
#: Merged where the person said "Not now" to where it runs: finished, and
#: saying it was never checked live.
LINE_MERGED_NOT_NOW = "Merged · no live check set"
#: Merged where nobody has said where it runs yet: not done, this is what
#: is left (day-two audit).
WHY_NO_PLACE = "Not checked live: say where it runs"
LINE_SET_ASIDE = "Set aside, not checked live"
LINE_BUILDING = "Being built"
LINE_NOT_MERGED = "Not merged yet"
#: What is there when it is not merged (walk F7), each with its next step.
LINE_FINISHED = "Finished, %s not committed"
LINE_UNCOMMITTED = "%s not committed"
LINE_COMMITTED = "Committed, not pushed yet"
LINE_PUSHED = "Pushed, no PR yet"
LINE_PR_OPEN = "PR open, not merged yet"
LINE_YOU = "Needs you"
LINE_ASK_LIVE = "Does it work live? The check needs you"
LINE_DEPLOY_FAILED = "Deploy failed: "
LINE_FIXING = "Being fixed: "
#: A note on its way to the agent, or waiting to be handed over.
LINE_SENT = "Sent back: "
#: The agent finished its turn after the note with no new commit.
LINE_NO_FIX = "%s answered without a fix"
#: How long after the note a turn's end counts (a state change this close
#: to the hand-over is the reopen settling, not an answer).
ANSWER_SETTLE_S = 20.0
#: How long the driver watches a delivered note for its agent to start.
WATCH_NOTE_S = 600.0
#: A note typed into an open session's agent, then a change of its state,
#: then this long idle with no new commit: it answered without a fix, also
#: when its turn was too short for a pass to see it working (judge 10,
#: daily 8: "Being fixed" / "Sent back" stayed while its agent sat idle).
ANSWER_IDLE_S = 60.0
LINE_PR_CLOSED = "Pull request closed without merging"
LINE_DEPLOY_LATE = "The deploy hasn't shown up"
LINE_CHECK_LATE = "The live check hasn't answered"
LINE_NO_CHECK = "No live check ran: "
#: Work whose session was deleted with its branch: set aside, never done
#: (day-two audit; the Not done list counts it with the set-aside ones).
LINE_DELETED = "Set aside: you deleted its session"
LINE_DIRTY_CLOSED = "Closed with changes not committed"
LINE_NOTE_STUCK = "Couldn't give your note to it"
#: Pushed, and the PR the Yes asked for did not open (decisions
#: ``PR_FAILED_WORD``).
LINE_PR_FAILED = "PR didn't open"
#: Not merged, closed and older than this: "old" (folded into one line on
#: the screen once there are more than :data:`OLD_FOLD_MIN` of them).
OLD_AFTER_S = 7 * 24 * 3600
OLD_FOLD_MIN = 8
#: A note being handed over is claimed in the store; a claim older than
#: this was dropped (a crash) and is taken over.
CLAIM_S = 120
#: A note that could not be handed over is tried again after these waits.
RETRY_S = (60, 300, 900)

_LOCK = threading.RLock()


def _now() -> float:
    return time.time()


def store_path() -> str:
    """``work_open.json`` in the MindFlock home (``$MINDFLOCK_WORK_OPEN_FILE``
    for tests)."""
    env = os.environ.get("MINDFLOCK_WORK_OPEN_FILE", "")
    if env:
        from backend.config.home_guard import guard

        return guard(env, "open work")
    from backend.config import config

    return os.path.join(config.GetConfigDir(), "work_open.json")


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def _blank() -> dict:
    return {"version": 1, "baseline_at": 0.0, "items": {}, "ignored": {}}


def _quarantine(path: str) -> str:
    """Set a broken store aside (never delete it): ``<path>.corrupt-<ts>``."""
    dest = "%s.corrupt-%d" % (path, int(_now()))
    try:
        os.replace(path, dest)
    except OSError:
        return ""
    return dest


def _f(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _s(v, limit: int = 500) -> str:
    return str(v or "").strip()[:limit] if isinstance(v, (str, int, float)) else ""


def _clean_item(iid: str, raw: Any) -> Optional[dict]:
    """One stored item, made safe to read (unknown keys kept as they are, the
    ones this module reads coerced). ``None`` for a non-map."""
    if not isinstance(raw, dict):
        return None
    item = dict(raw)
    item["id"] = iid
    for key in ("title", "task", "repo", "repo_root", "project", "slug"):
        item[key] = _s(item.get(key), 2000 if key == "task" else 500)
    for key in (
        "branch",
        "device",
        "pr_url",
        "merge_sha",
        "head_sha",
        "merged_head",
        "pr_state",
        "stage",
    ):
        item[key] = _s(item.get(key))
    for key in (
        "created_at",
        "seen_at",
        "merged_at",
        "since",
        "done_at",
        "set_aside_at",
        "closed_at",
        "pr_closed_at",
        "merge_hint_at",
    ):
        item[key] = _f(item.get(key))
    for key in ("deploy", "check", "answer", "remote", "frozen"):
        if not isinstance(item.get(key), dict):
            item[key] = {}
    item["session_open"] = bool(item.get("session_open"))
    return item


def _load() -> dict:
    """The store as it is on disk (under :data:`_LOCK`). A file that is not
    the store is set aside and an empty one answered; a missing file is the
    empty store with no baseline yet."""
    path = store_path()
    if not os.path.exists(path):
        return _blank()
    data = read_json(path, None)
    if not isinstance(data, dict) or not isinstance(data.get("items", {}), dict):
        try:
            if os.path.getsize(path) > 0:
                _quarantine(path)
        except OSError:
            pass
        return _blank()
    out = _blank()
    out["baseline_at"] = _f(data.get("baseline_at"))
    ign = data.get("ignored")
    if isinstance(ign, dict):
        out["ignored"] = {str(k): _f(v) for k, v in ign.items() if k}
    for iid, raw in (data.get("items") or {}).items():
        item = _clean_item(str(iid), raw)
        if item is not None and iid:
            out["items"][str(iid)] = item
    asked = data.get("asked")
    if isinstance(asked, dict):
        out["asked"] = {str(k): _asked_entry(v) for k, v in asked.items() if k}
    lags = data.get("lags")
    if isinstance(lags, dict):
        out["lags"] = {
            str(k): [_f(x) for x in v if _f(x) > 0][-10:]
            for k, v in lags.items()
            if k and isinstance(v, list)
        }
    sug = data.get("suggest")
    if isinstance(sug, dict):
        out["suggest"] = {
            str(k): {
                "where": str(v.get("where") or "")[:500],
                "from": str(v.get("from") or "")[:200],
                "at": _f(v.get("at")),
            }
            for k, v in sug.items()
            if k and isinstance(v, dict)
        }
    return out


def _asked_entry(v: Any) -> dict:
    """One ``asked`` record: ``{"at", "times", "answer"}`` (0.24.x stored a
    bare time: asked once, no answer kept)."""
    if isinstance(v, dict):
        return {
            "at": _f(v.get("at")),
            "times": max(0, int(_f(v.get("times")))),
            "answer": _s(v.get("answer"), 20),
        }
    return {"at": _f(v), "times": 1, "answer": ""}


def _save(data: dict) -> None:
    items = data.get("items") or {}
    done = [i for i in items.values() if i.get("stage") == "done"]
    if len(done) > MAX_ITEMS:
        # Only done work is ever dropped, oldest first.
        done.sort(key=lambda i: _f(i.get("done_at")) or _f(i.get("seen_at")))
        for old in done[: len(done) - MAX_ITEMS]:
            items.pop(old["id"], None)
    atomic_write_json(store_path(), data, mode=0o600)


def read() -> dict:
    """A copy of the whole store (tests and the driver)."""
    with _LOCK:
        return _load()


def mutate(apply) -> Any:
    """``apply(data)`` on the store under the lock, then save it. Returns what
    ``apply`` returns. A failed save is raised (the caller's request fails
    rather than pretending)."""
    with _LOCK:
        data = _load()
        out = apply(data)
        _save(data)
        return out


def get(item_id: str) -> Optional[dict]:
    with _LOCK:
        return (_load().get("items") or {}).get(str(item_id or ""))


# --------------------------------------------------------------------------- #
# Where a project runs (the project's Verify settings, environment ``live``)
# --------------------------------------------------------------------------- #
def project_key(repo_root: str, fallback: str = "") -> str:
    """The key a project's settings are stored under, the one Verify reads
    too (``test_plans.settings_key``): its GitHub ``owner/name``, else the
    repository's own path (two folders with one name never share an answer).
    ``fallback`` only when there is no repository to ask (work seen on
    another computer)."""
    if repo_root:
        try:
            from backend.web.core import test_plans as _tp

            key = _tp.settings_key(repo_root)
            if key:
                return key
        except Exception:  # noqa: BLE001
            pass
        return os.path.realpath(os.path.expanduser(repo_root))
    return (fallback or "").strip().lower()


def project_name(slug: str, fallback: str = "") -> str:
    """What the person reads for a project key: ``owner/name``, or the last
    folder of a path key."""
    if slug.startswith("/") or (len(slug) > 2 and slug[1] == ":"):
        return fallback or os.path.basename(os.path.normpath(slug)) or slug
    return fallback or slug


def _verify_settings() -> Dict[str, dict]:
    try:
        from backend.config.settings import load_settings

        return dict(load_settings().repository.verify_repo_settings or {})
    except Exception:  # noqa: BLE001 — unreadable settings: nothing set up
        return {}


def _live_env(block: Any) -> dict:
    if not isinstance(block, dict):
        return {}
    for env in block.get("environments") or []:
        if isinstance(env, dict) and str(env.get("name") or "") == "live":
            return env
    return {}


def production(slug: str, settings: Optional[Dict[str, dict]] = None) -> dict:
    """Where project ``slug`` runs → ``{"kind": "runs"|"nothing"|"later"|"",
    "where", "ready", "minutes", "version_url"}``; ``kind`` "" = never set up
    (merged is done, plus the one question)."""
    settings = _verify_settings() if settings is None else settings
    want = _norm_key(slug)
    env: dict = {}
    for key, block in settings.items():
        if _norm_key(key) == want:
            env = _live_env(block)
            break
    kind = str(env.get("production") or "")
    if kind not in PRODUCTION_KINDS:
        kind = ""
    ready = str(env.get("ready") or "")
    if ready not in READY_KINDS:
        ready = "minutes"
    try:
        minutes = max(0, int(env.get("deploy_minutes") or 0))
    except (TypeError, ValueError):
        minutes = 0
    return {
        "kind": kind,
        "where": str(env.get("reach") or ""),
        "ready": ready,
        "minutes": minutes,
        "version_url": str(env.get("version_url") or ""),
        "deploy_name": str(env.get("deploy_name") or ""),
    }


def _norm_key(key: Any) -> str:
    """A settings key compared: a slug case-folded, a path as it is."""
    k = str(key or "").strip()
    return k if k.startswith("/") else k.lower()


def key_for(text: Any) -> str:
    """The one project key for what a caller sent: a project key as it is
    (``owner/name``, case-folded), or a repository's path made into its key
    (:func:`project_key`: its GitHub ``owner/name``, else its real path), so
    Settings never works one out."""
    k = str(text or "").strip()
    if k.startswith("~"):
        k = os.path.expanduser(k)
    if k.startswith("/") and os.path.isdir(k):
        return project_key(k) or _norm_key(k)
    return _norm_key(k)


def suggestion(slug: str, data: Optional[dict] = None) -> Optional[dict]:
    """Where project ``slug`` may run, from what GitHub already said
    (``{"where", "from"}``; the driver fills it), or ``None``."""
    if data is None:
        with _LOCK:
            data = _load()
    got = (data.get("suggest") or {}).get(slug) or {}
    if not got.get("where"):
        return None
    return {"where": got["where"], "from": got.get("from") or ""}


def project_view(text: Any) -> dict:
    """``GET /api/projects/production``: ``{"key", "project", "production",
    "suggest"}`` for a project key or a repository path."""
    key = key_for(text)
    return {
        "key": key,
        "project": project_name(key),
        "production": production(key),
        "suggest": suggestion(key),
    }


class BadProduction(ValueError):
    pass


def check_production(body: Any) -> dict:
    """The ``PUT /api/projects/production`` body, checked → the clean answer.
    Raises :class:`BadProduction` with the sentence the person reads."""
    if not isinstance(body, dict):
        raise BadProduction("send a JSON object")
    slug = key_for(body.get("slug") or body.get("repo"))
    if not slug or len(slug) > 1000 or "\n" in slug:
        raise BadProduction("slug is the project to set up")
    kind = str(body.get("kind") or "").strip()
    if kind not in PRODUCTION_KINDS:
        raise BadProduction("kind must be runs, nothing or later")
    where = str(body.get("where") or "").strip()[:500]
    ready = str(body.get("ready") or "minutes").strip() or "minutes"
    if ready not in READY_KINDS:
        raise BadProduction("ready must be minutes, github or url")
    try:
        minutes = int(body.get("minutes") or 0)
    except (TypeError, ValueError):
        raise BadProduction("minutes must be a whole number")
    if minutes < 0 or minutes > 1440:
        raise BadProduction("minutes must be between 0 and 1440")
    url = str(body.get("version_url") or "").strip()
    deploy_name = " ".join(str(body.get("deploy_name") or "").split())[:200]
    if kind == "runs":
        if ready == "url":
            if not re.match(r"^https?://[^\s/]+", url, re.I) or len(url) > 500:
                raise BadProduction("the version address must start with http")
        if not where:
            raise BadProduction("say where it runs")
    return {
        "slug": slug,
        "kind": kind,
        "where": where if kind == "runs" else "",
        "ready": ready,
        "minutes": minutes,
        "version_url": url if (kind == "runs" and ready == "url") else "",
        "deploy_name": deploy_name if (kind == "runs" and ready == "github") else "",
    }


def set_production(answer: dict) -> dict:
    """Store a checked answer (:func:`check_production`) in the project's
    Verify settings, environment ``live`` (other environments and keys kept),
    and remember the project was asked. Returns :func:`production`'s view.

    "Not now" (``later``) writes no setting: it only notes the answer, so the
    question comes back after the project's next merge a week on, at most
    :data:`ASK_MAX` times (:func:`ask_projects`)."""
    from backend.config import settings as _settings

    slug = answer["slug"]
    if answer["kind"] == "later":
        note_asked(slug, "later")
        return production(slug)
    with _settings.writing():
        current = _settings.load_settings_strict()
        blocks = dict(current.repository.verify_repo_settings or {})
        key = next((k for k in blocks if _norm_key(k) == slug), slug)
        block = dict(blocks.get(key) or {})
        envs = [
            dict(e)
            for e in (block.get("environments") or [])
            if isinstance(e, dict) and str(e.get("name") or "") != "live"
        ]
        old = _live_env(block)
        live = {
            "name": "live",
            "reach": answer["where"] or str(old.get("reach") or ""),
            "branch": str(old.get("branch") or ""),
            "deploy_minutes": answer["minutes"],
            "production": answer["kind"],
            "ready": answer["ready"],
            "version_url": answer["version_url"],
            "deploy_name": answer.get("deploy_name") or "",
        }
        block["environments"] = [live] + envs
        blocks[key] = block
        _settings.update_settings(repository={"verify_repo_settings": blocks})
    note_asked(slug, answer["kind"])
    return production(slug)


def note_asked(slug: str, answer: str = "") -> None:
    """Remember the project was asked and what it answered."""

    def apply(data):
        asked = data.setdefault("asked", {})
        prev = _asked_entry(asked.get(slug)) if slug in asked else None
        asked[slug] = {
            "at": _now(),
            "times": (prev["times"] if prev else 0) + 1,
            "answer": answer,
        }

    try:
        mutate(apply)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# The one function that decides a stage
# --------------------------------------------------------------------------- #
def _first_words(text: str, n: int = 12) -> str:
    words = " ".join(str(text or "").split()).split(" ")
    out = " ".join(words[:n]).strip()
    if len(words) > n:
        out += "..."
    return out


def _age(seconds: float) -> str:
    """ "3 days", "5 hours", "20 minutes": how long, in plain words."""
    s = max(0.0, seconds)
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if s >= size:
            n = int(s // size)
            return "%d %s%s" % (n, unit, "" if n == 1 else "s")
    return "a moment"


def deploy_patience(prod: dict) -> float:
    """How long a deploy may take before it is a card: two hours, or four
    times what is usual in the project (``usual_s``, its recent deploys; else
    its minutes), whichever is longer."""
    usual = _f(prod.get("usual_s")) or int(prod.get("minutes") or 0) * 60.0
    return max(float(DEPLOY_PATIENCE_S), 4.0 * usual)


def decide(
    item: dict,
    prod: Optional[dict] = None,
    row: Optional[dict] = None,
    now: Optional[float] = None,
) -> dict:
    """Where one piece of work stands → ``{"stage", "line", "why", "code"}``.
    Pure. ``code`` names the case for the actions and the card (``""``,
    ``pr_closed``, ``late_deploy``, ``late_check``, ``no_check``, ``ask``).

    ``item`` is the stored record (the facts the driver noted: ``merged_at``,
    ``pr_state``, ``deploy``, ``check``, ``answer``, ``set_aside_at``);
    ``prod`` the project's :func:`production` (plus ``usual_s``); ``row`` its
    session's row right now, when it is open on this computer. Rules, first
    match wins:

    * a finished round kept for its 7 days: as it was (``frozen``)
    * set aside by the person: done
    * the person said it works: done
    * not merged: its pull request closed without merging is ``you``; its
      session waiting on the person is ``you``; else building, saying how
      long it has been open once that is a day or more
    * merged in a project with "nothing" to deploy, or where the person said
      "Not now" to where it runs: done ("Merged · no live check set"); in a
      project nobody has said where it runs: ``you``, "Not checked live: say
      where it runs" (``no_place``, the project's question is its card)
    * the person said something is wrong: building while its agent fixes it,
      else failed with their words
    * the live check, or the deploy, failed: failed
    * no live check could run: ``you``, with the reason (Try again)
    * the check needs the person (a step only they can do, or doubt): you
    * the check passed: done
    * the check runs: checking, until it has not answered for
      :data:`CHECK_PATIENCE_S` (then ``you``)
    * the checklist is being written: checking
    * the deploy was seen: deploy, "Merged, not checked live yet"
    * the deploy not seen after :func:`deploy_patience`: ``you``
    * otherwise: deploy, "Waiting for the deploy"
    """
    prod = prod or {}
    row = row or {}
    now = _now() if now is None else now
    frozen = item.get("frozen") or {}
    if frozen.get("stage"):
        return {
            "stage": str(frozen["stage"]),
            "line": str(frozen.get("line") or ""),
            "why": str(frozen.get("why") or ""),
            "code": "",
        }
    check = item.get("check") or {}
    answer = item.get("answer") or {}
    deploy = item.get("deploy") or {}
    op = str(answer.get("op") or "")
    merged_at = merged_at_of(item, row, now)
    row = row_for(item, row)

    def out(stage: str, line: str, why: str = "", code: str = "") -> dict:
        return {"stage": stage, "line": line, "why": why, "code": code}

    if _f(item.get("set_aside_at")) and not pr_still_open(item, merged_at):
        if item.get("deleted"):
            return out("done", LINE_DELETED, "You deleted it with its branch")
        return out("done", LINE_SET_ASIDE, "You set it aside")
    if op == "works":
        return out("done", LINE_WORKS, "You said it works")
    working = _row_working(row)
    if not merged_at:
        if item.get("pr_state") == "closed":
            return out(
                "you",
                LINE_PR_CLOSED,
                "Set it aside, or open its session to send it again",
                "pr_closed",
            )
        pr_failed = _pr_not_opened(item, row)
        if pr_failed:
            # Its card says "Pushed, but couldn't open the PR" (Try again):
            # the list and the phone say so, never "Ready to review" (judge
            # 10, daily 8).
            return out("you", LINE_PR_FAILED, pr_failed)
        if _row_needs_you(row):
            return out("you", _row_line(row) or LINE_YOU, "Waiting for your answer")
        if working:
            return out("building", LINE_BUILDING, "An agent is working on it")
        there = _what_is_there(row)
        if there:
            return out(*there)
        opened = _f(item.get("created_at"))
        line = LINE_NOT_MERGED
        if opened and now - opened >= 86400:
            line = "%s, open %s" % (LINE_NOT_MERGED, _age(now - opened))
        if not item.get("session_open"):
            if item.get("dirty"):
                return out(
                    "building",
                    LINE_DIRTY_CLOSED,
                    "Its folder has changes nobody committed; reopen it to "
                    "finish them, or set it aside",
                )
            return out(
                "building", line, "Its session is closed; reopen it or set it aside"
            )
        return out("building", line, "Waiting for it to be merged")
    if op == "wrong" and answer.get("stuck"):
        return out(
            "you",
            LINE_NOTE_STUCK,
            str(answer.get("stuck") or "its session can't be reached"),
            "note_stuck",
        )
    if op == "wrong":
        return _sent_back(item, answer, row, working, out)
    kind = str(prod.get("kind") or "")
    asked = bool(_f(check.get("asked_at")))
    if kind != "runs" and not asked:
        if check.get("state") == "passed":
            return out("done", LINE_WORKS, "Checked live")
        if kind == "nothing":
            return out("done", LINE_MERGED, "Nothing to deploy in this project")
        if kind == "later" or prod.get("answered"):
            return out("done", LINE_MERGED_NOT_NOW, "You said not now to where it runs")
        # Nobody said where it runs: merged is not done yet; the project's
        # question (ask_projects) is the one thing left.
        return out("you", LINE_MERGED, WHY_NO_PLACE, "no_place")
    state = str(check.get("state") or "")
    if state == "failed":
        words = _first_words(check.get("detail") or check.get("evidence") or "")
        return out(
            "failed",
            LINE_FAILED + (words or "a step failed"),
            "The live check found something wrong",
            "check_failed",
        )
    if deploy.get("failed"):
        return out(
            "failed",
            LINE_DEPLOY_FAILED + _first_words(deploy.get("failed")),
            "The deploy did not finish",
            "deploy_failed",
        )
    if state == "unchecked":
        reason = str(check.get("detail") or "").strip()
        if reason.startswith(LINE_NO_CHECK):
            reason = reason[len(LINE_NO_CHECK) :]
        reason = reason.rstrip(".") or "nothing to check with"
        return out(
            "you",
            LINE_NO_CHECK + _first_words(reason),
            "Try again, or say whether it works",
            "no_check",
        )
    if state in ("needs_you", "blocked"):
        return out(
            "you", LINE_ASK_LIVE, "Waiting for you to say whether it works", "ask"
        )
    if state == "passed":
        return out("done", LINE_WORKS, "Checked live by an agent")
    if state == "running":
        started = _f(check.get("started_at")) or _f(check.get("at"))
        until = _f(check.get("patience_until")) or started + CHECK_PATIENCE_S
        if started and now > until:
            return out(
                "you",
                LINE_CHECK_LATE,
                "Started %s ago and has not answered" % _age(now - started),
                "late_check",
            )
        return out("checking", LINE_CHECKING, "An agent is looking at it live")
    if state == "writing":
        return out(
            "checking",
            LINE_CHECKING,
            "Writing the checklist from the merged change",
        )
    if _f(deploy.get("seen_at")):
        return out(
            "deploy",
            LINE_NOT_CHECKED,
            check.get("waiting") or deploy.get("how") or "The live check starts next",
        )
    until = _f(deploy.get("patience_until")) or merged_at + deploy_patience(prod)
    if now > until:
        why = str(deploy.get("why") or "").strip()
        return out(
            "you",
            LINE_DEPLOY_LATE,
            "Merged %s ago%s" % (_age(now - merged_at), (": " + why) if why else ""),
            "late_deploy",
        )
    return out("deploy", LINE_DEPLOY, deploy.get("why") or _deploy_why(prod, item, now))


def _deploy_why(prod: dict, item: dict, now: Optional[float]) -> str:
    ready = str(prod.get("ready") or "minutes")
    sha = str(item.get("merge_sha") or "")[:7]
    if ready == "github":
        return "Waiting for GitHub to finish deploying %s" % (sha or "it")
    if ready == "url":
        return "Waiting for %s to show %s" % (
            prod.get("version_url") or "the version address",
            sha or "the new version",
        )
    minutes = int(prod.get("minutes") or 0)
    now = _now() if now is None else now
    left = _f(item.get("merged_at")) + minutes * 60 - now
    if left <= 0:
        return "The deploy time has passed"
    return "Waiting %d more minute%s for the deploy" % (
        max(1, int(left // 60) + (1 if left % 60 else 0)),
        "" if left <= 60 else "s",
    )


def _sent_back(item: dict, answer: dict, row: dict, working: bool, out) -> dict:
    """Sent back (Something's wrong, Send it back): never ``failed`` again
    and no card, from the moment it was pressed. "Sent back" while it is on
    its way or queued, "Being fixed" while its agent works; ``you`` only when
    the agent finished its turn with no new commit (``no_fix``). A note that
    can't go at all is ``note_stuck`` (before this). A new commit starts a
    new round (``work_open_driver._new_rounds``)."""
    note = _first_words(answer.get("note") or answer.get("saw") or "")
    carried = str(item.get("carried_to") or "")
    if not answer.get("sent"):
        why = "On its way to its agent"
        if int(answer.get("tries") or 0):
            why = "Its session couldn't take it yet; trying again in a few minutes"
        return out("building", LINE_SENT + note, why)
    where = (
        "In a new session, %s, since its own could not be reopened" % carried
        if carried
        else ""
    )
    if working:
        return out("building", LINE_FIXING + note, where or "Its agent is fixing it")
    sent_at = _f(answer.get("sent_at"))
    since = _f((row or {}).get("activity_since"))
    if _row_needs_you(row):
        if since and sent_at and since < sent_at:
            # The question was there before the note: the note waits
            # behind it (its own card asks the person).
            return out(
                "building",
                LINE_SENT + note,
                "Queued behind its question: %s" % (_row_line(row) or "answer it"),
            )
        return out(
            "you",
            _row_line(row) or LINE_YOU,
            "Its agent asks something about your note",
        )
    head = str(item.get("head_sha") or "")
    sent_head = str(answer.get("sent_head") or "")
    if head and sent_head and head != sent_head:
        return out(
            "building",
            LINE_FIXING + note,
            where or "Its fix is committed; it goes on once it is merged",
        )
    # Its agent was seen working on the note: only the driver, which reads
    # the session's head fresh, says it finished without a fix
    # (``finished_at``). From the row alone, the head here can be a pass
    # old: a fix committed a moment ago read "answered without a fix", with
    # a card, until the next pass (the live round, tests/e2e/liveround).
    worked = bool(_f(answer.get("worked_at")))
    finished = bool(_f(answer.get("finished_at"))) or bool(
        row and sent_at and since >= sent_at + ANSWER_SETTLE_S and not worked
    )
    if not row and not item.get("session_open") and worked:
        finished = True
    if finished:
        title = str(carried or item.get("title") or "It")
        return out(
            "you",
            LINE_NO_FIX % title,
            "Its agent finished its turn with no new commit; read its answer "
            "in its session",
            "no_fix",
        )
    if worked:
        # Once "Being fixed", never "Sent back" again while it is read.
        return out(
            "building",
            LINE_FIXING + note,
            where or "Its agent stopped; MindFlock is looking at what it did",
        )
    return out("building", LINE_SENT + note, where or "Its agent has your note")


def merged_at_of(
    item: dict, row: Optional[dict] = None, now: Optional[float] = None
) -> float:
    """When ``item`` merged, the one fact every place reads (row, card, tile,
    Not done yet, phone, bell) → its ``merged_at``, else 0.

    Its row reading its pull request merged counts before the driver has
    looked (judge 11, finding 7: "Landed" and "Merged" beside "Not merged
    yet" while the live branch here did not have it yet). The pull request
    is the truth: merged on the forge is merged, whatever this computer has
    fetched; the live check then waits for the deploy as for any merge."""
    at = _f(item.get("merged_at"))
    if at or not row or item.get("frozen") or item.get("remote"):
        return at
    pr = str(row.get("pr_url") or "")
    if not row.get("pr_merged") or not pr or pr in (item.get("old_prs") or []):
        return 0.0
    if item.get("pr_state") == "closed" or _f(item.get("set_aside_at")):
        return 0.0
    return _f(item.get("merge_hint_at")) or (_now() if now is None else now)


def row_for(item: dict, row: Optional[dict]) -> dict:
    """``row`` as this work reads it: without a review from before its merge,
    and without its Verify state when that is
    this work's own live check (``check.plan``, or an earlier round's:
    :func:`is_held_verify`), which this module already decides from. Else a failed live check run in the session made its row
    "Verify failed" (needs you) and its re-run "working", and work sent back
    read "you" or "Being fixed" for a check, not for its agent (judge 10,
    daily 1 and 8)."""
    if not row:
        return {}
    r = row
    if merged_at_of(item, row) and row.get("ready_to_check"):
        # Merged work's review from before the merge: Needs you drops that
        # card (work_open_cards.one_card_per_work), so it is not the work's
        # either. Else work sent back read "you · Ready to review" with no
        # card at all (seen in the scratch app).
        r = dict(r)
        r.pop("ready_to_check", None)
    verify = r.get("verify")
    if not isinstance(verify, dict) or not is_held_verify(
        item, str(verify.get("plan") or ""), _f(verify.get("at"))
    ):
        return r
    r = dict(r)
    r.pop("verify", None)
    return r


def _pr_not_opened(item: dict, row: dict) -> str:
    """Why the Yes that went to a PR stopped after its push, while no PR
    is open ("" = it didn't): the row's Fast-track run
    (``decisions.pr_failed``)."""
    if not row or item.get("pr_url") or row.get("pr_url"):
        return ""
    if str(row.get("stage") or "") != "pushed":
        return ""
    rec = row.get("autopilot") if isinstance(row.get("autopilot"), dict) else {}
    if rec.get("state") != "halted" or rec.get("depth") not in ("pr", "merge"):
        return ""
    from backend.web.core.decisions import pr_failed_line

    return pr_failed_line(" ".join(str(rec.get("reason") or "").split())[:200])


def _files_words(n: int) -> str:
    return "%d file%s" % (n, "" if n == 1 else "s")


def _what_is_there(row: dict) -> Optional[tuple]:
    """``(stage, line, why)`` for an open session's work that is not merged,
    from its row: what is there and the next step (walk F7: it said only
    "Not merged yet"). None when the row says nothing about it. Finished
    work nobody committed waits on the person (its Needs you card,
    core.decisions ``finished``); the rest is on its way."""
    if not row:
        return None
    stage = str(row.get("stage") or "")
    diff = row.get("diff_stat") if isinstance(row.get("diff_stat"), dict) else {}
    left = diff.get("uncommitted") if isinstance(diff.get("uncommitted"), dict) else {}
    try:
        n = int(left.get("files") or 0)
    except (TypeError, ValueError):
        n = 0
    if n and stage not in ("pr", "merged") and not row.get("pr_url"):
        files = _files_words(n)
        if str(row.get("activity") or "") == "idle" and row.get("last_turn"):
            return (
                "you",
                LINE_FINISHED % files,
                "Look it over in Needs you, then commit it",
            )
        return (
            "building",
            LINE_UNCOMMITTED % files.capitalize(),
            "Commit it once its agent is done",
        )
    if row.get("pr_url") or stage == "pr":
        return ("building", LINE_PR_OPEN, "Merge the PR once its checks pass")
    if stage == "pushed":
        return ("building", LINE_PUSHED, "Open the PR from Needs you or its session")
    if stage == "committed":
        return ("building", LINE_COMMITTED, "Push it, or open a PR, from its session")
    return None


def _row_working(row: dict) -> bool:
    if not row:
        return False
    try:
        from backend import words as _words

        return _words.state_of(_without_work(row)) == "working"
    except Exception:  # noqa: BLE001
        return False


def _row_needs_you(row: dict) -> bool:
    if not row:
        return False
    try:
        from backend import words as _words

        return bool(_words.row_status(_without_work(row)).get("needs_you"))
    except Exception:  # noqa: BLE001
        return False


def _row_line(row: dict) -> str:
    try:
        from backend import words as _words

        return str(_words.row_status(_without_work(row)).get("line") or "")
    except Exception:  # noqa: BLE001
        return ""


def _without_work(row: dict) -> dict:
    """The row as words reads it without this module's say (no recursion
    through ``work``)."""
    if "work" not in row:
        return row
    r = dict(row)
    r.pop("work", None)
    return r


def said_line(action: str, item: dict, note: str = "") -> str:
    """What an action did, with the work's name (judge 10, newcomer 11: a
    toast says what happened, never the button's small print): "Set aside:
    rate-limits", "Checking rate-limits live now". The card's answer and
    the list's buttons print it."""
    title = str(item.get("title") or "")
    name = title.split("::", 1)[-1] or str(item.get("branch") or "") or "the work"
    n = (note or "").strip()
    return {
        "works": "%s is done: you said it works" % name,
        "set_aside": "Set aside: %s" % name,
        "reopen": "Reopened: %s" % name,
        "send_back": (
            "Sent back to %s: %s" % (name, n)
            if n
            else "Sent back to %s with what the check saw" % name
        ),
        "wrong": "Your note goes to %s" % name,
        "check_now": "Checking %s live now" % name,
        "keep_waiting": "Gave %s more time" % name,
        "resend": "Trying again to give %s your note" % name,
        "open": "Opening %s" % name,
    }.get(action, "")


def repo_gone(item: dict) -> bool:
    """Its repository is not on this computer any more (a deleted clone):
    no new session can start there (``work_open_driver.start_fix_session``)."""
    root = str(item.get("repo_root") or "")
    return not root or not os.path.isdir(root)


def pr_still_open(item: dict, merged_at: float) -> bool:
    """A deleted session's pull request that is still open: its work is
    still on its way (it can merge without the session), so it stays listed
    as open, never set aside (day-two audit)."""
    return bool(
        item.get("deleted")
        and item.get("pr_url")
        and not merged_at
        and item.get("pr_state") != "closed"
    )


def actions_for(item: dict, stage: str, code: str = "") -> List[str]:
    """What the person can do from here, in the order the UI offers them."""
    acts: List[str] = []
    merged = bool(_f(item.get("merged_at")))
    if item.get("remote"):
        return ["open"]
    if item.get("frozen"):
        return ["open"] if item.get("title") else []
    if stage == "done":
        if _f(item.get("set_aside_at")) or (item.get("answer") or {}).get("op"):
            acts.append("reopen")
    elif code in ("late_deploy", "late_check"):
        acts += ["check_now", "wrong", "keep_waiting"]
    elif code == "no_check":
        acts += ["check_now", "works", "wrong"]
    elif code == "note_stuck":
        # Its session can't be reopened and its repository is gone: trying
        # again can only fail, setting it aside is the way out.
        acts += ["set_aside", "works"] if repo_gone(item) else ["resend", "works"]
    elif code == "no_fix":
        acts += ["send_back", "works", "wrong"]
    elif stage == "failed" and merged:
        if code in ("check_failed", "deploy_failed"):
            acts.append("send_back")
        acts += ["check_now", "works", "wrong"]
    elif stage == "deploy" and merged:
        acts += ["check_now", "works", "wrong"]
    elif stage == "checking":
        acts += ["works", "wrong"]
    elif stage == "you" and merged:
        acts += ["works", "wrong"]
    if stage != "done":
        acts.append("set_aside")
    if item.get("session_open") or item.get("title"):
        acts.append("open")
    return acts


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #
def _rows_by_lineage(rows: Iterable[dict]) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for r in rows or []:
        if not isinstance(r, dict) or r.get("device"):
            continue
        lid = str(r.get("lineage_id") or "")
        if lid:
            out[lid] = r
    return out


def _evidence(item: dict) -> str:
    check = item.get("check") or {}
    answer = item.get("answer") or {}
    parts = []
    if check.get("evidence"):
        parts.append(str(check["evidence"]))
    elif check.get("detail") and check.get("state") in (
        "passed",
        "failed",
        "needs_you",
        "blocked",
        "unchecked",
    ):
        parts.append(str(check["detail"]))
    if answer.get("note"):
        parts.append("You said: %s" % answer["note"])
    return "\n".join(parts)[:EVIDENCE_MAX]


def view(
    item: dict,
    prod: Optional[dict] = None,
    row: Optional[dict] = None,
    now: Optional[float] = None,
    workers: int = 0,
) -> dict:
    """One item as ``GET /api/work-open`` shows it. ``workers``: its agent's
    workers still going (part of this work, said in ``why``)."""
    remote = item.get("remote") or {}
    if remote:
        stage = str(remote.get("stage") or "building")
        if stage not in STAGES:
            stage = "building"
        decided = {
            "stage": stage,
            "line": str(remote.get("line") or ""),
            "why": "On %s" % (item.get("device") or "another computer"),
            "code": "",
        }
    else:
        decided = decide(item, prod, row, now)
        if workers and decided["stage"] in ("building", "you"):
            said = "%d worker%s still going" % (workers, "" if workers == 1 else "s")
            decided = dict(
                decided,
                why=("%s; %s" % (decided["why"], said)) if decided["why"] else said,
            )
    since = _f(item.get("since"))
    stored = str(item.get("stage") or "")
    if (stored and stored != decided["stage"]) or not since:
        since = _now() if now is None else now
    check = item.get("check") or {}
    return {
        "id": item["id"],
        "title": item.get("title") or "",
        "task": item.get("task") or "",
        "repo": item.get("repo") or "",
        "project": item.get("project") or item.get("repo") or "",
        "branch": item.get("branch") or "",
        "device": item.get("device") or "",
        "pr_url": item.get("pr_url") or "",
        "stage": decided["stage"],
        "since": since,
        "line": decided["line"],
        "why": decided["why"],
        # The one fact every place reads for merged (the row's ``work``
        # carries the same): never the stage alone (SPEC 6.10).
        "merged": bool(merged_at_of(item, row, now))
        or (bool(remote) and decided["stage"] in ("deploy", "checking", "failed")),
        "session_open": bool(item.get("session_open")),
        "evidence": _evidence(item),
        "check_id": (str(check.get("plan") or "") or None),
        "actions": actions_for(item, decided["stage"], decided.get("code") or ""),
        "wait_text": wait_text(item, prod, decided["stage"], now),
    }


def wait_text(
    item: dict, prod: Optional[dict], stage: str, now: Optional[float] = None
) -> str:
    """A deploy row's quiet second half: "4 more minutes" while a project
    that deploys by minutes has time left; "" otherwise."""
    prod = prod or {}
    if stage != "deploy" or str(prod.get("ready") or "minutes") != "minutes":
        return ""
    now = _now() if now is None else now
    left = _f(item.get("merged_at")) + int(prod.get("minutes") or 0) * 60 - now
    if left <= 0 or not _f(item.get("merged_at")):
        return ""
    n = max(1, int(left // 60) + (1 if left % 60 else 0))
    return "%d more minute%s" % (n, "" if n == 1 else "s")


def _snapshot_rows() -> List[dict]:
    try:
        from backend.web.core import events as _events

        return [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        return []


def listing(
    rows: Optional[List[dict]] = None,
    with_done: bool = False,
    now: Optional[float] = None,
) -> dict:
    """``GET /api/work-open``'s answer. Stamps each item's stage and since
    back into the store when they changed (so ``since`` is when it ENTERED
    the stage, across restarts)."""
    now = _now() if now is None else now
    rows = _snapshot_rows() if rows is None else rows
    by_lid = _rows_by_lineage(rows)
    settings = _verify_settings()
    prods: Dict[str, dict] = {}
    items_out: List[dict] = []
    changed: Dict[str, tuple] = {}
    with _LOCK:
        data = _load()
    items = data.get("items") or {}
    going = workers_going(items)
    old_ids: List[str] = []
    set_aside: List[dict] = []
    for item in items.values():
        if not visible(item, items):
            continue
        slug = item.get("slug") or ""
        if slug not in prods:
            prods[slug] = production_with_usual(slug, data, settings)
        row = by_lid.get(item["id"]) or by_lid.get(str(item.get("carried_lid") or ""))
        v = view(item, prods[slug], row, now, going.get(item["id"], 0))
        if item.get("stage") != v["stage"] or _f(item.get("since")) != v["since"]:
            changed[item["id"]] = (v["stage"], v["since"])
        if (
            v["stage"] == "done"
            and _f(item.get("set_aside_at"))
            and not item.get("remote")
            and not item.get("frozen")
        ):
            # Set aside, kept its days: it can come back after its Undo is
            # gone (judge 10, newcomer 5), from a quiet fold at the end. A
            # session deleted with its branch is set aside too (its line
            # says so), so the list never calls that work done.
            v["set_aside_at"] = _f(item.get("set_aside_at"))
            set_aside.append(v)
        if v["stage"] == "done" and not with_done:
            continue
        if _is_old(item, v, now):
            old_ids.append(item["id"])
        items_out.append(v)
    if changed:
        _stamp(changed, now)
    fold = set(old_ids) if len(old_ids) > OLD_FOLD_MIN else set()
    rank = {s: i for i, s in enumerate(STAGES)}
    items_out.sort(key=lambda v: (rank.get(v["stage"], 9), -v["since"]))
    # Each item's own card in Needs you, by its id: "Open card" opens THAT
    # card, also when its session is closed or gone (judge 10, newcomer 4).
    card_of: Dict[str, str] = {}
    try:
        from backend.web.core import work_open_cards as _cards

        for c in _cards.cards(now, rows=rows):
            wid = str((c.get("work") or {}).get("id") or "")
            if wid and c.get("id"):
                card_of.setdefault(wid, str(c["id"]))
    except Exception:  # noqa: BLE001 — the list never fails over its cards
        card_of = {}
    counts = {s: 0 for s in OPEN_STAGES}
    for v in items_out:
        v["card_id"] = card_of.get(v["id"], "")
        v["old"] = v["id"] in fold
        if v["stage"] in counts and not v["old"]:
            counts[v["stage"]] += 1
    counts["old"] = len(fold)
    set_aside.sort(key=lambda v: -v["set_aside_at"])
    return {
        "items": items_out,
        "counts": counts,
        "ask_project": ask_projects(data, settings),
        # Set aside by the person, or deleted with its branch, newest
        # first: Reopen.
        "set_aside": set_aside,
    }


def _is_old(item: dict, v: dict, now: float) -> bool:
    """Not merged, its session closed, opened more than :data:`OLD_AFTER_S`
    ago, and nothing waits on the person."""
    if v["stage"] != "building" or item.get("session_open"):
        return False
    if _f(item.get("merged_at")) or item.get("remote") or item.get("frozen"):
        return False
    opened = _f(item.get("created_at"))
    return bool(opened) and now - opened > OLD_AFTER_S


def visible(item: dict, items: Optional[Dict[str, dict]] = None) -> bool:
    """Whether a stored item is open work the person sees (the list, the
    rows' ``work``, the cards). Not: a session with no work of its own (no
    commit beyond its base, no uncommitted change, no pull request, not
    merged); an agent's worker while its parent goes on (part of the
    parent's work), or once its commits are in the parent's. An item from
    before this rule (no ``has_work`` noted yet) is shown."""
    if item.get("frozen") or item.get("remote"):
        return True
    if _f(item.get("merged_at")) or item.get("pr_url") or _f(item.get("set_aside_at")):
        if not item.get("worker_of") or item.get("pr_url"):
            return True
    if (item.get("answer") or {}).get("op"):
        return True
    parent = str(item.get("worker_of") or "")
    if parent and not item.get("pr_url"):
        return False
    return bool(item.get("has_work", True))


def workers_going(items: Dict[str, dict]) -> Dict[str, int]:
    """Parent id → its workers whose sessions are open."""
    out: Dict[str, int] = {}
    for item in items.values():
        parent = str(item.get("worker_of") or "")
        if parent and item.get("session_open") and not item.get("pr_url"):
            out[parent] = out.get(parent, 0) + 1
    return out


def _stamp(changed: Dict[str, tuple], now: float) -> None:
    def apply(data):
        for iid, (stage, since) in changed.items():
            item = (data.get("items") or {}).get(iid)
            if item is None:
                continue
            item["stage"] = stage
            item["since"] = since
            if stage == "done" and not _f(item.get("done_at")):
                item["done_at"] = now
            if stage != "done":
                item["done_at"] = 0.0

    try:
        mutate(apply)
    except OSError:
        pass


def ask_projects(
    data: dict,
    settings: Optional[Dict[str, dict]] = None,
    now: Optional[float] = None,
) -> list:
    """The projects to ask "where does it run once it's merged?" →
    ``[{"slug", "project"}]``. A project is asked after its first merge (after
    the baseline) when it was never set up. "Not now" ends the question until
    the project's next merge at least :data:`ASK_AGAIN_S` after that answer,
    and it is asked :data:`ASK_MAX` times at most; "Nothing to deploy" (or any
    answer that set it up) ends it for good."""
    settings = _verify_settings() if settings is None else settings
    asked = data.get("asked") or {}
    latest: Dict[str, float] = {}
    names: Dict[str, str] = {}
    for item in (data.get("items") or {}).values():
        slug = str(item.get("slug") or "")
        merged = _f(item.get("merged_at"))
        if not slug or not merged or item.get("remote") or item.get("frozen"):
            continue
        if merged > latest.get(slug, 0.0):
            latest[slug] = merged
            names[slug] = project_name(
                slug, str(item.get("project") or item.get("repo") or "")
            )
    out: List[dict] = []
    for slug in sorted(latest):
        if production(slug, settings)["kind"] in ("runs", "nothing"):
            continue
        entry = _asked_entry(asked[slug]) if slug in asked else None
        if entry is not None:
            if entry["answer"] != "later":
                continue  # answered for good (0.24.x kept no answer: asked once)
            if entry["times"] >= ASK_MAX:
                continue
            if latest[slug] < entry["at"] + ASK_AGAIN_S:
                continue  # no merge a week after "Not now" yet
        ask = {
            "slug": slug,
            "project": names.get(slug) or slug,
            "times": entry["times"] if entry else 0,
        }
        sug = suggestion(slug, data)
        if sug:
            ask["suggest"] = sug
        out.append(ask)
    return out


def note_suggestion(slug: str, where: str, source: str, now: float) -> None:
    """Keep where GitHub says project ``slug`` may run (``where`` "" = asked,
    nothing found: not asked again for a day)."""

    def apply(data):
        data.setdefault("suggest", {})[slug] = {
            "where": where[:500],
            "from": source[:200],
            "at": now,
        }

    mutate(apply)


def production_with_usual(
    slug: str, data: dict, settings: Optional[Dict[str, dict]] = None
) -> dict:
    """:func:`production` plus ``usual_s``: the median time from merge to a
    seen deploy over the project's recent deploys (0 when none yet), and
    ``answered``: the person answered where it runs (a "Not now" too)."""
    prod = production(slug, settings)
    prod["answered"] = bool(slug) and slug in (data.get("asked") or {})
    lags = sorted(x for x in (data.get("lags") or {}).get(slug) or [] if x > 0)
    prod["usual_s"] = lags[len(lags) // 2] if lags else 0.0
    return prod


def note_lag(data: dict, slug: str, seconds: float) -> None:
    """Remember one deploy's time from merge to seen (inside ``mutate``)."""
    if not slug or seconds <= 0:
        return
    lags = data.setdefault("lags", {}).setdefault(slug, [])
    lags.append(float(seconds))
    del lags[:-10]


def close_round(data: dict, item: dict, now: float) -> Optional[dict]:
    """The session went on after this round was finished: keep the finished
    round as done for its 7 days under an id of its own (``<id>~<n>``, its
    stage frozen), and start the item over as a new round (inside
    ``mutate``). Work that was not finished (sent back as wrong) starts over
    in place. Returns the kept round, or None."""
    items = data.setdefault("items", {})
    d = decide(item, production_with_usual(item.get("slug") or "", data), None, now)
    kept = None
    if d["stage"] == "done":
        n = int(_f(item.get("round"))) + 1
        kept = dict(item)
        kept["id"] = "%s~%d" % (item["id"], n)
        kept["frozen"] = {"stage": "done", "line": d["line"], "why": d["why"]}
        kept["stage"] = "done"
        kept["done_at"] = _f(item.get("done_at")) or now
        kept["session_open"] = False
        items[kept["id"]] = kept
        item["round"] = n
    for key in (
        "merged_at",
        "done_at",
        "set_aside_at",
        "pr_closed_at",
        "merge_hint_at",
    ):
        item[key] = 0.0
    for key in ("merge_sha", "merged_head", "pr_state"):
        item[key] = ""
    # The live check's checklist stays this work's: its last run (a live
    # check, maybe failed and already sent back) is not the new round's
    # Verify. Else the fix's commit turned the row "Verify failed" and put
    # a Verify card in Needs you for a failure the person had just sent
    # back (seen walking the live round, tests/e2e/liveround).
    pid = str((item.get("check") or {}).get("plan") or "")
    if pid:
        item["held_check"] = {"plan": pid, "until": now}
    for key in ("deploy", "check", "answer"):
        item[key] = {}
    item["stage"] = ""
    item["since"] = now
    return kept


def held_check(item: dict) -> dict:
    """The checklist of an earlier round's live check (``{"plan", "until"}``,
    or ``{}``): a Verify result of that plan from before ``until`` is that
    round's live check, never this round's Verify."""
    held = item.get("held_check")
    if not isinstance(held, dict) or not held.get("plan"):
        return {}
    return {"plan": str(held["plan"]), "until": _f(held.get("until"))}


def is_held_verify(item: dict, plan: str, at: float) -> bool:
    """Whether a Verify result of ``plan`` finished at ``at`` is this work's
    live check: the current round's (``check.plan``) or an earlier round's
    that came before the new round began (:func:`held_check`)."""
    if not plan:
        return False
    if str((item.get("check") or {}).get("plan") or "") == plan:
        return True
    held = held_check(item)
    return bool(held) and held["plan"] == plan and 0 < at <= held["until"]


# --------------------------------------------------------------------------- #
# Rows: ``work`` on each /api/instances row
# --------------------------------------------------------------------------- #
def overlay(rows: List[dict]) -> List[dict]:
    """Stamp ``work`` ({"id", "stage", "line"} or null) on this computer's
    rows, from the store. A remote row keeps the ``work`` its own computer
    gave it. Never raises."""
    try:
        with _LOCK:
            data = _load()
        items = data.get("items") or {}
        if not items:
            for r in rows:
                if isinstance(r, dict) and not r.get("device"):
                    r.setdefault("work", None)
            return rows
        settings = _verify_settings()
        prods: Dict[str, dict] = {}
        carried = {
            str(i["carried_to"]): i
            for i in items.values()
            if i.get("carried_to") and not i.get("frozen")
        }
    except Exception:  # noqa: BLE001 — a row is never lost over this
        return rows
    for r in rows:
        if not isinstance(r, dict) or r.get("device"):
            continue
        try:
            _overlay_row(r, items, carried, prods, data, settings)
        except Exception:  # noqa: BLE001
            # One row's trouble never takes the others' work away (judge 12
            # recheck 4: `work` was null on every row after one that raised).
            r.setdefault("work", None)
    return rows


def _overlay_row(r, items, carried, prods, data, settings) -> None:
    item = items.get(str(r.get("lineage_id") or "")) or carried.get(
        str(r.get("title") or "")
    )
    if item is None or item.get("remote") or not visible(item, items):
        r["work"] = None
        return
    slug = item.get("slug") or ""
    if slug not in prods:
        prods[slug] = production_with_usual(slug, data, settings)
    d = decide(item, prods[slug], r)
    r["work"] = {
        "id": item["id"],
        "stage": d["stage"],
        "line": d["line"],
        "merged": bool(merged_at_of(item, r)),
    }
    verify = r.get("verify")
    if isinstance(verify, dict) and is_held_verify(
        item, str(verify.get("plan") or ""), _f(verify.get("at"))
    ):
        # Its Verify is this work's live check: marked, so the row's words
        # take the work's state ("Live check failed: ...", "Sent back:
        # ..."), never "Verify failed" (judge 10, daily 1). Asked of the
        # verify itself: row_for also drops a merged row's old review, and
        # read as "verify is held" that raised on a row with no verify, so
        # merged work's rows read "Ready to review" with no work for
        # seconds (judge 12 recheck 4).
        r["verify"] = dict(verify, live=True)


# --------------------------------------------------------------------------- #
# The person's actions (the store half; the driver delivers the rest)
# --------------------------------------------------------------------------- #
class ActionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def act(item_id: str, action: str, note: str = "", now: Optional[float] = None) -> dict:
    """Record the person's ``action`` on one item → the item as stored.
    Raises :class:`ActionError` (404 unknown item, 400 a bad action or a
    ``wrong`` without a note, 409 an action that does not fit its stage).

    ``works`` ends it (done). ``wrong`` needs a note; it is kept for the
    session (``answer.sent`` false until the driver hands it over). ``set_aside``
    ends it without a check; ``reopen`` undoes that (and a ``works``).
    ``check_now`` asks for a live check on the next pass, whatever the deploy
    signal says. ``keep_waiting`` gives a late deploy, or a check that has not
    answered, more time. ``open`` changes nothing here."""
    now = _now() if now is None else now
    action = str(action or "")
    if action not in ACTIONS:
        raise ActionError("unknown action: %s" % action, 400)
    note = str(note or "").strip()[:NOTE_MAX]
    if action == "wrong" and not note:
        raise ActionError("say what is wrong", 400)
    if action == "send_back":
        # What the check (or the deploy) saw goes back with it.
        cur = get(str(item_id or "")) or {}
        saw = _saw(cur)

    def apply(data):
        item = (data.get("items") or {}).get(str(item_id or ""))
        if item is None:
            raise ActionError("no such work", 404)
        if item.get("frozen") and action != "open":
            raise ActionError("this round is finished", 409)
        if item.get("remote") and action != "open":
            raise ActionError(
                "this work is on %s; act on it there"
                % (item.get("device") or "another computer"),
                409,
            )
        merged = bool(_f(item.get("merged_at")))
        if action == "works":
            item["answer"] = {"op": "works", "note": note, "at": now}
        elif action == "wrong":
            item["answer"] = {"op": "wrong", "note": note, "at": now, "sent": False}
        elif action == "resend":
            answer = dict(item.get("answer") or {})
            if answer.get("op") != "wrong" or answer.get("sent"):
                raise ActionError("there is no note waiting to go", 409)
            answer.update(stuck="", tries=0, next_try_at=0.0, sending=0.0)
            item["answer"] = answer
        elif action == "send_back":
            if not merged:
                raise ActionError("it is not merged yet", 409)
            item["answer"] = {
                "op": "wrong",
                "note": note,
                "saw": saw,
                "at": now,
                "sent": False,
                "how": "send_back",
            }
        elif action == "set_aside":
            item["set_aside_at"] = now
        elif action == "reopen":
            if not _f(item.get("set_aside_at")) and not (item.get("answer") or {}):
                raise ActionError("it is not set aside", 409)
            item["set_aside_at"] = 0.0
            item["answer"] = {}
            item["done_at"] = 0.0
        elif action == "keep_waiting":
            check = dict(item.get("check") or {})
            if check.get("state") == "running":
                check["patience_until"] = now + CHECK_PATIENCE_S
                item["check"] = check
            elif merged and not _f((item.get("deploy") or {}).get("seen_at")):
                deploy = dict(item.get("deploy") or {})
                deploy["patience_until"] = now + max(
                    float(DEPLOY_PATIENCE_S),
                    deploy_patience(production(item.get("slug") or "")),
                )
                item["deploy"] = deploy
            else:
                raise ActionError("nothing is late", 409)
        elif action == "check_now":
            if not merged:
                raise ActionError("it is not merged yet", 409)
            item["answer"] = {}
            item["check"] = {"state": "", "asked_at": now}
            item["deploy"] = dict(item.get("deploy") or {}, seen_at=now, failed="")
        return dict(item)

    return mutate(apply)


def act_many(ids: List[str], action: str, now: Optional[float] = None) -> dict:
    """``set_aside`` or ``reopen`` (its undo) for several items at once →
    ``{"done": [ids], "refused": {id: why}}``. One write."""
    if action not in ("set_aside", "reopen"):
        raise ActionError("only set_aside and reopen take several", 400)
    now = _now() if now is None else now
    want = [str(i) for i in ids or [] if str(i or "").strip()][:500]
    if not want:
        raise ActionError("ids is a list of work ids", 400)
    done: List[str] = []
    refused: Dict[str, str] = {}

    def apply(data):
        items = data.get("items") or {}
        for iid in want:
            item = items.get(iid)
            if item is None:
                refused[iid] = "no such work"
            elif item.get("remote") or item.get("frozen"):
                refused[iid] = "it can't be changed here"
            elif action == "set_aside":
                item["set_aside_at"] = now
                done.append(iid)
            elif not _f(item.get("set_aside_at")):
                refused[iid] = "it is not set aside"
            else:
                item["set_aside_at"] = 0.0
                item["deleted"] = False
                item["done_at"] = 0.0
                done.append(iid)

    mutate(apply)
    return {"done": done, "refused": refused}


def claim_note(item_id: str, now: Optional[float] = None) -> Optional[dict]:
    """Claim the person's note for handing over → the item, or ``None`` when
    there is nothing to hand over, it is not due yet, or another caller holds
    it (a claim older than :data:`CLAIM_S` is taken over). Atomic: of two
    callers at once, one gets it."""
    now = _now() if now is None else now
    got: Dict[str, dict] = {}

    def apply(data):
        item = (data.get("items") or {}).get(str(item_id or ""))
        if item is None:
            return
        answer = item.get("answer") or {}
        if answer.get("op") != "wrong" or answer.get("sent") or answer.get("stuck"):
            return
        if now < _f(answer.get("next_try_at")):
            return
        held = _f(answer.get("sending"))
        if held and now - held < CLAIM_S:
            return
        item["answer"] = dict(answer, sending=now)
        got["item"] = dict(item)

    mutate(apply)
    return got.get("item")


def rename_session(old: str, new: str) -> None:
    """A renamed session keeps the work it carries on: ``carried_to`` names
    it by title (its ``title`` follows by lineage at the next pass)."""
    items = (read().get("items") or {}).values()
    if not any(i.get("carried_to") == old for i in items):
        return

    def apply(data):
        for item in (data.get("items") or {}).values():
            if item.get("carried_to") == old:
                item["carried_to"] = new

    mutate(apply)


def note_handed(item_id: str, result: dict, now: Optional[float] = None) -> dict:
    """Record a hand-over → the answer as stored. ``result``: ``{"told"}``
    (it went), ``{"carried_to", "carried_lid"?}`` (a new session took it),
    ``{"stuck": why}`` (it can't go: a card), else a failure, tried again
    after :data:`RETRY_S` (then stuck, with the last reason)."""
    now = _now() if now is None else now
    out: Dict[str, dict] = {}

    def apply(data):
        item = (data.get("items") or {}).get(str(item_id or ""))
        if item is None:
            return
        answer = dict(item.get("answer") or {}, sending=0.0)
        if result.get("told") or result.get("carried_to"):
            answer.update(
                sent=True,
                sent_at=now,
                stuck="",
                next_try_at=0.0,
                sent_head="" if result.get("carried_to") else item.get("head_sha", ""),
                worked_at=0.0,
                finished_at=0.0,
                # How it went in: typed into its agent ("sent"), queued
                # behind its turn, into a session reopened for it, or a new
                # one (core.work_open_driver ``_watch_answer`` reads it).
                told=str(result.get("told") or ""),
                reopened=bool(result.get("reopened")),
            )
            if result.get("carried_to"):
                item["carried_to"] = str(result["carried_to"])
                if result.get("carried_lid"):
                    item["carried_lid"] = str(result["carried_lid"])
            if result.get("title"):
                item["title"] = str(result["title"])
        elif result.get("stuck"):
            answer["stuck"] = str(result["stuck"])[:300]
        else:
            tries = int(answer.get("tries") or 0)
            reason = str(result.get("reason") or "it could not be handed over")
            if tries >= len(RETRY_S):
                answer["stuck"] = reason[:300]
            else:
                answer["tries"] = tries + 1
                answer["next_try_at"] = now + RETRY_S[tries]
                answer["last_error"] = reason[:300]
        item["answer"] = answer
        out["answer"] = answer

    mutate(apply)
    return out.get("answer") or {}


def _saw(item: dict) -> str:
    """What the live check or the deploy saw, for "Send it back"."""
    check = item.get("check") or {}
    deploy = item.get("deploy") or {}
    parts = []
    if deploy.get("failed"):
        parts.append("The deploy failed: %s" % str(deploy.get("failed")).strip())
    for key in ("detail", "evidence"):
        text = str(check.get(key) or "").strip()
        if text and text not in parts:
            parts.append(text)
    return "\n\n".join(parts)[:4000]


def all_items() -> List[dict]:
    with _LOCK:
        return list((_load().get("items") or {}).values())


def work_for_agents(rows: Optional[List[dict]] = None, with_done: bool = False) -> dict:
    """The MCP tool's read (``list_work_open``): the listing as it is."""
    return listing(rows, with_done=with_done)
