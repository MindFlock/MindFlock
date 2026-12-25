"""Switch account at a usage limit and continue the conversation (SPEC §13.2).

A person with several accounts of one agent keeps them in a pool
(``auth_profiles.pool``). When a session's account hits its account-wide
limit, the session continues on the next account with the same
conversation, by the pool's ``on_limit``:

* ``switch``: the chooser (``profile_home.limit_swap_target``) names the next
  account; the session's agent is relaunched on it through the account
  chip's own path (``POST /api/instances/{title}/profile`` with
  ``keep_thread``), the conversation resumes there, and one continue line is
  typed: "⟳ Continued on Work (Personal hit its limit) …". The spent account
  is marked cooling (``profile_home.mark_cooling``) and
  :data:`EVENT` is emitted (one terminal flash line and one bell entry per
  batch in the app; no toast).
* ``ask``: ONE yes/no card (the decisions contract, :func:`cards`) for the
  sessions that hit that account's limit together; Yes switches them as
  above, No leaves them waiting for the reset.
* ``wait``: nothing moves; the session says when the account resets.

The conversation. Where both accounts read one history folder (the pool
shares history and both are linked) the next account reads the same
transcript. Otherwise (sharing off or pending, an account whose merge still
waits for a session, a folder that could not be linked) the one transcript is
copied first (``profile_home.carry_transcript``, which tells the two apart
and copies only when the folders differ). A transcript
that cannot be carried is never resumed half there: the session starts a new
conversation on the next account from a summary of the old one
(``session_handoff.for_session``) and the line says so. Codex never resumes
across accounts (spike T-008 B0b: its encrypted reasoning is bound to the
organization, and the owner experiment E3 that would prove a stripped copy
has not run): a Codex session always switches by starting a NEW
conversation on the next account from a summary (the provider's
capability ``profile_home.HomeSpec.switch_continues``, ``summary``, and its
``switch_note``), never ``resume --last`` (the folder's
newest rollout: with history shared, the other account's raw conversation;
``thread_markers.starts_fresh`` keeps the relaunch off it). Without a
summary, or in a prepared workspace (its launcher resumes ``--last`` by
itself), it waits and says so. A Claude continue whose first turn fails
(the vendor may refuse a conversation from another organization: a
``StopFailure`` other than a limit or a login) falls back to the summary on
the same account, once, but only on evidence that the vendor refused it
(the provider's ``turn_failure`` says ``cause: refused``: words about the
organization or the conversation, never a bare 403); any other failed first
turn types the continue line once more, and a passing fault (overloaded, the
network) never costs the conversation. That watch covers only the FIRST turn
after the continue line: it ends when that turn ends without a failure, when
another prompt goes in, or as soon as a person types, and a fallback that
relaunches waits for the same gates a switch does (nobody typing, no turn in
progress, new turns not paused, no dialog on screen).

Acts ONLY when every one of these holds (:func:`_consider`):

* ``profile_home.LIMIT_SWAP_WIRED`` is on;
* the agent has a pool of two or more accounts here (one account, or no
  pool: nothing happens at all, not even a cooling mark);
* the session is local, started, not paused, asleep, moving or a shared-
  folder session, and it sits on MindFlock's own limit hold
  (``queue_driver._LIMIT_STATE``) with activity ``limit`` — never under a
  turn in progress (the reading is taken fresh right before acting);
* MindFlock drives it (:func:`_driven`): it has something of its own to run
  for the session (a queued prompt, a running route, autopilot, a turn
  waiting out a pause). A session a person drives by hand never switches by
  itself, whatever ``on_limit`` says: it waits with the reset sentence and is
  offered the switch on the Ask-me card;
* its account is not one a PERSON pinned it to (:func:`_pinned_by_person`,
  :data:`PERSON_PIN_ASKS`): a pin MindFlock saved itself (this switch, or the
  pool's pick when the session started, :func:`note_pool_pin`) may move on;
  any other pin, an unknown one included, waits and gets the Ask-me card;
* the limit is the whole account's: when the newest notice on the screen
  names one model, the model downshift goes first (core.model_downshift,
  SPEC §13.2) and nothing switches;
* nobody typed into its terminal within the human hold
  (``queue_driver._human_at_keys``);
* it is a FRESH limit: the session has done a turn since its last switch
  (a stale limit marker after a relaunch is not a second limit);
* at most :data:`PACE_N` switches start per :data:`PACE_S` seconds;
* new turns are not paused (core.turn_pause: memory or CPU). Only NEW
  switches and Yes answers wait for a pause: a switch already under way goes
  on through it, its continue line (a new turn) waiting for the release with
  the paused time not counted toward :data:`TYPE_GIVE_UP_S`.

Never signs in, signs out, renews or copies a login: the chooser only
names accounts that are already signed in, and switching relaunches the
agent on one of them. When it names none, the session waits and says the
chooser's sentence.

Every step is journalled in ``limit_switch.json`` (per session: ``stage``
``decided`` → ``relaunched`` → ``typing`` → ``done``), so a restart finishes
a switch it was in the middle of and never starts the same one again. A
relaunch counts only when the agent's tmux session carries a launch record
naming the new account (:func:`_launched_on`; a stored pin proves nothing);
one that keeps failing is given up after :data:`RELAUNCH_TRIES` tries (the
session waits for its limit like any other). Two servers on one config
directory never both switch: :func:`tick` runs only in the one holding the
:data:`LEASE` (``sleep.hold_lease``, as the model downshift does); the other
does nothing and never writes the journal from its pass. The journal is
re-read whenever another process replaced it. The continue line is never
dropped: one that can't be typed within :data:`TYPE_GIVE_UP_S` goes first in
the session's prompt queue, summary and all.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from backend import log

__all__ = [
    "EVENT",
    "CARD_KIND",
    "tick",
    "in_flight",
    "waiting_line",
    "cards",
    "answer",
    "last_switch",
    "rename_session",
]

#: The event one switch emits (data: from, from_label, to, to_label, line,
#: how, reason, batch, reset_at).
EVENT = "session.account_switched"
#: The decision card's kind (Ask me).
CARD_KIND = "account_switch"
#: Pacing (SPEC §13.2): at most this many switches start in PACE_S seconds,
#: across the whole fleet.
PACE_N = 2
PACE_S = 10.0
#: Sessions switched off one account within this long share one batch (one
#: bell entry).
BATCH_S = 120.0
#: A relaunched agent that never shows a prompt the line can go into (it
#: reads busy, a CLI dialog stays up): after this long the switch stops
#: typing it itself and parks the line first in the session's prompt queue,
#: whose drain types it once the agent is ready (:func:`_park_line`). Time
#: the line waits while new turns are paused (core.turn_pause, memory or
#: CPU) does not count.
TYPE_GIVE_UP_S = 600.0
#: What the switch's continue line asks core.turn_pause to hold.
PAUSE_WHAT = "switch"
#: How long after the continue line a failed first turn counts as the
#: continue being refused (then the summary takes its place, once).
REFUSE_WATCH_S = 600.0
#: A switch the profile route could not finish is retried after this long.
RETRY_S = 30.0
#: Relaunch tries (the first included) before a switch stuck at ``decided``
#: is given up: the session then waits for its limit like any other.
RELAUNCH_TRIES = 4

#: The words the terminal line and the continue line open with.
LINE = "⟳ Continued on %s (%s hit its limit)"
#: The fixed reason a summary takes the place of the conversation.
SUMMARY_REASON = (
    "This agent can't continue a conversation on another account; it starts "
    "fresh with a summary."
)

#: The singleton lease (``sleep.hold_lease``): one server per config
#: directory switches. Renewed every pass; the queue drain passes every few
#: seconds, so a server that stops is replaced within this long (at once
#: when its process is gone).
LEASE = "limit-switch"
LEASE_TTL_S = 60.0
#: A session a person pinned to an account never switches by itself: it waits
#: and gets the Ask-me card (the owner's default until he answers; review of
#: #584). False lets such a pin switch like any other.
PERSON_PIN_ASKS = True

_LOCK = threading.RLock()
_DOC: Dict[str, dict] = {}
_LOADED = [False]
#: The journal file as this process last read or wrote it (inode, mtime,
#: size): another stamp means another process replaced it, so it is re-read.
_SEEN: List[Optional[Tuple[int, int, int]]] = [None]
#: Start times of recent switches (pacing).
_PACE: List[float] = []
#: (agent, from) -> (batch id, opened at): sessions switched together.
_BATCH: Dict[Tuple[str, str], Tuple[str, float]] = {}
#: title -> the sentence a waiting session shows (row ``queue.waiting``).
_WAITS: Dict[str, str] = {}


def _server():
    from backend.web import server

    return server


def _qd():
    from backend.web.core import queue_driver

    return queue_driver


def _info(fmt: str, *args) -> None:
    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        try:
            logger.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# the journal (limit_switch.json)
# --------------------------------------------------------------------------- #
def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "limit_switch.json"
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / "limit_switch.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _stamp(path: Optional[Path]) -> Optional[Tuple[int, int, int]]:
    if path is None:
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_mtime_ns, st.st_size)


def _load() -> dict:
    """``{"switches": {title: record}, "batches": {id: batch}, "pins":
    {title: profile id}}``: loaded once, and again whenever another process
    (a second server on this config directory: its answer route, a rename)
    replaced the file since this one last read or wrote it."""
    with _LOCK:
        path = _store_path()
        if _LOADED[0]:
            stamp = _stamp(path)
            if stamp is not None and stamp != _SEEN[0]:
                _LOADED[0] = False
        if not _LOADED[0]:
            _LOADED[0] = True
            data: dict = {}
            _SEEN[0] = _stamp(path)  # before the read: a later change re-reads
            if path is not None:
                try:
                    data = json.loads(path.read_text("utf-8"))
                except Exception:  # noqa: BLE001 — missing or unreadable
                    data = {}
            if not isinstance(data, dict):
                data = {}
            for key in ("switches", "batches", "pins"):
                val = data.get(key)
                _DOC[key] = dict(val) if isinstance(val, dict) else {}
        return _DOC


def _save() -> None:
    path = _store_path()
    if path is None:
        return
    with _LOCK:
        body = json.dumps(
            {
                "switches": _DOC.get("switches", {}),
                "batches": _DOC.get("batches", {}),
                "pins": _DOC.get("pins", {}),
            },
            indent=1,
            sort_keys=True,
        )
        try:
            from backend.fsutil import atomic_write_text

            atomic_write_text(path, body)
            _SEEN[0] = _stamp(path)
        except Exception:  # noqa: BLE001 — memory still holds it
            pass


def _switches() -> dict:
    return _load()["switches"]


def _batches() -> dict:
    return _load()["batches"]


def _pins() -> dict:
    return _load()["pins"]


def _reset_for_tests() -> None:
    with _LOCK:
        _DOC.clear()
        _LOADED[0] = False
        _SEEN[0] = None
        _PACE.clear()
        _BATCH.clear()
        _WAITS.clear()


def rename_session(old: str, new: str) -> None:
    """A renamed session keeps its switch record and its place in a batch."""
    with _LOCK:
        changed = False
        sw = _switches()
        if old in sw:
            sw[new] = sw.pop(old)
            changed = True
        for b in _batches().values():
            titles = b.get("titles") or {}
            if old in titles:
                titles[new] = titles.pop(old)
                changed = True
        if old in _pins():
            _pins()[new] = _pins().pop(old)
            changed = True
        if old in _WAITS:
            _WAITS[new] = _WAITS.pop(old)
        if changed:
            _save()


# --------------------------------------------------------------------------- #
# what other parts read
# --------------------------------------------------------------------------- #
def in_flight(title: str) -> bool:
    """A switch of ``title`` is under way (relaunched, its continue line not
    typed yet): the queue drain, the limit watch and the mail lane leave the
    session alone meanwhile. A dict read; never raises."""
    try:
        rec = _switches().get(title)
    except Exception:  # noqa: BLE001
        return False
    return bool(rec) and rec.get("stage") in ("decided", "relaunched", "typing")


def waiting_line(title: str) -> str:
    """The sentence a session that waits at its limit shows ("" = none)."""
    return _WAITS.get(title, "")


def last_switch(title: str) -> Optional[dict]:
    """The newest switch of ``title`` (a copy), or None."""
    rec = _switches().get(title)
    return dict(rec) if isinstance(rec, dict) else None


# --------------------------------------------------------------------------- #
# words
# --------------------------------------------------------------------------- #
def _clock(ts: Optional[float], now: float) -> str:
    """ "3:40 pm" today, "Nov 30 at 3:40 pm" on another day, "" unknown."""
    if not ts:
        return ""
    try:
        d = _dt.datetime.fromtimestamp(float(ts))
        n = _dt.datetime.fromtimestamp(float(now))
    except (OverflowError, OSError, ValueError):
        return ""
    hm = "%s:%s %s" % (
        d.strftime("%I").lstrip("0") or "12",
        d.strftime("%M"),
        d.strftime("%p").lower(),
    )
    if d.date() == n.date():
        return hm
    return "%s %d at %s" % (d.strftime("%b"), d.day, hm)


def _names(items: List[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return "%s and %s" % (", ".join(items[:-1]), items[-1])


def wait_sentence(from_label: str, reset_at: Optional[float], now: float) -> str:
    """ "Waits for Personal's limit to reset at 3:40 pm." """
    at = _clock(reset_at, now)
    return "Waits for %s's limit to reset%s." % (
        from_label,
        (" at " + at) if at else "",
    )


def _no_target_sentence(target: dict, now: float) -> str:
    reason = str(target.get("reason") or "").strip()
    at = _clock(target.get("resets_at"), now)
    if at:
        reason = (
            reason + " " if reason else ""
        ) + "It carries on by itself at %s." % at
    return reason


def terminal_line(to_label: str, from_label: str) -> str:
    return LINE % (to_label, from_label)


def continue_text(rec: dict) -> str:
    """The line typed into the agent after the switch: the terminal line,
    then the fixed continuation (core.send_outcome: attributed to MindFlock,
    safe to send twice). The summary path carries the summary in it."""
    from backend.web.core import send_outcome as _so

    line = terminal_line(rec.get("to_label") or "", rec.get("from_label") or "")
    if rec.get("how") == "summary":
        return (
            "%s %s. %s The summary of the earlier conversation follows.\n\n%s\n\n"
            "Check whether the most recent action in it completed; if it did, do "
            "not repeat it. Then carry on with the task."
            % (
                _so.CONTINUE_LEAD,
                line,
                rec.get("reason") or SUMMARY_REASON,
                str(rec.get("summary") or "").strip(),
            )
        )
    return (
        "%s %s. This session now runs on another account of the same agent; "
        "the conversation is the same. Check whether your most recent action "
        "completed before the limit stopped you; if it did, do not repeat it. "
        "Then carry on with the task." % (_so.CONTINUE_LEAD, line)
    )


# --------------------------------------------------------------------------- #
# session facts
# --------------------------------------------------------------------------- #
def _snapshot_activity(srv, title: str) -> Optional[str]:
    """The activity the state tick last saw, or None when it has no row."""
    try:
        with srv._EVENT_SNAPSHOT_LOCK:
            snap = srv._EVENT_SNAPSHOT.get(title)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(snap, dict):
        return None
    return str(snap.get("activity") or "")


def _limited_titles(srv) -> List[str]:
    try:
        with srv._EVENT_SNAPSHOT_LOCK:
            return [
                t
                for t, snap in srv._EVENT_SNAPSHOT.items()
                if isinstance(snap, dict) and snap.get("activity") == "limit"
            ]
    except Exception:  # noqa: BLE001
        return []


def _tmux_name(title: str) -> str:
    from backend.session import tmux

    return tmux.to_mindflock_tmux_name(title)


def _agent_of(inst) -> str:
    try:
        from backend import providers

        return providers.resolve(getattr(inst, "Program", "") or "").name.lower()
    except Exception:  # noqa: BLE001
        return ""


def _launch_account(inst, title: str) -> Optional[str]:
    """The account the live agent was LAUNCHED on (``default`` = the CLI's own
    login): the launch record on its tmux session, else its stored pin; None
    when neither can be read."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    launched = ph._launch_profile(_tmux_name(title))
    if launched is None:
        try:
            launched = ap.effective_profile_id(getattr(inst, "ProfileId", "") or "")
        except Exception:  # noqa: BLE001
            return None
    return launched or ap.AMBIENT_ID


