#!/usr/bin/env python3
"""A stand-in for herdr 0.9.5, enough of it for ``test_herdr_host.py``: the
JSON socket and ``herdr server`` / ``terminal session control|observe``.

Panes are real programs on real PTYs with a pyte screen each, so what the
tests type, read and resize goes through a terminal as it does in herdr. It is
run as the ``herdr`` on the tests' ``PATH``.
"""

import base64
import json
import os
import pty
import queue
import select
import socket
import struct
import subprocess
import sys
import termios
import threading
import fcntl

VERSION = os.environ.get("FAKE_HERDR_VERSION", "0.9.5")
SOCK = os.environ.get("HERDR_SOCKET_PATH", "")


def b64(data):
    return base64.b64encode(data).decode()


class Pane:
    def __init__(self, server, argv, cwd, env, tab):
        import pyte

        self.server, self.tab, self.cwd = server, tab, cwd
        n = server.next("p")
        self.id = "%s:p%d" % (tab["workspace_id"], n)
        self.terminal_id = "term_%d_%d" % (os.getpid(), n)
        self.rows, self.cols, self.offset = 24, 80, 0
        self.screen = pyte.HistoryScreen(80, 24, history=5000, ratio=0.5)
        self.stream = pyte.ByteStream(self.screen)
        self.paste_mode = False
        self.controller, self.watchers = None, []
        self.master, slave = pty.openpty()
        self.size(24, 80)
        full = {**os.environ, **env, "TERM": "xterm-256color", "HERDR_PANE_ID": self.id}

        def own_tty():
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self.proc = subprocess.Popen(
            argv,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=cwd,
            env=full,
            preexec_fn=own_tty,
        )
        os.close(slave)
        threading.Thread(target=self.pump, daemon=True).start()

    def size(self, rows, cols):
        self.rows, self.cols = rows, cols
        fcntl.ioctl(
            self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0)
        )
        self.screen.resize(rows, cols)

    def pump(self):
        while True:
            try:
                data = os.read(self.master, 65536)
            except OSError:
                data = b""
            if not data:
                break
            with self.server.lock:
                if b"\x1b[?2004h" in data:
                    self.paste_mode = True
                if b"\x1b[?2004l" in data:
                    self.paste_mode = False
                self.stream.feed(data)
                self.frame()
        self.proc.wait()
        self.server.close_pane(self, "terminal %s exited" % self.terminal_id)

    # -- the screen
    def history(self):
        return [
            "".join(l[x].data for x in range(self.cols)).rstrip()
            for l in self.screen.history.top
        ]

    def grid(self):
        return [l.rstrip() for l in self.screen.display]

    def text(self, source, lines):
        everything = self.history() + self.grid()
        if source == "visible":
            top = len(everything) - self.rows - self.offset
            out = everything[top : top + self.rows]
        else:
            out = everything
            while len(out) > 1 and not out[-1]:
                out = out[:-1]
            out = out[-(lines or 80) :]
        return "\r\n".join(out).rstrip("\r\n")

    def frame(self, only=None):
        rows = self.text("visible", None).split("\r\n")
        c = self.screen.cursor
        data = "\x1b[?2026h\x1b[2J" + "".join(
            "\x1b[%d;1H%s" % (i + 1, r) for i, r in enumerate(rows)
        )
        data += "\x1b[?2026l\x1b[%d;%dH\x1b[?25h" % (c.y + 1, c.x + 1)
        msg = {"type": "terminal.frame", "encoding": "ansi", "full": True}
        msg["bytes"] = b64(data.encode())
        for q in [only] if only else self.watchers + [self.controller]:
            if q:
                q.put(msg)

    def write(self, data):
        while data:
            data = data[os.write(self.master, data[:512]) :]


