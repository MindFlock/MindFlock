"""The live round's sandbox: one scratch MindFlock, one project, one "live" page.

Built on the preview sandbox (``scripts/mfpreview``: its own home, tmux
socket and port, every machine-wide tool replaced by a stub that fails). On
top of it:

* the stand-in ``claude`` of :mod:`._agent`, which acts on its prompts;
* the project ``shop-web`` (a ``main`` branch and a bare ``origin``);
* **the live address**: a page served on 127.0.0.1 by this process that
  shows what is on the project's ``main`` branch, read again on every
  request (``index.html`` at ``main``), so merging is deploying;
* the project answered "It runs here", at that address, deploy seen 0
  minutes after the merge;
* :meth:`LiveSandbox.restart`: the server stopped and started again on the
  same home and port, its tmux sessions left running, as a person's
  restart does.

``python -m tests.e2e.liveround._round`` boots one and holds it (by hand).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from mfpreview import sandbox as _sandbox  # noqa: E402
from mfpreview.sandbox import Sandbox, call  # noqa: E402

from tests.e2e.liveround import _agent  # noqa: E402

PROJECT = "shop-web"
WORDS = "Open 7 days a week"


def page(banner: str) -> str:
    return (
        "<!doctype html><html><head><title>Shop</title></head><body>\n"
        '<header id="banner">%s</header>\n<main>Fresh bread.</main>\n'
        "</body></html>\n" % banner
    )


#: What a session's stand-in does: its task, its first try, its fixes in
#: order. The first try and the first fix are wrong on purpose (the live
#: page shows it); the check itself is the stand-in's own look.
def role(
    task_words: str = WORDS,
    second_failure: bool = False,
    check_wait: float = 0,
    # The most a fix is held: long enough for every place to say Being
    # fixed. A test that has seen them say it lets it go at once
    # (LiveSandbox.let_fix_go); one that restarts mid-fix does not.
    fix_wait: float = 40,
) -> Dict[str, Any]:
    first = ("Show the opening days in the banner", "Open 5 days a week")
    wrong = ("Fix the banner's opening days", "Open 7 days")
    right = ("Fix the banner's wording", task_words)
    fixes = [wrong, right] if second_failure else [right]
    return {
        "task": 'Make the shop\'s banner say "%s"' % task_words,
        "files": {"index.html": page(first[1])},
        "commit": first[0],
        "fixes": [{"files": {"index.html": page(b)}, "commit": c} for c, b in fixes],
        "check_wait": check_wait,
        "fix_wait": fix_wait,
    }


class _Live(BaseHTTPRequestHandler):
    repo = ""
    hits: List[float] = []

    def do_GET(self):  # noqa: N802
        out = subprocess.run(
            ["git", "-C", self.repo, "show", "main:index.html"],
            capture_output=True,
            text=True,
        )
        body = (out.stdout if out.returncode == 0 else "not deployed\n").encode()
        type(self).hits.append(time.time())
        self.send_response(200 if out.returncode == 0 else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):  # quiet
        pass


class LiveSandbox(Sandbox):
    def lay_out(self) -> None:
        super().lay_out()
        (self.mf_home / "carry.json").write_text(
            json.dumps(
                {"seed": "new", "seed_at": time.time(), "rules": {}, "cards": {}}
            )
        )
        settings = json.loads(self.settings_path.read_text())
        settings.setdefault("general", {})["max_live_agents"] = 10
        self.settings_path.write_text(json.dumps(settings, indent=2))
        claude = self.bin_dir / "claude"
        claude.write_text(
            _agent.render(
                python=sys.executable,
                roles=str(self.roles_path),
                markers=str(self.marker_dir),
                tmux=str(self.bin_dir / "tmux"),
                gitconfig=str(self.scratch / "gitconfig"),
                scratch=str(self.scratch),
            )
        )
        claude.chmod(0o755)

    # -- the project and its live page ----------------------------------------
    def make_project(self) -> Path:
        repo = self.repos_dir / PROJECT
        repo.mkdir(parents=True, exist_ok=True)
        self.git(repo, "init", "-q", "-b", "main")
        (repo / "index.html").write_text(page("Welcome"))
        (repo / "README.md").write_text("# shop-web\n\nindex.html is the site.\n")
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-qm", "The shop's page")
        bare = self.repos_dir / (PROJECT + ".git")
        self.git(self.repos_dir, "init", "-q", "--bare", str(bare))
        self.git(repo, "remote", "add", "origin", str(bare))
        self.git(repo, "push", "-q", "-u", "origin", "main")
        self.repo = repo
        return repo

    def serve_live(self) -> str:
        handler = type("LiveHandler", (_Live,), {"repo": str(self.repo), "hits": []})
        self.live_handler = handler
        self.live = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.live.serve_forever, daemon=True).start()
        self.live_url = "http://127.0.0.1:%d/" % self.live.server_address[1]
        return self.live_url

    def merge(self, branch: str) -> str:
        """The person merges the branch (no GitHub here): into main, pushed."""
        self.git(self.repo, "merge", "-q", "--no-ff", "-m", "Merge " + branch, branch)
        self.git(self.repo, "push", "-q", "origin", "main")
        return self.git(self.repo, "rev-parse", "HEAD").strip()

    # -- the server -----------------------------------------------------------
    def restart(self, timeout: float = 90.0) -> float:
        """Stop the server and start it again on the same home and port; its
        tmux sessions keep running. Returns the seconds it took."""
        t = time.time()
        proc, self.proc = self.proc, None
        if proc is not None:
            _sandbox._stop_group(proc.pid, proc)
        if self._log is not None:
            self._log.close()
            self._log = None
        with open(self.log_path, "a") as f:
            f.write("\n===== restarted by the live round =====\n")
        self._log = open(self.log_path, "a")  # noqa: SIM115
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "backend.web.run", "local"],
            cwd=str(self.scratch / "cwd"),
            env=self.env,
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=_sandbox._die_with_parent,
        )
        wait_for(lambda: self._hello(), timeout, 0.3, "the server to come back")
        return time.time() - t

    def _hello(self) -> bool:
        try:
            return isinstance(
                _sandbox.http_json(self.base_url + "/api/remote/hello", 2), dict
            )
        except Exception:  # noqa: BLE001
            return False

    def stop(self):
        try:
            live = getattr(self, "live", None)
            if live is not None:
                live.shutdown()
        finally:
            try:
                return super().stop()
            finally:
                import shutil

                shutil.rmtree(self.run_dir, ignore_errors=True)

    # -- HTTP -----------------------------------------------------------------
    def get(self, path: str) -> Any:
        status, body = call(self.base_url, "GET", path)
        assert status < 400, (path, status, body)
        return body

    def post(self, path: str, body: Optional[dict] = None) -> tuple:
        return call(self.base_url, "POST", path, body or {})

    def put(self, path: str, body: Optional[dict] = None) -> tuple:
        return call(self.base_url, "PUT", path, body or {})

    def rows(self) -> List[dict]:
        body = self.get("/api/instances")
        return body if isinstance(body, list) else list(body.get("instances") or [])

    def row(self, title: str) -> Optional[dict]:
        return next((r for r in self.rows() if r.get("title") == title), None)

    def start_session(self, title: str, **role_kw) -> dict:
        self.set_roles({title: role(**role_kw)})
        status, body = self.post(
            "/api/instances",
            {
                "title": title,
                "repo_path": str(self.repo),
                "prompt": role(**role_kw)["task"],
            },
        )
        assert status < 400, (status, body)
        wait_for(
            lambda: (self.row(title) or {}).get("status") not in (None, "", "loading"),
            90,
            0.5,
            "%s to start" % title,
        )
        return self.row(title) or {}

    def prompts(self, title: str) -> List[str]:
        d = self.scratch / "prompts"
        safe = "mindflock_" + title
        if not d.is_dir():
            return []
        return [
            p.read_text() for p in sorted(d.iterdir()) if p.name.startswith(safe + "-")
        ]

    def let_fix_go(self, n: int) -> None:
        """Let the stand-in commit fix ``n`` now, instead of at the end of
        its ``fix_wait``: call it once every place was seen saying the
        session is being fixed."""
        d = self.scratch / "fix-go"
        d.mkdir(exist_ok=True)
        (d / str(n)).write_text("go\n")

    def agent_log(self) -> str:
        try:
            return (self.scratch / "agent.log").read_text()
        except OSError:
            return ""


def wait_for(
    pred: Callable[[], Any], timeout: float, step: float = 0.5, what: str = ""
) -> Any:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = pred()
        except AssertionError as err:
            last = err
        else:
            if last:
                return last
        time.sleep(step)
    raise AssertionError(
        "timed out after %ss waiting for %s (last: %r)" % (timeout, what, last)
    )


def boot(scratch_parent: Optional[str] = None) -> LiveSandbox:
    parent = scratch_parent or os.environ.get("MFLR_SCRATCH") or tempfile.gettempdir()
    if len(parent) > 40 and os.path.isdir("/tmp"):
        # pytest's own temp dir is too deep for a tmux socket's path.
        parent = "/tmp"
    run_dir = Path(tempfile.mkdtemp(prefix="mflr-run-", dir=parent))
    sb = LiveSandbox(scenario="live-round", scratch_parent=parent, run_dir=run_dir)
    sb.start(timeout=90)
    # Prefs a person who has used the app has: no tour, no tips, What's new
    # seen (as the round-8 fleet sets them).
    from mfpreview.shots import seen_floor

    version = str((sb.get("/api/remote/hello") or {}).get("version") or "")
    prefs: Dict[str, Any] = {"welcome_tour": True, "hints": False}
    if version:
        prefs["whats_new_seen"] = seen_floor(version)
    sb.post("/api/prefs", prefs)
    sb.make_project()
    sb.serve_live()
    status, body = sb.put(
        "/api/projects/production",
        {
            "slug": str(sb.repo),
            "kind": "runs",
            "where": sb.live_url,
            "ready": "minutes",
            "minutes": 0,
        },
    )
    assert status < 400, (status, body)
    return sb


if __name__ == "__main__":  # pragma: no cover — by hand only
    sb = boot(os.environ.get("MFLR_SCRATCH"))
    print(
        json.dumps(
            {"url": sb.base_url, "live": sb.live_url, "scratch": str(sb.scratch)}
        )
    )
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        sb.stop()