def _launched_on(title: str) -> Optional[str]:
    """The account the live agent was launched on, from the launch record on
    its tmux session ONLY (``default`` = the CLI's own login); None when there
    is no record (no tmux session to carry one, or tmux did not answer). What
    a relaunch is judged by: the stored pin names the new account before the
    agent is up (the profile route saves it first), so it proves nothing."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    launched = ph._launch_profile(_tmux_name(title))
    if launched is None:
        return None
    return launched or ap.AMBIENT_ID


def note_pool_pin(title: str, profile_id: str) -> None:
    """The agent's pool picked ``profile_id`` for ``title`` when it started
    (core.session_create.pool_account): a pin MindFlock saved, not a
    person's, so it may switch at a limit. Never raises."""
    if not title or not profile_id:
        return
    try:
        with _LOCK:
            _pins()[title] = str(profile_id)
        _save()
    except Exception:  # noqa: BLE001 — unrecorded reads as a person's pin
        pass


def _pinned_by_person(inst, title: str) -> bool:
    """Whether a PERSON pinned ``title`` to its account: it has a pin of its
    own (not "follow the app's default account"), and MindFlock did not save
    it, neither by a switch (the journal's ``to``, unless that switch was one
    a person said Yes to for a person's pin) nor as the pool's pick at the
    start (:func:`note_pool_pin`). An unknown pin counts as a person's."""
    raw = str(getattr(inst, "ProfileId", "") or "").strip()
    if not raw:
        return False
    rec = _switches().get(title)
    saved = str(rec.get("to") or "") if isinstance(rec, dict) else ""
    if saved and raw in (saved, _pin_value(saved)):
        return bool(rec.get("person_pin"))
    return _pins().get(title) != raw


