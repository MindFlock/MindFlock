"""The prompt-queue drain: feed queued prompts and mail into idle agents.

:mod:`backend.web.core.prompt_queue` and :mod:`backend.web.core.mailbox` hold
the stores. This module is the always-on loop that gives them effect (started
by the server lifespan): every few seconds one decision per session, each
wrapped so a single bad session cannot stop the pass.

* :func:`_drain_one_queue` — the per-session queue drain: idle/armed gating,
  the send, consumption evidence, rebooting an agent the CLI dropped.
* :func:`_refresh_limit_state` / :func:`_live_limit_reset` — the usage-limit
  gate (pane banner + the provider's live meter) and its bounded expiry.
* :func:`_watch_limited_sessions` — resume sessions a usage reset freed.
* :mod:`backend.web.core.limit_switch` (called once per pass, after the two
  above) — a session at an account's limit continues on the pool's next
  account (SPEC §13.2); while one of its switches is under way the drain,
  the limit watch and the mail lane leave that session alone.
* :func:`_drain_one_mailbox` — the inter-agent mail lane: one typed message
  per settled idle turn, held while a person is at the keys.
* :func:`_memory_waits` — ladder step 4 (core.turn_pause): while memory
  stays critical, every turn the drain, the mail lane or the usage-reset
  nudge would start by itself waits ("Waits for memory"); a person's own
  queued ``/send`` does not.

Anything server-owned (``ENGINE``, the agent-session and activity probes, the
emitters, the turn/human-input state) is reached lazily through
:func:`_server`, as are the names here that tests patch on ``server``
(``_refresh_limit_state``, ``_live_limit_reset``, ``_session_limited_until``,
``_drain_one_mailbox``). server.py re-imports every name defined here, so
``server._drain_one_queue`` and friends keep resolving.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import threading
import time
from typing import Dict, Optional

from backend import log
from backend import providers
from backend import session
from backend.session import mux
from backend.web.core import hub as _hub
from backend.session.tmux.tmux import exact_pane_target
from backend.session import tmux
from backend.web.core import agent_io as _agent_io
from backend.web.core import agent_state as _agent_state
from backend.web.core import events as _events
from backend.web.core import hand_edits as _hand_edits
from backend.web.core import held as _held
from backend.web.core import launch_gate as _launch_gate
from backend.web.core import limit_holds as _limit_holds
from backend.web.core import limit_switch as _limit_switch
from backend.web.core import mailbox as _mailbox
from backend.web.core import user_guards as _user_guards
from backend.web.core import ports as _ports
from backend.web.core import input_hold as _input_hold
from backend.web.core import prompt_queue as _prompt_queue
from backend.web.core import send_outcome as _send_outcome
from backend.web.core import spawn_intent as _spawn_intent
from backend.web.core import sleep as _sleep
from backend.web.core import start_guard as _start_guard
from backend.web.core import turn_pause as _turn_pause
from backend.web.core import worktree_setup as _wt_setup


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


# ---- Prompt-queue drain loop (M-series) ----------------------------------- #
# Feeds each session's queued prompts into its agent whenever it is idle, so a
# run keeps rolling unattended — and picks straight back up the moment usage
# returns after an outage. Runs always (not gated on browser clients): draining
# with nobody watching is the entire point.
#
# Per-session gating avoids double-sending and reboot storms:
#   * send only when activity is "idle" (finished a turn / at its prompt) and
#     the session is "armed" — armed starts True, clears on send, and re-arms
#     when we next observe "working" (the agent picked the prompt up), or on
#     other evidence the send was consumed (_send_consumed). This tracks the
#     real working→idle cycle instead of trusting a fixed cooldown.
#   * "working"/"clarify" are left alone (busy, or waiting on a human decision).
#   * "offline" for a started, non-paused session means the agent tmux died
#     (e.g. the CLI exited when usage ran out) — reboot it (resuming the
#     conversation), rate-limited by _QUEUE_REBOOT_COOLDOWN, and let a later
#     idle tick do the actual send.
_QUEUE_DRAIN_INTERVAL = 5.0
_QUEUE_SEND_COOLDOWN = 8.0  # min seconds between sends to one session
_QUEUE_REARM_IDLE = 300.0  # idle this long after a send -> the send never took; re-arm
_QUEUE_REBOOT_COOLDOWN = 30.0  # min seconds between reboots of a dead session
# Seconds "idle" must PERSIST before the first send. The activity signal (Claude's
# `claude agents --json` / Stop hook, Codex's Stop hook) flips to idle the instant a
# turn ends and is trusted at any age (no dwell in _agent_activity) — so a momentary
# Stop between turns, or the ~1s lull before the next UserPromptSubmit/PreToolUse
# re-marks "working", would otherwise let the drain fire a queued prompt prematurely.
# Requiring idle to hold this long absorbs that flicker while still resuming promptly.
#
# TIERED by the reading's source: an idle the CLI reported ITSELF (a Stop-hook
# marker, an exit marker — agent_state.reading_is_authoritative) is not a
# flicker candidate, so it takes the fast tier and the next queued prompt goes
# out one drain pass sooner. Pane-derived idle keeps the full settle: the pane
# can misread a quiet moment mid-turn, and typing into a live turn is the one
# failure this dwell exists to prevent. The premature-Stop lull the comment
# above describes is still absorbed at the fast tier — idle_since resets on any
# working sighting, and the drain's pass cadence plus this floor spans the
# ~1s Stop→UserPromptSubmit gap with margin.
_QUEUE_IDLE_SETTLE = 12.0
_QUEUE_IDLE_SETTLE_MARKER = 4.0
# After WE rebooted a dead agent, hold the queue this long regardless of what the
# activity probe says. A CLI relaunching with a large `--continue` transcript can
# spend twenty seconds on a quiet, I/O-bound start, and a quiet pane is exactly
# what the classifier now reports as idle — correctly, since nothing on that
# screen says work is happening. But typing into a CLI that has not drawn its
# input box loses the prompt, and `armed` is cleared by the send, so the retry
# only comes after _QUEUE_REARM_IDLE (five minutes). The old classifier hid this
# behind a guess ("a pane I have never seen is working"), which bought roughly
# this much grace by accident; stating it here says what is actually meant.
_QUEUE_BOOT_GRACE = 20.0
# A CLI that declares a ``[launch] ready_pattern`` (its input box, drawn) gets
# its first queued prompt only once a screen line matches it — the same wait
# the provisioned launcher's seeder does. Idle is not ready: a CLI that pauses
# while loading reads idle, and the prompt typed then went to the raw terminal.
# Bounded: past this long after the launch the prompt goes anyway.
_QUEUE_READY_WAIT = 60.0
# The first prompt typed into a CLI that takes none at launch: how long after
# its Enter the screen is read for the draft still sitting in the input box,
# and how long it must then stay unchanged before the one Enter retry.
_FIRST_PROMPT_CHECK_AFTER = 2.0
_FIRST_PROMPT_STILL_FOR = 1.5
_QUEUE_STATE: Dict[str, dict] = (
    {}
)  # title -> {"armed", "sent_at", "sent_text", "rebooted_at", "idle_since"}

# ONE OWNER, ONE LOCK. The drain loop (:func:`_prompt_queue_drain_loop`) is
# the only thing that types a queued prompt, and a pass holds
# :data:`_DRAIN_LOCK` whoever runs it: two passes at once could each read the
# same head item before either took it off. A session just woken does not
# wait out the loop's 5 s sleep for its box: :func:`watch_wake` reads its
# screen (reads only, types nothing) and, once its box is drawn with a prompt
# queued, :func:`kick` ends the loop's sleep, so the loop's own next pass
# types it. Measured with a real agent: box drawn 5.37 s, typed 6.97 s after
# placing (the drain's next pass), was 42 to 45 s before the ready sign.
_DRAIN_LOCK = threading.Lock()
#: The running loop and its wake-up event (None when no loop runs: a kick
#: then does nothing, and the 5 s pass is all there is).
_KICK: Dict[str, object] = {"loop": None, "event": None}
#: How often the wake watcher reads a woken session's screen, and how long
#: after a kick it waits for the prompt to go before it kicks again (a pass
#: that found the agent not idle yet).
_WAKE_WATCH_POLL = 0.2
_WAKE_REKICK = 1.0
#: Titles a wake watcher reads now: one watcher a session.
_WAKE_WATCHING: set = set()
_WAKE_WATCH_LOCK = threading.Lock()

# Usage-limit gate (roadmap D): when the agent pane shows a "usage limit reached"
# screen, hold the queue until the limit resets instead of sending into a wall.
# Bounded + self-correcting: a detected limit sets an expiry (the parsed reset
# time, or a fallback), so it can NEVER stall the queue forever.
# Kept on disk across a restart, and its turns paced (core.limit_holds).
_LIMIT_STATE: Dict[str, float] = _limit_holds.HOLDS  # title -> epoch it holds until
#: title -> the hold's end when it came from a REAL reset time (the pane's or
#: the meter's), not the fallback: what the account switch marks the spent
#: account cooling until. Valid only while it equals the title's hold; kept
#: with the holds across a restart and dropped with its hold
#: (core.limit_holds). Set it before the hold: one save writes both.
_LIMIT_RESET: Dict[str, float] = _limit_holds.RESETS
_LIMIT_FALLBACK = 600.0  # no reset time parsed -> retry after 10 min
_LIMIT_EXHAUSTED_PCT = 99.0  # live-meter %-used at/above which a window counts as spent


def _meter_is_about_this_session(inst) -> bool:
    """Whether the provider's usage meter describes the identity THIS session
    runs as.

    ``usage_live()`` reads whatever credentials the server process itself sees
    — the CLI's ambient login. A session pinned to an auth profile is metered
    somewhere else entirely, so the ambient reading is a different
    subscription's: trusting it would release a genuinely limited session early
    (burning the queued prompt on the limit screen) or hold a session whose own
    account still has headroom. Detection from the session's own pane text is
    unaffected and remains the gate for profiled sessions.
    """
    try:
        from backend.providers import auth_profiles

        return not auth_profiles.effective_profile_id(
            getattr(inst, "ProfileId", "") or ""
        )
    except Exception:  # noqa: BLE001 — never break the drain over settings
        return True


def _credits_open(live: dict) -> bool:
    """The meter says extra-usage credits are enabled and still have room
    (``extra.limit`` 0 = no cap). Then no plan window is a wall."""
    ex = live.get("extra") if isinstance(live, dict) else None
    if not isinstance(ex, dict):
        return False
    try:
        used = float(ex.get("used") or 0.0)
        limit = float(ex.get("limit") or 0.0)
    except (TypeError, ValueError):
        return True
    return limit <= 0 or used < limit


def _live_limit_reset(provider, now: float, inst=None):
    """Authoritative "limited until" from the provider's own usage meter
    (``usage_live()`` — for Claude that's Anthropic's OAuth usage endpoint, the
    same source as the CLI's ``/usage`` screen), independent of whatever text
    happens to be on the pane.

    Returns ``None`` when no live reading is available (callers fall back to
    the pane text), ``0.0`` when the meter says every window still has
    headroom (a lingering banner must be stale), or the epoch when the LAST
    exhausted window reopens — both the 5-hour and the weekly cap must have
    reset before a send can land.

    ``inst``, when given, scopes the reading: the meter is the *ambient*
    login's, so for a session running under an auth profile there is no live
    reading to be had and ``None`` is the honest answer (see
    :func:`_meter_is_about_this_session`)."""
    if inst is not None and not _meter_is_about_this_session(inst):
        return None
    try:
        live = provider.usage_live()
    except Exception:  # noqa: BLE001 — live usage is enrichment, never a gate
        live = None
    if not isinstance(live, dict) or not live:
        return None
    # Extra-usage credits enabled (``extra`` present) and not themselves spent:
    # a spent plan window does NOT stop a send — it is billed to the credits.
    # Treating it as a wall held a freshly spawned worker's task for days (the
    # pane showed only "Now using usage credits").
    if _credits_open(live):
        return 0.0
    windows = [live]
    if isinstance(live.get("weekly"), dict):
        windows.append(live["weekly"])
    have_reading = False
    exhausted = False
    ends = []
    for w in windows:
        try:
            pct = float(w["percent_used"])
        except (KeyError, TypeError, ValueError):
            continue
        have_reading = True
        try:
            end = float(w.get("end") or 0.0)
        except (TypeError, ValueError):
            end = 0.0
        if pct >= _LIMIT_EXHAUSTED_PCT:
            exhausted = True
            if end > now:
                ends.append(end)
    if ends:
        return max(ends)
    if exhausted:
        # A window reads spent but the meter gave no usable reset time
        # (``resets_at`` can be null right at exhaustion, or in a between-windows
        # payload — the same transient the fetch layer already tolerates). That is
        # NOT proof the window is open: returning 0.0 here would read as "meter
        # confirms open" and send the queued prompt straight into the wall. Hold on
        # a bounded fallback instead; the active-hold meter check releases it the
        # instant real headroom reappears, so an over-long hold self-corrects while
        # an early send eats a prompt.
        return now + _LIMIT_FALLBACK
    return 0.0 if have_reading else None


def _session_limited_until(title: str) -> float:
    """Epoch until which ``title`` is known usage-limited (0.0 = not). Read-only
    (no subprocess) so the /api/instances poll can surface a countdown cheaply.

    Non-mutating on purpose: an expired hold reports 0 (UI countdown ends) but
    the entry is LEFT for the drain's :func:`_refresh_limit_state` to see, so it
    can tell "hold I set has expired" (window reopened) apart from "brand-new
    limit" — the difference that lets the queue actually resume when the window
    reopens even if the CLI's limit banner is still on screen."""
    until = _LIMIT_STATE.get(title, 0.0)
    if until and time.time() >= until:
        return 0.0
    return until


def _refresh_limit_state(inst, title: str, name: str) -> float:
    """Read the agent pane and update/return the limited-until epoch (0 = clear).

    Only called from the drain loop right before a would-be send, so the pane
    capture happens solely when we're actually about to act."""
    srv = _server()
    now = time.time()
    try:
        cp = mux.run(
            ["tmux", "capture-pane", "-p", "-t", exact_pane_target(name)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        text = cp.stdout.decode("utf-8", "replace") if cp.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        text = ""
    provider = providers.resolve(getattr(inst, "Program", "") or "")
    try:
        # With the session named, a CLI that reports its own failures answers
        # first (Claude's StopFailure ``rate_limit``, which also knows a limit
        # whose banner has already left the pane); the pane text otherwise.
        state = provider.usage_limit_state(text, now, session_name=name)
    except Exception:  # noqa: BLE001 — detection must never break the drain
        state = {"limited": False, "reset_at": None}
    # "Now using usage credits" is the newest notice on the pane (the
    # provider's own patterns; a limit banner above it is history): the plan
    # window is spent but the CLI carries on, billed to credits — the window
    # is OPEN for sending. Clear any hold before asking the meter (it reads
    # the spent plan window).
    if state.get("credits"):
        if _LIMIT_STATE.pop(title, None) and log.InfoLog is not None:
            log.InfoLog.Printf(
                "usage hold on %s released: the pane says it runs on credits",
                title,
            )
        return 0.0
    prev = _LIMIT_STATE.get(title, 0.0)
    if state.get("limited"):
        # An active hold for THIS limit episode is kept stable — never recompute
        # it from the pane. A relative "resets in 2h 30m" re-parses to now+2h30m
        # every 5s pass; recomputing would slide the deadline forward forever and
        # the queue would never send after the window reopened. The provider's
        # own meter may still END it early: if it now shows headroom, the window
        # reopened before our estimate did — release the queue.
        if prev > now:
            if srv._live_limit_reset(provider, now, inst) == 0.0:
                _LIMIT_STATE.pop(title, None)
                return 0.0
            return prev
        # A hold we set has already EXPIRED, yet the limit banner is still on
        # the pane (CLIs often leave the message up after the window reopens).
        # Ask the meter first: still spent -> re-arm to ITS reset instead of
        # burning a prompt on a send that lands on the limit screen. No meter,
        # or meter says open: treat the window as open so the queue sends now —
        # if the limit really persists a fresh detection re-arms on the next
        # pass (bounded retry), far better than holding forever on stale text.
        if prev:
            live = srv._live_limit_reset(provider, now, inst)
            if live and live > now:
                _LIMIT_RESET[title] = live  # the meter's time is a real reset
                _LIMIT_STATE[title] = live
                return live
            _LIMIT_STATE.pop(title, None)
            return 0.0
        # Fresh detection (no prior hold): hold until the limit actually lifts.
        # The meter and the pane text usually agree; with both present take the
        # LATER one — sending early eats the queued prompt (a dud), while an
        # over-long hold self-corrects via the meter check above. A meter that
        # reads "open" is NOT trusted to skip arming: right after a limit hits,
        # the ~60s-cached reading can lag the banner.
        reset_at = state.get("reset_at")
        try:
            parsed = float(reset_at) if reset_at is not None else None
        except (TypeError, ValueError):
            parsed = None
        live = srv._live_limit_reset(provider, now, inst)
        candidates = [c for c in (parsed, live) if c and c > now]
        if candidates:
            until = max(candidates)
            _LIMIT_RESET[title] = until
        elif parsed is not None:
            # Reset time already in the past (stale banner) -> window is open.
            _LIMIT_STATE.pop(title, None)
            return 0.0
        else:
            until = now + _LIMIT_FALLBACK
        _LIMIT_STATE[title] = until
        return until
    # No limit BANNER on screen — but the pane text alone isn't proof the window
    # is open. A session that runs out mid-turn usually exits and is rebooted
    # (drain's offline path) back to a FRESH idle prompt with no banner, and many
    # CLIs only reprint the limit after a submit. So consult the provider's own
    # meter, which is independent of whatever text is on the pane.
    if prev and now < prev:
        # Active hold: release early only if the meter says the window reopened.
        if srv._live_limit_reset(provider, now, inst) == 0.0:
            _LIMIT_STATE.pop(title, None)
            return 0.0
        return prev
    # No prior hold: arm one straight from the meter if a window is genuinely
    # exhausted (>= _LIMIT_EXHAUSTED_PCT used, reset still ahead), so the queue
    # holds instead of burning the queued prompt on a send that lands on the wall
    # while no banner happens to be visible. A meter that reads open — or is
    # unavailable (None) — leaves the queue free to send, exactly as before.
    live = srv._live_limit_reset(provider, now, inst)
    if live and live > now:
        _LIMIT_RESET[title] = live
        _LIMIT_STATE[title] = live
        return live
    _LIMIT_STATE.pop(title, None)
    return 0.0


def _send_queued_item(title: str, name: str, nxt: dict, rec: dict, now: float) -> bool:
    """Send one queued item to the agent and record it: pop/requeue in the
    store, disarm + stamp the drain record, and emit ``session.prompt_sent``.
    Shared by the idle send path and the usage-limit auto-resume path. Returns
    whether the send landed (False leaves the item in place to retry).

    The screen-evidence guard runs last, on a fresh capture: a dialog on
    screen holds the item whatever the activity said (its Enter would pick
    the highlighted option)."""
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is not None and _dialog_on_screen(inst, name):
        rec["idle_since"] = None
        return False
    # A ``say`` item asks for its spoken reply only now, as it goes in
    # (server._voice_say); a send that does not land takes the request back.
    say = inst is not None and nxt.get("say") is True
    text = nxt["text"]
    if not nxt.get("nohub") and _hub.has_code(text):
        # file:<id> codes (and the first hub:<id> ones) expand as the prompt
        # goes in (core.hub).
        text = srv._hub_expand(None, inst, text)[0]
    # The person's prompt.send guard hooks (core.user_guards): a deny has
    # already paused this queue (the item stays at its head, the reason is in
    # Settings → Guard hooks); a rewrite is typed, the item keeps the original.
    guarded = _user_guards.queued_prompt(title, inst, nxt, text)
    if guarded is None:
        rec["idle_since"] = None
        return False
    text = guarded
    # Written down BEFORE the keys go in: "being typed". A server that stops
    # between the keys and the record below finds the mark on its next start
    # and holds the item for the person (Send again / It arrived) instead of
    # typing it a second time. A mark that can't be written types nothing:
    # an item whose send can't be recorded would be typed again next pass.
    try:
        if (
            _prompt_queue.mark_unsure(title, nxt["id"], _prompt_queue.UNSURE_SENDING)
            is None
        ):
            return False  # removed between the peek and now
    except Exception as err:  # noqa: BLE001 — the queue file can't be written
        rec["idle_since"] = None
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "[MONITORING] queue for %s holds: can't record a send (%v)",
                title,
                err,
            )
        return False
    typed = srv._voice_say(inst, title, text) if say else text
    # A hand edit saved in the file view rides in front (core.hand_edits).
    typed, told_edits = _hand_edits.ride(title, typed)
    _send_outcome.reset()
    first = inst is not None and float(rec.get("sent_at") or 0.0) < _launched_at(
        inst, rec
    )
    if not srv._send_to_agent(name, typed, submit=True):
        _hand_edits.put_back(title, told_edits)
        if say:
            srv._voice_say_cancel(title)
        # Nothing was typed: an ordinary queued item again, retried later.
        try:
            _prompt_queue.clear_unsure(title, nxt["id"])
        except Exception:  # noqa: BLE001 — the mark holds it: safe either way
            pass
        return False
    # SENT: popped. UNCONFIRMED (the text never showed in the input box
    # before the Enter): KEPT in the queue, marked, and never typed again by
    # itself — a resend could run it twice. The queue waits on it until the
    # agent is seen working after it, its transcript shows it, or the person
    # answers (resolve_unsure); the row and Needs you say so meanwhile.
    outcome = _send_outcome.take()
    _send_outcome.record(title, outcome, "queue", nxt["text"])
    # A first prompt left sitting in the input box gets ONE more Enter (never
    # a retype): the CLI was still drawing when the first Enter landed.
    if first and _types_first_prompt(inst):
        _start_thread(_confirm_submitted, name, typed, getattr(inst, "Program", ""))
    if outcome == _send_outcome.UNCONFIRMED:
        try:
            _prompt_queue.mark_unsure(
                title, nxt["id"], _prompt_queue.UNSURE_UNCONFIRMED
            )
        except Exception:  # noqa: BLE001 — the "being typed" mark still holds it
            pass
        entry = _prompt_queue.get_state(title)
    else:
        entry = _prompt_queue.record_sent(title, nxt["id"])
    rec["armed"] = False
    rec["sent_at"] = now
    rec["sent_text"] = typed
    _took_off_on_prompt(title)
    _events.BUS.emit(
        "session.prompt_sent",
        session=title,
        data={
            "text": nxt["text"][:200],
            "remaining": len(entry["items"]),
            "loop": entry["loop"],
            "outcome": outcome,
        },
    )
    if log.ErrorLog is not None:
        try:
            log.ErrorLog.Printf(
                "[MONITORING] queue drained a prompt to %s (%d remaining)",
                title,
                len(entry["items"]),
            )
        except Exception:  # noqa: BLE001
            pass
    return True


def _squashed_tail(text: str, size: int = 40) -> str:
    return _send_outcome._squash(text or "")[-size:]


def _transcript_shows(inst, text: str) -> bool:
    """Whether ``inst``'s agent transcript has ``text`` as its newest prompt
    from the person (``BaseProvider.last_prompt_full``: a CLI whose
    transcript MindFlock reads; None from every other). The end of the text
    is compared, whitespace and box characters dropped: what was typed may
    carry a hand-edit note in front. Never raises."""
    try:
        got = _agent_state._session_last_prompt_full(inst)
    except Exception:  # noqa: BLE001
        return False
    tail = _squashed_tail(text)
    return bool(got) and len(tail) >= 8 and tail in _send_outcome._squash(got)


def _settle_unsure(title: str) -> bool:
    """Let go of ``title``'s unsure queue item when there is evidence it
    arrived: the agent was seen working after the mark
    (``agent_state.last_worked_at``), or its transcript's newest prompt is
    that text (:func:`_transcript_shows`; not for a looping queue, whose
    earlier copy of the same text proves nothing). Settled is sent:
    popped (re-appended when looping), and the record of the unconfirmed
    send is cleared. True when it settled one. Never raises."""
    try:
        item = _prompt_queue.unsure_item(title)
        if item is None:
            return False
        mark = item.get("unsure") or {}
        at = float(mark.get("at") or 0.0)
        worked = _agent_state.last_worked_at(title)
        arrived = worked is not None and worked > at
        if not arrived:
            st = _prompt_queue.get_state(title)
            inst = _server().ENGINE.instances.get(title)
            if inst is not None and not st["loop"]:
                arrived = _transcript_shows(inst, item["text"])
        if not arrived:
            return False
        _prompt_queue.record_sent(title, item["id"])
        _send_outcome.clear(title)
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "[MONITORING] queued prompt to %s confirmed after the send", title
            )
        _server()._emit_queue_changed(title)
        return True
    except Exception:  # noqa: BLE001
        return False


#: ``resolve_unsure``'s answers.
RESOLVE_AGAIN = "again"
RESOLVE_ARRIVED = "arrived"


def resolve_unsure(title: str, op: str, item_id: str = "", kept_id: str = "") -> dict:
    """A person's answer to a sentence that may not have reached ``title``'s
    agent — ``POST /api/instances/{title}/unsure/{op}``:

    * ``arrived`` — it did: a queue item is recorded as sent (popped, or
      re-appended when looping); a kept sentence is forgotten.
    * ``again`` — send it again: a queue item loses its mark and the drain
      types it in its turn (once: the send marks it again); a kept sentence
      goes into the queue (first in line behind the lines that carry the
      conversation on) and is forgotten once it is there.

    ``item_id`` names a queue item, ``kept_id`` a kept sentence; neither
    means the queue's unsure item. Returns ``{"ok": True, ...}`` or
    ``{"error": ...}`` (an unknown op or nothing to answer). Never raises."""
    if op not in (RESOLVE_AGAIN, RESOLVE_ARRIVED):
        return {"error": "unknown answer: say again or arrived"}
    try:
        if kept_id:
            rows = {k["id"]: k for k in _send_outcome.kept(title)}
            row = rows.get(kept_id)
            if row is None:
                return {"error": "nothing kept by that id"}
            if op == RESOLVE_AGAIN:
                try:
                    _prompt_queue.enqueue(
                        title,
                        row["text"],
                        index=0,
                        behind_carries=row["via"] != _send_outcome.VIA_FIRST_PROMPT,
                        person=row["via"] == _send_outcome.VIA_PERSON,
                        carries=row["via"] == _send_outcome.VIA_FIRST_PROMPT,
                    )
                except Exception as err:  # noqa: BLE001 — still kept: say why
                    return {"error": "couldn't queue it: %s" % err, "kept": True}
            _send_outcome.drop_kept(title, kept_id)
            _send_outcome.clear(title)
            _server()._emit_queue_changed(title)
            kick()
            return {"ok": True, "op": op, "kept_id": kept_id}
        item = None
        if item_id:
            item = next(
                (it for it in _prompt_queue.list_queue(title) if it["id"] == item_id),
                None,
            )
        else:
            item = _prompt_queue.unsure_item(title)
        if item is None:
            return {"error": "nothing waiting for an answer"}
        if op == RESOLVE_ARRIVED:
            _prompt_queue.record_sent(title, item["id"])
        else:
            _prompt_queue.clear_unsure(title, item["id"])
            # A fresh dwell: the drain types it on a settled idle turn.
            rec = _QUEUE_STATE.get(title)
            if rec is not None:
                rec["armed"] = True
                rec["idle_since"] = None
        _send_outcome.clear(title)
        _server()._emit_queue_changed(title)
        kick()
        return {"ok": True, "op": op, "item_id": item["id"]}
    except Exception as err:  # noqa: BLE001
        return {"error": str(err) or "couldn't answer"}


def _retry_kept(title: str) -> None:
    """A first prompt the queue refused when the session was made (core.
    session_create: its launch could not carry it): try the queue again
    each pass, first in line, and forget it once it is there. Never
    raises."""
    try:
        for row in _send_outcome.kept(title):
            if row.get("why") != _send_outcome.WHY_NOT_QUEUED:
                continue
            try:
                _prompt_queue.enqueue(title, row["text"], index=0, carries=True)
            except Exception:  # noqa: BLE001 — still refused: kept, shown
                return
            _send_outcome.drop_kept(title, row["id"])
            if log.ErrorLog is not None:
                log.ErrorLog.Printf(
                    "[MONITORING] the first prompt of %s is in its queue now",
                    title,
                )
            _server()._emit_queue_changed(title)
    except Exception:  # noqa: BLE001
        pass


def _launched_at(inst, rec: dict) -> float:
    """When ``inst``'s agent last started, as far as the drain knows: the
    session's creation, or a relaunch the drain (or note_launched) did."""
    return max(_created_epoch(inst), float(rec.get("rebooted_at") or 0.0))


def _provider_of(inst):
    try:
        return providers.resolve(getattr(inst, "Program", "") or "")
    except Exception:  # noqa: BLE001 — an unresolvable CLI declares nothing
        return None


def _types_first_prompt(inst) -> bool:
    """Whether ``inst``'s CLI takes no prompt at launch, so its first prompt
    reaches it through this queue, typed in."""
    prov = _provider_of(inst)
    if prov is None:
        return False
    try:
        spec = prov.launcher_spec()
    except Exception:  # noqa: BLE001
        return False
    if spec.prompt_arg:
        return False
    exe = os.path.basename((getattr(inst, "Program", "") or " ").split()[0]).lower()
    return exe not in ("bash", "sh", "zsh", "fish", "dash")


def _start_thread(fn, *args) -> None:
    """Run ``fn(*args)`` on a daemon thread (tests replace this)."""
    threading.Thread(target=fn, args=args, daemon=True).start()


def _draft_visible(provider, screen: str, sent: str) -> bool:
    """Whether ``screen`` still shows ``sent`` waiting in the input box.

    A provider that reads its own box (``input_holds``) answers exactly.
    Otherwise: the end of the sent text's last line (whitespace folded, at
    least 12 characters of it) on one of the screen's bottom 6 lines — where
    a CLI's input box sits. Short text is no evidence."""
    try:
        held = provider.input_holds(screen, sent) if provider is not None else None
    except Exception:  # noqa: BLE001
        held = None
    if held is not None:
        return bool(held)
    lines = [ln for ln in (sent or "").splitlines() if ln.strip()]
    if not lines:
        return False
    tail = " ".join(lines[-1].split())[-40:]
    if len(tail) < 12:
        return False
    bottom = [ln for ln in (screen or "").splitlines() if ln.strip()][-6:]
    return any(tail in " ".join(re.sub(r"[│┃|]", " ", ln).split()) for ln in bottom)


def _confirm_submitted(name: str, sent: str, program: str) -> None:
    """THE ONE ENTER RETRY for a first prompt typed into a CLI that takes none
    at launch. Its Enter can land before the CLI has absorbed the paste and do
    nothing, which leaves the whole task sitting in the input box until a
    person presses Enter. So: a moment after the send, if the draft is still
    in the box and the screen then stays exactly the same (a CLI that took
    the prompt redraws: a spinner, the reply), press Enter once more. Never a
    second time, never into a dialog, never raises."""
    try:
        provider = providers.resolve(program or "")
    except Exception:  # noqa: BLE001
        provider = None
    try:
        time.sleep(_FIRST_PROMPT_CHECK_AFTER)
        first, err = _agent_io.capture_screen(name)
        if err is not None or not first or not _draft_visible(provider, first, sent):
            return
        time.sleep(_FIRST_PROMPT_STILL_FOR)
        again, err = _agent_io.capture_screen(name)
        if err is not None or again != first:
            return
        probe = getattr(provider, "dialog_on_screen", None)
        if callable(probe) and probe(again):
            return
        _server()._send_to_agent(name, "", submit=True)
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "[MONITORING] first prompt to %s was still in its input box; "
                "pressed Enter once more",
                name,
            )
    except Exception:  # noqa: BLE001 — a retry is best-effort
        pass


