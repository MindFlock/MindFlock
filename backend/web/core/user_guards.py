"""Guard hooks the PERSON configures (PLAN #19): their own scripts that run
before a session is created, before an agent is launched and before a prompt
is sent, and answer allow, deny (with a reason the asker sees) or, for a
prompt, a rewritten prompt.

What already existed, and why this is not it: the shell hooks in
``~/.mindflock/hooks/<event>/`` (:mod:`backend.web.core.events`) fire AFTER
the fact and are fire-and-forget — their exit code and output are never read.
Fences and red zones guard the agent's own file edits. Nothing let a team's
policy script refuse a create, a launch or a prompt; this module does.

Where the hooks live: ONLY in MindFlock's own config —
``<config dir>/user_guards.json`` (``$MINDFLOCK_USER_GUARDS_FILE`` overrides,
for tests) — written by the owner-only routes in
:mod:`backend.web.routes.user_guards` (``auth.may_configure``, as red zones
and Settings are). Never read from a repository (repository text would be
running code on the owner's machine), and no MCP tool reads or writes them::

    {"hooks": [{"id": "g1a2b3", "name": "no secrets", "event": "prompt.send",
                "command": "~/bin/check-prompt", "timeout": 5,
                "fail": "open", "enabled": true}]}

The protocol (one run per configured hook, in list order, per event):

* **stdin**: one JSON document — ``{"event", "title", "repo", "agent",
  "source", "prompt"?, "launch_args"?, "test"?}``. ``prompt`` is the prompt
  text for ``prompt.send`` (and the initial task, when there is one, for
  ``session.create``).
* **exit 0**, empty stdout or ``{"decision": "allow"}``: allow. For
  ``prompt.send`` a ``"prompt": "<text>"`` replaces the prompt; the next
  hook sees the rewritten text, and the caller keeps the original beside it.
* **exit 2**, or ``{"decision": "deny", "reason": "..."}`` on stdout (any
  exit code): deny. The reason (JSON ``reason``, else the last stderr line)
  goes back to whoever asked.
* **Anything else** — another exit code, unreadable stdout, a timeout
  (default :data:`DEFAULT_TIMEOUT` s; the process group is killed), a command
  that cannot start — is a FAILURE, handled by the hook's ``fail`` setting:
  ``"open"`` (the default) lets the action through and carries a warning so
  a broken script cannot silently stop the unattended ticket pipeline;
  ``"closed"`` denies it, with the failure as the reason.

Cost with no hooks configured: one ``os.stat`` of a file that does not exist;
nothing else runs and nothing in the calling path changes. The scripts run in
a worker thread (:func:`acheck` uses ``asyncio.to_thread``), never on the
event loop.

Every run is recorded per hook (:func:`status`: last result, reason, time,
duration) and the denials and failures in a short in-memory list
(:func:`recent`) — what Settings → Agent orchestration → Guard hooks shows.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from backend import log
from backend.fsutil import stat_sig
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard

#: The events a hook can guard, in the order they happen.
EVENTS = ("session.create", "agent.launch", "prompt.send")
#: What a hook may answer per event: ``prompt.send`` alone may rewrite.
REWRITES = frozenset({"prompt.send"})

DEFAULT_TIMEOUT = 5.0
MIN_TIMEOUT = 0.5
MAX_TIMEOUT = 60.0
MAX_HOOKS = 32
MAX_COMMAND = 2000
#: How much of a hook's stdout is read as its answer.
MAX_STDOUT = 256 * 1024
#: Longest reason passed on to the asker.
MAX_REASON = 500
#: Entries kept in :func:`recent`.
RECENT_MAX = 50

_FileName = "user_guards.json"
#: The last run of each hook and the recent denials/failures, beside the
#: hooks file: it survives a restart, and the ticket pipeline (its own
#: process) writes its runs there too, so Settings shows them.
_RunsName = "user_guards_runs.json"

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "hooks": []}
#: hook id -> last run
_STATUS: Dict[str, dict] = {}
_RECENT: List[dict] = []
#: The runs file as last read or written (path, mtime_ns, size).
_RUNS_KEY: Dict[str, Any] = {"key": None}


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    env = os.environ.get("MINDFLOCK_USER_GUARDS_FILE")
    if env:
        return guard(env, "user guards")
    return guard(os.path.join(GetConfigDir(), _FileName), "user guards")


def runs_path() -> str:
    return os.path.join(os.path.dirname(store_path()), _RunsName)


def _runs_key(path: str, wrote: bool = False):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (path,) + stat_sig(st, None if wrote else path)


def _sync_runs_locked() -> None:
    """Reload the runs file when another process (or a restart) changed it.
    Caller holds :data:`_LOCK`."""
    path = runs_path()
    key = _runs_key(path)
    if key is None or key == _RUNS_KEY["key"]:
        return
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    status = data.get("status") if isinstance(data.get("status"), dict) else {}
    _STATUS.clear()
    _STATUS.update({str(k): v for k, v in status.items() if isinstance(v, dict)})
    recent = data.get("recent") if isinstance(data.get("recent"), list) else []
    _RECENT[:] = [e for e in recent if isinstance(e, dict)][-RECENT_MAX:]
    _RUNS_KEY["key"] = key


def _write_runs_locked() -> None:
    from backend.fsutil import atomic_write_json

    path = runs_path()
    try:
        atomic_write_json(
            path, {"status": _STATUS, "recent": _RECENT}, indent=1, mode=0o600
        )
        _RUNS_KEY["key"] = _runs_key(path, wrote=True)
    except Exception as err:  # noqa: BLE001 — memory still has it
        _log("guard hooks: could not save the last runs: %s", err)


def _clean_hook(raw: Any) -> Tuple[Optional[dict], str]:
    """``(hook, "")`` or ``(None, why)`` for one entry as stored or sent."""
    if not isinstance(raw, dict):
        return None, "each hook is an object"
    event = str(raw.get("event") or "").strip()
    if event not in EVENTS:
        return None, "event must be one of %s" % ", ".join(EVENTS)
    command = str(raw.get("command") or "").strip()
    if not command:
        return None, "command is empty"
    if len(command) > MAX_COMMAND:
        return None, "command is longer than %d characters" % MAX_COMMAND
    try:
        timeout = float(raw.get("timeout") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        return None, "timeout must be a number of seconds"
    if not (MIN_TIMEOUT <= timeout <= MAX_TIMEOUT):
        return None, "timeout must be between %g and %g seconds" % (
            MIN_TIMEOUT,
            MAX_TIMEOUT,
        )
    fail = str(raw.get("fail") or "open").strip()
    if fail not in ("open", "closed"):
        return None, "fail must be 'open' or 'closed'"
    hid = str(raw.get("id") or "").strip()
    if not hid or len(hid) > 40 or not hid.replace("-", "").replace("_", "").isalnum():
        hid = "g" + secrets.token_hex(4)
    name = str(raw.get("name") or "").strip()[:80]
    return (
        {
            "id": hid,
            "name": name,
            "event": event,
            "command": command,
            "timeout": timeout,
            "fail": fail,
            "enabled": raw.get("enabled", True) is not False,
        },
        "",
    )


def validate(hooks: Any) -> Tuple[List[dict], str]:
    """``(clean hooks, "")`` or ``([], error)`` for a list sent to the route."""
    if not isinstance(hooks, list):
        return [], "hooks must be a list"
    if len(hooks) > MAX_HOOKS:
        return [], "at most %d hooks" % MAX_HOOKS
    out: List[dict] = []
    seen = set()
    for i, raw in enumerate(hooks):
        hook, why = _clean_hook(raw)
        if hook is None:
            return [], "hook %d: %s" % (i + 1, why)
        while hook["id"] in seen:
            hook["id"] = "g" + secrets.token_hex(4)
        seen.add(hook["id"])
        out.append(hook)
    return out, ""


def load() -> List[dict]:
    """The configured hooks (``[]`` when none, or the file is unreadable —
    logged). Re-read only when the file's mtime/size changes."""
    try:
        path = store_path()
        st = os.stat(path)
    except OSError:
        with _LOCK:
            _CACHE["key"], _CACHE["hooks"] = None, []
        return []
    key = (path,) + stat_sig(st, path)
    with _LOCK:
        if _CACHE["key"] == key:
            return [dict(h) for h in _CACHE["hooks"]]
    hooks: List[dict] = []
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        for entry in (raw or {}).get("hooks") or []:
            hook, why = _clean_hook(entry)
            if hook is None:
                _log("guard hooks: skipping a stored hook (%s)", why)
                continue
            hooks.append(hook)
    except (OSError, ValueError, AttributeError) as err:
        _log("guard hooks: %s unreadable (%s): no hooks run", path, err)
        hooks = []
    with _LOCK:
        _CACHE["key"], _CACHE["hooks"] = key, hooks
    return [dict(h) for h in hooks]


