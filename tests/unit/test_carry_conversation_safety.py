"""The carried conversation's safety on the TARGET (lead's review of #584,
items 5, 12 and 13; docs/placement.md "The conversation").

What is pinned:

- **A crash at any step of a placement** leaves, at that moment, either the
  old file or the new one at each destination — never neither — and the
  next start (or the next abort) puts the old files back from the plan
  saved before the first change, with nothing left over (item 5);
- **only the move's sender's transfer** is used or removed, compared the
  way an abort's discard compares it (item 12);
- **a conversation transfer is private** in the inbox from its first byte
  (0600 files, 0700 folders, never opened up at finish), ordinary
  transfers keep their modes, and a placed file takes the mode the CLI
  gives its own files there (item 12);
- **no agent is named in the web core's carry**: each provider says
  whether it carries (``device_carry``) (item 13).

Scratch homes only (tmp_path); no real CLI, no network.
"""

from __future__ import annotations

import json
import os
import stat
from types import SimpleNamespace

import pytest

from backend.providers import claude as C
from backend.providers import codex as X
from backend.providers import thread_markers as TM
from backend.session import tmux
from backend.web.core import inbox as I
from backend.web.core import send_files as SF
from backend.web.core import session_handoff as SH
from tests.unit.test_carry_conversation import (  # noqa: F401 — the fixture
    SID,
    TRANSCRIPT,
    _bundle_files,
    _Carry,
    _conv,
    _file_sha,
    _scratch,
    _sha,
    _tree,
    _write,
)

OLD = b'{"type":"user","message":{"content":"the conversation that was here"}}\n'
OLD_TODO = b'["an older todo list here"]'
NEW_TODO = _bundle_files()["todos/%s-agent-%s.json" % (SID, SID)]
POSIX = pytest.mark.skipif(os.name == "nt", reason="POSIX modes")


def _land(files: dict, *, sender="laptop", private=False, verified=False) -> dict:
    """``{wire path: bytes}`` through the real inbox, as ``sender``."""
    wire = [
        {"path": p, "size": len(b), "sha256": _sha(b), "exec": False}
        for p, b in files.items()
    ]
    m = {
        "v": 1,
        "kind": "files",
        "from_device": sender,
        "from_session": "build",
        "note": "",
        "to_session": "",
        "files": wire,
        "total_size": sum(w["size"] for w in wire),
        "total_sha256": SF.total_sha256(wire),
    }
    if private:
        m["private"] = True
    t = I.begin(m, sender, lim=SF.limits(), from_verified=verified)
    for i, b in enumerate(files.values()):
        I.write_chunk(t["id"], i, 0, b)
    return I.finish(t["id"])


def _target(tmp_path, dirs, key: str):
    """A copy ``moved-<key>`` there, running as profile ``key`` with its own
    config dir and worktree → (inst, title, config dir, worktree)."""
    cfg = str(tmp_path / ("cfg-" + key))
    dirs[key] = cfg
    wt = str(tmp_path / ("wt-" + key))
    os.makedirs(wt, exist_ok=True)
    title = "moved-" + key
    inst = SimpleNamespace(Title=title, Program="claude", ProfileId=key)
    return inst, title, cfg, wt


def _dest(cfg, wt):
    return {
        "transcript": os.path.join(
            cfg, "projects", C._project_slug(wt), SID + ".jsonl"
        ),
        "todo": os.path.join(cfg, "todos", "%s-agent-%s.json" % (SID, SID)),
        "history": os.path.join(cfg, "file-history", SID),
    }


# --------------------------------------------------------------------------- #
# Item 5: a crash at every step
# --------------------------------------------------------------------------- #
class _Crash(BaseException):
    """The process dies here (not an Exception: nothing in-process undoes)."""


_STEPS = ("mkdir", "link", "replace", "rename", "unlink", "rmdir")


def _arm_crash(m, k: int, cfg: str) -> dict:
    """Every file-system change becomes a numbered step; step ``k`` dies.
    ``touched``: whether a change under ``cfg`` was made before it."""
    st = {"n": 0, "fired": False, "touched": False}

    def step(name, real, flags_of=None):
        def f(*a, **kw):
            counts = flags_of is None or (flags_of(a) & os.O_CREAT)
            if counts and not st["fired"]:
                st["n"] += 1
                if st["n"] == k:
                    st["fired"] = True
                    raise _Crash("%s at step %d" % (name, k))
            out = real(*a, **kw)
            if counts and any(str(x).startswith(cfg) for x in a[:2]):
                st["touched"] = True
            return out

        return f

    for name in _STEPS:
        m.setattr(os, name, step(name, getattr(os, name)))
    m.setattr(os, "open", step("open", os.open, lambda a: a[1]))
    return st