def _took_off_on_prompt(title: str) -> None:
    """A prompt was typed into ``title`` (the queue's drain, the mailbox lane
    behind MCP ``send_message``): its ready chain waiting on the next prompt
    takes off after the turn (``flight_driver.on_prompt``; docs/flights.md
    "Round 19"). Never raises."""
    try:
        from backend.web.core import flight_driver as _flight_driver

        _flight_driver.on_prompt(title)
    except Exception:  # noqa: BLE001 — a send never fails on a flight
        pass


def _dialog_on_screen(inst, name: str) -> bool:
    """THE SCREEN-EVIDENCE GUARD every automated typer checks right before it
    types: whether tmux session ``name``'s visible screen shows a live dialog,
    by the session's provider (``BaseProvider.dialog_on_screen``: a parse, or
    its waiting/trust phrases in the bottom lines).

    Screen evidence beats the activity reading. The reading is assembled
    from hook markers a background sub-agent can rewrite while its
    permission prompt is up, and the live E2E run lost exactly that race:
    the orchestrator read idle for 15 s with a sub-agent's ``answer_prompt``
    dialog on screen, the mailbox lane typed a worker's result into it, and
    the line's Enter approved the dialog (defect F). One ``capture-pane``;
    a True answer HOLDS the text for a later pass, never drops it.

    A capture that fails is no evidence either way (False): the session is
    gone or tmux is down, and the typer's own send fails on its own."""
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
    except Exception:  # noqa: BLE001 — an unresolvable CLI: the patterns are gone
        return False
    text, err = _agent_io.capture_screen(name)
    if err is not None or not text:
        return False
    probe = getattr(provider, "dialog_on_screen", None)
    try:
        return bool(probe(text)) if callable(probe) else False
    except Exception:  # noqa: BLE001 — evidence we can't read is no evidence
        return False