def _screen(title: str) -> str:
    """The session's screen now ("" when it can't be read)."""
    from backend.web.core import model_downshift as _md

    return _md._capture(_tmux_name(title))


def _names_a_model(inst, title: str, now: float) -> bool:
    """The newest notice on the screen is a limit on ONE model (the
    provider's ``model_limit``): the model downshift's, not the account's."""
    try:
        from backend import providers

        prov = providers.resolve(getattr(inst, "Program", "") or "")
        if not prov.model_ladder():
            return False
        return bool(prov.model_limit(_screen(title), now))
    except Exception:  # noqa: BLE001 — unsure: the account's limit
        return False


def _continues(agent: str) -> Tuple[str, str]:
    """The provider's capability (``profile_home.HomeSpec``): how a session
    continues on another account (``resume`` | ``summary`` | "") and, for
    ``summary``, the line that says why."""
    from backend.providers import profile_home as ph

    spec = ph.spec_for(agent)
    if spec is None:
        return "", ""
    return str(spec.switch_continues or ""), str(spec.switch_note or "")


def _typed_by_person(srv, title: str) -> float:
    """When a person last typed into the session (0: unknown)."""
    try:
        return float(
            (getattr(srv, "_HUMAN_INPUT_AT", None) or {}).get(title, 0.0) or 0.0
        )
    except Exception:  # noqa: BLE001
        return 0.0


def _pin_value(profile_id: str) -> str:
    """What the profile route takes for an account: the id, ``default`` for
    the CLI's own login (explicitly, not "inherit the app default")."""
    return profile_id or "default"


def _driven(title: str) -> bool:
    """MindFlock has something of its own to run for this session: a queued
    prompt (queue on, not held by a worker order), a route on it that is
    running, autopilot on (a running record), or a turn it already holds for
    the session while new turns are paused (core.turn_pause). The usage-reset
    nudge (``general.resume_on_usage_reset``) does not count: it is on for
    every session by default, so it would count a session a person drives by
    hand. Never raises (False when unsure)."""
    from backend.web.core import prompt_queue as _pq

    try:
        st = _pq.get_state(title)
        if st["enabled"] and st["items"] and not st.get("held"):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import flights as _flights

        f = _flights.for_session(title)
        if f and f.get("state") == "running":
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import autopilot as _autopilot

        run = _autopilot.get(title)
        if run and (run.get("state") or "") == "running":
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import turn_pause as _turn_pause

        if (_turn_pause.waiting(title) or {}).get("what"):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _local_and_free(srv, inst, title: str) -> bool:
    """Started, not paused, not asleep, not moving, not a shared-folder
    session."""
    from backend import session
    from backend.web.core import input_hold as _input_hold
    from backend.web.core import sleep as _sleep

    try:
        if not inst.Started() or inst.Status == session.Paused:
            return False
    except Exception:  # noqa: BLE001
        return False
    if getattr(inst, "PeerShare", "") or "":
        return False
    try:
        if _sleep.is_sleeping(title) or _input_hold.reason(title):
            return False
    except Exception:  # noqa: BLE001
        return False
    return True