class TestACrashAtAnyStep:
    def test_the_old_file_or_the_new_one_is_always_there(
        self, tmp_path, monkeypatch, _scratch
    ):
        """An older transcript and todo list are already there (kept aside,
        not overwritten), the file history is new. For every step k: crash
        there; right then each destination holds its old file or its new
        one; the next start (even k) or the next abort (odd k) restores
        exactly what was there, with no temp file, kept copy, folder,
        plan or resume record left."""
        crashed = 0
        for k in range(1, 300):
            key = "k%d" % k
            inst, title, cfg, wt = _target(tmp_path, _scratch, key)
            name = tmux.to_mindflock_tmux_name(title)
            d = _dest(cfg, wt)
            _write(d["transcript"], OLD)
            _write(d["todo"], OLD_TODO)
            before = _tree(cfg)
            conv = _conv(_land(_bundle_files()))
            with monkeypatch.context() as m:
                st = _arm_crash(m, k, cfg)
                try:
                    got = SH.receive_conversation(inst, title, wt, conv, "laptop")
                except _Crash:
                    pass
            if not st["fired"]:  # every step passed: the placement is whole
                assert got["state"] == "continued", got
                assert _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
                assert _file_sha(d["transcript"] + ".kept-1") == _sha(OLD)
                assert _file_sha(d["todo"] + ".kept-1") == _sha(OLD_TODO)
                assert not os.path.exists(SH._plan_path(name))
                assert TM.read(name) == SID
                break
            crashed += 1
            # Right after the crash: never neither.
            assert _file_sha(d["transcript"]) in (_sha(OLD), _sha(TRANSCRIPT)), k
            assert _file_sha(d["todo"]) in (_sha(OLD_TODO), _sha(NEW_TODO)), k
            if st["touched"]:  # a change was made: the plan was saved first
                assert os.path.isfile(SH._plan_path(name)), k
            # The next start, or the next abort, repairs it.
            if k % 2:
                SH.unplace_conversation(None, title)
            else:
                plan = SH._plan_path(name)
                if os.path.isfile(plan):  # its process is gone
                    try:
                        with open(plan, encoding="utf-8") as f:
                            doc = json.load(f)
                        with open(plan, "w", encoding="utf-8") as f:
                            json.dump(dict(doc, pid=0), f)
                    except ValueError:  # cut off while written, a while ago
                        os.utime(plan, (0, 0))
                SH.repair_placements()
            assert _tree(cfg) == before, k
            assert not os.path.exists(d["history"]), k
            assert not os.path.exists(SH._plan_path(name)), k
            assert TM.read(name) != SID and C.moved_conversation(name) == "", k
        else:
            pytest.fail("the placement never finished")
        assert crashed >= 10  # the plan, the folders, three files, the marker

    def test_a_plan_of_a_live_process_is_left_to_it(self, tmp_path, _scratch):
        """Another server on the same home, mid-placement: not undone."""
        name = tmux.to_mindflock_tmux_name("busy")
        SH._save_plan(name, {"v": 1, "name": name, "pid": os.getpid(), "files": []})
        assert SH.repair_placements() == []
        assert os.path.isfile(SH._plan_path(name))
        assert SH.repair_placement(name)  # its own abort still can
        assert not os.path.exists(SH._plan_path(name))

    def test_an_error_half_way_is_undone_at_once(self, tmp_path, monkeypatch, _scratch):
        """Not a crash: a file there changes between the plan and its rename.
        The placement is undone in-process, from the same plan."""
        inst, title, cfg, wt = _target(tmp_path, _scratch, "err")
        d = _dest(cfg, wt)
        _write(d["transcript"], OLD)
        before = _tree(cfg)
        conv = _conv(_land(_bundle_files()))
        real = SH._same_file
        calls = []

        def changed_once(a, b):
            calls.append(a)
            return False if len(calls) == 1 else real(a, b)

        monkeypatch.setattr(SH, "_same_file", changed_once)
        got = SH.receive_conversation(inst, title, wt, conv, "laptop")
        assert got["state"] == "summary"
        assert got["reason"] == "a file there changed meanwhile"
        assert _tree(cfg) == before
        assert not os.path.exists(SH._plan_path(tmux.to_mindflock_tmux_name(title)))


