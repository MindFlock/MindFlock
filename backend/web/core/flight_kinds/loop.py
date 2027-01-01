"""The ``loop`` stop (docs/flights.md "Round 16"): send the flight back to an
earlier stop, N times, at most every so often, waiting out usage limits,
clearing the agent's context first when asked — then let it carry on past.

Placed AFTER the stops it repeats. ``detail.runs`` counts the runs completed
so far (the first pass is run 1, so a Loop with ``times: 3`` sends the flight
back twice); ``detail.last_start`` is when the current run began.

The flow through the core:

* first arrival (the step is pending): the core's generic ``run`` starts it;
  :func:`_run` (no phase) only records ``runs: 0`` and the first run's start.
* every arrival after (the step is ``running``): :func:`_judge` decides —
  ``done`` (count or ``until`` met, with a receipt), ``wait`` (the usage
  limit, the interval), or ``run`` with ``phase: "loop"`` (a phase, so the
  core does not restart the step and wipe its detail).
* :func:`_run` with that phase: delivers the provider's
  ``clear_context_command()`` when ``fresh`` (nothing when it has none), then
  returns ``{"action": "loop", "to": <stop id>}`` — the store applies it
  through ``flights.apply`` → :func:`flights.loop_back` (the run plug-ins get
  is a copy of the flight, so the jump must happen there). The loop step
  stays ``running``, so the judge is asked again when the flight comes round.

``back_to: "agent"`` (docs/flights-loop-agent.md) goes back to the SESSION'S
AGENT, the head of a session's chain (not a stop): the same judge, then
:func:`_run_agent` clears the context when ``fresh``, sends the agent the
Loop's ``prompt`` (else the session's last prompt) and returns ``{"action":
"loop", "to": "agent", "sent_at"}`` — :func:`flights.loop_back` resets every
stop before the Loop and gates stop 0 behind that prompt's turn. With no stop
before it, it is the prompt mode below (:func:`repeats_prompt`).

Skip on a current Loop carries on past it, Remove is the usual "stop
removed" pause, and a backward jump resets it (``runs`` from 0): no special
casing anywhere.
"""

from __future__ import annotations

import asyncio
import math
from typing import Optional

from backend.web.core import flight_kinds as _kinds
from backend.web.core import flight_when as _when
from backend.web.core import flights as F

MAX_TIMES = 1000
MAX_EVERY = 7 * 24 * 60
MAX_PROMPT = 4000