def _pace_ok(now: float) -> bool:
    with _LOCK:
        _PACE[:] = [t for t in _PACE if now - t < PACE_S]
        return len(_PACE) < PACE_N


def _batch_id(agent: str, from_id: str, now: float) -> str:
    with _LOCK:
        cur = _BATCH.get((agent, from_id))
        if cur and now - cur[1] < BATCH_S:
            return cur[0]
        bid = uuid.uuid4().hex[:12]
        _BATCH[(agent, from_id)] = (bid, now)
        return bid


def _set_wait(title: str, sentence: str) -> None:
    """Show ``sentence`` as why the session waits (announced once per change)."""
    if _WAITS.get(title, "") == sentence:
        return
    if sentence:
        _WAITS[title] = sentence
    else:
        _WAITS.pop(title, None)
    _qd()._announce_waiting(title, sentence)


def _cool(agent: str, from_id: str, reset_at: Optional[float], now: float) -> None:
    """Mark the spent account cooling, once per limit (no rewrite per pass)."""
    from backend.providers import profile_home as ph

    try:
        if ph.cooling_until(agent, from_id, now) is None:
            ph.mark_cooling(agent, from_id, reset_at, now)
    except Exception:  # noqa: BLE001 — bookkeeping never stops a switch
        pass


def _known_reset(title: str) -> Optional[float]:
    """When the limit resets, if the limit hold read a real time for it (not
    its 10-minute fallback)."""
    qd = _qd()
    val = qd._LIMIT_RESET.get(title)
    if not val or qd._LIMIT_STATE.get(title) != val:
        return None
    return float(val)


# --------------------------------------------------------------------------- #
# the pass
# --------------------------------------------------------------------------- #
def _paused_now() -> bool:
    try:
        from backend.web.core import turn_pause as _turn_pause

        return bool(_turn_pause.engaged())
    except Exception:  # noqa: BLE001 — unsure: not paused
        return False


def _hold_lease() -> bool:
    """Whether THIS server switches (``sleep.hold_lease``: the model
    downshift's own mechanism). Unsure (the lease can't be read): yes, as
    before leases."""
    try:
        from backend.web.core import sleep as _sleep

        return bool(_sleep.hold_lease(LEASE, LEASE_TTL_S))
    except Exception:  # noqa: BLE001
        return True


def tick(
    srv=None, now: Optional[float] = None, paused: Optional[bool] = None
) -> List[str]:
    """One pass, from the prompt-queue drain (after its limit hold has read
    every limited session): move switches along, then look at every session
    that sits at a limit. Returns the titles whose switch started. Never
    raises.

    ``paused``: new turns are paused (core.turn_pause; None = read it). A
    switch under way still moves along (its continue line waits inside
    :func:`_type_continue`, the paused time not counted); no NEW switch
    starts and no Yes answer is carried out until the release."""
    from backend.providers import profile_home as ph

    if not ph.LIMIT_SWAP_WIRED:
        return []
    if not _hold_lease():
        return []  # another server on this config directory switches
    if srv is None:
        srv = _server()
    now = time.time() if now is None else float(now)
    started: List[str] = []
    try:
        for title in list(_switches()):
            try:
                _advance(srv, title, now)
            except Exception:  # noqa: BLE001 — one bad session can't stop the pass
                continue
        if paused is None:
            paused = _paused_now()
        if not paused:
            _answered_batches(srv, now, started)
            for title in _limited_titles(srv):
                try:
                    if _consider(srv, title, now):
                        started.append(title)
                except Exception:  # noqa: BLE001
                    continue
        _tidy(srv)
    except Exception:  # noqa: BLE001
        pass
    return started


def _tidy(srv) -> None:
    """Forget sessions that are gone; drop a wait sentence once the session
    no longer sits at its limit."""
    try:
        live = set(srv.ENGINE.instances)
    except Exception:  # noqa: BLE001
        return
    changed = False
    with _LOCK:
        for t in [t for t in _switches() if t not in live]:
            _switches().pop(t, None)
            changed = True
        for t in [t for t in _pins() if t not in live]:
            _pins().pop(t, None)
            changed = True
        for bid, b in list(_batches().items()):
            titles = b.get("titles") or {}
            for t in [t for t in titles if t not in live]:
                titles.pop(t, None)
                changed = True
            if not titles:
                _batches().pop(bid, None)
                changed = True
    for t in list(_WAITS):
        act = _snapshot_activity(srv, t)
        if t not in live or (act is not None and act != "limit"):
            _set_wait(t, "")
    if changed:
        _save()


