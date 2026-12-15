"""Moving a running session to another device (core.placement_handoff,
docs/placement.md "Moving a running session").

What is pinned:

- the work survives: a real git repo's uncommitted edits, new untracked
  files and a deleted file arrive byte-for-byte (same tree hash) in a clone
  of the same commit; secrets are left here, and the source is untouched;
- the receiver proves it (tree hash) or says what differs;
- the move closes nothing here before the far side proved the work, rolls
  the far side back on any failure, never rolls back once the source is
  closed, and refuses to move what is mid-turn, watched (automatic moves),
  pinned, or changed while moving;
- the routes: never a guest link; another device may only move a session
  BACK to itself, one its own placement put here.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L


def git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path):
    os.makedirs(path)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    with open(os.path.join(path, "app.py"), "w") as f:
        f.write("print('v1')\n")
    with open(os.path.join(path, "old.txt"), "w") as f:
        f.write("going away\n")
    with open(os.path.join(path, ".gitignore"), "w") as f:
        f.write("build/\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "one")
    return path


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    Hd._reset_for_tests()
    yield
    Hd._reset_for_tests()


def _dirty(src):
    with open(os.path.join(src, "app.py"), "w") as f:
        f.write("print('v2 — not committed')\n")
    with open(os.path.join(src, "notes.md"), "w") as f:
        f.write("# new, untracked\n")
    os.makedirs(os.path.join(src, "pkg"))
    with open(os.path.join(src, "pkg", "data.bin"), "wb") as f:
        f.write(bytes(range(256)))
    os.remove(os.path.join(src, "old.txt"))
    with open(os.path.join(src, ".env"), "w") as f:
        f.write("TOKEN=never-travels\n")
    os.makedirs(os.path.join(src, "build"))
    with open(os.path.join(src, "build", "out.o"), "w") as f:
        f.write("ignored\n")


SECRETS = lambda rel: "secret" if rel.endswith(".env") else None  # noqa: E731


class TestTheWorkSurvives:
    def test_round_trip_same_tree_secrets_stay(self, tmp_path):
        src = _repo(str(tmp_path / "src"))
        _dirty(src)
        before = git(src, "status", "--porcelain")
        snap = Hd.snapshot(src, SECRETS)
        # The source is untouched: same status, nothing staged or stashed.
        assert git(src, "status", "--porcelain") == before
        assert ".env" in snap["left_out"] and ".env" not in snap["changed"]
        assert {"app.py", "notes.md", "pkg/data.bin", "old.txt"} <= set(snap["changed"])
        assert not any(p.startswith("build/") for p in snap["changed"])

        dst = str(tmp_path / "dst")
        git(str(tmp_path), "clone", "-q", src, dst)
        patch = tmp_path / "handoff.patch"
        patch.write_bytes(snap["patch"])
        Hd.apply_patch(dst, str(patch))
        assert Hd.tree_of(dst) == snap["tree"]
        assert (
            open(os.path.join(dst, "app.py")).read() == "print('v2 — not committed')\n"
        )
        assert open(os.path.join(dst, "pkg", "data.bin"), "rb").read() == bytes(
            range(256)
        )
        assert not os.path.exists(os.path.join(dst, "old.txt"))
        assert not os.path.exists(os.path.join(dst, ".env"))
        # Restored UNCOMMITTED, as it was: nothing committed there either.
        assert git(dst, "rev-parse", "HEAD") == git(src, "rev-parse", "HEAD")
        assert "notes.md" in git(dst, "status", "--porcelain")

    SECRET_NAMES = (
        ".env",
        ".env.production",
        "server.pem",
        "tls.key",
        "id_rsa",
        "id_ed25519",
        ".npmrc",
        ".netrc",
        ".pypirc",
        "credentials",
        "gcp-credentials.json",
        "cert.p12",
        "cert.pfx",
        ".aws/credentials",
        ".ssh/config",
        "kubeconfig",
        "prod.kubeconfig",
        # Names git would read as a pattern or as pathspec magic: matched
        # LITERALLY ("[ab].pem" is that file, ":(exclude)a.key" is not "every
        # file but a.key").
        "[ab].pem",
        ":(exclude)a.key",
    )

    @pytest.mark.parametrize("folder", ["", "café/", "日本/deep/"])
    def test_secret_names_never_reach_the_patch(self, tmp_path, folder):
        """Review #3: with the REAL filter, every secret-looking name stays
        out — also under a folder git would print quoted (non-ASCII)."""
        from backend.web.core import send_files as SF

        src = _repo(str(tmp_path / "src"))
        for i, name in enumerate(self.SECRET_NAMES):
            path = os.path.join(src, folder + name)
            os.makedirs(os.path.dirname(path) or src, exist_ok=True)
            with open(path, "w") as f:
                f.write("SECRET-%d-must-not-travel\n" % i)
        os.makedirs(os.path.join(src, folder or "."), exist_ok=True)
        with open(os.path.join(src, folder + "readme.md"), "w") as f:
            f.write("fine to send\n")
        snap = Hd.snapshot(src, SF.classify)
        assert "SECRET-" not in snap["patch"].decode("utf-8", "replace")
        assert set(snap["left_out"]) == {folder + n for n in self.SECRET_NAMES}
        assert snap["changed"] == [folder + "readme.md"]

    def test_a_clean_tree_sends_no_patch(self, tmp_path):
        src = _repo(str(tmp_path / "src"))
        snap = Hd.snapshot(src, SECRETS)
        assert snap["patch"] == b"" and snap["tree"] == git(
            src, "rev-parse", "HEAD^{tree}"
        )

    def test_the_receiver_says_when_the_work_differs(self, tmp_path, monkeypatch):
        src = _repo(str(tmp_path / "src"))
        _dirty(src)
        snap = Hd.snapshot(src, SECRETS)
        dst = str(tmp_path / "dst")
        git(str(tmp_path), "clone", "-q", src, dst)
        patch = tmp_path / "handoff.patch"
        patch.write_bytes(snap["patch"])
        monkeypatch.setattr(Hd, "_patch_path", lambda t, f: str(patch))
        ok = Hd.receive_now(
            "s", dst, {"transfer": "t1", "file": Hd.PATCH_NAME, "tree": snap["tree"]}
        )
        # Applied and matching — "ok" only once its agent has launched.
        assert ok["state"] == "applied"
        dst2 = str(tmp_path / "dst2")
        git(str(tmp_path), "clone", "-q", src, dst2)
        with open(os.path.join(dst2, "stray.txt"), "w") as f:
            f.write("was already there\n")
        bad = Hd.receive_now(
            "s2", dst2, {"transfer": "t1", "file": Hd.PATCH_NAME, "tree": snap["tree"]}
        )
        assert bad["state"] == "failed" and "differs" in bad["error"]

    def test_the_patch_is_found_by_transfer_id_never_by_path(
        self, monkeypatch, tmp_path
    ):
        from backend.web.core import inbox

        monkeypatch.setattr(inbox, "list_transfers", lambda: [])
        with pytest.raises(ValueError):
            Hd._patch_path("../../etc", Hd.PATCH_NAME)
        with pytest.raises(ValueError):
            Hd._patch_path("t1", "../../.ssh/id_ed25519")


# --------------------------------------------------------------------------- #
# The protocol, with the far side faked
# --------------------------------------------------------------------------- #
class _World:
    def __init__(
        self,
        tmp_path,
        monkeypatch,
        *,
        verify="ok",
        change_during=False,
        refresh_fails=False,
        during=None,
        created=None,
        real=False,
    ):
        from backend.web.core import remote as R
        from backend.web.core import send_files as SF
        from backend.web.core import send_session as SS

        self.src = _repo(str(tmp_path / "src"))
        _dirty(self.src)
        self.closed_here = []
        self.rolled_back = []
        self.created = []
        self.released = []
        self.close_status = 200
        self.queue = {"build": {"enabled": True, "items": []}}
        world = self

        class _Queue:
            @staticmethod
            def get_state(t):
                return dict(world.queue.setdefault(t, {"enabled": True, "items": []}))

            @staticmethod
            def set_flags(t, enabled=None, **kw):
                if enabled is not None:
                    world.queue.setdefault(t, {"items": []})["enabled"] = enabled

            @staticmethod
            def list_queue(t):
                return list(world.queue.get(t, {}).get("items") or [])

        inst = SimpleNamespace(
            Title="build", Program="claude", Spawned=False, Path=self.src
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"build": inst}),
            _end_session_response=self._end,
            _prompt_queue=_Queue,
        )
        self.srv = srv
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(
            Hd, "_row", lambda t: {"title": t, "activity": "idle", "status": "ready"}
        )
        # No fence of its own (the real check: TestFailsClosed).
        monkeypatch.setattr(Hd, "_fenced", lambda inst, t: False)
        # Nothing typed and left unsent in its prompt box.
        self.draft = False
        monkeypatch.setattr(Hd, "_draft_in_box", lambda inst, t: self.draft)
        # What the screen says NOW (the snapshot above may lag behind it).
        self.live = {"activity": "idle", "status": "ready"}
        monkeypatch.setattr(
            Hd,
            "_live_row",
            lambda t: dict(
                self.live,
                title=t,
                queue={"pending": len(self.queue.get(t, {}).get("items") or [])},
            ),
        )
        self.aborted = []
        self.there_queue = []
        dev = {"key": "rig", "host": "ML-Rig-2023"}
        monkeypatch.setattr(SS, "resolve_device", lambda d: dev)
        monkeypatch.setattr(
            SS,
            "local_facts",
            lambda inst, title, allow_dirty=False: {
                "wt": self.src,
                "head": git(self.src, "rev-parse", "HEAD"),
                "branch": "main",
            },
        )
        monkeypatch.setattr(SF, "baseline_paths", lambda top: set())

        async def transfer(dev, manifest, sources):
            self.patch = open(sources[0], "rb").read()
            return {"id": "t1"}

        monkeypatch.setattr(SF, "transfer", transfer)

        async def ship(inst, title, dev, facts, run):
            return "git", {"title": title, "base_ref": "origin/main"}

        monkeypatch.setattr(Hd, "_ship_branch", ship)
        monkeypatch.setattr(SS, "work_summary", lambda facts: {})

        async def brief(*a, **kw):
            return "You are continuing build."

        monkeypatch.setattr(SS, "_brief", brief)

        async def create(dev, title, body, after):
            self.created.append(body)
            return "build", dict(created or {"title": "build"})

        monkeypatch.setattr(SS, "_create", create)

        async def verified(dev, name, timeout=0):
            if during is not None:
                during(self)
            if change_during:
                with open(os.path.join(self.src, "app.py"), "a") as f:
                    f.write("# typed during the move\n")
            if verify == "ok":
                return {"state": "ok", "tree": self.created[-1]["handoff"]["tree"]}
            if verify == "other-tree":
                return {"state": "ok", "tree": "0" * 40}
            return {"state": "failed", "error": verify}

        monkeypatch.setattr(Hd, "_wait_verified", verified)

        real_rollback = Hd._rollback_remote

        async def rollback(dev, name, hid="", keep_into="", brief=""):
            self.rolled_back.append(name or "id:" + hid)
            if real:
                return await real_rollback(
                    dev, name, hid=hid, keep_into=keep_into, brief=brief
                )
            return ""

        monkeypatch.setattr(Hd, "_rollback_remote", rollback)

        async def refresh(key):
            if refresh_fails:
                raise RuntimeError("the device list hiccuped")

        monkeypatch.setattr(R, "refresh_instances", refresh)

        async def post_json(dev, path, body, timeout=0):
            if path.endswith("/release"):
                world.released.append(path)
                # A move under way here releases only after the close here.
                if world.created:
                    assert world.closed_here, "released before the source closed"
                return 200, {"ok": True}
            if path.endswith("/abort"):
                world.aborted.append(path)
                return 200, {
                    "ok": True,
                    "title": "build",
                    "queued": list(world.there_queue),
                }
            return 200, {}

        monkeypatch.setattr(R, "post_json", post_json)
        monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})
        from backend.web.core import remote_origin

        monkeypatch.setattr(remote_origin, "note_placed_out", lambda d, t: None)

    async def _end(self, title, wipe=False):
        if self.close_status != 200:
            return SimpleNamespace(status_code=self.close_status)
        self.closed_here.append((title, wipe))
        return SimpleNamespace(status_code=200)

    def move(self, **kw):
        async def run(fn, *a, **k):
            return fn(*a, **k)

        return asyncio.run(Hd.move("build", "rig", run=run, **kw))


class TestMove:
    def test_done_only_after_the_far_side_proved_the_work(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        res = w.move(reason="moved by hand")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert w.closed_here == [("build", False)]  # kept its worktree here
        body = w.created[0]
        assert body["handoff"]["transfer"] == "t1" and body["handoff"]["tree"]
        assert "TOKEN" not in w.patch.decode("utf-8", "replace")
        assert ".env" in res["left_out"]
        # No account, no login, no transcript in what was sent.
        assert not {"profile_id", "launch_args", "auth", "token"} & set(body)
        assert L.rows()[0]["kind"] == "move.done"

    def test_the_target_failing_midway_rolls_back(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, verify="rig stopped answering")
        res = w.move()
        assert res["state"] == "rolled_back" and "stopped answering" in res["error"]
        assert w.rolled_back == ["build"]  # the half-made session there is closed
        assert w.closed_here == []  # and nothing here was touched
        assert "nothing lost" in L.rows()[0]["reason"]

    def test_typing_during_the_move_keeps_it_here(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, change_during=True)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed"
        assert w.closed_here == [] and w.rolled_back == ["build"]

    def test_never_rolled_back_once_it_lives_there(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, refresh_fails=True)
        res = w.move()
        assert res["state"] == "done" and w.rolled_back == []
        # A failure AFTER the close here (the log's disk is full): the session
        # lives there now — rolling that back would leave it nowhere.
        w = _World(tmp_path / "again", monkeypatch)
        real = L.record

        def record(kind, *a, **kw):
            if kind == "move.done":
                raise OSError("No space left on device")
            return real(kind, *a, **kw)

        monkeypatch.setattr(L, "record", record)
        res = w.move()
        assert res["state"] == "done" and "No space" in res["warning"], res
        assert w.rolled_back == [] and w.closed_here == [("build", False)]

    # -- review #4 / N1: one input hold, re-checked live -----------------------
    @pytest.mark.parametrize(
        "what",
        ["a queued prompt", "a message", "a new turn"],
    )
    def test_input_during_the_move_keeps_it_here(self, tmp_path, monkeypatch, what):
        from backend.web.core import input_hold as IH
        from backend.web.core import mailbox

        def arrive(w):
            # Held: every typing path refuses (core.input_hold) …
            assert Hd.moving("build") and IH.reason("build")
            # … and the queue is NOT switched off (nothing to restore later).
            assert w.queue["build"]["enabled"] is True
            if what == "a queued prompt":
                w.queue["build"]["items"] = [{"id": "q1", "text": "also lint"}]
            elif what == "a message":
                monkeypatch.setattr(mailbox, "unread_count", lambda t: 1)
            else:
                # The snapshot (_row) still says idle: only the live read sees it.
                w.live = {"activity": "working", "status": "ready"}

        w = _World(tmp_path, monkeypatch, during=arrive)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed", res
        assert w.closed_here == [] and w.rolled_back == ["build"]
        assert not Hd.moving("build")  # the hold ended with the move
        if what == "a queued prompt":  # nothing lost: still there to send
            assert w.queue["build"]["items"][0]["text"] == "also lint"

    def test_text_typed_and_not_sent_never_moves_away(self, tmp_path, monkeypatch):
        """The move closes the source: unsent text in its prompt box (typed
        before, or arriving during) keeps it here."""
        w = _World(tmp_path, monkeypatch)
        w.draft = True
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "draft", res

        def typed(w):
            w.draft = True

        w = _World(tmp_path / "again", monkeypatch, during=typed)
        res = w.move()
        assert res["state"] == "rolled_back" and "unsent text" in res["error"], res
        assert w.closed_here == []

    def test_the_prompt_box_is_read_by_its_provider(self, monkeypatch):
        from backend.web.core import draft as D

        inst = SimpleNamespace(Program="claude")
        monkeypatch.setattr(D, "_capture", lambda t: "SCREEN")
        from backend import providers

        prov = providers.resolve("claude")
        monkeypatch.setattr(type(prov), "input_draft", lambda self, s: s == "SCREEN")
        assert Hd._draft_in_box(inst, "x") is True
        monkeypatch.setattr(D, "_capture", lambda t: None)
        assert Hd._draft_in_box(inst, "x") is None  # no screen: can't tell

    def test_a_moved_sources_queue_is_left_as_it_was(self, tmp_path, monkeypatch):
        """N7: reopened from Recently closed, its queue works as before."""
        w = _World(tmp_path, monkeypatch)
        assert w.move()["state"] == "done"
        assert w.queue["build"]["enabled"] is True

    # -- review #5: a close that fails ----------------------------------------
    def test_a_failed_close_here_closes_the_copy_there(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        w.close_status = 409
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "close_failed", res
        assert w.rolled_back == ["build"] and w.released == []

    # -- review #7: queued, never started; aborted by id -----------------------
    def test_a_queued_create_there_is_not_a_start(self, tmp_path, monkeypatch):
        w = _World(
            tmp_path,
            monkeypatch,
            created={
                "title": "build",
                "queued": True,
                "status": "queued: waiting for memory",
            },
        )
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "queued", res
        assert w.rolled_back == ["build"] and w.closed_here == []

    def test_rollback_aborts_the_copy_by_id_and_keeps_what_was_queued_there(
        self, monkeypatch
    ):
        """No launch-gate cancel (it never reached a relayed request): the
        device closes the copy made for THIS move; a prompt a person queued
        on that copy comes back to the source's queue, the brief does not."""
        from backend.web.core import remote as R

        posted, kept = [], []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            return 200, {"ok": True, "title": "build", "queued": ["also lint"]}

        monkeypatch.setattr(R, "post_json", post_json)
        srv = SimpleNamespace(
            _prompt_queue=SimpleNamespace(enqueue=lambda t, x: kept.append((t, x)))
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        got = asyncio.run(
            Hd._rollback_remote(
                {"key": "rig"}, "", hid="abc123def456", keep_into="build"
            )
        )
        assert got == ""
        assert posted == ["/api/placement/handoff/abc123def456/abort"]
        assert not any("launch-gate" in p for p in posted)
        assert kept == [("build", "also lint")]

    def test_a_restart_mid_move_keeps_the_source_and_cancels_the_copy(
        self, tmp_path, monkeypatch
    ):
        import json

        from backend.web.core import send_session as SS

        w = _World(tmp_path, monkeypatch)
        os.makedirs(os.path.dirname(Hd.moves_path()), exist_ok=True)
        with open(Hd.moves_path(), "w") as f:
            json.dump(
                {
                    # Died before the name came back: aborted by id alone.
                    "build": {"id": "abc", "device": "rig", "creating": True},
                    # Closed here, then died: the copy lives — released.
                    "gone": {
                        "id": "def",
                        "device": "rig",
                        "remote_title": "gone",
                        "closed_here": "gone",
                    },
                },
                f,
            )
        Hd._reset_for_tests()
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": d})
        out = asyncio.run(Hd.recover())
        assert {o["title"]: o["state"] for o in out} == {
            "build": "rolled_back",
            "gone": "done",
        }
        assert w.rolled_back == ["id:abc"]  # only the copy that never took over
        assert [p for p in w.released if "/def/" in p]
        assert json.load(open(Hd.moves_path())) == {}

    def test_a_crash_between_close_and_record_keeps_the_copy(
        self, tmp_path, monkeypatch
    ):
        """N5: the intent is written before the close. Source gone here →
        the copy there lives (released, never closed); source still here →
        its close failed, the copy is the one that goes."""
        import json

        from backend.web.core import send_session as SS

        w = _World(tmp_path, monkeypatch)
        os.makedirs(os.path.dirname(Hd.moves_path()), exist_ok=True)
        with open(Hd.moves_path(), "w") as f:
            json.dump(
                {
                    "build": {  # still here: the close never happened
                        "id": "aaa",
                        "device": "rig",
                        "remote_title": "build",
                        "closing": True,
                    },
                    "closed": {  # gone here: closed, record not yet written
                        "id": "bbb",
                        "device": "rig",
                        "remote_title": "closed",
                        "closing": True,
                    },
                },
                f,
            )
        Hd._reset_for_tests()
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": d})
        out = {o["title"]: o["state"] for o in asyncio.run(Hd.recover())}
        assert out == {"build": "rolled_back", "closed": "done"}
        assert w.rolled_back == ["build"]
        assert [p for p in w.released if "/bbb/" in p]

    def test_the_close_is_written_down_before_it_happens(self, tmp_path, monkeypatch):
        """N5: a crash during the close finds "closing" on disk (so a source
        that is gone means the copy there lives)."""
        import json

        w = _World(tmp_path, monkeypatch)
        seen = []
        end = w._end

        async def close(title, wipe=False):
            seen.append(json.load(open(Hd.moves_path()))["build"])
            return await end(title, wipe)

        w.srv._end_session_response = close
        assert w.move()["state"] == "done"
        assert seen and seen[0].get("closing") is True

    def test_earlier_moves_survive_a_new_write_and_block_new_moves(
        self, tmp_path, monkeypatch
    ):
        """N4: the file is read before this process writes it, and no move
        starts until a restart's moves are resolved."""
        import json

        w = _World(tmp_path, monkeypatch)
        os.makedirs(os.path.dirname(Hd.moves_path()), exist_ok=True)
        with open(Hd.moves_path(), "w") as f:
            json.dump({"old": {"id": "ccc", "device": "rig", "creating": True}}, f)
        Hd._reset_for_tests()
        Hd._set("other", step="x", state="running")  # any write
        assert "old" in json.load(open(Hd.moves_path()))
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "recovering"
        with Hd._LOCK:
            Hd._MOVES.pop("other", None)

    def test_a_running_move_is_written_down(self, tmp_path, monkeypatch):
        import json

        seen = []
        w = _World(
            tmp_path,
            monkeypatch,
            during=lambda w: seen.append(json.load(open(Hd.moves_path()))),
        )
        assert w.move()["state"] == "done"
        assert seen and seen[0]["build"]["state"] == "running"
        assert seen[0]["build"]["remote_title"] == "build"
        assert json.load(open(Hd.moves_path())) == {}

    def test_a_cancelled_move_never_stays_running(self, tmp_path, monkeypatch):
        """N6: cancelled mid-move (a shutdown, a dropped task): the hold ends,
        the move leaves _MOVES, and the copy there is aborted."""

        def cancel(w):
            raise asyncio.CancelledError()

        w = _World(tmp_path, monkeypatch, during=cancel)

        async def go():
            async def run(fn, *a, **k):
                return fn(*a, **k)

            with pytest.raises(asyncio.CancelledError):
                await Hd.move("build", "rig", run=run)
            await asyncio.sleep(0.05)  # the resolve it scheduled

        asyncio.run(go())
        assert not Hd.moving("build") and "build" not in Hd._MOVES
        assert w.rolled_back == ["build"]
        assert Hd._pending() == {}

    # -- review #8: the proof --------------------------------------------------
    def test_a_different_tree_there_is_not_proof(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, verify="other-tree")
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "verify_failed"
        assert w.closed_here == [] and w.released == []

    def test_the_copy_there_starts_only_after_the_close_here(
        self, tmp_path, monkeypatch
    ):
        w = _World(tmp_path, monkeypatch)
        assert w.move()["state"] == "done"
        # post_json asserts the close came first.
        assert w.released and w.released[0].endswith("/release")
        assert w.created[0]["handoff"]["id"]  # keyed by THIS move's id

    # -- review #9: size, measured before the work ----------------------------
    def test_too_much_uncommitted_work_is_refused_before_sending(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("MINDFLOCK_HANDOFF_MAX_MB", "1")
        w = _World(tmp_path, monkeypatch)
        with open(os.path.join(w.src, "big.bin"), "wb") as f:
            f.write(os.urandom(2 * 1024 * 1024))

        def never(*a, **k):
            raise AssertionError("hashed and built the patch before measuring")

        monkeypatch.setattr(Hd, "snapshot", never)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "too_big", res
        assert "more than a move carries" in res["error"] and "2.0 MB" in res["error"]
        assert w.created == [] and not hasattr(w, "patch")

    def test_secrets_never_count_toward_the_size(self, tmp_path, monkeypatch):
        from backend.web.core import send_files as SF

        src = _repo(str(tmp_path / "src"))
        with open(os.path.join(src, "big.pem"), "wb") as f:
            f.write(b"x" * 4096)
        with open(os.path.join(src, "notes.md"), "w") as f:
            f.write("hi\n")
        assert Hd.measure(src, SF.classify) == 3

    def test_a_fenced_session_never_moves(self, tmp_path, monkeypatch):
        """Its fence (red zones) holds only on this device."""
        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_fenced", lambda inst, title: True)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "fenced"

    def test_mid_turn_watched_and_pinned_are_refused(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_row", lambda t: {"title": t, "activity": "working"})
        assert w.move()["code"] == "not_at_turn_boundary"
        monkeypatch.setattr(
            Hd,
            "_row",
            lambda t: {"title": t, "activity": "idle", "viewers": [{"id": "me"}]},
        )
        assert w.move(auto=True)["code"] == "watched"
        monkeypatch.setattr(Hd, "_row", lambda t: {"title": t, "activity": "idle"})
        from backend.web.core import placement_store as S

        monkeypatch.setattr(S, "repo_rule", lambda key: {"stays": True})
        assert w.move()["code"] == "pinned"
        assert w.created == [] and w.closed_here == []


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
class TestReceiving:
    """The copy made on the target: held until ITS sender releases it."""

    HID = "abc123def456"

    @pytest.fixture
    def here(self, monkeypatch):
        flags = []
        inst = SimpleNamespace(Title="moved", OnWorktreeReady=None)
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moved": inst}),
            _prompt_queue=SimpleNamespace(
                set_flags=lambda t, **k: flags.append((t, k)),
                list_queue=lambda t: [{"id": "1", "text": "BRIEF"}],
            ),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        err = Hd.arm_receive(
            inst,
            "moved",
            {"id": self.HID, "transfer": "", "file": Hd.PATCH_NAME, "tree": "t"},
            in_place=False,
            repo_path="",
        )
        assert err == ""
        return SimpleNamespace(inst=inst, srv=srv, flags=flags)

    def test_held_from_the_create_until_its_sender_releases(self, here):
        from backend.web.core import input_hold as IH
        from backend.session.tmux import tmux

        assert IH.reason("moved") and IH.reason(tmux.to_mindflock_tmux_name("moved"))
        Hd._received(self.HID, state="applied", tree="t", verified=True)
        assert Hd.release(self.HID)["ok"]
        assert not IH.reason("moved") and Hd.received(self.HID) is None

    def test_a_queue_toggle_or_new_prompt_never_starts_it(self, here, monkeypatch):
        """N2: the queue's flags do not decide it — the hold does, and only
        the release (sender-only route) ends it."""
        from backend.web.core import input_hold as IH
        from backend.web.core import prompt_queue as PQ

        PQ.enqueue("moved", "typed on the phone")
        PQ.set_flags("moved", enabled=True, held=False)
        assert IH.reason("moved")

    def test_an_unreleased_handoff_expires_into_a_parked_brief(self, here, monkeypatch):
        """N3 / L2 / L4: never released (the sender died, the release got
        lost): after RECEIVED_TTL, checked on read, the brief is PARKED while
        the input is still held, then the hold ends; a To-do says plainly the
        original may still run on the sender; the record stays (expired) so
        that sender can still release or abort it."""
        from backend.web.addons.todo import store as todos
        from backend.web.core import input_hold as IH

        Hd._received(self.HID, **{"from": "laptop"})
        seen_held = []
        here.srv._prompt_queue.set_flags = lambda t, **k: (
            seen_held.append(bool(IH._HELD.get(t))),
            here.flags.append((t, k)),
        )
        with Hd._LOCK:
            Hd._RECEIVED[self.HID]["armed_at"] = time.time() - Hd.RECEIVED_TTL - 1
        assert IH.reason("moved") == ""
        assert ("moved", {"held": True, "enabled": False}) in here.flags
        assert seen_held == [True]  # parked BEFORE the hold went
        assert Hd.received(self.HID)["state"] == "expired"
        assert any(r["kind"] == "move.expired" for r in L.rows())
        todo = [i for i in todos.list_items() if i.get("session") == "moved"]
        assert todo and "the original may still be running on laptop" in todo[0]["text"]
        # The sender comes back (it had closed its own): release unparks it.
        with Hd._LOCK:
            Hd._RECEIVED[self.HID]["verified"] = True
        assert Hd.release(self.HID)["ok"]
        assert here.flags[-1] == ("moved", {"held": False, "enabled": True})
        assert not [
            i
            for i in todos.list_items()
            if i.get("session") == "moved" and not i.get("done")
        ]

    def test_a_sender_back_after_expiry_can_still_abort(self, here):
        """L2: the sender was offline past the TTL, restarts, finds its
        source alive and rolls back: the expired copy is still known by id,
        so it is aborted (and closed) — and the To-do with it."""
        from backend.web.addons.todo import store as todos
        from backend.web.core import input_hold as IH

        Hd._received(self.HID, **{"from": "laptop"})
        with Hd._LOCK:
            Hd._RECEIVED[self.HID]["armed_at"] = time.time() - Hd.RECEIVED_TTL - 1
        assert IH.reason("moved") == ""  # expired: parked, hold off
        got = Hd.abort(self.HID)
        assert got["ok"] and not got.get("gone") and got["title"] == "moved"
        Hd.forget_received("moved")  # the route closes the copy, then this
        assert Hd.received(self.HID) is None
        assert not [
            i
            for i in todos.list_items()
            if i.get("session") == "moved" and not i.get("done")
        ]

    def test_an_expired_copy_renamed_here_keeps_its_record(self, here):
        """Rename: an expired copy may be renamed (it is no longer held); its
        record and To-do follow it, so the sender's release reaches it."""
        from backend.web.addons.todo import store as todos
        from backend.web.core import input_hold as IH
        from backend.web.core import rename as RN

        Hd._received(self.HID, **{"from": "laptop"})
        with Hd._LOCK:
            Hd._RECEIVED[self.HID]["armed_at"] = time.time() - Hd.RECEIVED_TTL - 1
        IH.reason("moved")  # the sweep: expired
        assert "placement_received.json" in RN.registered_files()
        here.srv.ENGINE.instances["renamed"] = here.srv.ENGINE.instances.pop("moved")
        RN._rename_stores("moved", "renamed")
        assert Hd.received(self.HID)["title"] == "renamed"
        open_ = [i for i in todos.list_items() if not i.get("done")]
        assert [i["session"] for i in open_ if "laptop" in i["text"]] == ["renamed"]

    def test_the_hold_survives_a_restart_of_this_device(self, here, monkeypatch):
        """L1: the record is on disk; a restart (memory gone) holds the
        copy again before anything can type, and binds it to its session."""
        import json

        from backend.web.core import input_hold as IH

        Hd._received(self.HID, state="applied", tree="t", verified=True)
        assert json.load(open(Hd.received_path()))[self.HID]["title"] == "moved"
        # The restart: every in-memory trace is gone.
        with Hd._LOCK:
            Hd._RECEIVED.clear()
            Hd._RECEIVED_INST.clear()
            Hd._RECEIVED_LOADED = False
        IH._reset_for_tests()
        assert IH.reason("moved")  # held again, from the file
        assert Hd.status_of(self.HID)["state"] in ("ok", "pending")
        assert Hd.release(self.HID)["ok"]  # its sender can still release it
        assert not IH.reason("moved")

    def test_a_copy_that_was_never_saved_is_closed_after_a_restart(
        self, here, monkeypatch
    ):
        """L1 (4g): this device restarted before the copy was saved, so no
        session came back — but its agent may still run in tmux. It ends;
        the original stays with the sender (which waits, then rolls back)."""
        from backend.web.core import input_hold as IH

        killed, removed = [], []
        here.srv._kill_agent_session = lambda t: killed.append(t)
        here.srv._kill_named_session = lambda n: killed.append(n)
        here.srv._shell_tmux_name = lambda t: "shell_" + t
        here.srv._prompt_queue.remove_item = lambda t, i: removed.append((t, i))
        Hd.note_brief("moved", "BRIEF")
        with Hd._LOCK:
            Hd._RECEIVED.clear()
            Hd._RECEIVED_INST.clear()
            Hd._RECEIVED_LOADED = False
        IH._reset_for_tests()
        here.srv.ENGINE.instances.pop("moved")
        assert IH.reason("moved") == ""
        assert killed == ["moved", "shell_moved"] and removed == [("moved", "1")]
        assert Hd.received(self.HID) is None
        assert any(r["kind"] == "move.orphan_closed" for r in L.rows())

    def test_release_unparks_only_what_the_move_parked(self, here):
        """A worker order that parked the brief keeps it parked."""
        Hd.note_brief("moved", "BRIEF", order_held=True)
        Hd._received(self.HID, state="applied", tree="t", verified=True)
        here.flags.clear()
        assert Hd.release(self.HID)["ok"] and here.flags == []

    def test_a_failed_tree_is_never_released(self, here):
        Hd._received(self.HID, state="failed", tree="other", verified=False)
        assert not Hd.release(self.HID)["ok"]

    def test_a_create_that_failed_after_arming_leaves_nothing(self, here):
        """N8: the armed session is not the one under that title (the create
        failed, or a namesake replaced it): no record, no hold."""
        from backend.web.core import input_hold as IH

        here.srv.ENGINE.instances.pop("moved")
        assert IH.reason("moved") == "" and Hd.received(self.HID) is None
        here.srv.ENGINE.instances["moved"] = SimpleNamespace(Title="moved")
        assert IH.reason("moved") == ""

    def test_abort_reads_the_queue_but_holds_until_closed(self, here):
        """L5: the brief is tagged by its queue item's id: it never comes
        back to the sender as a person's prompt, whatever its text became."""
        from backend.web.core import input_hold as IH

        here.srv._prompt_queue.list_queue = lambda t: [
            {"id": "1", "text": "BRIEF"},
            {"id": "2", "text": "typed on the phone"},
        ]
        Hd.note_brief("moved", "BRIEF")
        assert Hd.received(self.HID)["brief_ids"] == ["1"]
        here.srv._prompt_queue.list_queue = lambda t: [
            {"id": "1", "text": "BRIEF\n\n(sent from laptop)"},  # a footer here
            {"id": "2", "text": "typed on the phone"},
        ]
        got = Hd.abort(self.HID)
        assert got["queued"] == ["typed on the phone"] and got["title"] == "moved"
        assert IH.reason("moved")  # still held: the route closes it first
        Hd.forget_received("moved")
        assert not IH.reason("moved")


class TestInputPaths:
    """Every path that types checks the one hold (review #4)."""

    @pytest.fixture
    def held(self, monkeypatch):
        from backend.web.core import input_hold as IH
        from backend.web.core import proc

        def no_tmux(*a, **k):
            raise AssertionError("typed into a session that is moving")

        monkeypatch.setattr(proc, "run_capped", no_tmux)
        IH.hold("moving-one", "being moved to rig")
        yield
        IH.release("moving-one")

    def test_send_answer_dictation_never_type(self, held):
        from backend.session.tmux import tmux
        from backend.web.core import agent_io, agent_sessions

        name = tmux.to_mindflock_tmux_name("moving-one")
        assert agent_sessions._send_to_agent(name, "hello") is False
        assert agent_io.send_answer(name, "y", ["Enter"]) is False
        assert agent_io.send_dictation(name, 0, "word") is False

    def test_the_queue_drain_waits(self, held, monkeypatch):
        from backend.web.core import prompt_queue as PQ
        from backend.web.core import queue_driver as QD

        PQ.enqueue("moving-one", "later")
        inst = SimpleNamespace(Title="moving-one")
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moving-one": inst}),
            _agent_activity=lambda i, t: (_ for _ in ()).throw(
                AssertionError("the drain went past the hold")
            ),
        )
        monkeypatch.setattr(QD, "_server", lambda: srv)
        monkeypatch.setattr(QD, "_typing_held", lambda i, t: False)
        QD._drain_one_queue("moving-one")
        assert [i["text"] for i in PQ.list_queue("moving-one")] == ["later"]


class TestRelaunchAndHelpers:
    """L7: no relaunch, Escape, shell keys or autopilot step while held."""

    @pytest.fixture
    def held(self):
        from backend.web.core import input_hold as IH

        IH.hold("moving-one", "being moved to rig")
        yield
        IH.release("moving-one")

    def test_no_agent_is_relaunched_while_it_moves(self, held, monkeypatch):
        from backend.web import server
        from backend.web.core import agent_sessions as AS

        monkeypatch.setattr(server, "_live_session_name", lambda n: None)
        inst = SimpleNamespace(
            Title="moving-one",
            GetWorktreePath=lambda: (_ for _ in ()).throw(
                AssertionError("went on to relaunch it")
            ),
        )
        monkeypatch.setattr(AS, "_is_paused", lambda i: False)
        name, err = AS._ensure_agent_session(inst, "moving-one")
        assert err == AS.MOVING_REFUSED

    def test_a_live_agent_is_still_attached(self, held, monkeypatch):
        from backend.web import server
        from backend.web.core import agent_sessions as AS

        monkeypatch.setattr(server, "_live_session_name", lambda n: n)
        name, err = AS._ensure_agent_session(SimpleNamespace(), "moving-one")
        assert err is None

    def test_the_terminals_drop_keys_and_say_why(self, held, monkeypatch):
        """Both terminals (the agent's and its shell's ``_gate``) drop a key
        with this notice; a held agent's socket closes 4410 "being moved"."""
        import inspect
        import json

        from fastapi.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect

        from backend.web import server
        from backend.web.core import agent_sessions as AS

        assert server._moving_notice("moving-one") == (
            "moving-one is being moved to rig — type once the move is done"
        )
        assert server._moving_notice("not-moving") == ""
        src = inspect.getsource(server.shell_ws) + inspect.getsource(server.terminal_ws)
        assert src.count("_moving_notice(title)") == 2
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        inst = SimpleNamespace(Title="moving-one", Program="claude", Path="/x")
        monkeypatch.setattr(server.ENGINE, "instances", {"moving-one": inst})
        monkeypatch.setattr(
            server,
            "ensure_terminal_session",
            lambda inst, title: ("mindflock_moving-one", AS.MOVING_REFUSED),
        )
        with TestClient(server.app).websocket_connect(
            "/api/instances/moving-one/terminal"
        ) as ws:
            assert json.loads(ws.receive_text())["message"] == AS.MOVING_REFUSED
            with pytest.raises(WebSocketDisconnect) as ei:
                ws.receive_text()
        assert ei.value.code == 4410 and ei.value.reason == "being moved"

    def test_no_escape_into_it(self, held, monkeypatch):
        from backend.session.tmux import tmux
        from backend.web.core import agent_sessions as AS
        from backend.web.core import proc

        monkeypatch.setattr(
            proc,
            "run_capped",
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("typed Escape")),
        )
        name = tmux.to_mindflock_tmux_name("moving-one")
        assert AS._send_escape_to_agent(name) is False

    def test_autopilot_waits_for_the_move(self, held, monkeypatch):
        from backend.web.core import autopilot_driver as AP

        monkeypatch.setattr(
            AP,
            "_autopilot_observe",
            lambda t: (_ for _ in ()).throw(AssertionError("autopilot acted")),
        )
        asyncio.run(AP._autopilot_step("moving-one"))


class TestFailsClosed:
    """L6: a fence or a prompt box that can't be read never lets it move by
    itself, and a person is asked first."""

    def test_the_fence_is_read_from_every_store(self, tmp_path, monkeypatch):
        from backend.config import red_zones as rz
        from backend.web.core import autopilot_driver as AP
        from backend.web.core import worker_order as WO

        inst = SimpleNamespace(
            Started=lambda: True, GetWorktreePath=lambda: str(tmp_path), Parent=""
        )
        monkeypatch.setattr(AP, "_run_member", lambda t: None)
        monkeypatch.setattr(rz, "session_fences", lambda wt: {})
        assert Hd._fenced(inst, "w") is False
        key = rz._session_key("mindflock_w")
        monkeypatch.setattr(rz, "session_fences", lambda wt: {key: {}})
        assert Hd._fenced(inst, "w") is True  # written by worker order / team run
        monkeypatch.setattr(rz, "session_fences", lambda wt: {})
        inst.Parent = "lead"
        monkeypatch.setattr(WO, "load", lambda: {})
        monkeypatch.setattr(WO, "parent_rec", lambda d, p, c: {"workers": {}})
        monkeypatch.setattr(
            WO, "worker_rec", lambda rec, t: {"fence": {"only": ["src/"]}}
        )
        assert Hd._fenced(inst, "w") is True  # kept for a folder not made yet
        monkeypatch.setattr(WO, "worker_rec", lambda rec, t: None)
        monkeypatch.setattr(AP, "_run_member", lambda t: {"id": "r1"})
        assert Hd._fenced(inst, "w") is True  # its team run fences it

        def boom(wt):
            raise OSError("unreadable")

        monkeypatch.setattr(rz, "session_fences", boom)
        assert Hd._fenced(inst, "w") is None

    def test_a_box_that_cant_be_read_is_unknown(self, monkeypatch):
        from backend import providers
        from backend.web.core import draft as D

        monkeypatch.setattr(D, "_capture", lambda t: "SCREEN")
        # A CLI whose box can't be read (the base provider's answer).
        assert Hd._draft_in_box(SimpleNamespace(Program="no-such-cli"), "x") is None
        prov = providers.resolve("claude")
        monkeypatch.setattr(type(prov), "input_draft", lambda self, s: None)
        assert Hd._draft_in_box(SimpleNamespace(Program="claude"), "x") is None

    @pytest.mark.parametrize("what", ["fence", "box"])
    def test_auto_never_moves_and_a_person_is_asked(self, tmp_path, monkeypatch, what):
        w = _World(tmp_path, monkeypatch)
        if what == "fence":
            monkeypatch.setattr(Hd, "_fenced", lambda inst, t: None)
        else:
            monkeypatch.setattr(Hd, "_draft_in_box", lambda inst, t: None)
        with pytest.raises(Hd.Refusal) as auto:
            Hd.checks("build", auto=True)
        assert auto.value.code == "unchecked" and not auto.value.extra.get("ask")
        with pytest.raises(Hd.Refusal) as ask:
            Hd.checks("build")
        assert ask.value.code == "unchecked" and ask.value.extra.get("ask")
        assert "Move it anyway?" in ask.value.message
        Hd.checks("build", unchecked_ok=True)  # the person said move anyway
        res = w.move(unchecked_ok=True)
        assert res["state"] == "done", res

    def test_an_unreadable_box_at_the_close_keeps_it_here(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        calls = []

        def box(inst, t):
            calls.append(1)
            return False if len(calls) == 1 else None

        monkeypatch.setattr(Hd, "_draft_in_box", box)
        res = w.move()
        assert res["state"] == "rolled_back" and "could not be read" in res["error"]


class TestSenderSurvives:
    def test_gone_is_never_taken_for_closed(self, monkeypatch):
        """L1/L2: the device has no record of the move ("gone": it forgot it,
        or it expired) — the copy is closed by NAME, never assumed closed."""
        from backend.web.core import remote as R

        posted = []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            if path.endswith("/abort"):
                return 200, {"ok": True, "gone": True}
            return 200, {"ok": True}

        monkeypatch.setattr(R, "post_json", post_json)
        got = asyncio.run(
            Hd._rollback_remote({"key": "rig"}, "build", hid="abc123def456")
        )
        assert got == ""
        assert posted == [
            "/api/placement/handoff/abc123def456/abort",
            "/api/instances/build/close",
        ]

    def test_the_proof_rides_out_a_device_restart(self, monkeypatch):
        """L1: a device restarting mid-move stops answering for a while; the
        sender waits (its record survives) instead of rolling back at once."""
        from backend.web.core import remote as R

        answers = [(0, None)] * 12 + [(200, {"state": "ok", "tree": "t"})]

        async def get_json(dev, path, timeout=0):
            return answers.pop(0)

        monkeypatch.setattr(R, "get_json", get_json)
        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.0)
        got = asyncio.run(Hd._wait_verified({"key": "rig"}, "abc123def456"))
        assert got["state"] == "ok"

    def test_a_copy_lost_to_a_restart_fails_after_the_wait(self, monkeypatch):
        """4g: the device came back without the copy (404): not an instant
        failure — the same wait as silence — then a plain error."""
        from backend.web.core import remote as R

        async def get_json(dev, path, timeout=0):
            return 404, {"error": "no such handoff"}

        monkeypatch.setattr(R, "get_json", get_json)
        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.0)
        monkeypatch.setattr(Hd, "VERIFY_SILENCE_S", 0.05)
        got = asyncio.run(Hd._wait_verified({"key": "rig"}, "abc123def456"))
        assert got == {"state": "failed", "error": "rig lost the copy (it restarted)"}

    def test_a_cancelled_resolve_keeps_the_record(self, tmp_path, monkeypatch):
        """L3: a shutdown that cancels the resolve of a cancelled move keeps
        it written down for the next start."""
        import json

        async def never(m):
            await asyncio.sleep(3600)

        monkeypatch.setattr(Hd, "_resolve_one", never)
        rec = {"title": "build", "id": "abc", "device": "rig", "creating": True}
        with Hd._LOCK:
            Hd._load_pending()["build"] = rec
            Hd._persist()

        async def go():
            Hd._spawn_resolve(rec)
            await asyncio.sleep(0.05)
            for t in asyncio.all_tasks():
                if t is not asyncio.current_task():
                    t.cancel()
            await asyncio.sleep(0.05)

        asyncio.run(go())
        assert "build" in json.load(open(Hd.moves_path()))
        assert "build" in Hd._pending()


