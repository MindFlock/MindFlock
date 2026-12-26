"""Carrying the conversation across devices (T-103; SPEC §13.1
"Conversation"; docs/placement.md "The conversation").

What is pinned:

- a moved Claude session's transcript, todos and file history travel over
  the device path (``send_files.transfer``, the real receiving inbox with
  its SHA-256 checks), land with the same hashes under the target account's
  config dir at the NEW folder's slug, and the copy's first launch there is
  ``--resume <id>``; its queued line starts "Conversation continued.";
- a checksum mismatch, an oversize conversation, a missing transcript, an
  agent that does not carry its conversation and a placement the target
  refuses each give "Continued from a summary", with the source untouched;
- the original transcript is only ever read; a conversation that changed
  while it moved keeps the session here; a rollback undoes the placement on
  the target (a kept-aside copy comes back) and leaves the source as it was;
- no login or credentials file is ever in the bundle;
- names from the other device that leave the history folder (``..``,
  absolute paths, another conversation's files, symlinks) are refused.

Scratch homes only: every config dir, worktree, inbox and marker is under
tmp_path; no real CLI runs and nothing touches a real session.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time
from types import SimpleNamespace

import pytest

from backend.providers import claude as C
from backend.providers import thread_markers as TM
from backend.providers.base import LaunchContext
from backend.session import tmux
from backend.web.core import inbox as I
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L
from backend.web.core import send_files as SF
from backend.web.core import session_handoff as SH
from tests.unit.test_placement_handoff import _World

SID = "11111111-2222-4333-8444-555555555555"
#: The real lookup (the fixture below stands in for it with one per profile).
_REAL_CONFIG_DIR = C.conversation_config_dir
NAME = tmux.to_mindflock_tmux_name("build")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path) -> str:
    with open(path, "rb") as f:
        return _sha(f.read())


def _write(path, data: bytes) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return str(path)


def _tree(root) -> dict:
    """Every file under ``root`` → its sha256 (links as ``link:<target>``)."""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                out[rel] = "link:" + os.readlink(p)
            elif os.path.isfile(p):
                out[rel] = _file_sha(p)
    return out


TRANSCRIPT = (
    json.dumps(
        {
            "type": "user",
            "sessionId": SID,
            "message": {"role": "user", "content": "Remember the word PELICAN-7."},
        }
    )
    + "\n"
    + json.dumps(
        {
            "type": "assistant",
            "sessionId": SID,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "I will remember PELICAN-7."}],
            },
        }
    )
    + "\n"
).encode()


def _conversation(cfg, workdir) -> dict:
    """A fake Claude conversation under config dir ``cfg`` → its files."""
    slug = C._project_slug(str(workdir))
    return {
        "transcript": _write(
            os.path.join(cfg, "projects", slug, SID + ".jsonl"), TRANSCRIPT
        ),
        "todo": _write(
            os.path.join(cfg, "todos", "%s-agent-%s.json" % (SID, SID)),
            b'[{"content":"rename README","status":"pending"}]',
        ),
        "history": _write(
            os.path.join(cfg, "file-history", SID, "abc123@v1"), b"old README\n"
        ),
        "history2": _write(
            os.path.join(cfg, "file-history", SID, "def456@v2"), b"older README\n"
        ),
    }


@pytest.fixture(autouse=True)
def _scratch(tmp_path, monkeypatch):
    """Scratch HOME, inbox, temp dir and config dirs per profile id."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    os.makedirs(tmp_path / "home", exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg-src"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_RECEIVED_FILE", str(tmp_path / "placement_received.json")
    )
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(Hd, "_tmux_activity", lambda name: None)
    inbox_root = str(tmp_path / "inbox")
    monkeypatch.setattr(I, "root", lambda: inbox_root)
    os.makedirs(tmp_path / "tmp", exist_ok=True)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    dirs = {"src": str(tmp_path / "cfg-src"), "dst": str(tmp_path / "cfg-dst")}
    monkeypatch.setattr(
        C, "conversation_config_dir", lambda pid="": dirs.get(pid, dirs["src"])
    )
    # The moved-session records live beside the thread markers, in the
    # per-test folder tests/conftest.py gives them.
    Hd._reset_for_tests()
    yield dirs
    Hd._reset_for_tests()


def _land(files: dict) -> dict:
    """``{wire path: bytes}`` through the REAL receiving inbox (its manifest
    checks, its SHA-256 verify at finish) → its record."""
    wire = [
        {"path": p, "size": len(b), "sha256": _sha(b), "exec": False}
        for p, b in files.items()
    ]
    m = {
        "v": 1,
        "kind": "files",
        "from_device": "laptop",
        "from_session": "build",
        "note": "",
        "to_session": "",
        "files": wire,
        "total_size": sum(w["size"] for w in wire),
        "total_sha256": SF.total_sha256(wire),
    }
    t = I.begin(m, "laptop", lim=SF.limits())
    for i, b in enumerate(files.values()):
        I.write_chunk(t["id"], i, 0, b)
    return I.finish(t["id"])