def save(hooks: List[dict]) -> List[dict]:
    """Write the (already validated) hooks, owner-readable only."""
    from backend.fsutil import atomic_write_json

    atomic_write_json(store_path(), {"hooks": hooks}, indent=1, mode=0o600)
    with _LOCK:
        _CACHE["key"] = None
        _LAUNCH_DENIED.clear()
        _sync_runs_locked()
        live = {h["id"] for h in hooks}
        gone = [k for k in _STATUS if k not in live]
        for hid in gone:
            _STATUS.pop(hid, None)
        if gone:
            _write_runs_locked()
    return load()


def hooks_for(event: str) -> List[dict]:
    """The enabled hooks for ``event``, in order."""
    return [h for h in load() if h["event"] == event and h["enabled"]]


# --------------------------------------------------------------------------- #
# running one hook
# --------------------------------------------------------------------------- #
@dataclass
class Run:
    """One hook's raw outcome."""

    outcome: str  # "allow" | "deny" | "failed"
    reason: str = ""
    prompt: Optional[str] = None
    code: Optional[int] = None
    ms: int = 0
    stdout: str = ""
    stderr: str = ""


def _tail(text: str, n: int = MAX_REASON) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else "…" + text[-n:]


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return _tail(lines[-1]) if lines else ""


def run_hook(hook: dict, doc: dict) -> Run:
    """Run ``hook`` once with ``doc`` on stdin (blocking: off the event loop).

    The command runs through the shell, as the person typed it, in their
    home folder, in its own process group (killed whole on timeout)."""
    t0 = time.monotonic()
    payload = json.dumps(doc, ensure_ascii=False).encode("utf-8")
    env = dict(os.environ)
    env["MINDFLOCK_GUARD_EVENT"] = str(doc.get("event") or "")
    env["MINDFLOCK_GUARD_HOOK"] = str(hook.get("id") or "")
    try:
        proc = subprocess.Popen(
            hook["command"],
            shell=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=os.path.expanduser("~"),
            env=env,
            start_new_session=True,
        )
    except OSError as err:
        return Run("failed", reason="could not start: %s" % err)
    try:
        out, errb = proc.communicate(payload, timeout=float(hook["timeout"]))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        try:
            proc.communicate(timeout=2)
        except Exception:  # noqa: BLE001
            pass
        return Run(
            "failed",
            reason="timed out after %gs" % float(hook["timeout"]),
            ms=int((time.monotonic() - t0) * 1000),
        )
    ms = int((time.monotonic() - t0) * 1000)
    stdout = (out or b"")[:MAX_STDOUT].decode("utf-8", "replace")
    stderr = (errb or b"")[-8192:].decode("utf-8", "replace")
    code = proc.returncode
    answer: Optional[dict] = None
    text = stdout.strip()
    if text:
        try:
            parsed = json.loads(text)
            answer = parsed if isinstance(parsed, dict) else None
        except ValueError:
            answer = None
    base = dict(
        code=code, ms=ms, stdout=_tail(stdout, 2000), stderr=_tail(stderr, 2000)
    )
    decision = str((answer or {}).get("decision") or "").lower()
    reason = str((answer or {}).get("reason") or "").strip()
    if decision == "deny" or (code == 2 and decision != "allow"):
        return Run("deny", reason=_tail(reason) or _last_line(stderr), **base)
    if code == 2:  # exit 2 and {"decision": "allow"}: contradictory
        return Run("failed", reason="exited 2 but answered allow", **base)
    if code != 0:
        why = _last_line(stderr)
        return Run(
            "failed", reason="exited %s%s" % (code, (": " + why) if why else ""), **base
        )
    if text and answer is None:
        return Run("failed", reason="stdout is not a JSON object", **base)
    if decision not in ("", "allow"):
        return Run("failed", reason="unknown decision %r" % decision[:40], **base)
    rewritten = (answer or {}).get("prompt")
    if rewritten is not None and not isinstance(rewritten, str):
        return Run("failed", reason="prompt must be a string", **base)
    return Run("allow", reason=_tail(reason), prompt=rewritten, **base)


