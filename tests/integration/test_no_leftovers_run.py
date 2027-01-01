"""The run half of the lock on garbage (core.made_by_us).

A scratch MindFlock (scripts/mfpreview: its own home, temp dir and tmux
server, a stub agent) runs a session's whole life: create, message, close,
reopen, close again, delete — plus a command started in the session that
detached from its pane. Then the disk is compared with before:

* every new file or folder under the config home, ``~/.mindflock-assistant``
  and the temp dir is named by a row of ``made_by_us.THINGS``;
* no store whose row says "the session's removal drops its entry" still
  names the deleted session;
* the session's tmux session is gone; the detached command outlives the
  close (judge 6: a job detached on purpose is the person's), is listed
  under Left over's "left running", and ends on its End it press;
* the session's worktree is gone.

``MFNL_REPORT=<file>`` writes the numbers (disk before/after, what is left
and why) as JSON. Takes about a minute.
"""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List

import pytest
from tests import short_tmp

pytestmark = [
    pytest.mark.timeout(600),
    pytest.mark.skipif(sys.platform == "win32", reason="tmux"),
    pytest.mark.skipif(os.environ.get("MINDFLOCK_SKIP_E2E") == "1", reason="e2e off"),
    pytest.mark.skipif(not shutil.which("tmux"), reason="no tmux"),
    pytest.mark.skipif(not shutil.which("git"), reason="no git"),
]

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from backend.web.core import made_by_us as mbu  # noqa: E402
from mfpreview import sandbox  # noqa: E402
from mfpreview.sandbox import call  # noqa: E402

TITLE = "nl-work"


def _du(p: Path) -> int:
    total = 0
    for dp, dn, fn in os.walk(p):
        for f in fn:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total


def _top(p: Path) -> Dict[str, int]:
    out = {}
    try:
        names = os.listdir(p)
    except OSError:
        return out
    for n in names:
        q = p / n
        out[n] = _du(q) if q.is_dir() and not q.is_symlink() else q.lstat().st_size
    return out