def _consider(srv, title: str, now: float) -> bool:
    """One fresh limit: decide, by the pool's ``on_limit``. True when a
    switch started."""
    from backend.providers import auth_profiles as ap

    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return False
    if srv._session_limited_until(title) <= now:
        return False  # not on MindFlock's limit hold
    agent = _agent_of(inst)
    from backend.providers import profile_home as ph

    if agent not in ph.SPECS:
        return False
    pool = ap.pool(agent)
    if not pool or len(pool.get("order") or []) < 2:
        return False  # one account (or none): exactly as before
    if not _local_and_free(srv, inst, title):
        return False
    from_id = _launch_account(inst, title)
    if from_id is None or from_id not in pool["order"]:
        return False  # unknown, or not a pool account (an API key, say)
    rec = _switches().get(title)
    if rec and rec.get("stage") != "done":
        return False  # a switch under way
    if rec and not rec.get("worked") and rec.get("to") == from_id:
        return False  # no turn since the switch: the same limit, not a new one
    if rec and rec.get("gave_up") and not rec.get("worked"):
        return False  # its relaunch was given up: it waits for this limit
    for b in _batches().values():
        if title in (b.get("titles") or {}) and b.get("from") == from_id:
            return False  # asked already (the batch pass handles it)
    if _names_a_model(inst, title, now):
        return False  # one model's limit: the model downshift goes first
    labels = {ap.AMBIENT_ID: ap.AMBIENT_LABEL, **(pool.get("labels") or {})}
    from_label = labels.get(from_id, from_id)
    reset_at = _known_reset(title)
    mode = pool.get("on_limit") or "wait"
    person_pin = PERSON_PIN_ASKS and _pinned_by_person(inst, title)
    by_hand = mode == "switch" and (person_pin or not _driven(title))
    if by_hand:
        # A person drives it (never relaunched under them: an unsent draft
        # would be lost), or a person chose its account: it waits for the
        # reset and is offered the switch.
        mode = "ask"
    if mode == "wait":
        _set_wait(title, wait_sentence(from_label, reset_at, now))
        return False
    automatic = bool(getattr(inst, "Spawned", False))
    # Cooling first: the chooser then knows when this account is back.
    _cool(agent, from_id, reset_at, now)
    target = ph.limit_swap_target(
        getattr(inst, "Program", "") or agent, from_id, now=now, automatic=automatic
    )
    to = target.get("profile_id")
    if not to:
        _set_wait(title, _no_target_sentence(target, now))
        return False
    continues, _note = _continues(agent)
    if continues not in ("resume", "summary"):
        _set_wait(
            title,
            "%s can't carry this conversation to another account yet, so this "
            "session waits on %s." % (agent.capitalize(), from_label),
        )
        return False
    if continues == "summary" and getattr(inst, "Provisioned", False):
        # Its workspace launcher resumes the folder's newest conversation by
        # itself: a fresh start can't be asked of it.
        _set_wait(
            title,
            "%s in a prepared workspace can't start fresh on another account, "
            "so this session waits on %s." % (agent.capitalize(), from_label),
        )
        return False
    plan = {
        "agent": agent,
        "from": from_id,
        "from_label": from_label,
        "to": to,
        "to_label": target.get("label") or to,
        "reset_at": reset_at,
        "automatic": automatic,
        "person_pin": bool(person_pin),
    }
    if mode == "ask":
        _join_batch(
            title,
            plan,
            now,
            sentence=wait_sentence(from_label, reset_at, now) if by_hand else "",
        )
        return False
    return _try_switch(srv, inst, title, plan, now, batch="")


def _try_switch(srv, inst, title: str, plan: dict, now: float, batch: str) -> bool:
    """The last gates, then the switch. True when it started."""
    if not _pace_ok(now):
        return False
    qd = _qd()
    if qd._human_at_keys(title):
        return False  # a person is at the keys: never under them
    if srv._agent_activity(inst, title) != "limit":
        return False  # a turn is in progress (or the limit is gone)
    return _start(srv, inst, title, plan, now, batch)


def _start(srv, inst, title: str, plan: dict, now: float, batch: str) -> bool:
    from backend.providers import profile_home as ph
    from backend.providers import thread_markers as tm

    name = _tmux_name(title)
    tid = tm.read(name)
    how, reason = "resume", ""
    continues, note = _continues(plan["agent"])
    if continues == "summary":
        how, reason = "summary", note or SUMMARY_REASON
    elif not tid:
        how = "summary"
    else:
        # Every resume makes sure the next account can read the transcript:
        # a no-op ("shared") where both accounts read one folder, a copy of
        # the one file where they do not (sharing off or pending, or on with
        # an account whose merge still waits for a session or whose folder
        # this computer could not link). Any failed carry, whatever the
        # sharing state, means the next account cannot read the transcript:
        # it continues from a summary (or waits when there is none), never a
        # resume into a folder without it.
        try:
            wt = inst.GetWorktreePath() or getattr(inst, "Path", "") or ""
        except Exception:  # noqa: BLE001
            wt = getattr(inst, "Path", "") or ""
        carried = ph.carry_transcript(plan["agent"], plan["from"], plan["to"], tid, wt)
        if not carried.get("ok"):
            how = "summary"
            reason = (
                "Couldn't make the conversation readable on %s; it starts fresh "
                "with a summary." % plan["to_label"]
            )
            _info(
                "limit-switch: %s: transcript not carried (%s)",
                title,
                carried.get("reason"),
            )
    summary = ""
    if how == "summary":
        summary = _summary(inst)
        if not summary:
            _set_wait(
                title,
                "Couldn't carry this conversation to %s, so this session waits "
                "on %s." % (plan["to_label"], plan["from_label"]),
            )
            return False
        reason = reason or SUMMARY_REASON
    with _LOCK:
        _PACE.append(now)
        rec = dict(
            plan,
            id=uuid.uuid4().hex[:12],
            stage="decided",
            at=now,
            how=how,
            reason=reason,
            summary=summary,
            thread=tid,
            batch=batch or _batch_id(plan["agent"], plan["from"], now),
            worked=False,
            tried_at=now,
            announced=False,
            fallback=False,
        )
        _switches()[title] = rec
    _save()
    _relaunch(srv, inst, title, rec, now)
    return True


def _summary(inst) -> str:
    try:
        from backend.web.core import session_handoff as _handoff

        return str(_handoff.for_session(inst).get("prompt") or "")
    except Exception:  # noqa: BLE001 — no transcript: no summary
        return ""


def _route_switch(srv, title: str, body: dict) -> Tuple[int, dict]:
    """The account chip's own path, in-process: ``(status, answer)``."""
    try:
        resp = asyncio.run(srv.set_instance_profile(title, body))
    except Exception as err:  # noqa: BLE001
        return 500, {"error": str(err)}
    status = int(getattr(resp, "status_code", 200) or 200)
    try:
        data = json.loads(bytes(getattr(resp, "body", b"") or b"{}").decode("utf-8"))
    except Exception:  # noqa: BLE001
        data = {}
    return status, data if isinstance(data, dict) else {}


def _relaunch(srv, inst, title: str, rec: dict, now: float) -> None:
    """Relaunch the agent on ``rec["to"]``: the profile route for a pin that
    is not saved yet, a plain relaunch for one saved before a restart."""
    from backend.providers import auth_profiles as ap

    rec["tried_at"] = now
    rec["tries"] = int(rec.get("tries") or 0) + 1
    pin_saved = ap.effective_profile_id(getattr(inst, "ProfileId", "") or "") == (
        "" if rec["to"] == ap.AMBIENT_ID else rec["to"]
    )
    if pin_saved and not rec.get("fallback") and rec.get("how") != "summary":
        # The pin was saved before a restart cut the switch short: the agent
        # may still be the old one, or gone. Relaunch it as it is now pinned;
        # only a launch record naming the new account counts as done.
        if _launched_on(title) != rec["to"]:
            try:
                srv._kill_agent_session(title)
                _name, err = srv._ensure_agent_session(inst, title)
            except Exception as e:  # noqa: BLE001
                err = str(e)
            if err is None and _launched_on(title) != rec["to"]:
                err = "no launch record of %s on its tmux session" % rec["to"]
            if err is not None:
                _relaunch_failed(title, rec, now, str(err))
                return
        _relaunched(srv, title, rec, now)
        return
    body = {"profile_id": _pin_value(rec["to"])}
    if rec.get("how") == "summary":
        body["fresh_thread"] = True
    else:
        body["keep_thread"] = True
    status, data = _route_switch(srv, title, body)
    if status >= 500:
        # The pin is saved but the agent did not come back: the next pass
        # relaunches it (the pin-saved branch above).
        _relaunch_failed(title, rec, now, str(data.get("error") or ""))
        return
    if status >= 400:
        with _LOCK:
            _switches().pop(title, None)
        _save()
        _set_wait(
            title,
            "Couldn't switch it to %s: %s"
            % (rec["to_label"], data.get("error") or "refused"),
        )
        return
    _relaunched(srv, title, rec, now)