# --------------------------------------------------------------------------- #
# the verdict the call sites read
# --------------------------------------------------------------------------- #
@dataclass
class Verdict:
    """What the call site does: go ahead (with ``prompt`` when it was
    rewritten) or not, and the warnings of fail-open failures to pass on."""

    allowed: bool = True
    reason: str = ""
    hook: str = ""  # name (or id) of the deciding hook
    prompt: Optional[str] = None  # the prompt to send, when rewritten
    rewritten: bool = False
    warnings: List[str] = field(default_factory=list)
    ran: int = 0
    event: str = ""  # the event that decided (set by check_start/check)

    def body(self) -> dict:
        """The ``guard`` object a response carries."""
        out: Dict[str, Any] = {"allowed": self.allowed}
        if not self.allowed:
            out["reason"] = self.reason
            out["hook"] = self.hook
        if self.rewritten:
            out["rewritten"] = True
        if self.warnings:
            out["warnings"] = list(self.warnings)
        return out

    def sent_body(self, original: str, sent: str) -> dict:
        """The ``guard`` object of an allowed send: warnings, and for a
        rewrite the original prompt beside the one that was typed."""
        out = self.body()
        if self.rewritten:
            out["original"], out["sent_text"] = original, sent
        return out

    def refusal(self, what: str = "") -> dict:
        """The 403 body of a denial."""
        return {
            "error": self.message(what),
            "reason": "guard_denied",
            "guard": self.body(),
        }

    def message(self, what: str = "") -> str:
        """The refusal line the asker reads. ``what`` defaults from the
        deciding event ("Session", "Agent launch", "Prompt")."""
        if self.event == CLOSING:
            return self.reason  # MindFlock's own sentence, not a hook's
        what = what or _WHAT.get(self.event, "Action")
        who = ("guard hook “%s”" % self.hook) if self.hook else "a guard hook"
        return "%s refused by your %s: %s" % (
            what,
            who,
            self.reason or "no reason given",
        )


