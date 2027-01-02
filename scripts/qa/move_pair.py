#!/usr/bin/env python3
"""Move a session to your other computer and Bring it back, for real, on
this one machine (judge 4, daily 3).

    uv run --group dev --group web python scripts/qa/move_pair.py \\
        --run-dir /tmp/move-pair [--json out.json] [--keep] [--only idle,back]

Two sealed MindFlocks (scripts/mfpreview sandboxes: each its own home, its
own tmux socket, its own port, the stub ``claude``; never the real server on
8765, ``~/.mindflock`` or any account) play **laptop** and **mac-mini**, two
computers of one person, linked the way real computers link: each one's
tailnet stand-in names the other as an online peer, Allow remote control is
on in both, and each pairs with the other by pasting its access token (made
up for this run). Both have a checkout of one repository.

Unlike ``scripts/placement_pair.py`` (one port, a second loopback address,
so Linux only), the two serve on 127.0.0.1 with **two ports**: the tailnet
stand-in names each peer's server with ``MindFlockPreviewURL`` (core.remote
honours a loopback URL there and nothing else). It runs on macOS. The one
thing that differs from two real computers: a request between them comes
from 127.0.0.1, not from the peer's tailnet address, so the receiver knows
the caller by its remote marker ("claims to be") rather than by its address.

Each case makes a session on the laptop with a commit on its branch, an
uncommitted edit and an untracked file, moves it through the same calls the
app's Move to… and Bring back use (``POST /api/instances/{t}/move-to``,
``POST /api/placement/moves/{id}/undo``) and checks that the branch, its
commits, the uncommitted edit, the untracked file and the conversation
record are the same afterwards, and that nothing is lost when it fails:

* ``idle``     an idle session moves there, then Bring back brings it home;
* ``working``  a working session waits for its pause, then moves;
* ``cancel``   a move that waits for a pause is cancelled: it stays, untouched;
* ``stopped``  the mac-mini stops halfway through a move: the move rolls
               back, the session is still here with its work, and moving
               again once the mac-mini is back works;
* ``stopped-late``  the same, stopped once the copy's agent has started: that
               agent outlives the restart, and must not be in the way of
               moving again;
* ``back-stopped``  the laptop stops halfway through a Bring back: the
               session is still on the mac-mini with its work, and Bring
               back works once the laptop is back.
* ``sent-stopped``  the laptop (the side that sends it, and drives the
               move) stops halfway through a move, once the copy there
               exists: when it is back, the move is settled one way, with
               exactly one live copy, with its work; the moves list says
               how; and moving it again (or Bring back) works.
* ``noremote``  a project with no remote at all goes there as a bundle,
               gets a commit there, and Bring back lands it in its OWN
               folder on its own branch: the commits it left with keep
               their hashes, the one made there is on top, its uncommitted
               edit and untracked file are back.

Exit 0 when every check passed. ``--json`` writes the transcript.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from mfpreview.sandbox import Sandbox  # noqa: E402
from placement_pair import (  # noqa: E402
    LAPTOP,
    MINI,
    REPO_URL,
    Device,
    Run,
    screen,
    seed_repo,
    settled,
    wait,
)

CASES = (
    "idle",
    "working",
    "cancel",
    "stopped",
    "stopped-late",
    "back-stopped",
    "sent-stopped",
    "twice",
    "two",
    "asleep",
    "cut",
    "noproject",
    "gone-home",
    "asking",
    "conversation",
    "reopen",
    "noremote",
    "same-name",
)
#: Made-up tailnet addresses: only what identifies each node in the stand-in.
TS_IPS = {LAPTOP: "100.90.0.1", MINI: "100.90.0.2"}


def free_port() -> int:
    for _ in range(50):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        if port not in (8765, 9000):
            return port
    raise RuntimeError("no free port")


#: The loopback stand-in for a tailnet address (``MindFlockPreviewURL``,
#: core.remote) came after 0.24.2. A checkout older than that is given it by
#: this ``sitecustomize`` on its PYTHONPATH, in the scratch folder: after
#: ``backend.web.core.remote`` loads, its ``_node_entry`` also takes a
#: ``http://127.0.0.1:<port>`` URL as the peer's address — the same rule the
#: newer code has, and nothing else of the old checkout changes.
ADDRESS_SHIM = r"""
import importlib.abc, importlib.util, re, sys

_URL = re.compile(r"^http://127\.0\.0\.1:\d{1,5}$")
_NAME = "backend.web.core.remote"


def _patch(mod):
    orig = mod._node_entry

    def _node_entry(node):
        entry = orig(node)
        url = str(node.get("MindFlockPreviewURL") or "")
        if _URL.match(url) and not entry.get("base_url"):
            entry["base_url"] = url
        return entry

    mod._node_entry = _node_entry


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name != _NAME:
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return spec
        run = spec.loader.exec_module

        def exec_module(module):
            run(module)
            _patch(module)

        spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, _Finder())