class Server:
    def __init__(self):
        self.lock = threading.RLock()
        self.ids, self.spaces, self.tabs, self.panes = {}, [], [], []
        self.events, self.focused = [], ""
        #: method -> error code it answers with (``fake.refuse``)
        self.refused = {}

    def next(self, kind):
        self.ids[kind] = self.ids.get(kind, 0) + 1
        return self.ids[kind]

    def close_pane(self, pane, reason="terminal closed"):
        with self.lock:
            if pane not in self.panes:
                return
            self.panes.remove(pane)
            self.tabs = [t for t in self.tabs if any(p.tab is t for p in self.panes)]
            self.spaces = [
                w
                for w in self.spaces
                if any(t["workspace_id"] == w["workspace_id"] for t in self.tabs)
            ]
            for q in pane.watchers + [pane.controller]:
                if q:
                    q.put({"type": "terminal.closed", "reason": reason})
            for q in self.events:
                q.put({"event": "pane.closed", "data": {"pane_id": pane.id}})
        try:
            os.killpg(pane.proc.pid, 9)
        except OSError:
            pass

    def tab(self, workspace_id, label=""):
        t = {
            "tab_id": "%s:t%d" % (workspace_id, self.next("t")),
            "workspace_id": workspace_id,
            "label": label,
        }
        self.tabs.append(t)
        return t

    def find(self, kind, value):
        key = {"pane": "id", "tab": "tab_id", "workspace": "workspace_id"}[kind]
        rows = {"pane": self.panes, "tab": self.tabs, "workspace": self.spaces}[kind]
        for r in rows:
            if (r.id if kind == "pane" else r[key]) == value:
                return r
        raise LookupError(kind + "_not_found")

    def info(self, p):
        hist = len(p.screen.history.top)
        return {
            "pane_id": p.id,
            "terminal_id": p.terminal_id,
            "workspace_id": p.tab["workspace_id"],
            "tab_id": p.tab["tab_id"],
            "cwd": p.cwd,
            "focused": p.id == self.focused,
            "scroll": {
                "offset_from_bottom": p.offset,
                "max_offset_from_bottom": hist,
                "viewport_rows": p.rows,
            },
        }

    def handle(self, method, a):
        name = method.replace(".", "_")
        if method == "ping":
            return {"version": VERSION, "protocol": 22}
        with self.lock:
            if method in self.refused:
                raise LookupError(self.refused[method])
            return getattr(self, "do_" + name)(a) or {"type": "ok"}

    def do_workspace_create(self, a):
        w = {"workspace_id": "w%d" % self.next("w"), "label": a.get("label") or ""}
        self.spaces.append(w)
        t = self.tab(w["workspace_id"])
        p = Pane(self, ["sh"], a["cwd"], a.get("env") or {}, t)
        self.panes.append(p)
        return {"workspace": w, "tab": t, "root_pane": self.info(p)}

    def do_workspace_list(self, a):
        return {"workspaces": self.spaces}

    def do_workspace_rename(self, a):
        self.find("workspace", a["workspace_id"])["label"] = a["label"]

    def do_tab_list(self, a):
        return {"tabs": self.tabs}

    def do_tab_get(self, a):
        t = self.find("tab", a["tab_id"])
        n = sum(1 for p in self.panes if p.tab is t)
        return {"tab": {**t, "pane_count": n}}

    def do_tab_move(self, a):
        t = self.find("tab", a["tab_id"])
        self.tabs.remove(t)
        self.tabs.insert(a["insert_index"], t)

    def do_layout_apply(self, a):
        if ("tab_id" in a) == ("workspace_id" in a):
            raise LookupError("invalid_target")
        old = self.find("tab", a["tab_id"]) if "tab_id" in a else None
        w = old["workspace_id"] if old else a["workspace_id"]
        self.find("workspace", w)
        root = a["root"]
        t = self.tab(w, a.get("tab_label") or "")
        p = Pane(self, root["command"], root["cwd"], root.get("env") or {}, t)
        self.panes.append(p)
        for q in [q for q in self.panes if old and q.tab is old]:
            self.close_pane(q)
        return {"layout": {"tab_id": t["tab_id"], "root": {"pane_id": p.id}}}

    def do_pane_list(self, a):
        return {"panes": [self.info(p) for p in self.panes]}

    def do_pane_get(self, a):
        return {"pane": self.info(self.find("pane", a["pane_id"]))}

    def do_pane_read(self, a):
        p = self.find("pane", a["pane_id"])
        return {"read": {"text": p.text(a["source"], a.get("lines"))}}

    def do_pane_send_text(self, a):
        self.find("pane", a["pane_id"]).write(a["text"].encode())

    def do_pane_scroll(self, a):
        p = self.find("pane", a["pane_id"])
        p.offset = max(0, min(a["offset_from_bottom"], len(p.screen.history.top)))
        p.frame()

    def do_pane_close(self, a):
        self.close_pane(self.find("pane", a["pane_id"]))

    def do_pane_focus(self, a):
        self.focused = self.find("pane", a["pane_id"]).id

    def do_fake_restart(self, a):
        """herdr restarted: every pane comes back in its place with a new
        terminal running a plain shell, or ``resume`` (herdr resuming an
        agent by itself)."""
        for i, p in enumerate(list(self.panes)):
            try:
                os.killpg(p.proc.pid, 9)
            except OSError:
                pass
            for q in p.watchers + [p.controller]:
                if q:
                    q.put({"type": "terminal.closed", "reason": "server restart"})
            n = Pane(self, a.get("resume") or ["sh"], p.cwd, {}, p.tab)
            n.id = p.id
            self.panes[i] = n
        for q in self.events:
            q.put({"event": "pane.exited", "data": {}})

    def do_fake_refuse(self, a):
        self.refused = dict(a.get("methods") or {})

    def do_fake_focused(self, a):
        return {"pane_id": self.focused}

    def do_pane_process_info(self, a):
        p = self.find("pane", a["pane_id"])
        pid = p.proc.pid
        fg = struct.unpack("i", fcntl.ioctl(p.master, termios.TIOCGPGRP, b"\0" * 4))[0]
        return {
            "process_info": {"shell_pid": pid, "foreground_process_group_id": fg or pid}
        }

    # -- connections
    def serve(self, conn):
        f = conn.makefile("rwb")

        def put(doc):
            f.write(json.dumps(doc).encode() + b"\n")
            f.flush()

        try:
            req = json.loads(f.readline())
            if req.get("fake_terminal"):
                self.terminal(req, conn, f, put)
            elif req["method"] == "events.subscribe":
                q = queue.Queue()
                self.events.append(q)
                put({"id": "", "result": {"type": "subscription_started"}})
                while True:
                    put(q.get())
            else:
                try:
                    result = self.handle(req["method"], req.get("params") or {})
                    put({"id": "", "result": result})
                except LookupError as e:
                    code = str(e.args[0])
                    put({"id": "", "error": {"code": code, "message": code}})
        except (OSError, ValueError):
            pass
        finally:
            conn.close()

    def terminal(self, req, conn, f, put):
        q = queue.Queue()

        def out():
            while True:
                msg = q.get()
                try:
                    put(msg)
                except (OSError, ValueError):
                    return
                if msg["type"] == "terminal.closed":
                    conn.shutdown(socket.SHUT_RDWR)
                    return

        with self.lock:
            p = next((p for p in self.panes if p.terminal_id == req["target"]), None)
            closed = {"type": "terminal.closed", "reason": "terminal attach failed"}
            if p is None or (req["control"] and p.controller and not req["takeover"]):
                put(closed)
                return
            if req["control"]:
                if p.controller:
                    reason = "terminal attach taken over"
                    p.controller.put({"type": "terminal.closed", "reason": reason})
                p.controller = q
                p.size(req["rows"], req["cols"])
            else:
                p.watchers.append(q)
            p.frame(only=q)
        t = threading.Thread(target=out, daemon=True)
        t.start()
        for line in f:
            msg = json.loads(line)
            with self.lock:
                if not req["control"] or p.controller is not q:
                    continue
                kind = msg["type"]
                if kind == "terminal.input":
                    data = base64.b64decode(msg["bytes"])
                    if data.startswith(b"\x1b[200~") and not p.paste_mode:
                        data = data[6:-6].replace(b"\n", b"\r")
                    p.offset = 0
                    p.write(data)
                elif kind == "terminal.resize":
                    p.size(msg["rows"], msg["cols"])
                    p.frame()
                elif kind == "terminal.scroll":
                    step = msg["lines"] if msg["direction"] == "up" else -msg["lines"]
                    self.do_pane_scroll(
                        {"pane_id": p.id, "offset_from_bottom": p.offset + step}
                    )
                elif kind == "terminal.release":
                    break
        with self.lock:
            if p.controller is q:
                p.controller = None
            if q in p.watchers:
                p.watchers.remove(q)
            q.put({"type": "terminal.closed", "reason": "detached"})
        t.join(5)


