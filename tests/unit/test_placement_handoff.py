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
        assert Hd._draft_in_box(inst, "x") is False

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
            return 200, {"ok": True, "title": "build", "queued": ["BRIEF", "also lint"]}

        monkeypatch.setattr(R, "post_json", post_json)
        srv = SimpleNamespace(
            _prompt_queue=SimpleNamespace(enqueue=lambda t, x: kept.append((t, x)))
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        got = asyncio.run(
            Hd._rollback_remote(
                {"key": "rig"}, "", hid="abc123def456", keep_into="build", brief="BRIEF"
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
        Hd._received(self.HID, state="applied", tree="t")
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
        """N3: never released (the sender died, the release got lost): the
        hold ends after RECEIVED_TTL, checked on read — the brief stays
        parked in its queue for a person."""
        from backend.web.core import input_hold as IH

        with Hd._LOCK:
            Hd._RECEIVED[self.HID]["armed_at"] = time.time() - Hd.RECEIVED_TTL - 1
        assert IH.reason("moved") == ""
        assert ("moved", {"held": True}) in here.flags
        assert Hd.received(self.HID) is None
        assert any(r["kind"] == "move.expired" for r in L.rows())

    def test_a_create_that_failed_after_arming_leaves_nothing(self, here):
        """N8: the armed session is not the one under that title (the create
        failed, or a namesake replaced it): no record, no hold."""
        from backend.web.core import input_hold as IH

        here.srv.ENGINE.instances.pop("moved")
        assert IH.reason("moved") == "" and Hd.received(self.HID) is None
        here.srv.ENGINE.instances["moved"] = SimpleNamespace(Title="moved")
        assert IH.reason("moved") == ""

    def test_abort_reads_the_queue_but_holds_until_closed(self, here):
        from backend.web.core import input_hold as IH

        got = Hd.abort(self.HID)
        assert got["queued"] == ["BRIEF"] and got["title"] == "moved"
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
        finally:
            IH.release(inst.Title)

    def test_abort_is_for_the_sender_only(self, client, monkeypatch):
        from backend.web.core import remote, remote_origin

        c, inst = client
        Hd._received("abc123def457", title="moved", state="applied", tree="t", want="t")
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
        Hd._received("abc123def456", title="moved", state="applied", tree="t", want="t")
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
        monkeypatch.setattr(Hd, "checks", lambda title, auto=False: (inst, {}))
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
