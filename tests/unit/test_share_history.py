"""Pooled accounts share conversation history (SPEC §13.2, OWNER-DECISIONS 27,
ticket T-114): :mod:`backend.providers.profile_home`.

What makes "the same conversation continues" true on another account: every
account of a pool reads one history folder (the CLI's own home), and with
sharing off the one transcript a switch needs is copied.

Every test runs on a temp ``$HOME`` with fake account homes under
``tmp_path``. No real CLI runs, no real login is read, nothing signs in or
out. The invariants pinned here: joining never loses history (merge, clashes
kept aside, nothing deleted); turning sharing off leaves each account a
folder of its own; a login file is never linked, copied or moved.
"""

from __future__ import annotations

import errno
import json
import os
import sys
import threading
import time
import types

import pytest
from fastapi.testclient import TestClient

from pathlib import Path

from backend import compat
from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph

#: The real probes, before the autouse fixture stands in for them.
REAL_SESSION_LIVE = ph._session_live
REAL_LAUNCH_PROFILE = ph._launch_profile
REAL_ENGINE_AGENTS = ph._engine_agents

OLD = 1_000_000_000  # an mtime long ago: no session is writing to the file
SID = "11111111-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(ph._INHERITED_ENV % var, raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.delenv(ph._OFF_ENV, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(home / ".claude.json"))
    monkeypatch.setenv("MINDFLOCK_HOME", str(home / ".mindflock"))
    # No MindFlock session runs on any account unless a test says so.
    monkeypatch.setattr(ph, "_session_source", lambda pid: [], raising=False)
    monkeypatch.setattr(ph, "_agent_source", lambda: [], raising=False)
    monkeypatch.setattr(ph, "_session_live", lambda name: False, raising=False)
    monkeypatch.setattr(ph, "_launch_profile", lambda name: None, raising=False)
    # A busy answer is probed again each time unless a test says otherwise.
    monkeypatch.setattr(ph, "BUSY_KEEP", 0.0, raising=False)
    getattr(ph, "_busy_memo", {}).clear()
    getattr(ph, "_asked_since", {}).clear()
    S.invalidate()
    yield home
    S.invalidate()
    # settle_inherited_homes writes the note straight into os.environ (as the
    # server does at boot): monkeypatch does not restore a key it never saw.
    for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        os.environ.pop(ph._INHERITED_ENV % var, None)


def _w(path, text, old=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if old:
        os.utime(path, (OLD, OLD))
    return path


def _cred(d, token):
    return _w(
        d / ".credentials.json",
        json.dumps({"claudeAiOauth": {"refreshToken": token}}),
    )


def _real(home):
    """The own login's home: two conversations and a login."""
    c = home / ".claude"
    _w(c / "projects" / "-repo" / "own-1.jsonl", '{"n":1}\n')
    _w(c / "projects" / "-repo" / "same.jsonl", '{"same":1}\n')
    _w(c / "history.jsonl", '{"p":"own"}\n')
    _cred(c, "rt-own")
    return c


def _accounts(tmp_path, *names, provider="claude", own_folder=()):
    """Account profiles in MindFlock's own accounts folder, except the ones
    named in ``own_folder`` (a folder the person picked: ``config_dir``)."""
    S.set_auth_profiles(
        [
            dict(
                id=n,
                label=n.capitalize(),
                kind="account",
                provider=provider,
                **(
                    {"config_dir": str(tmp_path / "acct" / n)}
                    if n in own_folder
                    else {}
                ),
            )
            for n in names
        ]
    )
    return {n: Path(ap.account_dir(ap.get_profile(n))) for n in names}


def _yes(agent="claude"):
    """The person's yes to the pool's question (no re-provisioning)."""

    def change(doc):
        doc.setdefault("share_history_pools", {})[agent] = True

    ph._update_options(change)


def _folder_yes(pid, folder):
    def change(doc):
        doc.setdefault("share_history_dirs", {})[pid] = str(folder)

    ph._update_options(change)


def _ensure(pid):
    res = ph.ensure(ap.get_profile(pid))
    assert res["ok"], res
    return res


def _files(root):
    """Every file under ``root`` and its bytes (MindFlock's own provisioning
    bookkeeping left out)."""
    out = {}
    for d, dirs, files in os.walk(root):
        for f in files:
            if f == ph.STATE_NAME:
                continue
            p = os.path.join(d, f)
            out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def _states(pid):
    st = ph.home_status(ap.get_profile(pid))
    return {e["name"]: e["state"] for e in st["entries"] if e["kind"] == "history"}


# --------------------------------------------------------------------------- #
# joining a pool
# --------------------------------------------------------------------------- #
def test_an_account_with_history_joins_and_keeps_every_conversation(tmp_path, _home):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _cred(acct, "rt-work")
    _w(acct / "projects" / "-repo" / "work-1.jsonl", '{"w":1}\n')
    _w(acct / "projects" / "-repo" / "same.jsonl", '{"same":1}\n')  # identical
    _w(acct / "projects" / "-other" / "deep" / "sub.jsonl", "sub\n")
    _w(acct / "history.jsonl", '{"p":"work"}\n{"p":"own"}\n')

    res = _ensure("work")
    assert "projects" in res["changed"]

    # The account's folder IS the shared one now, and lists both accounts'.
    assert os.path.islink(acct / "projects")
    assert os.path.realpath(acct / "projects") == os.path.realpath(real / "projects")
    listed = sorted(os.listdir(acct / "projects" / "-repo"))
    assert listed == ["own-1.jsonl", "same.jsonl", "work-1.jsonl"]
    assert (acct / "projects" / "-other" / "deep" / "sub.jsonl").read_text() == "sub\n"
    # Prompt history: the account's new line added, nothing dropped.
    assert (real / "history.jsonl").read_text() == '{"p":"own"}\n{"p":"work"}\n'
    assert os.path.islink(acct / "history.jsonl")
    # Nothing left half-merged, nothing kept aside (no real clash).
    assert not os.path.lexists(str(acct / "projects") + ph._MERGING)
    assert not os.path.lexists(acct / ph.KEPT_NAME)
    assert _states("work")["projects"] == "linked"
    # The login stayed where it was, alone.
    assert json.loads((acct / ".credentials.json").read_text()) == {
        "claudeAiOauth": {"refreshToken": "rt-work"}
    }
    assert not (real / "projects" / ".credentials.json").exists()


def test_a_clash_is_kept_aside_never_deleted(tmp_path, _home):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "same.jsonl", '{"different":1}\n')
    # A file the shared copy grew from (transcripts only append) is a duplicate.
    _w(real / "projects" / "-repo" / "grown.jsonl", "a\nb\n")
    _w(acct / "projects" / "-repo" / "grown.jsonl", "a\n")
    _ensure("work")

    assert (real / "projects" / "-repo" / "same.jsonl").read_text() == '{"same":1}\n'
    kept = acct / ph.KEPT_NAME / "projects" / "-repo" / "same.jsonl"
    assert kept.read_text() == '{"different":1}\n'
    assert (real / "projects" / "-repo" / "grown.jsonl").read_text() == "a\nb\n"
    assert ph.home_status(ap.get_profile("work"))["history_kept"] == 1


def test_a_second_account_joins_the_same_folder(tmp_path, _home):
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "projects" / "-repo" / "w.jsonl", "w\n")
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    _w(accts["spare"] / "projects" / "-repo" / "w.jsonl", "spare's own w\n")
    _ensure("work")
    _ensure("spare")
    for d in accts.values():
        assert os.path.realpath(d / "projects") == os.path.realpath(real / "projects")
    names = sorted(os.listdir(real / "projects" / "-repo"))
    assert names == ["own-1.jsonl", "s.jsonl", "same.jsonl", "w.jsonl"]
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"
    kept = accts["spare"] / ph.KEPT_NAME / "projects" / "-repo" / "w.jsonl"
    assert kept.read_text() == "spare's own w\n"
    # A conversation written under one account is there under the other.
    _w(accts["spare"] / "projects" / "-repo" / "new.jsonl", "n\n")
    assert (accts["work"] / "projects" / "-repo" / "new.jsonl").read_text() == "n\n"


def test_joining_again_changes_nothing(tmp_path, _home):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    _ensure("work")
    before = _files(real)
    assert _ensure("work")["changed"] == []
    assert _files(real) == before


def test_an_existing_link_to_the_shared_folder_is_kept(tmp_path, _home):
    real = _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    acct.mkdir(parents=True)
    os.symlink(real / "projects", acct / "projects")
    res = _ensure("work")
    assert "projects" not in res["changed"]
    assert os.path.realpath(acct / "projects") == os.path.realpath(real / "projects")


def test_a_link_someone_else_made_is_left_alone(tmp_path, _home):
    _real(_home)
    elsewhere = tmp_path / "elsewhere"
    _w(elsewhere / "-repo" / "x.jsonl", "x\n")
    acct = _accounts(tmp_path, "work")["work"]
    acct.mkdir(parents=True)
    os.symlink(elsewhere, acct / "projects")
    _ensure("work")
    assert os.path.realpath(acct / "projects") == os.path.realpath(elsewhere)
    assert _states("work")["projects"] == "own"
    ph.set_pool_share_history("claude", False)
    assert os.path.realpath(acct / "projects") == os.path.realpath(elsewhere)


def test_history_waits_while_a_session_on_the_account_is_live(
    tmp_path, _home, monkeypatch
):
    """Review 580 item 2: not "nothing written for 2 minutes" (an idle
    session writes nothing for hours, then appends) but "no MindFlock session
    on this account has a live agent process"."""
    _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    t = _w(acct / "projects" / "-repo" / "idle.jsonl", "a\n")  # written long ago
    monkeypatch.setattr(ph, "_agent_source", lambda: [{"title": "w1", "tmux": "mf_w1"}])
    monkeypatch.setattr(ph, "_launch_profile", lambda name: "work")
    live = {"mf_w1": True}
    monkeypatch.setattr(ph, "_session_live", lambda name: live.get(name, True))
    _ensure("work")
    assert not os.path.islink(acct / "projects")  # not moved under a writer
    assert t.read_text() == "a\n"
    assert _states("work")["projects"] == "busy"
    # Cannot see the sessions (no engine in this process): waits too.
    monkeypatch.setattr(ph, "_agent_source", lambda: None)
    _ensure("work")
    assert not os.path.islink(acct / "projects")
    # Its process is gone (asleep, or closed): the next launch merges.
    monkeypatch.setattr(ph, "_agent_source", lambda: [{"title": "w1", "tmux": "mf_w1"}])
    live["mf_w1"] = False
    _ensure("work")
    assert os.path.islink(acct / "projects")
    assert _states("work")["projects"] == "linked"


