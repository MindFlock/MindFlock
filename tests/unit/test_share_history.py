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

OLD = 1_000_000_000  # an mtime long ago: no session is writing to the file
SID = "11111111-2222-4333-8444-555555555555"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.delenv(ph._OFF_ENV, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(home / ".claude.json"))
    monkeypatch.setenv("MINDFLOCK_HOME", str(home / ".mindflock"))
    # No MindFlock session runs on any account unless a test says so.
    monkeypatch.setattr(ph, "_session_source", lambda pid: [], raising=False)
    monkeypatch.setattr(ph, "_session_live", lambda name: False, raising=False)
    getattr(ph, "_asked_since", {}).clear()
    S.invalidate()
    yield home
    S.invalidate()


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
    seen = []
    monkeypatch.setattr(
        ph,
        "_session_source",
        lambda pid: seen.append(pid)
        or [{"title": "w1", "tmux": "mf_w1", "workdir": ""}],
    )
    live = {"mf_w1": True}
    monkeypatch.setattr(ph, "_session_live", lambda name: live.get(name, True))
    _ensure("work")
    assert seen == ["work"]
    assert not os.path.islink(acct / "projects")  # not moved under a writer
    assert t.read_text() == "a\n"
    assert _states("work")["projects"] == "busy"
    # Cannot see the sessions (no engine in this process): waits too.
    monkeypatch.setattr(ph, "_session_source", lambda pid: None)
    _ensure("work")
    assert not os.path.islink(acct / "projects")
    # Its process is gone (asleep, or closed): the next launch merges.
    monkeypatch.setattr(
        ph, "_session_source", lambda pid: [{"title": "w1", "tmux": "mf_w1"}]
    )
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
    # Only the switch changed: no pool fields were written to settings.
    assert not (S.load_settings().auth_profiles.pools or {}).get("claude")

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
    assert (c["yes"]["label"], c["no"]["label"]) == ("Yes", "Not now")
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
    """Renames from an account into the shared folder fail with EXDEV."""
    real_rename = os.rename
    real_fsync = os.fsync
    real_unlink = os.unlink
    shared = os.path.realpath(real)

    def rename(src, dst):
        inside = lambda p: os.path.realpath(os.path.dirname(p)).startswith(shared)
        if inside(dst) and not inside(src):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_rename(src, dst)

    def fsync(fd):
        log.append(("fsync", fd))
        return real_fsync(fd)

    def unlink(path, *a, **k):
        log.append(("unlink", str(path)))
        return real_unlink(path, *a, **k)

    monkeypatch.setattr(ph.os, "rename", rename)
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
# review 580 item 3: a server started inside an account's session
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("picked", [False, True])
def test_history_never_merges_into_another_accounts_folder(
    tmp_path, _home, monkeypatch, picked
):
    _real(_home)
    _yes()
    accts = _accounts(tmp_path, "work", "spare", own_folder=("work",) if picked else ())
    if picked:
        _folder_yes("spare", accts["spare"])
    _w(accts["spare"] / "projects" / "-repo" / "s.jsonl", "s\n")
    # The server inherited the session's CLAUDE_CONFIG_DIR: work's folder.
    accts["work"].mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(accts["work"]))
    before = _files(accts["spare"])
    _ensure("spare")
    assert _files(accts["spare"]) == before
    assert not os.path.islink(accts["spare"] / "projects")
    assert not os.path.lexists(accts["work"] / "projects")
    st = ph.home_status(ap.get_profile("spare"))
    assert "CLAUDE_CONFIG_DIR" in st["history_refusal"]
    assert _states("spare")["projects"] == "refused"
    assert ph.history_cards() == []


def test_a_home_under_the_accounts_folder_is_refused(tmp_path, _home, monkeypatch):
    _real(_home)
    _yes()
    acct = _accounts(tmp_path, "spare")["spare"]
    _w(acct / "projects" / "-repo" / "s.jsonl", "s\n")
    gone = _home / ".mindflock" / "accounts" / "removed-one"
    gone.mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(gone))
    _ensure("spare")
    assert not os.path.islink(acct / "projects")
    assert not os.path.lexists(gone / "projects")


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
        t = threading.Thread(target=_ensure, args=("work",))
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
