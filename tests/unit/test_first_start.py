"""The first start (backend.web.core.first_start, routes/first_start.py): what
Home's one line on a new install says, worst first — the agent (ready / sign
in / missing with its one command), the project (found, kept for Home's
router, with or without commits), nothing for a veteran — and the three
changes it can ask for: keep a folder, make a scratch project, save a
no-commits folder as its first commit."""

from __future__ import annotations

import os
import subprocess

import pytest
from starlette.testclient import TestClient

from backend.config import settings as S
from backend.web import server
from backend.web.core import first_start as fs
from backend.web.core import work_place


def _git(path, *args):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.com",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.com",
    )
    subprocess.run(
        ["git", "-C", str(path), *args], check=True, capture_output=True, env=env
    )


def _repo(path, commit=True):
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    (path / "app.py").write_text("print('hi')\n")
    if commit:
        _git(path, "add", "-A")
        _git(path, "commit", "-qm", "one")
    return path


@pytest.fixture()
def new_install(monkeypatch, tmp_path):
    """A computer that never started anything, its home in tmp_path."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    # The server's own folder counts as a find (``mindflock serve`` in a
    # repo): here it is the home folder, as the desktop app starts it.
    monkeypatch.chdir(home)
    monkeypatch.setattr(server, "_is_onboarded", lambda: False)
    monkeypatch.setattr(
        fs,
        "agent",
        lambda: fs.agent_fact({"name": "claude", "installed": True, "logged_in": True}),
    )
    return home


# --------------------------------------------------------------------------- #
# the agent
# --------------------------------------------------------------------------- #
class TestAgent:
    def test_the_default_when_it_is_installed(self):
        rows = [
            {"name": "claude", "installed": True, "logged_in": False},
            {"name": "codex", "installed": True, "logged_in": True},
        ]
        assert fs.pick_agent(rows, "claude")["name"] == "claude"

    def test_else_a_signed_in_one_then_any_installed_then_the_default(self):
        rows = [
            {"name": "claude", "installed": False},
            {"name": "aider", "installed": True, "logged_in": None},
            {"name": "codex", "installed": True, "logged_in": True},
        ]
        assert fs.pick_agent(rows, "claude")["name"] == "codex"
        rows[2]["logged_in"] = False
        assert fs.pick_agent(rows, "claude")["name"] == "aider"
        none = [
            {"name": "claude", "installed": False},
            {"name": "codex", "installed": False},
        ]
        assert fs.pick_agent(none, "claude")["name"] == "claude"
        assert fs.pick_agent([], "claude") is None

    def test_states_and_the_one_command_only_when_missing(self, monkeypatch):
        monkeypatch.setattr(fs, "install_command", lambda name: "install " + name)
        assert (
            fs.agent_fact({"name": "claude", "installed": True, "logged_in": True})[
                "state"
            ]
            == "ready"
        )
        # A CLI that keeps no sign-in we can see is ready, never nagged.
        assert (
            fs.agent_fact({"name": "aider", "installed": True, "logged_in": None})[
                "state"
            ]
            == "ready"
        )
        sign = fs.agent_fact({"name": "claude", "installed": True, "logged_in": False})
        assert sign["state"] == "sign_in" and sign["install"] == ""
        miss = fs.agent_fact({"name": "claude", "installed": False})
        assert miss == {
            "name": "claude",
            "label": "Claude Code",
            "state": "missing",
            "install": "install claude",
        }

    def test_claude_codes_own_installer(self):
        # One line, one command: the provider's own installer.
        assert "claude" in fs.install_command("claude")
        assert fs.install_command("no-such-agent") == ""


# --------------------------------------------------------------------------- #
# the project
# --------------------------------------------------------------------------- #
class TestProject:
    def test_a_veteran_gets_nothing_probed(self, monkeypatch):
        monkeypatch.setattr(server, "_is_onboarded", lambda: True)
        monkeypatch.setattr(fs, "agent", lambda: pytest.fail("probed a veteran"))
        assert fs.facts() == {"due": False}

    def test_the_repo_changed_most_recently_is_found_not_yet_kept(self, new_install):
        old = _repo(new_install / "code" / "old-app")
        new = _repo(new_install / "code" / "demo-app")
        os.utime(old, (1_000_000, 1_000_000))
        f = fs.facts()
        assert f["due"] is True
        assert f["project"]["name"] == "demo-app"
        assert f["project"]["path"] == os.path.realpath(new)
        assert f["project"]["kept"] is False and f["project"]["commits"] is True

    def test_no_repo_on_this_computer(self, new_install):
        (new_install / "notes").mkdir()
        assert fs.facts()["project"] is None

    def test_keep_makes_homes_router_start_the_first_session_there(self, new_install):
        repo = _repo(new_install / "code" / "demo-app")
        # Before: a new install knows no project, so Home's first sentence
        # would run in the general folder.
        assert work_place.likely_place([]) is None
        f = fs.keep(str(repo))
        assert f["project"]["kept"] is True
        assert S.load_settings().general.last_repo_path == os.path.realpath(repo)
        likely = work_place.likely_place([])
        assert likely and likely["path"] == os.path.realpath(repo)

    def test_a_plain_folder_becomes_a_project_nothing_committed(self, new_install):
        """The walk: a new person picks the folder their code is in, never
        a git project, and was told to pick another. It is made one (no
        commit), so the line's next step asks to save its files first."""
        plain = new_install / "code" / "recipe-box"
        plain.mkdir(parents=True)
        (plain / "recipes.py").write_text("x = 1\n")
        (plain / "README.md").write_text("# box\n")
        f = fs.keep(str(plain))
        assert f["made_git"] is True
        assert (plain / ".git").is_dir()
        p = f["project"]
        assert p["path"] == os.path.realpath(plain) and p["kept"] is True
        assert p["commits"] is False and p["files"] == 2  # the offer, not a commit
        assert S.load_settings().general.last_repo_path == os.path.realpath(plain)
        assert "made_git" not in fs.keep(str(plain))  # a git project already

    def test_keep_refuses_the_home_folder_and_what_holds_it(self, new_install):
        with pytest.raises(fs.FirstStartError, match="whole home folder"):
            fs.keep(str(new_install))
        with pytest.raises(fs.FirstStartError, match="holds your whole home"):
            fs.keep(str(new_install.parent))
        with pytest.raises(fs.FirstStartError, match="holds your whole home"):
            fs.keep("/")
        assert not (new_install / ".git").exists()
        assert not (new_install.parent / ".git").exists()
        with pytest.raises(fs.FirstStartError, match="isn't there"):
            fs.keep(str(new_install / "gone"))

    def test_keep_refuses_a_folder_that_holds_projects(self, new_install):
        """The walk: Choose another opens on the project's parent (~/code)
        with "Use this folder" one Enter away; making ~/code one git
        project would swallow every project in it."""
        _repo(new_install / "code" / "demo-app")
        (new_install / "code" / "notes.txt").write_text("x")
        with pytest.raises(
            fs.FirstStartError, match=r"holds other projects \(demo-app\)"
        ):
            fs.keep(str(new_install / "code"))
        assert not (new_install / "code" / ".git").exists()

    def test_a_repo_with_no_commits_says_how_many_files_it_holds(self, new_install):
        repo = _repo(new_install / "code" / "demo-app", commit=False)
        (repo / "b.txt").write_text("b")
        (repo / ".gitignore").write_text("secret.env\n")
        (repo / "secret.env").write_text("x")
        p = fs.facts()["project"]
        # app.py, b.txt and .gitignore: never the ignored file.
        assert p["commits"] is False and p["files"] == 3

    def test_first_commit_saves_the_files_never_an_ignored_one(self, new_install):
        repo = _repo(new_install / "code" / "demo-app", commit=False)
        (repo / ".gitignore").write_text("secret.env\n")
        (repo / "secret.env").write_text("x")
        f = fs.first_commit(str(repo))
        assert f["project"]["commits"] is True and f["project"]["kept"] is True
        files = subprocess.run(
            ["git", "-C", str(repo), "ls-files"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        assert sorted(files) == [".gitignore", "app.py"]

    def test_scratch_is_a_new_git_project_with_a_first_commit(self, new_install):
        (new_install / "my-project").mkdir()
        f = fs.scratch()
        made = f["made"]
        assert made == str(new_install / "my-project-2")
        assert f["project"]["path"] == os.path.realpath(made)
        assert f["project"]["commits"] is True and f["project"]["kept"] is True
        assert (new_install / "my-project-2" / "README.md").exists()


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
class TestRoutes:
    def test_get_and_the_three_posts(self, new_install):
        client = TestClient(server.app)
        repo = _repo(new_install / "code" / "demo-app", commit=False)
        got = client.get("/api/first-start").json()
        assert got["due"] is True and got["agent"]["state"] == "ready"
        assert got["project"]["commits"] is False
        r = client.post("/api/first-start/commit", json={"path": str(repo)})
        assert r.status_code == 200 and r.json()["project"]["commits"] is True
        r = client.post("/api/first-start/project", json={"path": str(new_install)})
        assert r.status_code == 400 and "whole home folder" in r.json()["error"]
        r = client.post("/api/first-start/scratch")
        assert r.status_code == 200 and r.json()["project"]["name"] == "my-project"

    def test_a_veteran_sees_no_first_start(self, monkeypatch):
        monkeypatch.setattr(server, "_is_onboarded", lambda: True)
        assert TestClient(server.app).get("/api/first-start").json() == {"due": False}


def test_where_a_project_is_said_from_the_home_folder():
    # The start line says where the project is (the desktop walk: "Start a
    # new project" made one without saying where).
    assert fs.shown("/home/ann/my-project", home="/home/ann") == "~/my-project"
    assert fs.shown("/home/ann", home="/home/ann/") == "~"
    # Not under the home folder, only a name that starts the same.
    assert fs.shown("/home/ann2/x", home="/home/ann") == "/home/ann2/x"
    assert fs.shown("/srv/repo", home="/home/ann") == "/srv/repo"