def test_the_engine_names_the_sessions_on_an_account(tmp_path, _home, monkeypatch):
    _accounts(tmp_path, "work", "spare")

    class Inst:
        def __init__(self, pin, path):
            self.ProfileId = pin
            self.Path = path
            self._tmux_session = types.SimpleNamespace(sanitized_name="mf_" + path)

        def GetWorktreePath(self):
            return "/wt/" + self.Path

    engine = types.SimpleNamespace(
        instances={
            "a": Inst("work", "a"),
            "b": Inst("spare", "b"),
            "c": Inst("work", "c"),
        }
    )
    monkeypatch.setitem(
        sys.modules, "backend.web.server", types.SimpleNamespace(ENGINE=engine)
    )
    got = ph._engine_sessions("work")
    assert got == [
        {"title": "a", "tmux": "mf_a", "workdir": "/wt/a"},
        {"title": "c", "tmux": "mf_c", "workdir": "/wt/c"},
    ]
    monkeypatch.setitem(sys.modules, "backend.web.server", types.SimpleNamespace())
    assert ph._engine_sessions("work") is None


def test_a_merge_that_stopped_midway_finishes(tmp_path, _home):
    real = _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    staging = str(acct / "projects") + ph._MERGING
    _w(acct / ("projects" + ph._MERGING) / "-repo" / "left.jsonl", "l\n")
    assert _states("work")["projects"] == "pending"
    _ensure("work")
    assert not os.path.lexists(staging)
    assert (real / "projects" / "-repo" / "left.jsonl").read_text() == "l\n"
    assert os.path.islink(acct / "projects")


# --------------------------------------------------------------------------- #
# the pool's switch
# --------------------------------------------------------------------------- #
def test_off_leaves_each_account_a_folder_of_its_own(tmp_path, _home):
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "projects" / "-repo" / "w.jsonl", "w\n")
    _ensure("work")
    _ensure("spare")
    # Written while shared: lands in the shared folder.
    _w(accts["work"] / "projects" / "-repo" / "during.jsonl", "d\n")
    shared_before = _files(real)

    res = ph.set_pool_share_history("claude", False)
    assert set(res) == {"work", "spare"} and all(r["ok"] for r in res.values())
    assert not ph.pool_share_history("claude")
    assert not ph.share_history("work")

    for d in accts.values():
        assert os.path.isdir(d / "projects") and not os.path.islink(d / "projects")
        assert not os.path.lexists(d / "history.jsonl")
        # usable: the CLI can write a new conversation there
        _w(d / "projects" / "-repo" / "after.jsonl", "x\n")
    # Work gets back copies of what it brought; nobody else's.
    assert sorted(os.listdir(accts["work"] / "projects" / "-repo")) == [
        "after.jsonl",
        "w.jsonl",
    ]
    assert os.listdir(accts["spare"] / "projects" / "-repo") == ["after.jsonl"]
    # The shared folder lost nothing.
    assert _files(real) == shared_before
    assert _states("work")["projects"] == "own"

    # On again: what each wrote meanwhile merges in.
    ph.set_pool_share_history("claude", True)
    for d in accts.values():
        assert os.path.islink(d / "projects")
    assert (real / "projects" / "-repo" / "after.jsonl").read_text() == "x\n"
    # Both wrote an after.jsonl with the same bytes: one copy, nothing kept.
    assert not os.path.lexists(accts["spare"] / ph.KEPT_NAME)


def test_switch_is_per_agent_and_validated(tmp_path, _home):
    _accounts(tmp_path, "work")
    ph.set_pool_share_history("codex", False)
    assert ph.pool_share_history("claude") and not ph.pool_share_history("codex")
    with pytest.raises(ValueError):
        ph.set_pool_share_history("aider", False)
    with pytest.raises(ValueError):
        ph.set_share_history("nobody", True)