def main():
    args = sys.argv[1:]
    if args == ["--version"]:
        print("herdr " + VERSION)
        return 0
    if args == ["server"]:
        os.makedirs(os.path.dirname(SOCK), exist_ok=True)
        if os.path.exists(SOCK):
            os.unlink(SOCK)
        server = Server()
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(SOCK)
        sock.listen(64)
        while True:
            conn, _ = sock.accept()
            threading.Thread(target=server.serve, args=(conn,), daemon=True).start()
    assert args[:2] == ["terminal", "session"], args
    opt = {args[i]: args[i + 1] for i in range(len(args) - 1)}
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(SOCK)
    req = {
        "fake_terminal": True,
        "control": args[2] == "control",
        "target": args[3],
        "takeover": "--takeover" in args,
        "rows": int(opt.get("--rows", 24)),
        "cols": int(opt.get("--cols", 80)),
    }
    sock.sendall(json.dumps(req).encode() + b"\n")
    stdin_open, buf = True, b""
    while True:
        ready = select.select([sock] + ([0] if stdin_open else []), [], [])[0]
        if 0 in ready:
            data = os.read(0, 65536)
            if data:
                sock.sendall(data)
            else:
                stdin_open = False
                sock.shutdown(socket.SHUT_WR)
        if sock in ready:
            data = sock.recv(65536)
            if not data:
                return 0
            os.write(1, data)


if __name__ == "__main__":
    sys.exit(main())
