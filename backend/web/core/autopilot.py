"""Autopilot — carry a session as far down agent → commit → push → PR → merge
as its owner chose, and stop there.

ONE MECHANISM, TWO ENTRY POINTS. The fast-track button on a live session and the
"how far should this go" option on an ingested ticket/PR/issue are the same
thing: a target rung recorded against a session title, plus a background driver
that keeps nudging that session toward it. Nothing about the chain lives in the
browser — an intake-triggered run begins before the agent has written a line and
can last hours, so a tab close (or a page reload, or a server restart) must not
end it.

WHY A TARGET AND NOT A SCRIPT. Every step is fire-and-forget: the commit and push
endpoints type a shell one-liner into the session's interactive tmux and return
before anything has happened, with no exit code and no completion callback. So
the driver cannot execute a sequence — it can only observe the git-derived stage
and decide what the next action is. That makes the whole policy a pure function
of (target, observed state), which is why :func:`next_action` takes a snapshot
dict and returns a verb: resume-after-restart, first start, and steady-state are
all the same code path, and none of them need bookkeeping about where the chain
"was".

THE PERSISTED PART IS DELIBERATELY TINY. The chain's POSITION is never stored,
because the stage is recomputed from real git and GitHub on every pass — after a
restart the driver simply re-derives where it is. Only the things reality cannot
tell us are kept: the target depth, the bounded attempt counters, which hooks
have been skipped, and a halt reason a human needs to read.

STATE LIVES IN ITS OWN FILE (``~/.mindflock/autopilot.json``), not in the
engine's ``state.json``: this is ancillary per-session data, ``Engine.save()``
only persists sessions that have Started (which would lose the depth for exactly
the intake case that needs it — a session still provisioning), and a mutable
step/attempt record would otherwise put a state.json write on every pass.

Keyed by SESSION TITLE, which is what makes the intake half work with no IPC: the
title an ingested item produces is deterministic and identical whether the
pipeline child process or a forced start creates it, so an item can be armed
before its session exists. Titles are reused after a delete, so :func:`prune`
against the live session set is mandatory.

Thread-safety follows :mod:`backend.web.core.prompt_queue`: sync routes run in
the worker threadpool, the driver runs on the event loop, and the ingestion
pipeline is a separate OS process — so every accessor takes a module lock and
re-reads/writes the (tiny) file under it, and every write is atomic.
"""

from __future__ import annotations

import os
import re
import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterator, List, Optional, Tuple

from backend.fsutil import atomic_write_json, read_json
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard

__all__ = [
    "autopilot_path",
    "DEPTH_ORDER",
    "DEPTHS",
    "SOURCE_DEPTHS",
    "NEVER_SKIP",
    "DEPTH_LABELS",
    "normalize_depth",
    "reaches",
    "stage_achieved",
    "next_action",
    "may_go_on",
    "failure_note",
    "precommit_output",
    "remaining_steps",
    "arm",
    "disarm",
    "get",
    "update",
    "halt",
    "finish",
    "all_titles",
    "prune",
    "snapshot",
    "dto",
    "claim",
]

_FileName = "autopilot.json"
_LOCK = threading.Lock()

# --- The ladder --------------------------------------------------------------
# Rungs are TARGETS (imperative); the session stages they are compared against
# are past-tense facts ("committed", "pushed"). Keeping the two vocabularies
# separate — and mapping between them in exactly one place, `_STAGE_ACHIEVED` —
# is what stops "am I there yet?" from turning into a pile of special cases.
DEPTH_ORDER = ("off", "agent", "commit", "push", "pr", "merge")
#: Depths a caller may arm. "off" is the absence of a run, not a target.
DEPTHS = DEPTH_ORDER[1:]
#: Depths a whole intake SOURCE may default to. Merge is deliberately absent:
#: a per-source default applies to every future item with no human in the loop,
#: and merging is the one step in the ladder that cannot be undone. Merge stays
#: available per item.
SOURCE_DEPTHS = tuple(d for d in DEPTHS if d != "merge")

#: Where an armed run came from: the ⏩ button / a lane ("session"), an
#: intake ticket / PR / issue, a server-driven team run ("run"), or a ship
#: step of a flight ("flight", ``item`` = the flight id; core.flight_driver).
SOURCES = ("session", "tix", "pr", "iss", "run", "flight")
#: The stops an agent can fix itself (``detail["fix"]`` on a stop).
FIX_KINDS = ("precommit", "check", "ci", "conflict")
#: Lane names (core.lanes) a record may carry; "leave" is the agent rung.
LANE_NAMES = ("leave", "commit", "push", "pr", "merge")

DEPTH_LABELS = {
    "off": "Off",
    "agent": "Agent only",
    "commit": "Commit",
    "push": "Push",
    "pr": "Open PR",
    "merge": "Merge when green",
}

#: Which rung a given session stage PROVES has been completed. Stages that mean
#: "still working" (provisioning/agent/precommit/interrupt) prove nothing.
_STAGE_ACHIEVED = {
    "committed": "commit",
    "pushed": "push",
    "pr": "pr",
}
#: The rung a lane already stands on, in plain words for its waiting line
#: ("Already at commit" was jargon: newcomer walk, N8).
_ALREADY_WORDS = {
    "commit": "Already committed",
    "push": "Already pushed",
    "pr": "Its pull request is already open",
}

#: Hooks whose failure must never be skipped, whatever the settings say. A test
#: hook failing is the signal the owner explicitly wants to keep stopping the
#: run; a secret scanner failing means a credential is about to be committed.
#: Enforced here rather than only in the UI so a hand-edited settings file, an
#: addon, or a future caller cannot route around it.
NEVER_SKIP = frozenset(
    {
        "detect-secrets",
        "detect-private-key",
        "gitleaks",
        "trufflehog",
        "run-tests",
        "run_tests",
        "pytest",
        "tests",
    }
)

# Bounded attempts. A commit is retried at most twice per offending hook (one
# plain retry, then one with the hook skipped), and a run makes at most this many
# commit attempts overall however the retries are distributed.
MAX_COMMIT_ATTEMPTS = 4
#: Cap on how many times the driver will issue the SAME verb. A push the remote
#: keeps refusing must stop being re-typed; the stage never moves, so nothing else
#: would ever end that loop.
MAX_ACTIONS_PER_VERB = 3
#: How many times one run hands a failure back to its agent (a failed hook,
#: check, red CI, a conflict) and waits for the fix before it halts instead.
#: Each hand-off is a note plus a wait for the fix turn to end; after that the
#: ladder carries on from wherever git now is (the agent's own commit goes
#: straight to push / PR, an uncommitted fix is re-committed).
MAX_FIX_ROUNDS = 2
#: Consecutive-idle dwell before the FIRST commit of a chain. Longer than the
#: prompt queue's 12s settle on purpose: feeding a prompt to an agent that turns
#: out to be mid-thought is recoverable, committing and opening a PR for it is
#: not. Costs ~18s more latency and removes the whole "committed mid-thought"
#: class of failure.
IDLE_SETTLE_S = 30.0
#: How long a record survives with no matching session before :func:`prune`
#: drops it. Must comfortably exceed a cold clone plus worktree provisioning,
#: because intake arms BEFORE the session exists. 30 minutes.
ARM_GRACE_S = 1800.0
#: How long the "waiting for the agent to start" state may last before the run
#: gives up. Generous — you may arm a ticket and let it sit — but bounded, so a
#: session that never gets an agent does not stay armed forever. 2 hours.
ARM_WAIT_DEADLINE_S = 7200.0
#: How long an unrefreshed driver lease is honoured before another server may take
#: over. The driver passes every 5s, so this is many missed passes — long enough
#: that a slow pass never loses the lease, short enough that a crashed server does
#: not strand a chain.
LEASE_STALE_S = 45.0
#: Branch names autopilot will never push or PR from, whatever the configured base
#: resolves to. Defence in depth: the base-branch guard relies on
#: `_session_base_branch`, and if that resolves to "" (a detached probe, a repo with
#: no upstream, an exception swallowed upstream) the comparison silently passes and
#: the trunk gets pushed. A remote whose ruleset is bypass-silent then accepts it
#: and merely NOTES that a PR was required — which is exactly what happened, twice.
TRUNK_BRANCHES = frozenset({"main", "master", "trunk", "develop", "development"})