def test_pool_api_carries_the_switch_and_its_line(tmp_path, _home, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server

    real = _real(_home)
    acct = _accounts(tmp_path, "work", "spare")["work"]
    _ensure("work")
    client = TestClient(server.app)
    stored = S.load_settings().auth_profiles.to_dict().get("pools")
    pool = client.get("/api/settings/auth-profiles/pools").json()["pools"]["claude"]
    assert pool["share_history"] is True
    line = "Accounts in a pool share conversation history on this computer"
    assert pool["share_history_line"] == line

    r = client.put(
        "/api/settings/auth-profiles/pools/claude", json={"share_history": False}
    )
    assert r.status_code == 200, r.text
    assert r.json()["pool"]["share_history"] is False
    assert not os.path.islink(acct / "projects")
    assert (real / "projects" / "-repo" / "own-1.jsonl").exists()
    # Only the switch changed: no pool fields were written to settings (the
    # only one there is the new pool's on_limit stamp from adding accounts).
    S.invalidate()
    assert S.load_settings().auth_profiles.to_dict().get("pools") == stored
    assert stored == {"claude": {"new_pool_on_limit": "switch"}}

    r = client.put(
        "/api/settings/auth-profiles/pools/claude", json={"share_history": "no"}
    )
    assert r.status_code == 400
    assert r.json()["error"] == "share_history must be true or false"
    r = client.put(
        "/api/settings/auth-profiles/pools/claude",
        json={"share_history": True, "policy": "spread"},
    )
    assert r.json()["pool"]["share_history"] is True
    assert r.json()["pool"]["policy"] == "spread"
    assert os.path.islink(acct / "projects")


# --------------------------------------------------------------------------- #
# sharing off: copy the one transcript at a switch
# --------------------------------------------------------------------------- #
def test_carry_with_sharing_on_has_nothing_to_copy(tmp_path, _home):
    real = _real(_home)
    _accounts(tmp_path, "work")
    _ensure("work")
    _w(real / "projects" / "-repo" / (SID + ".jsonl"), "t\n")
    res = ph.carry_transcript("claude", "", "work", SID)
    assert res["ok"] and res["how"] == "shared"


def test_carry_with_sharing_off_copies_only_that_transcript(tmp_path, _home):
    real = _real(_home)
    accts = _accounts(tmp_path, "work", "spare")
    ph.set_pool_share_history("claude", False)
    work = tmp_path / "wt" / "repo"
    slug = "".join(c if c.isalnum() else "-" for c in str(work))
    src = _w(accts["work"] / "projects" / slug / (SID + ".jsonl"), "a\nb\n")
    _w(accts["work"] / "projects" / slug / "other.jsonl", "private\n")
    _w(accts["work"] / "todos" / (SID + ".json"), "[]")

    res = ph.carry_transcript("claude", "work", "spare", SID, workdir=str(work))
    assert res["ok"] and res["how"] == "copied", res
    dst = accts["spare"] / "projects" / slug / (SID + ".jsonl")
    assert res["path"] == str(dst)
    assert dst.read_text() == "a\nb\n"
    assert _files(accts["spare"]) == {
        os.path.join("projects", slug, SID + ".jsonl"): b"a\nb\n"
    }
    # Again: nothing to do. Grown on one side: copied again.
    assert ph.carry_transcript("claude", "work", "spare", SID)["how"] == "already"
    src.write_text("a\nb\nc\n")
    assert ph.carry_transcript("claude", "work", "spare", SID)["how"] == "copied"
    assert dst.read_text() == "a\nb\nc\n"
    # Back to the own login, then the two sides went on separately.
    assert ph.carry_transcript("claude", "spare", "", SID)["how"] == "copied"
    own = real / "projects" / slug / (SID + ".jsonl")
    assert own.read_text() == "a\nb\nc\n"
    own.write_text("a\nb\nc\nown\n")
    dst.write_text("a\nb\nc\nspare\n")
    assert ph.carry_transcript("claude", "", "spare", SID)["how"] == "copied"
    assert dst.read_text() == "a\nb\nc\nown\n"
    assert (dst.parent / (SID + ".jsonl.kept-1")).read_text() == "a\nb\nc\nspare\n"


def test_carry_refuses_what_is_not_a_transcript(tmp_path, _home):
    _real(_home)
    accts = _accounts(tmp_path, "work", "spare")
    ph.set_pool_share_history("claude", False)
    _cred(accts["work"], "rt-work")
    for bad in ("../.credentials", ".credentials", "", "a/b"):
        res = ph.carry_transcript("claude", "work", "spare", bad)
        assert not res["ok"], bad
    res = ph.carry_transcript("claude", "work", "work", SID)
    assert not res["ok"] and res["reason"] == "the same account"
    assert not ph.carry_transcript("aider", "work", "spare", SID)["ok"]
    assert not ph.carry_transcript("claude", "work", "nobody", SID)["ok"]
    assert not os.path.lexists(accts["spare"] / "projects" / "-repo")
    assert not os.path.lexists(accts["spare"] / ".credentials.json")


def test_carry_finds_a_codex_rollout(tmp_path, _home):
    _w(_home / ".codex" / "config.toml", "")
    accts = _accounts(tmp_path, "cx1", "cx2", provider="codex")
    ph.set_pool_share_history("codex", False)
    rel = os.path.join("2026", "12", "24", "rollout-2026-12-24T10-00-00-%s.jsonl" % SID)
    _w(accts["cx1"] / "sessions" / rel, "r\n")
    res = ph.carry_transcript("codex", "cx1", "cx2", SID)
    assert res["ok"] and res["how"] == "copied", res
    assert (accts["cx2"] / "sessions" / rel).read_text() == "r\n"


# --------------------------------------------------------------------------- #
# no symlinks (Windows without Developer Mode)
# --------------------------------------------------------------------------- #
def _no_symlinks(monkeypatch):
    def refuse(*a, **k):
        raise OSError(1314, "A required privilege is not held by the client")

    monkeypatch.setattr(ph.os, "symlink", refuse)


def test_without_links_history_stays_put_and_the_switch_copies(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "projects" / "-repo" / (SID + ".jsonl"), "w\n")
    before = _files(accts["work"])
    shared_before = _files(real)
    _no_symlinks(monkeypatch)  # and _junction raises off Windows

    _ensure("work")
    _ensure("spare")
    # Nothing moved: no account loses sight of its own history.
    assert _files(accts["work"]) == before
    assert _files(real) == shared_before
    assert not os.path.islink(accts["work"] / "projects")
    assert _states("work")["projects"] == "unlinkable"
    assert _states("spare")["projects"] == "unlinkable"
    # Never a copy of the whole folder.
    assert not os.path.lexists(accts["spare"] / "projects")
    # The switch copies the one transcript.
    res = ph.carry_transcript("claude", "work", "spare", SID)
    assert res["how"] == "copied"
    assert (accts["spare"] / "projects" / "-repo" / (SID + ".jsonl")).exists()


def test_history_that_cannot_be_linked_is_never_asked_about(
    tmp_path, _home, monkeypatch
):
    _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _no_symlinks(monkeypatch)
    _ensure("work")
    assert _states("work")["projects"] == "unlinkable"
    # The CLI writes its own history there, since nothing could be linked:
    # a yes could not move it either, so the pool does not ask.
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    assert ph.pool_share_state("claude") == "on"
    assert ph.history_cards() == []


def test_a_junction_stands_in_for_a_folder_link(tmp_path, _home, monkeypatch):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    made = []
    real_symlink = os.symlink

    def junction(src, dst):  # what _winapi.CreateJunction would leave
        made.append(dst)
        real_symlink(src, dst, target_is_directory=True)

    _no_symlinks(monkeypatch)
    monkeypatch.setattr(ph, "_junction", junction)
    _ensure("work")
    assert str(acct / "projects") in made
    assert (real / "projects" / "-repo" / "w.jsonl").exists()
    # A file (the prompt history) cannot be a junction: it stays its own.
    assert not os.path.islink(acct / "history.jsonl")


# --------------------------------------------------------------------------- #
# a login is never shared or copied
# --------------------------------------------------------------------------- #
CRED_NAMES = {".credentials.json", "auth.json"}


def _every_credential(root):
    """``{path: realpath}`` of every login file name under ``root``,
    following no links, plus every link anywhere that resolves to one."""
    found = {}
    for d, dirs, files in os.walk(root):
        for n in files + dirs:
            p = os.path.join(d, n)
            if n in CRED_NAMES or os.path.basename(os.path.realpath(p)) in CRED_NAMES:
                found[p] = os.path.realpath(p)
    return found


def test_a_login_never_ends_up_shared_or_copied(tmp_path, _home):
    real = _real(_home)
    cx = _home / ".codex"
    _w(cx / "auth.json", json.dumps({"tokens": {"refresh_token": "rt-cx"}}))
    accts = {n: tmp_path / "acct" / n for n in ("work", "spare")}
    cx_accts = {"cx1": tmp_path / "acct" / "cx1"}
    S.set_auth_profiles(
        [
            dict(id=n, kind="account", provider="claude", config_dir=str(d))
            for n, d in accts.items()
        ]
        + [
            dict(
                id="cx1",
                kind="account",
                provider="codex",
                config_dir=str(cx_accts["cx1"]),
            )
        ]
    )
    _cred(accts["work"], "rt-work")
    _w(cx_accts["cx1"] / "auth.json", json.dumps({"tokens": {"refresh_token": "x"}}))
    _w(accts["work"] / "projects" / "-repo" / (SID + ".jsonl"), "w\n")
    _folder_yes("work", accts["work"])
    originals = {
        str(real / ".credentials.json"),
        str(accts["work"] / ".credentials.json"),
        str(cx / "auth.json"),
        str(cx_accts["cx1"] / "auth.json"),
    }
    blobs = {p: open(p, "rb").read() for p in originals}

    for pid in ("work", "spare", "cx1"):
        _ensure(pid)
    ph.carry_transcript("claude", "work", "spare", SID)
    ph.set_pool_share_history("claude", False)
    ph.carry_transcript("claude", "work", "spare", SID)
    ph.carry_transcript("claude", "spare", "", SID)
    ph.set_pool_share_history("claude", True)
    ph.set_pool_share_history("codex", False)
    ph.set_pool_share_history("codex", True)

    found = _every_credential(tmp_path)
    assert set(found) == originals, sorted(set(found) - originals)
    for p in originals:
        assert not os.path.islink(p)
        assert open(p, "rb").read() == blobs[p]
    assert not os.path.lexists(accts["spare"] / ".credentials.json")


def test_a_login_file_inside_a_history_folder_never_moves_in(tmp_path, _home):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    stray = _cred(acct / "projects" / "-repo", "rt-stray")
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    _ensure("work")
    assert (real / "projects" / "-repo" / "w.jsonl").exists()
    assert not (real / "projects" / "-repo" / ".credentials.json").exists()
    kept = acct / ph.KEPT_NAME / "projects" / "-repo" / ".credentials.json"
    assert json.loads(kept.read_text())["claudeAiOauth"]["refreshToken"] == "rt-stray"
    assert not os.path.lexists(stray)  # through the link: the shared folder


def test_history_lists_never_name_a_login():
    for spec in ph.SPECS.values():
        assert spec.credential_file not in spec.history
        assert not set(spec.history) & set(spec.never)
        assert ph.HISTORY_NAME in spec.never and ph.KEPT_NAME in spec.never


# --------------------------------------------------------------------------- #
# profile_home.json: two writers at once
# --------------------------------------------------------------------------- #
def test_cooling_marks_and_the_switch_never_overwrite_each_other(tmp_path, monkeypatch):
    _accounts(tmp_path, *("a%d" % i for i in range(8)))
    real_write = ph._write_json

    def slow_write(path, doc):  # widen the read-modify-write window
        time.sleep(0.01)
        real_write(path, doc)

    monkeypatch.setattr(ph, "_write_json", slow_write)
    monkeypatch.setattr(ph, "ensure", lambda p: {"ok": True})
    now = time.time()
    jobs = [
        threading.Thread(target=ph.mark_cooling, args=("claude", "a%d" % i, now + 99))
        for i in range(8)
    ] + [
        threading.Thread(target=ph.set_pool_share_history, args=("codex", False)),
        threading.Thread(target=ph.set_limit_swap_mode, args=("ask",)),
    ]
    for t in jobs:
        t.start()
    for t in jobs:
        t.join()
    doc = json.loads((tmp_path / "opts.json").read_text())
    assert set(doc["cooling"]["claude"]) == {"a%d" % i for i in range(8)}
    assert doc["share_history_pools"] == {"codex": False}
    assert doc["limit_swap"] == "ask"


def test_a_writer_in_another_process_is_waited_for(tmp_path):
    """The OS lock: a holder of ``profile_home.json.lock`` (another process,
    here another open file) makes a write wait, then both land."""
    path = str(tmp_path / "opts.json")
    ph.mark_cooling("claude", "a", resets_at=time.time() + 99)
    fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    compat.flock(fd, compat.LOCK_EX)
    t = threading.Thread(target=ph.mark_cooling, args=("claude", "b"))
    t.start()
    time.sleep(0.2)
    assert t.is_alive()  # waiting on the lock
    # the holder's own read-modify-write
    doc = json.loads(open(path).read())
    doc["limit_swap"] = "auto"
    ph._write_json(path, doc)
    compat.flock(fd, compat.LOCK_UN)
    os.close(fd)
    t.join(5)
    doc = json.loads(open(path).read())
    assert set(doc["cooling"]["claude"]) == {"a", "b"}
    assert doc["limit_swap"] == "auto"


def test_an_unreadable_options_file_is_set_aside(tmp_path):
    path = tmp_path / "opts.json"
    path.write_text("{not json")
    ph.set_pool_share_history("codex", False)
    assert json.loads(path.read_text()) == {"share_history_pools": {"codex": False}}
    assert (tmp_path / "opts.json.unreadable").read_text() == "{not json"


# --------------------------------------------------------------------------- #
# review 580 item 1: an update never moves history without the person's yes
# --------------------------------------------------------------------------- #
def _client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server

    return TestClient(server.app)


def test_an_update_never_moves_an_accounts_history_without_a_yes(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "projects" / "-repo" / "w.jsonl", "w\n")
    before = _files(accts["work"])
    shared_before = _files(real)

    # The first launch after the update (a queued prompt, a scheduled run).
    _ensure("work")
    _ensure("spare")
    assert _files(accts["work"]) == before
    assert _files(real) == shared_before
    assert not os.path.islink(accts["work"] / "projects")
    assert _states("work")["projects"] == "waiting"
    # An account with nothing of its own still shares by default.
    assert os.path.islink(accts["spare"] / "projects")
    # The switch says so: pending, not on.
    assert ph.pool_share_state("claude") == "pending"
    assert not ph.pool_share_history("claude")
    st = ph.home_status(ap.get_profile("work"))
    assert st["share_history"] is False
    assert st["share_history_state"] == "pending"
    assert st["history_waiting"] == "pool"

    # One question, on the needs-the-person list.
    cards = ph.history_cards(now=1000.0)
    assert len(cards) == 1
    c = cards[0]
    assert c["kind"] == "share_history" and c["band"] == "yours"
    assert c["headline"] == (
        "Share conversation history between your 3 Claude accounts?"
    )
    assert c["look_at"]["text"] == (
        "Moves Work's history into ~/.claude so a conversation can continue "
        "on any of them"
    )
    assert (c["yes"]["label"], c["no"]["label"]) == ("Yes", "No, keep them apart")
    assert c["_acts"]["no"] == [
        {"method": "LOCAL", "path": "dismiss", "json": {}, "if_note": False}
    ]
    from backend.web.core import decisions as D

    listed = D.build([], [], now=1000.0, cards_in=cards)
    assert [x["id"] for x in listed] == [c["id"]]
    assert ph.history_cards(now=2000.0)[0]["id"] == c["id"]  # stable

    # Yes: what the card posts.
    (step,) = c["_acts"]["yes"]
    r = _client(monkeypatch).post(step["path"], json=step["json"])
    assert r.status_code == 200, r.text
    assert os.path.islink(accts["work"] / "projects")
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"
    assert ph.pool_share_state("claude") == "on"
    assert ph.history_cards() == []


def test_two_accounts_with_history_get_one_question(tmp_path, _home):
    _real(_home)
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "projects" / "-repo" / "w.jsonl", "w\n")
    _w(accts["spare"] / "history.jsonl", '{"p":"spare"}\n')
    (c,) = ph.history_cards()
    assert c["look_at"]["text"].startswith(
        "Moves the history of Work and Spare into ~/.claude"
    )


