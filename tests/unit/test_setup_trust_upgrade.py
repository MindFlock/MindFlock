"""The owner runs unattended ticket intake: upgrading to approval-by-content
must not stall it. An upgraded server with an active pipeline and repositories
it already provisions starts with NOTHING waiting on approval, whichever
process gates first; a repository it has never provisioned waits visibly (a
To-do) and its ticket still gets its workspace — it never fails."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import types
from pathlib import Path

import pytest

from backend.ticket_ingestion import provisioner as ing
from backend.ticket_ingestion.config import PipelineConfig, TicketProviderConfig
from backend.web.core import setup_trust as st
from tests._factories import make_ticket

SCRIPT = "import sys\nprint('wrap the hook')\n"


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _origin(root: Path, name: str, remote: str | None) -> Path:
    """A repository like the ones intake clones: the provisioning script,
    a check command, and (for most) a forge origin."""
    r = root / "origins" / name
    r.mkdir(parents=True)
    _git(r, "init", "-q", "-b", "main")
    (r / st.PRECOMMIT_SCRIPT).write_text(SCRIPT)
    (r / ".mindflock.toml").write_text('[workspace]\ncheck_command = "make test"\n')
    _git(r, "add", ".")
    _git(r, "commit", "-q", "-m", "init")
    if remote:
        _git(r, "remote", "add", "origin", remote)
    return r


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.com")
    workspaces = tmp_path / "workspaces"
    workspaces.mkdir()
    # The real upgrade path, scoped to this test's dirs.
    monkeypatch.setenv("MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE", "1")
    monkeypatch.setenv("MINDFLOCK_PROVISIONING_ROOTS", str(workspaces))
    origins = {
        "known": _origin(tmp_path, "known", "git@github.com:acme/known.git"),
        "local": _origin(tmp_path, "local", None),  # no forge remote at all
        "new": _origin(tmp_path, "new", "git@github.com:acme/new.git"),
    }
    # Before the upgrade, intake provisioned "known" and "local" (their
    # sessions since closed) and ran the script there unasked.
    for name in ("known", "local"):
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                str(origins[name]),
                str(workspaces / ("old-" + name)),
            ],
            check=True,
        )
    return types.SimpleNamespace(workspaces=workspaces, origins=origins, tmp=tmp_path)


def _provisioner(world, monkeypatch, which: str):
    """The pipeline's own provisioner, cloning ``which`` locally; every other
    command it runs (the script) is recorded instead of run."""
    ran = []

    async def fake_run(self, *argv, **kw):
        ran.append(argv)
        return 0, b"", b""

    async def clone(self, story, directory):
        if directory.exists():
            shutil.rmtree(directory)
        subprocess.run(
            ["git", "clone", "-q", str(world.origins[which]), str(directory)],
            check=True,
        )

    async def nothing(self, *a, **k):
        return None

    monkeypatch.setattr(ing.EnvironmentProvisioner, "_run", fake_run)
    monkeypatch.setattr(ing.EnvironmentProvisioner, "_git_clone", clone)
    monkeypatch.setattr(ing.EnvironmentProvisioner, "_git_checkout", nothing)
    monkeypatch.setattr(ing, "_open_ide_on_ticket", lambda: False)
    cfg = PipelineConfig(
        ticketing=TicketProviderConfig(provider="jira", api_token="t", member_id="m"),
        repo_url="git@github.com:acme/%s.git" % which,
        workspace_dir=world.workspaces,
        setup_commands=[],
        min_description_length=20,
        log_file=world.tmp / "pipeline.log",
        log_level="INFO",
    )
    return ing.EnvironmentProvisioner(cfg), ran


def _provision(world, monkeypatch, which: str, n: int):
    import asyncio

    prov, ran = _provisioner(world, monkeypatch, which)
    story = make_ticket(id="T-%d" % n, slug="sc-%d" % n, name="Ticket %d" % n)
    env = asyncio.run(prov.provision(story))
    script_ran = [a for a in ran if a[-1:] == (st.PRECOMMIT_SCRIPT,)]
    return env, bool(script_ran)


def test_the_pipelines_first_ticket_after_upgrade_runs_for_a_known_repo(
    world, monkeypatch
):
    """No server migration has happened yet (the pipeline process got there
    first): the gate runs the workspace half itself."""
    assert not st.migrated()
    env, ran = _provision(world, monkeypatch, "known", 1)
    assert ran and env.directory.is_dir()
    assert st.pending_list() == []
    # A repo with no forge remote: every fresh clone shares the approval.
    env, ran = _provision(world, monkeypatch, "local", 2)
    assert ran and st.pending_list() == []


def test_a_new_repos_ticket_waits_visibly_and_still_gets_its_workspace(
    world, monkeypatch
):
    from backend.web.addons.todo import store as todos

    env, ran = _provision(world, monkeypatch, "new", 3)
    # The ticket is not failed: the workspace exists, provisioning finished.
    assert env.directory.is_dir() and (env.directory / st.PRECOMMIT_SCRIPT).is_file()
    assert not ran  # the script did not run
    (req,) = st.pending_list()
    assert req["kind"] == st.KIND_SCRIPT and req["repo"] == "origin:acme/new"
    assert list(req["sessions"]) == ["path:" + str(env.directory)]
    todo = [i for i in todos.list_items() if i.get("key") == st.TODO_KEY + req["id"]]
    assert len(todo) == 1 and todo[0]["kind"] == "needs_you" and not todo[0]["done"]
    assert "acme/new" in todo[0]["text"]
    # Its own fresh clone was never counted as "already ran": still waiting
    # on the next ticket too, with the same single request.
    _, ran = _provision(world, monkeypatch, "new", 4)
    assert not ran and len(st.pending_list()) == 1


def test_an_upgraded_server_starts_with_zero_sessions_waiting(world, monkeypatch):
    """The server's boot migration: live sessions (one with a check that
    already ran) plus the provisioned checkouts on disk. Afterwards nothing
    the fleet was running waits — not the check, not the script — and a new
    repo still asks."""
    live = world.workspaces / "live-known"
    subprocess.run(
        ["git", "clone", "-q", str(world.origins["known"]), str(live)], check=True
    )
    from backend.web.core import worktree_setup as ws

    ws._write_status(
        str(live), ws.CHECK_STATUS, {"state": "ok", "command": "make test"}
    )
    inst = types.SimpleNamespace(
        GetWorktreePath=lambda: str(live), Path=str(live), Provisioned=True
    )
    srv = types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={"ticket-1": inst}),
        _load_recently_closed=lambda: [],
    )
    st.migrate_workspaces()
    made = st.migrate(st.known_worktrees(srv))
    assert "check" in {m["kind"] for m in made}
    assert st.pending_list() == []
    assert st.gate(st.KIND_CHECK, "make test", str(live), title="ticket-1") is None
    assert st.gate(st.KIND_SCRIPT, st.script_text(str(live)), str(live)) is None
    assert st.pending_list() == []
    _, ran = _provision(world, monkeypatch, "known", 5)
    assert ran and st.pending_list() == []
    _, ran = _provision(world, monkeypatch, "new", 6)
    assert not ran and len(st.pending_list()) == 1


def test_the_upgrade_scan_runs_once(world, monkeypatch):
    assert st.migrate_workspaces()
    # A checkout that appears later is not evidence: it asks.
    late = world.workspaces / "late-new"
    subprocess.run(
        ["git", "clone", "-q", str(world.origins["new"]), str(late)], check=True
    )
    assert st.migrate_workspaces() == []
    assert st.gate(st.KIND_SCRIPT, st.script_text(str(late)), str(late)) is not None


def test_a_new_repos_ticket_continues_once_approved(world, monkeypatch):
    """(b) end to end: the new repo's ticket waits with its To-do, a person
    approves, the script runs in THAT workspace, the To-do closes, and the
    repo's next ticket runs with nothing waiting."""
    from backend.session import provisioned
    from backend.web.addons.todo import store as todos

    env, ran = _provision(world, monkeypatch, "new", 7)
    assert not ran
    (req,) = st.pending_list()
    resumed_in = []
    monkeypatch.setattr(
        provisioned, "run_precommit_script", lambda d: resumed_in.append(d)
    )
    approved = st.approve(req["id"], by="person", digest=req["hash"])
    assert st.resume(None, approved) == ["path:" + str(env.directory)]
    deadline = time.time() + 5
    while not resumed_in and time.time() < deadline:
        time.sleep(0.05)
    assert resumed_in == [env.directory]
    todo = [i for i in todos.list_items() if i.get("key") == st.TODO_KEY + req["id"]]
    assert todo[0]["done"]
    _, ran = _provision(world, monkeypatch, "new", 8)
    assert ran and st.pending_list() == []