class TestRoutes:
    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        from fastapi.testclient import TestClient

        from backend.web import server

        inst = SimpleNamespace(Title="moved", CreatedAt=None)
        monkeypatch.setattr(server.ENGINE, "instances", {"moved": inst})
        return TestClient(server.app), inst

    def test_input_routes_while_it_moves(self, client, monkeypatch):
        """Review #4: a prompt waits in the queue (the answer says queued, so
        no client — desktop, phone, voice — loses the person's text); live
        typing, answers and a wake are refused; rename too."""
        from backend.web import server
        from backend.web.core import input_hold as IH
        from backend.web.core import prompt_queue as PQ
        from backend.web.core import rename as RN

        c, inst = client
        IH.hold(inst.Title, "being moved to rig")
        try:
            r = c.post("/api/instances/%s/send" % inst.Title, json={"text": "hi"})
            assert r.status_code == 200 and r.json()["queued"] and r.json()["moving"]
            assert [i["text"] for i in PQ.list_queue(inst.Title)] == ["hi"]
            for body in (
                {"text": "hi", "submit": False},
                {"enter": True},
                {"voice": True, "submit": False, "erase": 1, "text": "x"},
            ):
                r = c.post("/api/instances/%s/send" % inst.Title, json=body)
                assert r.status_code == 409 and r.json().get("moving"), (body, r.text)
            r = c.post(
                "/api/instances/%s/answer" % inst.Title, json={"keys": ["Enter"]}
            )
            assert r.status_code == 409 and r.json().get("moving"), r.text
            r = c.post("/api/instances/%s/wake" % inst.Title, json={})
            assert r.status_code == 409 and r.json().get("moving"), r.text
            item = PQ.list_queue(inst.Title)[0]["id"]
            r = c.post(
                "/api/instances/%s/queue/send_now" % inst.Title, json={"id": item}
            )
            assert r.status_code == 409 and r.json().get("moving"), r.text
            assert [i["text"] for i in PQ.list_queue(inst.Title)] == ["hi"]
            res = RN.rename_session(server, inst.Title, inst.Title + "-2")
            assert res.status == 409 and res.body.get("moving")
            # L7: nothing stops, relaunches, closes or sends it away meanwhile.
            for verb, path, body in (
                ("post", "pause", None),
                ("post", "resume", {}),
                ("post", "revive", {}),
                ("post", "revive-send", {"text": "x"}),
                ("post", "sleep", None),
                ("post", "profile", {"profile_id": "work"}),
                ("post", "close", None),
                ("post", "send-to-device", {"device": "rig"}),
                ("post", "move-to-repo", {"repo_path": "/x"}),
                ("delete", "", None),
            ):
                url = "/api/instances/%s" % inst.Title + ("/" + path if path else "")
                r = (
                    c.delete(url)
                    if verb == "delete"
                    else c.post(url, json=body) if body is not None else c.post(url)
                )
                assert r.status_code == 409 and r.json().get("moving"), (path, r.text)
        finally:
            IH.release(inst.Title)

    def test_abort_is_for_the_sender_only(self, client, monkeypatch):
        from backend.web.core import remote, remote_origin

        c, inst = client
        Hd._received(
            "abc123def457",
            title="moved",
            state="applied",
            tree="t",
            want="t",
            verified=True,
        )
        Hd._RECEIVED_INST["abc123def457"] = inst
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        monkeypatch.setattr(
            remote_origin, "caller", lambda request: {"device": "intruder"}
        )
        monkeypatch.setattr(
            remote_origin, "placed_from", lambda t, i: {"device": "laptop"}
        )
        r = c.post("/api/placement/handoff/abc123def457/abort")
        assert r.status_code == 403 and Hd.received("abc123def457") is not None

    def test_handoff_status_and_release_only_for_the_sender(self, client, monkeypatch):
        """Review #8: the record is the move's id; only this device or the
        device whose placement made the session may read or release it."""
        from backend.web.core import remote, remote_origin

        c, inst = client
        Hd._received(
            "abc123def456",
            title="moved",
            state="applied",
            tree="t",
            want="t",
            verified=True,
        )
        Hd._RECEIVED_INST["abc123def456"] = inst
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        monkeypatch.setattr(
            remote_origin,
            "caller",
            lambda request: {"device": "intruder", "verified": True},
        )
        monkeypatch.setattr(
            remote_origin,
            "placed_from",
            lambda t, i: {"device": "laptop", "verified": True},
        )
        assert c.get("/api/placement/handoff/abc123def456").status_code == 403
        assert c.post("/api/placement/handoff/abc123def456/release").status_code == 403
        monkeypatch.setattr(
            remote_origin,
            "caller",
            lambda request: {"device": "laptop", "verified": True},
        )
        r = c.get("/api/placement/handoff/abc123def456")
        # Applied, but its agent has not launched: not "ok" yet.
        assert r.status_code == 200 and r.json()["state"] == "pending"
        from backend.web.core import input_hold as IH

        IH.hold("moved", "being handed over")
        r = c.post("/api/placement/handoff/abc123def456/release")
        assert r.status_code == 200 and r.json()["ok"]
        assert not IH.reason("moved")  # its agent may start on the brief now
        assert Hd.received("abc123def456") is None  # cleared
        assert c.get("/api/placement/handoff/abc123def456").status_code == 404

    def test_another_device_may_only_move_it_back_to_itself(self, client, monkeypatch):
        from backend.web.core import remote, remote_origin

        c, inst = client
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        monkeypatch.setattr(
            remote_origin,
            "caller",
            lambda request: {"device": "laptop", "verified": True},
        )
        started = []
        monkeypatch.setattr(Hd, "checks", lambda title, **kw: (inst, {}))
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda title, device, **kw: started.append(device) or {"state": "running"},
        )
        # Not placed here by anyone: refused.
        monkeypatch.setattr(remote_origin, "placed_from", lambda title, inst=None: None)
        r = c.post("/api/instances/moved/handoff", json={"device": "laptop"})
        assert r.status_code == 403 and r.json()["code"] == "not_origin"
        # Placed here by the laptop: back to the laptop only.
        monkeypatch.setattr(
            remote_origin,
            "placed_from",
            lambda title, inst=None: {"device": "laptop", "verified": True},
        )
        r = c.post("/api/instances/moved/handoff", json={"device": "mac"})
        assert r.status_code == 403
        r = c.post("/api/instances/moved/handoff", json={"device": "laptop"})
        assert r.status_code == 202 and started == ["laptop"]

    def test_proposals_and_undo_are_this_devices_own(self, client, monkeypatch):
        from backend.web.core import remote

        c, _inst = client
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        for path in (
            "/api/placement/moves/x/undo",
            "/api/placement/proposals/x/accept",
            "/api/placement/proposals/x/dismiss",
        ):
            r = c.post(path)
            assert r.status_code == 403 and r.json()["code"] == "remote", path