def _config(raw: dict, strict: bool, where: str) -> dict:
    c = raw if isinstance(raw, dict) else {}
    back_to = F._text(c.get("back_to"), 32)
    if back_to and not F._ID_RE.match(back_to):
        if strict:
            raise F.PlanError("back_to names a stop of this route", where + ".back_to")
        back_to = ""
    times = F._int(c.get("times"), 3, -1, MAX_TIMES + 1)
    if strict and not 0 <= times <= MAX_TIMES:
        raise F.PlanError(
            "times is 0 (until stopped) to %d" % MAX_TIMES, where + ".times"
        )
    # The pace in SECONDS (`every_seconds`; the owner wants seconds and
    # hours); an older `every_minutes` still reads.
    every_s = F._int(c.get("every_seconds"), 0, -1, MAX_EVERY * 60 + 1)
    if every_s <= 0 and c.get("every_minutes") not in (None, ""):
        every_s = F._int(c.get("every_minutes"), 0, -1, MAX_EVERY + 1) * 60
    if strict and not 0 <= every_s <= MAX_EVERY * 60:
        raise F.PlanError("the pace is 0 to 7 days", where + ".every_seconds")
    every_s = max(0, min(every_s, MAX_EVERY * 60))
    every = -(-every_s // 60)
    until = str(c.get("until") if c.get("until") is not None else "")
    until = until.replace("\x00", "").strip()
    if until:
        try:
            if len(until) > _when.MAX_LEN:
                raise _when.WhenError(
                    "until is at most %d characters" % _when.MAX_LEN, _when._HINT
                )
            until = _when.canonical(_when.parse(until))
        except _when.WhenError as err:
            if strict:
                raise F.PlanError(err.message, where + ".until")
            # A block just placed may hold a half-typed condition: kept as
            # typed (the takeoff check is strict), the judge refuses it.
            until = until[: _when.MAX_LEN]
    return {
        "back_to": back_to,
        "times": max(0, min(times, MAX_TIMES)),
        "every_minutes": max(0, min(every, MAX_EVERY)),
        "every_seconds": every_s,
        "wait_limits": F._bool(c.get("wait_limits"), True),
        "fresh": F._bool(c.get("fresh"), False),
        "until": until,
        "prompt": _prompt(c.get("prompt"), strict, where),
    }


def _prompt(raw, strict: bool, where: str) -> str:
    """The Loop's own prompt (what the agent is sent on each repeat back to
    it): at most :data:`MAX_PROMPT` characters, refused past that when
    strict, else cut."""
    text = "" if raw is None else str(raw).replace("\x00", "")
    if strict and len(text.strip()) > MAX_PROMPT:
        raise F.PlanError(
            "the prompt is at most %d characters" % MAX_PROMPT, where + ".prompt"
        )
    return F._text(text, MAX_PROMPT)


def _every(minutes: int) -> str:
    if minutes >= 60 and minutes % 60 == 0:
        return "%d h" % (minutes // 60)
    return "%d min" % minutes


def _title(config: dict) -> str:
    if config.get("until"):
        return "Loop until %s" % config["until"]
    times = int(config.get("times") or 0)
    every = _every_s(config)
    head = "Loop ×%d" % times if times else ("Loop" if every else "Loop forever")
    return head + (" every %s" % F.duration_word(every) if every else "")


def _every_s(cfg: dict) -> int:
    """The pace in seconds (`every_seconds`, else the older `every_minutes`)."""
    s = int(cfg.get("every_seconds") or 0)
    return s if s > 0 else int(cfg.get("every_minutes") or 0) * 60


def _first_start(flight: dict, to: int) -> float:
    """When run 1 began: the target stop's start, else the flight's."""
    since = float(flight["step_states"][flight["steps"][to]["id"]].get("since") or 0)
    return since or float(flight.get("started") or 0.0)


def _until(cfg: dict, obs: dict) -> Optional[dict]:
    """None when ``until`` is not met (or not set); a ``done`` once it is; a
    wait while its facts are not gathered; a fail for an unreadable one."""
    text = cfg.get("until") or ""
    if not text:
        return None
    try:
        cond = _when.parse(text)
    except _when.WhenError as err:
        return {"action": "fail", "reason": "until: %s" % err.message}
    facts = (obs.get("loop") or {}).get("facts")
    if not isinstance(facts, dict):
        return F._wait("checking %s" % text)
    ok, _why = _when.evaluate(cond, facts)
    if not ok:
        return None
    receipt = "stopped by: %s" % text
    return F._receipt({"action": "done", "note": receipt}, receipt)


def repeats_prompt(flight: dict, step: dict) -> bool:
    """A Loop first on a session's chain (no stop before it to go back to, no
    ``back_to``) repeats the SESSION'S OWN prompt (2026-11-02, the owner put a
    Loop right after the session tile to loop a prompt): each run sends the
    session's last prompt again (or the Loop's ``prompt``), and waits out the
    agent's turn. ``back_to: "agent"`` with no stop before it is the same."""
    if not flight.get("session"):
        return False
    if str(step["config"].get("back_to") or "") not in ("", F.LOOP_AGENT):
        return False
    steps = flight["steps"]
    i = next((n for n, s in enumerate(steps) if s["id"] == step["id"]), -1)
    return i >= 0 and all(s.get("kind") == "loop" for s in steps[:i])


def to_agent(flight: dict, step: dict) -> bool:
    """A Loop back to the session's agent with stops before it to fly again
    (``back_to: "agent"``; with none before it, :func:`repeats_prompt`)."""
    return F.loops_to_agent(step) and not repeats_prompt(flight, step)


#: How long a sent run may take to show a turn before the Loop stops waiting.
TURN_GRACE = 600


def _turn(
    cfg: dict, d: dict, sess: dict, seen: dict, runs: int, now: float
) -> Optional[dict]:
    """Prompt mode: a wait while the agent's turn (the session's own, or the
    one a run sent) is under way; None once it is over. ``seen`` is the
    Loop's own look at the session (``turn_ended_at`` / ``worked_at``)."""
    act = str(sess.get("activity") or seen.get("activity") or "")
    label = "run %d" % (runs + 1)
    if act == "working":
        return F._wait("%s: the agent is working" % label, saw_work=True)
    if act in ("clarify", "asking", "attention"):
        return F._wait("%s: the agent asks you something" % label)
    if d.get("awaiting"):
        sent = float(d.get("sent_at") or 0.0)
        ended = float(seen.get("turn_ended_at") or 0.0)
        worked = float(seen.get("worked_at") or 0.0)
        over = ended > sent or worked > sent or bool(d.get("saw_work"))
        if not over and now - sent < TURN_GRACE:
            return F._wait("%s: sent — waiting for the agent" % label)
    return None


def _judge_prompt(flight, step, ss, obs, now) -> dict:
    cfg = step["config"]
    d = ss["detail"]
    runs = int(d.get("runs") or 0)
    times = int(cfg.get("times") or 0)
    sess = obs.get("session") or {}
    busy = _turn(cfg, d, sess, obs.get("loop") or {}, runs, now)
    if busy is not None:
        return busy
    met = _until(cfg, obs)
    if met is not None:
        return met
    if times > 0 and runs + 1 >= times:
        receipt = "your prompt %s" % F.plural(runs + 1, "time")
        return F._receipt({"action": "done", "note": receipt}, receipt)
    limited = sess.get("limited") or (obs.get("loop") or {}).get("limited")
    if cfg.get("wait_limits", True) and limited:
        return F._wait("waiting on the usage limit", next_at=None)
    every = _every_s(cfg)
    last = float(d.get("last_start") or 0.0)
    if every and last and now - last < every:
        return F._wait(
            "next run in %s" % F.duration_word(max(1, math.ceil(last + every - now))),
            next_at=last + every,
        )
    return {
        "action": "run",
        "phase": "loop",
        "note": "run %d%s — your prompt again"
        % (runs + 2, " of %d" % times if times else ""),
        "detail": {"target": "session", "awaiting": False, "saw_work": None},
    }


def _judge(flight, step, ss, obs, now) -> dict:
    cfg = step["config"]
    agent = to_agent(flight, step)
    to = 0 if agent else F.loop_target(flight, step)
    if agent and not flight.get("session"):
        return {"action": "fail", "reason": F.LOOP_AGENT_NO_SESSION}
    if to is None and repeats_prompt(flight, step):
        return _judge_prompt(flight, step, ss, obs, now)
    if to is None:
        return {"action": "fail", "reason": F.NOTHING_TO_REPEAT}
    d = ss["detail"]
    runs = int(d.get("runs") or 0)
    times = int(cfg.get("times") or 0)
    met = _until(cfg, obs)
    if met is not None:
        return met
    if times > 0 and runs + 1 >= times:
        receipt = "looped %s" % F.plural(runs + 1, "time")
        return F._receipt({"action": "done", "note": receipt}, receipt)
    sess = obs.get("session") or {}
    limited = sess.get("limited") or (obs.get("loop") or {}).get("limited")
    if cfg.get("wait_limits", True) and limited:
        return F._wait("waiting on the usage limit", next_at=None)
    every = _every_s(cfg)
    last = float(d.get("last_start") or 0.0) or _first_start(flight, to)
    if every and last and now - last < every:
        return F._wait(
            "next run in %s" % F.duration_word(max(1, math.ceil(last + every - now))),
            next_at=last + every,
        )
    target = flight["steps"][to]
    return {
        "action": "run",
        "phase": "loop",
        "note": "run %d%s — back to %s"
        % (
            runs + 2,
            " of %d" % times if times else "",
            "the agent" if agent else target["title"],
        ),
        "detail": {"target": F.LOOP_AGENT if agent else target["id"]},
    }


def _provider_of(title: str):
    """The session's provider (tests monkeypatch this), None when gone."""
    from backend import providers
    from backend.web.core import flight_driver as D

    inst = D._server().ENGINE.instances.get(title) if title else None
    if inst is None:
        return None
    return providers.resolve(getattr(inst, "Program", "") or "")


def _clear_command(title: str) -> Optional[str]:
    prov = _provider_of(title)
    fn = getattr(prov, "clear_context_command", None)
    return fn() if callable(fn) else None


#: A Loop with "Clear the agent's context each run" on a session whose agent
#: has no clear command: the run still goes, and its note says it was not
#: cleared (only claude, codex and copilot have one).
NO_CLEAR = (
    "%s has no clear-context command, so this run carries on in the same conversation"
)


def _no_clear(title: str) -> str:
    """:data:`NO_CLEAR` for ``title``'s agent when it has no clear command;
    "" when it has one or the session isn't known."""
    prov = _provider_of(title)
    if prov is None:
        return ""
    fn = getattr(prov, "clear_context_command", None)
    if callable(fn) and fn():
        return ""
    from backend.providers import config as _provider_config

    label = _provider_config.provider_identity(prov).get("label") or getattr(
        prov, "name", ""
    )
    return NO_CLEAR % (label or "This agent")


def _with(note: str, why: str) -> str:
    return (note + " — " + why) if note and why else (note or why)


def _last_prompt(title: str) -> str:
    """The session's newest user prompt, whole (the pinned line's source)."""
    from backend.web.core import agent_state
    from backend.web.core import flight_driver as D

    inst = D._server().ENGINE.instances.get(title) if title else None
    return (
        (agent_state._session_last_prompt_full(inst) or "") if inst is not None else ""
    )


async def _run_prompt(flight, step, action, now) -> dict:
    """Prompt mode's run: clear the context when asked, send the prompt again
    (the Loop's own, else the session's last), count the run."""
    from backend.web.core import flight_driver as D

    title = flight["session"]
    text = str(step["config"].get("prompt") or "").strip() or await asyncio.to_thread(
        _last_prompt, title
    )
    if not text:
        raise _kinds.StepFailed(
            "no prompt to repeat — give the Loop a prompt of its own"
        )
    why = ""
    if step["config"].get("fresh"):
        cmd = await asyncio.to_thread(_clear_command, title)
        if cmd:
            await asyncio.to_thread(D._deliver, title, cmd)
        else:
            why = await asyncio.to_thread(_no_clear, title)
    await asyncio.to_thread(D._deliver, title, text)
    ss = flight["step_states"][step["id"]]
    runs = int(ss["detail"].get("runs") or 0) + 1
    return {
        "action": "wait",
        "note": _with("run %d: sent your prompt again" % (runs + 1), why),
        "detail": {
            "runs": runs,
            "last_start": now,
            "sent_at": now,
            "awaiting": True,
            "saw_work": None,
        },
    }


async def _run_agent(flight, step, action, now) -> dict:
    """A repeat back to the session's agent: clear its context when
    ``fresh``, send it the prompt (the Loop's own, else the session's prompt
    the Loop saw on its first arrival, else its newest), then hand the core
    the jump — every stop before the Loop pending, stop 0 waiting for the
    turn this prompt starts (:func:`flights.loop_back` with ``to_agent``)."""
    from backend.web.core import flight_driver as D

    title = flight["session"]
    if not title:
        raise _kinds.StepFailed(F.LOOP_AGENT_NO_SESSION)
    d = flight["step_states"][step["id"]]["detail"]
    text = F.fill_prompt(str(step["config"].get("prompt") or ""), flight).strip()
    if not text:
        text = str(d.get("agent_prompt") or "").strip()
    if not text:
        text = str(await asyncio.to_thread(_last_prompt, title) or "").strip()
    if not text:
        raise _kinds.StepFailed(F.LOOP_AGENT_NO_PROMPT)
    cleared = False
    why = ""
    if step["config"].get("fresh"):
        cmd = await asyncio.to_thread(_clear_command, title)
        if cmd:
            await asyncio.to_thread(D._deliver, title, cmd)
            cleared = True
        else:
            why = await asyncio.to_thread(_no_clear, title)
    await asyncio.to_thread(D._deliver, title, text)
    return {
        "action": "loop",
        "to": F.LOOP_AGENT,
        "note": action.get("note") or "",
        "why": why,
        "cleared": cleared,
        "sent_at": now,
    }


#: How much of the session's prompt a Loop back to the agent keeps.
_KEEP_PROMPT = 20000


async def _run(flight, step, action, now) -> dict:
    if to_agent(flight, step):
        if action.get("phase") == "loop":
            return await _run_agent(flight, step, action, now)
        # First arrival: run 1 (the agent's turn, then the stops) began when
        # stop 0 did; remember the prompt that turn ran on, for the repeats
        # when the Loop has none of its own.
        detail = {"runs": 0, "last_start": _first_start(flight, 0) or now}
        if flight.get("session") and not str(step["config"].get("prompt") or ""):
            seen = await asyncio.to_thread(_last_prompt, flight["session"])
            if seen:
                detail["agent_prompt"] = str(seen)[:_KEEP_PROMPT]
        return dict(action, detail=detail)
    if (
        action.get("phase") != "loop"
        and repeats_prompt(flight, step)
        and F.loop_target(flight, step) is None
    ):
        # First arrival in prompt mode: the session's own turn is run 1.
        return dict(action, detail={"runs": 0, "last_start": now})
    if (
        action.get("phase") == "loop"
        and (action.get("detail") or {}).get("target") == "session"
    ):
        return await _run_prompt(flight, step, action, now)
    if action.get("phase") != "loop":
        # First arrival: count run 1 and when it began; the judge decides.
        to = F.loop_target(flight, step)
        start = _first_start(flight, to) if to is not None else 0.0
        return dict(action, detail={"runs": 0, "last_start": start or now})
    from backend.web.core import flight_driver as D

    to = F.loop_target(flight, step)
    if to is None:
        raise _kinds.StepFailed(F.NOTHING_TO_REPEAT)
    sent = False
    why = ""
    if step["config"].get("fresh") and flight["session"]:
        cmd = await asyncio.to_thread(_clear_command, flight["session"])
        if cmd:
            await asyncio.to_thread(D._deliver, flight["session"], cmd)
            sent = True
        else:
            why = await asyncio.to_thread(_no_clear, flight["session"])
    return {
        "action": "loop",
        "to": flight["steps"][to]["id"],
        "note": action.get("note") or "",
        "why": why,
        "cleared": sent,
    }


async def _observe(flight, step, ss, sess, now) -> dict:
    """What the judge needs beyond the session row: the ``until`` facts (the
    same a step's ``when`` sees) and, for ``wait_limits``, whether the
    session is usage-limited (the row the driver read for a non-agent step
    does not carry it)."""
    from backend.web.core import flight_driver as D

    cfg = step["config"]
    out: dict = {}
    if repeats_prompt(flight, step) and sess.get("present"):
        # Prompt mode reads the agent's turn like an Agent stop does.
        full = await asyncio.to_thread(D._session_obs, flight, now, True)
        out["turn_ended_at"] = float(full.get("turn_ended_at") or 0.0)
        out["worked_at"] = float(full.get("worked_at") or 0.0)
        out["activity"] = str(full.get("activity") or "")
        out["limited"] = bool(full.get("limited"))
    if cfg.get("until"):
        out["facts"] = await D.when_facts(
            flight, {"id": step["id"], "when": cfg["until"]}, sess, now
        )
    if cfg.get("wait_limits", True) and "limited" not in sess and sess.get("present"):
        full = await asyncio.to_thread(D._session_obs, flight, now, True)
        out["limited"] = bool(full.get("limited"))
    return out


KIND = _kinds.register(
    _kinds.Kind(
        kind="loop",
        spec={
            "label": "Loop",
            "actor": "robot",
            "summary": "Send the route back to an earlier stop (or to the "
            "session's agent), N times, every so often",
            "default_title": "Loop ×3",
            "family": "work",
            "risk": [],
            "default_on_fail": "halt",
            "fields": [
                F._f(
                    "back_to",
                    "select",
                    "Repeat from",
                    default="",
                    options=[],
                    dynamic="stops_before",
                ),
                F._f("times", "int", "Runs in all (0 = until stopped)", default=3),
                F._f(
                    "every_seconds",
                    "duration",
                    "At most every (0 = straight away)",
                    default=0,
                ),
                F._f("wait_limits", "bool", "Wait out usage limits", default=True),
                F._f(
                    "fresh", "bool", "Clear the agent's context each run", default=False
                ),
                F._f(
                    "until",
                    "text",
                    "Stop looping when",
                    default="",
                    placeholder="e.g. judge is yes (empty = by count)",
                ),
                F._f(
                    # Meaningful for back_to "agent" (and a Loop first on a
                    # session's chain): what the agent is sent each repeat.
                    "prompt",
                    "textarea",
                    "Prompt to send the agent",
                    default="",
                    placeholder="empty = the session's last prompt",
                ),
            ],
        },
        config=_config,
        judge=_judge,
        run=_run,
        observe=_observe,
        default_title=_title,
    )
)