def _typing_held(inst, title: str) -> bool:
    """The session-level gates every automatic typer obeys (the prompt-queue
    drain and the mailbox delivery lane): not started / paused, over budget,
    or the worktree's setup pass still running or failed. An instance whose
    state cannot be read counts as held."""
    try:
        if not inst.Started() or inst.Status == session.Paused:
            return True
    except Exception:  # noqa: BLE001
        return True
    if _server()._budget_locked(title):
        return True  # over budget — hold until the user raises it
    # O2: hold while the worktree's setup pass is running or failed — the deps
    # the prompt needs aren't there yet (the held initial prompt from create
    # lands in the queue too, so it can't get lost: #2847).
    try:
        _wt = inst.GetWorktreePath()
    except Exception:  # noqa: BLE001
        _wt = ""
    if _wt:
        # Only a setup that holds: the automatic part of the recipe (deps,
        # pin files) runs beside the agent and never holds (hold: false).
        if _wt_setup.holds_prompts(_wt_setup.setup_status(_wt)):
            return True
    return False


def _idle_settled(rec: dict, title: str, now: float, since: float = 0.0) -> bool:
    """Whether ``title``'s idle reading has PERSISTED long enough to type into.

    ``rec["idle_since"]`` is the caller's dwell timer (the caller clears it on
    any non-idle reading). The first idle sighting only starts it; after that
    the settle is tiered by the reading's source — see _QUEUE_IDLE_SETTLE.
    ``since`` restarts a dwell that began at or before it: something else
    typed into the session then, so "idle ever since" is no longer known."""
    if rec.get("idle_since") is None or rec["idle_since"] <= since:
        rec["idle_since"] = now
        return False
    settle = (
        _QUEUE_IDLE_SETTLE_MARKER
        if _agent_state.reading_is_authoritative(title, "idle")
        else _QUEUE_IDLE_SETTLE
    )
    return now - rec["idle_since"] >= settle