def autopilot_path() -> str:
    """Path to the autopilot store.

    Honors ``$MINDFLOCK_AUTOPILOT_FILE`` (tests point it at a tmp file, and
    without that an ad-hoc TestClient run would write the user's real store);
    otherwise ``<config dir>/autopilot.json``.
    """
    env = os.environ.get("MINDFLOCK_AUTOPILOT_FILE")
    if env:
        return guard(env, "autopilot store")
    return os.path.join(GetConfigDir(), _FileName)


# On-disk shape::
#   {"<title>": {"depth": "pr", "state": "running"|"halted"|"done",
#                "step": "agent", "reason": "",
#                "source": "session"|"tix"|"pr"|"iss"|"run"|"flight",
#                "lane": "pr", "ask_first": false,
#                "item": "sc-123", "message": "commit subject",
#                "message_auto": false,
#                "base": "", "branch": "", "retryable": ["gitnexus-index"],
#                "attempts": {"<hook>": 1}, "commits": 0, "skipped": [],
#                "idle_since": null, "step_since": 0.0, "acted_at": 0.0,
#                "fixing": "", "fix_reason": "", "fix_rounds": 0,
#                "fix_since": 0.0, "fix_head": "",
#                "fix_output": "", "fix_key": "", "fix_times": 0, "fix_sent": "",
#                "boot": "", "started": 0.0, "updated": 0.0}}
def _load() -> dict:
    return read_json(autopilot_path(), {}, expect=dict)


def _save(data: dict) -> None:
    atomic_write_json(autopilot_path(), data, prefix=".ap.")


#: How long a writer waits for another process's write before going on
#: without the inter-process lock (callers run on the event loop too).
_FLOCK_WAIT_S = 5.0