ALLOW = Verdict()

#: The ``event`` of a start refused because the last session of that name is
#: still being torn down (:func:`_closing`). Not a hook's verdict.
CLOSING = "session.closing"


def _closing(title: str) -> Optional[Verdict]:
    """Every start path calls :func:`check_start` before its session exists,
    so the wait for a pending teardown of the same title lives here, once
    (core.session_teardown.start_refusal), not in each path. None when the
    title is free; a deny when it is still closing after the wait."""
    try:
        from backend.web.core import session_teardown as _teardown

        why = _teardown.start_refusal(title)
    except Exception:  # noqa: BLE001 — a guard must never break a start
        return None
    if not why:
        return None
    return Verdict(allowed=False, reason=why, event=CLOSING)


#: How a refusal names what was refused, per event.
_WHAT = {
    "session.create": "Session",
    "agent.launch": "Agent launch",
    "prompt.send": "Prompt",
}


def _label(hook: dict) -> str:
    return hook.get("name") or hook.get("command", "")[:40] or hook.get("id", "")


def _log(fmt: str, *args) -> None:
    logger = log.ErrorLog or log.InfoLog
    if logger is not None:
        try:
            logger.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def _record(hook: dict, doc: dict, run: Run, effect: str) -> None:
    entry = {
        "at": time.time(),
        "event": doc.get("event"),
        "title": doc.get("title") or "",
        "result": run.outcome,
        "effect": effect,  # allowed | denied | rewritten | failed-open | failed-closed
        "reason": run.reason,
        "ms": run.ms,
        "code": run.code,
        "test": bool(doc.get("test")),
    }
    with _LOCK:
        _sync_runs_locked()
        _STATUS[hook["id"]] = entry
        if effect not in ("allowed", "rewritten") and not doc.get("test"):
            _RECENT.append(dict(entry, hook=_label(hook)))
            del _RECENT[:-RECENT_MAX]
        _write_runs_locked()