def test_a_pool_with_nothing_to_merge_shares_by_default(tmp_path, _home):
    _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _ensure("work")
    assert os.path.islink(acct / "projects")
    assert ph.pool_share_state("claude") == "on"
    assert ph.history_cards() == []


def test_the_old_per_account_opt_in_counts_as_a_yes(tmp_path, _home):
    real = _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    ph._update_options(lambda d: d.__setitem__("share_history", {"work": True}))
    assert ph.pool_share_state("claude") == "on"
    assert ph.history_cards() == []
    _ensure("work")
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"


def test_a_folder_the_person_picked_needs_its_own_yes(tmp_path, _home, monkeypatch):
    real = _real(_home)
    accts = _accounts(tmp_path, "work", "mine", own_folder=("mine",))
    _w(accts["mine"] / "projects" / "-repo" / "m.jsonl", "m\n")
    _yes()  # the pool's yes does not cover a folder of its own
    _ensure("mine")
    assert not os.path.islink(accts["mine"] / "projects")
    assert ph.pool_share_state("claude") == "pending"
    assert ph.home_status(ap.get_profile("mine"))["history_waiting"] == "folder"
    (c,) = ph.history_cards()
    folder = str(accts["mine"])
    assert folder in c["headline"] and folder in c["look_at"]["text"]
    (step,) = c["_acts"]["yes"]
    assert step["json"] == {"profile_id": "mine", "share_history_folder": folder}

    client = _client(monkeypatch)
    r = client.post(
        step["path"],
        json={"profile_id": "mine", "share_history_folder": str(tmp_path)},
    )
    assert r.status_code == 400  # a yes for another folder is no yes
    assert not os.path.islink(accts["mine"] / "projects")
    r = client.post(step["path"], json=step["json"])
    assert r.status_code == 200, r.text
    assert os.path.islink(accts["mine"] / "projects")
    assert (real / "projects" / "-repo" / "m.jsonl").read_text() == "m\n"
    assert ph.history_cards() == []


def test_the_pool_api_says_pending(tmp_path, _home, monkeypatch):
    _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    client = _client(monkeypatch)
    pool = client.get("/api/settings/auth-profiles/pools").json()["pools"]["claude"]
    assert pool["share_history"] is False
    assert pool["share_history_state"] == "pending"
    homes = client.get("/api/connections/accounts").json()["profiles"]["work"]
    assert homes["share_history"] is False
    assert homes["share_history_state"] == "pending"


# --------------------------------------------------------------------------- #
# review 580 item 2: a move to another filesystem never loses a transcript
# --------------------------------------------------------------------------- #
def _cross_device(monkeypatch, real, log):
    """Renames (and hard links: a move never replaces, so it links then
    unlinks) from an account into the shared folder fail with EXDEV."""
    real_rename = os.rename
    real_link = os.link
    real_fsync = os.fsync
    real_unlink = os.unlink
    shared = os.path.realpath(real)
    inside = lambda p: os.path.realpath(os.path.dirname(p)).startswith(shared)

    def rename(src, dst):
        if inside(dst) and not inside(src):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_rename(src, dst)

    def link(src, dst, *a, **k):
        if inside(dst) and not inside(src):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_link(src, dst, *a, **k)

    def fsync(fd):
        log.append(("fsync", fd))
        return real_fsync(fd)

    def unlink(path, *a, **k):
        log.append(("unlink", str(path)))
        return real_unlink(path, *a, **k)

    monkeypatch.setattr(ph.os, "rename", rename)
    monkeypatch.setattr(ph.os, "link", link)
    monkeypatch.setattr(ph.os, "fsync", fsync)
    monkeypatch.setattr(ph.os, "unlink", unlink)


def _temps(root):
    return [f for _d, _s, fs in os.walk(root) for f in fs if f.startswith(".mf-move-")]


def test_across_filesystems_the_copy_is_synced_before_the_source_goes(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    big = "x" * 300_000 + "\n"
    _w(acct / "projects" / "-repo" / "w.jsonl", big)
    _w(acct / "projects" / "-other" / "o.jsonl", "o\n")
    log = []
    with pytest.MonkeyPatch.context() as mp:
        _cross_device(mp, real, log)
        _ensure("work")

    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == big
    assert (real / "projects" / "-other" / "o.jsonl").read_text() == "o\n"
    assert _states("work")["projects"] == "linked"
    assert _temps(real) == []
    # Every source was removed only after a sync of its copy.
    unlinks = [i for i, e in enumerate(log) if e[0] == "unlink"]
    assert unlinks
    for i in unlinks:
        assert any(e[0] == "fsync" for e in log[:i])


def test_across_filesystems_a_failed_copy_leaves_the_source(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")

    def full(fd):  # the disk filled up while the copy was written
        raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.MonkeyPatch.context() as mp:
        _cross_device(mp, real, [])
        mp.setattr(ph.os, "fsync", full)
        _ensure("work")
    # Nothing at the final name, no temp copy, the account's file intact.
    assert not os.path.lexists(real / "projects" / "-repo" / "w.jsonl")
    assert _temps(real) == []
    staging = acct / ("projects" + ph._MERGING)
    assert (staging / "-repo" / "w.jsonl").read_text() == "w\n"
    assert _states("work")["projects"] == "merging"
    _ensure("work")  # the next launch finishes it
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"
    assert not os.path.lexists(staging)


# --------------------------------------------------------------------------- #
# review 580 item 3 (and its follow-ups): a server started inside an
# account's session inherits that account's folder in $CLAUDE_CONFIG_DIR.
# real_home() passes over it: the person's own home is the default. Until the
# server's environment and its sessions agree on that, no history is shared.
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("picked", [False, True])
def test_history_is_not_shared_while_the_server_inherited_an_accounts_folder(
    tmp_path, _home, monkeypatch, picked
):
    real = _real(_home)
    _w(real / "skills" / "mine" / "SKILL.md", "own skill\n")
    _yes()
    accts = _accounts(tmp_path, "work", "spare", own_folder=("work",) if picked else ())
    if picked:
        _folder_yes("spare", accts["spare"])
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    # The server inherited the session's CLAUDE_CONFIG_DIR: work's folder.
    accts["work"].mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(accts["work"]))
    assert ph.real_home(ph.CLAUDE) == str(real)
    _ensure("spare")
    # Spare's surroundings come from the person's own home, never Work's.
    assert os.path.realpath(accts["spare"] / "skills") == str(real / "skills")
    assert not os.path.lexists(accts["work"] / "skills")
    # Its history stays its own: own-login sessions may still write in Work.
    assert not os.path.islink(accts["spare"] / "projects")
    assert not (real / "projects" / "-repo" / "s.jsonl").exists()
    assert not os.path.lexists(accts["work"] / "projects")
    st = ph.home_status(ap.get_profile("spare"))
    assert st["real_home"] == str(real)
    assert st["history_refusal"].startswith(
        "MindFlock was started with $CLAUDE_CONFIG_DIR set to %s, the folder of "
        "Work" % accts["work"]
    )
    assert "history is not shared until MindFlock is started without it" in (
        st["history_refusal"]
    )
    assert _states("spare")["projects"] == "refused"
    # Started without it (a plain terminal): the history joins.
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    _ensure("spare")
    assert os.path.realpath(accts["spare"] / "projects") == str(real / "projects")
    assert (real / "projects" / "-repo" / "s.jsonl").read_text() == "s\n"


def test_the_inherited_accounts_folder_leaves_the_server_at_boot(
    tmp_path, _home, monkeypatch
):
    """Finding 1 (c): own-login launches carry no home variable, so they get
    the server's environment (tmux client, plain PTY). At boot the variable
    goes, so they run in the own home; the note keeps history refused (a tmux
    server started earlier with the variable still hands it out)."""
    real = _real(_home)
    _yes()
    S.set_auth_profiles(
        [
            dict(id="work", label="Work", kind="account", provider="claude"),
            dict(id="spare", label="Spare", kind="account", provider="claude"),
            dict(id="cx", label="Cx", kind="account", provider="codex"),
        ]
    )
    accts = {n: Path(ap.account_dir(ap.get_profile(n))) for n in ("work", "spare")}
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    accts["work"].mkdir(parents=True, exist_ok=True)
    cx = Path(ap.account_dir(ap.get_profile("cx")))
    cx.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(accts["work"]))
    monkeypatch.setenv("CODEX_HOME", str(cx))
    out = ph.settle_inherited_homes()
    assert out == {"CLAUDE_CONFIG_DIR": str(accts["work"]), "CODEX_HOME": str(cx)}
    assert "CLAUDE_CONFIG_DIR" not in os.environ
    assert "CODEX_HOME" not in os.environ
    # What an own-login launch adds is unchanged (no variable either way), so
    # it now runs in the CLI's default home.
    assert ap.launch_overlay("claude", "default") == ({}, ())
    assert ph.real_home(ph.CLAUDE) == str(real)
    # History still refuses, in this process and in a child that inherits
    # the note.
    _ensure("spare")
    assert not os.path.islink(accts["spare"] / "projects")
    assert "the folder of Work" in (
        ph.home_status(ap.get_profile("spare"))["history_refusal"]
    )
    assert os.environ[ph._INHERITED_ENV % "CLAUDE_CONFIG_DIR"] == str(accts["work"])
    assert ph.settle_inherited_homes() == {}  # nothing left to take out