# --------------------------------------------------------------------------- #
# Item 12: only the sender's transfer; private from the first byte
# --------------------------------------------------------------------------- #
class TestTheSendersTransfer:
    def test_discard_compares_the_sender(self):
        rec = _land(_bundle_files())
        SH.discard_inbox_copy({"transfer": rec["id"]}, "mac-mini")
        assert [t["id"] for t in I.list_transfers()] == [rec["id"]]
        SH.discard_inbox_copy({"transfer": rec["id"]}, "")
        assert [t["id"] for t in I.list_transfers()] == [rec["id"]]
        SH.discard_inbox_copy({"transfer": rec["id"]}, "laptop")
        assert I.list_transfers() == []

    def test_another_devices_transfer_is_neither_placed_nor_removed(
        self, tmp_path, _scratch
    ):
        inst, title, cfg, wt = _target(tmp_path, _scratch, "other")
        rec = _land(_bundle_files())
        got = SH.receive_conversation(inst, title, wt, _conv(rec), "mac-mini")
        assert got["state"] == "summary"
        assert (
            got["reason"] == "the conversation's files are not in this computer's inbox"
        )
        assert _tree(cfg) == {}
        assert [t["id"] for t in I.list_transfers()] == [rec["id"]]

    def test_a_transfer_over_a_verified_link_needs_a_verified_move(
        self, tmp_path, _scratch
    ):
        inst, title, cfg, wt = _target(tmp_path, _scratch, "ver")
        rec = _land(_bundle_files(), verified=True)
        got = SH.receive_conversation(inst, title, wt, _conv(rec), "laptop", False)
        assert got["state"] == "summary" and _tree(cfg) == {}
        assert [t["id"] for t in I.list_transfers()] == [rec["id"]]
        got = SH.receive_conversation(inst, title, wt, _conv(rec), "laptop", True)
        assert got["state"] == "continued"
        assert I.list_transfers() == []


@POSIX
class TestModes:
    def test_a_conversation_transfer_is_private_from_the_first_byte(self, monkeypatch):
        chmods = []
        real = os.chmod
        monkeypatch.setattr(
            os, "chmod", lambda *a, **k: chmods.append(a) or real(*a, **k)
        )
        rec = _land(_bundle_files(), private=True)
        assert chmods == []  # never opened up afterwards
        assert stat.S_IMODE(os.stat(rec["path"]).st_mode) == 0o700
        for d, dirs, files in os.walk(rec["path"]):
            for n in dirs:
                assert stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode) == 0o700
            for n in files:
                assert stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode) == 0o600
        assert stat.S_IMODE(os.stat(rec["path"] + ".json").st_mode) == 0o600

    def test_ordinary_received_files_keep_their_modes(self):
        rec = _land(_bundle_files())
        for d, dirs, files in os.walk(rec["path"]):
            for n in dirs:
                assert stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode) == 0o755
            for n in files:
                assert stat.S_IMODE(os.stat(os.path.join(d, n)).st_mode) == 0o644

    def test_the_sender_marks_the_conversation_private(
        self, tmp_path, monkeypatch, _scratch
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        c.move()
        conv = [m for m in c.manifests if "conversation" in m["note"]]
        other = [m for m in c.manifests if "conversation" not in m["note"]]
        assert conv and all(m.get("private") is True for m in conv)
        assert all("private" not in m for m in other)

    @pytest.mark.parametrize(
        "there,sibling,want",
        [(0o644, None, 0o644), (None, 0o640, 0o640), (None, None, 0o600)],
    )
    def test_a_placed_file_takes_the_clis_mode_there(
        self, tmp_path, _scratch, there, sibling, want
    ):
        inst, title, cfg, wt = _target(tmp_path, _scratch, "mode")
        d = _dest(cfg, wt)
        if there is not None:
            _write(d["transcript"], OLD)
            os.chmod(d["transcript"], there)
        if sibling is not None:
            other = os.path.join(os.path.dirname(d["transcript"]), "other.jsonl")
            _write(other, b"{}\n")
            os.chmod(other, sibling)
        got = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop"
        )
        assert got["state"] == "continued", got
        assert stat.S_IMODE(os.stat(d["transcript"]).st_mode) == want


# --------------------------------------------------------------------------- #
# Item 13: the providers say who carries
# --------------------------------------------------------------------------- #
class TestNoAgentNamesInTheWebCore:
    def test_the_carry_names_no_agent(self):
        with open(SH.__file__, encoding="utf-8") as f:
            src = f.read()
        carry = src[src.index("# -- the sending side") :]
        assert '"claude"' not in carry and '"codex"' not in carry
        assert not hasattr(SH, "CARRIES")

    def test_each_provider_says_whether_it_carries(self):
        from backend import providers

        assert providers.get("claude").device_carry() is C
        assert providers.get("codex").device_carry() is X
        assert providers.get("aider").device_carry() is None
