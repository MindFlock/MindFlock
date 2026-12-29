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

Exit 0 when every check passed. ``--json`` writes the transcript.
"""

from __future__ import annotations

import argparse
import json
import os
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
    Device,
    Run,
    seed_repo,
    settled,
    wait,
)

CASES = ("idle", "working", "cancel", "stopped", "stopped-late", "back-stopped")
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


class PortDevice(Device):
    """A :class:`placement_pair.Device` on 127.0.0.1 and its own port; the
    other computer is reached at ``MindFlockPreviewURL``."""

    def __init__(self, name: str, peer: str, *, port: int, peer_port: int, **kw):
        super().__init__(name, peer, listen="127.0.0.1", **kw)
        self.own_port, self.peer_port = port, peer_port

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
        # Its own port: run.py's double-launch guard sees nothing there.
        Sandbox._boot(self, timeout)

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
    st, body = src.api(
        "POST",
        "/api/instances/%s/move-to" % urllib.parse.quote(title, safe=""),
        {"device": dst},
    )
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
        st == 202 and m.get("state") == "done" and not bad and laptop.row(t) is None,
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
    bad = differs(before, back) if home else ["not back"]
    r.step(
        "idle: Bring back brings it home the same",
        st == 200 and not bad and mini.row(t) is None,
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
    still = laptop.row(t) is not None and mini.row(t) is None
    r.step(
        "working: the move waits for its pause, the session stays here meanwhile",
        st == 202 and still and t in ((waits or {}).get("waits") or {}),
        request=[st, body],
        row_move=waiting,
        waits=list(((waits or {}).get("waits") or {}).keys()),
    )
    laptop.set_roles({t: {"screen": "idle", "lines": ["Done for now."]}})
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
    r.step(
        "cancel: a waiting move cancelled stays here, untouched, and never goes",
        st == 202
        and cst == 200
        and laptop.row(t) is not None
        and mini.row(t) is None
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
    home = wait("it back home", lambda: arrived(laptop, t), 180) if st == 200 else None
    back = fingerprint(laptop, t) if home else {}
    bad = differs(before, back) if home else ["not back"]
    r.step(
        "back-stopped: once the laptop is back, Bring back works, the same",
        st == 200 and not bad and mini.row(t) is None,
        answers=answers,
        move=brief((body or {}).get("move")),
        differs=bad,
    )


# --------------------------------------------------------------------------- #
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
    )
    mini = PortDevice(
        MINI,
        LAPTOP,
        port=p2,
        peer_port=p1,
        bare=bare,
        run_dir=run_dir / "mini",
        scratch_parent=str(shared),
    )
    r = Run()
    runners = {
        "idle": case_idle,
        "working": case_working,
        "cancel": case_cancel,
        "stopped": case_stopped,
        "stopped-late": case_stopped_late,
        "back-stopped": case_back_stopped,
    }
    try:
        laptop.start()
        mini.start()
        print("laptop %s · mac-mini %s" % (laptop.base_url, mini.base_url))
        pair(laptop, mini)
        r.step("linked: two computers of one person", True)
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