# --- Waiting on workers ------------------------------------------------------ #
# An orchestrator that spawned workers is not idle while they run, whatever its
# own pane says. Its turn routinely ENDS while it waits: the MCP instructions
# offer "wait_for_session … or end your turn (reports are typed in)", and Claude
# Code moves a long-blocking MCP call (wait_for_session runs up to 25 min) to
# the BACKGROUND after ~2 min and ends the turn — the Stop hook writes "idle"
# and the drain used to type the next queued prompt into the middle of the
# orchestration (observed 2026-11-03: wait moved to background 15:40:38, Stop
# 15:40:40, queued prompt typed 15:40:46 with the worker still running). So the
# queue HOLDS (see docs/queue-waits-on-workers.md) while:
#
# * a live child is unfinished — working; its task still waiting in its own
#   queue (starting); held by its worker order while a sibling runs; or idle
#   WITHOUT having reported, for at most _QUEUE_WORKER_IDLE_ESCAPE;
# * a child reported less than _QUEUE_WORKER_GRACE ago (the orchestrator's
#   reaction — a background wait's notification — goes first);
# * a worker's report (a ``result``) or a child's message is still pending in
#   its mailbox — the mailbox lane types it before the queue's next prompt
#   (_queue_wants_turn yields while this hold stands);
# * the session is long-polling its own inbox (wait_for_message).
#
# A child is FINISHED when it reported (done / blocked / failed) since the
# orchestrator last messaged it, or it is gone, closed, paused, offline,
# usage-limited, or on a dialog (clarify — a person or the orchestrator has to
# act; holding the queue behind it helps no one). One hold episode is capped at
# _QUEUE_WORKER_HOLD_MAX: past it the queue drains as before until the hold
# clears and a new one begins. Every input is a cached read (the activity memo
# the 4 s state tick keeps, the mailbox's cached file, the queue store) — no
# probes, and a session with no children and no mail pays a dict scan.
_QUEUE_WORKER_IDLE_ESCAPE = 300.0  # unreported child idle this long no longer holds
_QUEUE_WORKER_GRACE = 30.0  # after a child's report, the orchestrator's turn first
_QUEUE_WORKER_HOLD_MAX = 3 * 3600.0  # one hold episode, at most
#: title -> {"since": epoch the current hold began, "key": what it waits on}
_WORKER_HOLD: Dict[str, dict] = {}
#: title -> {"since", "reason"}: a queued prompt's relaunch the launch gate
#: turned away because its own queue is full (core.launch_gate.QueueFull). The
#: prompt stays queued and the drain asks again each pass; the reason is the
#: row's ``queue.waiting`` (and ``session.queue_changed``'s ``data.waiting``)
#: until the relaunch gets in, the agent is back, or the queue empties.
_GATE_FULL: Dict[str, dict] = {}


def _created_epoch(inst) -> float:
    created = getattr(inst, "CreatedAt", None)
    try:
        return float(created.timestamp()) if created is not None else 0.0
    except Exception:  # noqa: BLE001 — unknown reads as "long ago"
        return 0.0


def _last_dispatch(parent: str, child: str) -> float:
    """Epoch of the newest message ``parent`` left in ``child``'s box (0.0 =
    none): a report older than it answers an earlier ask."""
    try:
        got = _mailbox.fetch(child, unread_only=False, sender=parent, limit=1)
        msgs = got.get("messages") or []
        return float(msgs[-1].get("ts") or 0.0) if msgs else 0.0
    except Exception:  # noqa: BLE001 — unreadable: no later ask is known
        return 0.0


def _child_out(srv, instances, parent: str, child: str, now: float):
    """Why live ``child`` still holds ``parent``'s queue → ``(why, report_ts)``
    with ``why`` one of ``working`` / ``starting`` / ``idle`` / ``queued``
    (held by its worker order) or None when it is finished; ``report_ts`` is
    its newest report to ``parent`` (0.0 = none)."""
    from backend.web.core import thread as _thread

    inst = instances.get(child)
    if inst is None:
        return None, 0.0
    try:
        if inst.Status == session.Paused:
            return None, 0.0
        started = bool(inst.Started())
    except Exception:  # noqa: BLE001 — unreadable state: not ours to wait on
        return None, 0.0
    try:
        rep = _thread.last_report(instances, child)
    except Exception:  # noqa: BLE001
        rep = None
    rep_ts = float((rep or {}).get("ts") or 0.0)
    reported = bool(rep) and rep_ts >= _last_dispatch(parent, child)
    if reported:
        return None, rep_ts
    cq = _prompt_queue.get_state(child)
    if cq.get("held"):
        return "queued", rep_ts
    try:
        if srv._session_limited_until(child) > now:
            return None, rep_ts
    except Exception:  # noqa: BLE001
        pass
    memo = _agent_state._ACTIVITY_CACHE.get(child) or {}
    reading = memo.get("reported")
    if reading == "working":
        return "working", rep_ts
    if reading == "offline" and _launch_gate.waiting(child) is not None:
        # Its agent waits for memory to start (a held worker whose turn
        # came, a queued relaunch): it still owes its parent the work.
        return "queued", rep_ts
    if reading in ("clarify", "limit", "offline"):
        return None, rep_ts
    if cq.get("enabled") and cq.get("items"):
        return "starting", rep_ts  # its task still waits to be typed in
    created = _created_epoch(inst)
    try:
        since = float(memo.get("state_since") or 0.0)
    except (TypeError, ValueError):
        since = 0.0
    if reading is None or not started:
        base, why = created, "starting"
    else:
        base, why = max(since, created), "idle"
    if now - base < _QUEUE_WORKER_IDLE_ESCAPE:
        return why, rep_ts
    return None, rep_ts  # stuck or abandoned: the escape


def _pending_from_workers(title: str, children) -> int:
    """Messages still to be TYPED into ``title`` that come from its workers:
    any ``result`` (reports go to a parent by construction) or anything a
    live child sent."""
    try:
        got = _mailbox.fetch(title, unread_only=True, limit=200)
    except Exception:  # noqa: BLE001
        return 0
    kids = set(children)
    return sum(
        1
        for m in got.get("messages") or []
        if m.get("state") == "pending"
        and (m.get("kind") == "result" or m.get("from") in kids)
    )


def _hold_reason(title: str, now: float) -> Optional[dict]:
    """What ``title``'s queue is waiting on before it may send, uncapped:
    ``{"workers": {child: why}, "mail": n, "inbox_wait": bool}``, or None."""
    from backend.web.core import lineage as _lineage

    srv = _server()
    instances = dict(srv.ENGINE.instances)
    children = _lineage.children_of(instances, title)
    workers: Dict[str, str] = {}
    queued: Dict[str, str] = {}
    for child in children:
        why, rep_ts = _child_out(srv, instances, title, child, now)
        if why == "queued":
            queued[child] = why
        elif why:
            workers[child] = why
        elif rep_ts and now - rep_ts < _QUEUE_WORKER_GRACE:
            workers[child] = "reported"
    if workers:
        # A worker held by its order runs once a sibling finishes — waiting on
        # it only means something while one is still out. Held behind a
        # STOPPED sibling it waits on a person, not on time.
        workers.update(queued)
    mail = _pending_from_workers(title, children)
    inbox_wait = bool(_mailbox.waiter_active(title, now))
    if not workers and not mail and not inbox_wait:
        return None
    return {"workers": workers, "mail": mail, "inbox_wait": inbox_wait}


def queue_hold(title: str, now: Optional[float] = None) -> Optional[dict]:
    """Why ``title``'s queue is holding for its workers right now, or None:
    :func:`_hold_reason` plus ``since`` (when this hold began), with the
    episode cap applied — past :data:`_QUEUE_WORKER_HOLD_MAX` it answers None
    so the queue drains again. Read-only; never raises (API-ready: the queue
    route can show "waiting on N workers" from it)."""
    now = time.time() if now is None else now
    try:
        reason = _hold_reason(title, now)
    except Exception:  # noqa: BLE001 — a broken read never stalls the queue
        return None
    if reason is None:
        return None
    since = float((_WORKER_HOLD.get(title) or {}).get("since") or now)
    if now - since >= _QUEUE_WORKER_HOLD_MAX:
        return None
    reason["since"] = since
    return reason


def _hold_words(reason: Optional[dict]) -> str:
    """One line for the log and the event: "waiting on 2 workers (a, b)"."""
    if not reason:
        return ""
    parts = []
    workers = reason.get("workers") or {}
    if workers:
        names = ", ".join(sorted(workers))
        parts.append(
            "waiting on %d worker%s (%s)"
            % (len(workers), "" if len(workers) == 1 else "s", names)
        )
    if reason.get("mail"):
        n = int(reason["mail"])
        parts.append("%d worker message%s to type first" % (n, "" if n == 1 else "s"))
    if reason.get("inbox_wait"):
        parts.append("waiting on its inbox")
    return "; ".join(parts)


def _track_hold(title: str, now: float) -> Optional[dict]:
    """The drain's view of the hold: start/extend/end the episode in
    :data:`_WORKER_HOLD`, announce a change on ``session.queue_changed``
    (``data.waiting_on`` — the UI's queue badge already listens), and return
    the CAPPED hold (None = send as usual)."""
    try:
        raw = _hold_reason(title, now)
    except Exception:  # noqa: BLE001
        raw = None
    prev = _WORKER_HOLD.get(title)
    if raw is None:
        if prev is not None:
            _WORKER_HOLD.pop(title, None)
            _announce_hold(title, None)
        return None
    key = (
        tuple(sorted((raw.get("workers") or {}).items())),
        bool(raw.get("mail")),
        bool(raw.get("inbox_wait")),
    )
    if prev is None:
        prev = _WORKER_HOLD[title] = {"since": now, "key": key}
        _announce_hold(title, dict(raw, since=now))
    elif prev.get("key") != key:
        prev["key"] = key
        _announce_hold(title, dict(raw, since=prev.get("since") or now))
    since = float(prev.get("since") or now)
    if now - since >= _QUEUE_WORKER_HOLD_MAX:
        return None  # the cap: drain as usual until this hold clears
    return dict(raw, since=since)


def _announce_hold(title: str, reason: Optional[dict]) -> None:
    """Emit the hold's start/change/end. Never raises."""
    try:
        st = _prompt_queue.get_state(title)
        _events.BUS.emit(
            "session.queue_changed",
            session=title,
            data={
                "pending": len(st["items"]),
                "enabled": st["enabled"],
                "loop": st["loop"],
                "waiting_on": sorted((reason or {}).get("workers") or {}),
                "waiting": _hold_words(reason),
            },
        )
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "[MONITORING] queue for %s %s",
                title,
                ("holds: " + _hold_words(reason)) if reason else "released",
            )
    except Exception:  # noqa: BLE001
        pass


def gate_full_reason(title: str) -> str:
    """Why ``title``'s queue waits: "Waits for memory" (or "Waits for CPU")
    while ladder step 4 holds it (core.turn_pause), else why its queued prompt can't relaunch
    its agent because the launch gate's queue is full, else why a session at
    its account's limit waits (core.limit_switch: "Waits for Personal's
    limit to reset at 3:40 pm.") — "" when nothing holds it. A dict read."""
    paused = _turn_pause.waiting(title)
    if paused is not None:
        return str(paused.get("label") or _turn_pause.LABEL)
    rec = _GATE_FULL.get(title)
    if rec:
        return str(rec.get("reason") or "")
    return _limit_switch.waiting_line(title)


def wait_why(title: str) -> str:
    """The queue's wait reason as a word for clients: ``"memory"`` or
    ``"cpu"`` while ladder step 4 holds it (core.turn_pause), else "". A
    dict read."""
    paused = _turn_pause.waiting(title)
    if paused is not None:
        return str(paused.get("why") or _turn_pause.REASON)
    return ""


def wait_since(title: str) -> Optional[float]:
    """When ``title`` began waiting while ladder step 4 holds it
    (core.turn_pause; kept across a restart), else None: the row's
    ``queue.waits_since``, so a screen can count the wait by itself."""
    paused = _turn_pause.waiting(title)
    return float(paused["since"]) if paused else None


#: title -> when ladder step 4 (core.turn_pause) began holding its queue;
#: the drain announces the start and the end once each.
_MEM_HOLD: Dict[str, float] = {}


def _continue_line(item: dict) -> bool:
    """An item that carries the conversation on (its ``carries`` flag, set
    where the item was made: the account switch's continue line, a revived
    or faulted turn's continue line, a moved session's first line, a new
    session's first task prompt; core.prompt_queue.enqueue). Never read from
    the text. An item stored without the flag (from before it existed)
    counts as not carrying."""
    return item.get("carries") is True


def _person_pick(title: str) -> Optional[dict]:
    """While new turns are paused: the item a person's own queued ``/send``
    (``person``) lets go now, or None when the queue holds none. That is the
    first ``person`` item, past the automatic ones ahead of it, which keep
    their order and go after the release, once each. The items ahead of it
    that carry the conversation on (:func:`_continue_line`) go first, one
    per settled turn, in their order: the person's text must not land in a
    conversation that has not been carried on yet."""
    st = _prompt_queue.get_state(title)
    if not st["enabled"]:
        return None
    items = st["items"]
    at = next((i for i, it in enumerate(items) if it.get("person")), -1)
    if at < 0:
        return None
    ahead = next((it for it in items[:at] if _continue_line(it)), None)
    return ahead or items[at]