# --------------------------------------------------------------------------- #
# Offload: fair-share's candidates → off / ask (one click) / on (with Undo)
# --------------------------------------------------------------------------- #
class TestOffload:
    @pytest.fixture
    def world(self, monkeypatch):
        from backend.web.core import events
        from backend.web.core import placement as P
        from backend.web.core import placement_offload as O

        O._reset_for_tests()
        rows = [
            {"title": "suite", "activity": "idle", "path": "/r", "program": "claude"}
        ]
        monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
        monkeypatch.setattr(
            P,
            "advise",
            lambda task: {
                "device": "rig",
                "label": "ML-Rig-2023",
                "here": False,
                "blocked": False,
                "reason": "Auto → ML-Rig-2023: 12 free cores",
            },
        )
        moved, emitted = [], []
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda t, d, **kw: moved.append((t, d, kw)) or {"state": "running"},
        )
        monkeypatch.setattr(
            events.BUS, "emit", lambda ev, **kw: emitted.append((ev, kw))
        )
        yield SimpleNamespace(O=O, P=P, rows=rows, moved=moved, emitted=emitted)
        O._reset_for_tests()

    # fair-share's offload shape (docs/scheduling.md "Placement seam").
    CAND = [
        {
            "title": "suite",
            "cores": 3.1,
            "weight": 20,
            "since": 0,
            "background": True,
            "turn_idle": True,
            "why": "heavy and slowed for 180 s",
        }
    ]

    def test_ask_proposes_once_and_a_click_moves(self, world):
        made = world.P.offer_offload(self.CAND)
        assert made and made[0]["mode"] == "ask" and world.moved == []
        assert any(ev == "placement.move_proposed" for ev, _ in world.emitted)
        assert world.P.offer_offload(self.CAND) == []  # not asked twice
        pid = world.O.proposals()[0]["id"]
        world.O.accept(pid)
        assert world.moved and world.moved[0][:2] == ("suite", "rig")
        assert world.moved[0][2]["auto"] is False  # a person confirmed it

    def test_on_moves_it_with_undo(self, world, monkeypatch):
        made = world.O.consider(self.CAND, mode="on")
        assert made[0]["mode"] == "on"
        assert world.moved[0][2]["auto"] is True

    def test_off_only_logs(self, world):
        assert world.O.consider(self.CAND, mode="off") == []
        assert world.moved == [] and L.rows()[0]["kind"] == "offload.skipped"

    def test_watched_or_mid_turn_or_foreground_never_moves(self, world):
        world.rows[0]["viewers"] = [{"id": "me"}]
        assert world.O.consider(self.CAND, mode="on") == []
        world.rows[0].pop("viewers")
        busy = [dict(self.CAND[0], turn_idle=False)]
        assert world.O.consider(busy, mode="on") == []
        fg = [dict(self.CAND[0], background=False)]
        assert world.O.consider(fg, mode="on") == []
        assert world.moved == []

    def test_own_watch_stands_down_when_fair_share_watches(self, world, monkeypatch):
        """Fair share calls offer_offload itself: the overload watch here must
        not act too, or a session could be proposed (or moved) twice."""
        from backend.web.core import placement_headroom as H

        hot = {
            "cpu": {"level": "overloaded", "free_cores": 0},
            "memory": {"level": "ok"},
            "heavy": self.CAND,
        }
        monkeypatch.setattr(H, "headroom", lambda: hot)
        monkeypatch.setattr(world.O, "_fair_share_drives", lambda: True)
        for t in (0, world.O.SUSTAIN + 1, world.O.SUSTAIN * 3):
            assert world.O.tick(now=1000.0 + t) == []
        assert world.moved == [] and world.O.proposals() == []
        # …and without fair share the same sustained overload proposes.
        monkeypatch.setattr(world.O, "_fair_share_drives", lambda: False)
        world.O.tick(now=5000.0)
        made = world.O.tick(now=5000.0 + world.O.SUSTAIN + 1)
        assert made and world.O.proposals()
