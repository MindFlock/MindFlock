"""The session host with its panes in herdr (docs/herdr.md).

:class:`HerdrHost` is :class:`backend.session.winmux.host.Host` — the same
names, targets, options, hooks, buffers, clients and tmux command layer — with
the pane itself replaced:

* A session is a tab in a herdr space (workspace) opened in its folder; its
  shell session (``<name>_sh``) is a second tab in the same space.
* Reading the screen, typing, scrolling and closing are requests on herdr's
  socket (:mod:`.api`).
* While somebody watches from MindFlock, one ``herdr terminal session
  control`` stream per pane carries the picture and sets the size; if another
  program takes that role over, the pane is only observed until somebody types
  in it from MindFlock.

A pane is known by herdr's ``terminal_id``: it follows a pane the person moves
to another space, and it changes when herdr itself restarts (which restores
the layout with new shells in it, not the programs).

``<run dir>/herdr.json`` keeps what a new host needs to find the sessions
again. herdr owns the processes, so a host that stops loses nothing.
"""

from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from backend.session.herdr import api
from backend.session.herdr.api import HerdrError
from backend.session.winmux import proto
from backend.session.winmux import host as base

__all__ = ["HerdrHost", "build_id", "main"]

#: The names MindFlock gives its sessions, and their shell tabs.
NAME_PREFIX = "mindflock_"
SHELL_SUFFIX = "_sh"

#: What a client's terminal is put in before the first frame. As under tmux:
#: the alternate screen (the history is herdr's, not the client's) with the
#: mouse reported, so the wheel reaches :meth:`HerdrHost.client_input`, and
#: pastes marked, so a pasted newline never submits.
CLIENT_ON = (
    b"\x1b[?1049h\x1b[0m\x1b[H\x1b[2J\x1b[?1000h\x1b[?1002h\x1b[?1006h\x1b[?2004h"
)
CLIENT_OFF = "\x1b[?2004l\x1b[?1006l\x1b[?1002l\x1b[?1000l\x1b[?25h\x1b[0m\x1b[?1049l"

PASTE_ON, PASTE_OFF = b"\x1b[200~", b"\x1b[201~"
#: herdr refuses a paste over 1 MiB; ``pane.send_text`` requests are capped
#: there too, so longer text goes in pieces.
PASTE_MAX = 1 << 20
TEXT_CHUNK = 64 << 10
#: Frames kept to paint a client that joins (since the last full frame).
REPLAY_MAX = 2 << 20
#: How long herdr may be unreachable (it re-executes itself to update) before
#: its sessions are taken for gone.
LOST_AFTER_S = 10.0
#: How long one reading of which pane herdr has focused is used.
FOCUS_TTL_S = 1.0
#: How long one look for an open herdr window (:func:`window_open`) is used.
WINDOW_TTL_S = 3.0
#: How often a close herdr did not confirm is tried again.
CLOSE_RETRY_S = 1.0

_MOUSE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
_CURSOR = re.compile(rb"\x1b\[(\d+);(\d+)H\x1b\[\?25([hl])$")
_SGR = re.compile(r"\x1b\[[0-9;:]*m|\x1b\]8;[^\x07\x1b]*(?:\x07|\x1b\\)")

_EVENTS = ("pane.exited", "pane.closed", "pane.moved", "tab.closed", "workspace.closed")

#: What an agent's program is started through: herdr's own per-pane
#: variables are unset first (``$1`` on is the program's argv). With them,
#: herdr's agent integrations report the agent's conversation to herdr, and
#: herdr resumes it by itself after it restarts (``[session]
#: resume_agents_on_restore``, on by default) while MindFlock starts it
#: again too: two agents on one conversation, or one here after the session
#: moved to another computer. MindFlock alone starts and resumes its agents.
#: The shell tab keeps them: it is the person's.
UNHERDR = (
    "for v in $(env | cut -d= -f1 | grep -E '^HERDR_(ENV|PANE|TAB|WORKSPACE)'); "
    'do unset "$v" 2>/dev/null; done; exec "$@"'
)


def agent_argv(argv: List[str]) -> List[str]:
    """``argv`` started without herdr's per-pane variables (:data:`UNHERDR`)."""
    return ["/bin/sh", "-c", UNHERDR, "sh", *argv]


def build_id() -> str:
    """Which code a host runs: a newer MindFlock replaces an older host."""
    import hashlib

    h = hashlib.sha1()
    here = os.path.dirname(os.path.abspath(__file__))
    for folder in (here, os.path.dirname(os.path.abspath(base.__file__))):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), "rb") as f:
                    h.update(name.encode() + b"\0" + f.read())
    return h.hexdigest()