def _next_to_send(title: str, now: float) -> Optional[dict]:
    """The item the drain sends next: the head, except while new turns are
    paused (core.turn_pause), when a person's queued item goes first
    (:func:`_person_pick`). Outside a pause the order is the queue's."""
    nxt = _prompt_queue.peek_next(title)
    if nxt is None or nxt.get("person") or not _turn_pause.engaged(now):
        return nxt
    return _person_pick(title) or nxt


def _memory_waits(title: str, now: float) -> bool:
    """Ladder step 4 (core.turn_pause): whether ``title``'s queue must wait
    for memory instead of starting the next turn by itself. A person's own
    queued ``/send`` (``person``) never waits: a person typing is never
    held. At the head it goes as always; further back, it goes past the
    automatic items while the pause stands (:func:`_next_to_send` picks it).
    The hold's start and end are announced once each
    (``session.queue_changed`` ``data.waiting`` "Waits for memory")."""
    nxt = _prompt_queue.peek_next(title)
    if nxt and nxt.get("person"):
        _clear_memory_hold(title)
        return False
    if _turn_pause.engaged(now) and _person_pick(title) is not None:
        _clear_memory_hold(title)
        return False
    if not _turn_pause.hold(title, "queue", now):
        _clear_memory_hold(title)
        return False
    if title not in _MEM_HOLD:
        _MEM_HOLD[title] = now
        label = gate_full_reason(title) or _turn_pause.LABEL
        if log.ErrorLog is not None:
            log.ErrorLog.Printf(
                "[MONITORING] queue for %s holds: %s (pause new turns)",
                title,
                label,
            )
        _announce_waiting(title, label)
    return True


def _clear_memory_hold(title: str) -> None:
    if _MEM_HOLD.pop(title, None) is not None:
        _turn_pause.forget(title, "queue")
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("[MONITORING] queue for %s released (memory)", title)
        _announce_waiting(title, gate_full_reason(title))


def _note_gate_full(title: str, err: Exception) -> None:
    """The launch gate turned the relaunch away (its queue is full): keep the
    prompt queued, and say so once — one log line and one
    ``session.queue_changed`` per episode, not one per drain pass."""
    if title in _GATE_FULL:
        return
    reason = "can't relaunch the agent yet: %s" % (
        str(err) or "the launch queue is full"
    )
    _GATE_FULL[title] = {"since": time.time(), "reason": reason}
    if log.ErrorLog is not None:
        log.ErrorLog.Printf("[MONITORING] queue for %s holds: %s", title, reason)
    _announce_waiting(title, reason)


def _clear_gate_full(title: str) -> None:
    if _GATE_FULL.pop(title, None) is not None:
        _announce_waiting(title, "")


def _announce_waiting(title: str, waiting: str) -> None:
    """``session.queue_changed`` with ``data.waiting`` (like a worker hold's).
    Never raises."""
    try:
        st = _prompt_queue.get_state(title)
        _events.BUS.emit(
            "session.queue_changed",
            session=title,
            data={
                "pending": len(st["items"]),
                "enabled": st["enabled"],
                "loop": st["loop"],
                "waiting": waiting,
            },
        )
    except Exception:  # noqa: BLE001
        pass


def _send_consumed(inst, title: str, rec: dict) -> bool:
    """Evidence that the drain's last send into ``title`` (``rec["sent_at"]``,
    ``rec["sent_text"]``) was taken by the agent although the drain never read
    ``working`` after it. Asked only with the session idle and SETTLED, so a
    turn that is merely slow to start has had its chance to show. Either:

    * the agent was corroborated working after the send
      (``agent_state.last_worked_at`` — the unspent twin of ``worked_at``: a
      turn short enough to start and end between two drain polls is still
      seen by the 4s tickers, which may announce it and spend ``worked_at``
      before the drain looks); or
    * the input box no longer holds the sent text — the CLI submitted it and
      handled it locally (``/clear``, ``/model``: no hook fires, no turn
      starts). One screen capture, only for a provider that can read its box
      (``BaseProvider.input_holds``); only an EMPTY box counts, or one that
      holds nothing but the CLI's suggestion (``input_draft``): a human's
      draft proves nothing.

    False when neither holds; the caller's _QUEUE_REARM_IDLE fallback still
    applies. Never raises."""
    sent_at = float(rec.get("sent_at") or 0.0)
    worked = _agent_state.last_worked_at(title)
    if worked is not None and worked > sent_at:
        return True
    text = rec.get("sent_text")
    if not text:
        return False
    try:
        from backend.providers.base import BaseProvider

        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if type(provider).input_holds is BaseProvider.input_holds:
            return False  # can't read its box: don't pay for a capture
        name = tmux.to_mindflock_tmux_name(title)
        screen, err = _agent_io.capture_screen(name)
        if err is not None or not screen:
            return False
        holds = provider.input_holds(screen, text)
        if holds is None and provider.reads_input_box():
            # Words in the box, but not ours: the CLI's own grey suggestion
            # for the next prompt means it is empty. Told by its colour.
            screen, err = _agent_io.capture_screen(name, colors=True)
            return err is None and provider.input_draft(screen or "") is False
        return holds is False
    except Exception:  # noqa: BLE001 — no evidence: the fallback re-arms
        return False


def _drain_one_queue(title: str) -> None:
    """One drain decision for a single session. Never raises."""
    srv = _server()
    st = _prompt_queue.get_state(title)
    # A sentence MindFlock may already have typed holds the queue (core.
    # prompt_queue ``unsure``); evidence that it arrived lets it go.
    if any(it.get("unsure") for it in st["items"]) and _settle_unsure(title):
        st = _prompt_queue.get_state(title)
    # "held": parked by its worker order — only the order loop releases it
    # (after its fence lands), even when someone switched the queue on.
    if not st["enabled"] or not st["items"] or st.get("held"):
        _clear_gate_full(title)
        _clear_memory_hold(title)
        return
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return
    if _typing_held(inst, title):
        return
    # Moving between devices (core.input_hold): its prompts wait, untouched
    # (no relaunch, no send), until the move ends.
    if _input_hold.reason(title):
        return
    # Switching to another account at a limit (core.limit_switch): its
    # continue line goes first; the queue resumes after it.
    if _limit_switch.in_flight(title):
        return
    rec = _QUEUE_STATE.setdefault(
        title,
        {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None},
    )
    now = time.time()
    # Deliberately UNCACHED: a memoized "idle" from before the last send could
    # double-feed a prompt inside the memo window. The probes are per queued
    # session only, on the 5s drain cadence.
    activity = srv._agent_activity(inst, title)
    if activity != "offline":
        _clear_gate_full(title)  # the agent is back: nothing to relaunch
    if activity == "working":
        rec["armed"] = True  # agent picked the last prompt up; ok to send again
        rec["idle_since"] = None  # not parked — reset the idle-dwell timer
        return
    if activity == "clarify":
        rec["idle_since"] = None
        return  # waiting on a human — never override a confirmation prompt
    if activity == "limit":
        # A usage-limit banner/menu is on screen. Unlike 'clarify' (a human gate
        # we never override) the queue should ride the window out and resume on
        # its own: hold while the limit is closed, and the moment it reopens send
        # a single Esc to drop the lingering limit menu — the CLI leaves it up
        # until a key is pressed — then submit the next prompt so it lands on a
        # clean input instead of selecting a menu entry.
        rec["idle_since"] = None
        name, err = srv._ensure_agent_session(inst, title)
        if err is not None:
            return
        # The window first: a 'limit' reading whose window is in fact open
        # (the newest notice is "Now using usage credits", the meter shows
        # headroom, the reset passed) is delivered to below — wait_for_limit
        # decides only what happens while a limit really holds. Asked after
        # it, a credits screen switched the queue off and parked a spawned
        # worker's task until someone noticed.
        if srv._refresh_limit_state(inst, title, name) > now:
            if not st.get("wait_for_limit", True) and st["enabled"]:
                # Not waiting it out: stop the queue so it sits until the
                # user resumes by hand (mirrors the idle-path limit gate).
                _prompt_queue.set_flags(title, enabled=False)
                srv._emit_queue_changed(title)
            return  # still limited — hold; the UI shows the reset countdown
        # The window reopened, but memory stays critical (core.turn_pause):
        # the next turn waits; the menu stays up until it goes in.
        if _memory_waits(title, now):
            return
        # Window reopened (parsed reset passed / live meter shows headroom) but
        # activity=='limit' means the menu is still on the pane this very tick.
        # Gate the escape+send on ``armed`` exactly like the idle path: send at
        # most once, then wait for the agent to actually pick the prompt up (it
        # transitions to 'working', which re-arms) before sending again. Without
        # this a menu that doesn't clear on the first Esc — or a live meter that
        # lags the real reset — would let every 5s pass pop and burn another
        # queued prompt into the limit screen. A send that never took re-arms
        # after _QUEUE_REARM_IDLE so a stuck menu still gets a bounded retry.
        if (
            not rec.get("armed", True)
            and now - rec.get("sent_at", 0.0) >= _QUEUE_REARM_IDLE
        ):
            rec["armed"] = True
        if (
            not rec.get("armed", True)
            or now - rec.get("sent_at", 0.0) < _QUEUE_SEND_COOLDOWN
        ):
            return
        nxt = _next_to_send(title, now)
        if not nxt:
            return
        # A reset frees many sessions at once: they carry on a few at a
        # time (core.limit_holds), and once each across a restart.
        if not _limit_holds.may_start(title, now, after_limit=True):
            return
        srv._send_escape_to_agent(name)  # single Esc to leave the limit menu
        time.sleep(0.15)  # let the CLI redraw its prompt before we type
        if _send_queued_item(title, name, nxt, rec, now):
            _limit_holds.started(title, now, after_limit=True)
        return
    if activity == "offline":
        # Agent tmux is gone though the session is live — reboot (resume) it,
        # rate-limited, and send on a later idle tick.
        rec["idle_since"] = None
        if _start_guard.owns(title):
            # It could not START (core.start_guard): the guard relaunches it
            # after a probe of the failing file, or the person does. Its
            # prompts wait here, untouched, for the agent that does start.
            return
        # A relaunch that FAILED is rate-limited too (``reboot_tried_at``),
        # not retried every pass.
        last = max(rec.get("rebooted_at", 0.0), rec.get("reboot_tried_at", 0.0))
        if now - last < _QUEUE_REBOOT_COOLDOWN:
            return
        if _launch_gate.waiting(title) is not None:
            return  # already waiting for memory (core.launch_gate)
        if _sleep.boot_asleep(title):
            # Asleep since the computer was turned off (core.sleep
            # REASON_SHUTDOWN): only a person wakes it. Its prompts stay
            # parked until then — a boot starting agents off their queues
            # would be revive-on-start by the back door.
            return
        # Memory stays critical (core.turn_pause): relaunching the agent
        # only to type into it is a new turn — it waits, nothing launched.
        if _memory_waits(title, now):
            return
        # Nobody asked for this launch, so it asks the launch gate first
        # (memory, agents still warming up, the live cap). On wait it joins
        # the gate's queue, and the queue relaunches it. A held session
        # (core.held) is refused by _ensure_agent_session anyway, so it never
        # takes a queue place.
        gated = False
        if not _held.is_held(title):
            try:
                queued = _launch_gate.gate_auto(
                    title,
                    lambda: _queue_relaunch(title, rec),
                    kind="queued prompt",
                    source="prompt queue",
                    args={},
                    intent=_spawn_intent.QUEUE,
                )
            except _launch_gate.QueueFull as err:
                # The prompt stays queued; the row says why (queue.waiting).
                _note_gate_full(title, err)
                return
            _clear_gate_full(title)
            if queued is not None:
                return
            gated = True
        rec["reboot_tried_at"] = now
        if _queue_relaunch(title, rec, inst) is not None and gated:
            # The gate noted it as starting: take that back, or it reads as
            # an agent warming up (and holds the stagger) for nothing.
            _launch_gate.unnote_start(title)
        return
    # activity == "idle": the CLI's idle signal (Claude `agents --json` / Stop hook,
    # Codex Stop hook) flips the instant a turn ends and _agent_activity trusts it at
    # any age — so require idle to PERSIST for _QUEUE_IDLE_SETTLE before the first send.
    # This absorbs a transient Stop between turns / the brief lull before the next
    # working marker, which otherwise let the drain fire a prompt prematurely.
    # A CLI we just woke that already shows its provider's own ready sign
    # needs neither wait: the boot grace and the idle dwell below are the
    # fallback for a CLI that has none, or has not drawn it yet.
    woke_ready = _woke_ready(inst, title, rec, now)
    if now - rec.get("rebooted_at", 0.0) < _QUEUE_BOOT_GRACE and not woke_ready:
        return  # we only just relaunched it; let the CLI draw its prompt
    # An orchestrator waiting on its workers is not idle, whatever its pane
    # says (see "Waiting on workers" above). The dwell restarts when the hold
    # lifts, so the orchestrator's own turn on the reports settles first.
    if _track_hold(title, now) is not None:
        rec["idle_since"] = None
        return
    # A mailbox delivery typed into this session restarts the dwell too.
    mail_sent = (_MAIL_STATE.get(title) or {}).get("sent_at", 0.0)
    if not woke_ready and not _idle_settled(rec, title, now, since=mail_sent):
        return
    # A send the drain never SAW picked up leaves ``armed`` False with no
    # "working" reading coming. Two ways that happens while the send was in
    # fact consumed — a turn that started and ended between two 5s polls, and
    # a slash command the CLI handled locally (no hook, no turn) — re-arm as
    # soon as the evidence says so (_send_consumed). The third — the send
    # landed on a usage-limit screen and was never taken — has no evidence to
    # offer: an agent still idle _QUEUE_REARM_IDLE after it clearly isn't
    # going to pick it up, so re-arm then and let the next pass (behind the
    # usage-limit gate below) retry.
    if not rec.get("armed", True) and (
        now - rec.get("sent_at", 0.0) >= _QUEUE_REARM_IDLE
        or _send_consumed(inst, title, rec)
    ):
        rec["armed"] = True
    # send the next prompt if armed + past the send cooldown (which counts a
    # mailbox delivery as a send: two typers, one keyboard).
    if (
        not rec.get("armed", True)
        or now - rec.get("sent_at", 0.0) < _QUEUE_SEND_COOLDOWN
        or now - mail_sent < _QUEUE_SEND_COOLDOWN
    ):
        return
    # Loop timer: with loop on and an interval set, only send every N minutes
    # (a timed self-improving cycle). The first send is immediate (last_sent 0).
    interval = int(st.get("loop_interval") or 0)
    if st["loop"] and interval > 0:
        last = st.get("last_sent") or 0.0
        if last and now - last < interval * 60:
            return
    nxt = _prompt_queue.peek_next(title)
    if not nxt:
        return
    name, err = srv._ensure_agent_session(inst, title)
    if err is not None:
        return
    # Never type into a bare shell: a provisioned launcher that dropped to
    # ``bash -i`` (or a shell/wrapper program) reads idle under the bare-shell
    # rule, and the prompt — plus Enter — would run as commands. The looser
    # test (no ``program``): a queued prompt is the user's own text, and a
    # positive name match that missed some CLI would stall the queue for good.
    if not _pane_holds_agent(name):
        rec["idle_since"] = None
        return
    # Ready gate: a provider that declares its input box (``[launch]
    # ready_pattern``, what the provisioned seeder waits for) is typed into
    # only once that box is on screen — bounded, so a CLI that redrew its box
    # never stalls the queue for good (_ready_for_prompt).
    if not _ready_for_prompt(inst, name, rec, now):
        return
    # A person's unsent words in the box go first: typing now would send
    # them, unfinished, with this prompt on the end.
    if _half_written(inst, title, name):
        return
    # Usage-limit gate: if the pane shows a limit that hasn't reset yet, either
    # hold (wait_for_limit on — the UI shows the countdown and a later pass sends
    # once the window reopens) or stop the queue (wait_for_limit off — flip
    # auto-run off so it sits until the user resumes it by hand).
    if srv._refresh_limit_state(inst, title, name) > now:
        if not st.get("wait_for_limit", True) and st["enabled"]:
            _prompt_queue.set_flags(title, enabled=False)
            srv._emit_queue_changed(title)
        return
    # Ladder step 4 (core.turn_pause): its turn is over and memory stays
    # critical — the next prompt waits, in place, until memory eases; a
    # person's own queued prompt goes past the automatic ones meanwhile.
    if _memory_waits(title, now):
        return
    # The first send after a hold ended is paced (core.limit_holds).
    if not _limit_holds.may_start(title, now):
        return
    if _send_queued_item(title, name, _next_to_send(title, now) or nxt, rec, now):
        _limit_holds.started(title, now)