def _wait(pred, timeout=60.0, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        got = pred()
        if got:
            return got
        time.sleep(step)
    return None


def _rows(sb) -> List[dict]:
    _, body = call(sb.base_url, "GET", "/api/instances")
    if isinstance(body, list):
        return body
    return list(body.get("instances") or []) if isinstance(body, dict) else []


def _row(sb, title):
    return next((r for r in _rows(sb) if r.get("title") == title), None)


def _tmux(sb, *args):
    return subprocess.run(
        [sb.real_tmux, "-S", str(sb.tmux_socket), *args],
        env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin"},
        capture_output=True,
        text=True,
    )


DETACH = r"""
import os, sys, time
if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(600)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    st = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    )
    return bool(st.stdout.strip()) and not st.stdout.strip().startswith("Z")


def _closed_entry(sb, title):
    _, body = call(sb.base_url, "GET", "/api/recently-closed")
    items = (
        body
        if isinstance(body, list)
        else (body or {}).get("items") or (body or {}).get("entries") or []
    )
    for e in items:
        if isinstance(e, dict) and e.get("title") == title:
            return e
    return None


def test_a_sessions_whole_life_leaves_nothing_unnamed():
    base = Path(short_tmp.mkdtemp("mfnl-"))
    report: dict = {}
    sb = sandbox.Sandbox(
        scenario="empty", scratch_parent=str(base / "s"), run_dir=base / "run"
    )
    (base / "s").mkdir()
    stray = None
    try:
        sb.start()
        home = sb.mf_home
        assistant = sb.home / ".mindflock-assistant"
        tmp = sb.scratch / "tmp"
        repo = sb.repos_dir / "acme-api"
        repo.mkdir(parents=True)
        sb.git(repo, "init", "-q", "-b", "main")
        (repo / "README.md").write_text("acme\n")
        sb.git(repo, "add", "-A")
        sb.git(repo, "commit", "-qm", "base")
        time.sleep(2)
        before = {"home": _top(home), "assistant": _top(assistant), "tmp": _top(tmp)}
        report["before_bytes"] = {k: sum(v.values()) for k, v in before.items()}

        # Create.
        st, resp = call(
            sb.base_url,
            "POST",
            "/api/instances",
            {"title": TITLE, "repo_path": str(repo), "prompt": "make a change"},
        )
        assert st < 400, resp
        assert _wait(
            lambda: (_row(sb, TITLE) or {}).get("status") not in (None, "", "loading"),
            90,
        )
        # Message it.
        st, resp = call(
            sb.base_url, "POST", "/api/instances/%s/send" % TITLE, {"text": "hello"}
        )
        assert st < 500, resp
        time.sleep(2)
        row = _row(sb, TITLE) or {}
        # The session's own worktree (core.snapshot "folder"), never the repo.
        folder = row.get("folder") or ""
        assert folder and os.path.realpath(folder) != os.path.realpath(repo), row
        # A command started inside the session, in its folder (as an agent's
        # dev server is), that detached from its pane. One working outside
        # the session's folder is left and listed, never ended.
        agent_tmux = "mindflock_" + TITLE
        out = _tmux(
            sb,
            "split-window",
            "-d",
            "-c",
            folder,
            "-t",
            "=" + agent_tmux + ":",
            "-P",
            "-F",
            "#{pane_id}",
            "sh",
        )
        assert out.returncode == 0, out.stderr
        pane = out.stdout.strip()
        script = base / "detach.py"
        script.write_text(DETACH)
        pidfile = base / "stray.pid"
        _tmux(
            sb,
            "send-keys",
            "-t",
            pane,
            "%s %s %s" % (sys.executable, script, pidfile),
            "Enter",
        )
        assert _wait(lambda: pidfile.exists() and pidfile.read_text().strip(), 20)
        stray = int(pidfile.read_text())
        assert _alive(stray)

        # Close. The detached command left the pane's tree on purpose, so it
        # outlives the close (judge 6: ending it was a fault) and is listed,
        # with End it, under Left over; the person's press ends it.
        st, resp = call(sb.base_url, "POST", "/api/instances/%s/close" % TITLE)
        assert st < 400, resp

        def listed():
            st, data = call(sb.base_url, "GET", "/api/leftovers")
            rows = (data or {}).get("left_running") or [] if st < 400 else []
            return next((r for r in rows if int(r.get("pid") or 0) == stray), None)

        row = _wait(listed, 30)
        assert row, "the detached command is not listed as left running"
        assert _alive(stray), "the close ended a job detached on purpose"
        st, resp = call(
            sb.base_url,
            "POST",
            "/api/left-running/%d/end" % stray,
            {"start": row["start"]},
        )
        assert st < 400, resp
        assert _wait(lambda: not _alive(stray), 30), "End it left it running"
        report["stray_listed_then_ended"] = True
        # Reopen, then delete.
        entry = _wait(lambda: _closed_entry(sb, TITLE), 30)
        assert entry, "no Recently closed entry"
        st, resp = call(
            sb.base_url, "POST", "/api/recently-closed/%s/reopen" % entry["id"]
        )
        assert st < 400, resp
        assert _wait(lambda: _row(sb, TITLE), 60)
        time.sleep(2)
        st, resp = call(sb.base_url, "DELETE", "/api/instances/%s" % TITLE)
        assert st < 400, resp
        assert _wait(lambda: _row(sb, TITLE) is None, 60)
        assert _wait(
            lambda: _tmux(sb, "has-session", "-t", "=" + agent_tmux).returncode != 0, 30
        )
        if folder:
            assert _wait(lambda: not os.path.exists(folder), 60), (
                "worktree left: " + folder
            )
        time.sleep(3)

        after = {"home": _top(home), "assistant": _top(assistant), "tmp": _top(tmp)}
        report["after_bytes"] = {k: sum(v.values()) for k, v in after.items()}
        roots = {"home": mbu.HOME, "assistant": mbu.ASSISTANT, "tmp": mbu.TMP}
        unnamed, new = [], {}
        for key, root in roots.items():
            for name, size in sorted(after[key].items()):
                if name in before[key]:
                    continue
                t = mbu.match(root, name)
                new["%s/%s" % (key, name)] = {
                    "bytes": size,
                    "end": t.end if t else "",
                }
                if t is None:
                    unnamed.append("%s/%s" % (key, name))
        report["new"] = new
        # Stores that still name the deleted session.
        naming = []
        snippets = {}
        for dp, dn, fn in os.walk(home):
            dn[:] = [d for d in dn if d not in ("worktrees", "workspaces", "backups")]
            for f in fn:
                p = Path(dp) / f
                try:
                    if p.stat().st_size > 5_000_000:
                        continue
                    raw = p.read_bytes()
                    at = raw.find(TITLE.encode())
                    if at >= 0:
                        naming.append(str(p.relative_to(home)))
                        snippets[str(p.relative_to(home))] = raw[
                            max(0, at - 120) : at + 80
                        ].decode("utf-8", "replace")
                except OSError:
                    continue
        report["still_naming_the_session"] = sorted(naming)
        report["what_they_say"] = snippets
        broken = []
        for rel in naming:
            t = mbu.match(mbu.HOME, rel.split(os.sep)[0])
            if t is None or t.end == mbu._SESSION_GONE:
                broken.append(rel)
        assert not unnamed, "made but not in made_by_us.THINGS: %s" % unnamed
        assert not broken, (
            "these stores say the session's removal drops it: %s" % broken
        )
    finally:
        if stray and _alive(stray):
            os.kill(stray, 9)
        stop = sb.stop()
        report["stop"] = {k: str(v) for k, v in stop.items()}
        out = os.environ.get("MFNL_REPORT")
        if out:
            Path(out).write_text(json.dumps(report, indent=2, sort_keys=True))
        shutil.rmtree(base, ignore_errors=True)
    assert stop.get("scratch") == "removed"