def check(event: str, doc: dict) -> Verdict:
    """Run every enabled hook for ``event`` (blocking). The first deny wins
    (later hooks do not run); for ``prompt.send`` each hook sees the prompt
    as the previous one left it."""
    hooks = hooks_for(event)
    if not hooks:
        return Verdict()
    doc = dict(doc, event=event)
    verdict = Verdict(event=event)
    original = doc.get("prompt")
    for hook in hooks:
        run = run_hook(hook, doc)
        verdict.ran += 1
        label = _label(hook)
        if run.outcome == "deny":
            verdict.allowed, verdict.reason, verdict.hook = False, run.reason, label
            _record(hook, doc, run, "denied")
            _log(
                "guard hook %s denied %s for %r: %s",
                label,
                event,
                doc.get("title"),
                run.reason,
            )
            return verdict
        if run.outcome == "failed":
            if hook["fail"] == "closed":
                verdict.allowed, verdict.hook = False, label
                verdict.reason = (
                    "the hook failed (%s) and is set to fail closed" % run.reason
                )
                _record(hook, doc, run, "failed-closed")
                _log("guard hook %s failed closed on %s: %s", label, event, run.reason)
                return verdict
            verdict.warnings.append(
                "guard hook “%s” failed (%s); let through" % (label, run.reason)
            )
            _record(hook, doc, run, "failed-open")
            _log("guard hook %s failed open on %s: %s", label, event, run.reason)
            continue
        if (
            event in REWRITES
            and run.prompt is not None
            and run.prompt != doc.get("prompt")
        ):
            doc["prompt"] = run.prompt
            _record(hook, doc, run, "rewritten")
            continue
        _record(hook, doc, run, "allowed")
    if event in REWRITES and doc.get("prompt") != original:
        verdict.prompt, verdict.rewritten = doc.get("prompt"), True
    return verdict


async def acheck(event: str, doc: dict) -> Verdict:
    """:func:`check` for async callers: no hooks → answered inline (no
    thread, no await on anything); otherwise the scripts run in a worker
    thread."""
    if not hooks_for(event):
        return ALLOW
    return await asyncio.to_thread(check, event, doc)


def document(
    event: str,
    *,
    title: str = "",
    repo: str = "",
    agent: str = "",
    source: str = "",
    prompt: Optional[str] = None,
    **extra: Any,
) -> dict:
    """The stdin document for one event."""
    doc: Dict[str, Any] = {
        "event": event,
        "title": title or "",
        "repo": repo or "",
        "agent": agent or "",
        "source": source or "",
    }
    if prompt is not None:
        doc["prompt"] = prompt
    doc.update({k: v for k, v in extra.items() if v is not None})
    return doc


def _repo_of(inst) -> str:
    for getter in ("GetRepoPath", "GetWorktreePath"):
        try:
            got = getattr(inst, getter)()
            if got:
                return str(got)
        except Exception:  # noqa: BLE001
            continue
    return str(getattr(inst, "Path", "") or "")


# --------------------------------------------------------------------------- #
# call-site helpers (one small additive call at each site)
# --------------------------------------------------------------------------- #
def check_start(
    *,
    title: str,
    repo: str,
    agent: str,
    prompt: str = "",
    launch_args: Optional[list] = None,
    source: str = "",
) -> Verdict:
    """A new session about to be made: ``session.create`` then
    ``agent.launch`` (blocking). The verdict of the first deny, with
    ``event`` naming which one, or an allow carrying both events' fail-open
    warnings. Returns :data:`ALLOW` at once when neither event has hooks."""
    closing = _closing(title)
    if closing is not None:
        return closing
    if not hooks_for("session.create") and not hooks_for("agent.launch"):
        return ALLOW
    warnings: List[str] = []
    for event in ("session.create", "agent.launch"):
        doc = document(
            event,
            title=title,
            repo=repo,
            agent=agent,
            source=source,
            prompt=(prompt or None) if event == "session.create" else None,
            launch_args=(
                list(launch_args) if event == "agent.launch" and launch_args else None
            ),
        )
        verdict = check(event, doc)
        warnings.extend(verdict.warnings)
        if not verdict.allowed:
            verdict.event, verdict.warnings = event, warnings
            return verdict
    return Verdict(warnings=warnings)