# --------------------------------------------------------------------------- #
# The provider: where one conversation's files live, and go
# --------------------------------------------------------------------------- #
class TestProvider:
    def test_the_files_of_one_conversation(self, tmp_path):
        cfg, wt = str(tmp_path / "cfg"), str(tmp_path / "wt")
        conv = _conversation(cfg, wt)
        # Not this conversation's, a link, and a login file: never listed.
        _write(os.path.join(cfg, "todos", "other-agent-other.json"), b"[]")
        os.symlink(conv["todo"], os.path.join(cfg, "todos", SID + "-link.json"))
        _write(os.path.join(cfg, "file-history", SID, ".credentials.json"), b"{}")
        _write(os.path.join(cfg, ".credentials.json"), b'{"claudeAiOauth":1}')
        got = C.conversation_files(cfg, wt, SID)
        assert [(k, w) for k, w, _ in got] == [
            ("transcript", "transcript/%s.jsonl" % SID),
            ("todos", "todos/%s-agent-%s.json" % (SID, SID)),
            ("file-history", "file-history/%s/abc123@v1" % SID),
            ("file-history", "file-history/%s/def456@v2" % SID),
        ]
        assert got[0][2] == conv["transcript"]

    def test_a_transcript_under_another_folders_slug_is_found(self, tmp_path):
        cfg = str(tmp_path / "cfg")
        conv = _conversation(cfg, tmp_path / "old-folder")
        got = C.conversation_files(cfg, str(tmp_path / "new-folder"), SID)
        assert got[0][2] == conv["transcript"]

    def test_no_transcript_no_files(self, tmp_path):
        cfg = str(tmp_path / "cfg")
        _write(os.path.join(cfg, "todos", SID + "-agent.json"), b"[]")
        assert C.conversation_files(cfg, str(tmp_path), SID) == []
        assert C.conversation_files(cfg, str(tmp_path), "../etc") == []

    def test_the_transcript_goes_to_the_new_folders_slug(self, tmp_path):
        cfg, wt = str(tmp_path / "dst"), "/Users/me/wt/acme-api.moved"
        root, dst = C.conversation_dest(cfg, wt, SID, "transcript/%s.jsonl" % SID)
        assert root == os.path.join(cfg, "projects")
        assert dst == os.path.join(
            cfg, "projects", "-Users-me-wt-acme-api-moved", SID + ".jsonl"
        )
        _r, dst = C.conversation_dest(cfg, wt, SID, "file-history/%s/a/b@v1" % SID)
        assert dst == os.path.join(cfg, "file-history", SID, "a", "b@v1")

    @pytest.mark.parametrize(
        "wire",
        [
            "transcript/../../escape.jsonl",
            "transcript/" + "x" * 3 + ".jsonl",
            "/etc/passwd",
            "transcript//%s.jsonl" % SID,
            "todos/../../../.bashrc",
            "todos/evil.json",
            "todos/%s-a/../../x.json" % SID,
            "file-history/other-conversation/x",
            "file-history/%s/../../../x" % SID,
            "file-history/%s/.credentials.json" % SID,
            "file-history/%s/auth.json" % SID,
            "projects/slug/%s.jsonl" % SID,
            ".credentials.json",
            "todos\\%s-a.json" % SID,
            "file-history/%s/./x" % SID,
            "file-history/%s/a b" % SID,
        ],
    )
    def test_hostile_names_are_refused(self, tmp_path, wire):
        assert C.conversation_dest(str(tmp_path), "/w", SID, wire) is None

    def test_the_config_dir_is_the_launchs(self, tmp_path, monkeypatch):
        real = _REAL_CONFIG_DIR  # not the fixture's stand-in
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "mine"))
        assert real("") == str(tmp_path / "mine")
        monkeypatch.delenv("CLAUDE_CONFIG_DIR")
        assert real("") == os.path.expanduser("~/.claude")  # HOME is tmp_path

    def test_an_account_sessions_config_dir_is_its_accounts(
        self, tmp_path, monkeypatch
    ):
        from backend.providers import auth_profiles as AP

        acct = SimpleNamespace(kind="account")
        monkeypatch.setattr(AP, "effective_profile_id", lambda pid: pid or "x")
        monkeypatch.setattr(
            AP, "get_profile", lambda pid: acct if pid == "work" else None
        )
        monkeypatch.setattr(
            AP,
            "overlay_for",
            lambda name, prof: (
                ({"CLAUDE_CONFIG_DIR": str(tmp_path / "work")}, ())
                if prof is acct and name == "claude"
                else ({}, ())
            ),
        )
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "mine"))
        assert _REAL_CONFIG_DIR("work") == str(tmp_path / "work")
        assert _REAL_CONFIG_DIR("") == str(tmp_path / "mine")

    @pytest.mark.parametrize(
        "sid", [SID + "\n", "abc\n", "NUL", "con", "Com1", "lpt9", "AUX"]
    )
    def test_an_id_is_a_full_match_and_portable(self, sid):
        assert not C.valid_conversation_id(sid)

    @pytest.mark.parametrize(
        "name",
        [
            "abc123@v1\n",  # a trailing newline
            "NUL",
            "nul.txt",
            "CON.tar.gz",
            "Aux",
            "COM1",
            "lpt9.x",
            "x.",
            "a\x01b",
        ],
    )
    def test_names_windows_cannot_hold_are_refused(self, tmp_path, name):
        cfg = str(tmp_path)
        assert (
            C.conversation_dest(cfg, "/w", SID, "file-history/%s/%s" % (SID, name))
            is None
        )
        assert (
            C.conversation_dest(cfg, "/w", SID, "file-history/%s/%s/x" % (SID, name))
            is None
        )
        assert C.conversation_dest(cfg, "/w", SID, "todos/%s-%s" % (SID, name)) is None

    @pytest.mark.parametrize(
        "name", ["abc123@v1", "CONFIG", "nullable", "COM10", "con-1"]
    )
    def test_ordinary_names_still_pass(self, tmp_path, name):
        wire = "file-history/%s/%s" % (SID, name)
        assert C.conversation_dest(str(tmp_path), "/w", SID, wire) is not None

    def test_a_name_windows_cannot_hold_is_left_here(self, tmp_path):
        cfg = str(tmp_path / "cfg")
        files = _conversation(cfg, "/w")
        _write(os.path.join(cfg, "file-history", SID, "NUL"), b"x")
        _write(os.path.join(cfg, "file-history", SID, "x."), b"x")
        got = {w for _k, w, _p in C.conversation_files(cfg, "/w", SID)}
        assert "file-history/%s/abc123@v1" % SID in got and len(files) == 4
        assert not any(w.endswith(("/NUL", "/x.")) for w in got)

    def test_the_first_launch_after_a_move_resumes_it(self):
        def cmd():
            # No workdir: no hooks and no trust record are written.
            return C.ClaudeProvider().build_launch_command(
                LaunchContext(
                    program="claude",
                    workdir="",
                    prompt="",
                    resume=False,
                    session_name=NAME,
                )
            )

        assert "--resume" not in cmd()
        TM.record(NAME, SID)  # the placement records the marker first
        C.expect_moved_conversation(NAME, SID)
        assert cmd().startswith("claude --resume %s ||" % SID)
        C.forget_moved_conversation(NAME)
        assert "--resume" not in cmd()
        C.expect_moved_conversation(NAME, "../not-an-id")
        assert "--resume" not in cmd()


