"""Session state events: the *_changed diff, its settle windows, turn ends.

The poll handler and the /api/events state tick both report each session's
(status, activity, stage) here; :func:`_emit_state_changes` diffs it against
the last report and emits the ``session.*_changed`` events — flickers held
by the settle windows, everything swallowed inside the post-launch boot quiet
window. Its tail, :func:`_note_turn_boundary`, emits the notification-grade
``session.turn_ended`` once per observed work cycle, gated on human
presence (:func:`_note_human_input`, :func:`_tmux_client_input_recent`), the
queue's in-flight send and a running fast-track chain.

The snapshot, the human-input stamps and the tunables tests rebind on
``server`` (``_EVENT_SNAPSHOT``, ``_HUMAN_INPUT_AT``, ``_BOOT_QUIET_SECONDS``,
``_BOOT_MONO``, ``_ACTIVITY_SETTLE_SECONDS``, ``_TURN_END_DWELL_S`` …) are read
back through :func:`_server`, as is everything server-owned, so a patch on
``server`` (conftest zeroes the boot quiet window that way) steers this code.
server.py re-imports every name defined here.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from typing import Callable, Dict, List, Optional

from backend.session import tmux
from backend.session.tmux.tmux import exact_session_target
from backend.web.core import agent_state as _agent_state
from backend.web.core import asking as _asking
from backend.web.core import autopilot as _autopilot
from backend.web.core import draft as _draft
from backend.web.core import events as _events
from backend.web.core import ownership as _ownership
from backend.web.core import pane_scroll_find as _pane_scroll_find
from backend.web.core import prompt_queue as _prompt_queue
from backend.web.core import revive as _revive
from backend.web.core import start_guard as _start_guard
from backend.web.core import sleep as _sleep
from backend.web.core import spoken as _spoken


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


# Last status/activity/stage reported per title, so the poll handler and the
# /api/events state tick can emit session.*_changed events (B1/F6) by diffing.
# The lock makes diff+update atomic: the HTTP poll (worker thread) and the tick
# (to_thread) computing the same transition concurrently emit it exactly once —
# the shared snapshot IS the dedupe.
_EVENT_SNAPSHOT: Dict[str, dict] = {}
_EVENT_SNAPSHOT_LOCK = threading.Lock()

# Activity readings flap: one poll can misread a busy pane as "idle" (or
# "clarify"/"limit") and the next reads "working" again. The UI debounces its
# own *display* across 2 polls (frontend lib/stage.ts noteActivity), but events
# used to carry every raw diff — straight into ntfy pushes, desktop
# notifications, clarify toasts and shell hooks, and past the UI debounce via
# forceActivity ("authoritative push"). So transitions INTO these states are
# held until the reading has persisted this long; a flicker that reverts before
# then emits nothing at all. Transitions OUT (to "working"/"offline") stay
# instant — they are cheap to show and wrong to delay. The window is chosen
# > _PROBE_TTL (2.5s) so settling always requires a second INDEPENDENT probe,
# not the same memoized misread served twice; with the ~4s tick cadence a real
# stop settles one tick (~4s) later than it used to.
_SETTLE_ACTIVITIES = frozenset({"idle", "clarify", "limit"})
_ACTIVITY_SETTLE_SECONDS = 3.0
#: Stages that are TRANSIENT by nature (the commit's hooks running): a move
#: INTO one is held this long before it is announced, so a commit whose hooks
#: re-run (agent→precommit→agent→precommit→committed in a second — four bell
#: rows in the live run) announces only its net change. Short: only the
#: "hooks running" chip waits for it; every other stage is instant.
_TRANSIENT_STAGES = frozenset({"precommit"})
_STAGE_SETTLE_SECONDS = 2.0

# Boot quiet window: for this long after process start (a restart re-execs, so
# this is also "after every restart") the *_changed diff events are swallowed —
# the snapshot still updates, so post-window transitions diff against the truth.
# Rationale: rediscovered sessions first register as loading/offline and then
# "transition" to whatever state they were parked in before the restart —
# clarify, idle, limit — which re-announced the standing state of every session
# to every channel (ntfy, desktop, toasts, shell hooks) on every launch. Old
# news is not a transition. The UI never depended on these boot events (it
# polls /api/instances); a REAL transition inside the window is lost, which is
# the accepted cost of a quiet launch.
_BOOT_QUIET_SECONDS = 30.0
_BOOT_MONO = time.monotonic()

# A sleeping agent (core.sleep) was stopped on purpose, at the end of a turn,
# to give its memory back. Its reading is "offline" — the same as a crash —
# and "agent offline" is a default-on alarm (bell row, toast, push). So the
# emitter, the one place every channel listens to, records it as this word
# instead and announces neither the move INTO it nor the wake landing back
# at an idle prompt. Anything else out of it (a woken agent that starts
# working, or meets a dialog) is announced with ``old="sleeping"``.
_SLEEPING = "sleeping"


def _in_boot_quiet() -> bool:
    """Whether the process is still inside its post-launch quiet window."""
    srv = _server()
    return time.monotonic() - srv._BOOT_MONO < srv._BOOT_QUIET_SECONDS


# ---- the spoken line on an idle announcement ------------------------------ #
# Voice mode: when a session settles idle, the phone speaks the ``Say:`` line
# the session wrote (core.spoken.spoken_for). The words ride the two "it
# finished" events — ``session.activity_changed new="idle"`` (the chip, the
# page's instant cue) and ``session.turn_ended`` (notification-grade; the push
# body) — as ``data = {say, has_question, source, question}``. Each channel remembers
# the reply it last announced per session, and ``say`` is null when nothing
# newer exists: a session that goes idle again without a new reply (a /clear,
# a boot to a bare prompt, a wake, a non-Claude CLI that files no reply) must
# not re-speak its last words. Memory is per CHANNEL because the two events
# fire for the same turn, seconds to a minute apart, and both must carry it
# once. Dropped with the session (session_removal → ``_forget_spoken``).
# ``question`` is different: it is the question the session is asking RIGHT
# NOW (core.asking — the newest reply ends with one and nothing answered it),
# or null, on both channels whether or not ``say`` is.
_SPOKEN_ANNOUNCED: Dict[str, Dict[str, tuple]] = {}
_SPOKEN_ANNOUNCED_LOCK = threading.Lock()
_SPOKEN_NONE = {"say": None, "has_question": False, "source": "none"}


def _spoken_payload(title: str, channel: str) -> dict:
    """``{say, has_question, source, question}`` for ``title``'s idle
    announcement on ``channel`` (``"idle"`` for activity_changed, ``"turn"``
    for turn_ended): the spoken line when a reply this channel has not
    announced exists, else ``say: null``; ``question`` per the block comment
    above. One small cached file read; never raises."""
    out = _spoken_line(title, channel)
    out["question"] = _asking_question(title)
    return out


def _asking_question(title: str) -> Optional[str]:
    """The prose question ``title`` is asking right now (core.asking), or
    None. Never raises."""
    try:
        inst = _server().ENGINE.instances.get(title)
        if inst is None:
            return None
        got = _asking.current(title, inst, "idle")
    except Exception:  # noqa: BLE001 — enrichment, never a gate
        return None
    return got.get("text") if isinstance(got, dict) else None


def _spoken_line(title: str, channel: str) -> dict:
    """The ``{say, has_question, source}`` half of :func:`_spoken_payload`."""
    try:
        inst = _server().ENGINE.instances.get(title)
        if inst is None:
            return dict(_SPOKEN_NONE)
        sp = _spoken.spoken_for(title, inst)
    except Exception:  # noqa: BLE001 — the words are enrichment, never a gate
        return dict(_SPOKEN_NONE)
    say = sp.get("say") if isinstance(sp, dict) else None
    if not say:
        return dict(_SPOKEN_NONE)
    key = (sp.get("ts"), say)
    with _SPOKEN_ANNOUNCED_LOCK:
        seen = _SPOKEN_ANNOUNCED.setdefault(title, {})
        if seen.get(channel) == key:
            return dict(_SPOKEN_NONE)
        seen[channel] = key
    return {
        "say": say,
        "has_question": bool(sp.get("has_question")),
        "source": str(sp.get("source") or "none"),
    }


def _forget_spoken(title: str) -> None:
    """Drop ``title``'s announced-reply memory (session removal)."""
    with _SPOKEN_ANNOUNCED_LOCK:
        _SPOKEN_ANNOUNCED.pop(title, None)
        _REPLY_SEEN.pop(title, None)
        _REPLY_WORK.pop(title, None)
    _asking.forget(title)


