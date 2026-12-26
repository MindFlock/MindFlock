"""Carrying a CODEX conversation across devices (T-103; SPEC §13.1;
docs/placement.md "The conversation"; docs/notes/spike-resume.md B0b).

What is pinned:

- the provider names one conversation's rollout (found by id under any
  ``sessions/Y/M/D/``), refuses every other name, and says where it goes
  under the target's ``CODEX_HOME`` (the same date folders);
- the copy that travels has no ``reasoning`` records (another organization
  refuses the earlier turns' encrypted reasoning); every other line goes
  byte for byte, and the SHA-256 checks are of the bytes that travel while
  the "changed while it moved" check is of the original;
- the moved copy's launches are ``codex … -C <new folder> resume <id>``
  while its current thread is the carried one, and a normal launch is the
  generic one byte for byte;
- a whole move through the real inbox (with the E3 constant on): the
  rollout placed and resumed, the source untouched, a rollback undoing the
  placement — and the line kept "Continued from a summary", because Codex
  gives no runtime sign before its first turn that it resumed;
- with the E3 constant off (the default) nothing of the conversation is
  sent;
- a placement the target refuses (a prepared workspace, another agent) is
  "Continued from a summary".

Scratch homes only: every CODEX_HOME, worktree, inbox and marker is under
tmp_path; no real CLI runs and nothing touches a real session.
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from backend.providers import codex as X
from backend.providers import thread_markers as TM
from backend.providers.base import LaunchContext
from backend.providers.generic import GenericProvider
from backend.session import tmux
from backend.web.core import inbox as I
from backend.web.core import placement_log as L
from backend.web.core import session_handoff as SH
from tests.unit.test_carry_conversation import (  # noqa: F401 — the fixture
    NAME,
    _Carry,
    _file_sha,
    _land,
    _scratch,
    _sha,
    _tree,
    _write,
)

CID = "01a2a57a-4358-7ce1-b6fd-6e7d22111460"
ROLLOUT_NAME = "rollout-2026-12-23T19-36-23-%s.jsonl" % CID
WIRE = "transcript/2026/12/23/" + ROLLOUT_NAME
_REAL_CONFIG_DIR = X.conversation_config_dir


def _line(doc) -> bytes:
    return (json.dumps(doc) + "\n").encode()


SESSION_META = _line(
    {
        "timestamp": "2026-12-23T19:36:23.000Z",
        "type": "session_meta",
        "payload": {"id": CID, "cwd": "/old/device/acme-api"},
    }
)
USER = _line(
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": "Remember the word PELICAN-7."}],
        },
    }
)
REASONING = _line(
    {
        "type": "response_item",
        "payload": {
            "type": "reasoning",
            "summary": [{"type": "summary_text", "text": "thinking"}],
            "encrypted_content": "ENC-ISSUED-TO--ACCOUNT-A-turn8",
        },
    }
)
# A message that merely MENTIONS reasoning stays.
ASSISTANT = _line(
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "assistant",
            "content": [
                {
                    "type": "output_text",
                    "text": 'I will remember PELICAN-7 ("reasoning").',
                }
            ],
        },
    }
)
TURN = _line({"type": "turn_context", "payload": {"cwd": "/old/device/acme-api"}})
ROLLOUT = SESSION_META + USER + TURN + REASONING + ASSISTANT + b"not json\n"
STRIPPED = SESSION_META + USER + TURN + ASSISTANT + b"not json\n"
# Shapes the strip does not remove (codex-rs writes them for a compacted
# conversation): a compaction item with encrypted content, and a compacted
# record whose replacement history holds a reasoning item.
COMPACTION = _line(
    {
        "type": "response_item",
        "payload": {"type": "compaction", "encrypted_content": "ENC-COMPACTED-BY-A"},
    }
)
COMPACTED_REASONING = _line(
    {
        "type": "compacted",
        "payload": {
            "message": "The user asked me to remember PELICAN-7.",
            "replacement_history": [
                {"type": "message", "role": "user", "content": []},
                {"type": "reasoning", "summary": [], "encrypted_content": "ENC-A"},
            ],
        },
    }
)
COMPACTED_PLAIN = _line(
    {
        "type": "compacted",
        "payload": {
            "message": "The user asked me to remember PELICAN-7.",
            "replacement_history": [{"type": "message", "role": "user", "content": []}],
        },
    }
)
# Text that only MENTIONS the field names stays.
MENTIONS = _line(
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "user",
            "content": [
                {
                    "type": "input_text",
                    "text": 'Why is "encrypted_content" in a "reasoning" item?',
                }
            ],
        },
    }
)


def _rollout(home, data: bytes = ROLLOUT, name: str = ROLLOUT_NAME, day="23") -> str:
    return _write(os.path.join(home, "sessions", "2026", "12", day, name), data)


@pytest.fixture(autouse=True)
def _codex_homes(monkeypatch, _scratch):  # noqa: F811
    """The CODEX_HOME per profile id ("src" here, "dst" there), and the
    ambient one at the source's (the summary reads the rollout there)."""
    dirs = _scratch
    monkeypatch.setattr(
        X, "conversation_config_dir", lambda pid="": dirs.get(pid, dirs["src"])
    )
    monkeypatch.setenv("CODEX_HOME", dirs["src"])
    # The carry is off until owner experiment E3; these tests pin the code
    # behind it, so they turn it on (TestE3Off pins it off).
    monkeypatch.setattr(X, "E3_CODEX_COPY_PROVEN", True)
    X._ROLLOUT_PATHS.clear()
    yield dirs
    X._ROLLOUT_PATHS.clear()