def _woke_ready(inst, title: str, rec: dict, now: float) -> bool:
    """Whether a session the queue WOKE (``rebooted_at``: a relaunch here or
    :func:`note_launched`), with nothing typed into it since, already shows
    its provider's own ready sign (:func:`send_outcome.takes_prompt`: its
    input box drawn and empty, on a fresh capture). Then the first queued
    prompt goes now instead of after :data:`_QUEUE_BOOT_GRACE` and
    :data:`_QUEUE_IDLE_SETTLE` (42 to 45 s from send to typed for a sleeping
    session, measured with a real agent): a CLI that has drawn its input box
    and was given no prompt is in no turn a Stop could flicker out of.

    False — the caps decide, as before — for a provider with no sign (no
    pattern, no box reader: the driver never guesses one), a screen that
    can't be read, a sign not shown yet, a session typed into since, or a
    wake older than both caps together. Never raises."""
    try:
        woke = float(rec.get("rebooted_at") or 0.0)
        if woke <= 0.0 or float(rec.get("sent_at") or 0.0) >= woke:
            return False
        if now - woke >= _QUEUE_BOOT_GRACE + _QUEUE_IDLE_SETTLE:
            return False
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        name = tmux.to_mindflock_tmux_name(title)
        return _send_outcome.takes_prompt(provider, name) is True
    except Exception:  # noqa: BLE001
        return False


def _ready_for_prompt(inst, name: str, rec: dict, now: float) -> bool:
    """THE READY GATE: whether the agent's input box is up and empty, by its
    provider's own signs (:func:`send_outcome.takes_prompt`: its ``[launch]
    ready_pattern``, its box reader). True when no sign can tell (none
    declared, or a screen that can't be read: no evidence holds nothing),
    the box shows, the launch is known and older than
    :data:`_QUEUE_READY_WAIT` (the box is long drawn; a mismatch then says
    nothing), or the box has not shown for that long of otherwise-ready
    passes: late, never dropped. Never raises."""
    try:
        launched = _launched_at(inst, rec)
    except Exception:  # noqa: BLE001
        launched = 0.0
    if launched > 0 and now - launched >= _QUEUE_READY_WAIT:
        rec.pop("unready_since", None)
        return True
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        ready = _send_outcome.takes_prompt(provider, name)
    except Exception:  # noqa: BLE001
        ready = None
    if ready is not False:
        rec.pop("unready_since", None)
        return True
    since = rec.setdefault("unready_since", now)
    return now - since >= _QUEUE_READY_WAIT


#: The old name of :data:`_QUEUE_READY_WAIT` (one cap, two callers' tests).
_QUEUE_READY_MAX = _QUEUE_READY_WAIT


def _queue_relaunch(title: str, rec: dict, inst=None) -> Optional[str]:
    """Wake / relaunch ``title``'s agent so its queue can drain → the error,
    or None. Re-reads the session when called from the launch gate's queue
    (it may have been closed meanwhile). Blocking."""
    srv = _server()
    if inst is None:
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            return "the session was closed"
    if _sleep.is_sleeping(title):
        # Asleep (core.sleep): the queued prompt is what wakes it — unless it
        # is asleep since a shutdown, which waits for a person (a relaunch
        # saved in the launch gate from before the shutdown lands here too).
        _woke, werr = _sleep.ensure_awake(inst, title, "a queued prompt", person=False)
        if werr == _sleep.BOOT_WAITS:
            return werr
    _name, err = srv._ensure_agent_session(inst, title)
    if err is None:
        rec["rebooted_at"] = time.time()
        rec["armed"] = True
        watch_wake(title)
    return err


def note_launched(title: str, now: Optional[float] = None) -> None:
    """``title``'s agent was just launched by another path (a held worker
    whose turn came — core.worker_order_driver): the same boot grace a
    relaunch here gets, so the first send waits for the CLI to draw its
    prompt and an "offline" reading from before the launch relaunches
    nothing."""
    rec = _QUEUE_STATE.setdefault(
        title,
        {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None},
    )
    rec["rebooted_at"] = time.time() if now is None else now
    rec["armed"] = True
    rec["idle_since"] = None
    watch_wake(title)


def _restore_relaunch(rec: dict):
    """A saved "queued prompt" relaunch after a restart (core.launch_gate):
    its launch, or None (dropped) when the session is gone."""
    title = str(rec.get("title") or "")
    if not title or title not in _server().ENGINE.instances:
        return None
    state = _QUEUE_STATE.setdefault(
        title,
        {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None},
    )
    return lambda: _queue_relaunch(title, state)


_launch_gate.register_kind("queued prompt", _restore_relaunch)


# --- Usage-limit watch: sessions parked on the limit screen with no queue --- #
# The drain above resumes a limited session that has something QUEUED. A session
# that simply ran out mid-task has an empty queue, so nothing was watching it —
# it sat on the limit screen until a human came back hours later, long after the
# window reopened. This watcher covers exactly that gap, and pays for itself:
# the candidate list comes from the snapshot the /api/events tick already keeps
# (a dict read), so a flock with nothing limited does no work at all.
#: What it types: a FIXED continuation (core.send_outcome), safe to send twice
#: — the agent checks whether its last action completed and does not repeat
#: it — and attributed in its text to MindFlock, not the person. It was a bare
#: "continue", which read in the transcript as the person's own word.
_LIMIT_RESUME_PROMPT = _send_outcome.CONTINUE_AFTER_LIMIT

#: "Usage is back" is one fact about the account, not one per session — several
#: sessions typically unblock in the same pass. Announce it once per window.
_LIMIT_RESTORE_QUIET = 300.0
#: Rebound by :func:`_watch_one_limited` (``global``), so server.py does not
#: re-import it: a copy there would be stale. Patch it here.
_LAST_RESTORE_EMIT = 0.0


def _resume_on_usage_reset() -> bool:
    """Whether to nudge a limited session once its window reopens
    (``general.resume_on_usage_reset``; unset = on). Never raises."""
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().general.resume_on_usage_reset is not False
    except Exception:  # noqa: BLE001 — an unreadable store keeps the default
        return True


def _limited_titles() -> list:
    """Sessions whose last observed activity was ``limit``, from the event
    snapshot — free (no probes), and refreshed every ~4s by the state tick."""
    srv = _server()
    with srv._EVENT_SNAPSHOT_LOCK:
        return [
            t
            for t, snap in srv._EVENT_SNAPSHOT.items()
            if snap.get("activity") == "limit"
        ]


