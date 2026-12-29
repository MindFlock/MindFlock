"""Capability gating: only the coding agent is required; everything else hides.

Locks the contract that /api/config exposes a `caps` block (git / tailscale /
ticketing / github), that the git-only endpoints refuse cleanly (409, `error`
field) when git isn't installed instead of 500ing mid-subprocess, and that the
static frontend carries the data-caps hooks + "connect X" gate messages the body
classes (no-git / no-tailscale / no-ticketing) switch on.

`github` is the odd one out: it does not hide anything. False only means Make
PR / Merge hand the user a prefilled GitHub page instead of doing it themselves,
so it is deliberately NOT wired to a body class or a data-caps gate.
"""

from __future__ import annotations

import types

from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import git_ops

client = TestClient(server.app)


# --------------------------------------------------------------------------- #
# /api/config `caps`
# --------------------------------------------------------------------------- #
def test_config_exposes_caps_booleans():
    caps = client.get("/api/config").json()["caps"]
    assert set(caps) == {
        "git",
        "tailscale",
        "ticketing",
        "github",
        "agent_mcp",
        "team_runs",
        "orchestration",
    }
    # agent_mcp, team_runs and orchestration are the structured caps (see
    # test_mcp_attach.py); the integration caps stay plain booleans.
    structured = {"agent_mcp", "team_runs", "orchestration"}
    assert all(isinstance(v, bool) for k, v in caps.items() if k not in structured)
    assert set(caps["agent_mcp"]) == {"enabled", "providers"}


def test_config_orchestration_caps_say_value_default_and_source(monkeypatch):
    # Settings → Agent orchestration shows the caps as they apply right now,
    # and says when an env var overrides the setting.
    from backend.config import settings as S

    for env in (
        "MINDFLOCK_MAX_CHILDREN",
        "MINDFLOCK_MAX_SPAWN_DEPTH",
        "MINDFLOCK_MAX_SPAWNED",
    ):
        monkeypatch.delenv(env, raising=False)
    S.update_settings(general={"agent_max_children": 12})
    monkeypatch.setenv("MINDFLOCK_MAX_SPAWNED", "30")
    orch = client.get("/api/config").json()["caps"]["orchestration"]
    assert orch["max_children"] == {
        "value": 12,
        "default": 8,
        "source": "settings",
        "env": "MINDFLOCK_MAX_CHILDREN",
    }
    assert orch["max_spawn_depth"]["value"] == 3
    assert orch["max_spawn_depth"]["source"] == "default"
    assert orch["max_spawned"]["value"] == 30
    assert orch["max_spawned"]["source"] == "env"
    # A split's piece cap follows the sub-session cap.
    assert client.get("/api/config").json()["caps"]["team_runs"]["max_pieces"] == 12


def test_config_team_runs_caps_match_what_create_accepts(monkeypatch):
    # The UI offers One-for-all and the split box off `caps.team_runs`; the
    # create route refuses them off the same table, so the switch the UI reads
    # and the refusal can never disagree. Phase 3 turned both on.
    from backend.web.core import team_runs

    caps = client.get("/api/config").json()["caps"]["team_runs"]
    assert team_runs.CAPABILITIES == {"split": True, "together": True}
    # ``max_pieces`` rides along: the cap a split's "up to N" may not exceed.
    assert caps == dict(team_runs.CAPABILITIES, max_pieces=8)
    # Taken now: what refuses them is the request's own shape, not the table.
    r = client.post(
        "/api/runs",
        json={
            "items": [{"kind": "task", "text": "x"}],
            "policy": {"grouping": "together"},
        },
    )
    assert r.status_code == 400 and "single repository" in r.json()["error"]
    r = client.post(
        "/api/runs",
        json={
            "items": [{"kind": "task", "text": "x"}, {"kind": "task", "text": "y"}],
            "split": True,
        },
    )
    assert r.status_code == 400 and "exactly one line" in r.json()["error"]
    # And with the table off again, the create route says so.
    monkeypatch.setitem(team_runs.CAPABILITIES, "together", False)
    monkeypatch.setitem(team_runs.CAPABILITIES, "split", False)
    assert client.get("/api/config").json()["caps"]["team_runs"] == {
        "split": False,
        "together": False,
        "max_pieces": 8,
    }
    r = client.post(
        "/api/runs",
        json={
            "items": [{"kind": "task", "text": "x"}],
            "policy": {"grouping": "together"},
        },
    )
    assert r.status_code == 400 and "isn't available" in r.json()["error"]
    r = client.post(
        "/api/runs", json={"items": [{"kind": "task", "text": "x"}], "split": True}
    )
    assert r.status_code == 400 and "isn't available" in r.json()["error"]


