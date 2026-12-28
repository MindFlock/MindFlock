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
from typing import Dict, List, Optional

from backend.words import wait_word as _wait_word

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
    ``cwd`` that is gone fails the check (it never runs somewhere else).

    A ``cwd`` whose code isn't the person's (someone else's pull request: the
    cached :func:`backend.providers.tree_guard.untrusted` look) runs the
    command only once a person approved it with exactly that code
    (:func:`setup_trust.ask_command`); until then this run is skipped with
    the reason, ``approval`` names the open question, and the next run that
    is due after the approval goes ahead."""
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
    if cwd:
        try:
            from backend.web.core import setup_trust as _trust

            req = _trust.ask_command(
                precheck["command"],
                cwd,
                what="This schedule's precheck",
                then="; declining leaves the schedule's runs skipped",
            )
        except Exception as err:  # noqa: BLE001 — can't tell = not run
            req = {"id": "", "why": "MindFlock couldn't check the folder: %s" % err}
        if req is not None:
            return {
                "ok": False,
                "code": None,
                "detail": "%s: %s"
                % (
                    _wait_word("approval"),
                    req.get("why") or "the folder's code isn't yours",
                ),
                "timed_out": False,
                "approval": str(req.get("id") or ""),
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


# --------------------------------------------------------------------------- #
# Who may write a precheck
# --------------------------------------------------------------------------- #
#: The refusal an agent's precheck gets over HTTP (the MCP has its own words).
PRECHECK_PERSON_ONLY = (
    "a schedule's precheck runs a command on this computer before each "
    "scheduled run, so only the person sets it, in the app (the schedule's "
    "Check first). Leave precheck out: the one already saved is kept."
)

#: Environment a MindFlock session's agent (and everything it runs) carries.
_SESSION_ENV = (b"MINDFLOCK_SESSION_TITLE=", b"MINDFLOCK_SESSION_NAME=")
#: TCP state ESTABLISHED in ``/proc/net/tcp*``.
_ESTABLISHED = "01"


class PrecheckRefused(PermissionError):
    """An agent's request set or changed a precheck."""


def _client_inode(client_port: int, server_port: int, root: str) -> int:
    """The socket inode of the CLIENT end of a loopback connection from
    ``client_port`` to ``server_port`` (0 when it isn't in the tables)."""
    from backend.web.core import session_ports as _sp

    for name in ("tcp", "tcp6"):
        try:
            with open(os.path.join(root, "net", name), encoding="ascii") as fh:
                lines = fh.read().splitlines()[1:]
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10 or parts[3] != _ESTABLISHED:
                continue
            laddr, _, lport = parts[1].rpartition(":")
            _raddr, _, rport = parts[2].rpartition(":")
            try:
                if int(lport, 16) != client_port or int(rport, 16) != server_port:
                    continue
                inode = int(parts[9])
            except ValueError:
                continue
            if inode and _sp._hex_addr_is_loopback(laddr):
                return inode
    return 0


def _has_session_env(pid: int, root: str) -> bool:
    try:
        with open(os.path.join(root, str(pid), "environ"), "rb") as fh:
            env = fh.read()
    except OSError:
        return False
    return any(
        part.startswith(_SESSION_ENV) and len(part) > len(_SESSION_ENV[0])
        for part in env.split(b"\0")
    )