"""


def checkout_facts(repo: Optional[Path]) -> Dict[str, Any]:
    """Which MindFlock ``repo`` is (None: this checkout) and the Python that
    runs it (its own ``.venv`` when it has one)."""
    root = (repo or HERE.parent.parent).resolve()
    py = root / ".venv" / "bin" / "python"
    remote = root / "backend" / "web" / "core" / "remote.py"
    version = ""
    try:
        version = subprocess.run(
            [
                str(py if py.exists() else sys.executable),
                "-c",
                "import backend; print(backend.__version__)",
            ],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
            env=dict(os.environ, PYTHONPATH=str(root)),
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    commit = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    return {
        "root": root,
        "python": str(py) if repo is not None and py.exists() else sys.executable,
        # The version number alone does not tell v1 from 0.24.2 (the v1
        # branch still says 0.24.2): the commit does.
        "version": "%s@%s" % (version or "?", commit or "?"),
        "needs_shim": "MindFlockPreviewURL" not in remote.read_text(),
    }


class PortDevice(Device):
    """A :class:`placement_pair.Device` on 127.0.0.1 and its own port; the
    other computer is reached at ``MindFlockPreviewURL``. ``repo``: the
    MindFlock checkout this computer runs (default this one) — two computers
    on two versions, the way a person upgrades one first."""

    def __init__(
        self,
        name: str,
        peer: str,
        *,
        port: int,
        peer_port: int,
        repo: Optional[Path] = None,
        **kw,
    ):
        super().__init__(name, peer, listen="127.0.0.1", **kw)
        self.own_port, self.peer_port = port, peer_port
        self.facts = checkout_facts(repo)

    @property
    def version(self) -> str:
        return str(self.facts.get("version") or "")

    @property
    def keeps_moves(self) -> bool:
        """Whether its Move to keeps a move until the session's pause
        (``/move-to``, after 0.24.2). An older MindFlock refuses a move of a
        session mid-turn, in words, and has no Cancel the move."""
        if "keeps" not in self.facts:
            st, _ = self.api("GET", "/api/placement/waiting")
            self.facts["keeps"] = st == 200
        return bool(self.facts["keeps"])

    def build_env(self) -> Dict[str, str]:  # noqa: D102
        env = super().build_env()
        paths = [str(self.facts["root"])]
        if self.facts["needs_shim"]:
            shim = self.scratch / "address-shim"
            shim.mkdir(parents=True, exist_ok=True)
            (shim / "sitecustomize.py").write_text(ADDRESS_SHIM)
            paths.insert(0, str(shim))
        env["PYTHONPATH"] = os.pathsep.join(paths)
        return env

    def lay_out(self) -> None:
        super().lay_out()
        peer = self.peers[0]

        def node(who: str, url: str = "") -> dict:
            n = {
                "DNSName": "%s.pair.ts.net." % who,
                "HostName": who,
                "TailscaleIPs": [TS_IPS[who]],
                "Online": True,
                "OS": "macOS",
            }
            if url:
                n["MindFlockPreviewURL"] = url
            return n

        doc = {
            "BackendState": "Running",
            "Self": node(self.name),
            "Peer": {
                "nodekey:" + peer: node(peer, "http://127.0.0.1:%d" % self.peer_port)
            },
        }
        (self.scratch / "no-tailnet.json").write_text(json.dumps(doc))

    def start(self, timeout: float = 120.0) -> None:  # noqa: D102
        self.start_at(self.own_port, timeout)

    def _boot(self, timeout: float) -> None:
        # Its own port: run.py's double-launch guard sees nothing there. Its
        # own checkout's Python (Sandbox._boot runs ``sys.executable``).
        real = sys.executable
        sys.executable = self.facts["python"]
        try:
            Sandbox._boot(self, timeout)
        finally:
            sys.executable = real

    def git_env(self) -> Dict[str, str]:
        return dict(
            os.environ,
            GIT_CONFIG_GLOBAL=str(self.scratch / "gitconfig"),
            GIT_CONFIG_NOSYSTEM="1",
        )

    def git(self, path: str, *args: str) -> str:  # type: ignore[override]
        out = subprocess.run(
            ["git", "-C", path, *args],
            capture_output=True,
            text=True,
            env=self.git_env(),
        )
        return out.stdout.strip() if out.returncode == 0 else ""

    def moves(self) -> List[dict]:
        _st, body = self.api("GET", "/api/placement/moves")
        return (body or {}).get("moves") or []


# --------------------------------------------------------------------------- #
# The work a session carries, and how it is compared
# --------------------------------------------------------------------------- #
UNCOMMITTED = ("README.md", "# demo\n\nedited, NOT committed\n")
UNTRACKED = ("notes/todo.md", "- untracked, new\n")
COMMITTED = ("src/feature.py", "def feature():\n    return 42\n")


def folder(dev: PortDevice, title: str) -> str:
    """The session's own worktree on ``dev`` (a row's ``path`` is its
    repository; ``folder`` is where it works)."""
    row = dev.row(title) or {}
    return str(row.get("folder") or "")


def give_work(dev: PortDevice, title: str) -> Dict[str, Any]:
    """A commit on the session's branch, an uncommitted edit and an
    untracked file in its worktree → what to compare later."""
    path = folder(dev, title)
    if not path or Path(path).resolve() == dev.checkout.resolve():
        raise RuntimeError("no worktree of its own for %s: %r" % (title, path))
    p = Path(path)
    (p / COMMITTED[0]).parent.mkdir(parents=True, exist_ok=True)
    (p / COMMITTED[0]).write_text(COMMITTED[1])
    g = ["-c", "user.name=qa", "-c", "user.email=qa@example.invalid"]
    dev.git(path, "add", COMMITTED[0])
    dev.git(path, *g, "commit", "-q", "-m", "Add the feature")
    (p / UNCOMMITTED[0]).write_text(UNCOMMITTED[1])
    (p / UNTRACKED[0]).parent.mkdir(parents=True, exist_ok=True)
    (p / UNTRACKED[0]).write_text(UNTRACKED[1])
    return fingerprint(dev, title)


def fingerprint(dev: PortDevice, title: str) -> Dict[str, Any]:
    """What must be the same wherever the session is: its branch, the commit
    it is on and the commits on it, the uncommitted edit, the untracked file
    (each still uncommitted / untracked), and its conversation record."""
    row = dev.row(title) or {}
    path = folder(dev, title)
    files = {}
    for rel, _ in (UNCOMMITTED, UNTRACKED, COMMITTED):
        f = Path(path, rel) if path else None
        files[rel] = f.read_text() if f and f.exists() else None
    return {
        "branch": row.get("branch"),
        # The tree the session's commits end in, and the messages of its own
        # commits: a move by git bundle re-roots the history (its first
        # commit is a snapshot of where the branch started, then the
        # session's own commits, same changes, new hashes: docs/placement.md),
        # so hashes and the repository's older commits are not what must
        # match.
        "head": dev.git(path, "rev-parse", "HEAD^{tree}") if path else "",
        "log": (
            [
                ln
                for ln in dev.git(path, "log", "--format=%s", "-5").splitlines()
                if not ln.startswith("MindFlock snapshot") and ln != "seed"
            ][:2]
            if path
            else []
        ),
        "status": (
            sorted(dev.git(path, "status", "--porcelain").splitlines()) if path else []
        ),
        "files": files,
        "where": path,
    }


def differs(a: Dict[str, Any], b: Dict[str, Any]) -> List[Any]:
    """What is not the same, each with both sides."""
    return [
        {k: [a.get(k), b.get(k)]}
        for k in ("branch", "head", "log", "status", "files")
        if a.get(k) != b.get(k)
    ]


def differs_home(a: Dict[str, Any], b: Dict[str, Any]) -> List[Any]:
    """:func:`differs`, for a session back where it left from. These projects
    have no remote, so it lands on a new branch beside its old one:
    ``<branch>-back``, then ``-back-2`` (core.come_home). Nothing else may
    differ, and no other name will do."""
    root = re.sub(r"-back(-\d+)?$", "", str(a.get("branch") or ""))
    if re.fullmatch(re.escape(root) + r"(-back(-\d+)?)?", str(b.get("branch") or "")):
        b = {**b, "branch": a.get("branch")}
    return differs(a, b)


def make(dev: PortDevice, title: str, screen: str = "idle") -> None:
    dev.set_roles({title: {"screen": screen, "lines": ["Working on %s." % title]}})
    st, body = dev.api(
        "POST",
        "/api/instances",
        {
            "title": title,
            "repo_path": str(dev.checkout),
            "prompt": "Work on %s" % title,
            "program": "claude",
        },
    )
    if st not in (200, 201, 202):
        raise RuntimeError("create %s: %s %s" % (title, st, body))
    if screen == "idle":
        wait("%s settled" % title, lambda: settled(dev, title), 120)
    else:
        wait(
            "%s %s" % (title, screen),
            lambda: (dev.row(title) or {}).get("path")
            and (dev.row(title) or {}).get("activity") == screen,
            120,
        )


def last_move(dev: PortDevice, title: str) -> Optional[dict]:
    got = [m for m in dev.moves() if m.get("title") == title]
    got.sort(key=lambda m: float(m.get("started") or 0))
    return got[-1] if got else None


def move_ended(dev: PortDevice, title: str, after: float) -> Optional[dict]:
    m = last_move(dev, title)
    if (
        m
        and float(m.get("started") or 0) >= after - 1
        and m.get("state")
        in (
            "done",
            "rolled_back",
            "refused",
        )
    ):
        return m
    return None


def move_to(src: PortDevice, title: str, dst: str) -> tuple:
    """The app's Move to…: ``/move-to`` (it waits for the session's pause);
    a MindFlock older than that (0.24.x) moves with ``/handoff``, which its
    own Move to… called."""
    q = urllib.parse.quote(title, safe="")
    st, body = src.api("POST", "/api/instances/%s/move-to" % q, {"device": dst})
    if st in (404, 405) and not (body or {}).get("move"):
        st, body = src.api("POST", "/api/instances/%s/handoff" % q, {"device": dst})
    return st, body


def brief(m: Optional[dict]) -> dict:
    m = m or {}
    return {
        k: m.get(k)
        for k in (
            "id",
            "state",
            "code",
            "error",
            "remote_title",
            "conversation",
            "conversation_reason",
        )
        if m.get(k) not in (None, "")
    }


def bring_back(home: PortDevice, mid: str, tries: int = 20) -> tuple:
    """Bring back (the app's undo of move ``mid``), pressed again while the
    copy there is mid-turn, as a person would → ``(status, body, answers)``."""
    answers = []
    st, body = 0, {}
    for _ in range(tries):
        st, body = home.api(
            "POST", "/api/placement/moves/%s/undo" % mid, {}, timeout=400
        )
        mv = (body or {}).get("move") or {}
        answers.append([st, mv.get("code"), (body or {}).get("error")])
        if st == 200 or mv.get("code") not in ("not_at_turn_boundary", "draft"):
            break
        time.sleep(3)
    return st, body, answers


def arrived(dst: PortDevice, title: str) -> Optional[dict]:
    r = settled(dst, title)
    return r if r and r.get("path") else None


# --------------------------------------------------------------------------- #
# The cases
# --------------------------------------------------------------------------- #
def case_idle(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "idle-one"
    make(laptop, t)
    before = give_work(laptop, t)
    t0 = time.time()
    st, body = move_to(laptop, t, MINI)
    m = wait("the move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    there = (
        wait("it on the mac-mini", lambda: arrived(mini, t), 120)
        if m.get("state") == "done"
        else None
    )
    after = fingerprint(mini, t) if there else {}
    bad = differs(before, after) if there else ["not there"]
    r.step(
        "idle: moved to the mac-mini with its branch, commit, edit and new file",
        st == 202
        and m.get("state") == "done"
        and not bad
        and one_live(copies([laptop, mini], t), MINI),
        request=[st, body],
        move=brief(m),
        differs=bad,
        there=after.get("files"),
        branch=[before["branch"], after.get("branch")],
    )
    if m.get("state") != "done":
        return
    # Bring back: the app's undo of that move.
    t1 = time.time()
    st, body, answers = bring_back(laptop, m["id"])
    home = (
        wait("it back on the laptop", lambda: arrived(laptop, t), 180)
        if st == 200
        else None
    )
    back = fingerprint(laptop, t) if home else {}
    bad = differs_home(before, back) if home else ["not back"]
    r.step(
        "idle: Bring back brings it home the same",
        st == 200 and not bad and one_live(copies([laptop, mini], t), LAPTOP),
        answers=answers,
        move=brief((body or {}).get("move")),
        differs=bad,
        took_s=round(time.time() - t1, 1),
    )


def case_working(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "busy-one"
    make(laptop, t, "working")
    before = give_work(laptop, t)
    t0 = time.time()
    st, body = move_to(laptop, t, MINI)
    time.sleep(8)
    waiting = (laptop.row(t) or {}).get("move") or {}
    _w, waits = laptop.api("GET", "/api/placement/waiting")
    where = copies([laptop, mini], t)
    if laptop.keeps_moves:
        r.step(
            "working: the move waits for its pause, the session stays here "
            "meanwhile",
            st == 202
            and one_live(where, LAPTOP)
            and t in ((waits or {}).get("waits") or {}),
            request=[st, body],
            row_move=waiting,
            waits=list(((waits or {}).get("waits") or {}).keys()),
        )
    else:
        r.step(
            "working: an older MindFlock refuses a move mid-turn, says why in "
            "words, and the session stays here untouched",
            st == 409
            and "mid-turn" in str((body or {}).get("error") or "")
            and one_live(where, LAPTOP)
            and not differs(before, fingerprint(laptop, t)),
            request=[st, body],
            where=where,
        )
    laptop.set_roles({t: {"screen": "idle", "lines": ["Done for now."]}})
    if not laptop.keeps_moves:  # the person presses Move to again, idle now
        wait("it settled", lambda: settled(laptop, t), 60)
        t0 = time.time()
        move_to(laptop, t, MINI)
    m = wait("the move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    there = (
        wait("it on the mac-mini", lambda: arrived(mini, t), 120)
        if m.get("state") == "done"
        else None
    )
    # The pause may have let the stub write nothing new: compare the work.
    after = fingerprint(mini, t) if there else {}
    bad = differs(before, after) if there else ["not there"]
    r.step(
        "working: at its pause it moved, the same",
        m.get("state") == "done" and not bad,
        move=brief(m),
        differs=bad,
    )


def case_cancel(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "kept-one"
    make(laptop, t, "working")
    before = give_work(laptop, t)
    st, body = move_to(laptop, t, MINI)
    time.sleep(4)
    cst, cbody = laptop.api(
        "POST", "/api/instances/%s/move-to/cancel" % urllib.parse.quote(t, safe="")
    )
    laptop.set_roles({t: {"screen": "idle", "lines": ["Done for now."]}})
    time.sleep(20)  # a pause comes: a cancelled move must not go anyway
    _w, waits = laptop.api("GET", "/api/placement/waiting")
    now = fingerprint(laptop, t)
    bad = differs(before, now)
    # An older MindFlock keeps no move to cancel: it refused it mid-turn, so
    # what must hold is the same: it never goes.
    asked = (st == 202 and cst == 200) if laptop.keeps_moves else st == 409
    r.step(
        "cancel: a waiting move cancelled stays here, untouched, and never goes",
        asked
        and one_live(copies([laptop, mini], t), LAPTOP)
        and t not in ((waits or {}).get("waits") or {})
        and not bad,
        request=[st, body],
        cancel=[cst, cbody],
        differs=bad,
    )


def _mid_move(
    r: Run,
    src: PortDevice,
    dst: PortDevice,
    t: str,
    before: Dict[str, Any],
    start,
    label: str,
    late: bool = False,
) -> None:
    """Start a move with ``start()``, stop ``dst`` once its copy exists
    (``late``: once the copy's agent runs), and check that the session is
    still on ``src`` with its work."""
    t0 = time.time()
    done: Dict[str, Any] = {}
    th = threading.Thread(target=lambda: done.update(r=start()), daemon=True)
    th.start()

    quiet = [time.time()]

    def copy_there() -> Optional[dict]:
        m = last_move(src, t)
        if m and float(m.get("started") or 0) >= t0 - 1 and m.get("remote_title"):
            return m
        # "waiting": asked for before the pause was seen, it goes at the pause.
        # (Its own record: the session's row is a snapshot that comes later.)
        kept = (src.api("GET", "/api/placement/waiting")[1] or {}).get("waits") or {}
        waits = (kept.get(t) or {}).get("stage") in ("waiting", "moving")
        if waits or "r" not in done or (m and m.get("state") == "running"):
            quiet[:] = [time.time()]
        elif time.time() - quiet[0] > 5:  # not just between two records
            raise RuntimeError("the move ended early: %r %r" % (done["r"], m))
        return None

    m0 = wait("the copy started there", copy_there, 240, 0.05 if late else 0.2)
    if late:
        wait("its agent there", lambda: dst.agent_running(t), 60, 0.02)
    dst.kill()
    th.join(400)
    m = wait("the move to end", lambda: move_ended(src, t, t0), 400, 1)
    here = src.row(t)
    now = fingerprint(src, t) if here else {}
    bad = differs(before, now) if here else ["not here"]
    r.step(
        "%s: the other side stopped halfway; the move rolled back and nothing was lost"
        % label,
        m.get("state") == "rolled_back" and here is not None and not bad,
        killed_at=m0.get("steps", [])[-1:] if isinstance(m0.get("steps"), list) else "",
        move=brief(m),
        request=done.get("r"),
        differs=bad,
    )


def case_stopped_late(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    case_stopped(r, laptop, mini, t="late-one", label="stopped-late", late=True)


def case_stopped(
    r: Run,
    laptop: PortDevice,
    mini: PortDevice,
    t: str = "cut-one",
    label: str = "stopped",
    late: bool = False,
) -> None:
    make(laptop, t)
    before = give_work(laptop, t)
    _mid_move(
        r,
        laptop,
        mini,
        t,
        before,
        lambda: move_to(laptop, t, MINI),
        label,
        late,
    )
    mini.restart()
    wait("the devices to see each other again", lambda: relinked(laptop, mini), 120)
    leftover = mini.row(t)
    t0 = time.time()
    st, body = move_to(laptop, t, MINI)
    m = wait("the second move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    there = (
        wait("it there", lambda: arrived(mini, t), 120)
        if m.get("state") == "done"
        else None
    )
    after = fingerprint(mini, t) if there else {}
    bad = differs(before, after) if there else ["not there"]
    r.step(
        label + ": once the mac-mini is back, moving it again works, the same",
        m.get("state") == "done" and not bad,
        leftover_there_before=bool(leftover),
        move=brief(m),
        differs=bad,
    )


def case_back_stopped(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "home-one"
    make(laptop, t)
    before = give_work(laptop, t)
    t0 = time.time()
    move_to(laptop, t, MINI)
    m = wait("the move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    if m.get("state") != "done" or not wait("it there", lambda: arrived(mini, t), 120):
        r.step("back-stopped: the first move", False, move=brief(m))
        return
    mid = m["id"]
    # Bring back, and the laptop (the side it comes home to) stops halfway:
    # the mac-mini drives this move, so watch ITS record.
    t1 = time.time()
    done: Dict[str, Any] = {}

    def undo() -> None:
        try:
            done["r"] = bring_back(laptop, mid)
        except Exception as e:  # noqa: BLE001 — the laptop is killed under it
            done["r"] = ("dropped", str(e))

    th = threading.Thread(target=undo, daemon=True)
    th.start()

    def copy_home() -> Optional[dict]:
        mm = last_move(mini, t)
        if mm and float(mm.get("started") or 0) >= t1 - 1 and mm.get("remote_title"):
            return mm
        if "r" in done:
            raise RuntimeError("the Bring back ended early: %r %r" % (done["r"], mm))
        return None

    m0 = wait("the copy started at home", copy_home, 240, 0.2)
    laptop.kill()
    th.join(60)
    mm = wait("the mac-mini's move to end", lambda: move_ended(mini, t, t1), 400, 1)
    still = mini.row(t)
    now = fingerprint(mini, t) if still else {}
    bad = differs(before, now) if still else ["not on the mac-mini"]
    r.step(
        "back-stopped: the laptop stopped halfway through Bring back; it is still "
        "on the mac-mini with its work",
        mm.get("state") == "rolled_back" and still is not None and not bad,
        killed_at=m0.get("steps", [])[-1:] if isinstance(m0.get("steps"), list) else "",
        move=brief(mm),
        differs=bad,
    )
    laptop.restart()
    wait("the devices to see each other again", lambda: relinked(laptop, mini), 120)
    st, body, answers = bring_back(laptop, mid)
    if st != 200 and not laptop.keeps_moves:
        # An older MindFlock keeps its finished moves in memory only: after
        # its restart Bring back is gone there ("no finished move … to
        # undo"). The person moves it home from where it is instead.
        t2 = time.time()
        st2, body2 = move_to(mini, t, LAPTOP)
        mm = wait("the move home to end", lambda: move_ended(mini, t, t2), 300, 1)
        answers.append(["moved home from the mac-mini", st2, brief(mm)])
        st = 200 if mm.get("state") == "done" else st2
        body = {"move": mm}
    home = wait("it back home", lambda: arrived(laptop, t), 180) if st == 200 else None
    back = fingerprint(laptop, t) if home else {}
    bad = differs_home(before, back) if home else ["not back"]
    r.step(
        "back-stopped: once the laptop is back, Bring back works, the same",
        st == 200 and not bad and mini.row(t) is None,
        answers=answers,
        move=brief((body or {}).get("move")),
        differs=bad,
    )


# --------------------------------------------------------------------------- #
# Round trips and failures: after each, exactly one live copy, nothing lost,
# and the person told where it is.
# --------------------------------------------------------------------------- #
def case_sent_stopped(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """The laptop, which sends the session and drives the move, stops once
    the copy there exists; its restart settles the move it wrote down
    (core.placement_handoff.recover)."""
    t = "sent-mid"
    make(laptop, t)
    before = give_work(laptop, t)
    t0 = time.time()
    done: Dict[str, Any] = {}

    def go() -> None:
        try:
            done["r"] = move_to(laptop, t, MINI)
        except Exception as e:  # noqa: BLE001 — the laptop is killed under it
            done["r"] = ("dropped", str(e))

    th = threading.Thread(target=go, daemon=True)
    th.start()

    def copy_there() -> Optional[dict]:
        m = last_move(laptop, t)
        if m and float(m.get("started") or 0) >= t0 - 1 and m.get("remote_title"):
            return m
        if (
            m
            and float(m.get("started") or 0) >= t0 - 1
            and m.get("state")
            in (
                "done",
                "rolled_back",
                "refused",
            )
        ):
            raise RuntimeError("the move ended before the copy: %r" % (m,))
        return None

    m0 = wait("the copy started there", copy_there, 240, 0.05)
    laptop.kill()
    th.join(60)
    laptop.restart()
    wait("the devices to see each other again", lambda: relinked(laptop, mini), 120)
    # The restart settles the move it wrote down (placement_handoff.recover):
    # judged by where the session is, then by what the person is told — a
    # move the restart finished is in the moves list, one it rolled back is
    # in the placement log.
    seen: List[Any] = []
    one = None
    on = ""
    end = time.time() + 300
    while time.time() < end:
        w = copies([laptop, mini], t)
        if not seen or seen[-1][1] != w:
            seen.append([round(time.time() - t0), w])
        for name in (LAPTOP, MINI):
            if one_live(w, name):
                one, on = w, name
        if one:
            break
        time.sleep(3)
    m = move_ended(laptop, t, t0) or {}
    logged = [
        {k: x.get(k) for k in ("kind", "reason")}
        for x in (
            (laptop.api("GET", "/api/placement/log?session=" + t)[1] or {}).get("rows")
            or []
        )
        if x.get("session") == t and float(x.get("at") or 0) >= t0 - 1
    ]
    if not on:
        on = MINI if m.get("state") == "done" else LAPTOP
    dev = mini if on == MINI else laptop
    after = (
        fingerprint(dev, t)
        if (dev.row(t) and (on == LAPTOP or arrived(mini, t)))
        else {}
    )
    bad = differs(before, after) if after else ["not on " + on]
    r.step(
        "sent-stopped: the laptop stopped halfway through a move; once it is back "
        "the move is settled, with exactly one live copy, with its work",
        bool(one) and not bad,
        killed_at=m0.get("steps", [])[-1:] if isinstance(m0.get("steps"), list) else "",
        request=done.get("r"),
        move=brief(m),
        told=told(laptop, t, m),
        on=on,
        logged=logged,
        seen=seen,
        mini_moves=[brief(x) for x in mini.moves() if x.get("title") == t],
        differs=bad,
    )
    r.step(
        "sent-stopped: the moves list says how the restart settled it",
        m.get("state") == ("done" if on == MINI else "rolled_back"),
        in_moves_list=brief(m) if m else None,
        in_log=logged,
    )
    if m.get("state") != "done":
        # Rolled back: it is still here, and moving it again works.
        t1 = time.time()
        m2 = go_there(laptop, mini, t)
        after = fingerprint(mini, t) if m2 and m2.get("state") == "done" else {}
        bad = differs(before, after) if after else ["not there"]
        r.step(
            "sent-stopped: moving it again after the rolled-back move works, the same",
            bool(after) and not bad and laptop.row(t) is None,
            move=brief(m2),
            took=round(time.time() - t1),
            differs=bad,
        )
        return
    # Home again with Bring back: the move settled by the restart offers it.
    st, body, answers = bring_back(laptop, str(m.get("id") or ""))
    home = wait("it back home", lambda: arrived(laptop, t), 180) if st == 200 else None
    back = fingerprint(laptop, t) if home else {}
    bad = differs_home(before, back) if home else ["not back"]
    r.step(
        "sent-stopped: Bring back after the settled move works, the same",
        st == 200 and not bad and mini.row(t) is None,
        answers=answers,
        differs=bad,
    )


def copies(devs: List[PortDevice], title: str) -> Dict[str, Dict[str, bool]]:
    """Where ``title`` is: a row in the list, its agent running."""
    return {
        d.name: {"row": d.row(title) is not None, "agent": d.agent_running(title)}
        for d in devs
    }


def one_live(where: Dict[str, Dict[str, bool]], on: str) -> bool:
    """Exactly one copy, on ``on``: listed and running there, neither listed
    nor running anywhere else."""
    return all(
        (w["row"] and w["agent"]) if name == on else not (w["row"] or w["agent"])
        for name, w in where.items()
    )


def told(src: PortDevice, title: str, m: Optional[dict]) -> Dict[str, Any]:
    """What the person is told about where it is: the move record's words,
    and the line the session's row (or the moved hint) carries."""
    row = src.row(title) or {}
    return {
        "move": brief(m),
        "row_move": row.get("move") or row.get("moved") or "",
    }


def go_there(src: PortDevice, dst: PortDevice, title: str) -> Optional[dict]:
    """Move ``title`` from ``src`` to ``dst`` and wait for it to land →
    the finished move record."""
    t0 = time.time()
    st, body = move_to(src, title, dst.name)
    # An older MindFlock keeps no move for the pause: "can't move now … try
    # again when it is idle" — the person presses Move to again.
    for _ in range(40):
        if src.keeps_moves or (body or {}).get("code") != "not_at_turn_boundary":
            break
        time.sleep(3)
        t0 = time.time()
        st, body = move_to(src, title, dst.name)
    m = wait("the move to end", lambda: move_ended(src, title, t0), 300, 1)
    if m.get("state") == "done":
        wait("it on " + dst.name, lambda: arrived(dst, title), 120)
    return m


def case_twice(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "twice-one"
    make(laptop, t)
    before = give_work(laptop, t)
    for n in (1, 2):
        m = go_there(laptop, mini, t)
        where = copies([laptop, mini], t)
        after = fingerprint(mini, t) if m.get("state") == "done" else {}
        bad = differs_home(before, after) if after else ["not there"]
        r.step(
            "twice: move %d to the mac-mini: one live copy there, the same" % n,
            m.get("state") == "done" and not bad and one_live(where, MINI),
            move=brief(m),
            where=where,
            differs=bad,
        )
        if m.get("state") != "done":
            return
        away = folder(mini, t)
        st, body, answers = bring_back(laptop, m["id"])
        home = wait("it home", lambda: arrived(laptop, t), 180) if st == 200 else None
        where = copies([laptop, mini], t)
        back = fingerprint(laptop, t) if home else {}
        bad = differs_home(before, back) if home else ["not back"]
        r.step(
            "twice: Bring back %d: one live copy here, the same" % n,
            st == 200 and not bad and one_live(where, LAPTOP),
            answers=answers,
            where=where,
            differs=bad,
            # Point 4: what the mac-mini keeps of a session that left it.
            folder_left_there=bool(away) and Path(away).exists(),
        )


def case_two(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    ts = ("pair-a", "pair-b")
    before = {}
    for t in ts:
        make(laptop, t)
        before[t] = give_work(laptop, t)
    t0 = time.time()
    got: Dict[str, Any] = {}
    threads = [
        threading.Thread(
            target=lambda t=t: got.update({t: move_to(laptop, t, MINI)}), daemon=True
        )
        for t in ts
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(120)
    for t in ts:
        m = wait("%s's move to end" % t, lambda t=t: move_ended(laptop, t, t0), 400, 1)
        if m.get("state") == "done":
            wait("%s there" % t, lambda t=t: arrived(mini, t), 120)
        where = copies([laptop, mini], t)
        after = fingerprint(mini, t) if m.get("state") == "done" else {}
        bad = differs(before[t], after) if after else ["not there"]
        r.step(
            "two: %s moved at the same time as the other: one live copy, the same" % t,
            m.get("state") == "done" and not bad and one_live(where, MINI),
            request=got.get(t),
            move=brief(m),
            where=where,
            differs=bad,
        )


def freeze(dev: PortDevice, on: bool) -> None:
    """The computer falls asleep (its server stops answering, its agents
    stop too: SIGSTOP to its process group) or wakes (SIGCONT)."""
    import signal as _signal

    if dev.proc is not None and dev.proc.poll() is None:
        os.killpg(dev.proc.pid, _signal.SIGSTOP if on else _signal.SIGCONT)


def case_asleep(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    t = "sleepy-one"
    make(laptop, t)
    before = give_work(laptop, t)
    freeze(mini, True)
    t0 = time.time()
    try:
        st, body = move_to(laptop, t, MINI)
        m = wait("the move to end", lambda: move_ended(laptop, t, t0), 400, 1)
    finally:
        freeze(mini, False)
    took = round(time.time() - t0, 1)
    time.sleep(10)  # awake again: nothing of it may start there now
    where = copies([laptop, mini], t)
    now = fingerprint(laptop, t)
    bad = differs(before, now)
    r.step(
        "asleep: a move to a computer that is asleep does not go; it stays here "
        "with its work, and the person is told why",
        m.get("state") in ("rolled_back", "refused")
        and not bad
        and one_live(where, LAPTOP)
        and bool(m.get("error")),
        request=[st, body],
        took_s=took,
        told=told(laptop, t, m),
        where=where,
        differs=bad,
    )
    wait("the devices to see each other again", lambda: relinked(laptop, mini), 120)
    m = go_there(laptop, mini, t)
    where = copies([laptop, mini], t)
    after = fingerprint(mini, t) if m.get("state") == "done" else {}
    bad = differs(before, after) if after else ["not there"]
    r.step(
        "asleep: once it wakes, the move goes, the same",
        m.get("state") == "done" and not bad and one_live(where, MINI),
        move=brief(m),
        where=where,
        differs=bad,
    )


def case_cut(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """The link goes in the middle: the mac-mini stops answering once its
    copy exists (asleep, not dead: it wakes later still holding it)."""
    t = "cut-mid"
    make(laptop, t)
    before = give_work(laptop, t)
    t0 = time.time()
    done: Dict[str, Any] = {}
    th = threading.Thread(
        target=lambda: done.update(r=move_to(laptop, t, MINI)), daemon=True
    )
    th.start()

    def copy_there() -> Optional[dict]:
        m = last_move(laptop, t)
        if m and float(m.get("started") or 0) >= t0 - 1 and m.get("remote_title"):
            return m
        if (
            m
            and float(m.get("started") or 0) >= t0 - 1
            and m.get("state")
            in (
                "done",
                "rolled_back",
                "refused",
            )
        ):
            raise RuntimeError("the move ended before the copy: %r" % (m,))
        return None

    wait("the copy started there", copy_there, 240, 0.1)
    freeze(mini, True)
    try:
        m = wait("the move to end", lambda: move_ended(laptop, t, t0), 500, 1)
    finally:
        freeze(mini, False)
    # Awake: it must notice the copy it held was given up, and not run it.
    one = None
    seen: List[Any] = []
    if m.get("state") != "done":
        end = time.time() + 180
        while time.time() < end:
            w = copies([laptop, mini], t)
            if not seen or seen[-1][1] != w:
                seen.append([round(time.time() - t0), w])
            if one_live(w, LAPTOP):
                one = w
                break
            time.sleep(3)
    where = copies([laptop, mini], t)
    if m.get("state") == "done":
        after = fingerprint(mini, t) if arrived(mini, t) else {}
        ok = one_live(where, MINI) and after and not differs(before, after)
        bad = differs(before, after) if after else ["not there"]
    else:
        now = fingerprint(laptop, t)
        bad = differs(before, now)
        ok = bool(one) and not bad
    r.step(
        "cut: the link went mid-move; once it is back there is exactly one live "
        "copy, with its work, and the person is told where",
        bool(ok) and bool(m.get("error") or m.get("state") == "done"),
        request=done.get("r"),
        told=told(laptop, t, m),
        where=where,
        seen=seen,
        there=[
            {k: x.get(k) for k in ("title", "status", "activity", "move", "path")}
            for x in mini.rows()
            if str(x.get("title") or "").startswith(t)
        ],
        mini_moves=[brief(x) for x in mini.moves() if x.get("title") == t],
        differs=bad,
    )


#: A conversation for the session, as Claude Code would have left it: the
#: thread marker naming it and its transcript under the scratch home's
#: ~/.claude (run with the laptop's own environment and checkout).
SEED_CONVERSATION = r"""
import json, os, sys, uuid
from backend.providers import claude, thread_markers
from backend.session.tmux import to_mindflock_tmux_name
title, folder = sys.argv[1], sys.argv[2]
tid = str(uuid.uuid4())
thread_markers.record(to_mindflock_tmux_name(title), tid)
d = os.path.join(claude.conversation_config_dir(""), "projects",
                 claude._project_slug(folder))
os.makedirs(d, exist_ok=True)
with open(os.path.join(d, tid + ".jsonl"), "w") as f:
    for role, text in (("user", "Work on it"), ("assistant", "On it: step one done.")):
        f.write(json.dumps({"type": role, "sessionId": tid, "cwd": folder,
                            "message": {"role": role, "content": text}}) + "\n")
print(tid)
"""


def seed_conversation(dev: PortDevice, title: str) -> str:
    """Give ``title`` on ``dev`` a conversation → its id ("" when the
    checkout there can't say one: an older MindFlock carries none)."""
    out = subprocess.run(
        [dev.facts["python"], "-c", SEED_CONVERSATION, title, folder(dev, title)],
        cwd=str(dev.scratch / "cwd"),
        env=dev.env,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip() if out.returncode == 0 else ""


def files_named(dev: PortDevice, name: str) -> List[str]:
    """Every file called ``name`` under ``dev``'s scratch home."""
    return [str(p) for p in dev.home.rglob(name)]


def case_conversation(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """The conversation goes whole to a MindFlock that takes it; to an
    older one the move says, in words, that it goes as a summary, and
    nothing of it is left half-sent there."""
    t = "talky-one"
    make(laptop, t)
    before = give_work(laptop, t)
    tid = seed_conversation(laptop, t) if laptop.keeps_moves else ""
    m = go_there(laptop, mini, t)
    where = copies([laptop, mini], t)
    after = fingerprint(mini, t) if m.get("state") == "done" else {}
    bad = differs(before, after) if after else ["not there"]
    landed = files_named(mini, tid + ".jsonl") if tid else []
    _st, devs = laptop.api("GET", "/api/devices")
    note = next(
        (
            d.get("move_note")
            for d in (devs or {}).get("devices") or []
            if d.get("device") == MINI
        ),
        None,
    )
    reason = str(m.get("conversation_reason") or "")
    if not laptop.keeps_moves:
        # An older sender carries no conversation at all: a summary.
        conv_ok = not m.get("conversation") or m.get("conversation") == "summary"
        said = "the older laptop sends a summary"
    elif mini.keeps_moves:
        # The stub agent never shows it resumed a conversation, so the move
        # may end "summary" for that reason alone, with the transcript
        # placed there: that much is proven, the resume needs a real agent.
        conv_ok = (
            bool(tid)
            and bool(landed)
            and (
                m.get("conversation") != "summary"
                or "had resumed the conversation" in reason
            )
        )
        said = "the conversation went whole (its transcript is there)"
    else:
        conv_ok = (
            bool(tid)
            and m.get("conversation") == "summary"
            and "older MindFlock" in reason
            and not landed
            and "older MindFlock" in str(note or "")
        )
        said = "the move said first and after that it goes as a summary"
    r.step(
        "conversation: %s; branch and work the same, one live copy" % said,
        m.get("state") == "done" and not bad and one_live(where, MINI) and conv_ok,
        conversation_id=tid,
        move=brief(m),
        move_note_before=note,
        transcript_there=landed,
        where=where,
        differs=bad,
    )


def case_reopen(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """After a move the original is in Recently closed here. Reopen (or
    "bring back X" in the top box, which reopens) must not start a second
    copy while the session runs on the other computer."""
    t = "reopened-one"
    make(laptop, t)
    give_work(laptop, t)
    m = go_there(laptop, mini, t)
    if m.get("state") != "done":
        r.step("reopen: the first move", False, move=brief(m))
        return
    wait("the devices to see each other again", lambda: relinked(laptop, mini), 60)
    _st, items = laptop.api("GET", "/api/recently-closed")
    rows = items if isinstance(items, list) else (items or {}).get("items") or []
    entry = next((e for e in rows if e.get("title") == t), None)
    st, body = (
        laptop.api("POST", "/api/recently-closed/%s/reopen" % entry["id"])
        if entry
        else (0, {})
    )
    time.sleep(5)
    where = copies([laptop, mini], t)
    live_here = [x for x in laptop.rows() if str(x.get("title") or "").startswith(t)]
    r.step(
        "reopen: the moved original is not reopened here while it runs on the "
        "mac-mini; the person is told where it is",
        bool(entry)
        and st == 409
        and (body or {}).get("code") == "moved_away"
        and "runs there now" in str((body or {}).get("error") or "")
        and one_live(where, MINI)
        and not live_here,
        entry=bool(entry),
        reopen=[st, (body or {}).get("error") or body],
        where=where,
        here=[x.get("title") for x in live_here],
    )


def cards(dev: PortDevice, title: str) -> List[dict]:
    """The questions waiting on the person for ``title`` on ``dev`` (a
    MindFlock without the Decisions list answers 404: none known)."""
    st, body = dev.api(
        "GET", "/api/decisions?session=%s" % urllib.parse.quote(title, safe="")
    )
    return list((body or {}).get("cards") or []) if st == 200 else []


def case_asking(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """A session waiting on a question when the move is asked for: it does
    not go with the question open, the question is answered once, here, and
    is not asked again there."""
    t = "asking-one"
    make(laptop, t)
    before = give_work(laptop, t)
    laptop.set_roles({t: {"screen": "ask", "lines": ["I need to add a dependency."]}})
    asking = wait(
        "the question shown",
        lambda: (laptop.row(t) or {}).get("activity") not in (None, "", "idle")
        and (laptop.row(t) or {}).get("activity"),
        60,
    )
    t0 = time.time()
    st, body = move_to(laptop, t, MINI)
    time.sleep(12)
    where = copies([laptop, mini], t)
    m = last_move(laptop, t)
    ended = m if m and float(m.get("started") or 0) >= t0 - 1 else None
    r.step(
        "asking: with a question open it does not go; it stays here and says so",
        one_live(where, LAPTOP)
        and (st == 202 or st >= 400)
        and not (ended and ended.get("state") == "done"),
        activity=asking,
        request=[st, body],
        move=brief(ended),
        where=where,
        cards_here=len(cards(laptop, t)),
    )
    # The person answers it here (the stub moves on), then the move goes:
    # kept by a newer MindFlock until this pause, asked again on an older one.
    laptop.set_roles({t: {"screen": "idle", "lines": ["Added it."]}})
    wait("it settled", lambda: settled(laptop, t), 60)
    if st != 202:
        t0 = time.time()
        st, body = move_to(laptop, t, MINI)
    m = wait("the move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    there = (
        wait("it there", lambda: arrived(mini, t), 120)
        if m.get("state") == "done"
        else None
    )
    time.sleep(5)
    shown = screen(mini, t) if there else ""
    asked_there = "Do you want to proceed" in shown and "❯ 1. Yes" in shown
    left = {"here": cards(laptop, t), "there": cards(mini, t)}
    where = copies([laptop, mini], t)
    after = fingerprint(mini, t) if there else {}
    bad = differs(before, after) if there else ["not there"]
    r.step(
        "asking: once answered here it moved; the question is not asked again "
        "there and no card for it is left on either side",
        m.get("state") == "done"
        and not bad
        and one_live(where, MINI)
        and not asked_there
        and not left["here"]
        and not left["there"],
        request=[st, body],
        move=brief(m),
        where=where,
        differs=bad,
        asked_there=asked_there,
        proceed_lines=[
            ln.strip()[:160] for ln in shown.split("\\n") if "proceed" in ln.lower()
        ][:4],
        cards_left={
            k: [[c.get("kind"), c.get("title") or c.get("session")] for c in v]
            for k, v in left.items()
        },
    )


def case_noproject(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """The mac-mini has no checkout of the project at all."""
    t = "lone-one"
    make(laptop, t)
    before = give_work(laptop, t)
    subprocess.run(["rm", "-rf", str(mini.checkout)], check=True)
    try:
        _noproject(r, laptop, mini, t, before)
    finally:
        if not mini.checkout.exists():  # the next cases expect it
            subprocess.run(
                ["git", "clone", "-q", REPO_URL, str(mini.checkout)],
                env=mini.git_env(),
                check=False,
            )


def _noproject(
    r: Run, laptop: PortDevice, mini: PortDevice, t: str, before: Dict[str, Any]
) -> None:
    m = go_there(laptop, mini, t)
    where = copies([laptop, mini], t)
    if m.get("state") == "done":
        after = fingerprint(mini, t)
        bad = differs(before, after)
        ok = not bad and one_live(where, MINI)
    else:
        bad = differs(before, fingerprint(laptop, t))
        ok = not bad and one_live(where, LAPTOP) and bool(m.get("error"))
    r.step(
        "noproject: to a computer without the project it moves, or stays here "
        "whole with a plain reason",
        ok,
        move=brief(m),
        told=told(laptop, t, m),
        where=where,
        differs=bad,
    )
    if m.get("state") == "done":
        st, body, answers = bring_back(laptop, m["id"])
        home = wait("it home", lambda: arrived(laptop, t), 180) if st == 200 else None
        where = copies([laptop, mini], t)
        back = fingerprint(laptop, t) if home else {}
        bad = differs_home(before, back) if home else ["not back"]
        r.step(
            "noproject: and Bring back brings it home the same",
            st == 200 and not bad and one_live(where, LAPTOP),
            answers=answers,
            where=where,
            differs=bad,
        )


def case_gone_home(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """Point 4: after the move the laptop's folder for it is cleaned up (as
    the finished-session tidy does); Bring back must still bring it home."""
    t = "tidied-one"
    make(laptop, t)
    before = give_work(laptop, t)
    was = folder(laptop, t)
    m = go_there(laptop, mini, t)
    if m.get("state") != "done":
        r.step("gone-home: the first move", False, move=brief(m))
        return
    kept = bool(was) and Path(was).exists()
    branch = before.get("branch") or ""
    if kept:
        laptop.git(str(laptop.checkout), "worktree", "remove", "--force", was)
        subprocess.run(["rm", "-rf", was], check=False)
    st, body, answers = bring_back(laptop, m["id"])
    home = wait("it home", lambda: arrived(laptop, t), 180) if st == 200 else None
    where = copies([laptop, mini], t)
    back = fingerprint(laptop, t) if home else {}
    bad = differs_home(before, back) if home else ["not back"]
    r.step(
        "gone-home: its old folder here was removed after it left; Bring back "
        "still brings it home the same",
        st == 200 and not bad and one_live(where, LAPTOP),
        folder_kept_after_move=kept,
        branch_kept_after_move=bool(
            laptop.git(str(laptop.checkout), "branch", "--list", branch)
        ),
        answers=answers,
        where=where,
        differs=bad,
    )


def loose_project(dev: PortDevice) -> Path:
    """A project with no remote at all on ``dev``: one commit, ``seed``."""
    repo = dev.home / "loose"
    env = dev.git_env()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    (repo / "README.md").write_text("# demo\n")
    (repo / "app.py").write_text("print('hello')\n")
    g = [
        "git",
        "-C",
        str(repo),
        "-c",
        "user.name=qa",
        "-c",
        "user.email=qa@example.invalid",
    ]
    subprocess.run(g + ["add", "-A"], check=True, env=env)
    subprocess.run(g + ["commit", "-q", "-m", "seed"], check=True, env=env)
    return repo


def folder_bytes(path: str) -> dict:
    """Every file under ``path`` (its bytes' SHA-256 and mode) and its git
    index, read without git's optional locks: looking writes nothing."""
    import hashlib

    out = {}
    for d, dirs, files in os.walk(path):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(d, f)
            if os.path.islink(p):
                out[os.path.relpath(p, path)] = "link:" + os.readlink(p)
                continue
            with open(p, "rb") as fh:
                digest = hashlib.sha256(fh.read()).hexdigest()
            out[os.path.relpath(p, path)] = "%o:%s" % (os.stat(p).st_mode, digest)
    index = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "index"],
        cwd=path,
        capture_output=True,
        text=True,
        env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
    ).stdout.strip()
    if index and os.path.isfile(index):
        with open(index, "rb") as fh:
            out[":index"] = hashlib.sha256(fh.read()).hexdigest()
    return out


def case_noremote(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """The project has no remote: it can only travel as a bundle, both ways.
    Brought back, it must land in its own repository, on a new branch
    ``<branch>-back``, in a new folder beside the one it left from; that
    folder (files, index, HEAD) and its branch are not changed at all."""
    t = "noremote-one"
    repo = loose_project(laptop)
    laptop.set_roles({t: {"screen": "idle", "lines": ["Working on %s." % t]}})
    st, body = laptop.api(
        "POST",
        "/api/instances",
        {
            "title": t,
            "repo_path": str(repo),
            "prompt": "Work on it",
            "program": "claude",
        },
    )
    if st not in (200, 201, 202):
        raise RuntimeError("create %s: %s %s" % (t, st, body))
    wait("%s settled" % t, lambda: settled(laptop, t), 120)
    before = give_work(laptop, t)
    was = folder(laptop, t)
    left_head = laptop.git(was, "rev-parse", "HEAD")
    m = go_there(laptop, mini, t)
    where = copies([laptop, mini], t)
    there = folder(mini, t)
    r.step(
        "noremote: a project with no remote moves there as a bundle",
        m.get("state") == "done"
        and m.get("via") == "bundle"
        and not differs(before, fingerprint(mini, t))
        and one_live(where, MINI),
        move=brief(m),
        via=m.get("via"),
        where=where,
        there=there,
    )
    if m.get("state") != "done" or not there:
        return
    # Work done there: a commit on the branch, in the copy's own folder.
    # (PortDevice.git answers "" on a failure: a git of its server holding
    # the index lock for a moment would leave the file uncommitted, so the
    # commit is checked, and tried again.)
    (Path(there) / "made_there.txt").write_text("made on the mac-mini\n")
    for _ in range(10):
        mini.git(there, "add", "made_there.txt")
        mini.git(
            there,
            "-c",
            "user.name=qa there",
            "-c",
            "user.email=there@example.invalid",
            "commit",
            "-q",
            "-m",
            "Made on the mac-mini",
        )
        if mini.git(there, "log", "-1", "--format=%s") == "Made on the mac-mini":
            break
        time.sleep(0.5)
    old_bytes = folder_bytes(was)
    branch = str(before.get("branch") or "?")
    st, body, answers = bring_back(laptop, m["id"])
    home = wait("it home", lambda: arrived(laptop, t), 180) if st == 200 else None
    where = copies([laptop, mini], t)
    back = fingerprint(laptop, t) if home else {}
    now = folder(laptop, t)
    head = laptop.git(now, "rev-parse", "HEAD") if now else ""
    facts = {
        "folder": now,
        "new_folder_beside": bool(now)
        and Path(now).parent.resolve() == Path(was).parent.resolve()
        and Path(now).name.startswith(Path(was).name + "-back-"),
        "old_folder_untouched": folder_bytes(was) == old_bytes,
        "old_head": laptop.git(was, "rev-parse", "--abbrev-ref", "HEAD")
        + "@"
        + laptop.git(was, "rev-parse", "HEAD"),
        "new_branch": (
            laptop.git(now, "rev-parse", "--abbrev-ref", "HEAD") if now else ""
        ),
        "commit_left_with_kept": bool(head)
        and laptop.git(now, "rev-parse", "HEAD~1") == left_head,
        "top_commit": laptop.git(now, "log", "-1", "--format=%s|%an") if now else "",
        "branch_here": laptop.git(str(repo), "rev-parse", branch),
        "edit": back.get("files", {}).get(UNCOMMITTED[0]),
        "untracked": back.get("files", {}).get(UNTRACKED[0]),
        "status": back.get("status"),
        "note": (body or {}).get("note"),
    }
    r.step(
        "noremote: Bring back lands it in its own repository on a new branch, "
        "in a new folder beside the old one; the old folder and its branch as "
        "they were; its commits kept, the one made there on top, its "
        "uncommitted work back",
        st == 200
        and facts["new_folder_beside"]
        and facts["old_folder_untouched"]
        and facts["old_head"] == branch + "@" + left_head
        and facts["new_branch"] == branch + "-back"
        and facts["commit_left_with_kept"]
        and facts["top_commit"] == "Made on the mac-mini|qa there"
        and facts["branch_here"] == left_head
        and facts["edit"] == UNCOMMITTED[1]
        and facts["untracked"] == UNTRACKED[1]
        and facts["status"] == before["status"]
        and (
            "is back in its own project, on %s-back, in %s. %s itself and %s are "
            "as they were." % (branch, now, branch, was)
        )
        in str(facts["note"] or "")
        and one_live(where, LAPTOP),
        answers=answers,
        where=where,
        **facts,
    )


# --------------------------------------------------------------------------- #
def _theirs(dev: PortDevice, name: str) -> Optional[dict]:
    """The row ``dev`` lists for the OTHER computer's session ``name``."""
    for r in dev.rows():
        if r.get("device") and (r.get("display_title") or "") == name:
            return r
    return None


def case_same_name(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    """One name on both computers: made on each, renamed from the laptop
    on the mac-mini through the link, the top box asks which one, and a
    move to the mac-mini takes a free name there (never fails for it)."""
    t = "acme-api"
    make(laptop, t)
    make(mini, t)
    theirs = wait(
        "the mac-mini's acme-api listed on the laptop", lambda: _theirs(laptop, t), 60
    )
    r.step(
        "same-name: a session of one name on each computer",
        bool(laptop.row(t)) and bool(theirs) and bool(mini.row(t)),
        laptop=[
            x.get("title")
            for x in laptop.rows()
            if (x.get("display_title") or x.get("title")) == t
        ],
    )
    # Renamed on the mac-mini, from the laptop, through the link: the
    # laptop's next listing already says the new name.
    q = urllib.parse.quote(theirs["title"], safe="")
    st, body = laptop.api("POST", "/api/instances/%s/rename" % q, {"to": "acme-web"})
    listed = _theirs(laptop, "acme-web")
    st2, body2 = laptop.api(
        "POST",
        "/api/instances/%s/rename"
        % urllib.parse.quote((listed or {}).get("title") or "", safe=""),
        {"to": t},
    )
    r.step(
        "same-name: renamed on the mac-mini from the laptop, there and back",
        st == 200
        and (body or {}).get("title") == "acme-web"
        and bool(listed)
        and st2 == 200
        and bool(mini.row(t))
        and bool(laptop.row(t)),
        answers=[[st, body], [st2, body2]],
        listed=bool(listed),
        on_mini=[
            [x.get("title"), x.get("display_title"), x.get("status")]
            for x in mini.rows()
        ],
        on_laptop=[
            [x.get("title"), x.get("display_title"), x.get("status")]
            for x in laptop.rows()
        ],
    )
    # The top box: the plain name asks which one; with its computer it is that one.
    st, plain = laptop.api(
        "POST", "/api/router/route", {"text": "tell acme-api to run the tests"}
    )
    st3, exact = laptop.api(
        "POST",
        "/api/router/route",
        {"text": "tell acme-api on mac-mini to run the tests"},
    )
    r.step(
        "same-name: the top box asks which one, and 'on mac-mini' names it",
        st == 200
        and (plain or {}).get("target") is None
        and len((plain or {}).get("choices") or []) == 2
        and st3 == 200
        and (exact or {}).get("target") == theirs["title"],
        plain=plain,
        exact=exact,
    )
    # A move to the computer that has the name: it takes a free one there.
    t0 = time.time()
    st, body = move_to(laptop, t, MINI)
    m = wait("the move to end", lambda: move_ended(laptop, t, t0), 300, 1)
    there = (
        wait("it on the mac-mini as acme-api-2", lambda: arrived(mini, t + "-2"), 120)
        if (m or {}).get("state") == "done"
        else None
    )
    r.step(
        "same-name: moved to the mac-mini as acme-api-2, its own acme-api untouched",
        st == 202
        and (m or {}).get("state") == "done"
        and (m or {}).get("remote_title") == t + "-2"
        and bool(there)
        and bool(mini.row(t)),
        request=[st, body],
        move=brief(m),
    )


def relinked(a: PortDevice, b: PortDevice) -> bool:
    for d in (a, b):
        d.api("POST", "/api/devices/refresh", {})
    _st, devs = a.api("POST", "/api/placement/refresh", {})
    return any(
        p.get("ok") and p.get("device") == b.name for p in (devs or {}).get("peers", [])
    )


def pair(laptop: PortDevice, mini: PortDevice) -> None:
    for d in (laptop, mini):
        d.api(
            "PUT",
            "/api/placement/settings",
            {"seat": "yes" if d is laptop else "no", "label": d.name},
        )

    def paired() -> bool:
        ok = []
        for d, other in ((laptop, mini), (mini, laptop)):
            d.api("POST", "/api/devices/refresh", {})
            st, _ = d.api(
                "POST", "/api/devices/%s/connect" % other.name, {"token": other.token}
            )
            ok.append(st == 200)
        return all(ok)

    wait("the two computers to pair", paired, 120, 2)
    wait("each to see the other", lambda: relinked(laptop, mini), 120, 2)
    wait("each to see the other", lambda: relinked(mini, laptop), 120, 2)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-dir", required=True, help="scratch folder for the run")
    ap.add_argument("--keep", action="store_true", help="leave both running")
    ap.add_argument("--json", help="write the transcript here")
    ap.add_argument("--only", default="", help="a comma list of: " + ", ".join(CASES))
    ap.add_argument(
        "--a-repo",
        type=Path,
        help="the MindFlock checkout the laptop runs (default: this one; its "
        ".venv's Python when it has one)",
    )
    ap.add_argument(
        "--b-repo", type=Path, help="the MindFlock checkout the mac-mini runs"
    )
    a = ap.parse_args(argv)
    cases = [c for c in (a.only.split(",") if a.only else CASES) if c]
    unknown = [c for c in cases if c not in CASES]
    if unknown:
        ap.error("unknown case(s): %s" % ", ".join(unknown))
    run_dir = Path(a.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    shared = run_dir / "shared"
    if shared.exists():
        subprocess.run(["rm", "-rf", str(shared)], check=True)
    shared.mkdir()
    bare = seed_repo(shared)
    p1, p2 = free_port(), free_port()
    while p2 == p1:
        p2 = free_port()
    laptop = PortDevice(
        LAPTOP,
        MINI,
        port=p1,
        peer_port=p2,
        bare=bare,
        run_dir=run_dir / "laptop",
        scratch_parent=str(shared),
        repo=a.a_repo,
    )
    mini = PortDevice(
        MINI,
        LAPTOP,
        port=p2,
        peer_port=p1,
        bare=bare,
        run_dir=run_dir / "mini",
        scratch_parent=str(shared),
        repo=a.b_repo,
    )
    r = Run()
    runners = {
        "idle": case_idle,
        "working": case_working,
        "cancel": case_cancel,
        "stopped": case_stopped,
        "stopped-late": case_stopped_late,
        "back-stopped": case_back_stopped,
        "sent-stopped": case_sent_stopped,
        "twice": case_twice,
        "two": case_two,
        "asleep": case_asleep,
        "cut": case_cut,
        "noproject": case_noproject,
        "gone-home": case_gone_home,
        "asking": case_asking,
        "conversation": case_conversation,
        "reopen": case_reopen,
        "noremote": case_noremote,
        "same-name": case_same_name,
    }
    try:
        laptop.start()
        mini.start()
        print(
            "laptop %s (%s) · mac-mini %s (%s)"
            % (laptop.base_url, laptop.version, mini.base_url, mini.version)
        )
        pair(laptop, mini)
        r.step(
            "linked: two computers of one person",
            True,
            versions={LAPTOP: laptop.version, MINI: mini.version},
            # Proof each runs the checkout it was given: ``/move-to`` came
            # after 0.24.2 (404 there).
            move_to_route={
                d.name: d.api("GET", "/api/placement/waiting")[0]
                for d in (laptop, mini)
            },
        )
        for c in cases:
            try:
                runners[c](r, laptop, mini)
            except Exception as e:  # noqa: BLE001 — one case never stops the rest
                r.step("%s: ran to the end" % c, False, error=repr(e)[:600])
                for d in (laptop, mini):
                    if d.proc is None or d.proc.poll() is not None:
                        d.restart()
    finally:
        if a.json:
            Path(a.json).write_text(json.dumps(r.steps, indent=2))
        if not a.keep:
            for d in (laptop, mini):
                d.stop()
            subprocess.run(["rm", "-rf", str(shared)], check=False)
    failed = [s for s in r.steps if not s["ok"]]
    print("\n%d of %d checks passed" % (len(r.steps) - len(failed), len(r.steps)))
    return 1 if failed or not r.steps else 0


if __name__ == "__main__":
    sys.exit(main())