def test_config_max_pieces_follows_the_children_limit(monkeypatch):
    # The New dialog's "up to N" stepper tops out here; the server clamps a
    # split's own cap to the same limit, read per request.
    monkeypatch.setenv("MINDFLOCK_MAX_CHILDREN", "5")
    assert client.get("/api/config").json()["caps"]["team_runs"]["max_pieces"] == 5
    # And the route refuses a cap it can't read, or one too small to split.
    one = [{"kind": "task", "text": "x"}]
    for value, words in (("abc", "must be a number"), (1, "at least 2")):
        r = client.post(
            "/api/runs",
            json={
                "items": one,
                "split": True,
                "split_optional": True,
                "max_pieces": value,
            },
        )
        assert r.status_code == 400 and words in r.json()["error"]


def test_caps_github_follows_the_pr_probe(monkeypatch):
    # `github` is gh-OR-token: either rung of the PR ladder makes it True. The
    # probe is cached for 60s (it shells out to `gh auth status`), so the cache
    # has to be cleared between the two halves or the second read is stale.
    monkeypatch.setattr(server, "gh_available", lambda: False)
    monkeypatch.setattr(server._github_pr, "has_token_sync", lambda: False)
    server._GITHUB_CAP_CACHE[0] = 0.0
    assert client.get("/api/config").json()["caps"]["github"] is False

    # A token alone is enough — gh stays absent.
    monkeypatch.setattr(server._github_pr, "has_token_sync", lambda: True)
    server._GITHUB_CAP_CACHE[0] = 0.0
    assert client.get("/api/config").json()["caps"]["github"] is True
    server._GITHUB_CAP_CACHE[0] = 0.0


def test_caps_github_never_500s_when_the_probe_explodes(monkeypatch):
    def _boom():
        raise RuntimeError("gh exploded")

    monkeypatch.setattr(server, "gh_available", _boom)
    server._GITHUB_CAP_CACHE[0] = 0.0
    r = client.get("/api/config")
    assert r.status_code == 200
    assert r.json()["caps"]["github"] is False
    server._GITHUB_CAP_CACHE[0] = 0.0


def test_caps_git_follows_binary_presence(monkeypatch):
    monkeypatch.setattr(server, "git_available", lambda: False)
    assert client.get("/api/config").json()["caps"]["git"] is False
    monkeypatch.setattr(server, "git_available", lambda: True)
    assert client.get("/api/config").json()["caps"]["git"] is True


def test_caps_tailscale_follows_binary_presence(monkeypatch, no_tailscale):
    # gh_available() has its own `shutil` import (backend/session/git/util.py),
    # so blanking server.shutil.which does NOT stop the github probe from
    # shelling out to `gh auth status` on a machine that has gh. Stub it too,
    # so this test stays a PATH-stat test and never runs a subprocess.
    # no_tailscale: PATH is not the only place the CLI is found (a Mac's app
    # bundle, WSL's Windows client).
    monkeypatch.setattr(server, "gh_available", lambda: False)
    monkeypatch.setattr(server.shutil, "which", lambda name: None)
    assert client.get("/api/config").json()["caps"]["tailscale"] is False


def _settings_ns(sources):
    tk = types.SimpleNamespace(sources=sources)
    return types.SimpleNamespace(ticketing=tk)


def _source(**kw):
    base = dict(provider="shortcut", api_token="", project="", id="s1")
    base.update(kw)
    return types.SimpleNamespace(**base)


def test_caps_ticketing_requires_a_usable_source(monkeypatch):
    from backend.config import settings as settings_store

    # No sources at all -> not connected.
    monkeypatch.setattr(settings_store, "load_settings", lambda: _settings_ns([]))
    assert server._ticketing_connected() is False
    # A source without credentials -> still not connected.
    monkeypatch.setattr(
        settings_store, "load_settings", lambda: _settings_ns([_source()])
    )
    assert server._ticketing_connected() is False
    # Token present -> connected.
    monkeypatch.setattr(
        settings_store,
        "load_settings",
        lambda: _settings_ns([_source(api_token="tok")]),
    )
    assert server._ticketing_connected() is True
    # github_issues needs no token but does need its project scope.
    monkeypatch.setattr(
        settings_store,
        "load_settings",
        lambda: _settings_ns([_source(provider="github_issues", project="")]),
    )
    assert server._ticketing_connected() is False
    monkeypatch.setattr(
        settings_store,
        "load_settings",
        lambda: _settings_ns([_source(provider="github_issues", project="o/r")]),
    )
    assert server._ticketing_connected() is True