# --------------------------------------------------------------------------- #
# The whole move: the sender, the device path, the target
# --------------------------------------------------------------------------- #
def _launch_there(there, placed) -> str:
    """The copy's first launch command there, built by its provider (no
    workdir: no hooks or trust record are written)."""
    from backend import providers

    prov = providers.resolve(there.Program)
    return prov.build_launch_command(
        LaunchContext(
            program=there.Program,
            workdir="",
            prompt="",
            session_name=placed.get("name") or NAME,
        )
    )


class _Carry:
    """A move of "build" (claude, profile "src") to the rig, whose copy runs
    as profile "dst" in its own worktree: the transfer goes through the real
    inbox, and the target places the conversation the way
    ``placement_handoff.receive_now`` does."""

    def __init__(self, tmp_path, monkeypatch, dirs, *, program="claude", target=None):
        self.w = _World(tmp_path / "w", monkeypatch)
        self.dirs = dirs
        inst = self.w.srv.ENGINE.instances["build"]
        inst.Program = program
        inst.ProfileId = "src"
        self.src = self.w.src
        self.files = _conversation(dirs["src"], self.src)
        TM.record(NAME, SID)
        self.before = _tree(dirs["src"])
        self.manifests = []
        self.there_wt = str(tmp_path / "there" / "acme-api")
        os.makedirs(self.there_wt)
        self.placed = None
        self.tamper = None
        # The live sessions Claude Code lists there (its runtime sign that
        # the copy's agent resumed the conversation): the one it resumed.
        self.live = {SID}
        monkeypatch.setattr(
            C, "_agents_state_map", lambda: {s: "idle" for s in self.live}
        )
        real_transfer = SF.transfer

        async def transfer(dev, manifest, sources):
            self.manifests.append(manifest)
            if not any(f["path"].startswith("transcript/") for f in manifest["files"]):
                return await real_transfer(dev, manifest, sources)
            files = {}
            for f, src in zip(manifest["files"], sources):
                with open(src, "rb") as fh:
                    files[f["path"]] = fh.read()
            rec = _land(files)
            if self.tamper:
                self.tamper(rec)
            return rec

        # The World's own stub (the patch) stays underneath.
        monkeypatch.setattr(SF, "transfer", transfer)
        world_verified = Hd._wait_verified

        async def verified(dev, hid, timeout=0):
            got = await world_verified(dev, hid, timeout)
            conv = self.w.created[-1]["handoff"].get("conversation")
            if conv is not None:
                there = target or SimpleNamespace(
                    Title="build", Program="claude", ProfileId="dst"
                )
                self.placed = SH.receive_conversation(
                    there, "build", self.there_wt, conv, "laptop"
                )
                # Its agent launches there, and the target decides as
                # placement_handoff.status_of does (the wait is over).
                _launch_there(there, self.placed)
                proof, why = SH.decide(self.placed, SH.RESUME_PROOF_WAIT_S)
                self.placed.update(proof=proof, proof_reason=why)
                got = dict(got, conversation=proof)
                if why:
                    got["conversation_reason"] = why
            return got

        monkeypatch.setattr(Hd, "_wait_verified", verified)

    def move(self, **kw):
        return self.w.move(**kw)

    def source_untouched(self):
        assert _tree(self.dirs["src"]) == self.before
        assert os.listdir(tempfile.tempdir) == []  # no copy left behind