def test_boot_keeps_a_custom_home_and_an_unsure_one(tmp_path, _home, monkeypatch):
    _accounts(tmp_path, "work")
    custom = tmp_path / "my-claude"
    custom.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom))
    assert ph.settle_inherited_homes() == {}
    assert os.environ["CLAUDE_CONFIG_DIR"] == str(custom)
    assert ph.inherited_home(ph.CLAUDE) == ""
    # settings.json cannot be read: the folder might be an account's. It is
    # kept (never a custom home lost to a passing read error), and history
    # refuses while it lasts.
    settings = Path(S.settings_path())
    assert str(tmp_path) in str(settings)  # a scratch settings file only
    settings.write_text("{not json")
    S.invalidate()
    assert ph.settle_inherited_homes() == {}
    assert os.environ["CLAUDE_CONFIG_DIR"] == str(custom)
    assert ph.inherited_home(ph.CLAUDE) == str(custom)


def test_every_own_home_reader_agrees_with_own_home(tmp_path, _home, monkeypatch):
    """Finding 1 (b): with the inherited variable still in the environment
    (before boot settles it, or a process that never does), every reader that
    means "the own login's folder" answers what real_home() answers."""
    from backend.providers import claude as claude_mod
    from backend.providers import claude_mcp, claude_signals, claude_usage_api
    from backend.providers import codex as codex_mod
    from backend.providers import codex_usage_api

    S.set_auth_profiles(
        [
            dict(id="work", label="Work", kind="account", provider="claude"),
            dict(id="cx", label="Cx", kind="account", provider="codex"),
        ]
    )
    accts = {"work": Path(ap.account_dir(ap.get_profile("work")))}
    cx = Path(ap.account_dir(ap.get_profile("cx")))
    for d in (accts["work"], cx):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(accts["work"]))
    monkeypatch.setenv("CODEX_HOME", str(cx))
    monkeypatch.delenv("MINDFLOCK_CLAUDE_JSON")
    own_claude = str(_home / ".claude")
    own_codex = str(_home / ".codex")
    assert ph.own_home("claude") == own_claude
    assert ph.own_home("codex") == own_codex
    assert ph.own_home_env("claude") == ""
    assert claude_mod.conversation_config_dir("default") == own_claude
    assert codex_mod.conversation_config_dir("default") == own_codex
    assert claude_mcp.user_config_path() == str(_home / ".claude.json")
    assert claude_signals._default_config_dir() == own_claude
    assert codex_usage_api._codex_home() == Path(own_codex)
    seen = []
    monkeypatch.setattr(
        claude_usage_api, "_read_credentials", lambda root: seen.append(root) or ({}, 1)
    )
    monkeypatch.setattr(claude_usage_api, "_keychain_doc", lambda: None)
    claude_usage_api._token()
    assert seen == [own_claude]
    inst = types.SimpleNamespace(ProfileId="default")
    assert claude_mod.ClaudeProvider().model_default_file(inst) == os.path.join(
        own_claude, "settings.json"
    )


def test_unreadable_settings_are_unsure_not_no_accounts(tmp_path, _home, monkeypatch):
    """Finding 5: load_profiles() reads an unreadable settings.json as no
    accounts; the own-home check must not, or an inherited explicit
    config_dir is taken for the own home."""
    real = _real(_home)
    accts = _accounts(tmp_path, "work", own_folder=("work",))
    accts["work"].mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(accts["work"]))
    assert ph.real_home(ph.CLAUDE) == str(real)
    assert str(tmp_path) in str(S.settings_path())  # a scratch settings file only
    Path(S.settings_path()).write_text("{not json")
    S.invalidate()
    assert ap.load_profiles() == []  # what used to make it "no account"
    assert ap.load_profiles_checked() is None
    assert ph.real_home(ph.CLAUDE) == str(real)  # unsure: passed over
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert ph._history_home_refusal(ph.CLAUDE, str(real)) == (
        "MindFlock could not read its account list (settings.json), so history "
        "is not shared until it can."
    )
    # No settings file at all is "no accounts", not unsure.
    os.remove(S.settings_path())
    S.invalidate()
    assert ap.load_profiles_checked() == []
    assert ph._history_home_refusal(ph.CLAUDE, str(real)) == ""


def test_an_accounts_folder_matches_whatever_its_case_on_macos(
    tmp_path, _home, monkeypatch
):
    """Finding 5: macOS and Windows folders ignore case; the check compares
    the way home_guard does, and folds case on macOS too."""
    real = _real(_home)
    accts = _accounts(tmp_path, "work", own_folder=("work",))
    accts["work"].mkdir(parents=True)
    other_case = str(accts["work"]).replace("acct", "ACCT")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", other_case)
    monkeypatch.setattr(ph.sys, "platform", "darwin")
    assert ph.real_home(ph.CLAUDE) == str(real)
    monkeypatch.setattr(ph.sys, "platform", "linux")
    assert ph.real_home(ph.CLAUDE) == other_case  # case-sensitive here


def test_a_custom_home_that_is_also_an_account_is_said_plainly(
    tmp_path, _home, monkeypatch
):
    """Finding 6: $CLAUDE_CONFIG_DIR=/data/claude and an account whose
    config_dir is /data/claude. MindFlock cannot tell a session's
    inheritance from a home that is also registered as an account: it leaves
    that folder alone and says so; never a silent ok."""
    custom = tmp_path / "acct" / "data"
    custom.mkdir(parents=True)
    _w(custom / "projects" / "-repo" / "c.jsonl", "c\n")
    S.set_auth_profiles(
        [
            dict(
                id="data",
                label="Data",
                kind="account",
                provider="claude",
                config_dir=str(custom),
            ),
            dict(id="spare", label="Spare", kind="account", provider="claude"),
        ]
    )
    _yes()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom))
    # No ~/.claude at all: still not "ok, nothing to share".
    res = ph.ensure(ap.get_profile("data"))
    assert res["ok"] is False
    st = ph.home_status(ap.get_profile("data"))
    assert st["supported"] is False
    assert st["reason"] == (
        "MindFlock was started with $CLAUDE_CONFIG_DIR set to %s, the folder of "
        "Data; a server started from inside a session on an account inherits "
        "it. MindFlock leaves this folder as it is and uses ~/.claude as your "
        "own login's home. Start MindFlock without $CLAUDE_CONFIG_DIR (or "
        "remove this account if that folder is your own home) to set it up." % custom
    )
    assert sorted(os.listdir(custom)) == ["projects"]  # nothing written there
    # The other account is told why its history is not shared.
    assert "the folder of Data" in (
        ph.home_status(ap.get_profile("spare"))["history_refusal"]
    )


def test_a_home_under_the_accounts_folder_is_not_the_own_home(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "spare")["spare"]
    _w(acct / "projects" / "-repo" / "s.jsonl", "s\n")
    gone = _home / ".mindflock" / "accounts" / "removed-one"
    gone.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(gone))
    assert ph.real_home(ph.CLAUDE) == str(real)
    _ensure("spare")
    assert not os.path.lexists(gone / "projects")
    assert not os.path.islink(acct / "projects")  # history waits: inherited
    assert "the folder of an account" in (
        ph.home_status(ap.get_profile("spare"))["history_refusal"]
    )


def test_a_home_nested_in_an_accounts_picked_folder_is_not_the_own_home(
    tmp_path, _home, monkeypatch
):
    """Follow-up item 2: not only the exact folder, anything inside an
    account's explicit ``config_dir`` too."""
    real = _real(_home)
    accts = _accounts(tmp_path, "work", own_folder=("work",))
    inner = accts["work"] / "nested" / "deeper"
    inner.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(inner))
    assert ph.real_home(ph.CLAUDE) == str(real)
    # The own login's side of a carry, and the MCP servers' source, follow.
    assert ph._account_home(ph.CLAUDE, "") == str(real)
    monkeypatch.delenv("MINDFLOCK_CLAUDE_JSON")
    assert ph._claude_state_source() == str(_home / ".claude.json")
    # Codex alike.
    cx = _accounts(tmp_path, "cx", provider="codex", own_folder=("cx",))["cx"]
    cx.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CODEX_HOME", str(cx))
    assert ph.real_home(ph.CODEX) == str(_home / ".codex")


def test_a_custom_home_that_is_no_accounts_folder_is_kept(tmp_path, _home, monkeypatch):
    _accounts(tmp_path, "work", own_folder=("work",))
    custom = tmp_path / "my-claude"
    custom.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom))
    assert ph.real_home(ph.CLAUDE) == str(custom)
    monkeypatch.delenv("MINDFLOCK_CLAUDE_JSON")
    assert ph._claude_state_source() == str(custom / ".claude.json")
    # A home that HOLDS an account's folder is still the person's own.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert ph.real_home(ph.CLAUDE) == str(tmp_path)


def test_a_default_home_that_is_an_accounts_folder_shares_nothing(
    tmp_path, _home, monkeypatch
):
    """An account whose picked folder IS ~/.claude: the others are never
    merged into it (``_history_home_refusal``)."""
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "spare")
    S.set_auth_profiles(
        [
            dict(id="own", kind="account", provider="claude", config_dir=str(real)),
            dict(id="spare", kind="account", provider="claude"),
        ]
    )
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    _ensure("spare")
    assert not os.path.islink(accts["spare"] / "projects")
    assert ph.home_status(ap.get_profile("spare"))["history_refusal"] == (
        "~/.claude is the folder of own, not your own login: history is not "
        "shared from there."
    )


