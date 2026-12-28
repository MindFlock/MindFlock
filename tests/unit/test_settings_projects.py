"""Settings › a project's page (T-068, SPEC §9.3 PROJECTS).

Pinned:

* ``repository.repo_routes`` (a project's own Default route) is placed on
  the project surface, read tolerant, written only when set, synced with the
  rest of repository, and matched like the per-repo branches (case ignored);
* /api/repos/project answers the route for the folder in New's Folder field,
  a repo with no forge remote by its checkout's path, and blanks for a folder
  the server will not look in;
* a repo with a route of its own stays in the projects list;
* ``repository.worktree_setup`` has a card now (no longer settings.json only)
  and a 0.24 block reads and writes back the same.
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.config import settings_schema as R


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    S.invalidate()
    yield tmp_path
    S.invalidate()


def test_repo_routes_is_on_the_project_surface():
    d = R.get_def("repository.repo_routes")
    assert d is not None
    assert d.section == "projects"
    assert d.editor_surface == "project"
    assert d.default == {}
    assert R.unplaced_fields() == []


def test_worktree_setup_has_a_card_now():
    d = R.get_def("repository.worktree_setup")
    assert d is not None
    assert not d.file_only


def test_repo_routes_read_tolerant_and_written_only_when_set():
    st = S.Settings.from_dict(
        {
            "repository": {
                "repo_routes": {
                    "acme/api": " p_ship ",
                    "": "p_x",
                    "acme/web": "",
                    "acme/odd": 7,
                }
            }
        }
    )
    assert st.repository.repo_routes == {"acme/api": "p_ship"}
    assert st.to_dict()["repository"]["repo_routes"] == {"acme/api": "p_ship"}
    bare = S.Settings.from_dict({"repository": {"repo_routes": "nope"}})
    assert bare.repository.repo_routes == {}
    assert "repo_routes" not in bare.to_dict().get("repository", {})


def test_repo_route_for_ignores_case_and_blank():
    st = S.Settings.from_dict({"repository": {"repo_routes": {"Acme/API": "p_ship"}}})
    assert S.repo_route_for("acme/api", st) == "p_ship"
    assert S.repo_route_for(" ACME/api ", st) == "p_ship"
    assert S.repo_route_for("acme/web", st) == ""
    assert S.repo_route_for("", st) == ""


def test_saving_the_whole_map_removes_a_cleared_route(home):
    S.update_settings(repository={"repo_routes": {"acme/api": "p1", "acme/web": "p2"}})
    S.update_settings(repository={"repo_routes": {"acme/web": "p2"}})
    assert S.load_settings().repository.repo_routes == {"acme/web": "p2"}
    on_disk = json.loads((home / "settings.json").read_text())
    assert on_disk["repository"]["repo_routes"] == {"acme/web": "p2"}


def test_repo_routes_syncs_with_repository():
    from backend.web.core import settings_sync

    assert "repo_routes" in settings_sync.SYNCED["repository"]
    assert settings_sync.LABELS["repository.repo_routes"]


def test_a_0_24_worktree_setup_block_reads_and_writes_back_the_same():
    block = {
        "acme/api": {
            "setup_commands": ["make dev-db"],
            "copy_untracked": [".env"],
            "dependencies": "install",
        }
    }
    st = S.Settings.from_dict({"repository": {"worktree_setup": block}})
    assert st.to_dict()["repository"]["worktree_setup"] == block


def _repo(path):
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def test_the_endpoint_answers_the_route_of_the_folder(home, monkeypatch):
    from backend.web import server

    repo = _repo(home / "acme-api")
    full = os.path.realpath(str(repo))
    monkeypatch.setattr(server, "_branches_path_allowed", lambda p: True)
    with TestClient(server.app) as c:
        body = c.get("/api/repos/project", params={"path": str(repo)}).json()
        # It has no remote: New's route line says a route that pushes stops
        # at commit (core.remote_gap, judge 7 daily 2).
        gap = body.pop("gap")
        assert gap["kind"] == "no_remote"
        assert gap["says"] == "acme-api has no remote, so it stops at commit"
        assert body == {"repo": full, "route": ""}
        S.update_settings(repository={"repo_routes": {full: "p_ship"}})
        body = c.get("/api/repos/project", params={"path": str(repo)}).json()
        assert body["gap"]["kind"] == "no_remote"
        assert {k: body[k] for k in ("repo", "route")} == {
            "repo": full,
            "route": "p_ship",
        }
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "remote",
                "add",
                "origin",
                "https://example.invalid/x.git",
            ],
            check=True,
        )
        from backend.web.core import carry

        carry._REMOTE_CACHE.clear()
        body = c.get("/api/repos/project", params={"path": str(repo)}).json()
        assert body["gap"] is None
        assert c.get("/api/repos/project").json() == {"repo": "", "route": ""}


def test_the_endpoint_answers_blanks_for_a_folder_it_will_not_look_in(
    home, monkeypatch
):
    from backend.web import server

    monkeypatch.setattr(server, "_branches_path_allowed", lambda p: False)
    S.update_settings(repository={"repo_routes": {"/etc": "p_ship"}})
    with TestClient(server.app) as c:
        body = c.get("/api/repos/project", params={"path": "/etc"}).json()
    assert body == {"repo": "", "route": ""}


def test_a_repo_with_its_own_route_stays_in_the_projects_list():
    from types import SimpleNamespace

    from backend.web.core import repo_bases

    st = S.Settings.from_dict({"repository": {"repo_routes": {"acme/api": "p1"}}})
    engine = SimpleNamespace(lock=__import__("threading").Lock(), instances={})
    known = repo_bases._known(engine, st)
    assert "acme/api" in known


def _commit(path):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    (path / "f").write_text("x\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(path), "commit", "-qm", "c"], check=True, env=env)


def test_a_repo_with_no_remote_is_keyed_by_its_main_checkout(home):
    from backend import repo_base

    repo = _repo(home / "acme-api")
    _commit(repo)
    full = os.path.realpath(str(repo))
    assert repo_base.project_key(str(repo)) == full
    wt = home / "wt"
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", "w", str(wt)],
        check=True,
    )
    assert repo_base.project_key(str(wt)) == full
    assert repo_base.project_key("") == ""


def test_a_path_keyed_base_branch_is_the_one_in_effect(home):
    """The page shows a value only when it is the one used: a repo with no
    forge remote has its per-repo branches looked up by its checkout."""
    from backend import repo_base

    repo = _repo(home / "acme-api")
    _commit(repo)
    full = os.path.realpath(str(repo))
    st = S.Settings.from_dict(
        {"repository": {"repo_branches": {full: {"base_branch": "develop"}}}}
    )
    assert repo_base.configured(str(repo), "base", settings=st)[0] == "develop"
    assert repo_base.configured(str(repo), "pr", settings=st)[0] == "develop"
    other = S.Settings.from_dict({})
    assert repo_base.configured(str(repo), "base", settings=other)[0] == ""