def _relaunch_failed(title: str, rec: dict, now: float, err: str) -> None:
    """A relaunch that did not bring the agent back: tried again after
    :data:`RETRY_S`, at most :data:`RELAUNCH_TRIES` times in all. Then the
    switch is given up: its record leaves the in-flight stages (the drain,
    the limit watch and the mail lane take the session back), a plain wait
    sentence says why, and the same limit never starts it again."""
    _info("limit-switch: %s: relaunch failed (%s)", title, err)
    if int(rec.get("tries") or 0) < RELAUNCH_TRIES:
        _save()
        return
    with _LOCK:
        rec.update(stage="done", typed=False, typed_at=now, gave_up=True)
        rec.pop("summary", None)
    _save()
    _info("limit-switch: %s: given up after %d tries", title, rec["tries"])
    to = rec.get("to_label") or rec.get("to") or ""
    if rec.get("fallback"):
        sentence = (
            "Couldn't restart it on %s with a summary; it stays in the "
            "conversation it has." % to
        )
    else:
        sentence = "Couldn't restart it on %s. %s" % (
            to,
            wait_sentence(rec.get("from_label") or "", rec.get("reset_at"), now),
        )
    _set_wait(title, sentence)


def _relaunched(srv, title: str, rec: dict, now: float) -> None:
    qd = _qd()
    qd._LIMIT_STATE.pop(title, None)  # the old account's hold is not this one's
    qd._LIMIT_RESET.pop(title, None)
    qd.note_launched(title, now)
    with _LOCK:
        rec["stage"] = "relaunched"
        rec["relaunched_at"] = now
    _set_wait(title, "")
    if not rec.get("announced"):
        rec["announced"] = True
        _save()
        _announce(title, rec)
    else:
        _save()
    _info("limit-switch: %s %s -> %s (%s)", title, rec["from"], rec["to"], rec["how"])


def _announce(title: str, rec: dict) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            EVENT,
            session=title,
            old=rec.get("from"),
            new=rec.get("to"),
            data={
                "from": rec.get("from"),
                "from_label": rec.get("from_label"),
                "to": rec.get("to"),
                "to_label": rec.get("to_label"),
                "line": terminal_line(
                    rec.get("to_label") or "", rec.get("from_label") or ""
                ),
                "how": rec.get("how"),
                "reason": rec.get("reason") or "",
                "batch": rec.get("batch") or "",
                "reset_at": rec.get("reset_at"),
            },
        )
    except Exception:  # noqa: BLE001 — a notice never breaks the switch
        pass


def _advance(srv, title: str, now: float) -> None:
    """Move one journalled switch along (also after a restart)."""
    rec = _switches().get(title)
    if not isinstance(rec, dict):
        return
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return  # _tidy forgets it
    stage = rec.get("stage")
    if stage == "decided":
        # Cut short (a restart, a relaunch that failed): the agent already
        # runs on the new account → finish; else relaunch it, at most every
        # RETRY_S. Nothing is decided again, so nothing is repeated.
        # Only a launch record on its tmux session proves the agent runs
        # there: a stored pin already names the new account.
        if not rec.get("fallback") and _launched_on(title) == rec["to"]:
            _relaunched(srv, title, rec, now)
        elif now - float(rec.get("tried_at") or 0) >= RETRY_S:
            if _qd()._human_at_keys(title):
                return  # never relaunched under a person typing
            _relaunch(srv, inst, title, rec, now)
        return
    if stage in ("relaunched", "typing"):
        _type_continue(srv, inst, title, rec, now)
        return
    if stage == "done":
        if not rec.get("worked") and _snapshot_activity(srv, title) == "working":
            rec["worked"] = True
            _save()
        _watch_refusal(srv, inst, title, rec, now)


def _type_continue(srv, inst, title: str, rec: dict, now: float) -> None:
    qd = _qd()
    name = _tmux_name(title)
    act = _snapshot_activity(srv, title)
    if rec.get("stage") == "typing" and act == "working":
        _done(rec, now, typed=True)  # it went in before a restart
        return
    since = float(rec.get("relaunched_at") or rec.get("at") or now)
    if act == "limit" and not _limit_since(inst, title, since):
        # The old account's banner, still on the pane the relaunched agent
        # redrew: no reading from the screen counts while the switch is under
        # way, only the agent's own report (a StopFailure) of a limit after
        # the relaunch.
        act = "idle"
    typed_by_person = _typed_by_person(srv, title)
    if rec.get("stage") == "relaunched" and typed_by_person > since:
        # The person gave it a turn of their own after the relaunch: they
        # drive it now, nothing to add. (A "working" reading alone proves
        # nothing: a resuming CLI can read busy while it loads.)
        _done(rec, now, typed=False)
        return
    if _paused_for_memory(title, rec, now):
        return  # the line is a turn MindFlock starts by itself: it waits
    if now - since - float(rec.get("paused_s") or 0.0) >= TYPE_GIVE_UP_S:
        _park_line(title, rec, now)
        return
    if now < float(rec.get("retry_at") or 0.0):
        return  # typing it again after a failed turn: give the fault a moment
    q = qd._QUEUE_STATE.setdefault(
        title, {"armed": True, "sent_at": 0.0, "rebooted_at": since, "idle_since": None}
    )
    if now - float(q.get("rebooted_at") or since) < qd._QUEUE_BOOT_GRACE:
        return
    if act != "idle":
        q["idle_since"] = None
        return
    if not qd._idle_settled(q, title, now):
        return
    if qd._human_at_keys(title):
        return
    if not qd._ready_for_prompt(inst, name, q, now):
        return
    if not qd._pane_holds_agent(name, getattr(inst, "Program", "") or None):
        return
    if qd._dialog_on_screen(inst, name):
        return  # a question from the CLI: the person answers it
    rec["stage"] = "typing"
    _save()
    if srv._send_to_agent(name, continue_text(rec), submit=True):
        q["armed"] = False
        q["sent_at"] = now
        _done(rec, now, typed=True)


def _limit_since(inst, title: str, since: float) -> bool:
    """The agent itself reported a usage limit (its provider's
    ``turn_failure``, kind ``limit``: Claude's StopFailure) newer than
    ``since``."""
    try:
        from backend import providers

        prov = providers.resolve(getattr(inst, "Program", "") or "")
        fail = prov.turn_failure(_tmux_name(title), since=since)
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(fail, dict) or fail.get("kind") != "limit":
        return False
    try:
        return float(fail.get("ts") or 0.0) > float(since)
    except (TypeError, ValueError):
        return False