class TestCarry:
    def test_the_conversation_continues_there(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        res = c.move(reason="moved by hand")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert res["conversation"] == "continued"
        assert res["conversation_label"] == "Conversation continued."
        assert L.rows()[0]["conversation"] == "continued"
        # Every file arrived with its hash, under the TARGET account's dir,
        # the transcript at the target worktree's slug.
        dst = _scratch["dst"]
        slug = C._project_slug(c.there_wt)
        want = {
            os.path.join("projects", slug, SID + ".jsonl"): c.files["transcript"],
            os.path.join("todos", "%s-agent-%s.json" % (SID, SID)): c.files["todo"],
            os.path.join("file-history", SID, "abc123@v1"): c.files["history"],
            os.path.join("file-history", SID, "def456@v2"): c.files["history2"],
        }
        got = _tree(dst)
        assert set(got) == set(want)
        for rel, src in want.items():
            assert got[rel] == _file_sha(src)
        # What the create carried names each file with its SHA-256.
        conv = c.w.created[0]["handoff"]["conversation"]
        assert conv["id"] == SID and conv["agent"] == "claude"
        assert {f["path"]: f["sha256"] for f in conv["files"]} == {
            "transcript/%s.jsonl" % SID: _sha(TRANSCRIPT),
            "todos/%s-agent-%s.json" % (SID, SID): _file_sha(c.files["todo"]),
            "file-history/%s/abc123@v1" % SID: _file_sha(c.files["history"]),
            "file-history/%s/def456@v2" % SID: _file_sha(c.files["history2"]),
        }
        # The copy's first launch there is --resume <id>, its marker names it.
        assert C.moved_conversation(NAME) == SID
        assert TM.read(NAME) == SID
        cmd = C.ClaudeProvider().build_launch_command(
            LaunchContext(program="claude", workdir="", prompt="", session_name=NAME)
        )
        assert "--resume %s" % SID in cmd
        # The line queued there: continued, and the fallback says summary.
        assert conv["prompt"].startswith(
            "Conversation continued. You were moved from laptop to ML-Rig-2023. "
            "Your files and branch are unchanged. Continue."
        )
        assert "Left on the other device because they look like secrets: .env" in (
            conv["prompt"]
        )
        assert c.w.created[0]["prompt"].startswith("Continued from a summary.")
        text = SH.continued_text(c.placed)
        assert text.startswith("Conversation continued.")
        assert os.path.join(dst, "projects", slug, SID + ".jsonl") in text
        # Nothing lost here: the original is exactly as it was; the inbox
        # copy there is gone once placed.
        c.source_untouched()
        assert I.list_transfers() == []

    def test_a_move_for_memory_says_so(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)
        monkeypatch.setattr(Hd, "serving_ports", lambda title: [])

        async def _ok(*a):
            return None

        monkeypatch.setattr(Hd, "_refuse_bundle_only", _ok)
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        monkeypatch.setattr(Hd, "stays", lambda title: "")
        res = c.move(auto=True, reason="this machine is short of memory")
        assert res["state"] == "done" and res["conversation"] == "continued"
        assert c.w.created[0]["handoff"]["conversation"]["prompt"].startswith(
            "Conversation continued. You were moved from laptop to ML-Rig-2023 "
            "to free memory."
        )

    def test_no_login_file_is_ever_in_the_bundle(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        src = _scratch["src"]
        for rel in (
            ".credentials.json",
            ".claude.json",
            "file-history/%s/.credentials.json" % SID,
            "file-history/%s/auth.json" % SID,
            "file-history/%s/sub/.claude.json" % SID,
            "todos/%s-agent-x.credentials.json" % SID,
        ):
            _write(os.path.join(src, rel), b'{"claudeAiOauth":"secret-token"}')
        # Even a provider that listed one: dropped before anything is sent.
        real = C.conversation_files

        def listed(cfg, wt, sid):
            return real(cfg, wt, sid) + [
                ("file-history", "file-history/%s/auth.json" % sid, cfg + "/x"),
                ("todos", "todos/.credentials.json", cfg + "/.credentials.json"),
            ]

        monkeypatch.setattr(C, "conversation_files", listed)
        res = c.move()
        assert res["conversation"] == "continued"
        sent = [f["path"] for m in c.manifests for f in m["files"]]
        assert sent and not [p for p in sent if SH.is_login_file(p)]
        assert all(
            os.path.basename(p).lower() not in SH.LOGIN_FILES for p in sent
        ), sent
        for m in c.manifests:
            assert "secret-token" not in json.dumps(m)
        # Nothing of a login is placed there either.
        names = {os.path.basename(p).lower() for p in _tree(_scratch["dst"])}
        assert not names & SH.LOGIN_FILES
        # The last check before sending refuses one outright.
        with pytest.raises(ValueError):
            SH.assert_no_login(["transcript/%s.jsonl" % SID, "todos/auth.json"])
        for name in SH.LOGIN_FILES | {".ssh/id_rsa", ".claude/x"}:
            assert SH.is_login_file("file-history/%s/%s" % (SID, name))

    def test_a_transcript_named_like_a_login_file_never_travels(
        self, tmp_path, monkeypatch, _scratch
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        monkeypatch.setattr(
            C,
            "conversation_files",
            lambda cfg, wt, sid: [
                ("transcript", "transcript/.claude.json", c.files["transcript"])
            ],
        )
        res = c.move()
        assert res["conversation"] == "summary"
        assert "never travels" in res["conversation_reason"]
        assert [m for m in c.manifests if "conversation" in m["note"]] == []

    # -- each way it falls back to the summary ---------------------------------
    def _summary(self, c, res, why):
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert res["conversation"] == "summary"
        assert res["conversation_label"] == "Continued from a summary"
        assert why in res["conversation_reason"], res["conversation_reason"]
        prompt = c.w.created[0]["prompt"]
        assert prompt.startswith("Continued from a summary")
        # The summary itself: from the conversation, quoted, on its device.
        assert "Its folder on laptop" in prompt
        assert "PELICAN-7" in prompt
        assert C.moved_conversation(NAME) == ""
        c.source_untouched()
        assert I.list_transfers() == []  # no conversation left in an inbox
        return prompt

    def test_a_checksum_mismatch(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)

        def damage(rec):
            rec["files"][0]["sha256"] = "0" * 64

        c.tamper = damage
        res = c.move()
        prompt = self._summary(c, res, "did not arrive intact")
        # The target is told only to drop the copy that landed.
        conv = c.w.created[0]["handoff"]["conversation"]
        assert conv["discard"] is True and set(conv) == {"transfer", "discard"}
        assert "did not arrive intact" in prompt
        assert _tree(_scratch["dst"]) == {}

    def test_a_file_damaged_after_it_landed(self, tmp_path, monkeypatch, _scratch):
        """The target re-hashes what it places: a partial or changed file is
        a summary there, never a truncated conversation."""
        c = _Carry(tmp_path, monkeypatch, _scratch)

        def truncate(rec):
            path = os.path.join(rec["path"], "transcript", SID + ".jsonl")
            with open(path, "r+b") as f:
                f.truncate(10)

        c.tamper = truncate
        res = c.move()
        self._summary(c, res, "does not match its checksum")
        assert _tree(_scratch["dst"]) == {}

    def test_oversize(self, tmp_path, monkeypatch, _scratch):
        monkeypatch.setenv("MINDFLOCK_CONVERSATION_MAX_MB", "0.0001")  # ~100 bytes
        c = _Carry(tmp_path, monkeypatch, _scratch)
        res = c.move()
        self._summary(c, res, "over the 104 bytes a move carries")
        assert SH.CONVERSATION_MAX_MB == 64

    def test_a_missing_transcript(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        os.remove(c.files["transcript"])
        c.before = _tree(_scratch["src"])
        res = c.move()
        assert res["conversation"] == "summary"
        assert "transcript was not found" in res["conversation_reason"]
        assert c.w.created[0]["prompt"].startswith("Continued from a summary")
        c.source_untouched()

    def test_no_conversation_recorded(self, tmp_path, monkeypatch, _scratch):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        TM.clear(NAME)
        res = c.move()
        assert res["conversation"] == "summary"
        assert "no conversation recorded" in res["conversation_reason"]

    @pytest.mark.parametrize(
        "program,why",
        [
            ("aider", "this agent's conversation can't move"),
            ("/opt/bin/my-wrapper", "this agent's conversation can't move"),
        ],
    )
    def test_an_agent_that_does_not_carry_it(
        self, tmp_path, monkeypatch, _scratch, program, why
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch, program=program)
        res = c.move()
        assert res["state"] == "done" and res["conversation"] == "summary"
        assert why in res["conversation_reason"]
        assert c.w.created[0]["prompt"].startswith("Continued from a summary")
        assert "conversation" not in c.w.created[0]["handoff"]
        c.source_untouched()

    @pytest.mark.parametrize(
        "there,why",
        [
            (
                SimpleNamespace(Title="build", Program="aider", ProfileId="dst"),
                "runs another agent",
            ),
            (
                SimpleNamespace(
                    Title="build", Program="claude", ProfileId="dst", Provisioned=True
                ),
                "its own script",
            ),
        ],
    )
    def test_a_placement_the_target_refuses(
        self, tmp_path, monkeypatch, _scratch, there, why
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch, target=there)
        res = c.move()
        self._summary(c, res, why)
        assert c.placed["state"] == "summary" and c.placed["placed"] == []
        assert _tree(_scratch["dst"]) == {}
        assert SH.continued_text(c.placed) == ""  # the summary brief stays

    # -- nothing lost ------------------------------------------------------------
    def test_a_conversation_that_changed_keeps_the_session_here(
        self, tmp_path, monkeypatch, _scratch
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        inner = Hd._wait_verified

        async def verified(dev, hid, timeout=0):
            got = await inner(dev, hid, timeout)
            with open(c.files["transcript"], "ab") as f:
                f.write(b'{"type":"user","message":{"content":"one more"}}\n')
            return got

        monkeypatch.setattr(Hd, "_wait_verified", verified)
        res = c.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed"
        assert "conversation changed while it moved" in res["error"]
        assert c.w.closed_here == [] and c.w.rolled_back == ["build"]
        with open(c.files["transcript"], "rb") as f:
            assert f.read().endswith(b'one more"}}\n')  # still all here

    def test_a_rollback_leaves_the_source_as_it_was(
        self, tmp_path, monkeypatch, _scratch
    ):
        c = _Carry(tmp_path, monkeypatch, _scratch)
        c.w.there_now = "a person there cancelled it"
        res = c.move()
        assert res["state"] == "rolled_back"
        c.source_untouched()
        assert c.w.closed_here == []


# --------------------------------------------------------------------------- #
# The receiving side: placement_handoff's hooks, path safety, rollback
# --------------------------------------------------------------------------- #
def _launch(name: str, resume: bool = False) -> str:
    """The copy's launch command here (no workdir: no hooks or trust record
    are written)."""
    return C.ClaudeProvider().build_launch_command(
        LaunchContext(
            program="claude", workdir="", prompt="", resume=resume, session_name=name
        )
    )


def _launch_in_a_new_process(name: str) -> str:
    """The launch command a freshly started server builds for ``name`` (a
    restart: nothing of this process's memory, the same marker folder)."""
    import sys

    code = (
        "import sys\n"
        "from backend.providers import claude as C\n"
        "from backend.providers.base import LaunchContext\n"
        "print(C.ClaudeProvider().build_launch_command(LaunchContext("
        "program='claude', workdir='', prompt='', resume=False, "
        "session_name=sys.argv[1])))\n"
    )
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = subprocess.run(
        [sys.executable, "-c", code, name],
        cwd=root,
        env=dict(os.environ),
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return out.stdout.strip().splitlines()[-1]


def _git_wt(path) -> str:
    os.makedirs(path)
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.email", "t@example.invalid"],
        ["config", "user.name", "t"],
    ):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    _write(os.path.join(path, "README"), b"hi\n")
    subprocess.run(["git", "add", "-A"], cwd=path, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "one"], cwd=path, check=True, capture_output=True
    )
    return str(path)


def _bundle_files(extra=None) -> dict:
    files = {
        "transcript/%s.jsonl" % SID: TRANSCRIPT,
        "todos/%s-agent-%s.json" % (SID, SID): b"[]",
        "file-history/%s/abc123@v1" % SID: b"old README\n",
    }
    files.update(extra or {})
    return files


def _conv(rec, files=None, **over) -> dict:
    files = files if files is not None else _bundle_files()
    conv = {
        "agent": "claude",
        "id": SID,
        "transfer": rec["id"],
        "files": [
            {"path": p, "size": len(b), "sha256": _sha(b)} for p, b in files.items()
        ],
        "prompt": SH.continued_prompt("laptop", "rig", "memory"),
    }
    conv.update(over)
    return conv


class TestReceiving:
    HID = "abc123def456"  # pragma: allowlist secret

    @pytest.fixture
    def there(self, tmp_path, monkeypatch, _scratch):
        from datetime import datetime, timezone

        wt = _git_wt(tmp_path / "there-wt")
        queue = {"items": [{"id": "q1", "text": "Continued from a summary. BRIEF"}]}
        state = {"held": True, "enabled": False}

        def update_item(t, item_id, text, nohub=False):
            for i in queue["items"]:
                if i["id"] == item_id:
                    i["text"] = text

        inst = SimpleNamespace(
            Title="moved",
            Program="claude",
            ProfileId="dst",
            OnWorktreeReady=None,
            CreatedAt=datetime.fromtimestamp(0, timezone.utc),
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moved": inst}),
            _HUMAN_INPUT_AT={},
            _prompt_queue=SimpleNamespace(
                set_flags=lambda t, **k: state.update(
                    {x: v for x, v in k.items() if x in ("held", "enabled")}
                ),
                get_state=lambda t: dict(state),
                list_queue=lambda t: [dict(i) for i in queue["items"]],
                update_item=update_item,
            ),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        # Claude Code's list of its live sessions there (the runtime sign):
        # empty until a test puts the resumed conversation in it.
        live = set()
        monkeypatch.setattr(C, "_agents_state_map", lambda: {s: "idle" for s in live})
        return SimpleNamespace(
            wt=wt,
            inst=inst,
            queue=queue,
            dst=_scratch["dst"],
            tree=Hd.tree_of(wt),
            live=live,
        )

    def _arm(self, there, conv):
        handoff = {
            "id": self.HID,
            "transfer": "",
            "file": Hd.PATCH_NAME,
            "tree": there.tree,
            "conversation": conv,
        }
        err = Hd.arm_receive(
            there.inst,
            "moved",
            handoff,
            in_place=True,
            repo_path=there.wt,
            sender="laptop",
        )
        assert err == ""
        Hd.note_brief("moved", "Continued from a summary. BRIEF")
        return handoff

    def test_placed_before_launch_and_continued_on_release(self, there):
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        name = tmux.to_mindflock_tmux_name("moved")
        slug = C._project_slug(there.wt)
        transcript = os.path.join(there.dst, "projects", slug, SID + ".jsonl")
        assert _file_sha(transcript) == _sha(TRANSCRIPT)
        assert C.moved_conversation(name) == SID and TM.read(name) == SID
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "continued"
        assert I.list_transfers() == []  # the inbox copy is gone
        # Its first launch resumes it…
        assert "--resume %s" % SID in _launch(name)
        there.inst.Started = lambda: True
        there.live.add(SID)  # Claude Code lists the resumed conversation
        assert Hd.status_of(self.HID)["conversation"] == "continued"
        # … and the release: the parked brief becomes the continued line.
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        text = there.queue["items"][0]["text"]
        assert text.startswith("Conversation continued. You were moved from laptop")
        assert transcript in text
        assert C.moved_conversation(name) == ""  # one launch only
        assert TM.read(name) == SID  # later launches resume by the marker

    def test_a_rollback_leaves_the_target_clean(self, there):
        slug = C._project_slug(there.wt)
        mine = _write(
            os.path.join(there.dst, "projects", slug, SID + ".jsonl"),
            b'{"type":"user","message":{"content":"an older copy here"}}\n',
        )
        before = _tree(there.dst)
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        # Not overwritten: the copy here is kept beside it…
        assert _file_sha(mine) == _sha(TRANSCRIPT)
        assert os.path.isfile(mine + ".kept-1")
        name = tmux.to_mindflock_tmux_name("moved")
        conv = Hd.received(self.HID)["conversation"]
        res = Hd.abort(self.HID)
        assert res["ok"], res
        # The abort alone undoes nothing: the copy's agent is not closed yet
        # (the route closes it, then finish_abort undoes).
        assert _file_sha(mine) == _sha(TRANSCRIPT)
        assert Hd.finish_abort(self.HID, conv, "moved")
        # … and the rollback puts it back, the rest gone, nothing resumed.
        assert _tree(there.dst) == before
        assert C.moved_conversation(name) == "" and TM.read(name) == ""
        assert I.list_transfers() == []

    def test_an_identical_copy_there_is_left_alone(self, there):
        slug = C._project_slug(there.wt)
        mine = _write(
            os.path.join(there.dst, "projects", slug, SID + ".jsonl"), TRANSCRIPT
        )
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        assert Hd.status_of(self.HID)["conversation"] == "continued"
        assert not os.path.exists(mine + ".kept-1")
        conv = Hd.received(self.HID)["conversation"]
        Hd.abort(self.HID)
        Hd.finish_abort(self.HID, conv, "moved")
        assert _file_sha(mine) == _sha(TRANSCRIPT)  # not ours to remove

    def test_a_shared_history_folder_is_fine(self, there, tmp_path):
        shared = tmp_path / "shared-projects"
        os.makedirs(shared)
        os.makedirs(there.dst)
        os.symlink(shared, os.path.join(there.dst, "projects"))
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        assert Hd.status_of(self.HID)["conversation"] == "continued"
        slug = C._project_slug(there.wt)
        assert os.path.isfile(shared / slug / (SID + ".jsonl"))

    @pytest.mark.parametrize(
        "link",
        # A history folder itself may be a link (a shared history); a link
        # below it never is followed.
        ["projects/{slug}", "file-history/{sid}", "projects/{slug}/{sid}.jsonl"],
    )
    def test_a_link_on_the_way_is_refused(self, there, tmp_path, link):
        slug = C._project_slug(there.wt)
        elsewhere = tmp_path / "elsewhere"
        os.makedirs(elsewhere)
        path = os.path.join(there.dst, link.format(slug=slug, sid=SID))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(elsewhere / "x" if link.endswith(".jsonl") else elsewhere, path)
        before = _tree(there.dst)
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary", st
        assert "link" in st["conversation_reason"]
        assert _tree(there.dst) == before and os.listdir(elsewhere) == []
        assert C.moved_conversation(tmux.to_mindflock_tmux_name("moved")) == ""

    @pytest.mark.parametrize(
        "wire",
        [
            "todos/evil.json",
            "file-history/other-conversation/x",
            "projects/x/%s.jsonl" % SID,
            "todos/auth.json",
        ],
    )
    def test_hostile_names_are_refused_whole(self, there, wire):
        files = _bundle_files({wire: b"payload"})
        rec = _land(files)
        self._arm(there, _conv(rec, files))
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary"
        assert _tree(there.dst) == {}  # all or nothing
        assert I.list_transfers() == []

    @pytest.mark.parametrize(
        "wire", ["../x", "/etc/passwd", "transcript/../../x", "a\\..\\x"]
    )
    def test_names_that_escape_never_get_near_the_disk(self, there, wire):
        """The inbox refuses them at the door; the placement refuses them
        again if a conversation names one."""
        with pytest.raises(Exception):
            _land(_bundle_files({wire: b"payload"}))
        rec = _land(_bundle_files())
        files = _bundle_files({wire: b"payload"})
        self._arm(there, _conv(rec, files))
        assert Hd.status_of(self.HID)["conversation"] == "summary"
        assert _tree(there.dst) == {}

    def test_files_not_in_the_transfer_are_refused(self, there):
        rec = _land(_bundle_files())
        conv = _conv(rec)
        conv["files"][0]["sha256"] = "f" * 64  # not what landed
        self._arm(there, conv)
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary"
        assert "not the ones sent" in st["conversation_reason"]
        assert _tree(there.dst) == {}

    def test_a_move_whose_work_did_not_match_places_nothing(self, there):
        rec = _land(_bundle_files())
        handoff = {
            "id": self.HID,
            "transfer": "",
            "file": Hd.PATCH_NAME,
            "tree": "0" * 40,
            "conversation": _conv(rec),
        }
        err = Hd.arm_receive(
            there.inst,
            "moved",
            handoff,
            in_place=True,
            repo_path=there.wt,
            sender="laptop",
        )
        assert err  # refused: the work differs
        assert _tree(there.dst) == {} and I.list_transfers() == []

    def test_an_older_sender_without_a_conversation(self, there):
        handoff = {
            "id": self.HID,
            "transfer": "",
            "file": Hd.PATCH_NAME,
            "tree": there.tree,
        }
        assert (
            Hd.arm_receive(
                there.inst, "moved", handoff, in_place=True, repo_path=there.wt
            )
            == ""
        )
        assert "conversation" not in Hd.status_of(self.HID)
        Hd._received(self.HID, verified=True)
        Hd.note_brief("moved", "Continued from a summary. BRIEF")
        assert Hd.release(self.HID)["ok"]
        assert there.queue["items"][0]["text"] == "Continued from a summary. BRIEF"

    def test_names_that_differ_only_by_case_are_refused_whole(self, there):
        """The inbox refuses them at the door; the placement refuses them
        again if a conversation names both."""
        files = _bundle_files({"file-history/%s/ABC123@v1" % SID: b"other\n"})
        with pytest.raises(Exception, match="twice"):
            _land(files)
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec, files))
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary"
        assert "differ only by case" in st["conversation_reason"]
        assert _tree(there.dst) == {}

    def test_a_restart_before_the_first_launch_still_resumes_it(self, there):
        """The record is on disk: a server started afresh (another process,
        nothing in memory) builds the first launch as ``--resume <id>``,
        and the release then queues the continued line."""
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        name = tmux.to_mindflock_tmux_name("moved")
        cmd = _launch_in_a_new_process(name)
        assert cmd.startswith("claude --resume %s ||" % SID), cmd
        there.inst.Started = lambda: True
        there.live.add(SID)  # Claude Code lists the resumed conversation
        assert Hd.status_of(self.HID)["conversation"] == "continued"
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        assert there.queue["items"][0]["text"].startswith("Conversation continued.")

    def test_a_copy_that_launched_fresh_keeps_the_summary(self, there):
        """Placed, but its launch did not resume it: the sender is told
        "summary" and the copy keeps the summary brief, never the short
        line."""
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        name = tmux.to_mindflock_tmux_name("moved")
        C.forget_moved_conversation(name)  # lost before its first launch
        assert "--resume" not in _launch(name)
        there.inst.Started = lambda: True
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary"
        assert st["conversation_reason"] == SH.NOT_RESUMED
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        assert there.queue["items"][0]["text"] == "Continued from a summary. BRIEF"

    def test_a_slow_start_here_never_outlasts_the_senders_wait(self, there):
        """Third read of #584, Low: the sender waits VERIFY_TIMEOUT (180 s)
        for "ok" from when its create returned, after the copy was armed
        here. The proof's wait ends PROOF_MARGIN_S (15 s) before that, so a
        worktree that took long here ends in the summary, never in a
        rollback of a good copy; with time left it still waits."""
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        name = tmux.to_mindflock_tmux_name("moved")
        assert "--resume %s" % SID in _launch(name)
        there.inst.Started = lambda: True
        now = time.time()
        budget = Hd.VERIFY_TIMEOUT - Hd.PROOF_MARGIN_S
        Hd._received(self.HID, armed_at=now - budget + 30)  # 30 s left
        st = Hd.status_of(self.HID)
        assert st["state"] == "pending" and st["conversation"] == "waiting"
        # Launched only 5 s ago, but the sender's time is nearly up.
        Hd._received(self.HID, armed_at=now - budget - 1)
        st = Hd.status_of(self.HID)
        assert st["state"] == "ok" and st["conversation"] == "summary"
        assert st["conversation_reason"] == SH.OUT_OF_TIME
        assert Hd.VERIFY_TIMEOUT == 180 and Hd.PROOF_MARGIN_S == 15

    def test_no_runtime_sign_waits_then_keeps_the_summary(self, there):
        """Lead's #584 item 6: a launch command that resumes it is not proof.
        Launched, but Claude Code does not list the conversation among its
        live sessions: the target says "pending" (the move shows it waits),
        then after RESUME_PROOF_WAIT_S "summary", and the copy keeps its
        summary brief even if the sign comes later."""
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        name = tmux.to_mindflock_tmux_name("moved")
        assert "--resume %s" % SID in _launch(name)  # the command was built
        there.inst.Started = lambda: True
        st = Hd.status_of(self.HID)
        assert st["state"] == "pending" and st["conversation"] == "waiting"
        assert st["waiting"] == SH.WAITING
        # The wait runs out.
        seen = Hd.received(self.HID)["launched_seen"]
        Hd._received(self.HID, launched_seen=seen - SH.RESUME_PROOF_WAIT_S - 1)
        st = Hd.status_of(self.HID)
        assert st["state"] == "ok" and st["conversation"] == "summary"
        assert st["conversation_reason"] == SH.NOT_SEEN
        there.live.add(SID)  # too late: the decision stands
        assert Hd.status_of(self.HID)["conversation"] == "summary"
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        assert there.queue["items"][0]["text"] == "Continued from a summary. BRIEF"

    def test_another_conversation_alive_is_no_proof(self, there):
        rec = _land(_bundle_files())
        self._arm(there, _conv(rec))
        _launch(tmux.to_mindflock_tmux_name("moved"))
        there.inst.Started = lambda: True
        there.live.add("99999999-2222-4333-8444-555555555555")
        assert Hd.status_of(self.HID)["state"] == "pending"
        there.live.add(SID)
        st = Hd.status_of(self.HID)
        assert st["state"] == "ok" and st["conversation"] == "continued"

    def test_the_sign_is_claude_codes_own_list_of_live_sessions(self, monkeypatch):
        monkeypatch.setattr(C, "_agents_state_map", lambda: {SID: "idle"})
        assert C.moved_resume_seen(NAME, SID)
        assert not C.moved_resume_seen(NAME, "")
        monkeypatch.setattr(C, "_agents_state_map", lambda: {})
        assert not C.moved_resume_seen(NAME, SID)

    def test_a_long_continued_line_is_kept_whole(self, there):
        """Lead's #580 item 8: the continued line carries what waited for an
        asleep session and takes the place of the brief that also carried
        it. It used to be cut to 2,000 characters here, losing the tail
        while the sender took the originals off; now it lands whole."""
        rec = _land(_bundle_files())
        waited = "\n\n- Queued prompt: " + "step " * 1000 + "THE LAST STEP"
        prompt = SH.continued_prompt("laptop", "rig", "memory") + waited
        assert 2_000 < len(prompt) and not SH.too_long(prompt)
        self._arm(there, _conv(rec, prompt=prompt))
        name = tmux.to_mindflock_tmux_name("moved")
        assert "--resume %s" % SID in _launch(name)
        there.inst.Started = lambda: True
        there.live.add(SID)  # Claude Code lists the resumed conversation
        assert Hd.status_of(self.HID)["conversation"] == "continued"
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        text = there.queue["items"][0]["text"]
        assert text.startswith(prompt) and "THE LAST STEP" in text

    def test_a_continued_line_over_the_limit_is_refused_not_cut(self, there):
        """Over the limit in bytes (multi-byte text under 100,000
        characters): the conversation is not placed, and the copy keeps
        its brief whole (the summary) instead of a cut line."""
        rec = _land(_bundle_files())
        prompt = SH.continued_prompt("laptop", "rig", "memory") + "日" * 40_000
        assert len(prompt) < SH.FIRST_PROMPT_MAX_BYTES < SH.prompt_bytes(prompt)
        self._arm(there, _conv(rec, prompt=prompt))
        name = tmux.to_mindflock_tmux_name("moved")
        assert C.moved_conversation(name) == ""  # nothing placed to resume
        there.inst.Started = lambda: True
        st = Hd.status_of(self.HID)
        assert st["conversation"] == "summary"
        assert (
            "bytes, more than one prompt holds (100,000)" in st["conversation_reason"]
        )
        Hd._received(self.HID, verified=True)
        assert Hd.release(self.HID)["ok"]
        assert there.queue["items"][0]["text"] == "Continued from a summary. BRIEF"


class TestTheFirstPromptLimit:
    """Lead's #580 item 8, the receiving create: a moved session's brief over
    the limit is refused before anything is prepared, never cut."""

    def test_the_limit_is_the_house_cap_on_a_prompt(self):
        from backend.web.core import session_plan

        assert SH.FIRST_PROMPT_MAX_BYTES == session_plan.MAX_PROMPT_BYTES

    def test_a_handoff_create_over_the_limit_is_refused_first(self, monkeypatch):
        import asyncio

        from backend.web.core import session_create as SC

        def got_past(*a, **k):
            raise AssertionError("the create went on past the refusal")

        monkeypatch.setattr(SC, "resolve_place", got_past)
        monkeypatch.setattr(SC, "_check_request", got_past)
        big = "日" * 40_000  # 40,000 characters, 120,000 bytes
        resp = asyncio.run(
            SC.create({"title": "moved", "prompt": big, "handoff": {"id": "x"}})
        )
        assert resp.status_code == 413
        body = json.loads(resp.body)
        assert body["code"] == "too_long"
        assert "120,000 bytes" in body["error"] and "100,000" in body["error"]

    def test_one_within_the_limit_or_not_a_handoff_is_not_refused(self):
        from backend.web.core import session_create as SC

        assert (
            SC.handoff_prompt_refusal({"prompt": "x" * 99_000, "handoff": {}}) is None
        )
        assert SC.handoff_prompt_refusal({"prompt": "日" * 40_000}) is None