# ---- the turn the poll never saw ------------------------------------------ #
# The emitter diffs ACTIVITY readings taken every few seconds (a 4s tick over
# a 2.5s probe memo). A one-line answer — "yes", "blue or green?", a count to
# five — is a 2-3s turn: the hook marker and Claude's live registry both pass
# through "working" and are back to "idle" before the next reading, so the
# snapshot says idle, then idle again, and NOTHING fires: no idle announcement
# with the spoken line, no work evidence, no ``session.turn_ended``, no push.
# In voice mode short answers are the norm, not the exception (QA 2026-10-23:
# four consecutive 2-3s turns produced zero events while the reply file
# changed every time).
#
# The reply file (``<marker dir>/<session>.reply.json``) is the Stop hook's
# own word that a turn ended — written once per turn, stamped by the CLI. A
# reply newer than the last one this emitter saw, on a session whose snapshot
# has read idle the whole time, is a turn the poll missed. It is announced as
# the working→idle it was (``data`` = the spoken line) and counts as work
# evidence for the turn-end announcement, in the marker lane: a hook, not a
# frame, is the source.
#
# Provenance: ``_REPLY_SEEN`` is seeded (never announced) the first time a
# session is sighted, so a restart does not re-announce the reply a dead
# server already spoke; a session with no reply yet seeds at 0.0 so its very
# first short turn counts. A reply the REAL transition already covered is
# told apart by its clock: the Stop hook stamps the file when the turn ends,
# and a reply stamped before (or within ``_REPLY_AFTER_IDLE_SLACK_S`` of) the
# moment the snapshot adopted idle belongs to the working→idle that was just
# announced — with ``say: null`` when the file landed a beat late, and the
# phone's GET /voice behind it — so it must not fire twice. A reply stamped
# AFTER the adoption is a turn that started and ended while we kept saying
# idle: the missed one. (The hook truncates its stamp to whole seconds and
# the probe lags the hook by a tick or two, hence the slack and the sign.)
_REPLY_SEEN: Dict[str, float] = {}
_REPLY_WORK: Dict[str, float] = {}
_REPLY_AFTER_IDLE_SLACK_S = 1.5