def _watch_one_limited(title: str) -> None:
    """One usage-limit decision for a session sitting on the limit screen.

    Runs only while the session's *observed* activity is ``limit``, so the pane
    capture in :func:`_refresh_limit_state` happens for genuinely stuck sessions
    only. Never raises."""
    srv = _server()
    global _LAST_RESTORE_EMIT
    st = _prompt_queue.get_state(title)
    if st["enabled"] and st["items"]:
        return  # the drain owns this one — it has a prompt to send on reopening
    if _limit_switch.in_flight(title):
        return  # continuing on another account (core.limit_switch)
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return
    try:
        if not inst.Started() or inst.Status == session.Paused:
            return
    except Exception:  # noqa: BLE001
        return
    name, err = srv._ensure_agent_session(inst, title)
    if err is not None:
        return
    now = time.time()
    if srv._refresh_limit_state(inst, title, name) > now:
        return  # still limited — the UI shows the countdown
    # The window reopened. Reuse the drain's per-session send bookkeeping so the
    # nudge obeys the same "once, then wait to see it picked up" rule: an Esc +
    # prompt that doesn't take (a menu that needs a second key, a meter that
    # lags the real reset) retries after _QUEUE_REARM_IDLE instead of every 5s.
    rec = _QUEUE_STATE.setdefault(
        title,
        {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None},
    )
    if (
        not rec.get("armed", True)
        and now - rec.get("sent_at", 0.0) >= _QUEUE_REARM_IDLE
    ):
        rec["armed"] = True
    if (
        not rec.get("armed", True)
        or now - rec.get("sent_at", 0.0) < _QUEUE_SEND_COOLDOWN
    ):
        return
    resume = _resume_on_usage_reset()
    if resume and _turn_pause.hold(title, "resume", now):
        # Memory stays critical (core.turn_pause): the "continue" is a new
        # turn — it waits, and "usage is back" is said once it goes in.
        return
    if resume and not _limit_holds.may_start(title, now, after_limit=True):
        return  # paced: a reset frees many sessions at once (core.limit_holds)
    if resume:
        srv._send_escape_to_agent(name)  # drop the lingering limit menu
        time.sleep(0.15)  # let the CLI redraw its prompt before we type
        if _dialog_on_screen(inst, name):
            return  # the menu (or another prompt) is still up: next pass
        _send_outcome.reset()
        if srv._send_to_agent(name, _LIMIT_RESUME_PROMPT, submit=True):
            _send_outcome.record(
                title, _send_outcome.take(), "usage resume", _LIMIT_RESUME_PROMPT
            )
            rec["armed"] = False
            rec["sent_at"] = now
            rec["sent_text"] = _LIMIT_RESUME_PROMPT
            _limit_holds.started(title, now, after_limit=True)
            if log.ErrorLog is not None:
                try:
                    log.ErrorLog.Printf(
                        "[MONITORING] usage window reopened — resumed %s", title
                    )
                except Exception:  # noqa: BLE001
                    pass
        else:
            return  # tmux gone: no resume, and no "usage is back" to announce
    # Announce the reopening whether or not we acted on it — "your usage is
    # back" is worth knowing even with auto-resume off, and it can only fire for
    # a session that had actually run out (that is what put it on this list).
    if now - _LAST_RESTORE_EMIT >= _LIMIT_RESTORE_QUIET:
        _LAST_RESTORE_EMIT = now
        _events.BUS.emit(
            "session.usage_restored", session=title, data={"resumed": resume}
        )


def _watch_limited_sessions() -> None:
    """One pass over every session parked on a usage-limit screen."""
    for title in _limited_titles():
        try:
            _watch_one_limited(title)
        except Exception:  # noqa: BLE001 — one bad session can't stop the pass
            pass


# --- Mailbox delivery lane --------------------------------------------------- #
# Types inter-agent messages (core.mailbox) into idle recipients. A lane of its
# own, NOT the prompt queue: routing messages through the queue would re-enable
# a queue the user paused, re-type them forever under ``loop``, put them in the
# user's Queue tab, and — through the drain's offline path — reboot agents the
# user stopped. Here a message stays ``pending`` in the mailbox until every
# gate below passes, and is typed at most once (claimed under the mailbox lock
# before typing, so an inbox fetch that got there first wins outright):
#   * the session-level gates the queue obeys (_typing_held): started, not
#     paused, not over budget, setup not running/failed;
#   * no long-poll on the recipient's inbox (that poll is about to hand the
#     message over itself), no fast-track chain mid-flight;
#   * not inside the queue's post-reboot grace, and the CLI's tmux session
#     alive — the lane NEVER boots an agent; offline / paused / loading wait
#     (the one exception: a SLEEPING recipient, core.sleep, is woken — it
#     was stopped to free memory, not closed);
#   * activity ``idle``, settled exactly as the queue settles it, and past the
#     queue's send cooldown counted across BOTH typers; clarify / limit wait;
#   * human intent first: a queued user prompt that is ready goes before any
#     message (the message waits for the next settled idle).
# Typing goes straight through _send_to_agent: never _note_human_input (an
# agent wrote this, not the person at the keys) and never the user's queue.
_MAIL_STATE: Dict[str, dict] = {}  # title -> {"idle_since", "sent_at"}
#: ``_mail_type``'s answer when the recipient's screen showed a dialog.
_MAIL_ON_PROMPT = "on_prompt"
#: Boxes whose recipient is no longer live are pruned only once their newest
#: message is this old — a title another server just created may not have
#: reached this process's engine yet, and its first message must survive that.
_MAIL_PRUNE_AFTER_S = 600.0


def _mail_provider_name(inst) -> str:
    """The recipient's provider name, which picks the reply-hint wording."""
    try:
        return providers.resolve(getattr(inst, "Program", "") or "").name
    except Exception:  # noqa: BLE001 — the hint degrades to the generic wording
        return ""


def _mail_type(inst, title: str, name: str, msg: dict, now: float):
    """Claim ``msg`` and type its one-line rendering into tmux session ``name``
    → the message's new state (``"delivered"``, or ``"held"`` when only a
    long-body notice was typed), :data:`_MAIL_ON_PROMPT` when the screen
    showed a dialog (nothing claimed, nothing typed — the screen-evidence
    guard, which outranks the activity reading the caller gated on), or None
    when nothing was typed (an inbox fetch consumed it first, or tmux refused
    — the claim is then released so a later pass retries). Shared by the
    lane and ``delivery: "now"``.

    While ladder step 4 holds (core.turn_pause) nothing is claimed or typed
    (None): a message typed into an idle agent starts a turn MindFlock did
    not get from a person, so it waits in the mailbox until memory eases."""
    if _turn_pause.hold(title, "mail", now):
        return None
    if _dialog_on_screen(inst, name):
        rec = _MAIL_STATE.setdefault(title, {"idle_since": None, "sent_at": 0.0})
        rec["idle_since"] = None
        return _MAIL_ON_PROMPT
    line, full = _mailbox.render_delivery(msg, _mail_provider_name(inst))
    state = "delivered" if full else "held"
    claimed = _mailbox.claim(
        title,
        msg["id"],
        state=state,
        detail="" if full else _mailbox.long_notice_detail(),
        now=now,
    )
    if claimed is None:
        return None
    _send_outcome.reset()
    if not _server()._send_to_agent(name, line, submit=True):
        _mailbox.release(title, msg["id"])
        return None
    # Typed but maybe unseen: the message stays delivered (never typed twice),
    # and an unconfirmed delivery is shown like a queued one.
    outcome = _send_outcome.take()
    _send_outcome.record(title, outcome, "message", line)
    if outcome == _send_outcome.UNCONFIRMED:
        # The message's own third outcome, for the sender and the inbox.
        try:
            _mailbox.mark_unconfirmed(title, msg["id"])
        except Exception:  # noqa: BLE001 — the row still shows it
            pass
    rec = _MAIL_STATE.setdefault(title, {"idle_since": None, "sent_at": 0.0})
    rec["sent_at"] = now
    rec["idle_since"] = None
    _took_off_on_prompt(title)
    if log.ErrorLog is not None:
        try:
            log.ErrorLog.Printf(
                "[MONITORING] mailbox typed %s from %r into %s (%s)",
                msg["id"],
                msg.get("from") or "",
                title,
                state,
            )
        except Exception:  # noqa: BLE001
            pass
    return state


def _queue_wants_turn(title: str, now: float) -> bool:
    """Whether the user's prompt queue would send into ``title`` at its next
    settled idle — in which case a pending message waits behind it. Mirrors
    the queue's own send conditions (enabled, an item, armed, outside its loop
    interval and any usage-limit hold) so a queue that is NOT going to send (a
    timed loop between rounds, a paused queue) cannot starve the mailbox."""
    st = _prompt_queue.get_state(title)
    if not st["enabled"] or not st["items"]:
        return False
    if not (_QUEUE_STATE.get(title) or {}).get("armed", True):
        return False
    interval = int(st.get("loop_interval") or 0)
    if st["loop"] and interval > 0:
        last = st.get("last_sent") or 0.0
        if last and now - last < interval * 60:
            return False
    if _server()._session_limited_until(title) > now:
        return False
    # Holding for its workers: their reports (and messages) go in first.
    return queue_hold(title, now) is None


def _pane_holds_agent(name: str, program: Optional[str] = None) -> bool:
    """Whether an agent CLI (not a bare shell) holds tmux session ``name``'s
    pane — the precondition for typing a mailbox line or a queued prompt.

    A provisioned launcher drops to ``exec bash -i`` when the user quits the
    agent on purpose, and that pane still reads ``idle`` (a SessionEnd/Stop
    marker, or the bare-shell rule): typing there hands agent-written text to
    the shell, which runs it.

    With ``program`` (the session's ``Program``) the answer needs POSITIVE
    evidence: an agent CLI's executable somewhere in the pane's process tree
    (:func:`agent_state._pane_runs_agent`). Any non-shell foreground used to
    count — so after a quit, ``vim``/``ssh prod``/``psql`` started in that
    shell read as the agent and a sibling's message was typed into them, with
    Enter (over ssh, a backticked command in it ran on the remote host).
    Without ``program`` the older, looser test applies: a non-shell
    foreground, or a bare-shell foreground with a live non-shell descendant.
    When tmux cannot say, the exit marker for this incarnation decides."""
    srv = _server()
    try:
        fg, created, pane_pid, _size = srv._pane_meta(name)
        if fg:
            if program is not None:
                names = _agent_state.agent_process_names(program)
                if names:
                    return bool(_agent_state._pane_runs_agent(pane_pid, names))
            if fg.lower() not in srv._BARE_SHELLS:
                return True
            return bool(srv._pane_has_agent_process(pane_pid))
        return not srv._agent_exited(name, created)
    except Exception:  # noqa: BLE001 — can't tell: don't type blind
        return False


def _human_at_keys(title: str, probe_tmux: bool = True) -> bool:
    """A person typed into ``title``'s window within ``_HUMAN_HOLD_S`` — a
    half-written prompt fires no hook, so activity still reads idle, and the
    lane's Enter would submit it merged with an agent's message. The web
    stamp is a dict read; the tmux client probe (raw ``tmux attach`` / SSH)
    shells out, so callers ask for it last."""
    srv = _server()
    if time.time() - srv._HUMAN_INPUT_AT.get(title, 0.0) < srv._HUMAN_HOLD_S:
        return True
    return bool(probe_tmux and srv._tmux_client_input_recent(title, srv._HUMAN_HOLD_S))


def _half_written(inst, title: str, name: str) -> bool:
    """Whether the agent's input box holds words a person typed and has not
    sent, however long ago: typing now would join them, and the Enter after
    it would send both as one message. :func:`_human_at_keys` alone let that
    happen to anyone who stopped to think for longer than its hold.

    Read off the screen, by colour (``provider.input_draft``: the CLI's own
    grey suggestion is no draft). Words MindFlock itself typed whose Enter
    was lost are no person's: they count only when a person typed here since
    MindFlock last did. Costs one capture, so it is asked last. Can't tell:
    False, as before."""
    srv = _server()
    ours = max(
        float((_QUEUE_STATE.get(title) or {}).get("sent_at", 0.0) or 0.0),
        float((_MAIL_STATE.get(title) or {}).get("sent_at", 0.0) or 0.0),
    )
    if float(srv._HUMAN_INPUT_AT.get(title, 0.0) or 0.0) < ours:
        return False
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if not provider.reads_input_box():
            return False
        screen, err = _agent_io.capture_screen(name, colors=True)
        return err is None and provider.input_draft(screen or "") is True
    except Exception:  # noqa: BLE001 — no evidence of a draft
        return False


#: How long the lane's last look that found messages held behind unsent words
#: stays true without another: three drain passes. The lane looks again on
#: every pass while messages are pending; once it stops (they were typed, the
#: agent got busy, the session went away) the row stops claiming it.
MAIL_HELD_FRESH_S = 3 * _QUEUE_DRAIN_INTERVAL


def mail_held(title: str, now: Optional[float] = None) -> int:
    """How many messages for ``title`` wait behind words a person left unsent
    in its box (:func:`_drain_one_mailbox`), 0 when none or not seen lately
    (walk F14: right to wait, but nothing on the tile said so)."""
    rec = _MAIL_STATE.get(title) or {}
    at = float(rec.get("held_draft_at") or 0.0)
    now = time.time() if now is None else now
    if not at or now - at > MAIL_HELD_FRESH_S:
        return 0
    return int(rec.get("held_n") or 0)