def calling_session(scope, panes=None, root: Optional[str] = None) -> str:
    """The MindFlock session whose agent made this HTTP request, or "" when
    it is not one MindFlock can see — then the request is the person's (the
    app, a browser, the desktop window, another of their devices).

    Linux only (``/proc``): the CLIENT end of the loopback connection is
    found in ``/proc/net/tcp*`` and the process holding it in ``/proc/*/fd``;
    it is a session's when it runs under one of this server's session panes
    (``panes``: ``{title: [pane pid]}``; default the live ones) or carries a
    session's environment (``MINDFLOCK_SESSION_TITLE`` / ``_NAME``) — a
    process an agent detached from its pane still has that. Blocking (a
    ``/proc`` walk): call it from a thread, and only when a precheck is at
    stake. Never raises."""
    try:
        from backend.web.core import memory_watch as _mw
        from backend.web.core import session_ports as _sp

        root = root or _sp.PROC_ROOT
        client = scope.get("client") or ()
        server = scope.get("server") or ()
        if len(client) < 2 or len(server) < 2 or not os.path.isdir(root):
            return ""
        inode = _client_inode(int(client[1]), int(server[1]), root)
        if not inode:
            return ""
        table = _mw._scan_proc(root) or {}
        if panes is None:
            panes = _live_panes()
        owner = 0
        # The sessions' own processes first (the usual caller), then the rest.
        kids = _mw._children_map(table)
        under: Dict[int, str] = {}
        for title, pids in (panes or {}).items():
            for pid, _comm in _sp._tree(pids, kids, table):
                under.setdefault(pid, title)
        for pid in list(under) + [p for p in table if p not in under]:
            if inode in _sp.socket_inodes(pid, root):
                owner = pid
                break
        if not owner:
            return ""
        if owner in under:
            return under[owner]
        pid, hops = owner, 0
        while pid and pid in table and hops < 64:
            if _has_session_env(pid, root):
                return "an agent session"
            parent = table[pid].ppid
            pid = 0 if parent == pid else parent
            hops += 1
        return ""
    except Exception:  # noqa: BLE001 — unknown is the person's
        return ""


def _live_panes() -> Dict[str, List[int]]:
    """``{title: [pane pid]}`` of this server's sessions."""
    from backend.session import tmux
    from backend.web import server as _srv
    from backend.web.core import memory_watch as _mw

    by_name = _mw.pane_pids()
    titles = [
        str(getattr(i, "Title", "") or "") for i in _srv.ENGINE.instances.values()
    ]
    return {t: by_name.get(tmux.to_mindflock_tmux_name(t), []) for t in titles if t}


#: What :func:`precheck_caller` answers for a request that is not a person's
#: browser (and not a session it can name).
NOT_A_BROWSER = "a caller that is not your browser"


def person_at_browser(scope) -> bool:
    """Whether a request is a person's browser: not relayed by another
    MindFlock, no bearer token (what the MCP tools, the CLI and anything an
    agent runs authenticate with; a browser signs in with a cookie), and a
    browser's own same-origin fetch. The same test minting a phone ticket
    uses (server._phone_link_person). Browsers send ``Sec-Fetch-Site`` only
    to a secure origin (https, or localhost), so a page opened over plain
    http on another machine cannot set a precheck: it fails closed."""
    headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
    if b"authorization" in headers or b"x-mindflock-remote" in headers:
        return False
    site = headers.get(b"sec-fetch-site", b"").decode("latin-1").lower()
    return site in ("same-origin", "none")


def precheck_caller(scope) -> str:
    """Who is saving a schedule, for :func:`guard_precheck`: ``""`` only for
    the person at a browser. Anything else may not set or change a precheck:
    a caller that is not a browser (:data:`NOT_A_BROWSER`: the CLI, an MCP
    tool, another device relaying, a script), or a session's agent that
    :func:`calling_session` can name (Linux), even when it forges a
    browser's headers. Blocking; call it from a thread."""
    if not person_at_browser(scope):
        return NOT_A_BROWSER
    return calling_session(scope)


def guard_precheck(
    new_sched: Optional[dict], old_sched: Optional[dict], by_agent: str
) -> Optional[dict]:
    """``new_sched`` as it may be saved. The person's request saves what it
    sends (a precheck left out is removed). An agent's (``by_agent``: its
    session) may not set or change one — :class:`PrecheckRefused` — and one
    it leaves out is KEPT from ``old_sched``, so an agent's edit never drops
    the person's check."""
    if not isinstance(new_sched, dict) or not by_agent:
        return new_sched
    kept = (old_sched or {}).get("precheck") if isinstance(old_sched, dict) else None
    given = normalize_precheck(new_sched.get("precheck"))
    if given and given != kept:
        raise PrecheckRefused(PRECHECK_PERSON_ONLY)
    out = {k: v for k, v in new_sched.items() if k != "precheck"}
    if kept:
        out["precheck"] = kept
    return out


def precheck_at_stake(new_sched, old_sched) -> bool:
    """Whether a save touches a precheck at all (only then is the caller
    looked up)."""
    return bool(
        (isinstance(new_sched, dict) and new_sched.get("precheck"))
        or (isinstance(old_sched, dict) and old_sched.get("precheck"))
    )