def _cmd(**kw) -> str:
    ctx = dict(program="codex", workdir="", prompt="", session_name=NAME)
    ctx.update(kw)
    return X.CodexProvider(X_cfg()).build_launch_command(LaunchContext(**ctx))


def X_cfg():
    from backend.providers.config import BUILTIN_CONFIGS

    return next(c for c in BUILTIN_CONFIGS if c.name == "codex")


def _generic(**kw) -> str:
    ctx = dict(program="codex", workdir="", prompt="", session_name=NAME)
    ctx.update(kw)
    return GenericProvider(X_cfg()).build_launch_command(LaunchContext(**ctx))


# --------------------------------------------------------------------------- #
# The provider: where one rollout lives, what travels, where it goes
# --------------------------------------------------------------------------- #
class TestProvider:
    def test_the_rollout_of_one_conversation(self, tmp_path):
        home = str(tmp_path / "cx")
        path = _rollout(home)
        _rollout(home, name="rollout-2026-12-23T10-00-00-other-id.jsonl")
        _write(os.path.join(home, "auth.json"), b'{"tokens":"secret"}')
        assert X.conversation_files(home, "/any/folder", CID) == [
            ("transcript", WIRE, path)
        ]

    def test_nothing_without_one_or_with_two(self, tmp_path):
        home = str(tmp_path / "cx")
        assert X.conversation_files(home, "", CID) == []
        _rollout(home)
        assert X.conversation_files(home, "", "../etc") == []
        assert X.conversation_files(home, "", "*") == []
        _rollout(home, day="24")  # two copies of one id: not ours to pick
        assert X.conversation_files(home, "", CID) == []

    def test_a_link_is_never_followed(self, tmp_path):
        home = str(tmp_path / "cx")
        elsewhere = _rollout(str(tmp_path / "elsewhere"))
        day = os.path.join(home, "sessions", "2026", "12", "23")
        os.makedirs(day)
        os.symlink(elsewhere, os.path.join(day, ROLLOUT_NAME))
        assert X.conversation_files(home, "", CID) == []
        os.unlink(os.path.join(day, ROLLOUT_NAME))
        os.rmdir(day)
        os.symlink(os.path.dirname(elsewhere), day)  # a linked date folder
        assert X.conversation_files(home, "", CID) == []

    def test_a_shared_sessions_folder_is_read(self, tmp_path):
        shared = str(tmp_path / "shared")
        path = _rollout(shared)
        home = tmp_path / "acct"
        os.makedirs(home)
        os.symlink(os.path.join(shared, "sessions"), home / "sessions")
        [(_k, wire, _p)] = X.conversation_files(str(home), "", CID)
        assert wire == WIRE and _file_sha(_p) == _file_sha(path)

    def test_it_goes_to_the_same_date_folder_there(self, tmp_path):
        root, dst = X.conversation_dest(str(tmp_path), "/there/wt", CID, WIRE)
        assert root == os.path.join(str(tmp_path), "sessions")
        assert dst == os.path.join(root, "2026", "12", "23", ROLLOUT_NAME)

    @pytest.mark.parametrize(
        "wire",
        [
            "transcript/2026/12/23/../" + ROLLOUT_NAME,
            "transcript/../../../.bashrc",
            "transcript/2026/12/23/rollout-x-other-id.jsonl",
            "transcript/2026/12/23/rollout-x-%s.jsonl.kept-1" % CID,
            "transcript/2026/12/23/rollout-a/b-%s.jsonl" % CID,
            "transcript/2026/12/../%s" % ROLLOUT_NAME,
            "transcript/x/y/z/" + ROLLOUT_NAME,
            "transcript/2026/12/23/auth.json",
            "transcript/%s.jsonl" % CID,
            "/etc/passwd",
            "sessions/2026/12/23/" + ROLLOUT_NAME,
            "transcript\\2026\\12\\23\\" + ROLLOUT_NAME,
            "transcript//2026/12/23/" + ROLLOUT_NAME,
            "auth.json",
        ],
    )
    def test_hostile_names_are_refused(self, tmp_path, wire):
        assert X.conversation_dest(str(tmp_path), "/w", CID, wire) is None

    def test_the_copy_that_travels_has_no_reasoning(self, tmp_path):
        src = _write(str(tmp_path / "src.jsonl"), ROLLOUT)
        dst = str(tmp_path / "dst.jsonl")
        assert X.carried_bytes("transcript", src, dst) is True
        with open(dst, "rb") as f:
            assert f.read() == STRIPPED  # every other line byte for byte
        assert X.carried_bytes("todos", src, str(tmp_path / "x")) is False
        assert not os.path.exists(tmp_path / "x")

    @pytest.mark.parametrize(
        "extra",
        [
            COMPACTION,
            COMPACTED_REASONING,
            b'{"type":"response_item","payload":{"type":"reasoning","encr\n',
        ],
        ids=["compaction", "compacted-with-reasoning", "unreadable"],
    )
    def test_reasoning_that_the_strip_leaves_keeps_it_here(self, tmp_path, extra):
        """After the strip, encrypted content or a reasoning item at any
        depth (or a line that may hold one and can't be read) means the
        rollout does not travel: it could be refused on the other side after
        the session here has closed."""
        src = _write(str(tmp_path / "src.jsonl"), ROLLOUT + extra + ASSISTANT)
        with pytest.raises(X.ConversationStays) as got:
            X.carried_bytes("transcript", src, str(tmp_path / "dst.jsonl"))
        assert got.value.carry_reason == X.REASONING_STAYS
        assert X.carried_refusal("transcript", src) == X.REASONING_STAYS

    def test_a_compacted_history_without_reasoning_travels(self, tmp_path):
        data = ROLLOUT + COMPACTED_PLAIN + MENTIONS
        src = _write(str(tmp_path / "src.jsonl"), data)
        dst = str(tmp_path / "dst.jsonl")
        assert X.carried_bytes("transcript", src, dst) is True
        with open(dst, "rb") as f:
            assert f.read() == STRIPPED + COMPACTED_PLAIN + MENTIONS
        assert X.carried_refusal("transcript", dst) == ""
        # The receiving side's check refuses what was not stripped.
        assert X.carried_refusal("transcript", src) == X.REASONING_STAYS

    @pytest.mark.parametrize(
        "wire",
        [
            "transcript/2026\n/12/23/" + ROLLOUT_NAME,
            "transcript/2026/12/23/" + ROLLOUT_NAME + "\n",
            "transcript/2026/12/23/" + ROLLOUT_NAME + ".",
        ],
    )
    def test_names_are_full_matches(self, tmp_path, wire):
        assert X.conversation_dest(str(tmp_path), "/w", CID, wire) is None

    @pytest.mark.parametrize("cid", [CID + "\n", "NUL", "com1", "Lpt9", "aux"])
    def test_an_id_is_a_full_match_and_portable(self, cid):
        assert not X.valid_conversation_id(cid)

    def test_the_codex_home_is_the_launchs(self, tmp_path, monkeypatch):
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
                ({"CODEX_HOME": str(tmp_path / "work")}, ())
                if prof is acct and name == "codex"
                else ({}, ())
            ),
        )
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "mine"))
        assert _REAL_CONFIG_DIR("work") == str(tmp_path / "work")
        assert _REAL_CONFIG_DIR("") == str(tmp_path / "mine")
        monkeypatch.delenv("CODEX_HOME")
        assert _REAL_CONFIG_DIR("") == os.path.expanduser("~/.codex")  # tmp HOME

    def test_only_codex_runs_codex(self):
        assert X.conversation_matches("codex")
        assert not X.conversation_matches("claude")
        assert not X.conversation_matches("/opt/bin/my-wrapper")