def _drain_one_mailbox(title: str) -> None:
    """One delivery decision for one recipient: type at most its oldest pending
    message. Never reboots (but wakes a sleeper), never types into
    clarify/limit/offline."""
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return
    msg = _mailbox.next_pending(title)
    if msg is None:
        return
    rec = _MAIL_STATE.setdefault(title, {"idle_since": None, "sent_at": 0.0})
    now = time.time()
    if _typing_held(inst, title) or _mailbox.waiter_active(title, now):
        rec["idle_since"] = None
        return
    if _limit_switch.in_flight(title):
        rec["idle_since"] = None  # its account-switch continue line goes first
        return
    if _sleep.is_sleeping(title):
        # The one boot this lane does: a SLEEPING recipient (core.sleep) was
        # stopped on purpose to free memory, not closed — a message for it is
        # exactly what should wake it. The wake opens the queue's boot grace,
        # so the line below holds the typing until the CLI is ready.
        rec["idle_since"] = None
        # auto: nobody asked, so it waits its turn in the launch gate when
        # memory is short (core.launch_gate).
        _sleep.ensure_awake(inst, title, "a message arrived", auto=True)
        return
    q = _QUEUE_STATE.get(title) or {}
    if now - q.get("rebooted_at", 0.0) < _QUEUE_BOOT_GRACE:
        return  # the queue just relaunched it; let the CLI draw its prompt
    # Deliberately UNCACHED, for the queue's reason: a memoized idle from
    # before the last send could type a second message into a live turn.
    activity = srv._agent_activity(inst, title)
    if activity != "idle":
        rec["idle_since"] = None  # working / clarify / limit / offline: wait
        rec.pop("held_draft_at", None)  # held for its turn, not for words
        return
    if _human_at_keys(title, probe_tmux=False):
        rec["idle_since"] = None  # someone is mid-composition in this pane
        return
    last_typed = max(q.get("sent_at", 0.0), rec.get("sent_at", 0.0))
    if not _idle_settled(rec, title, now, since=last_typed):
        return
    if now - last_typed < _QUEUE_SEND_COOLDOWN:
        return
    if _queue_wants_turn(title, now) or srv._autopilot_running(title):
        return
    name = srv._live_session_name(tmux.to_mindflock_tmux_name(title))
    if name is None:
        return  # never boot it: delivery resumes once someone starts it
    if not _pane_holds_agent(name, getattr(inst, "Program", "") or ""):
        rec["idle_since"] = None  # the agent quit: a bare shell would RUN it
        return
    if srv._refresh_limit_state(inst, title, name) > now:
        return  # an idle prompt sitting under a usage-limit banner
    if srv._tmux_client_input_recent(title, srv._HUMAN_HOLD_S):
        rec["idle_since"] = None  # typing through a raw tmux client / SSH
        return
    if _half_written(inst, title, name):
        # A person's unsent words are in the box: after they send them. The
        # row says how many wait for that (mail_held), so the tile can.
        rec["held_draft_at"] = now
        rec["held_n"] = _mailbox.pending_count(title)
        return
    rec.pop("held_draft_at", None)
    _mail_type(inst, title, name, msg, now)


def _drain_mailboxes() -> None:
    """One pass of the mailbox delivery lane — run after the prompt queue's,
    so a user prompt sent this pass holds the lane through the shared
    cooldown. Never raises."""
    srv = _server()
    try:
        _mailbox.prune(
            list(srv.ENGINE.instances.keys()),
            older_than=time.time() - _MAIL_PRUNE_AFTER_S,
        )
        titles = _mailbox.pending_titles()
    except Exception:  # noqa: BLE001 — an unreadable store skips this pass
        return
    for title in titles:
        try:
            srv._drain_one_mailbox(title)
        except Exception:  # noqa: BLE001 — one bad session can't stop the lane
            pass
    for gone in [t for t in _MAIL_STATE if t not in srv.ENGINE.instances]:
        _MAIL_STATE.pop(gone, None)


#: The port sweep's last look: ``key`` = (the port file's path and stat
#: signature, this engine's titles), ``at`` = when, ``open`` = whether a block
#: was still held for a title outside this engine (another server's session,
#: or one gone elsewhere: looked at again every pass until settled).
_PORT_SWEEP: Dict[str, object] = {"key": None, "at": 0.0, "open": False}
#: The port file is read at least this often even when nothing seems to change.
_PORT_SWEEP_EVERY_S = 60.0


def _ports_key(engine_titles) -> tuple:
    """What a port sweep depends on, without reading the file: its path and
    stat signature (a release or allocation by either server changes it) and
    this engine's titles."""
    try:
        p = _ports._path()
    except Exception:  # noqa: BLE001
        return (None, None, frozenset(engine_titles))
    try:
        st = os.stat(p)
        sig = (st.st_ino, st.st_size, st.st_mtime_ns)
    except OSError:
        sig = None
    return (p, sig, frozenset(engine_titles))


def _ports_sweep_due(key, mono: float) -> bool:
    """Whether this pass must read the port file: something it depends on
    changed, a block of a title outside this engine is still unsettled, or
    the last sweep is :data:`_PORT_SWEEP_EVERY_S` old."""
    return (
        key != _PORT_SWEEP["key"]
        or bool(_PORT_SWEEP["open"])
        or mono - float(_PORT_SWEEP["at"]) >= _PORT_SWEEP_EVERY_S  # type: ignore[arg-type]
    )


def _drain_prompt_queues() -> None:
    """One pass of the drain, under :data:`_DRAIN_LOCK`: a second caller
    waits for the pass under way and then makes its own, which finds the
    prompt already typed (off the queue, the send cooldown running)."""
    with _DRAIN_LOCK:
        _drain_pass()


def _drain_pass() -> None:
    """One pass over every session with a queue, plus every session parked on a
    usage-limit screen, then the mailbox delivery lane. Runs in a worker thread
    (it shells out to tmux) so it never blocks the event loop.

    The per-title sweeps run on every pass, queue or not: the port blocks of
    sessions that are gone (a failed Start or a workspace removed from
    Settings never passes a delete route that releases one) — read only when
    the port file or this engine's sessions changed (:func:`_ports_sweep_due`)
    — and the in-memory state below."""
    srv = _server()
    titles = _prompt_queue.all_titles()
    engine_live = set(srv.ENGINE.instances.keys())
    mono = time.monotonic()
    pkey = _ports_key(engine_live)
    ports_due = _ports_sweep_due(pkey, mono)
    if titles or ports_due:
        held = set(_ports.titles()) if ports_due else set()
        live = engine_live
        if (set(titles) | held) - live:
            # Not in THIS engine is not gone: a co-running server's brand-new
            # session reaches it only on the next state sync (and state.json
            # only once it has started), and pruning its queue dropped a held
            # worker's task before it was ever released.
            from backend.web.core import worker_order_driver as _wod

            live = _wod.alive_anywhere(live)
        if titles:
            _prompt_queue.prune(list(live))
        if ports_due:
            _ports.prune(list(live))
            _PORT_SWEEP.update(
                key=_ports_key(engine_live),
                at=mono,
                open=bool((held & live) - engine_live),
            )
    # A first prompt the queue refused at create (core.session_create) goes
    # in now if the queue takes it; it is drained in the same pass.
    for title in _send_outcome.kept_titles():
        if title in engine_live:
            _retry_kept(title)
            if title not in titles and _prompt_queue.list_queue(title):
                titles.append(title)
    for title in titles:
        try:
            _drain_one_queue(title)
        except Exception:  # noqa: BLE001 — one bad session can't stop the drain
            pass
    _watch_limited_sessions()
    # After the limit hold has read every limited session this pass. While
    # new turns are paused (core.turn_pause: memory or CPU) no NEW switch
    # starts and no Yes answer is carried out: a session at its limit keeps
    # waiting at it and is considered again after the release. A switch
    # already under way goes on: it keeps its record, and its continue line
    # (a new turn) waits inside the switch for the release, the paused time
    # not counted toward its give-up.
    _limit_switch.tick(srv, paused=_turn_pause.engaged())
    _drain_mailboxes()
    # Forget in-memory drain state for sessions that vanished.
    for gone in [t for t in _QUEUE_STATE if t not in srv.ENGINE.instances]:
        _QUEUE_STATE.pop(gone, None)
    for gone in [t for t in _LIMIT_STATE if t not in srv.ENGINE.instances]:
        _LIMIT_STATE.pop(gone, None)
    for gone in [t for t in _LIMIT_RESET if t not in _LIMIT_STATE]:
        _LIMIT_RESET.pop(gone, None)
    for gone in [t for t in _WORKER_HOLD if t not in srv.ENGINE.instances]:
        _WORKER_HOLD.pop(gone, None)
    for gone in [t for t in _GATE_FULL if t not in srv.ENGINE.instances]:
        _GATE_FULL.pop(gone, None)
    for gone in [t for t in _MEM_HOLD if t not in srv.ENGINE.instances]:
        _MEM_HOLD.pop(gone, None)
        _turn_pause.forget(gone)
    # Drop budget overrides for sessions that no longer exist (so a reused title
    # doesn't inherit an old raise).
    for gone in [t for t in srv._budget_overrides() if t not in srv.ENGINE.instances]:
        srv._forget_budget(gone)


async def _prompt_queue_drain_loop() -> None:
    """Drive the prompt-queue drain forever (started by the lifespan)."""
    # The usage-limit holds saved before a restart (core.limit_holds).
    await asyncio.to_thread(_limit_holds.restore)
    woken = asyncio.Event()
    _KICK.update(loop=asyncio.get_running_loop(), event=woken)
    try:
        while True:
            # Cleared before the pass: a kick during it makes the next pass
            # come right after this one.
            woken.clear()
            try:
                await asyncio.to_thread(_drain_prompt_queues)
            except Exception:  # noqa: BLE001
                pass
            try:
                await asyncio.wait_for(woken.wait(), _QUEUE_DRAIN_INTERVAL)
            except asyncio.TimeoutError:
                pass
    finally:
        _KICK.update(loop=None, event=None)


def kick() -> bool:
    """End the drain loop's sleep now, from any thread: its next pass comes
    at once (after the one under way, if any) → whether a loop runs. Never
    raises."""
    loop, event = _KICK.get("loop"), _KICK.get("event")
    if loop is None or event is None:
        return False
    try:
        loop.call_soon_threadsafe(event.set)  # type: ignore[attr-defined]
        return True
    except Exception:  # noqa: BLE001 — a closed loop: the pass comes on time
        return False


def watch_wake(title: str) -> bool:
    """``title``'s agent was just (re)launched: watch its screen and kick the
    drain loop the moment its box is drawn with a prompt queued
    (:func:`_watch_wake`), instead of leaving it to the loop's next 5 s
    pass → whether a watcher started (not when no loop runs, or one already
    watches it). Never raises."""
    if not title or _KICK.get("loop") is None:
        return False
    with _WAKE_WATCH_LOCK:
        if title in _WAKE_WATCHING:
            return False
        _WAKE_WATCHING.add(title)
    try:
        _start_thread(_watch_wake, title)
        return True
    except Exception:  # noqa: BLE001
        with _WAKE_WATCH_LOCK:
            _WAKE_WATCHING.discard(title)
        return False


def _watch_wake(title: str, sleep=time.sleep) -> bool:
    """Read ``title``'s screen every :data:`_WAKE_WATCH_POLL` while it is in
    its boot grace: with a prompt queued and :func:`_woke_ready` (its box
    drawn and empty), :func:`kick` the loop — again after
    :data:`_WAKE_REKICK` if that pass did not type it (the agent not idle
    yet). Ends when the prompt went (``sent_at`` past the wake), the session
    is gone, or the grace is over → whether it kicked. Reads only: the loop's
    pass types, under its lock. Never raises."""
    kicked_at = 0.0
    try:
        while True:
            now = time.time()
            rec = _QUEUE_STATE.get(title)
            inst = _server().ENGINE.instances.get(title)
            if rec is None or inst is None:
                break
            woke = float(rec.get("rebooted_at") or 0.0)
            if woke <= 0.0 or now - woke >= _QUEUE_BOOT_GRACE:
                break
            if float(rec.get("sent_at") or 0.0) >= woke:
                break  # typed: nothing left to hurry
            if (
                now - kicked_at >= _WAKE_REKICK
                and _prompt_queue.get_state(title).get("items")
                and _woke_ready(inst, title, rec, now)
            ):
                if not kick():
                    break
                kicked_at = now
            sleep(_WAKE_WATCH_POLL)
    except Exception:  # noqa: BLE001
        pass
    finally:
        with _WAKE_WATCH_LOCK:
            _WAKE_WATCHING.discard(title)
    return kicked_at > 0.0