async def refuse_create(
    *,
    title: str,
    repo: str,
    agent: str,
    prompt: str = "",
    launch_args: Optional[list] = None,
    source: str = "",
):
    """``session_create._create``: :func:`check_start` before anything is
    made, off the event loop. Returns ``(refusal, warnings)``: ``refusal`` is
    the 403 JSONResponse to return (None to go ahead)."""
    from fastapi.responses import JSONResponse

    if not hooks_for("session.create") and not hooks_for("agent.launch"):
        # No hooks: still the shared wait for a title that is closing, and
        # only a thread hop when there is one to wait for.
        from backend.web.core import session_teardown as _teardown

        if not _teardown.pending(title):
            return None, []
    verdict = await asyncio.to_thread(
        check_start,
        title=title,
        repo=repo,
        agent=agent,
        prompt=prompt,
        launch_args=launch_args,
        source=source,
    )
    if verdict.allowed:
        return None, list(verdict.warnings)
    if verdict.event == CLOSING:
        return (
            JSONResponse(
                {"error": verdict.reason, "detail": verdict.reason, "closing": True},
                status_code=409,
            ),
            [],
        )
    body = verdict.refusal()
    body["guard"]["event"] = verdict.event
    if verdict.warnings:
        body["guard"]["warnings"] = list(verdict.warnings)
    return JSONResponse(body, status_code=403), list(verdict.warnings)


#: A denied relaunch is remembered this long per session, so an automatic
#: retry (the queue drain rebooting a dead agent every pass) does not rerun
#: the script every few seconds. Any change to the hooks file forgets it.
DENY_MEMO_SECONDS = 30.0
#: title -> (hooks file key, agent, until, verdict)
_LAUNCH_DENIED: Dict[str, tuple] = {}


def check_launch(inst, source: str = "") -> Verdict:
    """``agent.launch`` for a launch outside create: every relaunch through
    ``agent_sessions._ensure_agent_session`` (revive, Start, wake, a queued
    prompt's reboot) and the ticket pipeline's own Start. Blocking; returns
    :data:`ALLOW` at once when no hook is configured. A deny is remembered
    for :data:`DENY_MEMO_SECONDS` (same session, same agent, same hooks)."""
    if not hooks_for("agent.launch"):
        return ALLOW
    title = getattr(inst, "Title", "") or ""
    agent = getattr(inst, "Program", "") or ""
    with _LOCK:
        key = _CACHE["key"]
        memo = _LAUNCH_DENIED.get(title)
    now = time.monotonic()
    if memo and memo[0] == key and memo[1] == agent and now < memo[2]:
        return memo[3]
    verdict = check(
        "agent.launch",
        document(
            "agent.launch",
            title=title,
            repo=_repo_of(inst),
            agent=agent,
            source=source,
        ),
    )
    with _LOCK:
        if verdict.allowed:
            _LAUNCH_DENIED.pop(title, None)
        elif title:
            _LAUNCH_DENIED[title] = (key, agent, now + DENY_MEMO_SECONDS, verdict)
    return verdict


async def check_prompt_async(inst, title: str, text: str, source: str = "") -> Verdict:
    """``prompt.send`` for the send route (async)."""
    if not hooks_for("prompt.send"):
        return ALLOW
    return await asyncio.to_thread(check_prompt, inst, title, text, source)


def check_prompt(inst, title: str, text: str, source: str = "") -> Verdict:
    """``prompt.send`` (blocking)."""
    if not hooks_for("prompt.send"):
        return ALLOW
    return check(
        "prompt.send",
        document(
            "prompt.send",
            title=title,
            repo=_repo_of(inst) if inst is not None else "",
            agent=(getattr(inst, "Program", "") or "") if inst is not None else "",
            source=source,
            prompt=text,
        ),
    )


#: How every note MindFlock writes itself opens (``[MindFlock note: …]``,
#: ``[MindFlock PR watch]``, ``[MindFlock route]``, ``[MindFlock message …]``).
MINDFLOCK_LEAD = "[MindFlock "