# --------------------------------------------------------------------------- #
# The launch: -C <new folder> resume <that id>, and nothing else changes
# --------------------------------------------------------------------------- #
class TestLaunch:
    @pytest.fixture
    def wt(self, tmp_path):
        path = tmp_path / "there" / "acme api"
        os.makedirs(path)
        return str(path)

    def test_a_moved_session_resumes_that_id_in_its_new_folder(self, wt):
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, CID)
        cmd = _cmd(resume=False, workdir=wt)
        assert cmd.startswith(
            "codex -c check_for_update_on_startup=false -C '%s' "
            "resume %s || " % (wt, CID)
        ), cmd
        assert "--last" not in cmd
        # Every launch while that is its thread (a crash-resume, a restart).
        assert _cmd(resume=True, workdir=wt) == cmd
        assert X.moved_conversation(NAME) == CID

    def test_the_folder_is_the_launchs_own(self, wt, tmp_path):
        """A session whose folder changed after it arrived (a workspace
        move, a new worktree) resumes where it is NOW."""
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, CID)
        assert "-C '%s' resume %s ||" % (wt, CID) in _cmd(workdir=wt)
        later = str(tmp_path / "later-wt")
        os.makedirs(later)
        cmd = _cmd(resume=True, workdir=later)
        assert "-C %s resume %s ||" % (later, CID) in cmd
        assert wt not in cmd
        # Only the id is kept: no folder to go stale.
        rec = TM.marker_dir() / (NAME + ".codex-moved")
        assert json.loads(rec.read_text())["id"] == CID
        assert "cwd" not in json.loads(rec.read_text())

    def test_a_launch_that_names_no_folder_passes_the_panes(self):
        """The web relaunch names no folder; the pane starts in the session's
        folder, so the shell fills it in."""
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, CID)
        cmd = _cmd(resume=True, workdir="")
        assert ' -C "$PWD" resume %s || ' % CID in cmd, cmd
        assert X._PANE_DIR not in cmd

    def test_the_record_follows_a_rename(self):
        """``core.rename`` moves every ``<tmux name>.*`` file of the
        thread-marker folder: the record goes with the markers."""
        from backend.web.core import rename

        new = tmux.to_mindflock_tmux_name("renamed")
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, CID)
        rename._move_named_files(NAME, new, False)
        assert X.moved_conversation(NAME) == ""
        assert X.moved_conversation(new) == CID
        assert "resume %s" % CID in _cmd(session_name=new)

    def test_a_normal_launch_is_the_generic_one_byte_for_byte(self):
        for kw in (
            dict(resume=False),
            dict(resume=True),
            dict(resume=False, prompt="do it"),
            dict(resume=True, launch_args=("-c", "x=1")),
        ):
            before = _generic(**kw)
            assert _cmd(**kw) == before
            TM.record(NAME, CID)
            assert _cmd(**kw) == _generic(**kw)
            TM.clear(NAME)
        assert _cmd(resume=True).startswith(
            "codex -c check_for_update_on_startup=false resume --last || "
        )

    def test_a_new_conversation_ends_it(self):
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, CID)
        TM.record(NAME, "22222222-aaaa-4bbb-8ccc-dddddddddddd")
        assert "-C" not in _cmd(resume=True)
        assert X.moved_conversation(NAME) == ""
        TM.record(NAME, CID)  # the record went with it
        assert "-C" not in _cmd(resume=True)

    @pytest.mark.parametrize("tid", ["../x", CID + "\n", "NUL", ""])
    def test_a_bad_record_is_never_written(self, tid):
        TM.record(NAME, CID)
        X.expect_moved_conversation(NAME, tid)
        assert X.moved_conversation(NAME) == ""
        assert "-C" not in _cmd(resume=True)