def test_caps_ticketing_survives_settings_errors(monkeypatch):
    from backend.config import settings as settings_store

    def _boom():
        raise RuntimeError("corrupt settings")

    monkeypatch.setattr(settings_store, "load_settings", _boom)
    assert server._ticketing_connected() is False


# --------------------------------------------------------------------------- #
# git endpoints refuse cleanly without git (guard runs before instance lookup)
# --------------------------------------------------------------------------- #
def test_git_endpoints_409_without_git(monkeypatch):
    monkeypatch.setattr(server, "git_available", lambda: False)
    calls = [
        ("GET", "/api/instances/nope/diff"),
        ("GET", "/api/instances/nope/file-diff?path=x"),
        ("POST", "/api/instances/nope/commit"),
        ("POST", "/api/instances/nope/push-branch"),
        ("POST", "/api/instances/nope/make-pr"),
        ("POST", "/api/instances/nope/merge-pr"),
        # Code Map + red zones (per-session; all git-backed).
        ("GET", "/api/instances/nope/code-map"),
        ("GET", "/api/instances/nope/code-map/live"),
        ("GET", "/api/instances/nope/code-map/file?path=a.py"),
        ("GET", "/api/instances/nope/code-map/search?q=a"),
        ("POST", "/api/instances/nope/code-map/ask-plan"),
        ("POST", "/api/instances/nope/code-map/go"),
        ("GET", "/api/instances/nope/red-zones"),
        ("POST", "/api/instances/nope/red-zones"),
        ("POST", "/api/instances/nope/red-zones/preview"),
    ]
    for method, url in calls:
        r = client.request(method, url, json={} if method == "POST" else None)
        assert r.status_code == 409, url
        assert "git is not installed" in r.json()["error"], url


def test_provisioned_create_400_without_git(monkeypatch):
    monkeypatch.setattr(server, "git_available", lambda: False)
    r = client.post("/api/instances", json={"provisioned": True, "title": "x"})
    assert r.status_code == 400
    assert "git" in r.json()["error"]


def test_init_repo_rejected_without_git(monkeypatch, tmp_path):
    monkeypatch.setattr(git_ops, "git_available", lambda: False)
    monkeypatch.setattr(server, "git_available", lambda: False)
    try:
        server._prepare_plain_repo(
            str(tmp_path / "newrepo"), init_repo=True, create_folder=True
        )
    except ValueError as err:
        assert "git is not installed" in str(err)
    else:
        raise AssertionError("init_repo without git must raise ValueError")


def test_plain_folder_without_git_disables_git_features(monkeypatch, tmp_path):
    # A plain folder stays a perfectly good workspace: (path, git_enabled=False).
    monkeypatch.setattr(git_ops, "git_available", lambda: False)
    monkeypatch.setattr(server, "git_available", lambda: False)
    d = tmp_path / "plain"
    d.mkdir()
    path, git_enabled = server._prepare_plain_repo(str(d), init_repo=False)
    assert path == str(d.resolve())
    assert git_enabled is False


# --------------------------------------------------------------------------- #
# git_ops helpers degrade (no OSError) when the git binary is gone
# --------------------------------------------------------------------------- #
def test_git_ops_helpers_degrade_without_git(monkeypatch):
    def _no_binary(args, **kw):
        raise FileNotFoundError("git")

    monkeypatch.setattr(git_ops.subprocess, "run", _no_binary)
    git_ops._HAS_ORIGIN_CACHE.clear()
    assert git_ops._has_origin("/tmp/x", force=True) is False
    assert git_ops._is_dirty("/tmp/x") is False
    assert git_ops._has_upstream("/tmp/x") is False
    assert git_ops._git_head_sha("/tmp/x") == ""
    assert git_ops._current_branch("/tmp/x") == ""
    assert git_ops._git_count("/tmp/x", "a..b") is None


# The frontend half (data-caps hooks, gate messages, the body-class switch and
# capsGate.css) is pinned against the source in
# frontend/src/__tests__/capsGating.test.ts.