def mindflock_note(text: str) -> str:
    """Why ``text`` is MindFlock's own (not checked), or ``""``: it opens
    with MindFlock's ``[MindFlock …]`` envelope (the restart continue, a PR
    watch result, a route's stop notes, mail), or it is one of the fixed
    texts MindFlock queues (a team-run nudge or commit-hook fix, a Verify
    stop's nudge, the old continue wording)."""
    t = str(text or "").lstrip()
    if t.startswith(MINDFLOCK_LEAD):
        return "a MindFlock note"
    fixed = []
    try:
        from backend.web.core import team_runs as _runs

        fixed.append(_runs.NUDGE_TEXT)
        if t.startswith(_runs.FIX_HOOK_TEXT.split("{", 1)[0]):
            return "a team run's commit-hook fix"
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import flights as _flights

        fixed.append(_flights.VERIFY_NUDGE)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import revive as _revive

        fixed.extend(_revive._LEGACY_CONTINUE_PROMPTS)
    except Exception:  # noqa: BLE001
        pass
    return "a fixed MindFlock prompt" if t.strip() in fixed else ""


def queued_prompt(title: str, inst, item: dict, text: str) -> Optional[str]:
    """The queue driver's one call, just before it types a queued item:
    the text to type (rewritten or not), or None when a hook denied it.
    MindFlock's own queued notes are not checked (:func:`mindflock_note`):
    a deny there would switch off the queue on MindFlock's own "carry on".

    A denial never drops the item: the session's queue is switched off
    (``prompt_queue.set_flags(enabled=False)``) so the item stays at the
    head and is not retried in a loop, and the denial is in :func:`recent`
    with its reason (Settings → Guard hooks) and the server log. A rewrite
    leaves the queued item's text (the original) as it was."""
    if not hooks_for("prompt.send"):
        return text
    if mindflock_note(text):
        return text
    verdict = check_prompt(inst, title, text, source="queue")
    if verdict.allowed:
        return verdict.prompt if verdict.rewritten else text
    try:
        from backend.web.core import prompt_queue as _pq

        _pq.set_flags(title, enabled=False)
    except Exception as err:  # noqa: BLE001
        _log("guard hooks: could not pause %r's queue: %s", title, err)
    _log(
        "guard hooks: queued prompt %s for %r held (queue paused): %s",
        item.get("id"),
        title,
        verdict.reason,
    )
    return None


# --------------------------------------------------------------------------- #
# what Settings shows
# --------------------------------------------------------------------------- #
def status() -> Dict[str, dict]:
    with _LOCK:
        _sync_runs_locked()
        return {k: dict(v) for k, v in _STATUS.items()}


def recent() -> List[dict]:
    """Denials and failures, newest first (this process's and the ticket
    pipeline's, from the runs file)."""
    with _LOCK:
        _sync_runs_locked()
        return [dict(e) for e in reversed(_RECENT)]


SAMPLE_PROMPT = "Sample prompt from MindFlock's “test this hook” button."


def try_hook(hook: dict) -> dict:
    """Run ``hook`` once on a sample event (blocking) and say what it
    answered — nothing is created, launched or sent."""
    doc = document(
        hook["event"],
        title="guard-test",
        repo=os.path.expanduser("~"),
        agent="claude",
        source="test",
        prompt=(
            SAMPLE_PROMPT
            if hook["event"] in ("prompt.send", "session.create")
            else None
        ),
        test=True,
    )
    run = run_hook(hook, doc)
    if run.outcome == "failed":
        effect = "failed-closed" if hook["fail"] == "closed" else "failed-open"
    elif run.outcome == "deny":
        effect = "denied"
    elif (
        hook["event"] in REWRITES
        and run.prompt is not None
        and run.prompt != SAMPLE_PROMPT
    ):
        effect = "rewritten"
    else:
        effect = "allowed"
    _record(hook, doc, run, effect)
    out = {
        "result": run.outcome,
        "effect": effect,
        "reason": run.reason,
        "code": run.code,
        "ms": run.ms,
        "stdout": run.stdout,
        "stderr": run.stderr,
        "sent": doc,
    }
    if effect == "rewritten":
        out["prompt"] = run.prompt
    return out


def _reset_for_tests() -> None:
    with _LOCK:
        _LAUNCH_DENIED.clear()
        _CACHE["key"], _CACHE["hooks"] = None, []
        _STATUS.clear()
        del _RECENT[:]
        _RUNS_KEY["key"] = None