def _park_line(title: str, rec: dict, now: float) -> None:
    """The continue line could not be typed within :data:`TYPE_GIVE_UP_S`
    (not counting a pause): it is never dropped. It goes FIRST in the
    session's prompt queue, summary and all, so the queue drain types it once
    the agent is ready (its own idle, dialog and pause checks) and before any
    other queued prompt or message: the next prompt never lands in a new
    conversation without the summary. (A queued prompt switches the queue on,
    unless a worker order holds it.) A queue that can't take it (full) keeps
    the summary on the record and leaves a wait sentence."""
    from backend.web.core import prompt_queue as _pq

    try:
        _pq.enqueue(title, continue_text(rec), index=0)
        parked = True
    except Exception as err:  # noqa: BLE001 — the queue is full, say
        parked = False
        _info("limit-switch: %s: continue line not queued (%s)", title, err)
    rec["parked"] = parked
    _done(rec, now, typed=False, keep_summary=not parked)
    if not parked:
        _set_wait(
            title,
            "Couldn't type the line that continues it on %s; its prompt queue is "
            "full." % (rec.get("to_label") or ""),
        )


def _paused_for_memory(title: str, rec: dict, now: float) -> bool:
    """Whether new turns are paused (core.turn_pause: memory or CPU) so the
    continue line must wait. The time it waits is added to
    ``paused_s``, which :data:`TYPE_GIVE_UP_S` does not count: a pause longer
    than the give-up never costs the line. Never raises."""
    try:
        from backend.web.core import turn_pause as _turn_pause

        held = bool(_turn_pause.hold(title, PAUSE_WHAT, now))
    except Exception:  # noqa: BLE001 — unsure: not paused
        held = False
    start = rec.get("paused_at")
    if start is not None:
        rec["paused_s"] = float(rec.get("paused_s") or 0.0) + max(
            0.0, now - float(start)
        )
    if held:
        rec["paused_at"] = now
        if start is None:
            _save()
        return True
    if start is not None:
        rec.pop("paused_at", None)
        _save()
        try:
            from backend.web.core import turn_pause as _turn_pause

            _turn_pause.forget(title, PAUSE_WHAT)
        except Exception:  # noqa: BLE001
            pass
    return False


def _done(rec: dict, now: float, typed: bool, keep_summary: bool = False) -> None:
    with _LOCK:
        rec["stage"] = "done"
        rec["typed"] = bool(typed)
        rec["typed_at"] = now
        # The refusal watch looks at the turn this line starts, afresh.
        rec.pop("turn_seen", None)
        rec.pop("watch_over", None)
        if not keep_summary:
            rec.pop("summary", None)
    _save()


def _watch_refusal(srv, inst, title: str, rec: dict, now: float) -> None:
    """The FIRST turn of a continued conversation failed (kind ``error``: not
    a limit, not a login). The provider's ``turn_failure`` says the cause:

    * ``refused`` (the vendor refused the conversation: words about the
      organization or the conversation): start fresh from a summary on the
      same account, once;
    * anything else: type the continue line once more, after
      :data:`RETRY_S`. If that turn fails too, only ``refused`` evidence or
      a cause the provider can't name moves it to the summary; a passing
      fault (``transient``: overloaded, the network) never does: the session
      stays in its conversation.

    The watch is over (:func:`_end_watch`), and nothing here acts again for
    this switch, once that first turn ended without a failure, once another
    prompt went in after the line, as soon as a person types, or after
    :data:`REFUSE_WATCH_S`. The summary fallback relaunches the agent, so it
    waits for the gates a switch waits for (:func:`_fallback_gates`)."""
    if rec.get("how") != "resume" or rec.get("fallback") or not rec.get("typed"):
        return
    if rec.get("watch_over"):
        return
    typed_at = float(rec.get("typed_at") or 0)
    if now - typed_at > REFUSE_WATCH_S:
        _end_watch(title, rec, "the watch ran out")
        return
    qd = _qd()
    if _typed_by_person(srv, title) > typed_at or qd._human_at_keys(title):
        _end_watch(title, rec, "a person typed")
        return
    try:
        sent_at = float((qd._QUEUE_STATE.get(title) or {}).get("sent_at") or 0.0)
    except Exception:  # noqa: BLE001
        sent_at = 0.0
    if sent_at > typed_at:
        _end_watch(title, rec, "another prompt went in")
        return
    act = _snapshot_activity(srv, title)
    if act == "working" and not rec.get("turn_seen"):
        rec["turn_seen"] = True
        _save()
    try:
        from backend import providers

        prov = providers.resolve(getattr(inst, "Program", "") or "")
        fail = prov.turn_failure(_tmux_name(title), since=typed_at)
    except Exception:  # noqa: BLE001
        return
    if not fail or fail.get("kind") != "error":
        if rec.get("turn_seen") and act not in (None, "", "working"):
            _end_watch(title, rec, "its first turn ended without a failure")
        return
    cause = str(fail.get("cause") or "")
    if cause != "refused":
        if not rec.get("retried"):
            _info("limit-switch: %s: first turn failed (%s): again", title, fail)
            with _LOCK:
                rec.update(
                    stage="relaunched",
                    relaunched_at=now,
                    retried=True,
                    retry_at=now + RETRY_S,
                    paused_s=0.0,
                )
            _save()
            return
        if cause == "transient":
            _end_watch(title, rec, "a passing fault twice")
            return  # a passing fault: it keeps its conversation
    if not _fallback_gates(srv, inst, title, now):
        return  # a later pass, while the watch lasts
    summary = _summary(inst)
    if not summary:
        return
    with _LOCK:
        _PACE.append(now)
        rec.update(
            stage="decided",
            how="summary",
            reason=SUMMARY_REASON,
            summary=summary,
            fallback=True,
            worked=False,
            tried_at=now,
            tries=1,
        )
    _save()
    status, data = _route_switch(
        srv, title, {"profile_id": _pin_value(rec["to"]), "fresh_thread": True}
    )
    if status >= 400:
        _info("limit-switch: %s: summary restart failed: %s", title, data.get("error"))
        return
    _relaunched(srv, title, rec, now)


def _end_watch(title: str, rec: dict, why: str) -> None:
    with _LOCK:
        rec["watch_over"] = True
    _save()
    _info("limit-switch: %s: refusal watch over (%s)", title, why)


def _fallback_gates(srv, inst, title: str, now: float) -> bool:
    """The gates a switch waits for (:func:`_try_switch`), before a fallback
    relaunches the agent: pacing, nobody at the keys, no turn in progress (a
    fresh reading), new turns not paused (core.turn_pause), no CLI dialog on
    screen, and the session still local and free."""
    qd = _qd()
    if not _pace_ok(now) or qd._human_at_keys(title) or _paused_now():
        return False
    if not _local_and_free(srv, inst, title):
        return False
    try:
        if srv._agent_activity(inst, title) == "working":
            return False
        if qd._dialog_on_screen(inst, _tmux_name(title)):
            return False
    except Exception:  # noqa: BLE001 — unsure: not now
        return False
    return True