def _tty_size(pid: int) -> Optional[Tuple[int, int]]:
    """``(rows, cols)`` of the terminal process ``pid`` runs in. herdr reports
    a pane's place in its layout, not the size a viewer gave it."""
    import fcntl
    import struct
    import termios

    import psutil

    try:
        tty = psutil.Process(pid).terminal()
        fd = os.open(tty or "", os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except (psutil.Error, OSError):
        return None
    try:
        raw = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
    except OSError:
        return None
    finally:
        os.close(fd)
    rows, cols = struct.unpack("HHHH", raw)[:2]
    return (rows, cols) if rows and cols else None


def _blank(line: str) -> bool:
    return not _SGR.sub("", line).strip()


def _trimmed(lines: List[str]) -> List[str]:
    n = len(lines)
    while n and _blank(lines[n - 1]):
        n -= 1
    return lines[:n]


class Stream:
    """One ``herdr terminal session control|observe`` process: frames out,
    commands in."""

    def __init__(
        self,
        host: "HerdrHost",
        pane: "HerdrPane",
        size: Tuple[int, int],
        control: bool,
        takeover: bool = False,
    ) -> None:
        self.host = host
        self.pane = pane
        self.size = size
        self.control = control
        self.frames: List[bytes] = []
        self.kept = 0
        self.cursor: Optional[Tuple[int, int, bool]] = None
        argv = [api.binary(), "terminal", "session"]
        argv += ["control" if control else "observe", pane.pty.terminal_id]
        argv += ["--takeover"] if takeover else []
        argv += ["--rows", str(size[0]), "--cols", str(size[1])]
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        threading.Thread(target=self._read, name="herdr-stream", daemon=True).start()

    def send(self, msg: Dict[str, Any]) -> bool:
        """One command. False when the stream has ended."""
        try:
            self.proc.stdin.write(json.dumps(msg).encode("utf-8") + b"\n")
            self.proc.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def stop(self) -> None:
        """Let go of the pane (herdr's client detaches at end of input)."""

        def go() -> None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(3)
            except subprocess.TimeoutExpired:
                self.proc.kill()

        threading.Thread(target=go, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("type") != "terminal.frame":
                continue
            data = base64.b64decode(msg.get("bytes") or "")
            with self.host.lock:
                if self.pane.stream is self:
                    self._frame(data, bool(msg.get("full")))
        self.proc.stdout.close()
        self.proc.wait()
        self.host.stream_ended(self)

    def _frame(self, data: bytes, full: bool) -> None:
        if full:
            self.frames, self.kept = [], 0
        self.frames.append(data)
        self.kept += len(data)
        m = _CURSOR.search(data)
        if m:
            self.cursor = (int(m[2]) - 1, int(m[1]) - 1, m[3] == b"l")
        for c in self.pane.session.clients:
            if not c.ignore_size:
                c.send(data)
        if self.kept > REPLAY_MAX:
            self.host.restart_stream(self.pane)


class HerdrPty:
    """Where a pane is in herdr, and its processes."""

    def __init__(self, terminal_id: str, pane_id: str, workspace_id: str, tab_id: str):
        self.terminal_id = terminal_id
        self.place(pane_id, workspace_id, tab_id)
        self._pid = 0

    def place(self, pane_id: str, workspace_id: str, tab_id: str) -> None:
        self.pane_id = pane_id
        self.workspace_id = workspace_id
        self.tab_id = tab_id

    def processes(self) -> dict:
        r = api.call("pane.process_info", pane_id=self.pane_id)
        return r.get("process_info") or {}

    @property
    def pid(self) -> int:
        if not self._pid:
            try:
                self._pid = int(self.processes().get("shell_pid") or 0)
            except HerdrError:
                pass
        return self._pid

    def foreground_pid(self) -> Optional[int]:
        return self.processes().get("foreground_process_group_id") or self.pid

    def kill(self) -> None:
        api.call("pane.close", pane_id=self.pane_id)


class HerdrTerm:
    """:class:`backend.session.winmux.screen.Term`'s questions, asked of
    herdr. What its socket does not tell — whether the program is on the
    alternate screen, reports the mouse or wants pastes marked — reads as no;
    herdr itself applies those modes to a wheel tick or a paste."""

    alternate_on = app_cursor = keypad = mouse_any = False
    #: Always marked: herdr drops the marks for a program that did not ask.
    bracketed_paste = True
    history_limit = 0

    def __init__(self, pane: "HerdrPane") -> None:
        self.pane = pane
        self._info: Tuple[float, dict] = (0.0, {})
        self._title = ""

    def info(self, fresh: bool = False) -> dict:
        """herdr's record of the pane (one command asks for several fields)."""
        at, doc = self._info
        if fresh or time.monotonic() - at > 0.1:
            doc = api.call("pane.get", pane_id=self.pane.pty.pane_id).get("pane") or {}
            self._info = (time.monotonic(), doc)
        return doc

    def stale(self) -> None:
        self._info = (0.0, {})

    def scroll(self, fresh: bool = False) -> Tuple[int, int, int]:
        """``(offset, history, rows)``."""
        s = self.info(fresh).get("scroll") or {}
        return (
            int(s.get("offset_from_bottom") or 0),
            int(s.get("max_offset_from_bottom") or 0),
            int(s.get("viewport_rows") or 24),
        )

    def size(self) -> Tuple[int, int]:
        got = _tty_size(self.pane.pty.pid) if self.pane.pty.pid else None
        return got or (self.scroll()[2], 80)

    @property
    def rows(self) -> int:
        return self.size()[0]

    @property
    def cols(self) -> int:
        return self.size()[1]

    @property
    def history_size(self) -> int:
        return self.scroll()[1]

    @property
    def cwd(self) -> str:
        i = self.info()
        return str(i.get("foreground_cwd") or i.get("cwd") or "")

    @property
    def title(self) -> str:
        return self._title or str(self.info().get("terminal_title") or "")

    @title.setter
    def title(self, value: str) -> None:
        self._title = value

    def mode(self, n: int) -> bool:
        return False

    @property
    def screen(self) -> SimpleNamespace:
        return _Screen(self)

    def set_history_limit(self, n: int) -> None:
        """herdr's own setting (``advanced.scrollback_limit_bytes``)."""

    def reset(self) -> None:
        """No such request in herdr."""

    def clear_history(self) -> None:
        raise proto.CmdError("clear-history is not supported in herdr")

    # -- reading -----------------------------------------------------------------
    def _read(self, source: str, lines: Optional[int], codes: bool) -> List[str]:
        p: Dict[str, Any] = {"pane_id": self.pane.pty.pane_id, "source": source}
        if lines is not None:
            p["lines"] = lines
        p.update(format="ansi" if codes else "text", strip_ansi=not codes)
        text = (api.call("pane.read", **p).get("read") or {}).get("text") or ""
        return text.replace("\r\n", "\n").rstrip("\n").split("\n")

    def capture(
        self,
        start: Optional[str] = None,
        end: Optional[str] = None,
        codes: bool = False,
        join: bool = False,
        keep_spaces: bool = False,
        alternate: bool = False,
    ) -> str:
        """``capture-pane -p``. Never asks herdr for more rows than there are:
        a longer read can make it page an agent's own history."""
        if alternate:
            raise ValueError("no alternate screen")
        offset, hist, rows = self.scroll(fresh=True)
        last = hist + rows - 1

        def pos(v: Optional[str], default: int, is_end: bool) -> int:
            if v is None:
                return default
            if v == "-":
                return last if is_end else 0
            return max(0, min(hist + int(v), last))

        top, bottom = sorted((pos(start, hist, False), pos(end, last, True)))
        above = max(0, hist - top)
        if join and bottom == last:
            return "\n".join(self._read("recent_unwrapped", above + rows, codes)) + "\n"
        # A "recent" read ends at the last used row and "visible" is where the
        # person scrolled to, so the screen is read as it is only at the bottom.
        if offset:
            screen = _trimmed(self._read("recent", rows, codes))
        else:
            screen = _trimmed(self._read("visible", None, codes))
        lines: List[str] = []
        if above:
            recent = _trimmed(self._read("recent", above + rows, codes))
            lines = recent[: max(0, len(recent) - len(screen))][-above:]
            lines = [""] * (above - len(lines)) + lines
        lines += (screen + [""] * rows)[:rows]
        first = hist - above
        return "".join(x + "\n" for x in lines[top - first : bottom - first + 1])


class _Screen:
    """The cursor and the few screen fields the format lookup reads."""

    alt = None
    margins = None
    mode: frozenset = frozenset()

    def __init__(self, term: HerdrTerm) -> None:
        self._term = term

    @property
    def lines(self) -> int:
        return self._term.rows

    @property
    def columns(self) -> int:
        return self._term.cols

    @property
    def cursor(self) -> SimpleNamespace:
        """From the live stream; with nobody watching, the end of the text."""
        st = self._term.pane.stream
        if st is not None and st.cursor is not None:
            x, y, hidden = st.cursor
            return SimpleNamespace(x=x, y=y, hidden=hidden)
        text = _trimmed(self._term._read("visible", None, False))
        return SimpleNamespace(
            x=len(text[-1]) if text else 0, y=max(0, len(text) - 1), hidden=False
        )


class HerdrPane(base.Pane):
    def __init__(self, pid_n: int, session: base.Session, pty: HerdrPty) -> None:
        self._mode: Optional[base.CopyMode] = None
        self.stream: Optional[Stream] = None
        self.let_go = 0.0  # when a stream of ours last stopped
        super().__init__(pid_n, session, pty, None)  # type: ignore[arg-type]
        self.term = HerdrTerm(self)  # type: ignore[assignment]

    @property
    def mode(self) -> Optional[base.CopyMode]:
        """Copy mode is "scrolled up in herdr", whoever scrolled: a wheel here,
        a command, or the person in their herdr window."""
        try:
            offset = self.term.scroll()[0]
        except HerdrError:
            return self._mode
        if offset:
            if self._mode is None:
                self._mode = base.CopyMode(True)
            self._mode.offset = offset
        elif self._mode is not None and self._mode.offset:
            self._mode = None
        return self._mode

    @mode.setter
    def mode(self, value: Optional[base.CopyMode]) -> None:
        self._mode = value


def window_open() -> bool:
    """Whether a person has a herdr window open on this computer (or reaches
    it from another one). herdr keeps a pane focused with no window at all
    and its API does not say who is attached, but a window is a ``herdr``
    process: any that is not its server, nor a pane stream of MindFlock's
    (``herdr terminal session ...``). When processes can't be read: yes."""
    try:
        out = subprocess.run(
            ["ps", "-axo", "args="],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=api.TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return True
    if out.returncode != 0:
        return True
    for line in out.stdout.decode("utf-8", "replace").splitlines():
        argv = line.split()
        if not argv or os.path.basename(argv[0]) != "herdr":
            continue
        if "server" in argv[1:] or argv[1:3] == ["terminal", "session"]:
            continue
        return True
    return False


class HerdrViewer:
    """The person's own herdr window on a session, as a client for the format
    lookup (``list-clients``, ``session_attached``, ``session_activity``).
    herdr does not say who views what; the pane it has focused is taken as
    watched while a herdr window is open (:func:`window_open`), and as typed
    in just now: sleeping, closing or moving it by itself waits until the person looks elsewhere, as it does for an
    outside tmux client. It is no process of ours, so its pid is 0."""

    pid = 0
    readonly = False
    ignore_size = True
    attached = True
    termname = "herdr"
    name = "herdr"

    def __init__(self, session: base.Session) -> None:
        self.session = session
        self.created = self.activity = time.time()
        self.rows, self.cols = 0, 0


class HerdrHost(base.Host):
    def __init__(self, run_dir: str, idle_grace: Optional[float] = None) -> None:
        super().__init__(run_dir, idle_grace)
        self.build = build_id()
        #: Panes herdr brought back as plain shells after it restarted:
        #: session name → its place, reused when that session starts again.
        self.restored: Dict[str, dict] = {}
        self._saved = ""
        self._unreachable_since: Optional[float] = None
        #: ``(when, terminal ids herdr has focused)``: one ``pane.list`` per
        #: :data:`FOCUS_TTL_S` answers every session of a listing.
        self._focus: Tuple[float, Optional[frozenset]] = (0.0, frozenset())
        #: ``(when, whether a herdr window is open)``, for WINDOW_TTL_S.
        self._window: Tuple[float, bool] = (0.0, False)
        self._closer: Optional[threading.Thread] = None

    # -- identity ----------------------------------------------------------------
    def tmux_socket(self) -> str:
        """A path, so two MindFlock homes never read as one server; an empty
        file, because callers check that a tmux socket exists."""
        return os.path.join(self.run_dir, "winmux")

    def socket_label(self, ns: base.Namespace) -> str:
        return self.tmux_socket() if ns.name == "default" else super().socket_label(ns)

    def info_extra(self) -> dict:
        return {"build": self.build, "mux": "herdr"}

    # -- lifecycle ---------------------------------------------------------------
    def serve(self) -> None:
        os.makedirs(self.run_dir, exist_ok=True)
        with open(self.tmux_socket(), "a"):
            pass
        self.restore()
        threading.Thread(target=self._watch, name="herdr-events", daemon=True).start()
        super().serve()

    def other_op(self, sock: socket.socket, op) -> None:
        if op != "handoff":
            super().other_op(sock, op)
            return
        # A newer MindFlock starts the next host; the sessions stay in herdr.
        with self.lock:
            self.save()
            self.closing = True
            self.unpublish()
            for s in [
                s for ns in self.namespaces.values() for s in ns.sessions.values()
            ]:
                self._stop_stream(s.pane)
                for c in list(s.clients):
                    c.attached = False
                    c.finish(CLIENT_OFF)
            self.namespaces.clear()
        proto.send_json(sock, {"ok": True})
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    def run(self, req: dict) -> Tuple[int, bytes, bytes]:
        result = super().run(req)
        with self.lock:
            self.save()
        return result

    def state_path(self) -> str:
        return os.path.join(self.run_dir, "herdr.json")

    def save(self) -> None:
        """Write the state file when it changed. A session's environment is
        left out: it may hold tokens, and only the launch needs it."""
        if self.closing:
            return
        doc = {
            "ids": self._ids,
            "restored": self.restored,
            "namespaces": {
                ns.name: {"options": ns.options, "hooks": ns.hooks}
                for ns in self.namespaces.values()
            },
            "sessions": [
                {
                    "ns": ns.name,
                    "name": s.name,
                    "id": s.id,
                    "window_id": s.window_id,
                    "created": s.created,
                    "options": s.options,
                    "hooks": s.hooks,
                    "pane": s.pane.id,
                    "terminal_id": s.pane.pty.terminal_id,
                    "pane_id": s.pane.pty.pane_id,
                    "workspace_id": s.pane.pty.workspace_id,
                    "tab_id": s.pane.pty.tab_id,
                    "start_cmd": s.pane.start_cmd,
                    "start_path": s.pane.start_path,
                    "close_wanted": getattr(s, "close_wanted", None),
                }
                for ns in self.namespaces.values()
                for s in ns.sessions.values()
                if s.pane is not None
            ],
        }
        text = json.dumps(doc)
        if text == self._saved:
            return
        tmp = self.state_path() + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, self.state_path())
            self._saved = text
        except OSError as e:
            print("herdr host: cannot save %s: %s" % (tmp, e), file=sys.stderr)

    def restore(self) -> None:
        """Pick up the sessions an earlier host left in herdr."""
        try:
            with open(self.state_path(), encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return
        with self.lock:
            self._ids.update(doc.get("ids") or {})
            self.restored = doc.get("restored") or {}
            for name, d in (doc.get("namespaces") or {}).items():
                ns = self.namespaces[name] = base.Namespace(name, dict(os.environ))
                ns.options = d.get("options") or {}
                ns.hooks = d.get("hooks") or {}
            for d in doc.get("sessions") or []:
                ns = self.namespaces.setdefault(
                    d["ns"], base.Namespace(d["ns"], dict(os.environ))
                )
                s = base.Session(ns, d["name"], d["id"], d["window_id"])
                s.created = d["created"]
                s.options, s.hooks = d["options"], d["hooks"]
                pty = HerdrPty(
                    d["terminal_id"], d["pane_id"], d["workspace_id"], d["tab_id"]
                )
                pane = self._new_pane(d["pane"], s, pty)
                pane.start_cmd, pane.start_path = d["start_cmd"], d["start_path"]
                if d.get("close_wanted") is not None:
                    s.close_wanted = d["close_wanted"]
                ns.sessions[s.name] = s
                self.had_session = True
            if any(
                getattr(s, "close_wanted", None) is not None
                for ns in self.namespaces.values()
                for s in ns.sessions.values()
            ):
                self._retry_closes()
            # No grace here: no herdr at all is a computer that was restarted.
            self.reconcile(grace=0.0)
            for ns in list(self.namespaces.values()):
                self._reap_namespace(ns)

    # -- what happens in herdr ---------------------------------------------------
    def _watch(self) -> None:
        """Follow herdr's events: a pane that ended or moved. Events only wake
        :meth:`reconcile`, so a lost one costs a second, not a session."""
        while not self.closing:
            try:
                with api.connect() as sock:
                    api.send(
                        sock,
                        "events.subscribe",
                        {"subscriptions": [{"type": t} for t in _EVENTS]},
                    )
                    with sock.makefile("rb") as f:
                        f.readline()  # subscription_started, or the refusal
                        self.reconcile()
                        sock.settimeout(None)
                        while f.readline():
                            self.reconcile()
            except (HerdrError, OSError):
                pass
            self.reconcile()
            time.sleep(1.0)

    def reconcile(self, grace: float = LOST_AFTER_S) -> None:
        """Match the sessions to the panes herdr has now. Under the lock, so a
        session being created is never held against an older list."""
        with self.lock:
            if self.closing:
                return
            sessions = [
                s for ns in self.namespaces.values() for s in ns.sessions.values()
            ]
            if not sessions:
                return
            self._close_wanted(sessions)
            sessions = [
                s for ns in self.namespaces.values() for s in ns.sessions.values()
            ]
            if not sessions:
                self.save()
                return
            gone = False
            try:
                panes = api.call("pane.list").get("panes") or []
                self._unreachable_since = None
            except HerdrError as e:
                now = time.monotonic()
                self._unreachable_since = self._unreachable_since or now
                if e.code != "no_server" or now - self._unreachable_since < grace:
                    return
                panes, gone = [], True
            by_terminal = {p["terminal_id"]: p for p in panes}
            places = {p["pane_id"] for p in panes}
            for s in sessions:
                pty = s.pane.pty
                p = by_terminal.get(pty.terminal_id)
                if p is not None:
                    pty.place(p["pane_id"], p["workspace_id"], p["tab_id"])
                    continue
                if pty.pane_id in places or gone:
                    # herdr restarted: our pane's place is (or will be) a shell.
                    self.restored[s.name] = {
                        "pane_id": pty.pane_id,
                        "workspace_id": pty.workspace_id,
                        "tab_id": pty.tab_id,
                    }
                self._pane_ended(s)
            self.save()

    def _pane_ended(self, session: base.Session) -> None:
        """The program exited, and its pane with it. herdr keeps no dead pane,
        so ``remain-on-exit`` only decides which hook runs."""
        ns, pane = session.ns, session.pane
        pane.dead = True
        pane.wq.put(None)
        keep = self.option_on(ns, session, "remain-on-exit")
        self.fire(ns, "pane-died" if keep else "pane-exited", session)
        self.destroy_session(session)
        self._reap_namespace(ns)

    # -- panes -------------------------------------------------------------------
    def _new_pane(self, pid_n: int, session: base.Session, pty: HerdrPty) -> HerdrPane:
        pane = HerdrPane(pid_n, session, pty)
        session.pane = pane
        threading.Thread(
            target=self._writer, args=(pane,), name="herdr-in", daemon=True
        ).start()
        return pane

    def spawn_pane(self, session, argv, cwd, env, rows, cols) -> HerdrPane:
        api.ensure_server()
        pid_n = self.next_id("pane")
        env = {
            k: v
            for k, v in self.pane_env(session, env, pid_n).items()
            if k and not k.startswith("HERDR_")
        }
        label, is_shell = _labels(session.name)
        command = argv if is_shell else agent_argv(argv)
        apply: Dict[str, Any] = {
            "tab_label": "shell" if is_shell else "agent",
            "focus": False,
            "root": {"type": "pane", "command": command, "cwd": cwd, "env": env},
        }
        space, tab = self._place_for(session)
        created = not space
        if created:
            # A new space comes with a shell tab, which the program replaces.
            r = api.call("workspace.create", cwd=cwd, label=label, focus=False)
            space, tab = r["workspace"]["workspace_id"], r["tab"]["tab_id"]
        try:
            where = {"tab_id": tab} if tab else {"workspace_id": space}
            layout = api.call("layout.apply", **where, **apply)["layout"]
        except HerdrError:
            if created:
                api.call("workspace.close", workspace_id=space)
            raise
        self.restored.pop(session.name, None)
        pane_id, tab_id = layout["root"]["pane_id"], layout["tab_id"]
        try:
            terminal_id = api.call("pane.get", pane_id=pane_id)["pane"]["terminal_id"]
        except HerdrError:
            terminal_id = ""  # it has already exited: reconcile() ends it
        pty = HerdrPty(terminal_id, pane_id, space, tab_id)
        if not (created or is_shell):
            try:  # the agent's tab first, also when the shell was there before
                api.call("tab.move", tab_id=tab_id, insert_index=0)
            except HerdrError:
                pass
        pane = self._new_pane(pid_n, session, pty)
        pane.start_path = cwd
        if not terminal_id:
            threading.Thread(target=self.reconcile, daemon=True).start()
        return pane

    def _place_for(self, session: base.Session) -> Tuple[str, str]:
        """``(space, tab to replace)`` for a new session: its own place from
        before a herdr restart, else its shell's or agent's space, else none."""
        old = self.restored.get(session.name)
        if old:
            try:
                info = api.call("pane.process_info", pane_id=old["pane_id"])
                info = info["process_info"]
                tab = api.call("tab.get", tab_id=old["tab_id"])["tab"]
            except (HerdrError, KeyError):
                info = tab = None  # that place is gone: a new space
            idle = bool(
                info
                and info.get("shell_pid")
                and info.get("shell_pid") == info.get("foreground_process_group_id")
            )
            if info and not idle and not _labels(session.name)[1]:
                # herdr brought a program back in this agent's place by
                # itself (resume_agents_on_restore): starting another would
                # run two agents on one conversation.
                raise HerdrError(
                    "restored_busy",
                    "herdr restarted and runs a program in %s's place again "
                    "(its resume_agents_on_restore setting): close that pane "
                    "in herdr, then start the session again" % _labels(session.name)[0],
                )
            # Only a shell nobody has used for anything, alone in its tab.
            if idle and tab and tab.get("pane_count") == 1:
                return old["workspace_id"], old["tab_id"]
        name = session.name
        if name.startswith(NAME_PREFIX):
            if name.endswith(SHELL_SUFFIX):
                other = session.ns.sessions.get(name[: -len(SHELL_SUFFIX)])
            else:
                other = session.ns.sessions.get(name + SHELL_SUFFIX)
            if other is not None and other.pane is not None:
                return other.pane.pty.workspace_id, ""
        return "", ""

    def destroy_session(self, session, message: str = "[exited]\r\n") -> None:
        """Close the pane in herdr, then forget the session.

        A close herdr did not confirm (it is busy, updating, or gone for less
        than :data:`LOST_AFTER_S`) fails the command and KEEPS the session:
        the program may still run, and every caller that stops an agent
        (sleep, close, a move to another computer) reads "gone" from
        ``has-session``. The close is remembered (also in the state file)
        and tried again every :data:`CLOSE_RETRY_S` until herdr confirms it, so an
        agent whose session moved away never runs on here once herdr answers
        again, whoever asks or not."""
        pane = session.pane
        alive = pane is not None and not pane.gone and not pane.dead
        if alive:
            # Now, not later: a session started under the same name must not
            # find this one's space on its way out.
            try:
                pane.pty.kill()
            except HerdrError as e:
                if e.code != "pane_not_found":
                    session.close_wanted = message
                    self.save()
                    self._retry_closes()
                    raise HerdrError(
                        e.code, "herdr did not close %s: %s" % (session.name, e)
                    )
        if pane is not None:
            pane.dead = True  # the base class must not kill it from a thread
            self._stop_stream(pane)
            pane.wq.put(None)
        super().destroy_session(session, CLIENT_OFF + message)

    def _retry_closes(self) -> None:
        """One thread that tries the closes herdr did not confirm again,
        every :data:`CLOSE_RETRY_S`, until none is left."""
        if self._closer is not None and self._closer.is_alive():
            return

        def loop() -> None:
            while not self.closing:
                time.sleep(CLOSE_RETRY_S)
                with self.lock:
                    left = [
                        s
                        for ns in self.namespaces.values()
                        for s in ns.sessions.values()
                        if getattr(s, "close_wanted", None) is not None
                    ]
                    if not left:
                        return
                    self._close_wanted(left)
                    self.save()

        self._closer = threading.Thread(target=loop, name="herdr-close", daemon=True)
        self._closer.start()

    def _close_wanted(self, sessions: List[base.Session]) -> None:
        """Try again the closes herdr did not confirm (:meth:`destroy_session`)."""
        for s in sessions:
            message = getattr(s, "close_wanted", None)
            if message is None:
                continue
            try:
                self.destroy_session(s, message)
            except HerdrError:
                return  # herdr still away: next time
            self._reap_namespace(s.ns)

    def detach_client(self, client: base.Client, message: str) -> None:
        super().detach_client(client, CLIENT_OFF + message if message else "")

    def fire(self, ns, name: str, session: Optional[base.Session] = None) -> None:
        if name == "session-renamed" and session is not None:
            label, is_shell = _labels(session.name)
            if not is_shell:
                try:
                    space = session.pane.pty.workspace_id
                    api.call("workspace.rename", workspace_id=space, label=label)
                except HerdrError:
                    pass  # a label: the session itself is renamed
        super().fire(ns, name, session)

    def focus(self, session: base.Session) -> None:
        api.call("pane.focus", pane_id=session.pane.pty.pane_id)
        self._focus = (0.0, frozenset())

    def outside_clients(self, session: base.Session) -> List[Any]:
        """:class:`HerdrViewer` when herdr has this session's pane focused and
        a herdr window is open.
        herdr unreachable reads as watched: when in doubt, someone is."""
        pane = session.pane
        if pane is None or pane.gone or pane.dead:
            return []
        at, ids = self._focus
        if time.monotonic() - at > FOCUS_TTL_S:
            try:
                panes = api.call("pane.list").get("panes") or []
                ids = frozenset(p.get("terminal_id") for p in panes if p.get("focused"))
            except HerdrError:
                ids = None  # unknown, for every session of this listing
            self._focus = (time.monotonic(), ids)
        if ids is None:
            return [HerdrViewer(session)]
        if pane.pty.terminal_id not in ids:
            return []
        seen, is_open = self._window
        if not seen or time.monotonic() - seen > WINDOW_TTL_S:
            is_open = window_open()
            self._window = (time.monotonic(), is_open)
        return [HerdrViewer(session)] if is_open else []

    # -- the stream: picture and size ----------------------------------------------
    def fit_size(self, session, prefer=None, typed: bool = False) -> None:
        """Give the pane the stream it needs now: none with nobody watching,
        else one at the size of the client that was active last."""
        pane = session.pane
        if pane is None or pane.gone or pane.dead:
            return
        size = session.manual_size
        if size is None:
            clients = [c for c in session.clients if c.attached and not c.ignore_size]
            if not clients:
                self._stop_stream(pane)
                return
            c = prefer if prefer in clients else max(clients, key=lambda c: c.activity)
            size = (c.rows, c.cols)
        st = pane.stream
        if st is None or (typed and not st.control):
            self._stop_stream(pane)
            self._start_stream(pane, size, control=True, takeover=typed)
        elif st.control and st.size != size:
            st.size = size
            msg = {"type": "terminal.resize", "rows": size[0], "cols": size[1]}
            pane.wq.put((st, msg))  # type: ignore[arg-type]

    def resize_pane(self, session, rows: int, cols: int) -> None:
        self.fit_size(session)

    def _start_stream(self, pane, size, control: bool, takeover: bool = False) -> None:
        if control and time.monotonic() - pane.let_go < 5.0:
            takeover = True  # from our own last stream, which may still be closing
        try:
            pane.stream = Stream(self, pane, size, control, takeover)
        except (HerdrError, OSError) as e:
            print("herdr host: cannot watch a pane: %s" % e, file=sys.stderr)

    def _stop_stream(self, pane: Optional[HerdrPane]) -> None:
        if pane is not None and pane.stream is not None:
            if pane.stream.control:
                pane.let_go = time.monotonic()
            pane.stream.stop()
            pane.stream = None

    def restart_stream(self, pane: HerdrPane) -> None:
        """A new stream begins with a full frame, so the kept ones can go."""
        st = pane.stream
        self._stop_stream(pane)
        self._start_stream(pane, st.size, st.control)

    def stream_ended(self, st: Stream) -> None:
        """The stream closed by itself: the program exited, or another client
        (``herdr agent attach --takeover``) has control. Then only watch."""
        with self.lock:
            pane = st.pane
            if pane.stream is not st:
                return
            pane.stream = None
        self.reconcile()
        if not st.control:
            time.sleep(1.0)  # observing failed: herdr is busy or going away
        with self.lock:
            if self.closing or pane.gone or pane.dead or pane.stream is not None:
                return
            if any(c.attached and not c.ignore_size for c in pane.session.clients):
                self._start_stream(pane, st.size, control=False)

    def paint_for(self, pane: HerdrPane, history: int) -> bytes:
        frames = pane.stream.frames if pane.stream is not None else []
        return CLIENT_ON + b"".join(frames)

    # -- scrolling -----------------------------------------------------------------
    def paint_clients(self, session: base.Session) -> None:
        """The base class calls this when copy mode's view changed: scroll the
        pane in herdr, whose frames then show it to everyone."""
        pane = session.pane
        offset = pane._mode.offset if pane._mode is not None else 0
        api.call("pane.scroll", pane_id=pane.pty.pane_id, offset_from_bottom=offset)
        pane.term.stale()

    def mode_command(self, pane: HerdrPane, cmd: str, n: int = 1) -> None:
        st = pane.stream
        if st is not None and st.control and not pane.term.history_size:
            # A full-screen program has no history in herdr: turn its own wheel.
            m = re.match(r"(scroll|halfpage|page)-(up|down)", cmd)
            if m:
                step = {"scroll": 1, "halfpage": pane.term.rows // 2}
                self._wheel(pane, st, m[2], n * step.get(m[1], pane.term.rows))
                return
        super().mode_command(pane, cmd, n)

    def mode_key(self, pane: HerdrPane, data: bytes) -> None:
        """Keys are the program's, also while it is scrolled up: herdr has no
        copy-mode keys, and typing returns to the bottom."""
        self.mode_exit(pane)
        pane.write(data)

    def _wheel(self, pane, st: Stream, direction: str, ticks: int, **at: int) -> None:
        msg = {"type": "terminal.scroll", "direction": direction, "lines": 1, **at}
        for _ in range(max(1, min(ticks, 200))):
            pane.wq.put((st, msg))  # type: ignore[arg-type]
        pane.term.stale()

    # -- input ---------------------------------------------------------------------
    def client_input(self, client, pane: HerdrPane, payload: bytes) -> None:
        if not client.ignore_size:
            self.fit_size(client.session, prefer=client, typed=True)
        # A paste may arrive in pieces; herdr takes it only whole.
        payload = getattr(client, "partial", b"") + payload
        client.partial = b""
        cut = payload.rfind(PASTE_ON)
        if cut >= 0 and PASTE_OFF not in payload[cut:] and len(payload) < PASTE_MAX * 8:
            client.partial, payload = payload[cut:], payload[:cut]
        pos = 0
        for m in _MOUSE.finditer(payload):
            self._typed(pane, payload[pos : m.start()])
            self._mouse(pane, m)
            pos = m.end()
        self._typed(pane, payload[pos:])

    def _typed(self, pane: HerdrPane, data: bytes) -> None:
        if data:
            pane._mode = None  # herdr goes back to the bottom by itself
            pane.term.stale()
            pane.write(data)

    def _mouse(self, pane: HerdrPane, m) -> None:
        st = pane.stream
        if st is None or not st.control:
            return
        b, col, row = int(m[1]), int(m[2]) - 1, int(m[3]) - 1
        mods = (1 if b & 4 else 0) | (4 if b & 8 else 0) | (2 if b & 16 else 0)
        at = {"column": max(0, col), "row": max(0, row), "modifiers": mods}
        if b & 64:
            if b & 3 < 2:
                up = not b & 1
                self._wheel(pane, st, "up" if up else "down", self._speed(pane), **at)
            return
        button = ("left", "middle", "right", "left")[b & 3]
        if b & 32:
            action = "move" if b & 3 == 3 else "drag"
        else:
            action = "down" if m[4] == b"M" else "up"
        msg = {"type": "terminal.mouse", "action": action, "button": button, **at}
        pane.wq.put((st, msg))  # type: ignore[arg-type]

    @staticmethod
    def _speed(pane: HerdrPane) -> int:
        """Lines per wheel notch: what MindFlock bound in tmux's copy mode
        (``send-keys -X -N <n> scroll-up``)."""
        cmd = pane.session.ns.bindings.get(("copy-mode", "WheelUpPane")) or []
        try:
            return max(1, int(cmd[cmd.index("-N") + 1]))
        except (ValueError, IndexError):
            return 1

    def _writer(self, pane: HerdrPane) -> None:
        """The one thread that sends to a pane, so everything arrives in the
        order it was typed."""
        while True:
            item = pane.wq.get()
            if item is None:
                return
            if isinstance(item, tuple):
                item[0].send(item[1])
                continue
            pos = 0
            while pos < len(item):
                cut = item.find(PASTE_ON, pos)
                end = item.find(PASTE_OFF, cut) if cut >= 0 else -1
                if end < 0:
                    cut = end = len(item)
                else:
                    end += len(PASTE_OFF)
                try:
                    self._send(pane, item[pos:cut], paste=False)
                    self._send(pane, item[cut:end], paste=True)
                except (HerdrError, OSError) as e:
                    print("herdr host: input lost: %s" % e, file=sys.stderr)
                pos = end

    def _send(self, pane: HerdrPane, data: bytes, paste: bool) -> None:
        if not data:
            return
        st = pane.stream
        whole = len(data) <= PASTE_MAX
        msg = {"type": "terminal.input", "bytes": proto.b64(data)}
        if st is not None and st.control and whole and st.send(msg):
            return
        if paste and whole and self._paste_once(pane, msg):
            return
        text = data.decode("utf-8", "replace")
        for i in range(0, len(text), TEXT_CHUNK):
            api.call(
                "pane.send_text",
                pane_id=pane.pty.pane_id,
                text=text[i : i + TEXT_CHUNK],
            )

    def _paste_once(self, pane: HerdrPane, msg: dict) -> bool:
        """Paste with nobody watching. Only a controller's paste is marked the
        way the program asked for, so be one for a moment, at the size the pane
        has. herdr answers ``detached`` once it has taken the paste. False when
        another client has control: the caller then sends it marked."""
        rows, cols = pane.term.size()
        argv = [api.binary(), "terminal", "session", "control", pane.pty.terminal_id]
        lines = json.dumps(msg) + '\n{"type":"terminal.release"}\n'
        try:
            out = subprocess.run(
                argv + ["--rows", str(rows), "--cols", str(cols)],
                input=lines.encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=api.TIMEOUT_S,
            ).stdout
        except subprocess.TimeoutExpired:
            return False
        last = out.strip().rsplit(b"\n", 1)[-1]
        try:
            return json.loads(last).get("reason") == "detached"
        except ValueError:
            return False


def _labels(name: str) -> Tuple[str, bool]:
    """``(the space's label, whether this is a session's shell)``."""
    if not name.startswith(NAME_PREFIX):
        return name, False
    is_shell = name.endswith(SHELL_SUFFIX)
    if is_shell:
        name = name[: -len(SHELL_SUFFIX)]
    return name[len(NAME_PREFIX) :] or name, is_shell


def main(argv: Optional[List[str]] = None) -> int:
    return base.main(argv, HerdrHost)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
