"""General sessions (backend.session.general): no repo, no git, a folder of
their own under <config dir>/general — the engine's create / persist /
restart path, the sweep that never deletes a live session's folder, the
provider launch hint, "Move to repo…" (Instance.MoveToRepo) and the web
create / snapshot / route pieces.

tmux is a fake and ``_configure_launch_command`` a recorder (no agent ever
launches); HOME, MINDFLOCK_HOME and the settings file point at tmp.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from backend import providers
from backend.providers import LaunchContext
from backend.session import general
from backend.session import instance as inst_mod
from backend.session.instance import (
    Instance,
    InstanceOptions,
    MoveError,
    _GeneralWorktree,
    new_instance,
    from_instance_data,
)
from backend.session.storage import InstanceData, Status
from backend.web import server
from backend.web.core import move_session
from backend.web.core import worktree_gc_driver as gcd


class FakeTmux:
    def __init__(self):
        self.sanitized_name = "mindflock_g"
        self.launch_command = None
        self.extra_env = {}
        self.alive = True
        self.calls = []

    def close(self):
        self.calls.append("close")
        self.alive = False

    def restore(self):
        self.calls.append("restore")

    def start(self, work_dir):
        self.calls.append(("start", work_dir))
        self.alive = True
        return None

    def does_session_exist(self):
        return self.alive


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("MINDFLOCK_HOME", str(home / ".mindflock"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    for k, v in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }.items():
        monkeypatch.setenv(k, v)
    launches = []

    def _record(self, resume=False):
        launches.append({"resume": resume, "prompt": self.Prompt, "path": self.Path})

    monkeypatch.setattr(Instance, "_configure_launch_command", _record)
    monkeypatch.setattr(inst_mod, "_clipboard_write", lambda text: None, raising=False)
    yield launches


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout


def _repo(path):
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    (path / "a.txt").write_text("a\n")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _general(title="ask-about-disk", program="fakecli"):
    inst = new_instance(
        InstanceOptions(
            title=title,
            path="/should/be/ignored",
            program=program,
            general=True,
            prompt="how much disk space is left?",
        )
    )
    inst._tmux_session = FakeTmux()
    inst.Start(True)
    return inst


# ---------------------------------------------------------------------------
# The engine: create, persist, restart
# ---------------------------------------------------------------------------
def test_a_general_session_runs_in_its_own_folder(_isolated):
    inst = _general()
    root = os.path.realpath(general.GeneralRoot())
    folder = inst.GetWorktreePath()
    assert os.path.dirname(os.path.realpath(folder)) == root
    assert os.path.basename(folder) == "ask-about-disk"
    assert os.path.isdir(folder)
    assert (inst.General, inst.InPlace, inst.Branch, inst.Provisioned) == (
        True,
        True,
        "",
        False,
    )
    assert isinstance(inst._git_worktree, _GeneralWorktree)
    assert _isolated[-1]["path"] == folder
    # No git anywhere.
    assert not os.path.exists(os.path.join(folder, ".git"))


def test_two_general_sessions_never_share_a_folder():
    a = _general("same")
    folder_a = a.GetWorktreePath()
    # A closed namesake's folder is still there: the next one gets its own.
    b = _general("same")
    assert b.GetWorktreePath() != folder_a
    assert os.path.basename(b.GetWorktreePath()) == "same-2"


def test_general_survives_a_restart_and_recreates_a_lost_folder():
    inst = _general()
    data = inst.ToInstanceData()
    raw = data.to_dict()
    assert raw["general"] is True and raw["in_place"] is True
    back = from_instance_data(
        InstanceData.from_dict(json.loads(json.dumps(raw))), attach=False
    )
    assert back.General and back.InPlace
    assert isinstance(back._git_worktree, _GeneralWorktree)
    folder = back.GetWorktreePath()
    os.rmdir(folder)
    back._git_worktree.Setup()  # Resume's Setup: no repo to lose, made again
    assert os.path.isdir(folder)


def test_ordinary_sessions_serialize_without_the_field():
    assert "general" not in InstanceData(title="x").to_dict()
    assert InstanceData.from_dict({"title": "x"}).general is False


def test_kill_never_deletes_the_general_folder():
    inst = _general()
    folder = inst.GetWorktreePath()
    (open(os.path.join(folder, "notes.txt"), "w")).write("mine")
    inst._git_worktree.Cleanup()
    inst._git_worktree.Remove()
    assert os.path.isfile(os.path.join(folder, "notes.txt"))


# ---------------------------------------------------------------------------
# The sweep: never a live session's folder
# ---------------------------------------------------------------------------
def _age(path, days):
    old = time.time() - days * 86400
    for dirpath, dirnames, filenames in os.walk(path):
        for n in filenames + dirnames:
            os.utime(os.path.join(dirpath, n), (old, old))
    os.utime(path, (old, old))


def test_the_sweep_never_removes_a_live_sessions_folder():
    live = _general("live-one")
    gone = _general("gone-one")
    _age(live.GetWorktreePath(), 30)
    _age(gone.GetWorktreePath(), 30)
    removed = general.SweepGeneralFolders([live.Path], grace_seconds=3 * 86400)
    assert removed == [gone.GetWorktreePath()]
    assert os.path.isdir(live.GetWorktreePath())
    assert not os.path.exists(gone.GetWorktreePath())


def test_the_sweep_keeps_a_recently_touched_orphan():
    inst = _general("fresh")
    assert general.SweepGeneralFolders([], grace_seconds=3 * 86400) == []
    assert os.path.isdir(inst.GetWorktreePath())


def test_the_sweep_only_touches_the_general_root(tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    _age(str(outside), 30)
    root = general.GeneralRoot()
    os.makedirs(root, exist_ok=True)
    os.symlink(str(outside), os.path.join(root, "link"))
    general.SweepGeneralFolders([], grace_seconds=0)
    assert outside.is_dir()


def test_the_driver_counts_every_live_and_recently_closed_session(monkeypatch):
    paused = _general("paused")
    paused.Status = Status.Paused
    closed_recently = _general("closed-recently")
    closed_long_ago = _general("closed-long-ago")
    for i in (paused, closed_recently, closed_long_ago):
        _age(i.GetWorktreePath(), 30)

    class _Engine:
        instances = {"paused": paused}

    class _Srv:
        ENGINE = _Engine()

        @staticmethod
        def _load_recently_closed():
            now = time.time()
            return [
                {
                    "title": "closed-recently",
                    "folder": closed_recently.GetWorktreePath(),
                    "closed_at": now - 1 * 86400,
                    "data": {"path": closed_recently.Path},
                },
                {
                    "title": "closed-long-ago",
                    "folder": closed_long_ago.GetWorktreePath(),
                    "closed_at": now - 20 * 86400,
                    "data": {"path": closed_long_ago.Path},
                },
            ]

    monkeypatch.setattr(gcd, "_disk_instances", lambda: [])
    removed = gcd.sweep_general(_Srv(), 3)
    assert removed == [closed_long_ago.GetWorktreePath()]
    assert os.path.isdir(paused.GetWorktreePath())
    assert os.path.isdir(closed_recently.GetWorktreePath())


def test_the_driver_counts_state_json_sessions_of_other_servers(monkeypatch):
    other = _general("other-server")
    _age(other.GetWorktreePath(), 30)
    monkeypatch.setattr(
        gcd, "_disk_instances", lambda: [other.ToInstanceData().to_dict()]
    )
    assert gcd.sweep_general(None, 3) == []
    assert os.path.isdir(other.GetWorktreePath())


# ---------------------------------------------------------------------------
# Providers: the no-git hint
# ---------------------------------------------------------------------------
def test_launch_context_says_no_git_for_general_only(tmp_path):
    g = _general()
    assert inst_mod._launch_git_repo(g, g.GetWorktreePath()) is False
    repo = _repo(tmp_path / "r")
    plain = Instance()
    plain.InPlace = True
    assert inst_mod._launch_git_repo(plain, str(repo)) is True
    loose = tmp_path / "loose"
    loose.mkdir()
    assert inst_mod._launch_git_repo(plain, str(loose)) is False
    wt = Instance()
    assert inst_mod._launch_git_repo(wt, str(loose)) is True  # a worktree


def test_aider_starts_with_no_git_outside_a_repo_only():
    aider = providers.resolve("aider")
    no_git = aider.build_launch_command(
        LaunchContext(program="aider", workdir="", git_repo=False)
    )
    repo = aider.build_launch_command(LaunchContext(program="aider", workdir=""))
    assert "--no-git" in no_git
    assert "--no-git" not in repo


def test_only_claude_and_codex_carry_a_conversation():
    assert providers.resolve("claude").carries_conversation() is True
    assert providers.resolve("codex").carries_conversation() is True
    assert providers.resolve("aider").carries_conversation() is False
    assert providers.resolve("goose").carries_conversation() is False


# ---------------------------------------------------------------------------
# Move to repo
# ---------------------------------------------------------------------------
def test_move_to_repo_resumes_a_cli_that_carries_its_conversation(
    tmp_path, monkeypatch, _isolated
):
    repo = _repo(tmp_path / "proj")
    inst = _general(program="claude")
    old = inst.GetWorktreePath()
    carried = []
    monkeypatch.setattr(
        providers.resolve("claude").__class__,
        "carry_workdir",
        lambda self, a, b: carried.append((a, b)),
    )
    assert inst.MoveToRepo(str(repo)) is True
    new = inst.GetWorktreePath()
    assert carried == [(old, new)]
    assert (inst.General, inst.InPlace) == (False, False)
    assert inst.Branch and inst.Branch in _git(repo, "branch", "--list")
    assert os.path.realpath(new) in {
        os.path.realpath(line[len("worktree ") :])
        for line in _git(repo, "worktree", "list", "--porcelain").splitlines()
        if line.startswith("worktree ")
    }
    assert _isolated[-1] == {"resume": True, "prompt": "", "path": inst.Path}
    assert inst.Status == Status.Running
    # The General folder is left for the sweep (and its grace period).
    assert os.path.isdir(old)


def test_move_to_repo_starts_fresh_on_a_summary_otherwise(tmp_path, _isolated):
    repo = _repo(tmp_path / "proj")
    inst = _general(program="fakecli")
    assert inst.MoveToRepo(str(repo), handoff="SUMMARY OF EARLIER CHAT") is False
    assert _isolated[-1]["resume"] is False
    assert _isolated[-1]["prompt"] == "SUMMARY OF EARLIER CHAT"
    assert inst.Prompt == ""  # not re-sent on a later relaunch


def test_move_to_repo_refusals(tmp_path):
    inst = _general()
    plain = tmp_path / "plain"
    plain.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, "init", "-q")
    for bad, code in (
        ("", "bad_dest"),
        ("rel/path", "bad_dest"),
        (str(plain), "bad_dest"),
        (str(empty), "bad_dest"),
    ):
        with pytest.raises(MoveError) as err:
            inst.MoveToRepo(bad)
        assert err.value.code == code
    assert inst.General and inst.Status != Status.Paused  # untouched


def test_a_worktree_with_work_of_its_own_does_not_move(tmp_path):
    a = _repo(tmp_path / "a")
    b = _repo(tmp_path / "b")
    inst = new_instance(
        InstanceOptions(title="wrong-repo", path=str(a), program="fakecli")
    )
    inst._tmux_session = FakeTmux()
    inst.Start(True)
    (open(os.path.join(inst.GetWorktreePath(), "new.txt"), "w")).write("x")
    with pytest.raises(MoveError) as err:
        inst.MoveToRepo(str(b))
    assert err.value.code == "bad_source"
    os.remove(os.path.join(inst.GetWorktreePath(), "new.txt"))
    old = inst.GetWorktreePath()
    inst.MoveToRepo(str(b))
    assert not os.path.exists(old)  # an empty worktree goes with its branch
    assert "wrong-repo" not in _git(a, "branch", "--list")


# ---------------------------------------------------------------------------
# The web side
# ---------------------------------------------------------------------------
@pytest.fixture()
def client():
    return TestClient(server.app)


def _why_no_start(title: str) -> str:
    """What the server knew about a start that never reached Start."""
    import threading

    tasks = [
        "%s%s" % (t.get_coro().__qualname__, " done" if t.done() else "")
        for t in list(server._BG_TASKS)
    ]
    return (
        "Start was not called in 10 s: create failure %r, still registered %s, "
        "background tasks %s, threads %d"
        % (
            server._CREATE_FAILURES.get(title),
            title in server.ENGINE.instances,
            tasks,
            threading.active_count(),
        )
    )


def test_create_general_payload(monkeypatch, client):
    seen = {}

    def _start(self, first):
        # One update, not three: the test polls `seen` from another thread.
        seen.update(path=self.Path, general=self.General, in_place=self.InPlace)

    monkeypatch.setattr(Instance, "Start", _start)
    r = client.post(
        "/api/instances",
        json={"general": True, "prompt": "what is using my disk", "program": "fakecli"},
    )
    try:
        assert r.status_code == 202, r.text
        body = r.json()
        assert body["general"] is True and body["git_repo"] is False
        assert body["title"].startswith("what-using-my-disk") or body["title"]
        for _ in range(200):
            if seen:
                break
            time.sleep(0.05)
        # Once, on a loaded CI runner, Start was not called within 10 s (and
        # it does not come back under load here): if it happens again, say
        # what the server knew, not only KeyError.
        assert seen, _why_no_start(body["title"])
        assert seen["general"] is True and seen["in_place"] is True
    finally:
        server.ENGINE.instances.pop(r.json().get("title", ""), None)


@pytest.mark.parametrize("bad", ["provisioned", "base_ref", "fence"])
def test_create_general_refuses_what_needs_a_repo(client, bad):
    r = client.post("/api/instances", json={"general": True, "prompt": "x", bad: "y"})
    assert r.status_code == 400
    assert "needs a repository" in r.json()["error"]


def test_guess_place_fills_in_the_place(monkeypatch):
    from backend.web.core import repo_guess, session_create

    monkeypatch.setattr(
        repo_guess,
        "guess_now",
        lambda p: {
            "kind": "general",
            "path": "",
            "name": "General",
            "why": "a general question",
            "confident": True,
        },
    )
    payload = {"guess_place": True, "prompt": "what is the weather"}
    import asyncio

    asyncio.run(session_create.resolve_place(payload))
    assert payload["general"] is True and "guess_place" not in payload
    assert payload["place_guess"]["why"] == "a general question"
    monkeypatch.setattr(
        repo_guess,
        "guess_now",
        lambda p: {
            "kind": "repo",
            "path": "/r/app",
            "name": "app",
            "why": "like “x”",
            "confident": True,
        },
    )
    payload = {"guess_place": True, "prompt": "fix the dialog"}
    asyncio.run(session_create.resolve_place(payload))
    assert payload["repo_path"] == "/r/app" and "general" not in payload
    # A named folder is never overridden.
    payload = {"guess_place": True, "repo_path": "/mine", "prompt": "x"}
    asyncio.run(session_create.resolve_place(payload))
    assert payload["repo_path"] == "/mine" and "place_guess" not in payload


def test_repo_guess_route(monkeypatch, client):
    from backend.web.core import repo_guess

    monkeypatch.setattr(
        repo_guess,
        "guess_now",
        lambda p: {
            "kind": "general",
            "path": "",
            "name": "General",
            "why": p,
            "confident": False,
            "alternatives": [],
        },
    )
    r = client.post("/api/repo-guess", json={"prompt": "hello"})
    assert r.status_code == 200 and r.json()["why"] == "hello"


def test_move_to_repo_route_codes(tmp_path, monkeypatch, client):
    inst = _general("route-move")
    monkeypatch.setitem(server.ENGINE.instances, "route-move", inst)
    r = client.post("/api/instances/nope/move-to-repo", json={"repo_path": "/x"})
    assert r.status_code == 404
    r = client.post("/api/instances/route-move/move-to-repo", json={"repo_path": "rel"})
    assert (r.status_code, r.json()["code"]) == (400, "bad_dest")
    repo = _repo(tmp_path / "proj")
    started = []
    monkeypatch.setattr(
        move_session, "start_to_repo", lambda e, plan, f: started.append(plan) or True
    )
    monkeypatch.setattr(server, "_agent_activity", lambda inst, title: "idle")
    r = client.post(
        "/api/instances/route-move/move-to-repo", json={"repo_path": str(repo)}
    )
    assert r.status_code == 202, r.text
    assert started[0]["to"] == os.path.realpath(str(repo))


def test_recent_folders_never_offer_a_general_folder(monkeypatch):
    inst = _general("recent-check")
    monkeypatch.setitem(server.ENGINE.instances, "recent-check", inst)
    assert inst.Path not in server._recent_repo_paths()