# --------------------------------------------------------------------------- #
# The whole move, through the real inbox
# --------------------------------------------------------------------------- #
def _codex_carry(tmp_path, monkeypatch, dirs, target=None):
    there = target or SimpleNamespace(Title="build", Program="codex", ProfileId="dst")
    c = _Carry(tmp_path, monkeypatch, dirs, program="codex", target=there)
    c.rollout = _rollout(dirs["src"])
    TM.record(NAME, CID)
    c.before = _tree(dirs["src"])
    return c


class TestCarry:
    def test_the_rollout_is_placed_and_resumed_but_keeps_the_summary(
        self, tmp_path, monkeypatch, _scratch
    ):
        """With E3 on: the rollout travels, is placed, and the copy's launch
        resumes it — but Codex shows nothing before its first turn that
        proves it resumed, so the move says "Continued from a summary" and
        the copy's first line keeps the summary (lead's #584 item 6)."""
        c = _codex_carry(tmp_path, monkeypatch, _scratch)
        res = c.move(reason="moved by hand")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert res["conversation"] == "summary"
        assert res["conversation_label"] == "Continued from a summary"
        assert res["conversation_reason"] == SH.NO_SIGNAL
        assert L.rows()[0]["conversation"] == "summary"
        assert SH.continued_text(c.placed) == ""
        # One file arrived: the rollout without its reasoning, in the same
        # date folder of the TARGET's CODEX_HOME.
        got = _tree(_scratch["dst"])
        assert got == {
            os.path.join("sessions", "2026", "12", "23", ROLLOUT_NAME): _sha(STRIPPED)
        }
        conv = c.w.created[0]["handoff"]["conversation"]
        assert conv["agent"] == "codex" and conv["id"] == CID
        assert conv["files"] == [
            {"path": WIRE, "size": len(STRIPPED), "sha256": _sha(STRIPPED)}
        ]
        sent = b"".join(
            json.dumps(m).encode() for m in c.manifests if "conversation" in m["note"]
        )
        assert b"ENC-ISSUED-TO" not in sent
        # The copy's launches there: -C <its folder> resume <that id>.
        assert TM.read(NAME) == CID
        assert X.moved_conversation(NAME) == CID
        cmd = _cmd(resume=False, workdir=c.there_wt)
        assert "-C %s resume %s ||" % (c.there_wt, CID) in cmd
        assert conv["prompt"].startswith("Conversation continued. You were moved")
        assert c.w.created[0]["prompt"].startswith("Continued from a summary.")
        # The original is exactly as it was (reasoning and all).
        c.source_untouched()
        with open(c.rollout, "rb") as f:
            assert f.read() == ROLLOUT
        assert I.list_transfers() == []

    def test_a_rollout_that_changed_keeps_the_session_here(
        self, tmp_path, monkeypatch, _scratch
    ):
        from backend.web.core import placement_handoff as Hd

        c = _codex_carry(tmp_path, monkeypatch, _scratch)
        inner = Hd._wait_verified

        async def verified(dev, hid, timeout=0):
            got = await inner(dev, hid, timeout)
            with open(c.rollout, "ab") as f:
                f.write(USER)
            return got

        monkeypatch.setattr(Hd, "_wait_verified", verified)
        res = c.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed"
        assert "conversation changed while it moved" in res["error"]

    def test_unchanged_is_not_mistaken_for_changed(self):
        """What travels differs from the original (no reasoning), so the
        last check compares the ORIGINAL with itself."""
        import tempfile

        src = _write(os.path.join(tempfile.gettempdir(), "orig.jsonl"), ROLLOUT)
        tmp = tempfile.mkdtemp()
        col = {
            "agent": "codex",
            "files": [{"kind": "transcript", "path": WIRE, "src": src}],
        }
        wire, copies, origin = SH._snapshot(col, tmp)
        assert wire[0]["sha256"] == _sha(STRIPPED)
        assert origin == [{"sha256": _sha(ROLLOUT), "size": len(ROLLOUT)}]
        assert sorted(os.listdir(tmp)) == ["00000"]
        sent = [{"src": src, **origin[0]}]
        assert SH.conversation_changed(sent) == ""
        with open(src, "ab") as f:
            f.write(b"x\n")
        assert (
            SH.conversation_changed(sent) == "its conversation changed while it moved"
        )

    def test_a_rollback_undoes_it_there(self, tmp_path, monkeypatch, _scratch):
        c = _codex_carry(tmp_path, monkeypatch, _scratch)
        c.move()
        assert c.placed["state"] == "continued"
        SH.unplace_conversation(c.placed)
        assert _tree(_scratch["dst"]) == {}
        assert X.moved_conversation(NAME) == "" and TM.read(NAME) == ""
        assert "-C" not in _cmd(resume=True)

    @pytest.mark.parametrize(
        "there,why",
        [
            (
                SimpleNamespace(Title="build", Program="claude", ProfileId="dst"),
                "runs another agent",
            ),
            (
                SimpleNamespace(
                    Title="build", Program="codex", ProfileId="dst", Provisioned=True
                ),
                "its own script",
            ),
        ],
    )
    def test_a_placement_the_target_refuses(
        self, tmp_path, monkeypatch, _scratch, there, why
    ):
        c = _codex_carry(tmp_path, monkeypatch, _scratch, target=there)
        res = c.move()
        assert res["state"] == "done" and res["conversation"] == "summary"
        assert why in res["conversation_reason"]
        prompt = c.w.created[0]["prompt"]
        assert prompt.startswith("Continued from a summary")
        assert "PELICAN-7" in prompt  # the summary, read from the rollout
        assert _tree(_scratch["dst"]) == {}
        assert X.moved_conversation(tmux.to_mindflock_tmux_name("build")) == ""
        c.source_untouched()

    @pytest.mark.parametrize("extra", [COMPACTION, COMPACTED_REASONING])
    def test_a_compacted_conversation_continues_from_a_summary(
        self, tmp_path, monkeypatch, _scratch, extra
    ):
        c = _codex_carry(tmp_path, monkeypatch, _scratch)
        with open(c.rollout, "ab") as f:
            f.write(extra)
        c.before = _tree(_scratch["src"])
        res = c.move()
        assert res["state"] == "done" and res["conversation"] == "summary"
        assert res["conversation_reason"] == X.REASONING_STAYS
        assert "conversation" not in c.w.created[0]["handoff"]
        assert c.w.created[0]["prompt"].startswith(
            "Continued from a summary (%s)." % X.REASONING_STAYS
        )
        sent = b"".join(json.dumps(m).encode() for m in c.manifests)
        assert b"ENC-" not in sent  # nothing of it left this device
        assert _tree(_scratch["dst"]) == {}
        c.source_untouched()

    def test_the_receiver_refuses_a_rollout_with_reasoning(self, tmp_path, _scratch):
        """A sender that did not strip it: the target places nothing, and
        the copy keeps its summary."""
        rec = _land({WIRE: ROLLOUT})
        conv = {
            "agent": "codex",
            "id": CID,
            "transfer": rec["id"],
            "files": [{"path": WIRE, "size": len(ROLLOUT), "sha256": _sha(ROLLOUT)}],
            "prompt": SH.continued_prompt("laptop", "rig"),
        }
        there = SimpleNamespace(Title="build", Program="codex", ProfileId="dst")
        wt = str(tmp_path / "there-wt")
        os.makedirs(wt)
        got = SH.receive_conversation(there, "build", wt, conv, "laptop")
        assert got["state"] == "summary"
        assert got["reason"] == X.REASONING_STAYS
        assert _tree(_scratch["dst"]) == {}
        assert X.moved_conversation(NAME) == "" and SH.continued_text(got) == ""
        assert I.list_transfers() == []


