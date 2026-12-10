"""Schedule hygiene: a precheck that decides whether a run is worth an agent,
and a spread so schedules set on the hour don't all start at once.

Both are pure helpers here; the schedule loop
(:mod:`backend.web.core.template_schedule`, for templates and scheduled
routes) is what calls them. The shapes they read live on a schedule object
beside its ``at`` / ``cron`` / ``once``:

* ``precheck: {"command": str, "timeout_s"?: int}`` — a shell command run in
  the template's (or route's) folder before a SCHEDULED run. Exit 0: the
  run goes ahead. Anything else, a timeout, or a command that can't start:
  the run is skipped and the history says why (``skipped_precheck`` with the
  command's last output line). **Run now never runs it** — a person pressing
  Run now wants the run, and can test the schedule that way. A precheck is
  the cheap gate: "is there anything new on the queue?", "did main move?"

* ``spread: true`` — the run starts up to :data:`SPREAD_MAX_S` after its
  slot, by a stable offset from a hash of its key (template name or plan
  id). Ten schedules at 09:00 with it on start across five minutes instead
  of in the same second (one memory spike, one burst of launches through
  the gate). The offset never changes for a schedule, so its cadence is
  still exact; a run inside its window reads "starting now", never
  "overdue" (:func:`within_spread`). Off unless set; a one-off (``once``)
  is never spread — someone picked that moment.

Both are the person's: the schedule editor in the app writes them, the MCP
tools refuse to (``backend/mcp/flights.py``), and they live only in the
person's own template / route store — never read from a repository.
"""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
from typing import Optional

#: The most a run on the hour is moved later.
SPREAD_MAX_S = 300
#: A precheck's default and maximum time.
PRECHECK_TIMEOUT_S = 60
PRECHECK_TIMEOUT_MAX_S = 600
PRECHECK_COMMAND_MAX = 2000
#: The history's word for a run the precheck skipped.
SKIPPED_PRECHECK = "skipped_precheck"
_OUTPUT_TAIL = 300


# --------------------------------------------------------------------------- #
# Precheck
# --------------------------------------------------------------------------- #
def normalize_precheck(raw) -> Optional[dict]:
    """``raw`` as the stored precheck, None for none (absent, empty).
    Raises ``ValueError`` naming the problem otherwise."""
    if raw in (None, "", {}, False):
        return None
    if isinstance(raw, str):
        raw = {"command": raw}
    if not isinstance(raw, dict):
        raise ValueError("precheck must be a command or {command, timeout_s}")
    command = str(raw.get("command") or "").strip()
    if not command:
        return None
    if len(command) > PRECHECK_COMMAND_MAX:
        raise ValueError(
            "precheck.command is too long (max %d characters)" % PRECHECK_COMMAND_MAX
        )
    if "\n" in command or "\r" in command:
        raise ValueError("precheck.command must be one line")
    try:
        raw_t = raw.get("timeout_s")
        timeout = PRECHECK_TIMEOUT_S if raw_t in (None, "") else int(raw_t)
    except (TypeError, ValueError):
        raise ValueError("precheck.timeout_s must be a number of seconds") from None
    if not 1 <= timeout <= PRECHECK_TIMEOUT_MAX_S:
        raise ValueError(
            "precheck.timeout_s must be between 1 and %d" % PRECHECK_TIMEOUT_MAX_S
        )
    out = {"command": command}
    if timeout != PRECHECK_TIMEOUT_S:
        out["timeout_s"] = timeout
    return out


def _tail(raw: bytes) -> str:
    text = (raw or b"").decode("utf-8", "replace").strip()
    last = text.splitlines()[-1] if text else ""
    return last[-_OUTPUT_TAIL:]


def run_precheck(precheck: Optional[dict], cwd: str = "") -> dict:
    """Run ``precheck`` (:func:`normalize_precheck`'s shape) in ``cwd`` →
    ``{"ok", "code", "detail", "timed_out"}``. No precheck: ok. Blocking (up
    to its timeout) — call it from a thread. Never raises.

    The command runs through ``sh -c`` (``cmd /c`` on Windows) in its own
    process group, so a
    timeout kills everything it started; stdin is closed; output is kept only
    as its last line, for the history. ``cwd`` empty: the home folder; a
    ``cwd`` that is gone fails the check (it never runs somewhere else)."""
    if not precheck or not precheck.get("command"):
        return {"ok": True, "code": 0, "detail": "", "timed_out": False}
    timeout = int(precheck.get("timeout_s") or PRECHECK_TIMEOUT_S)
    if cwd and not os.path.isdir(cwd):
        return {
            "ok": False,
            "code": None,
            "detail": "precheck folder is missing: %s" % cwd,
            "timed_out": False,
        }
    workdir = cwd or os.path.expanduser("~")
    try:
        argv = (
            ["cmd", "/c", precheck["command"]]
            if os.name == "nt"
            else ["sh", "-c", precheck["command"]]
        )
        proc = subprocess.Popen(
            argv,
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
    except OSError as err:
        return {
            "ok": False,
            "code": None,
            "detail": "precheck could not start: %s" % err,
            "timed_out": False,
        }
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            if hasattr(os, "killpg"):
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except OSError:
            proc.kill()
        out, _ = proc.communicate()
        return {
            "ok": False,
            "code": None,
            "detail": "precheck timed out after %d s" % timeout,
            "timed_out": True,
        }
    code = proc.returncode
    tail = _tail(out)
    if code == 0:
        return {"ok": True, "code": 0, "detail": tail, "timed_out": False}
    return {
        "ok": False,
        "code": code,
        "detail": "precheck exited %d%s" % (code, (": " + tail) if tail else ""),
        "timed_out": False,
    }


# --------------------------------------------------------------------------- #
# Spread
# --------------------------------------------------------------------------- #
def normalize_spread(raw) -> bool:
    """Whether a schedule asks to be spread (only a literal ``True`` does)."""
    return raw is True


def spread_offset(key: str, sched: Optional[dict], window: int = SPREAD_MAX_S) -> int:
    """Seconds after its slot that ``sched`` (named ``key``) really starts:
    a stable value in ``[0, window)`` from a hash of ``key`` when the
    schedule says ``spread: true`` (never for a one-off), else 0."""
    if (
        window <= 0
        or not isinstance(sched, dict)
        or sched.get("spread") is not True
        or sched.get("once")
    ):
        return 0
    digest = hashlib.sha256(("mindflock-spread:" + str(key)).encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % int(window)


def due_after_spread(
    slot_epoch: float, key: str, sched: Optional[dict], now: float
) -> bool:
    """Whether the run for ``slot_epoch`` may start at ``now``."""
    return now >= slot_epoch + spread_offset(key, sched)


def within_spread(
    slot_epoch: float, key: str, sched: Optional[dict], now: float
) -> bool:
    """Whether ``now`` is inside the slot's spread window (the UI says
    "starting now", not "overdue")."""
    off = spread_offset(key, sched)
    return off > 0 and slot_epoch <= now < slot_epoch + off