# --------------------------------------------------------------------------- #
# review 580 item 4: off keeps what the account's sessions need
# --------------------------------------------------------------------------- #
def test_off_copies_back_the_conversations_its_sessions_resume(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _ensure("work")
    assert os.path.islink(acct / "projects")
    work = tmp_path / "wt" / "repo"
    slug = "".join(c if c.isalnum() else "-" for c in str(work))
    # Started on work while shared: it lives only in the shared folder.
    _w(acct / "projects" / slug / (SID + ".jsonl"), "t1\nt2\n")
    _w(real / "projects" / slug / "someone-else.jsonl", "private\n")
    session = {"title": "w1", "tmux": "mf_w1", "workdir": str(work)}
    monkeypatch.setattr(ph, "_session_source", lambda pid: [session])
    monkeypatch.setattr(ph, "_agent_source", lambda: [session])
    monkeypatch.setattr(ph, "_launch_profile", lambda name: "work")
    monkeypatch.setattr(
        ph, "_thread_ids", lambda tm, pid: [SID] if tm == "mf_w1" else []
    )
    live = {"mf_w1": True}
    monkeypatch.setattr(ph, "_session_live", lambda name: live[name])

    # Its agent is running: the link stays until it is not.
    ph.set_pool_share_history("claude", False)
    assert os.path.islink(acct / "projects")
    assert _states("work")["projects"] == "busy"

    live["mf_w1"] = False
    _ensure("work")
    assert not os.path.islink(acct / "projects")
    mine = acct / "projects" / slug / (SID + ".jsonl")
    assert mine.read_text() == "t1\nt2\n"
    assert not (acct / "projects" / slug / "someone-else.jsonl").exists()
    assert (real / "projects" / slug / (SID + ".jsonl")).read_text() == "t1\nt2\n"


# --------------------------------------------------------------------------- #
# review 580 item 5: one merge at a time across processes; a stuck merge shows
# --------------------------------------------------------------------------- #
def test_a_merge_in_another_process_is_waited_for(tmp_path, _home):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    fd = os.open(str(tmp_path / "opts.json") + ".history-lock", os.O_RDWR | os.O_CREAT)
    compat.flock(fd, compat.LOCK_EX)
    try:
        # A person's switch waits for it (a launch does not: second read
        # m7, test_a_launch_does_not_wait_for_another_merge).
        t = threading.Thread(
            target=ph.ensure, args=(ap.get_profile("work"),), kwargs={"person": True}
        )
        t.start()
        time.sleep(0.3)
        assert t.is_alive()  # waiting on the other process's merge
        assert not (real / "projects" / "-repo" / "w.jsonl").exists()
    finally:
        compat.flock(fd, compat.LOCK_UN)
        os.close(fd)
    t.join(5)
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"


def test_a_stuck_merge_is_shown_not_called_own(tmp_path, _home):
    _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / ("projects" + ph._MERGING) / "-repo" / "left.jsonl", "l\n")
    _w(acct / "projects" / "-repo" / "new.jsonl", "n\n")
    assert _states("work")["projects"] == "stuck"
    before = _files(acct / "projects"), _files(acct / ("projects" + ph._MERGING))
    _ensure("work")
    after = _files(acct / "projects"), _files(acct / ("projects" + ph._MERGING))
    assert after == before  # a person looks: nothing is guessed
    assert not os.path.islink(acct / "projects")
    assert _states("work")["projects"] == "stuck"


# --------------------------------------------------------------------------- #
# Second read of 580, M2: "is an agent writing under this account" is decided
# by what each live agent process was LAUNCHED as, not by the account its
# session's setting names today.
# --------------------------------------------------------------------------- #
def _agents(monkeypatch, launched, live=None):
    """Agents ``{tmux name: launch record}`` (None = no record), all live
    unless ``live`` says otherwise."""
    monkeypatch.setattr(
        ph, "_agent_source", lambda: [{"title": t, "tmux": t} for t in launched]
    )
    monkeypatch.setattr(ph, "_launch_profile", lambda name: launched.get(name))
    live = live if live is not None else {}
    monkeypatch.setattr(ph, "_session_live", lambda name: live.get(name, True))


def test_an_agent_launched_on_an_account_holds_it_after_its_setting_moved(
    tmp_path, _home, monkeypatch
):
    """S was launched on Work (it followed the default); the default is now
    Spare, so S's setting resolves to Spare, but its process still writes
    under Work's folder until it is relaunched."""
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    t = _w(accts["work"] / "projects" / "-repo" / "live.jsonl", "a\n")
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    # What the session's setting says today: Spare. Nothing asks it.
    monkeypatch.setattr(
        ph,
        "_session_source",
        lambda pid: [{"title": "S", "tmux": "mf_S"}] * (pid == "spare"),
    )
    _agents(monkeypatch, {"mf_S": "work"})
    _ensure("work")
    assert not os.path.islink(accts["work"] / "projects")  # not under a writer
    assert t.read_text() == "a\n"
    assert _states("work")["projects"] == "busy"
    _ensure("spare")  # nothing launched on Spare runs: it joins
    assert os.path.islink(accts["spare"] / "projects")
    assert (real / "projects" / "-repo" / "s.jsonl").read_text() == "s\n"


def test_a_live_agent_with_no_launch_record_holds_every_account(
    tmp_path, _home, monkeypatch
):
    _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    for n, d in accts.items():
        _w(d / "projects" / "-repo" / (n + ".jsonl"), n + "\n")
    _agents(monkeypatch, {"mf_old": None})  # launched before records existed
    for n in accts:
        _ensure(n)
        assert not os.path.islink(accts[n] / "projects")
        assert _states(n)["projects"] == "busy"
    assert "cannot tell" in ph._busy_reason("work")
    # Its process is gone: nothing holds either account any more.
    _agents(monkeypatch, {"mf_old": None}, live={"mf_old": False})
    for n in accts:
        _ensure(n)
        assert os.path.islink(accts[n] / "projects")


def test_an_agent_on_the_own_login_holds_no_account(tmp_path, _home, monkeypatch):
    """Launched on the ambient login (record ``id:``) it writes the shared
    folder itself, never an account's: the account may join."""
    _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    _agents(monkeypatch, {"mf_own": "", "mf_spare": "spare"})
    _ensure("work")
    assert os.path.islink(acct / "projects")


def test_an_unanswered_probe_counts_as_live(monkeypatch):
    from backend.web.core import agent_sessions as _as

    monkeypatch.setattr(
        _as, "session_probe", lambda name, timeout=10: _as.PROBE_UNKNOWN
    )
    assert REAL_SESSION_LIVE("mf_x") is True
    monkeypatch.setattr(_as, "session_probe", lambda name, timeout=10: _as.PROBE_GONE)
    assert REAL_SESSION_LIVE("mf_x") is False


def test_the_launch_record_is_read_from_the_tmux_session(monkeypatch):
    import subprocess

    from backend.session import mux

    calls = []

    def run(argv, **kw):
        calls.append(argv)
        out, rc = answers[argv[3]]
        return subprocess.CompletedProcess(argv, rc, out, b"")

    answers = {
        "=mf_a:": (b"id:work\n", 0),
        "=mf_b:": (b"id:\n", 0),
        "=mf_c:": (b"", 0),  # no record
        "=mf_d:": (b"", 1),  # tmux did not answer
    }
    monkeypatch.setattr(mux, "run", run)
    assert REAL_LAUNCH_PROFILE("mf_a") == "work"
    assert REAL_LAUNCH_PROFILE("mf_b") == ""
    assert REAL_LAUNCH_PROFILE("mf_c") is None
    assert REAL_LAUNCH_PROFILE("mf_d") is None
    assert REAL_LAUNCH_PROFILE("") is None
    assert calls[0] == [
        "tmux",
        "show-options",
        "-t",
        "=mf_a:",
        "-qv",
        ap.LAUNCH_RECORD_OPTION,
    ]

    def boom(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 5)

    monkeypatch.setattr(mux, "run", boom)
    assert REAL_LAUNCH_PROFILE("mf_a") is None


def test_every_agent_is_asked_whatever_its_setting(monkeypatch):
    class Inst:
        def __init__(self, pin, name):
            self.ProfileId = pin
            self._tmux_session = types.SimpleNamespace(sanitized_name=name)

    engine = types.SimpleNamespace(
        instances={"a": Inst("work", "mf_a"), "b": Inst("", "mf_b")}
    )
    monkeypatch.setitem(
        sys.modules, "backend.web.server", types.SimpleNamespace(ENGINE=engine)
    )
    monkeypatch.setitem(
        sys.modules,
        "backend.web.addons.assistant",
        types.SimpleNamespace(ASSIST_TMUX="mf_assistant"),
    )
    login = {"title": "the sign-in for Work", "tmux": "mindflock_login_claude_work"}
    monkeypatch.setattr(ph, "_login_source", lambda: [login])
    assert ph._engine_agents() == [
        {"title": "a", "tmux": "mf_a"},
        {"title": "b", "tmux": "mf_b"},
        {"title": "Assistant", "tmux": "mf_assistant"},
        login,
    ]
    monkeypatch.setitem(sys.modules, "backend.web.server", types.SimpleNamespace())
    assert ph._engine_agents() is None


def test_launch_records_name_what_the_process_got():
    assert ap.launch_record({ap.PROFILE_ID_ENV: "work", "X": "1"}) == (
        ap.LAUNCH_RECORD_OPTION,
        "id:work",
    )
    assert ap.launch_record({}) == (ap.LAUNCH_RECORD_OPTION, "id:")
    assert ap.launched_as("id:work") == "work"
    assert ap.launched_as("id:") == ""
    assert ap.launched_as("") is None and ap.launched_as("work") is None


# --------------------------------------------------------------------------- #
# m3: turning sharing off never loses the copies when one fails
# --------------------------------------------------------------------------- #
def test_off_with_a_copy_that_fails_keeps_the_link_and_finishes_later(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-a" / "one.jsonl", "1\n")
    _w(acct / "projects" / "-b" / "two.jsonl", "2\n")
    _ensure("work")
    assert os.path.islink(acct / "projects")

    def full(*a, **k):  # the disk filled up mid-copy
        raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ph.shutil, "copy2", full)
        mp.setattr(ph.shutil, "copyfileobj", full)
        res = ph.set_pool_share_history("claude", False)
    assert not res["work"]["ok"]
    assert os.path.islink(acct / "projects")  # nothing taken away yet
    # The next launch makes every copy, then swaps the link out.
    _ensure("work")
    assert not os.path.islink(acct / "projects")
    assert (acct / "projects" / "-a" / "one.jsonl").read_text() == "1\n"
    assert (acct / "projects" / "-b" / "two.jsonl").read_text() == "2\n"
    assert not os.path.lexists(str(acct / "projects") + ph._UNSHARING)
    assert (real / "projects" / "-a" / "one.jsonl").read_text() == "1\n"