def _reply_stamp(title: str) -> Optional[float]:
    """The reply file's ``ts`` for ``title`` (epoch), or None without one."""
    try:
        reply = _spoken.read_reply(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001 — no reply reads as no reply
        return None
    if not reply:
        return None
    ts = reply[0]
    return float(ts) if ts else None


def _seed_reply_seen(title: str) -> None:
    with _SPOKEN_ANNOUNCED_LOCK:
        if title not in _REPLY_SEEN:
            _REPLY_SEEN[title] = _reply_stamp(title) or 0.0
    # The question announcer's provenance, on the same first pass: whatever
    # the newest reply asks when a session is first sighted is old news.
    try:
        inst = _server().ENGINE.instances.get(title)
    except Exception:  # noqa: BLE001
        inst = None
    if inst is not None:
        _asking.seed(title, inst)


# ---- "it asked you something" --------------------------------------------- #
# ``session.question``: the turn ended on a question asked in plain prose
# (core.asking — a dialog is ``activity_changed new="clarify"``, unchanged).
# Asked on every settled-idle pass, not only on the working→idle transition:
# the reply file can land a tick after the idle that ended its turn, and a
# turn the poll missed entirely (``_announce_missed_turn``) ends the same way.
# ``asking.announce`` claims each reply once, so one push per distinct reply
# however many passes see it; its first-sighting seed (``_seed_reply_seen``)
# keeps a restart quiet. A person typing straight into tmux after the reply
# (a raw attach, SSH — invisible to ``_note_human_input``) is already
# answering: the claim is spent without a word.
def _announce_question(title: str) -> None:
    """Emit ``session.question`` for ``title``'s newest reply when it asks
    and has not been announced. Never raises."""
    try:
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            return
        data = _asking.announce(title, inst)
        if data is None:
            return
        since = time.time() - float(data.get("ts") or 0.0)
        if since > 0 and srv._tmux_client_input_recent(title, since):
            return
        try:
            sp = _spoken.spoken_for(title, inst)
            if isinstance(sp, dict) and sp.get("say"):
                data["say"] = sp["say"]
        except Exception:  # noqa: BLE001 — the words are enrichment
            pass
        _events.BUS.emit("session.question", session=title, data=data)
    except Exception:  # noqa: BLE001 — a notification never breaks the tick
        pass


def _asking_payload(title: str) -> dict:
    """``{"asking": …}`` for a ``clarify`` announcement: the row's own
    ``asking`` (cached reads only), or ``{}``. Never raises."""
    try:
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            return {}
        got = srv._session_asking_cached(inst, "clarify")
        return {"asking": got} if isinstance(got, dict) else {}
    except Exception:  # noqa: BLE001 — enrichment, never a gate
        return {}


def _announce_missed_turn(title: str, prev: dict, snap: dict, now: float) -> None:
    """Announce a turn whose working phase fell between two idle readings
    (see the block comment above). Never raises."""
    try:
        if snap.get("activity") != "idle" or prev.get("activity") != "idle":
            return
        ts = _reply_stamp(title)
        with _SPOKEN_ANNOUNCED_LOCK:
            seen = _REPLY_SEEN.get(title)
            if seen is None:
                _REPLY_SEEN[title] = ts or 0.0
                return
            if ts is None or ts <= seen:
                return
            _REPLY_SEEN[title] = ts
            adopted = float(snap.get("activity_epoch") or 0.0)
            if ts <= adopted + _REPLY_AFTER_IDLE_SLACK_S:
                return  # the transition that adopted this idle announced it
        payload = _spoken_payload(title, "idle")
        if not payload.get("say"):
            return  # announced already (or the reply has nothing to say)
        _REPLY_WORK[title] = ts
        _events.BUS.emit(
            "session.activity_changed",
            session=title,
            old="working",
            new="idle",
            data=payload,
        )
    except Exception:  # noqa: BLE001 — the words are enrichment, never a gate
        pass


def _emit_state_changes(title: str, status: str, activity: str, stage: str) -> None:
    """Diff a session's freshly computed state against the last snapshot and
    emit ``session.status/activity/stage_changed`` events on the bus. The first
    sighting only seeds the snapshot (creation is announced by its endpoint;
    created sessions are pre-seeded so their first real transition emits, F6).

    Activity transitions into :data:`_SETTLE_ACTIVITIES` are debounced: the
    candidate value parks in the snapshot's ``pending_activity`` (value,
    first-seen monotonic ts) while the snapshot keeps announcing the old
    activity, and only a reading that persists ``_ACTIVITY_SETTLE_SECONDS``
    emits. A flicker that reverts first is dropped without a trace — the whole
    point: a one-tick "idle" misread must not push a phone notification."""
    srv = _server()
    now = time.monotonic()
    if activity == "offline" and _sleep.is_sleeping(title):
        activity = _SLEEPING
    with _EVENT_SNAPSHOT_LOCK:
        prev = srv._EVENT_SNAPSHOT.get(title)
        snap = {
            "status": status,
            "activity": activity,
            "stage": stage,
        }
        if (
            prev is not None
            and activity != prev.get("activity")
            and activity in _SETTLE_ACTIVITIES
            # An AUTHORITATIVE idle/clarify skips the settle. The 3s parking
            # exists for pane-derived MISREADS — a scrolling menu matched as a
            # waiting prompt, a redraw matched as idle — and a hook marker
            # cannot misread a frame: it changes only when the CLI fires a
            # hook. Holding it 3s+a tick was pure latency on the chip and on
            # the default-on "needs your input" push. Deliberately NOT
            # "limit": both marker-branch limit reclassifications are really
            # pane facts (a capture matched against the limit patterns — see
            # _idle_or_limit / _limit_on_pane), and a single frame CAN misread
            # those (scrollback in copy-mode, agent output quoting a banner),
            # so the default-on "ran out of usage" push keeps its two-sighting
            # guard. What a marker CAN legitimately do is flip idle→working at
            # a chained turn boundary (Stop then an immediate
            # UserPromptSubmit); the skip lets that pair through where the
            # settle sometimes swallowed it — an extra chip flick per chained
            # turn, accepted for the latency. The check binds source to THIS
            # value atomically (see reading_is_authoritative) so a stale
            # memoized reading can never borrow a newer reading's authority —
            # any mismatch takes the settle, the guarded path.
            and not (
                activity in ("idle", "clarify")
                and _agent_state.reading_is_authoritative(title, activity)
            )
        ):
            pending = prev.get("pending_activity")
            if pending is None or pending[0] != activity:
                # New candidate (or the candidate changed): start settling.
                snap["activity"] = prev.get("activity")
                snap["pending_activity"] = (activity, now)
            elif now - pending[1] < srv._ACTIVITY_SETTLE_SECONDS:
                snap["activity"] = prev.get("activity")
                snap["pending_activity"] = pending
            # else: settled — snap keeps the new activity and the diff below
            # emits the transition.
        # An agent the kernel killed that is coming back by itself
        # (core.revive auto-revive): its trip through Offline is not news, so
        # the snapshot keeps announcing what it was doing. The row still reads
        # Offline. Given up on (rate limit, a skip rule), it is announced.
        if (
            prev is not None
            and activity == "offline"
            and prev.get("activity") != "offline"
            and _revive.holds_offline(title)
        ):
            snap["activity"] = prev.get("activity")
        # An agent that could not START (core.start_guard): its Offline — or
        # the error dialog it stays up on, read as a question — is the
        # guard's to tell (the row while it retries, ONE To-do when it gives
        # up), never a bell, toast or push of its own.
        if (
            prev is not None
            and activity in ("offline", "clarify")
            and prev.get("activity") != activity
            and _start_guard.holds_quiet(title)
        ):
            snap["activity"] = prev.get("activity")
        # A move INTO a transient stage parks like a settling activity; a
        # flicker back out of it (or on through it) within the window announces
        # only the net change. Suppressed HERE, at the one emitter, so the
        # bell, toasts, ntfy and hooks all see the same single event.
        if (
            prev is not None
            and stage != prev.get("stage")
            and stage in _TRANSIENT_STAGES
        ):
            pending = prev.get("pending_stage")
            if pending is None or pending[0] != stage:
                snap["stage"] = prev.get("stage")
                snap["pending_stage"] = (stage, now)
            elif now - pending[1] < _STAGE_SETTLE_SECONDS:
                snap["stage"] = prev.get("stage")
                snap["pending_stage"] = pending
        # When the ANNOUNCED activity was adopted. Deliberately not
        # agent_state's ``state_since`` (when the raw reading changed): the
        # dwell below must measure how long we have been telling people this,
        # and the wedged-session watchdog must measure what the pane is
        # actually doing. Neither may gate the other.
        if prev is None or snap["activity"] != prev.get("activity"):
            snap["activity_at"] = now
            # Epoch twin of activity_at, for comparison with the reply file's
            # stamp (_announce_missed_turn); monotonic above for the dwell.
            snap["activity_epoch"] = time.time()
        else:
            snap["activity_at"] = prev.get("activity_at", now)
            snap["activity_epoch"] = prev.get("activity_epoch", time.time())
        srv._EVENT_SNAPSHOT[title] = snap
    if prev is None:
        _seed_reply_seen(title)
        return
    # Baseline the reply file on the first pass for THIS session too (a
    # created session is pre-seeded by _seed_event_snapshot, so it never takes
    # the branch above), and do it inside the boot-quiet window as well: the
    # baseline is what tells a reply that lands later apart from one that was
    # already there, and a session created during the quiet window would
    # otherwise have its first short turn baselined away.
    _seed_reply_seen(title)
    if not srv._in_boot_quiet():
        _announce_missed_turn(title, prev, snap, now)
        for field, event, new in (
            ("status", "session.status_changed", status),
            ("activity", "session.activity_changed", snap["activity"]),
            ("stage", "session.stage_changed", snap["stage"]),
        ):
            old = prev.get(field)
            if old == new:
                continue
            if field == "activity" and (
                new == _SLEEPING or (old == _SLEEPING and new == "idle")
            ):
                continue  # a sleep, or a wake back to its prompt: not news
            if field == "activity" and new == "idle":
                # The turn's spoken line rides the idle announcement (voice).
                _events.BUS.emit(
                    event,
                    session=title,
                    old=old,
                    new=new,
                    data=_spoken_payload(title, "idle"),
                )
                continue
            if field == "activity" and new == "clarify":
                # The prompt rides its own announcement, so a card paints
                # from the push (data: {"asking": the row's asking}).
                _events.BUS.emit(
                    event,
                    session=title,
                    old=old,
                    new=new,
                    data=_asking_payload(title),
                )
                continue
            _events.BUS.emit(event, session=title, old=old, new=new)
        if snap["activity"] == "idle":
            _announce_question(title)
    # Verify — the SECOND of two triggers that write a test plan for freshly
    # pushed work. The first is the ``session.pushed`` subscriber below, fed by
    # the live_stage push watcher, which is the better signal (it knows the sha
    # actually reached origin) but is not a guarantee: watchers cap at
    # ``live_stage._MAX_WATCHERS`` (4) and expire after 180s, so a flock pushing
    # five sessions at once, or a push whose hooks run past the deadline, simply
    # never announces. The stage ladder has neither limit — it is recomputed for
    # every session on every tick — so it catches what the watcher drops.
    # Deliberately redundant, and safe precisely because it is:
    # ``test_plans.ensure_plan_for`` is idempotent per (session, branch) — and
    # per (repo, branch) across sessions, so two windows on one branch also
    # make one plan — so the loser of the race does no work at all. Cheap
    # enough to be unconditional: this fires on a stage TRANSITION, not on
    # every tick.
    if prev.get("stage") != stage and stage == "pushed":
        srv._ensure_test_plan(title)
    # Turn boundaries are decided on every pass, not only on a transition: the
    # dwell below is a duration, and the tick that satisfies it is by
    # definition one where nothing changed.
    srv._note_turn_boundary(title, snap, now)


# ---- "a turn ended" vs "the activity value is idle" ----------------------- #
# ``session.activity_changed new="idle"`` is a UI fact: paint the chip grey. It
# fires at the end of EVERY assistant turn (claude.py's _HOOK_EVENT_STATES maps
# both Stop and SessionEnd to idle), on /clear, on a session that merely booted
# to a bare prompt, and on any reading that settles to idle out of offline. It
# is the wrong fact to interrupt a human with — a ten-turn conversation
# produced ten "finished" alerts, and re-opening a closed window produced one
# for a session that had run nothing at all.
#
# ``session.turn_ended`` is the notification-grade fact, and it asserts three
# things at once: this agent was OBSERVED working in this tmux incarnation, it
# has been continuously idle since, and nothing is queued to wake it back up.
# Every "the agent is done" channel keys on THIS; nothing keys on the raw idle.
#
# The dwell is TIERED by how the work evidence was corroborated
# (``agent_state.work_evidence``), because the dwell only has to buy the
# confidence the evidence itself lacks. It used to be a flat 45s chosen as a
# blanket over three hazards — a human typing a follow-up, the queue's send
# path, autopilot's own settle — each of which is now checked EXACTLY by its
# own gate below (recent human keystrokes, the drain's sent_at grace, the
# autopilot record's state), so the time-padding survives only where the
# evidence is weak:
#
#   * "marker" (the CLI's own hook report) — 12s. The Stop hook is
#     authoritative that the turn ended; the working→idle transition also
#     forces a FRESH limit-screen probe (see agent_state._idle_or_limit), so
#     the old 15s probe-cache blind window no longer bounds this tier. 12s is
#     three 4s ticks: enough that two unsynchronised tickers plus an on-demand
#     `_republish_session` shift the answer by a tick, not by half the dwell,
#     and enough to ride out hook-chained auto-continues (a Stop followed
#     immediately by a UserPromptSubmit reads working again within a tick).
#   * "status" (the provider's live-turn status line) — 25s. The turn-END
#     detection here is itself pane-based (`_ACTIVITY_IDLE_AFTER` of static
#     pane before idle is even reported), so the dwell carries more of the
#     burden than it does for a hook CLI.
#   * "cpu" (the sustained-CPU backstop), or no recorded evidence — 45s,
#     unchanged. The weakest tier stays the slowest; that is the deal the
#     backstop was admitted on.
#
# What the dwell deliberately no longer covers, because the exact gates do:
#   * the inter-turn gap of an INTERACTIVE conversation — `_HUMAN_HOLD_S`
#     holds the announcement while keystrokes have recently reached this
#     session (terminal, /send, send-now, voice, mobile compose);
#   * the queue's pop→visible-working window — `_QUEUE_SEND_GRACE_S` holds
#     while a just-sent prompt has not yet been seen working (peek_next reads
#     None the instant the last prompt is POPPED, which is at tmux-typing
#     time, not at pickup time);
#   * fast-track — held exactly while the session's autopilot record says
#     state == "running", so the order is always "the chain decided the agent
#     was done, THEN we said so", at any dwell.
# `_ACTIVITY_SETTLE_SECONDS` (3.0) is a FLICKER filter — it can only suppress
# a reading that reverts, and a session parked at its prompt never reverts. It
# is structurally incapable of answering this question at any tier.
_TURN_END_DWELL_S = 45.0
_TURN_END_DWELL_MARKER_S = 12.0
_TURN_END_DWELL_STATUS_S = 25.0
#: Dwell per work-evidence tier; unknown/absent evidence gets the slow lane.
_TURN_END_DWELLS = {
    "marker": _TURN_END_DWELL_MARKER_S,
    "status": _TURN_END_DWELL_STATUS_S,
}

# Hold "has finished" while a human has recently typed into this session — a
# person mid-composition is about to start the next turn, and a person typing
# in the window does not need a push about the window. Stamped by
# `_note_human_input` from every human input path (both terminal websockets,
# /send, queue send-now; voice dictation and the mobile composer ride the
# terminal socket) and never by automation (queue drain, limit auto-resume and
# the trust-gate dismissal all go through `tmux send-keys`, which touches none
# of those paths). Presence only tunes TIMING: the hard gates above it
# guarantee the announcement's sentence is true, so a missed stamp (a user
# typing into tmux directly, outside the web UI) merely announces sooner, and
# an over-eager stamp (scroll wheels ride the same socket) merely announces
# later.
_HUMAN_HOLD_S = 45.0
#: Ignore terminal input for this long after a websocket attaches: tmux probes
#: a newly attached client and xterm.js auto-answers through the same data
#: path as keystrokes, so attach/reconnect bursts are not presence.
_ATTACH_PROBE_GRACE_S = 2.0
_HUMAN_INPUT_AT: Dict[str, float] = {}


def _note_human_input(title: str, person: str = "", device: str = "") -> None:
    """Record that a human just put input into ``title``'s window — per
    title for the announcement gate below, and per (title, person, device)
    for the session's ``viewers`` (core.ownership) when the caller knows
    who."""
    _server()._HUMAN_INPUT_AT[title] = time.time()
    # A copy moved here whose hold ended is taken over by a person's input:
    # a late abort from its sender never closes it.
    try:
        from backend.web.core import placement_handoff as _handoff

        _handoff.note_input(title)
    except Exception:  # noqa: BLE001 — presence stamping must never fail
        pass
    # Whatever the session's last reply asked is being answered.
    _asking.note_input(title)
    # An unsent prompt it was showing as "Writing…" may be sent or cleared.
    _draft.note_input(title)
    if person:
        try:
            _ownership.note_input(title, person, device)
        except Exception:  # noqa: BLE001 — presence stamping must never fail
            pass
    # A person in the pane: a background find index there stops at once.
    try:
        _pane_scroll_find.cancel_background(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001 — presence stamping must never fail
        pass


def _tmux_client_input_recent(title: str, within: float) -> bool:
    """Whether any tmux client attached to ``title``'s session saw input in
    the last ``within`` seconds — the presence signal for people the web
    surfaces cannot see: a Windows Terminal tab, a raw ``tmux attach``, SSH.
    Their keystrokes never cross a MindFlock route, so without this the
    presence gate would buzz a direct-tmux conversation once per turn.

    Asked only at announce time (one ``list-clients`` per announce-eligible
    tick, after every cheaper gate has passed), never on the poll path.
    Over-counts in one known way: the web terminal is itself an attached
    client, and its terminal emulator answers tmux's attach-time device
    probes as client input — so a reconnect storm (wifi blip, laptop wake)
    reads as presence and defers announcements up to ``within``. That errs
    the direction this whole pipeline errs: late, never wrong. Best-effort:
    any failure reads as "nobody there" and the announcement proceeds.
    """
    try:
        name = tmux.to_mindflock_tmux_name(title)
        cp = _server()._run_capped(
            [
                "tmux",
                "list-clients",
                "-t",
                exact_session_target(name),
                "-F",
                "#{client_activity}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if cp.returncode != 0:
            return False
        now = time.time()
        for tok in cp.stdout.decode("utf-8", "replace").split():
            try:
                if now - float(tok) < within:
                    return True
            except ValueError:
                continue
    except Exception:  # noqa: BLE001 — presence is a courtesy, never a gate
        pass
    return False


# Hold "has finished" while a queued prompt is in flight: `record_sent` POPS
# the item the moment tmux typing succeeds, so `peek_next` reads None seconds
# to minutes before the agent visibly starts the turn (or never, for a send
# that didn't take). The drain's own record carries the exact facts — `armed`
# flips back True only when the drain OBSERVES working, and `sent_at` stamps
# the send — so the gate is "sent, not yet seen working, recently": precise
# where the old flat dwell was a blanket. Past the grace with the agent never
# seen working, the send is presumed lost (the drain's own recovery for that
# is `_QUEUE_REARM_IDLE`) and the announcement falls through, exactly as the
# flat 45s used to behave.
_QUEUE_SEND_GRACE_S = 60.0


def _autopilot_running(title: str) -> bool:
    """Whether a fast-track chain is genuinely mid-flight on ``title``: its
    record reads ``running`` AND a driver still holds the lease. Bounded by
    that lease: the driver early-returns WITHOUT claiming on the paths it
    cannot step (budget lock, missing worktree), so a chain nobody is actually
    advancing goes lease-stale — "running" alone must not be able to mute or
    hold a session forever. A file read; call it after the cheaper gates."""
    run = _autopilot.get(title)
    if run is None or (run.get("state") or "") != "running":
        return False
    try:
        owner_at = float(run.get("owner_at") or 0.0)
    except (TypeError, ValueError):
        return True  # a running record we cannot read: hold, as before
    return time.time() - owner_at <= _autopilot.LEASE_STALE_S * 2


def _nothing_pending(srv, title: str) -> bool:
    """Gates 5-8 of :func:`_note_turn_boundary`: nothing queued, no send in
    flight, no human at the keys, fast-track not mid-chain."""
    if _prompt_queue.peek_next(title) is not None:
        return False
    # A popped-but-not-picked-up prompt: the drain disarms on send and
    # re-arms only when it OBSERVES working, so "disarmed and recently
    # sent" is precisely the in-flight window peek_next cannot see.
    q = srv._QUEUE_STATE.get(title)
    if (
        q
        and not q.get("armed", True)
        and time.time() - float(q.get("sent_at") or 0.0) < _QUEUE_SEND_GRACE_S
    ):
        return False
    if time.time() - srv._HUMAN_INPUT_AT.get(title, 0.0) < _HUMAN_HOLD_S:
        return False
    if srv._tmux_client_input_recent(title, _HUMAN_HOLD_S):
        return False
    # Exact, not a bigger number: while the chain runs, its own events are
    # the narrative, and its completion releases this gate. A file read,
    # but only reachable once every cheaper gate has passed — at most a
    # couple of reads per announce, not per tick. Bounded by the driver's
    # own lease: _autopilot_observe early-returns WITHOUT claiming on the
    # paths it cannot step (budget lock, missing worktree), so a chain no
    # driver is actually advancing goes lease-stale and announcements
    # resume — "running" alone must not be able to mute a session forever.
    if srv._autopilot_running(title):
        return False
    return True


# ---- the finish, at once, when it is unmistakable (newcomer walk, N4) ----- #
# The dwell holds "has finished" 12-45 s, and Needs you's review card with
# it. When the end is the agent's OWN word (the marker lane: its Stop hook,
# authoritative for the idle reading, or its reply file) and nothing else
# is pending (_nothing_pending), ``session.turn_finishing`` fires at once,
# once per cycle of work, and the review card files from it without a
# push. If the agent reads working again before the dwell confirms the end,
# ``session.turn_finishing`` fires again with ``withdrawn: true`` and the
# card is taken back; that session then waits the full dwell until a turn
# end is confirmed, so a card never flickers twice. Everything else (the
# bell, the push, "has finished") still waits for ``session.turn_ended``.
#: title → the work stamp whose finish went early (unconfirmed yet).
_EARLY_FINISH: Dict[str, float] = {}
#: Sessions whose early card was withdrawn: no early card until confirmed.
_EARLY_HELD: set = set()


def _early_finish(srv, title: str, worked: float) -> None:
    if title in _EARLY_HELD or _EARLY_FINISH.get(title) == worked:
        return
    if not _nothing_pending(srv, title):
        return
    _EARLY_FINISH[title] = worked
    _events.BUS.emit("session.turn_finishing", session=title, data={"withdrawn": False})


def _withdraw_early(title: str) -> None:
    if _EARLY_FINISH.pop(title, None) is None:
        return
    _EARLY_HELD.add(title)
    _events.BUS.emit("session.turn_finishing", session=title, data={"withdrawn": True})


def _note_turn_boundary(title: str, snap: dict, now: float) -> None:
    """Emit ``session.turn_ended`` once per observed work cycle. Never raises.

    Called from the tail of :func:`_emit_state_changes` with the settled
    snapshot, so it sees exactly the activity the rest of the app was told
    about. Eight gates, in cheapest-first order:

    1. **The settled activity is idle.** ``limit`` is deliberately excluded — a
       turn the usage cap cut short is not a turn that ended, and the
       default-on ``usage_limit`` rule already covers it. So is ``offline``.
    2. **Boot quiet**, for the same reason the diff events observe it: a
       restart rediscovers every parked session and none of that is news.
    3. **Provenance.** ``agent_state.worked_at`` is None unless work by this
       agent was CORROBORATED in its CURRENT tmux incarnation — the CLI's own
       hook/live report, or (only for a CLI that has none) a sustained run of
       proven-busy pane polls. Two failures live here. Re-opening a window
       relaunches its CLI, and the fresh incarnation has no work behind it, so
       no amount of idling produces a "finished". And a parked session that
       merely LOOKS busy for a poll — its own auto-updater, a ``/clear``, a GC
       pause, anything that crosses the CPU threshold — moves the badge and
       arms nothing: the reading is enough to paint a chip, never to interrupt
       a human.
    4. **Dwell**, tiered by the evidence's own strength (`_TURN_END_DWELLS`
       via ``agent_state.work_evidence``) and asked of both clocks: since the
       announced activity became idle, AND since the agent was last seen
       working. They can disagree, and the second is what the sentence
       actually claims.
    5. **Nothing queued.** An exact check of the pending list. Exact about
       prompts still WAITING — the next gate covers the one already sent.
    6. **No send in flight.** The drain popped a prompt (peek reads None) but
       has not yet observed the agent working: `_QUEUE_SEND_GRACE_S` against
       the drain's own ``sent_at``/``armed`` record.
    7. **No human at the keys.** `_HUMAN_HOLD_S` since the last keystroke
       reached this session — a person mid-follow-up is not a finished run,
       and a person typing in the window does not need a push about it.
    8. **Fast-track is not mid-chain.** Held exactly while the autopilot
       record reads ``running`` — the chain announces its own outcome, and
       "finished" before its commit/push/PR lands would be mistimed at best.

    Emitting SPENDS the evidence (``agent_state.claim_work``). That, not a
    seconds window, is the real dedupe: one announcement per cycle of observed
    work, however long the session then sits there. The next ``working`` reading
    re-arms it. The claim is atomic because two 4s tickers and an on-demand
    republish all run this, and winning the claim is what grants the right to
    speak.
    """
    srv = _server()
    try:
        if snap.get("activity") == "working":
            _withdraw_early(title)
        if snap.get("activity") != "idle" or srv._in_boot_quiet():
            return
        # Evidence label BEFORE the timestamp — the mirror of _verdict's write
        # order, so no interleaving can pair an old stamp with a newer, faster
        # label (a fresh stamp always fails the dwell; see _verdict).
        evidence = _agent_state.work_evidence(title)
        worked = _agent_state.worked_at(title)
        from_reply = False
        if worked is None:
            # A turn the poll missed (see _announce_missed_turn): the Stop
            # hook's reply file is the work evidence, in the marker lane —
            # the CLI's own word for both the work and its end.
            worked = _REPLY_WORK.get(title)
            if worked is None:
                return
            evidence, from_reply = "marker", True
        # The tier is keyed on how the WORK was corroborated, but the fast
        # lane also needs the END to be the CLI's own word: marker-armed work
        # whose idle reading came from the PANE (the marker went stale mid-
        # turn and a scrolled-back capture read as parked) is a pane-detected
        # end wearing marker-armed evidence, and 12s of that can announce —
        # and SPEND — a turn that is still running. Mismatch takes the slow
        # lane outright.
        if (
            evidence == "marker"
            and not from_reply
            and not _agent_state.reading_is_authoritative(title, "idle")
        ):
            evidence = ""
        dwell = _TURN_END_DWELLS.get(evidence, srv._TURN_END_DWELL_S)
        idle_for = now - float(snap.get("activity_at") or now)
        if idle_for < dwell:
            if evidence == "marker":
                _early_finish(srv, title, float(worked))
            return
        # The same dwell against the EVIDENCE's own clock. The two can disagree:
        # ``activity_at`` moves only when a settled reading reaches this
        # function, while ``worked_at`` is stamped by every ``_agent_activity``
        # call — including the deliberately UNCACHED ones the prompt-queue drain
        # and the autopilot driver make on their own 5s cadences, which never
        # feed a snapshot. So a session that has been idle for ten minutes and
        # then picks up a queued prompt can have fresh work evidence while the
        # tickers are still serving "idle" out of the 2.5s probe memo, and the
        # announcement would land at the moment the agent STARTED a turn. Asking
        # both clocks closes the whole class — memo skew, snapshot lag, and the
        # two uncached probes — with one comparison. (Epoch here, monotonic
        # above; each is compared only against its own kind.)
        if time.time() - float(worked) < dwell:
            if evidence == "marker":
                _early_finish(srv, title, float(worked))
            return
        if not _nothing_pending(srv, title):
            return
        # Claiming the evidence is what grants permission to speak: two
        # unsynchronised tickers can reach this line in the same instant, and
        # only one of them can win the clear.
        claimed = _agent_state.claim_work(title)
        # Spend the reply evidence with the claim (or instead of it): one
        # announcement per turn, whichever layer saw the work.
        reply_claimed = _REPLY_WORK.pop(title, None)
        if claimed is None and reply_claimed is None:
            return
        data = {"idle_for": round(idle_for, 1)}
        data.update(_spoken_payload(title, "turn"))
        # The early card (if any) is confirmed now; the next cycle may go
        # early again.
        _EARLY_FINISH.pop(title, None)
        _EARLY_HELD.discard(title)
        _events.BUS.emit("session.turn_ended", session=title, data=data)
    except Exception:  # noqa: BLE001 — a notification never breaks the tick
        pass


def _seed_event_snapshot(title: str) -> None:
    """Seed the diff snapshot with a freshly created session's initial state
    (it registers as Loading before Start runs in the background), so the FIRST
    real transition (loading->running, offline->working, …) emits instead of
    being swallowed by first-sighting seeding above (F6)."""
    with _EVENT_SNAPSHOT_LOCK:
        _server()._EVENT_SNAPSHOT.setdefault(
            title,
            {"status": "loading", "activity": "offline", "stage": "provisioning"},
        )


# ---- the reply, the moment it lands --------------------------------------- #
# The Stop hook files ``<marker dir>/<session>.reply.json`` the instant a turn
# ends (tmp + os.replace), but nothing told the server: the reply — and the
# ``Say:`` line riding its idle announcement — reached clients on the next 4s
# instances tick, 0-4s late on every spoken reply. ``ReplyWatch`` notices the
# file landing for the price of one ``stat`` of the marker directory per poll
# (an os.replace into it moves the directory's mtime), and server.py's
# ``_reply_watch_loop`` republishes that one session (``_republish_reply``)
# through ``_emit_state_changes`` — so the settle and boot-quiet windows above
# hold exactly as they do for the tick. Debounced per session: a reply that
# changes again within ``quiet_s`` (a chained turn's second Stop, a rewrite)
# publishes once, after the burst; ``max_wait_s`` caps how long a reply that
# keeps changing can be held. A full rescan every ``rescan_s`` covers a mount
# whose directory mtime is too coarse to see two writes in one tick.
REPLY_SUFFIX = ".reply.json"


class ReplyWatch:
    """Which sessions' reply files landed since the last poll (by safe
    session name, see ``activity_markers.safe_session_name``). The first
    successful scan only baselines: a reply already on disk is old news.
    Not thread-safe — one poller owns it. Never raises."""

    YOUNG_NS = 50_000_000  # > any kernel tick; see _changed

    def __init__(
        self,
        directory: Callable[[], object],
        quiet_s: float = 0.03,
        max_wait_s: float = 0.5,
        rescan_s: float = 1.0,
    ) -> None:
        self._directory = directory
        self.quiet_s = quiet_s
        self.max_wait_s = max_wait_s
        self.rescan_s = rescan_s
        self._dir_key: Optional[tuple] = None
        self._files: Optional[Dict[str, tuple]] = None  # None = not baselined
        self._scanned_at = 0.0
        # name -> (first change seen, last change seen), monotonic
        self._pending: Dict[str, tuple] = {}

    def _scan(self) -> Optional[Dict[str, tuple]]:
        out: Dict[str, tuple] = {}
        try:
            with os.scandir(str(self._directory())) as it:
                for entry in it:
                    name = entry.name
                    if not name.endswith(REPLY_SUFFIX):
                        continue
                    try:
                        st = entry.stat()
                    except OSError:
                        continue
                    out[name[: -len(REPLY_SUFFIX)]] = (
                        st.st_mtime_ns,
                        st.st_size,
                        st.st_ino,
                    )
        except OSError:
            return None
        return out

    def _changed(self, now: float) -> List[str]:
        try:
            st = os.stat(str(self._directory()))
            dir_key: Optional[tuple] = (st.st_ino, st.st_mtime_ns)
        except OSError:
            dir_key = None
        if dir_key is None:
            return []
        if dir_key == self._dir_key and now - self._scanned_at < self.rescan_s:
            return []
        files = self._scan()
        if files is None:
            return []
        # The kernel stamps directory mtimes from a coarse clock (a jiffy,
        # 1-10ms): a reply replaced in during the same tick as the change
        # this scan answered (the hook's own tmp file) leaves the mtime
        # unmoved. A mtime that young is not trusted — scan again next poll.
        young = time.time_ns() - st.st_mtime_ns < self.YOUNG_NS
        self._dir_key = None if young else dir_key
        self._scanned_at = now
        prev, self._files = self._files, files
        if prev is None:
            return []  # baseline
        return [n for n, key in files.items() if prev.get(n) != key]

    def poll(self, now: Optional[float] = None) -> List[str]:
        """One pass: the names whose reply landed and then stayed put for
        ``quiet_s`` (or was held ``max_wait_s``) — each once per burst."""
        try:
            now = time.monotonic() if now is None else now
            for name in self._changed(now):
                first = self._pending.get(name, (now, now))[0]
                self._pending[name] = (first, now)
            due = [
                n
                for n, (first, last) in self._pending.items()
                if now - last >= self.quiet_s or now - first >= self.max_wait_s
            ]
            for n in due:
                del self._pending[n]
            return due
        except Exception:  # noqa: BLE001 — a watcher never breaks its loop
            return []


# ---- dialog watch: a dialog reaches the row well before the 4s tick -------- #
class DialogRow:
    """What :class:`DialogWatch` needs of one published row."""

    __slots__ = ("title", "name", "activity", "program", "parses")

    def __init__(
        self, title: str, name: str, activity: str, program: str, parses: bool
    ) -> None:
        self.title = title
        self.name = name  # the tmux session name
        self.activity = activity  # the PUBLISHED reading
        self.program = program
        self.parses = parses  # the provider has a dialog parser


class _DialogState:
    __slots__ = (
        "hash",
        "fp",
        "fp_since",
        "published_fp",
        "published_at",
        "confirmed_fp",
        "had_dialog",
        "due",
        "urgent_until",
        "marker_key",
        "captured_at",
    )

    def __init__(self) -> None:
        self.hash: Optional[str] = None
        self.fp: Optional[str] = None
        self.fp_since = 0.0
        self.published_fp: Optional[str] = None
        self.published_at = 0.0
        self.confirmed_fp: Optional[str] = None
        self.had_dialog = False
        self.due = 0.0
        self.urgent_until = 0.0
        self.marker_key: object = _UNSEEN
        self.captured_at = 0.0  # wall clock of the last capture of its pane


_UNSEEN = object()


class DialogWatch:
    """Which sessions just raised (or left) a permission/choice dialog, read
    a few times a second instead of on the 4 s instances tick.

    Two triggers, both cheap and both limited to rows the tick last
    published as ``working`` (or ``clarify``, for the dialog leaving):

    * **hook marker** — Claude's ``PermissionRequest``/``Notification`` and
      Codex's ``PermissionRequest`` hooks write ``clarify`` into the
      session's activity marker. One ``stat`` per working session per poll;
      the file is read only when its key moved. A clarify there makes the
      session *urgent*: captured every poll for ``urgent_window_s`` (the
      hook can fire a frame before the dialog is drawn), then, if no dialog
      ever parsed (a prompt the parser does not know), handed over once
      without a screen — the full probe reads the marker.
    * **screen** — every working session whose CLI has a dialog parser is
      captured every ``screen_s`` (clarify rows every ``clarify_s``), all of
      a poll's captures in ONE tmux call (``capture``), at most
      ``max_captures`` sessions a poll, the longest-waiting first. A capture
      whose text hashes the same as the last one is not parsed again.

    ``poll`` returns ``(title, screen, stable)`` for each session to
    republish: ``screen`` is the capture to classify (None: probe in full),
    ``stable`` that the same dialog held still across two captures at least
    ``confirm_s`` apart — the confirmed sighting that may skip the announce
    path's settle. A dialog is handed over once when first seen on a
    working row, once more when confirmed, and its leaving once on a
    clarify row that showed it. A row that reads ``working`` again while the
    dialog it was handed is still up is handed it again, at most once per
    ``clarify_s``.

    Load: ``load()`` is the 1-minute load average per CPU; past ``load_soft``
    the screen intervals stretch linearly up to ``max_backoff`` × at
    ``load_hard`` (markers keep their pace — a stat costs nothing). Not
    thread-safe (one poller owns it); never raises.
    """

    def __init__(
        self,
        capture: Callable[[List[str]], Dict[str, Optional[str]]],
        fingerprint: Callable[[str, str], Optional[str]],
        marker_key: Optional[Callable[[str], object]] = None,
        marker_state: Optional[Callable[[str], Optional[str]]] = None,
        load: Optional[Callable[[], float]] = None,
        still: Optional[Callable[[object, float], bool]] = None,
        *,
        screen_s: float = 0.3,
        clarify_s: float = 1.0,
        urgent_s: float = 0.1,
        confirm_s: float = 0.15,
        urgent_window_s: float = 1.0,
        max_captures: int = 8,
        load_soft: float = 0.75,
        load_hard: float = 2.0,
        max_backoff: float = 6.0,
    ) -> None:
        self._capture = capture
        self._fingerprint = fingerprint
        self._marker_key = marker_key
        self._marker_state = marker_state
        self._load = load
        self._still = still
        self.screen_s = screen_s
        self.clarify_s = clarify_s
        self.urgent_s = urgent_s
        self.confirm_s = confirm_s
        self.urgent_window_s = urgent_window_s
        self.max_captures = max_captures
        self.load_soft = load_soft
        self.load_hard = load_hard
        self.max_backoff = max_backoff
        self._state: Dict[str, _DialogState] = {}
        # Counters (tests, the CPU report): what the watch actually spent.
        self.captures = 0
        self.capture_calls = 0
        self.parses = 0
        self.skipped_still = 0

    def backoff(self) -> float:
        """The screen-interval multiplier for the current load (≥ 1)."""
        try:
            load = float(self._load()) if self._load else 0.0
        except Exception:  # noqa: BLE001
            return 1.0
        if load <= self.load_soft:
            return 1.0
        if load >= self.load_hard:
            return self.max_backoff
        span = (load - self.load_soft) / (self.load_hard - self.load_soft)
        return 1.0 + span * (self.max_backoff - 1.0)

    def _markers(self, rows, now: float) -> None:
        if self._marker_key is None:
            return
        for r in rows:
            if r.activity != "working":
                continue
            st = self._state[r.title]
            try:
                key = self._marker_key(r.name)
            except Exception:  # noqa: BLE001
                key = None
            if st.marker_key is _UNSEEN:
                st.marker_key = key  # baseline: a clarify already there is old
                continue
            if key == st.marker_key:
                continue
            st.marker_key = key
            try:
                state = self._marker_state(r.name) if self._marker_state else None
            except Exception:  # noqa: BLE001
                state = None
            if state == "clarify":
                st.urgent_until = now + self.urgent_window_s
                st.due = now

    def poll(self, rows, now: Optional[float] = None) -> List[tuple]:
        try:
            return self._poll(list(rows), time.monotonic() if now is None else now)
        except Exception:  # noqa: BLE001 — a watcher never breaks its loop
            return []

    def _poll(self, rows, now: float) -> List[tuple]:
        rows = [r for r in rows if r.activity in ("working", "clarify")]
        live = {r.title for r in rows}
        for t in [t for t in self._state if t not in live]:
            del self._state[t]  # idle, offline or gone: forgotten, not polled
        for r in rows:
            self._state.setdefault(r.title, _DialogState())
        self._markers(rows, now)
        out: List[tuple] = []
        due = [
            r
            for r in rows
            if self._state[r.title].due <= now
            and (r.parses or self._state[r.title].urgent_until)
        ]
        # A hook's clarify first: it is the one waiting on a redraw now.
        due.sort(
            key=lambda r: (
                not self._state[r.title].urgent_until,
                self._state[r.title].due,
            )
        )
        due = due[: max(1, int(self.max_captures))]
        if not due:
            return out
        mult = self.backoff()
        # One tmux call reads every pane of a poll, so a session whose turn
        # comes within half an interval rides along with this one. Left to
        # their own timers, two sessions drift apart (one was urgent for a
        # second, one started later) and each then costs a call of its own:
        # twice the processes for the same reads.
        room = max(1, int(self.max_captures)) - len(due)
        if room > 0:
            taken = {r.title for r in due}
            soon = [
                r
                for r in rows
                if r.title not in taken
                and r.parses
                and not self._state[r.title].urgent_until
                and self._state[r.title].due
                <= now
                + 0.5
                * mult
                * (self.screen_s if r.activity == "working" else self.clarify_s)
            ]
            soon.sort(key=lambda r: self._state[r.title].due)
            due += soon[:room]
        # A prompt that is up, confirmed, and waiting on the person: its pane
        # is asked about again only once it has printed something. ``still``
        # answers that from the tick's shared pane listing (no tmux call of
        # its own); with no listing to go by it says False and the pane is
        # captured as before. Only this case: a working pane is always read.
        quiet = [r for r in due if self._waits_still(r, self._state[r.title])]
        if quiet:
            self.skipped_still += len(quiet)
            for r in quiet:
                self._state[r.title].due = now + self.clarify_s * mult
            due = [r for r in due if r not in quiet]
            if not due:
                return out
        names = [r.name for r in due if r.parses]
        screens = (self._capture(names) or {}) if names else {}
        self.capture_calls += 1 if names else 0
        wall = time.time()
        for r in due:
            st = self._state[r.title]
            screen = screens.get(r.name) if r.parses else None
            if screen is not None:
                self.captures += 1
                st.captured_at = wall
                self._classify(r, st, screen, now, out)
            if st.urgent_until and (now >= st.urgent_until or not r.parses):
                # The hook said clarify and no parser saw a dialog in time (or
                # there is no parser): the full probe, which reads the
                # marker, decides.
                st.urgent_until = 0.0
                if r.activity == "working" and st.fp is None:
                    out.append((r.title, screen, False))
            if st.urgent_until > now or (st.fp and st.confirmed_fp != st.fp):
                st.due = now + self.urgent_s
            else:
                base = self.screen_s if r.activity == "working" else self.clarify_s
                st.due = now + base * mult
        return out

    def _waits_still(self, r, st: _DialogState) -> bool:
        """Whether ``r`` is a clarify row showing the prompt already seen and
        confirmed, whose pane has printed nothing since it was last read."""
        if self._still is None or r.activity != "clarify" or not r.parses:
            return False
        if st.urgent_until or not st.fp or st.confirmed_fp != st.fp:
            return False
        if not st.captured_at:
            return False
        try:
            return bool(self._still(r, st.captured_at))
        except Exception:  # noqa: BLE001 — no answer: read the pane
            return False

    def _classify(self, r, st: _DialogState, screen: str, now: float, out) -> None:
        import hashlib

        h = hashlib.sha1(screen.encode("utf-8", "replace")).hexdigest()
        if h != st.hash:
            st.hash = h
            self.parses += 1
            fp = self._fingerprint(r.program, screen)
            if fp != st.fp:
                st.fp, st.fp_since = fp, now
        if st.fp is None:
            st.published_fp = st.confirmed_fp = None
            if r.activity == "clarify" and st.had_dialog:
                st.had_dialog = False
                out.append((r.title, screen, False))  # the dialog left
            return
        st.had_dialog = True
        st.urgent_until = 0.0  # the hook's dialog is on screen: found
        if r.activity == "working" and (
            st.published_fp != st.fp or now - st.published_at >= self.clarify_s
        ):
            # New, or handed over and the row reads working again (a tick
            # that disagreed): again, at most once per ``clarify_s``.
            st.published_fp, st.published_at = st.fp, now
            out.append((r.title, screen, False))
        elif st.confirmed_fp != st.fp and now - st.fp_since >= self.confirm_s:
            st.confirmed_fp = st.published_fp = st.fp
            out.append((r.title, screen, True))