# --------------------------------------------------------------------------- #
# Ask me: one card per batch
# --------------------------------------------------------------------------- #
def _join_batch(title: str, plan: dict, now: float, sentence: str = "") -> None:
    """Put ``title`` on the open question for its account's limit, or open a
    new one. ``sentence``: what the session shows meanwhile (default: it
    waits for the answer)."""
    with _LOCK:
        for b in _batches().values():
            if (
                b.get("agent") == plan["agent"]
                and b.get("from") == plan["from"]
                and b.get("to") == plan["to"]
                and any(not v.get("answer") for v in (b.get("titles") or {}).values())
            ):
                b["titles"][title] = {"answer": "", "at": now}
                break
        else:
            bid = uuid.uuid4().hex[:12]
            _batches()[bid] = dict(
                plan, id=bid, since=now, titles={title: {"answer": "", "at": now}}
            )
    _save()
    _set_wait(
        title,
        sentence
        or "Waits for your answer: continue on %s, or wait for %s's limit to reset."
        % (plan["to_label"], plan["from_label"]),
    )
    try:
        from backend.web.core import decisions as _d

        _d.poke()
    except Exception:  # noqa: BLE001
        pass


def _answered_batches(srv, now: float, started: List[str]) -> None:
    """Carry out answers: Yes switches each answered session (gates again,
    pacing applies); a session no longer at that limit leaves the batch."""
    from backend.providers import profile_home as ph

    changed = False
    for bid, b in list(_batches().items()):
        titles = b.get("titles") or {}
        for title, st in list(titles.items()):
            inst = srv.ENGINE.instances.get(title)
            act = _snapshot_activity(srv, title)
            if inst is None or (act is not None and act != "limit"):
                titles.pop(title, None)  # the limit is over (or the session)
                changed = True
                continue
            if st.get("answer") == "no":
                _set_wait(
                    title,
                    wait_sentence(b.get("from_label") or "", b.get("reset_at"), now),
                )
                continue
            if st.get("answer") != "yes":
                continue
            if srv._session_limited_until(title) <= now and act is None:
                continue  # just restarted: the hold is not read yet
            if not _local_and_free(srv, inst, title):
                continue
            target = ph.limit_swap_target(
                getattr(inst, "Program", "") or b["agent"],
                b["from"],
                now=now,
                automatic=bool(b.get("automatic")),
            )
            if target.get("profile_id") != b.get("to"):
                # The answer was for another account: it no longer holds.
                titles.pop(title, None)
                changed = True
                if not target.get("profile_id"):
                    _set_wait(title, _no_target_sentence(target, now))
                continue
            plan = {
                k: b.get(k)
                for k in (
                    "agent",
                    "from",
                    "from_label",
                    "to",
                    "to_label",
                    "reset_at",
                    "automatic",
                    "person_pin",
                )
            }
            if _try_switch(srv, inst, title, plan, now, batch=bid):
                titles.pop(title, None)
                changed = True
                started.append(title)
        if not titles:
            _batches().pop(bid, None)
            changed = True
    if changed:
        _save()


def _open_titles(b: dict) -> List[str]:
    return sorted(t for t, v in (b.get("titles") or {}).items() if not v.get("answer"))


def cards(now: Optional[float] = None) -> List[dict]:
    """The Ask-me cards (core.decisions' contract, band ``yours``, no single
    session): one per batch with sessions not answered yet. Never raises."""
    try:
        from backend.providers import profile_home as ph

        if not ph.LIMIT_SWAP_WIRED:
            return []
        return _cards(time.time() if now is None else float(now))
    except Exception:  # noqa: BLE001
        return []


def _cards(now: float) -> List[dict]:
    from backend.web.core import decisions as _d

    out: List[dict] = []
    for bid, b in list(_batches().items()):
        titles = _open_titles(b)
        if not titles:
            continue
        names = _names(titles)
        frm, to = b.get("from_label") or "", b.get("to_label") or ""
        at = _clock(b.get("reset_at"), now)
        since = float(b.get("since") or now)
        base = "/api/limit-switch/%s" % _d._enc(bid)
        body = {"titles": titles}
        out.append(
            {
                # The names are in the id: a session that joins later makes it
                # a new question, so an answer never covers what it didn't see.
                "id": _d._card_id(CARD_KIND, "%s:%s" % (bid, ",".join(titles))),
                "kind": CARD_KIND,
                "glyph": _d.GLYPHS.get(CARD_KIND, "k-question"),
                "band": "yours",
                "session": None,
                "subject": names,
                "since": since,
                "age_text": _d.age_text(since, now),
                "headline": "%s hit its limit. Continue %s on %s?" % (frm, names, to),
                "look_at": {
                    "text": "%s restarts on %s with the same conversation and "
                    "carries on." % (names, to)
                },
                "folds": [],
                "yes": _d._yes(
                    "Continue on %s" % to,
                    "%s %s on %s and carr%s on with the same conversation"
                    % (
                        names,
                        "restarts" if len(titles) == 1 else "restart",
                        to,
                        "ies" if len(titles) == 1 else "y",
                    ),
                ),
                "no": _d._no(
                    "Wait for %s" % frm,
                    "%s wait%s and carr%s on by %s when %s resets%s"
                    % (
                        names,
                        "s" if len(titles) == 1 else "",
                        "ies" if len(titles) == 1 else "y",
                        "itself" if len(titles) == 1 else "themselves",
                        frm,
                        (" at " + at) if at else "",
                    ),
                ),
                "extras": [],
                "_acts": {
                    "yes": [_d._post(base + "/yes", body)],
                    "no": [_d._post(base + "/no", body)],
                },
            }
        )
    return out


def answer(
    batch_id: str, op: str, titles: Optional[List[str]] = None, now=None
) -> dict:
    """The person's answer for the sessions of ``titles`` in batch
    ``batch_id`` (all its open ones when None). ``op`` is ``yes`` or ``no``.
    Returns ``{"ok", "titles"}``; raises KeyError for a batch with nothing
    open, ValueError for another op."""
    if op not in ("yes", "no"):
        raise ValueError("the answer is yes or no")
    now = time.time() if now is None else float(now)
    with _LOCK:
        b = _batches().get(batch_id)
        if not b:
            raise KeyError(batch_id)
        open_ = set(_open_titles(b))
        pick = open_ if titles is None else open_ & {str(t) for t in titles}
        if not pick:
            raise KeyError(batch_id)
        for t in pick:
            b["titles"][t] = {"answer": op, "at": now}
    _save()
    for t in pick:
        if op == "no":
            _set_wait(
                t, wait_sentence(b.get("from_label") or "", b.get("reset_at"), now)
            )
    try:
        from backend.web.core import decisions as _d

        _d.poke()
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "titles": sorted(pick)}