# --------------------------------------------------------------------------- #
# m4: the account's own prompt history comes back when sharing goes off
# --------------------------------------------------------------------------- #
def test_off_gives_back_the_accounts_own_prompt_history(tmp_path, _home):
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    _w(accts["work"] / "history.jsonl", '{"p":"work-1"}\n{"p":"work-2"}\n')
    _ensure("work")
    _ensure("spare")
    assert os.path.islink(accts["work"] / "history.jsonl")
    assert '"work-1"' in (real / "history.jsonl").read_text()
    shared_before = (real / "history.jsonl").read_text()

    ph.set_pool_share_history("claude", False)
    mine = accts["work"] / "history.jsonl"
    assert not os.path.islink(mine)
    assert mine.read_text() == '{"p":"work-1"}\n{"p":"work-2"}\n'
    assert not os.path.lexists(accts["spare"] / "history.jsonl")  # had none
    assert (real / "history.jsonl").read_text() == shared_before
    assert not os.path.lexists(accts["work"] / ph.OWN_PROMPTS_NAME)


# --------------------------------------------------------------------------- #
# m5: a merge that stopped before its link, then sharing off
# --------------------------------------------------------------------------- #
def test_off_puts_back_history_a_stopped_merge_left_aside(tmp_path, _home):
    _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    # Renamed aside, then the process died before the link was made.
    _w(acct / ("projects" + ph._MERGING) / "-repo" / "mine.jsonl", "m\n")
    ph.set_pool_share_history("claude", False)
    assert (acct / "projects" / "-repo" / "mine.jsonl").read_text() == "m\n"
    assert not os.path.lexists(str(acct / "projects") + ph._MERGING)
    assert _states("work")["projects"] == "own"


# --------------------------------------------------------------------------- #
# m6: a move never replaces a file that is already there
# --------------------------------------------------------------------------- #
def test_a_move_never_replaces_a_file_that_appeared(tmp_path):
    src = _w(tmp_path / "a" / "x.jsonl", "mine\n")
    dst = _w(tmp_path / "b" / "x.jsonl", "theirs\n")
    with pytest.raises(FileExistsError):
        ph._move(str(src), str(dst))
    assert dst.read_text() == "theirs\n" and src.read_text() == "mine\n"
    free = tmp_path / "b" / "y.jsonl"
    ph._move(str(src), str(free))
    assert free.read_text() == "mine\n" and not src.exists()


def test_a_merge_keeps_aside_a_file_that_appeared_meanwhile(
    tmp_path, _home, monkeypatch
):
    """A transcript written into the shared folder between the check and
    the move is not overwritten: the account's file stays for the next run,
    which keeps it aside."""
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "race.jsonl", "account\n")
    target = real / "projects" / "-repo" / "race.jsonl"
    real_move = ph._move

    def move(src, dst):
        if dst == str(target):
            _w(target, "appeared\n")  # a live writer got there first
        return real_move(src, dst)

    monkeypatch.setattr(ph, "_move", move)
    _ensure("work")
    assert target.read_text() == "appeared\n"
    monkeypatch.setattr(ph, "_move", real_move)
    _ensure("work")  # finishes the stopped merge
    assert target.read_text() == "appeared\n"
    kept = acct / ph.KEPT_NAME / "projects" / "-repo" / "race.jsonl"
    assert kept.read_text() == "account\n"


# --------------------------------------------------------------------------- #
# m7: a launch never stalls behind another account's long merge
# --------------------------------------------------------------------------- #
def test_a_launch_does_not_wait_for_another_merge(tmp_path, _home, monkeypatch):
    real = _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    monkeypatch.setattr(ph, "LAUNCH_HISTORY_WAIT", 0.2)
    fd = os.open(str(tmp_path / "opts.json") + ".history-lock", os.O_RDWR | os.O_CREAT)
    compat.flock(fd, compat.LOCK_EX)  # another process is merging
    try:
        t0 = time.monotonic()
        res = ph.ensure(ap.get_profile("work"))
        assert time.monotonic() - t0 < 3
        assert res["ok"] and res.get("history") == "later"
        assert not os.path.islink(acct / "projects")  # nothing moved
    finally:
        compat.flock(fd, compat.LOCK_UN)
        os.close(fd)
    _ensure("work")  # the next launch does it
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"


def test_a_busy_answer_is_reused_briefly(tmp_path, _home, monkeypatch):
    _real(_home)
    _yes()
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    probes = []
    monkeypatch.setattr(ph, "BUSY_KEEP", 30.0)
    monkeypatch.setattr(
        ph,
        "_agent_source",
        lambda: probes.append(1) or [{"title": "S", "tmux": "mf_S"}],
    )
    monkeypatch.setattr(ph, "_launch_profile", lambda name: "work")
    monkeypatch.setattr(ph, "_session_live", lambda name: True)
    _ensure("work")
    _ensure("work")
    assert len(probes) == 1  # the second launch reused the busy answer
    # A person's switch always looks again.
    ph.set_pool_share_history("claude", True)
    assert len(probes) == 2