def test_setup_and_check_that_already_ran_in_a_provisioned_workspace_dont_ask(
    world, monkeypatch
):
    """(a) the other repo commands: a provisioned ticket session whose
    status files show its setup commands and check already ran — the
    evidence the boot migration reads — asks for nothing afterwards."""
    from backend.web.core import worktree_setup as ws

    wt = world.workspaces / "ticket-known"
    subprocess.run(
        ["git", "clone", "-q", str(world.origins["known"]), str(wt)], check=True
    )
    (wt / ".mindflock.toml").write_text(
        '[workspace]\nsetup_commands = ["make deps"]\ncheck_command = "make test"\n'
    )
    ws._write_status(
        str(wt),
        ws.SETUP_STATUS,
        {"state": "ok", "commands": ["make deps"], "repo_commands": ["make deps"]},
    )
    ws._write_status(
        str(wt), ws.CHECK_STATUS, {"state": "failed", "command": "make test"}
    )
    inst = types.SimpleNamespace(
        GetWorktreePath=lambda: str(wt), Path=str(wt), Provisioned=True
    )
    srv = types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={"sc-9": inst}),
        _load_recently_closed=lambda: [],
    )
    st.migrate_workspaces()
    st.migrate(st.known_worktrees(srv))
    assert (
        st.gate(st.KIND_SETUP, st.setup_text(["make deps"]), str(wt), title="sc-9")
        is None
    )
    assert st.gate(st.KIND_CHECK, "make test", str(wt), title="sc-9") is None
    assert st.gate(st.KIND_SCRIPT, st.script_text(str(wt)), str(wt)) is None
    assert st.pending_list() == []