@contextmanager
def _writing() -> Iterator[None]:
    """One read-modify-write of the store: :data:`_LOCK`, then an exclusive
    advisory lock on ``<store>.lock`` (``flights._store_write``'s scheme).

    The store is shared by every process on one config dir — two servers on
    one home, and the ticket pipeline, which arms from its own process. With
    the in-process lock alone, one process's whole-file rewrite (the lease
    refresh, every pass, for every armed session) dropped what another had
    just written. The kernel releases the lock if its holder dies; a holder
    wedged past :data:`_FLOCK_WAIT_S` is not waited for, and a lock file that
    can't be opened leaves the write under :data:`_LOCK` alone."""
    from backend import compat

    with _LOCK:
        fd: Optional[int] = None
        try:
            path = autopilot_path()
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            fd = None
        if fd is not None:
            deadline = time.monotonic() + _FLOCK_WAIT_S
            while True:
                try:
                    compat.flock(fd, compat.LOCK_EX | compat.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        os.close(fd)
                        fd = None
                        break
                    time.sleep(0.01)
        try:
            yield
        finally:
            if fd is not None:
                os.close(fd)  # closing the fd releases the flock


def _blank() -> dict:
    return {
        "depth": "",
        "state": "running",
        "step": "",
        # Once committed, merge into main on this computer (a Yes on a project
        # with no remote: core.carry.reach ``here``, core.merge_here). Only a
        # ship-now sets it; a new arming starts without it.
        "merge_here": False,
        "reason": "",
        # The server's own sentence for what this pass is waiting on ("waiting for
        # checks to finish", "prompt queue still has work"). next_action already
        # produces one for every wait; without a home for it the UI had to guess.
        "note": "",
        "source": "session",
        # The LANE this record carries out (see core.lanes): how far the session
        # was asked to go, which is ``depth`` except when "ask me before it
        # ships" holds the run one rung short of its first outward step — then
        # ``depth`` is that held rung and ``lane`` the target the approval
        # raises it to. "" for a record armed before lanes existed (its lane is
        # its depth). Facts the driver never reads; the ladder is unchanged.
        "lane": "",
        "ask_first": False,
        # WHO chose this lane: "user" (a person, through the UI) or
        # "agent:<title>" (an agent's MCP set_autopilot). An agent may never
        # raise — or lift "ask first" on — a lane its user chose.
        "by": "user",
        "item": "",
        "message": "",
        # Whether ``message`` is a PLACEHOLDER this server invented (the "Work on
        # <session>" default), rather than something a human or an intake item
        # named. Only a placeholder may be replaced at commit time by a
        # model-written message — an intake ticket's own title is the best subject
        # available and must survive.
        "message_auto": False,
        # Whether ``message`` was WRITTEN BY A MODEL from a diff at commit time
        # (kept so a pre-commit retry commits the same sentence). It is nobody's
        # words for the NEXT piece of work: a re-arm never carries it over as if
        # a human had typed it.
        "message_written": False,
        # A message DRAFTED for an "ask me first" approval card (written from
        # the diff when the run parked for your go): the card shows it, and —
        # unless you edit it — that exact text is what gets committed.
        "message_drafted": False,
        # The PR this run opened, so the UI can bring it up exactly once — the same
        # courtesy the manual "Make PR" button does.
        "url": "",
        # A PR title / body somebody wrote for this run (a team run's one PR,
        # built from its pieces). Empty = the make-PR step fills them from the
        # branch's commits, as it always has.
        "pr_title": "",
        "pr_body": "",
        "base": "",
        # "Using main: this repository has no staging branch" — the PR rung
        # passed over a configured base (backend.repo_base); the stop's receipt.
        "base_note": "",
        "branch": "",
        "retryable": [],
        "attempts": {},
        "skipped": [],
        "commits": 0,
        # Per-verb action counter, e.g. {"push": 2} — the backstop for a step that
        # keeps being attempted because the observed stage never changes.
        "issues": {},
        # The last action taken, whether its outcome is KNOWN to be a success
        # (the push route answered 2xx, the PR opened) and HEAD when it was
        # taken: what lets the next, different step go on without the cooldown
        # (see :func:`may_go_on`).
        "acted": "",
        "acted_ok": False,
        "acted_head": "",
        "idle_since": None,
        # When this run last SAW the agent working. Until it is set, a clean tree
        # means "not started yet", not "finished with nothing to show".
        "worked_at": 0.0,
        # When the current usage-limit hold began (0 = not holding). A weekly cap
        # can close the window for DAYS, which is far longer than any step
        # deadline — so the driver stops the deadline clock while a limit holds
        # and credits the whole stretch back when it lifts. Without it the run
        # halts hours into a wait it is meant to survive, and the work is still
        # sitting there uncommitted when the window reopens.
        "limited_at": 0.0,
        # A failure HANDED BACK to the agent (see :func:`hand_to_agent`): which
        # kind ("precommit" / "check" / "ci" / "conflict", "" = none), the stop
        # reason it replaced, how many hand-offs this run has made, when the
        # latest one began and the HEAD it began at. While ``fixing`` is set the
        # run stays armed and waits for the fix turn to end instead of halting,
        # which is what lets a fixed commit carry on to the push and the PR.
        "fixing": "",
        "fix_reason": "",
        "fix_rounds": 0,
        "fix_since": 0.0,
        "fix_head": "",
        # The failing hook's own output, read off the shell pane when the
        # commit failed (:func:`precommit_output`): the note quotes it, and
        # the row / bell can show it. Cleared once the fix turn is over.
        "fix_output": "",
        # Which failure the agent was last told about ("precommit:mypy",
        # "check", …) and how many times in a row that same one came back —
        # a second note says "second time" — plus the identity of the
        # failure a note was sent FOR, so the same failure observed again
        # (no new commit attempt, no new HEAD) is never sent twice.
        "fix_key": "",
        "fix_times": 0,
        "fix_sent": "",
        "step_since": 0.0,
        "acted_at": 0.0,
        "boot": "",
        # WHICH SERVER IS DRIVING THIS CHAIN, and when it last said so. Two servers
        # sharing one store (a dev instance on another port, say) both ran the
        # driver: they saw each other's boot id, each treated it as a restart, and
        # reset the idle dwell every pass — so the 30s settle could never elapse and
        # a chain sat at "agent just went idle" forever. Both would also have ACTED,
        # double-committing and double-pushing. One lease, one driver.
        "owner": "",
        "owner_at": 0.0,
        "started": 0.0,
        "updated": 0.0,
    }


def normalize_depth(value) -> str:
    """Coerce anything to a valid rung name, or ``""`` for "not a depth".

    ``""`` and ``"off"`` both mean "no run"; the caller decides which of the two
    it wants to store. ``"leave"`` (the lane routes' word for Off, see
    :mod:`backend.web.core.lanes`) is ``"off"`` too, so either spelling works
    on every input that takes a depth.
    """
    d = str(value or "").strip().lower()
    if d == "leave":
        d = "off"
    if d in ("", "off"):
        return "off" if d == "off" else ""
    return d if d in DEPTHS else ""


def _normalize(entry) -> dict:
    """Coerce a stored entry (any shape) into the canonical dict.

    This IS the migration mechanism — there is no version key. A record written
    by an older build simply gains the new fields at their defaults, and a
    hand-mangled one cannot crash a pass.
    """
    e = _blank()
    if not isinstance(entry, dict):
        return e
    e["depth"] = normalize_depth(entry.get("depth"))
    state = str(entry.get("state", "") or "running")
    e["state"] = state if state in ("running", "halted", "done") else "running"
    e["step"] = str(entry.get("step", "") or "")
    e["merge_here"] = bool(entry.get("merge_here", False))
    e["reason"] = str(entry.get("reason", "") or "")
    e["note"] = str(entry.get("note", "") or "")
    src = str(entry.get("source", "") or "session")
    e["source"] = src if src in SOURCES else "session"
    lane = str(entry.get("lane", "") or "").strip().lower()
    e["lane"] = lane if lane in LANE_NAMES else ""
    e["ask_first"] = bool(entry.get("ask_first", False))
    by = str(entry.get("by", "") or "user")
    e["by"] = by if by == "user" or by.startswith("agent:") else "user"
    e["item"] = str(entry.get("item", "") or "")
    e["message"] = str(entry.get("message", "") or "")
    e["message_auto"] = bool(entry.get("message_auto", False))
    e["message_written"] = bool(entry.get("message_written", False))
    e["message_drafted"] = bool(entry.get("message_drafted", False))
    e["url"] = str(entry.get("url", "") or "")
    e["pr_title"] = str(entry.get("pr_title", "") or "")[:256]
    e["pr_body"] = str(entry.get("pr_body", "") or "")[:60000]
    e["base"] = str(entry.get("base", "") or "")
    e["base_note"] = str(entry.get("base_note", "") or "")[:200]
    e["branch"] = str(entry.get("branch", "") or "")
    fixing = str(entry.get("fixing", "") or "")
    e["fixing"] = fixing if fixing in FIX_KINDS else ""
    e["fix_reason"] = str(entry.get("fix_reason", "") or "")
    e["fix_head"] = str(entry.get("fix_head", "") or "")
    e["fix_output"] = str(entry.get("fix_output", "") or "")[: OUTPUT_MAX_CHARS + 200]
    e["fix_key"] = str(entry.get("fix_key", "") or "")[:96]
    e["fix_sent"] = str(entry.get("fix_sent", "") or "")[:256]
    raw = entry.get("retryable")
    e["retryable"] = [str(h) for h in raw][:16] if isinstance(raw, list) else []
    att = entry.get("attempts")
    if isinstance(att, dict):
        out: Dict[str, int] = {}
        for k, v in list(att.items())[:32]:
            try:
                out[str(k)] = max(0, int(v))
            except (TypeError, ValueError):
                continue
        e["attempts"] = out
    iss = entry.get("issues")
    if isinstance(iss, dict):
        out2: Dict[str, int] = {}
        for k, v in list(iss.items())[:32]:
            try:
                out2[str(k)] = max(0, int(v))
            except (TypeError, ValueError):
                continue
        e["issues"] = out2
    sk = entry.get("skipped")
    e["skipped"] = [str(h) for h in sk][:16] if isinstance(sk, list) else []
    for key in ("commits", "fix_rounds", "fix_times"):
        try:
            e[key] = max(0, int(entry.get(key, 0) or 0))
        except (TypeError, ValueError):
            e[key] = 0
    idle = entry.get("idle_since")
    e["idle_since"] = float(idle) if isinstance(idle, (int, float)) else None
    for key in (
        "step_since",
        "acted_at",
        "started",
        "updated",
        "worked_at",
        "limited_at",
        "owner_at",
        "fix_since",
    ):
        try:
            e[key] = float(entry.get(key, 0.0) or 0.0)
        except (TypeError, ValueError):
            e[key] = 0.0
    e["boot"] = str(entry.get("boot", "") or "")
    e["owner"] = str(entry.get("owner", "") or "")
    e["acted"] = str(entry.get("acted", "") or "")[:32]
    e["acted_ok"] = bool(entry.get("acted_ok", False))
    e["acted_head"] = str(entry.get("acted_head", "") or "")[:64]
    return e


def may_go_on(rec: dict, action: str, snap: dict) -> bool:
    """May ``action`` run inside the cooldown that follows the last action?

    The cooldown exists because a stage that has not caught up yet asks for
    the SAME step again (a push read back as "committed" would push twice),
    so the same step always waits it out. A DIFFERENT step goes on at once
    when the step before is known to have succeeded: the push route answered
    2xx, the PR opened (``acted_ok``), a commit typed into the agent's shell
    shows as a new HEAD on a clean tree, or the check it started passed for
    this commit. An unknown or failed outcome keeps the wait. Pure.
    """
    last = str(rec.get("acted") or "")
    if not last or not action or action == last:
        return False
    if rec.get("acted_ok"):
        return True
    if last == "commit":
        head = str(snap.get("head") or "")
        return bool(head) and head != rec.get("acted_head") and not snap.get("dirty")
    if last == "run_check":
        check = snap.get("check") or {}
        return check.get("state") == "ok" and not check.get("stale")
    return False


# --- Pure ladder helpers -----------------------------------------------------
def stage_achieved(stage: str) -> str:
    """The highest rung a given session ``stage`` proves is complete."""
    return _STAGE_ACHIEVED.get(str(stage or ""), "")


def reaches(stage: str, depth: str) -> bool:
    """Whether ``stage`` already satisfies the target ``depth``.

    ``merge`` is never satisfied by a stage: the server has no "merged" stage (a
    merged PR moves the stage OFF "pr"), so the merge rung completes when the
    merge call returns ok, not by observation.
    """
    depth = normalize_depth(depth)
    if depth in ("", "off", "merge"):
        return False
    got = stage_achieved(stage)
    if not got:
        return False
    return DEPTH_ORDER.index(got) >= DEPTH_ORDER.index(depth)


def next_action(rec: dict, snap: dict) -> Tuple[str, dict]:
    """Decide the ONE thing to do next for a session. Pure — no I/O.

    ``rec`` is a normalized store record; ``snap`` is an observation::

        {"stage", "failed_step", "failed_hook", "dirty", "beyond_base",
         "activity", "limited", "queue_pending", "background_waiting", "check",
         "has_origin", "now"}

    Returns ``(action, detail)`` where action is one of ``wait`` (nothing to do
    yet), ``commit``, ``push``, ``make_pr``, ``merge``, ``done`` (target
    reached), or ``stop`` (halt and tell the human). ``detail`` carries
    ``reason`` for stop/wait and ``skip`` for commit; a stop the agent could
    fix itself also carries ``fix`` — "precommit" (with ``hook`` / ``step``),
    "check", "ci" or "conflict" — which the driver turns into a short note
    typed into the agent (see :func:`failure_note`).

    Keeping this pure is the point: the whole ladder-and-retry policy is
    table-testable with no git, no tmux and no network, and the impure driver
    becomes a dispatch loop with nothing to reason about.
    """
    depth = normalize_depth(rec.get("depth"))
    if depth in ("", "off"):
        return "stop", {"reason": "no target depth"}
    if rec.get("state") != "running":
        return "done" if rec.get("state") == "done" else "stop", {
            "reason": rec.get("reason") or ""
        }

    stage = str(snap.get("stage") or "")

    # A commit is in flight (the lock is held): the shell owns this session.
    if stage == "precommit":
        return "wait", {"reason": "pre-commit hooks are running"}

    if not rec.get("fixing"):
        return _ladder(rec, snap, depth, stage)

    # A FAILURE WAS HANDED BACK TO THE AGENT. Wait out its fix turn — it must be
    # seen working after the note, then settle idle like any finished turn —
    # and then pick the ladder up from wherever git is now. ``fixed`` tells the
    # driver the hand-off is over, whatever this pass decides.
    held = _fix_gate(rec, snap)
    if held is not None:
        return held
    if stage == "interrupt":
        # The hook failed and the tree is still dirty: the agent fixed the files
        # but did not commit (or its own commit failed again). Re-commit, as the
        # manual "Re-commit" button would; a fresh failure is a fresh stop.
        return "commit", {"skip": list(rec.get("skipped") or []), "fixed": True}
    head = str(snap.get("head") or "")
    if (
        rec.get("fixing") != "precommit"
        and head
        and head == rec.get("fix_head")
        and not snap.get("dirty")
    ):
        # Nothing moved: no commit, no edits. The agent decided it was not its
        # to fix (the note says to tell the user then), so the run stops with
        # the reason it originally stopped for rather than telling it again.
        return "stop", {
            "reason": rec.get("fix_reason") or "stopped",
            "fixed": True,
            "unfixed": True,
        }
    action, detail = _ladder(rec, snap, depth, stage)
    return action, {**detail, "fixed": True}


def _fix_gate(rec: dict, snap: dict) -> Optional[Tuple[str, dict]]:
    """While a failure is handed back: a wait until the agent's fix turn is
    over, or None once it is. The same corroboration as :func:`_agent_action`,
    plus "it was SEEN working after the hand-off" — the note is typed only once
    the agent is idle, so without it the run would carry on before the agent
    had even read what failed."""
    what = str(rec.get("fix_reason") or "the last failure")
    if snap.get("limited"):
        return "wait", {"reason": "usage limit — waiting for the window to reopen"}
    if float(rec.get("worked_at") or 0.0) <= float(rec.get("fix_since") or 0.0):
        return "wait", {"reason": "waiting for the agent to pick up the fix: " + what}
    if str(snap.get("activity") or "") != "idle":
        return "wait", {"reason": "the agent is fixing it: " + what}
    if snap.get("queue_pending"):
        return "wait", {"reason": "prompt queue still has work"}
    if snap.get("background_waiting"):
        return "wait", {"reason": "a background job the agent started is still waiting"}
    idle_since = rec.get("idle_since")
    if idle_since is None:
        return "wait", {"reason": "the agent is fixing it: " + what, "mark_idle": True}
    if float(snap.get("now") or 0.0) - float(idle_since) < IDLE_SETTLE_S:
        return "wait", {"reason": "confirming the agent is done fixing it"}
    return None


def _ladder(rec: dict, snap: dict, depth: str, stage: str) -> Tuple[str, dict]:
    """The rung-by-rung half of :func:`next_action`."""
    # Target already met — but FINISH only if this run actually did the work.
    #
    # A branch that already has an open PR satisfies a "pr" target the instant you
    # arm it, so finishing there means the press accomplished nothing and the toggle
    # switched itself off again. A run that has not acted yet stays armed and waits
    # for the agent instead; it completes when it has genuinely carried the work,
    # which is the point at which turning itself off is the right thing to do.
    if reaches(stage, depth):
        if int(rec.get("commits") or 0) > 0 or rec.get("step"):
            return "done", {}
        return "wait", {
            "reason": "%s: waiting for new work"
            % _ALREADY_WORDS.get(stage_achieved(stage), "Already done"),
            "idle_wait": True,
        }

    # A blocked commit: retry, skip, or halt.
    # A target of "agent only" must never run git commit — dispatch it before the
    # interrupt branch, which would otherwise re-commit on an allowlisted hook.
    if depth == "agent":
        return _agent_action(rec, snap, depth)

    if stage == "interrupt":
        return _interrupt_action(rec, snap)

    if stage == "provisioning":
        return "wait", {"reason": "workspace is still being provisioned"}

    if stage == "agent":
        return _agent_action(rec, snap, depth)

    # GIT CAN SAY "FINISHED" WHILE THE AGENT IS MID-TURN. A clean tree with
    # commits beyond the base reads "committed" the moment the agent merges its
    # base in (or commits its first step), and this run used to push one second
    # later: a ticket session's agent fast-forwarded to the forge's staging,
    # the branch looked like 339 commits of finished work, and it was pushed 22s
    # into the task — with nothing of the agent's in it. Until this run has
    # acted, the outward rungs wait for the same settled-idle turn a commit does.
    if not (int(rec.get("commits") or 0) > 0 or rec.get("step")):
        held = _agent_settled(rec, snap)
        if held is not None:
            return held

    if stage == "committed":
        if depth == "commit":  # defensive: reaches() already covered this
            return "done", {}
        # NEVER push the base branch. A session sitting on main/master has no
        # feature branch, so "push" means pushing the trunk itself and "open a PR"
        # is meaningless — there is nothing to open one against. This is not
        # hypothetical: a run on `main` pushed 20 files straight to origin/main and
        # the remote reported "Bypassed rule violations … Changes must be made
        # through a pull request". Committing is fine and already happened; going
        # further needs a branch, so stop and say exactly that.
        live = str(snap.get("branch") or "")
        if snap.get("on_base_branch") or live.lower() in TRUNK_BRANCHES:
            return "stop", {
                "reason": "committed, but this session is on %s — make a branch to push or PR"
                % (live or "the base branch")
            }
        if snap.get("has_origin") is False:
            return "stop", {"reason": "no origin remote — add one to push"}
        check = snap.get("check")
        state = str((check or {}).get("state") or "")
        # A failure recorded for an OLDER commit says nothing about this one —
        # which is exactly the state after the agent commits a fix. Re-run it
        # (below) rather than stopping on the old verdict.
        if state == "failed" and not (check or {}).get("stale"):
            return "stop", {
                "reason": "checks failed — fix them and re-run",
                "fix": "check",
            }
        if state == "running":
            return "wait", {"reason": "waiting for checks to finish"}
        # The push route SOFT-GATES on the verification check: in a repo that
        # declares a `check_command` it answers 409 "checks haven't passed for this
        # commit" whenever the result is missing, not-ok, or stale. Discovering
        # that by pushing turned into a permanent halt, so ask for the check here
        # instead. Never force past it — the gate is the owner's "if tests fail,
        # stop", and it is the one thing that must keep working.
        if snap.get("check_required"):
            if check is None or check.get("stale"):
                return "run_check", {"reason": "starting the verification check"}
            if state != "ok":
                return "wait", {"reason": "waiting for checks to finish"}
        return "push", {}

    if stage == "pushed":
        return "make_pr", {"base": rec.get("base") or ""}

    if stage == "pr":
        if depth != "merge":
            return "done", {}
        # Merge is the one irreversible rung, so CI gates it. "unknown" (no token,
        # no remote, API fault) is treated as pending and eventually times out —
        # never as permission to merge. "none" means this repo reports no checks at
        # all, which is a legitimate green light rather than something to wait for.
        # A named blocker is authoritative and specific — conflicts, a missing
        # review, a behind branch. Conflicts and reviews need a HUMAN, so they halt;
        # a check that is merely still running is a wait.
        blockers = list(snap.get("merge_blockers") or [])
        ci = str(snap.get("pr_checks") or "unknown")
        if blockers:
            if ci == "pending":
                return "wait", {"reason": "waiting for required checks: " + blockers[0]}
            return "stop", {
                "reason": "cannot merge — " + "; ".join(blockers),
                "fix": _blocker_fix(blockers),
            }
        if ci == "failed":
            return "stop", {"reason": "CI failed on the PR — not merging", "fix": "ci"}
        if ci in ("pending", "unknown"):
            return "wait", {"reason": "waiting for CI to pass before merging"}
        return "merge", {}

    return "wait", {"reason": "stage %s" % (stage or "unknown")}


def _interrupt_action(rec: dict, snap: dict) -> Tuple[str, dict]:
    """The retry policy for a pre-commit failure.

    A hook that failed WITHOUT changing any files has already defeated the shell
    one-liner's own retry loop (which only re-commits when an auto-fixer left
    unstaged changes). Some such failures are nonetheless spurious — an
    index-rebuilding hook with a corrupted index is the motivating case: it will
    fail identically forever and blocks the commit permanently, while its output
    has no bearing on whether the code is correct.

    So an ALLOWLISTED hook gets one plain retry (which clears a genuinely
    transient failure) and then one attempt with the hook bypassed via ``SKIP=``.
    Anything else — and every hook in :data:`NEVER_SKIP`, whatever the settings
    say — halts the run with the hook named, which is how a failing test keeps
    stopping the chain.
    """
    hook = str(snap.get("failed_hook") or "")
    step = str(snap.get("failed_step") or "")
    named = step or hook or "a hook"
    retryable = [h for h in (rec.get("retryable") or []) if h not in NEVER_SKIP]

    # THIS RUN HAS NOT COMMITTED YET. The "interrupt" it is looking at therefore
    # belongs to an EARLIER attempt — very often a manual commit whose
    # .mindflock_commit_status is still on disk — so halting here would abort the
    # press within seconds, blaming a failure the user pressed the button to get
    # past. Spend our own first attempt instead: that is byte-for-byte what the
    # manual "Re-commit" button does (re-stage the hooks' auto-fixes, same
    # message), and the policy below then governs everything after it.
    if int(rec.get("commits") or 0) == 0:
        return "commit", {"skip": list(rec.get("skipped") or [])}

    if "index.lock" in step:
        # git's lock, held for a moment by another git process — a transient
        # collision, not a failing hook. Retry it like the first attempt; a
        # lock that outlives every attempt is a stale one a person must remove.
        if int(rec.get("commits") or 0) < MAX_COMMIT_ATTEMPTS:
            return "commit", {"skip": list(rec.get("skipped") or [])}
        return "stop", {
            "reason": "git's index.lock is stuck — another git process holds it"
        }
    failed = {"fix": "precommit", "hook": hook, "step": named}
    if not hook:
        # No parseable hook id (a raw git hook, or the pane scrolled away).
        # Guessing from the display name is not possible — pre-commit's `name:`
        # is free text and does not map back to an id.
        return "stop", {"reason": "pre-commit failed at " + named, **failed}
    if hook in NEVER_SKIP or hook not in retryable:
        return "stop", {"reason": "pre-commit failed at " + named, **failed}
    if int(rec.get("commits") or 0) >= MAX_COMMIT_ATTEMPTS:
        return "stop", {
            "reason": "too many commit attempts; last failure: " + named,
            **failed,
        }

    tries = int((rec.get("attempts") or {}).get(hook) or 0)
    if tries == 0:
        return "commit", {"skip": list(rec.get("skipped") or []), "hook": hook}
    if tries == 1:
        skip = list(rec.get("skipped") or [])
        if hook not in skip:
            skip.append(hook)
        return "commit", {"skip": skip, "hook": hook, "skipping": hook}
    return "stop", {"reason": "pre-commit kept failing at " + named, **failed}


#: The closing sentence every failure note shares: fixing is the default, but
#: a failure that is really two pieces of work disagreeing is the user's call.
_NOTE_ESCALATE = (
    "If it is not yours to fix (it conflicts with a change someone else made, "
    "or needs a decision), stop and tell the user what conflicts instead."
)
#: What a hand-off note adds: the run is waiting, not over. The generic
#: wording, for a caller that does not say which steps are left (see
#: :func:`remaining_steps`).
_NOTE_RESUMES = (
    "When you finish, MindFlock carries on from your commit (push, PR) by itself."
)
#: Stripped from every value a note interpolates (hook names and step names
#: read off the pane, GitHub's blocker text, the repo's check command, the
#: failed hook's own output). The mailbox lane never types into a bare shell,
#: but like its own framing the note keeps no backtick, ``$``, ``;``,
#: backslash or single quote.
_NOTE_UNSAFE = re.compile(r"[`$;\\']")
#: "failed again (second time)": how a note counts the same failure coming back.
_ORDINALS = ("", "first", "second", "third", "fourth", "fifth")

# --- The failed hook's own output ---------------------------------------------
#: Caps on what a note quotes of a failed hook (and the record keeps): the
#: whole block, each line, and the line count — past it the HEAD and the TAIL
#: survive (a pytest run says what it ran first and what failed last).
OUTPUT_MAX_CHARS = 1500
OUTPUT_MAX_LINES = 25
OUTPUT_HEAD_LINES = 5
OUTPUT_LINE_CHARS = 200
#: How the note sets the output off from its sentences. The mailbox types a
#: note as ONE line (a newline would submit half of it), which folds every
#: line break and indent to a single space — the gutter is what still tells
#: one output line from the next once it is typed.
_OUTPUT_GUTTER = "    │ "
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
#: pre-commit's one line per hook ("ruff.......Passed"): where a section ends.
_HOOK_RESULT_RE = re.compile(r"^(.*?)\.{3,}.*\b(Passed|Failed|Skipped)\s*$")
_HOOK_ID_LINE_RE = re.compile(r"^\s*-\s*hook id:\s*(\S+)\s*$")
#: The commit one-liner's own lines (a later attempt typed into the shell).
_PLUMBING_RE = re.compile(r"\.mindflock_\w|precommit\.lock")
#: A shell prompt left under the output once the one-liner returned.
_PROMPT_RE = re.compile(r"[$%#❯>]\s*$")


def precommit_output(pane: str, hook: str = "") -> str:
    """The failed hook's own output, out of the shell pane the commit ran in —
    what the note quotes so the agent sees WHY without re-running anything.
    Pure; ``""`` when the pane holds no pre-commit failure.

    The section is the hook's ``- hook id: <hook>`` block (the LAST one: an
    auto-fix retry prints the run again) through the next hook's result line,
    the commit one-liner's next line, or the end; with no ``hook`` it is
    whatever follows the last ``…Failed`` line. ANSI and control characters
    go, the :data:`_NOTE_UNSAFE` characters are scrubbed per line, blank
    lines and the shell prompt under it are dropped, and it is capped at
    :data:`OUTPUT_MAX_LINES` (head :data:`OUTPUT_HEAD_LINES` + tail, with a
    "… N lines …" marker) and :data:`OUTPUT_MAX_CHARS`."""
    lines = _ANSI_RE.sub("", str(pane or "")).splitlines()
    hook = str(hook or "").strip()
    start = -1
    for i, line in enumerate(lines):
        m = _HOOK_ID_LINE_RE.match(line)
        if hook and m and m.group(1) == hook:
            start = i
    if start < 0:
        # No id to anchor on (a raw git hook, or the id scrolled away): the
        # output starts right under the last "…Failed" line.
        for i, line in enumerate(lines):
            r = _HOOK_RESULT_RE.match(line)
            if r and r.group(2) == "Failed":
                start = i + 1
    if start < 0:
        return ""
    body: List[str] = []
    for line in lines[start:]:
        if _HOOK_RESULT_RE.match(line) or _PLUMBING_RE.search(line):
            break
        clean = _CTRL_RE.sub("", _NOTE_UNSAFE.sub("", line.replace("\t", "    ")))
        clean = clean.rstrip()
        if clean.strip():
            body.append(clean)
    while body and _PROMPT_RE.search(body[-1]):
        body.pop()
    return _clip_output(body)


def _clip_output(lines: List[str]) -> str:
    """Head + tail of ``lines`` within the caps, with the cut counted."""
    lines = [
        ln if len(ln) <= OUTPUT_LINE_CHARS else ln[: OUTPUT_LINE_CHARS - 1] + "…"
        for ln in lines
    ]
    head = lines[:OUTPUT_HEAD_LINES]
    rest = lines[OUTPUT_HEAD_LINES:]
    keep = OUTPUT_MAX_LINES - OUTPUT_HEAD_LINES
    cut = max(0, len(rest) - keep)
    tail = rest[cut:]

    def render() -> str:
        marker = ["… %d line%s …" % (cut, "" if cut == 1 else "s")] if cut else []
        return "\n".join(head + marker + tail)

    while tail and len(render()) > OUTPUT_MAX_CHARS:
        tail.pop(0)
        cut += 1
    return render()[:OUTPUT_MAX_CHARS]


def remaining_steps(rec: dict, snap: dict) -> List[str]:
    """What Fast-track still does BY ITSELF once the agent has fixed the
    failure and committed, in words, in order — ``[]`` when that commit is the
    run's last step (a Commit target). Pure: from the run's ``depth`` and the
    observed ``stage`` (an open PR is pushed to, not opened again) plus
    ``check_required`` (the repo gates the push on its verification check,
    which the fix commit has not passed yet)."""
    depth = normalize_depth((rec or {}).get("depth"))
    if depth not in ("push", "pr", "merge"):
        return []
    snap = snap or {}
    pr_open = stage_achieved(str(snap.get("stage") or "")) == "pr"
    steps = []
    if snap.get("check_required"):
        steps.append("run the verification check")
    steps.append("push it to the open PR" if pr_open else "push the branch")
    if depth in ("pr", "merge") and not pr_open:
        steps.append("open the PR")
    if depth == "merge":
        steps.append("merge it once CI is green")
    return steps


def _steps_sentence(steps: List[str]) -> str:
    if not steps:
        return "That commit is as far as this session goes by itself."
    said = steps[0] if len(steps) == 1 else ", ".join(steps[:-1]) + " and " + steps[-1]
    return (
        "MindFlock will then %s by itself, so fixing and committing is all "
        "that is left for you." % said
    )


def failure_note(
    detail: dict,
    check_command: str = "",
    resumes: bool = False,
    remaining: Optional[List[str]] = None,
    attempt: int = 0,
) -> str:
    """The short note typed into the agent when its Fast-track run stops on
    something the agent can fix — or ``""`` when the stop carries no ``fix``.
    Pure: what failed, where to look, what to do. ``resumes`` is a hand-off
    (:func:`hand_to_agent`): the run waits for the fix and carries on, so the
    note says so instead of "stopped" — and, given ``remaining``
    (:func:`remaining_steps`), names the steps it will then take by itself.
    ``attempt`` ≥ 2 says the same failure came back ("second time").

    One line, except for a pre-commit stop whose ``detail["output"]`` holds
    the failed hook's output (:func:`precommit_output`): that follows the
    first sentence as an indented block, one output line per line. The
    mailbox types it folded into one line all the same."""

    def plain(value) -> str:
        # split/join also folds a newline (a multi-line check_command) into
        # one space: the sentences are single lines before the mailbox sees them.
        return " ".join(_NOTE_UNSAFE.sub("", str(value or "")).split())

    try:
        n = int(attempt or 0)
    except (TypeError, ValueError):
        n = 0
    times = (
        " (%s time)" % (_ORDINALS[n] if n < len(_ORDINALS) else "%dth" % n)
        if n >= 2
        else ""
    )
    again = " again" + times if times else ""
    fix = str((detail or {}).get("fix") or "")
    output = ""
    if fix == "precommit":
        hook = plain(detail.get("hook"))
        step = plain(detail.get("step")) or hook or "a hook"
        rerun = (
            '"pre-commit run %s" shows why' % hook
            if hook
            else 're-running "git commit" shows why'
        )
        what = "the pre-commit step %s failed%s, so nothing was committed (%s)." % (
            step,
            again,
            rerun,
        )
        todo = "Fix it and commit."
        output = str(detail.get("output") or "").strip("\n")
    elif fix == "check":
        cmd = ' ("%s")' % plain(check_command) if plain(check_command) else ""
        what = (
            "the verification check%s failed%s on your last commit, its output "
            "is in .mindflock_check.log." % (cmd, again)
        )
        todo = "Fix what failed and commit."
    elif fix == "ci":
        what = (
            "CI failed%s on the pull request for this branch, so it was not merged."
            % again
        )
        todo = "Find the failing check, fix it and commit."
    elif fix == "conflict":
        blockers = plain(
            str(detail.get("reason") or "").replace("cannot merge — ", "", 1)
        )
        what = "the pull request %scannot merge%s: %s." % (
            "still " if times else "",
            times,
            blockers or "it conflicts with its base",
        )
        todo = "Bring the base branch in, resolve the conflicts and commit."
    else:
        return ""
    if resumes:
        then = _NOTE_RESUMES if remaining is None else _steps_sentence(remaining)
        head, rest = "Shipping paused: " + what, "%s %s %s" % (
            todo,
            then,
            _NOTE_ESCALATE,
        )
    else:
        head, rest = "Shipping stopped: " + what, "%s %s" % (todo, _NOTE_ESCALATE)
    block = [
        _OUTPUT_GUTTER + ln
        for ln in (_NOTE_UNSAFE.sub("", raw).rstrip() for raw in output.splitlines())
        if ln.strip()
    ]
    if not block:
        return plain("%s %s" % (head, rest))
    return "%s Its output:\n%s\n%s" % (plain(head), "\n".join(block), plain(rest))


def _blocker_fix(blockers) -> str:
    """Which merge blockers the agent can fix on its own branch: a conflict or a
    branch behind its base ("conflict"), a failing required check ("ci"). A
    draft or a missing review is a person's call — ``""``, no note."""
    text = " ".join(str(b) for b in blockers).lower()
    if "conflict" in text or "behind" in text:
        return "conflict"
    if "check is failing" in text:
        return "ci"
    return ""


def _agent_settled(rec: dict, snap: dict) -> Optional[Tuple[str, dict]]:
    """A wait while the agent's turn is not settled over, else None: idle (never
    merely "not working") for :data:`IDLE_SETTLE_S`, not usage-limited, nothing
    queued, no backgrounded job it is waiting on."""
    activity = str(snap.get("activity") or "")
    if snap.get("limited"):
        return "wait", {"reason": "usage limit — waiting for the window to reopen"}
    if activity != "idle":
        return "wait", {"reason": "agent is %s" % (activity or "busy")}
    if snap.get("queue_pending"):
        return "wait", {"reason": "prompt queue still has work"}
    if snap.get("background_waiting"):
        # The turn ended, but a job the agent backgrounded is still waiting and
        # will wake it when it finishes. Bounded: a waiting job turns stuck
        # (and stops holding) after the job's own stuck threshold (claude_background: 15 min, raised by its learned rhythm or a declared expected duration).
        return "wait", {"reason": "a background job the agent started is still waiting"}
    idle_since = rec.get("idle_since")
    now = float(snap.get("now") or 0.0)
    if idle_since is None:
        return "wait", {"reason": "agent just went idle", "mark_idle": True}
    if now - float(idle_since) < IDLE_SETTLE_S:
        return "wait", {"reason": "confirming the agent is done"}
    return None


def _agent_action(rec: dict, snap: dict, depth: str) -> Tuple[str, dict]:
    """The "is the agent done?" gate.

    There is no signal for "the agent finished its task" — only for "a turn
    ended", and even that is produced by a stop-hook, an exit marker for ANY exit
    code, or a quiet pane. A crashed CLI and a completed task look identical
    here. So this gate stacks every cheap corroborating condition it can:

    * the activity probe says ``idle`` (never merely "not working");
    * it has said so continuously for :data:`IDLE_SETTLE_S`;
    * the account is not usage-limited (a limit can end a turn mid-task);
    * the session's prompt queue has nothing pending — that is what composes the
      two features instead of racing them: queue the follow-up turns you want and
      autopilot waits for the queue to drain before it commits;
    * the tree is actually dirty, so an agent that died before writing anything
      halts loudly instead of committing an empty tree.

    CRUCIALLY, a clean tree is only a FAILURE once this run has actually seen the
    agent do something (``worked_at``) or produce a commit. Arming is normally the
    FIRST thing you do — before the agent has written a line, or between turns, or
    while it is still starting up — and ``_agent_activity`` reports "idle" 8s after
    a static pane and instantly when a Stop hook fires. Halting then said "the
    agent finished without changing anything" about an agent that had not begun,
    roughly 35 seconds after every press. That was the single worst bug in the
    feature. Now it waits, bounded by the arm deadline.
    """
    held = _agent_settled(rec, snap)
    if held is not None:
        return held
    if depth == "agent":
        return "done", {}
    if not snap.get("dirty"):
        beyond = snap.get("beyond_base")
        if beyond is None:
            # Could not MEASURE how far ahead we are (no base branch resolved, or
            # the count failed). That is not evidence of "nothing happened", so it
            # must never be read as one — wait and re-measure.
            return "wait", {"reason": "working out what has already been committed"}
        if int(beyond) > 0:
            # Work is already committed; the stage just still reads "agent".
            return "done", {}
        if snap.get("work_committed"):
            # Committed by its agent before this run, and in its base since
            # (merged, by hand or anywhere): done, never "the agent finished
            # without changing anything" (judge 10, daily 4).
            return "done", {}
        # HAS THIS RUN ALREADY DONE SOMETHING? If so, the sentence below is a lie
        # and must never be reached. A session on its BASE branch lands here
        # permanently — `_session_stage` collapses to "agent" whenever
        # `origin/<base>..HEAD` is 0, which it always is once the base branch has
        # been pushed — so a run that had committed AND pushed reported "the agent
        # finished without changing anything", with commits=1 and step="push"
        # recorded right next to it.
        if int(rec.get("commits") or 0) > 0 or rec.get("step"):
            live = str(snap.get("branch") or "")
            if snap.get("on_base_branch") or live.lower() in TRUNK_BRANCHES:
                return "stop", {
                    "reason": "committed on %s — make a branch to push or PR"
                    % (live or "the base branch")
                }
            return "done", {}
        if not rec.get("worked_at"):
            # Armed before the agent got going. Wait for it, bounded by the arm
            # deadline — see the docstring.
            return "wait", {"reason": "waiting for the agent to start"}
        return "stop", {"reason": "the agent finished without changing anything"}
    return "commit", {"skip": list(rec.get("skipped") or [])}


# --- Store accessors ---------------------------------------------------------
def get(title: str) -> Optional[dict]:
    """The normalized record for ``title``, or None."""
    if not title:
        return None
    with _LOCK:
        entry = _load().get(title)
    return _normalize(entry) if entry is not None else None


def claim(title: str, owner: str, now: Optional[float] = None):
    """Take or refresh the driver lease for ``title``.

    Returns ``(rec, took_over)`` when this ``owner`` may drive the chain, or
    ``(None, False)`` when a DIFFERENT server holds a live lease. ``took_over`` is
    True when the lease changed hands (a restart, or a crashed owner), which is the
    signal to re-earn the idle dwell rather than trusting a stale one.

    Read-modify-write under the module lock, so the last writer wins within a
    process; across processes the staleness window is what keeps exactly one
    driver acting.
    """
    if not title or not owner:
        return None, False
    ts = float(now if now is not None else time.time())
    with _writing():
        data = _load()
        if title not in data:
            return None, False
        rec = _normalize(data[title])
        held = rec.get("owner") or ""
        fresh = ts - float(rec.get("owner_at") or 0.0) <= LEASE_STALE_S
        if held and held != owner and fresh:
            return None, False  # another live server is driving this one
        took = held != owner
        rec["owner"] = owner
        rec["owner_at"] = ts
        if took:
            # A new driver must not inherit a dwell it never observed.
            rec["idle_since"] = None
        rec["updated"] = ts
        data[title] = rec
        _save(data)
    return dict(rec), took


def dto(title: str):
    """The compact block a session's ``/api/instances`` row carries, or None.

    Lives here rather than in ``server.py`` because TWO callers need it and one of
    them (``core.pending``, which renders provisioning rows) cannot import the
    server without a cycle. A provisioning row that omitted this showed the
    fast-track toggle OFF for the whole clone window — exactly when you would want
    to change your mind — because intake arms BEFORE the session exists.
    """
    rec = get(title)
    if rec is None:
        return None
    return {
        "depth": rec.get("depth") or "",
        "state": rec.get("state") or "",
        "step": rec.get("step") or "",
        "reason": rec.get("reason") or "",
        "note": rec.get("note") or "",
        "url": rec.get("url") or "",
        "source": rec.get("source") or "session",
        "item": rec.get("item") or "",
        "skipped": list(rec.get("skipped") or []),
        # The failed hook's output the agent was handed (see precommit_output).
        "fix_output": rec.get("fix_output") or "",
        # When it last changed: a halt or a finish is said on the session
        # until its agent's state changes after this (web lib/shipOutcome).
        "at": float(rec.get("updated") or 0.0),
    }


def snapshot() -> dict:
    """Every record, normalized (for the DTO / diagnostics)."""
    with _LOCK:
        data = _load()
    return {t: _normalize(e) for t, e in data.items()}


def all_titles() -> List[str]:
    """Titles with a stored record."""
    with _LOCK:
        return list(_load().keys())


def arm(
    title: str,
    depth: str,
    *,
    source: str = "session",
    item: str = "",
    message: str = "",
    message_auto: bool = False,
    base: str = "",
    branch: str = "",
    retryable: Optional[List[str]] = None,
    boot: str = "",
    now: Optional[float] = None,
    lane: str = "",
    ask_first: bool = False,
    by: str = "user",
) -> Optional[dict]:
    """Record a target depth for ``title``, replacing any previous run.

    Returns the stored record, or None when ``depth`` is not a real rung (which
    is how "off" disarms). Safe to call for a title that has no session yet —
    that is exactly what the intake path does, so the target survives a
    provisioning crash or a restart mid-launch.
    """
    if not title:
        return None
    d = normalize_depth(depth)
    if d in ("", "off"):
        disarm(title)
        return None
    ts = float(now if now is not None else time.time())
    rec = _blank()
    rec.update(
        {
            "depth": d,
            "state": "running",
            "step": "",
            "source": source if source in SOURCES else "session",
            "lane": lane if lane in LANE_NAMES else "",
            "ask_first": bool(ask_first),
            "by": by if by == "user" or str(by).startswith("agent:") else "user",
            "item": str(item or ""),
            "message": str(message or ""),
            "message_auto": bool(message_auto),
            "base": str(base or ""),
            "branch": str(branch or ""),
            "retryable": [
                str(h) for h in (retryable or []) if str(h) not in NEVER_SKIP
            ][:16],
            "boot": str(boot or ""),
            "started": ts,
            "step_since": ts,
            "updated": ts,
        }
    )
    with _writing():
        data = _load()
        data[title] = rec
        _save(data)
    return dict(rec)


def update(title: str, **fields) -> Optional[dict]:
    """Merge ``fields`` into a record (read-modify-write under the lock)."""
    if not title:
        return None
    with _writing():
        data = _load()
        if title not in data:
            return None
        rec = _normalize(data[title])
        rec.update(fields)
        rec = _normalize(rec)
        rec["updated"] = time.time()
        data[title] = rec
        _save(data)
    return dict(rec)


def halt(title: str, reason: str, note: str = "") -> Optional[dict]:
    """Stop a run and record why, so the UI can say what needs a human.

    A silently stopped chain is the one failure mode that destroys trust in the
    feature, so the reason is required and always surfaced.

    Replaces ``note`` — it holds what the run was WAITING on, which is history
    the moment the run stops. Left behind, a finished record still read
    "pre-commit hooks are running" next to its own completion. A halt's own
    ``note`` says what was done about it (the agent was told what failed).
    """
    return update(
        title,
        state="halted",
        reason=str(reason or "stopped"),
        note=str(note or ""),
        fixing="",
    )


def can_hand_off(rec: dict) -> bool:
    """Whether this run may hand one more failure back to its agent."""
    return int((rec or {}).get("fix_rounds") or 0) < MAX_FIX_ROUNDS


def hand_to_agent(
    title: str, detail: dict, head: str = "", now: Optional[float] = None
) -> Optional[dict]:
    """Hand a fixable stop back to the agent INSTEAD of halting.

    The run stays ``running`` and :func:`next_action` waits for the agent's fix
    turn (see :func:`_fix_gate`), then carries on from wherever git is. Before
    this a fixable stop halted right after the note was sent, so a fix the
    agent committed went nowhere: the driver skips a halted run, and the push
    and PR that were the point of the run never happened. The per-verb and
    per-hook counters restart (a new commit is a new attempt); ``commits`` and
    ``skipped`` carry over.
    """
    ts = float(now if now is not None else time.time())
    fix = str((detail or {}).get("fix") or "")
    if fix not in FIX_KINDS:
        return None
    rec = get(title)
    if rec is None:
        return None
    reason = str((detail or {}).get("reason") or "stopped")
    return update(
        title,
        state="running",
        step="agent",
        fixing=fix,
        fix_reason=reason,
        fix_rounds=int(rec.get("fix_rounds") or 0) + 1,
        fix_since=ts,
        fix_head=str(head or ""),
        idle_since=None,
        step_since=ts,
        issues={},
        attempts={},
        note="waiting for the agent to pick up the fix: " + reason,
    )


def finish(title: str) -> Optional[dict]:
    """Mark a run complete (its target rung was reached). Clears the wait note —
    see :func:`halt`."""
    return update(title, state="done", reason="", note="", fixing="", fix_output="")


def disarm(title: str) -> bool:
    """Forget a run entirely. Returns whether there was one."""
    if not title:
        return False
    with _writing():
        data = _load()
        if title not in data:
            return False
        data.pop(title, None)
        _save(data)
    return True


def prune(live_titles, now: Optional[float] = None) -> int:
    """Drop records for sessions that no longer exist AND are past the arm grace.

    Mandatory, not housekeeping: titles are REUSED after a delete, so without
    this a recreated session would inherit the previous one's target and attempt
    counters. Finished/halted records are kept (the UI shows them) until their
    session goes away.

    THE GRACE WINDOW IS LOAD-BEARING, not politeness. Every intake entry point
    arms BEFORE its session exists — that is the whole point of keying the store
    by title (a forced start arms, then clones; the ingestion pipeline arms from a
    separate OS process and its session only reaches this engine after a save and
    an adopt). A prune that required the title to be live right now deleted every
    such record within one 5s pass, which silently disabled the entire intake half
    of the feature: you picked "take this to a PR", and nothing ever happened,
    with no halt reason because there was no record left to hold one.

    So a record younger than :data:`ARM_GRACE_S` is never dropped for being
    unknown — a cold clone plus provisioning can legitimately take that long. The
    reuse hazard is covered where it actually arises: the session-delete path
    disarms explicitly.
    """
    live = set(live_titles or [])
    ts = float(now if now is not None else time.time())
    with _writing():
        data = _load()
        dead = []
        for t, raw in data.items():
            if t in live:
                continue
            started = 0.0
            if isinstance(raw, dict):
                try:
                    started = float(raw.get("started") or 0.0)
                except (TypeError, ValueError):
                    started = 0.0
            if ts - started > ARM_GRACE_S:
                dead.append(t)
        if not dead:
            return 0
        for t in dead:
            data.pop(t, None)
        _save(data)
    return len(dead)