# --------------------------------------------------------------------------- #
# m8: what a run did is recorded even when a later step fails
# --------------------------------------------------------------------------- #
def test_a_failing_history_step_still_records_the_other_steps(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    (real / "keybindings.json").write_text('{"bindings": []}')
    acct = _accounts(tmp_path, "work")["work"]

    def broken(*a, **k):
        raise RuntimeError("history step broke")

    monkeypatch.setattr(ph, "_ensure_histories", broken)
    res = ph.ensure(ap.get_profile("work"))
    assert not res["ok"] and "history step broke" in res["reason"]
    assert (acct / "keybindings.json").read_text() == '{"bindings": []}'
    state = json.loads((acct / ph.STATE_NAME).read_text())
    assert state["synced"]["keybindings.json"]


# --------------------------------------------------------------------------- #
# m9: folders a merge creates in the real home are private
# --------------------------------------------------------------------------- #
def test_folders_a_merge_creates_are_private(tmp_path, _home):
    old = os.umask(0o022)
    try:
        real = _home / ".claude"
        _cred(real, "rt-own")  # a home with no history folders yet
        _yes()
        acct = _accounts(tmp_path, "work")["work"]
        _w(acct / "projects" / "-new" / "deep" / "w.jsonl", "w\n")
        _ensure("work")
    finally:
        os.umask(old)
    for d in (
        real / "projects",
        real / "projects" / "-new",
        real / "projects" / "-new" / "deep",
    ):
        assert (d.stat().st_mode & 0o777) == 0o700, d


# --------------------------------------------------------------------------- #
# Follow-up to 580, item 1: a Yes while sessions hold the account says who
# holds it up, and a periodic sweep finishes the merge once they let go.
# --------------------------------------------------------------------------- #
def _holders(monkeypatch, sessions, live):
    """Agents ``{title: launch record}`` (None = no record, as for every
    session alive at an update); ``live`` says which processes are there."""
    monkeypatch.setattr(
        ph, "_agent_source", lambda: [{"title": t, "tmux": "mf_" + t} for t in sessions]
    )
    monkeypatch.setattr(ph, "_launch_profile", lambda name: sessions.get(name[3:]))
    monkeypatch.setattr(ph, "_session_live", lambda name: live.get(name[3:], False))


def test_a_yes_held_up_by_old_sessions_says_who_and_the_sweep_finishes_it(
    tmp_path, _home, monkeypatch
):
    from backend.web.addons import connections
    from backend.web.core import history_sweep

    real = _real(_home)
    acct = _accounts(tmp_path, "work")["work"]
    _w(acct / "projects" / "-repo" / "w.jsonl", "w\n")
    assert ph.pool_share_state("claude") == "pending"
    live = {"api-auth": True, "flaky-ci": True}
    _holders(monkeypatch, {"api-auth": None, "flaky-ci": None}, live)

    res = connections.save_account_homes({"agent": "claude", "share_history": True})
    body = json.loads(res.body)
    why = body["history_busy"]["work"]
    assert why.startswith("Waits for api-auth and flaky-ci to close or restart")
    assert "Work's history waits for api-auth and flaky-ci" in body["warning"]
    assert "tries again every minute" in body["warning"]
    st = body["profiles"]["work"]
    assert st["history_busy"] == why
    assert {e["state"] for e in st["entries"] if e["name"] == "projects"} == {"busy"}
    assert not os.path.islink(acct / "projects")  # nothing moved under them

    # The sweep while they still run: probes again, moves nothing.
    assert history_sweep.pass_once()["work"]["history"] == "busy"
    assert not os.path.islink(acct / "projects")
    # api-auth restarted (its new launch is on the own login), flaky-ci closed.
    _holders(monkeypatch, {"api-auth": ""}, {"api-auth": True})
    out = history_sweep.pass_once()
    assert out["work"]["ok"] and "projects" in out["work"]["changed"]
    assert os.path.realpath(acct / "projects") == str(real / "projects")
    assert (real / "projects" / "-repo" / "w.jsonl").read_text() == "w\n"
    assert ph.home_status(ap.get_profile("work"))["history_busy"] == ""
    assert history_sweep.pass_once() == {}  # nothing waits any more


def test_the_sweep_asks_no_session_when_nothing_waits(tmp_path, _home, monkeypatch):
    _real(_home)
    _accounts(tmp_path, "work", "spare")
    _ensure("work")
    _ensure("spare")
    monkeypatch.setattr(
        ph, "_agent_source", lambda: pytest.fail("no probe when nothing waits")
    )
    assert ph.busy_accounts() == []
    assert ph.retry_busy_histories() == {}


def test_the_busy_reason_names_the_holders_in_plain_words(monkeypatch):
    _holders(
        monkeypatch,
        {"a": "work", "b": "work", "c": None, "d": "work", "e": "spare"},
        {"a": True, "b": True, "c": True, "d": True, "e": True},
    )
    why = ph._probe_busy("work")
    assert why.startswith("Waits for a, b, d and 1 more to close or restart")
    assert "cannot tell which account c was started on" in why
    _holders(monkeypatch, {"e": "spare"}, {"e": True})
    assert ph._probe_busy("work") == ""
    monkeypatch.setattr(ph, "_agent_source", lambda: None)
    assert ph._probe_busy("work").startswith("Waits for a start from the server")


def test_the_sweep_loop_survives_a_failing_pass_and_a_quiet_one_does_nothing(
    tmp_path, _home, monkeypatch
):
    """The loop body itself: a pass that raises does not end the loop, and a
    pass with nothing pending asks tmux nothing and writes nothing."""
    import asyncio
    import subprocess

    from backend.session import mux
    from backend.web.core import history_sweep

    _real(_home)
    _accounts(tmp_path, "work", "spare")
    _ensure("work")
    _ensure("spare")
    assert history_sweep.enabled() is False  # ENGINE is real under pytest

    def no_tmux(*a, **k):
        raise AssertionError("no tmux call when nothing waits")

    monkeypatch.setattr(mux, "run", no_tmux)
    monkeypatch.setattr(subprocess, "run", no_tmux)
    monkeypatch.setattr(ph, "_agent_source", no_tmux)
    monkeypatch.setattr(ph, "_session_live", no_tmux)
    monkeypatch.setattr(
        ph, "_write_json", lambda *a, **k: pytest.fail("no write when nothing waits")
    )
    monkeypatch.setattr(
        ph, "_update_options", lambda *a, **k: pytest.fail("no options write")
    )
    monkeypatch.setattr(history_sweep, "INTERVAL_S", 0.0)
    results = []

    class Srv:
        calls = 0

        async def _in_bg_pool(self, fn):
            Srv.calls += 1
            if Srv.calls == 1:
                raise RuntimeError("a pass that fails")
            results.append(fn())
            if Srv.calls >= 3:
                raise asyncio.CancelledError()

    async def run():
        with pytest.raises(asyncio.CancelledError):
            await history_sweep.run_loop(Srv(), first_delay=0)

    asyncio.run(run())
    assert Srv.calls == 3  # the failing first pass did not end the loop
    assert results == [{}, {}]


# --------------------------------------------------------------------------- #
# Follow-up to 580, item 4: a sign-in window runs a CLI in the account's
# folder: it carries the launch record and holds that account.
# --------------------------------------------------------------------------- #
class _Mux:
    """A fake tmux for provider_login: records argv, answers list-sessions."""

    def __init__(self, sessions="", rc=0, err=b""):
        self.calls = []
        self.sessions, self.rc, self.err = sessions, rc, err

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        out = self.sessions.encode() if argv[1] == "list-sessions" else b""
        return types.SimpleNamespace(
            returncode=self.rc if argv[1] == "list-sessions" else 0,
            stdout=out,
            stderr=self.err,
        )


def test_a_sign_in_window_carries_the_launch_record(tmp_path, _home, monkeypatch):
    from backend.web.core import provider_login as pl

    _accounts(tmp_path, "work")
    fake = _Mux()
    monkeypatch.setattr(pl.mux, "run", fake)
    monkeypatch.setattr(pl, "_have_tmux", lambda: True)
    monkeypatch.setattr(pl, "ensure_command_session", lambda s, c: None)
    session, err = pl.ensure_login_session("claude", "work")
    assert err is None
    assert [
        "tmux",
        "set-option",
        "-t",
        "=%s:" % session,
        ap.LAUNCH_RECORD_OPTION,
        "id:work",
    ] in fake.calls
    # The CLI's own login: the record says so (it holds no account).
    fake.calls.clear()
    session, err = pl.ensure_login_session("claude")
    assert err is None
    assert fake.calls[-1][-2:] == [ap.LAUNCH_RECORD_OPTION, "id:"]


def test_open_sign_in_windows_are_listed_as_holders(tmp_path, _home, monkeypatch):
    from backend.web.core import provider_login as pl

    _accounts(tmp_path, "work")
    monkeypatch.setattr(pl, "_have_tmux", lambda: True)
    fake = _Mux("mindflock_login_claude_work\nmindflock_login_gh\nmf_other\n")
    monkeypatch.setattr(pl.mux, "run", fake)
    # gh's sign-in writes under no CLI home: not a holder.
    assert pl.live_logins() == [
        {"title": "the sign-in for Work", "tmux": "mindflock_login_claude_work"}
    ]
    monkeypatch.setattr(
        pl.mux, "run", _Mux(rc=1, err=b"no server running on /tmp/tmux-1/default")
    )
    assert pl.live_logins() == []
    # tmux answered something else: cannot tell, so it holds every account.
    monkeypatch.setattr(pl.mux, "run", _Mux(rc=1, err=b"server exited unexpectedly"))
    assert pl.live_logins() == [{"title": "a sign-in window", "tmux": ""}]


def test_a_sign_in_window_holds_its_account_in_the_busy_check(
    tmp_path, _home, monkeypatch
):
    real = _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare")
    for n, d in accts.items():
        _w(d / "projects" / "-repo" / (n + ".jsonl"), n + "\n")
    # A server with no sessions, and the sign-in for Work open.
    monkeypatch.setattr(ph, "_agent_source", REAL_ENGINE_AGENTS)
    monkeypatch.setitem(
        sys.modules,
        "backend.web.server",
        types.SimpleNamespace(ENGINE=types.SimpleNamespace(instances={})),
    )
    monkeypatch.setitem(
        sys.modules, "backend.web.addons.assistant", types.ModuleType("a")
    )
    login = "mindflock_login_claude_work"
    monkeypatch.setattr(
        ph,
        "_login_source",
        lambda: [{"title": "the sign-in for Work", "tmux": login}],
    )
    monkeypatch.setattr(ph, "_session_live", lambda name: name == login)
    monkeypatch.setattr(ph, "_launch_profile", lambda name: "work")
    assert ph.ensure(ap.get_profile("work"))["reason"] == (
        "Waits for the sign-in for Work to close or restart"
    )
    assert not os.path.islink(accts["work"] / "projects")
    _ensure("spare")  # the sign-in holds Work only
    assert os.path.realpath(accts["spare"] / "projects") == str(real / "projects")


def test_a_sign_in_without_tmux_holds_its_account(tmp_path, _home, monkeypatch):
    from backend.web.core import provider_login as pl
    from backend.web.core import pty_run

    _accounts(tmp_path, "work")
    monkeypatch.setattr(pl, "_have_tmux", lambda: False)
    monkeypatch.setattr(pl, "ensure_command_session", lambda s, c: None)
    monkeypatch.setattr(pl, "_PTY_LOGINS", {})
    session, _err = pl.ensure_login_session("claude", "work")
    alive = types.SimpleNamespace(alive=lambda: True)
    monkeypatch.setattr(pty_run, "get", lambda name: alive if name == session else None)
    assert pl.live_logins() == [
        {"title": "the sign-in for Work", "tmux": "", "ran_as": "work"}
    ]
    monkeypatch.setattr(ph, "_agent_source", pl.live_logins)
    monkeypatch.setattr(ph, "_session_live", lambda name: pytest.fail("no tmux to ask"))
    assert ph._probe_busy("work").startswith("Waits for the sign-in for Work")
    assert ph._probe_busy("spare") == ""
    monkeypatch.setattr(pty_run, "get", lambda name: None)  # it closed
    assert pl.live_logins() == []


def test_a_sign_in_left_on_its_shell_holds_nothing(tmp_path, _home, monkeypatch):
    """Finding 4: after the login the pane drops to a shell and stays. It
    counts as a holder only while a program besides the shell runs in it
    (the sign-in CLI, or the CLI started again there to check the login)."""
    from backend.web.core import agent_state
    from backend.web.core import provider_login as pl

    _accounts(tmp_path, "work")
    monkeypatch.setattr(pl, "_have_tmux", lambda: True)
    tree = {"123": False}
    monkeypatch.setattr(
        agent_state, "_pane_has_agent_process", lambda pid: tree[str(pid)]
    )
    name = "mindflock_login_claude_work"
    holder = [{"title": "the sign-in for Work", "tmux": name}]
    # The sign-in CLI in the foreground: a holder.
    monkeypatch.setattr(pl.mux, "run", _Mux("%s\tclaude\t123\n" % name))
    assert pl.live_logins() == holder
    # The login returned; only the shell is left: nothing held.
    monkeypatch.setattr(pl.mux, "run", _Mux("%s\tzsh\t123\n" % name))
    assert pl.live_logins() == []
    # The shell's foreground, but a CLI still runs under it: a holder.
    tree["123"] = True
    assert pl.live_logins() == holder
    # tmux named no pane: unsure, a holder.
    monkeypatch.setattr(pl.mux, "run", _Mux("%s\t\t\n" % name))
    assert pl.live_logins() == holder


def test_a_plain_pty_sign_in_left_on_its_shell_holds_nothing(
    tmp_path, _home, monkeypatch
):
    from backend.web.core import agent_state
    from backend.web.core import provider_login as pl
    from backend.web.core import pty_run

    _accounts(tmp_path, "work")
    monkeypatch.setattr(pl, "_have_tmux", lambda: False)
    monkeypatch.setattr(pl, "ensure_command_session", lambda s, c: None)
    monkeypatch.setattr(pl, "_PTY_LOGINS", {})
    session, _err = pl.ensure_login_session("claude", "work")
    run = types.SimpleNamespace(alive=lambda: True, proc=types.SimpleNamespace(pid=77))
    monkeypatch.setattr(pty_run, "get", lambda name: run if name == session else None)
    tree = {77: True}
    monkeypatch.setattr(agent_state, "_pane_has_agent_process", lambda pid: tree[pid])
    assert [e["title"] for e in pl.live_logins()] == ["the sign-in for Work"]
    tree[77] = False  # the login returned to the shell
    assert pl.live_logins() == []