# --------------------------------------------------------------------------- #
# Until owner experiment E3: nothing of a Codex conversation moves
# --------------------------------------------------------------------------- #
class TestE3Off:
    def test_off_is_the_default(self):
        import inspect

        assert "\nE3_CODEX_COPY_PROVEN = False\n" in inspect.getsource(X)

    def test_nothing_of_the_conversation_is_sent(self, tmp_path, monkeypatch, _scratch):
        monkeypatch.setattr(X, "E3_CODEX_COPY_PROVEN", False)
        c = _codex_carry(tmp_path, monkeypatch, _scratch)
        res = c.move()
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert res["conversation"] == "summary"
        assert res["conversation_reason"] == X.CARRY_OFF
        assert not any("conversation" in m["note"] for m in c.manifests)
        sent = b"".join(json.dumps(m).encode() for m in c.manifests)
        assert ROLLOUT_NAME.encode() not in sent and b"PELICAN" not in sent
        assert "conversation" not in c.w.created[0]["handoff"]
        assert c.w.created[0]["prompt"].startswith(
            "Continued from a summary (%s)." % X.CARRY_OFF
        )
        assert _tree(_scratch["dst"]) == {}
        c.source_untouched()

    def test_the_receiver_places_none_either(self, tmp_path, monkeypatch, _scratch):
        monkeypatch.setattr(X, "E3_CODEX_COPY_PROVEN", False)
        rec = _land({WIRE: STRIPPED})
        conv = {
            "agent": "codex",
            "id": CID,
            "transfer": rec["id"],
            "files": [{"path": WIRE, "size": len(STRIPPED), "sha256": _sha(STRIPPED)}],
            "prompt": SH.continued_prompt("laptop", "rig"),
        }
        there = SimpleNamespace(Title="build", Program="codex", ProfileId="dst")
        wt = str(tmp_path / "there-wt")
        os.makedirs(wt)
        got = SH.receive_conversation(there, "build", wt, conv, "laptop")
        assert got["state"] == "summary" and got["reason"] == X.CARRY_OFF
        assert _tree(_scratch["dst"]) == {}
        assert I.list_transfers() == []
