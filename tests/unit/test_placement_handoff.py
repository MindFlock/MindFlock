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

_REAL_TMUX_ACTIVITY = Hd._tmux_activity


@pytest.fixture(autouse=True)
def _no_real_tmux_activity(monkeypatch):
    """_in_use reads the copy's tmux activity: never the developer's real
    tmux server here (the real read: test_tmux_activity_is_a_clients_input)."""
    monkeypatch.setattr(Hd, "_tmux_activity", lambda name: None)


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


def json_dumps(obj) -> str:
    import json

    return json.dumps(obj, default=str)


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
        # Its agent runs (the real check: TestRelaunchAndHelpers).
        self.not_running = ""
        monkeypatch.setattr(Hd, "_not_running", lambda inst, t: self.not_running)
        # Still verified there right before the close (unless a test says).
        self.there_now = ""

        async def still_wanted(dev, hid):
            return self.there_now

        monkeypatch.setattr(Hd, "_still_wanted_there", still_wanted)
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
        self.abort_bodies = []
        self.there_queue = []
        # A computer on this MindFlock (its hello says how a session moves in).
        dev = {"key": "rig", "host": "ML-Rig-2023", "moves": R.MOVE_PROTO}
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

        self.transfers = []

        async def transfer(dev, manifest, sources):
            self.transfers.append(manifest)
            self.patch = open(sources[0], "rb").read()
            return {"id": "t1"}

        monkeypatch.setattr(SF, "transfer", transfer)

        self.shipped = []

        async def ship(inst, title, dev, facts, run, found=("", "")):
            self.shipped.append(found)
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

        async def rollback(dev, name, hid="", keep_into="", transfers=None):
            self.rolled_back.append(name or "id:" + hid)
            if real:
                return await real_rollback(
                    dev, name, hid=hid, keep_into=keep_into, transfers=transfers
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
                world.abort_bodies.append(body)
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

    def test_a_done_move_names_the_folder_it_left_and_its_tree(
        self, tmp_path, monkeypatch
    ):
        """What the finished-session cleanup reads: the folder this side
        kept (closed, not wiped) and its tree as it went — a folder still at
        that tree holds nothing the other computer lacks."""
        w = _World(tmp_path, monkeypatch)
        wt = w.src
        res = w.move(reason="moved by hand")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert res["left_folder"] == wt
        assert res["left_tree"] == Hd.tree_of(wt)

    def test_the_copy_there_is_the_same_session(self, tmp_path, monkeypatch):
        """T-107: the create carries the session's lineage_id and why it
        moves, so the copy there keeps its identity."""
        w = _World(tmp_path, monkeypatch)
        w.srv.ENGINE.instances["build"].LineageId = "lin-build"
        # T-101: a move by itself needs a remote and no listening port.
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)
        monkeypatch.setattr(Hd, "serving_ports", lambda title: [])

        async def _has_repo(inst, title, dev, run):
            return None

        monkeypatch.setattr(Hd, "_refuse_bundle_only", _has_repo)
        # T-104: rig passes the target rules (the real check: TestAsleep).
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        res = w.move(auto=True, reason="this machine is short of memory")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        body = w.created[0]
        assert body["lineage_id"] == "lin-build"
        assert body["placed_by"]["auto"] is True
        assert body["placed_by"]["kind"] == "memory"

    def test_a_move_by_hand_says_so(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        w.move(reason="moved back (undo)")
        assert w.created[0]["placed_by"]["kind"] == "back"
        w2 = _World(tmp_path / "2", monkeypatch)
        w2.move()
        assert w2.created[0]["placed_by"] == {
            "from": "laptop",
            "reason": "moved by hand",
            "auto": False,
            "kind": "you",
        }

    def test_the_target_failing_midway_rolls_back(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, verify="rig stopped answering")
        res = w.move()
        assert res["state"] == "rolled_back" and "stopped answering" in res["error"]
        assert w.rolled_back == ["build"]  # the half-made session there is closed
        assert w.closed_here == []  # and nothing here was touched
        assert "nothing lost" in L.rows()[0]["reason"]

    def test_a_close_that_failed_there_leaves_the_original_usable(
        self, tmp_path, monkeypatch
    ):
        """Third read of #584, finding 6, the sender's side: the device
        answers the abort "close_failed" (its copy keeps running, held,
        on its conversation). The move here rolls back with a sentence
        that says so, and the original here is untouched and free."""
        from backend.web.core import input_hold
        from backend.web.core import remote as R

        w = _World(tmp_path, monkeypatch, verify="rig stopped answering", real=True)
        posted = []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            return 409, {
                "ok": False,
                "code": "close_failed",
                "title": "build",
                "error": "the copy of build here could not be closed",
            }

        monkeypatch.setattr(R, "post_json", post_json)
        res = w.move()
        assert res["state"] == "rolled_back", res
        assert posted == ["/api/placement/handoff/%s/abort" % res["id"]]
        said = json_dumps(res)
        assert "could not close the copy of build there" in said, said
        assert w.closed_here == []  # the original here was never closed
        assert "build" in w.srv.ENGINE.instances
        assert input_hold.reason("build") == ""  # and takes input again
        assert w.queue["build"]["enabled"] is True

    def test_a_copy_still_stopping_there_is_said_so(self, tmp_path, monkeypatch):
        """Fourth read of #584, item 1, the sender's side: the copy there
        closed, but its agent had not stopped within the device's wait
        (``closing``): its conversation is put back there later; the
        original here is unchanged. Asked within its own time limit."""
        from backend.web.core import remote as R

        w = _World(tmp_path, monkeypatch, verify="rig stopped answering", real=True)
        waits = []

        async def post_json(dev, path, body, timeout=0):
            waits.append(timeout)
            return 409, {
                "ok": False,
                "code": "close_failed",
                "closing": True,
                "queued": ["also run the linter", "", 7],
            }

        monkeypatch.setattr(R, "post_json", post_json)
        back = []
        monkeypatch.setattr(
            Hd._srv()._prompt_queue,
            "enqueue",
            lambda title, text, **kw: back.append((title, text)),
            raising=False,
        )
        res = w.move()
        assert res["state"] == "rolled_back", res
        said = json_dumps(res)
        assert "still stopping the copy of build there" in said, said
        assert "put back once it has stopped" in said
        assert waits == [Hd.ABORT_ASK_S] and w.closed_here == []
        # What a person queued on the copy comes back to the original.
        assert back == [("build", "also run the linter")]

    def test_a_switch_under_way_refuses_the_move(self, tmp_path, monkeypatch):
        """Third read of #584, finding 9: while the session's account is
        being switched (limit_switch.in_flight), it is not moved, by hand
        or by itself, and This computer says why."""
        from backend.web.core import limit_switch as LS

        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(LS, "in_flight", lambda title: title == "build")
        with pytest.raises(Hd.Refusal) as got:
            Hd.checks("build")
        assert got.value.code == "switching"
        assert "switching to another account" in got.value.message
        assert Hd.stays("build") == "its account is being switched"
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "switching"
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)
        monkeypatch.setattr(Hd, "serving_ports", lambda title: [])

        async def _has_repo(inst, title, dev, run):
            return None

        monkeypatch.setattr(Hd, "_refuse_bundle_only", _has_repo)
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        res = w.move(auto=True, reason="this machine is short of memory")
        assert res["state"] == "refused" and res["code"] == "switching"
        assert w.created == []

    def test_a_switch_that_starts_during_the_checks_is_seen_last(
        self, tmp_path, monkeypatch
    ):
        """The last look before the session is held: a switch that started
        while the move's checks ran keeps it here, nothing is held or
        sent."""
        from backend.web.core import input_hold
        from backend.web.core import limit_switch as LS
        from backend.web.core import send_session as SS

        w = _World(tmp_path, monkeypatch)
        switching = {"on": False}
        monkeypatch.setattr(LS, "in_flight", lambda title: switching["on"])
        dev = SS.resolve_device("rig")

        def resolve(d):
            switching["on"] = True  # the switch starts meanwhile
            return dev

        monkeypatch.setattr(SS, "resolve_device", resolve)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "switching"
        assert w.created == [] and input_hold.reason("build") == ""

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
                {"key": "rig"},
                "",
                hid="abc123def456",
                keep_into="build",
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
        assert json.load(open(Hd.moves_path()))["running"] == {}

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
            seen.append(json.load(open(Hd.moves_path()))["running"]["build"])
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
        assert "old" in json.load(open(Hd.moves_path()))["running"]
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
            during=lambda w: seen.append(json.load(open(Hd.moves_path()))["running"]),
        )
        assert w.move()["state"] == "done"
        assert seen and seen[0]["build"]["state"] == "running"
        assert seen[0]["build"]["remote_title"] == "build"
        assert json.load(open(Hd.moves_path()))["running"] == {}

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
        """Its fence (red zones) holds only on this computer."""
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
        state = {"held": True, "enabled": False}

        def set_flags(t, **k):
            flags.append((t, k))
            state.update({x: v for x, v in k.items() if x in ("held", "enabled")})

        from datetime import datetime, timezone

        inst = SimpleNamespace(
            Title="moved",
            OnWorktreeReady=None,
            CreatedAt=datetime.fromtimestamp(time.time() - 5, timezone.utc),
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moved": inst}),
            _HUMAN_INPUT_AT={},
            _prompt_queue=SimpleNamespace(
                set_flags=lambda t, **k: set_flags(t, **k),
                get_state=lambda t: dict(state),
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

    def test_a_sweep_while_it_is_armed_never_drops_it(self, here, monkeypatch):
        """The sweep runs before every read, on any thread: one that lands
        right after the record is written must find its copy."""
        real = Hd._received

        def then_sweep(hid, **kw):
            real(hid, **kw)
            Hd._sweep_received()

        monkeypatch.setattr(Hd, "_received", then_sweep)
        hid = "fed321cba654"
        err = Hd.arm_receive(
            here.inst,
            "moved",
            {"id": hid, "transfer": "", "file": Hd.PATCH_NAME, "tree": "t"},
            in_place=False,
            repo_path="",
        )
        assert err == "" and Hd.received(hid) is not None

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

        Hd.note_brief("moved", "BRIEF")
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

    def _restart_without_the_copy(self, here, monkeypatch, *, disk, tmux):
        """This device restarts; no session of the copy's title comes back.
        ``disk``: what state.json says (None, or a saved session's created
        time); ``tmux``: the tmux session of that name (None, or
        ``{path, created}``)."""
        from backend.web.core import input_hold as IH

        killed, removed = [], []
        here.srv._kill_agent_session = lambda t: killed.append(t)
        here.srv._kill_named_session = lambda n: killed.append(n)
        here.srv._shell_tmux_name = lambda t: "shell_" + t
        here.srv._prompt_queue.remove_item = lambda t, i: removed.append((t, i))
        Hd.note_brief("moved", "BRIEF")
        Hd._received(self.HID, wt="/w/moved", **{"from": "laptop"})
        armed = Hd.received(self.HID)["armed_at"]
        created = Hd.received(self.HID)["created"]
        with Hd._LOCK:
            Hd._RECEIVED.clear()
            Hd._RECEIVED_INST.clear()
            Hd._RECEIVED_LOADED = False
        IH._reset_for_tests()
        here.srv.ENGINE.instances.pop("moved")
        monkeypatch.setattr(
            Hd,
            "_disk_session",
            lambda t: (
                None if disk is None else {"title": t, "created_at": disk(created)}
            ),
        )
        monkeypatch.setattr(
            Hd, "_tmux_identity", lambda n: None if tmux is None else tmux(armed)
        )
        held = IH.reason("moved")
        return SimpleNamespace(killed=killed, removed=removed, held=held)

    def test_a_copy_certainly_its_own_is_closed_after_a_restart(
        self, here, monkeypatch
    ):
        """L1 (4g): the restart came before the copy was saved; its agent
        still runs in tmux — started in the copy's folder after the move
        began: it is the copy, and it ends."""
        r = self._restart_without_the_copy(
            here,
            monkeypatch,
            disk=None,
            tmux=lambda armed: {"path": "/w/moved", "created": armed + 1},
        )
        assert r.held == ""
        assert r.killed == ["moved", "shell_moved"] and r.removed == [("moved", "1")]
        assert Hd.received(self.HID) is None
        assert any(x["kind"] == "move.orphan_closed" for x in L.rows())

    def test_tmux_says_where_and_when_a_session_started(self, monkeypatch, tmp_path):
        """The identity the orphan verdict reads, from a REAL tmux (a private
        server: ``$TMUX`` unset, its own socket dir; its session killed by
        name, never kill-server)."""
        import shutil
        import tempfile

        if not shutil.which("tmux"):
            pytest.skip("no tmux")
        d = tempfile.mkdtemp(prefix="mfho", dir="/tmp")
        monkeypatch.delenv("TMUX", raising=False)
        monkeypatch.setenv("TMUX_TMPDIR", d)
        name = "mfho_copy"
        try:
            assert Hd._tmux_identity(name) is None
            subprocess.run(
                ["tmux", "new-session", "-d", "-s", name, "-c", str(tmp_path)],
                check=True,
            )
            sock = subprocess.run(
                ["tmux", "display-message", "-p", "-t", name + ":", "#{socket_path}"],
                capture_output=True,
                text=True,
            ).stdout.strip()
            assert os.path.realpath(sock).startswith(os.path.realpath(d)), sock
            got = Hd._tmux_identity(name)
            assert os.path.realpath(got["path"]) == os.path.realpath(str(tmp_path))
            assert abs(got["created"] - time.time()) < 30
        finally:
            subprocess.run(
                ["tmux", "kill-session", "-t", "=" + name], capture_output=True
            )
            shutil.rmtree(d, ignore_errors=True)

    @pytest.mark.parametrize(
        "case",
        ["other folder", "older than the move", "no folder written", "tmux unreadable"],
    )
    def test_unsure_never_kills(self, here, monkeypatch, case):
        """R4: a tmux session of that name that can't be shown to be the copy
        is left alone: its brief stays parked, the hold goes, a To-do says
        what to check."""
        from backend.web.addons.todo import store as todos

        def tmux(armed):
            if case == "tmux unreadable":
                raise RuntimeError("no tmux")
            return {
                "path": "/w/other" if case == "other folder" else "/w/moved",
                "created": armed - 600 if case == "older than the move" else armed + 1,
            }

        if case == "no folder written":
            orig = Hd._received

            def no_wt(hid, **kw):
                kw.pop("wt", None)
                return orig(hid, **kw)

            monkeypatch.setattr(Hd, "_received", no_wt)
        r = self._restart_without_the_copy(here, monkeypatch, disk=None, tmux=tmux)
        assert r.killed == [] and r.held == ""
        assert Hd.received(self.HID)["state"] == "unsure"
        assert ("moved", {"held": True, "enabled": False}) in here.flags
        assert any("half-made copy" in i["text"] for i in todos.list_items())

    def test_another_server_on_this_config_dir_has_it(self, here, monkeypatch):
        """R4: absence from THIS server is no proof: state.json (shared by
        every server on the config dir) holds the copy — nothing is killed,
        and the record stays for the server that has it."""
        from datetime import datetime, timezone

        r = self._restart_without_the_copy(
            here,
            monkeypatch,
            disk=lambda c: datetime.fromtimestamp(c, timezone.utc).isoformat(),
            tmux=lambda armed: {"path": "/w/moved", "created": armed + 1},
        )
        assert r.killed == [] and r.held == ""
        rec = Hd.received(self.HID)
        assert rec is not None and rec.get("state") != "unsure"  # left as it was

    def test_another_session_saved_under_its_name_is_left_alone(
        self, here, monkeypatch
    ):
        """R4: state.json holds a DIFFERENT session of that name (made after
        the restart, on another server): nothing is killed, the record goes."""
        from datetime import datetime, timezone

        r = self._restart_without_the_copy(
            here,
            monkeypatch,
            disk=lambda c: datetime.fromtimestamp(c + 600, timezone.utc).isoformat(),
            tmux=lambda armed: {"path": "/w/moved", "created": armed + 1},
        )
        assert r.killed == [] and r.held == ""
        assert Hd.received(self.HID) is None

    def test_a_new_session_with_its_name_is_never_the_copy(self, here, monkeypatch):
        """R4: after the restart a person made a NEW session of that name: it
        is never held, never closed by an abort, and the record goes."""
        from datetime import datetime, timezone

        from backend.web.core import input_hold as IH

        Hd._received(self.HID, wt="/w/moved")
        with Hd._LOCK:
            Hd._RECEIVED.clear()
            Hd._RECEIVED_INST.clear()
            Hd._RECEIVED_LOADED = False
        IH._reset_for_tests()
        newer = SimpleNamespace(
            Title="moved",
            CreatedAt=datetime.fromtimestamp(time.time() + 99, timezone.utc),
        )
        here.srv.ENGINE.instances["moved"] = newer
        assert IH.reason("moved") == ""
        assert Hd.received(self.HID) is None
        assert not Hd.is_copy(self.HID, newer)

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
    @pytest.mark.parametrize(
        "answer",
        [(200, {"ok": True, "gone": True}), (0, None), (502, {"error": "x"})],
    )
    def test_nothing_is_ever_closed_by_name(self, monkeypatch, answer):
        """Review S1: "gone" (the device settled the copy itself, or a
        person closed it and made a new session of that name) or no answer:
        the sender closes NOTHING by name — only the abort by move id, which
        the device binds to the copy's creation time."""
        from backend.web.core import remote as R

        posted = []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            return answer

        monkeypatch.setattr(R, "post_json", post_json)
        got = asyncio.run(
            Hd._rollback_remote({"key": "rig"}, "build", hid="abc123def456")
        )
        assert posted == ["/api/placement/handoff/abc123def456/abort"]
        assert (got == "") is (answer[0] == 200)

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

    def test_a_slow_restart_then_no_record_yet_still_gets_its_wait(self, monkeypatch):
        """The wait for a record starts when the device answers again: a long
        silence before it must not make the first 404 final."""
        from backend.web.core import remote as R

        now = [1000.0]
        monkeypatch.setattr(Hd.time, "monotonic", lambda: now[0])
        answers = (
            [(0, None)] * 5 + [(404, {})] * 3 + [(200, {"state": "ok", "tree": "t"})]
        )

        async def get_json(dev, path, timeout=0):
            now[0] += Hd.VERIFY_SILENCE_S / 5.5
            return answers.pop(0)

        monkeypatch.setattr(R, "get_json", get_json)
        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.0)
        got = asyncio.run(Hd._wait_verified({"key": "rig"}, "abc123def456"))
        assert got["state"] == "ok"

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
        assert "build" in json.load(open(Hd.moves_path()))["running"]
        assert "build" in Hd._pending()


class TestRound4:
    """Fourth review: R1-R7."""

    # -- R3: a late abort never closes a copy a person took over ----------
    @pytest.fixture
    def expired(self, monkeypatch):
        from datetime import datetime, timezone

        state = {"held": True, "enabled": False}
        items = [{"id": "1", "text": "BRIEF"}]
        inst = SimpleNamespace(
            Title="moved",
            OnWorktreeReady=None,
            CreatedAt=datetime.fromtimestamp(time.time() - 5, timezone.utc),
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moved": inst}),
            _HUMAN_INPUT_AT={},
            _prompt_queue=SimpleNamespace(
                set_flags=lambda t, **k: state.update(
                    {x: v for x, v in k.items() if x in ("held", "enabled")}
                ),
                get_state=lambda t: dict(state),
                list_queue=lambda t: list(items),
            ),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        hid = "abc123def456"
        assert (
            Hd.arm_receive(
                inst,
                "moved",
                {"id": hid, "transfer": "", "file": Hd.PATCH_NAME, "tree": "t"},
                in_place=False,
                repo_path="",
                sender="laptop",
            )
            == ""
        )
        Hd.note_brief("moved", "BRIEF")
        with Hd._LOCK:
            Hd._RECEIVED[hid]["armed_at"] = time.time() - Hd.RECEIVED_TTL - 1
        Hd.receiving("moved")  # the sweep: expired, parked
        assert Hd.received(hid)["state"] == "expired"
        return SimpleNamespace(hid=hid, state=state, items=items, srv=srv)

    def test_an_untouched_expired_copy_can_be_aborted(self, expired):
        assert Hd.abort(expired.hid)["ok"]

    @pytest.mark.parametrize(
        "how",
        [
            "brief sent",
            "queue resumed",
            "typed (title)",
            "typed (tmux)",
            "human input",
            "files changed",
            "queue unreadable",
        ],
    )
    def test_a_copy_taken_over_is_never_aborted(self, expired, monkeypatch, how):
        from backend.session import tmux

        if how == "brief sent":
            expired.items.clear()
        elif how == "queue resumed":
            expired.state.update(held=False, enabled=True)
        elif how == "typed (title)":
            Hd.note_input("moved")
        elif how == "typed (tmux)":
            Hd.note_input(tmux.to_mindflock_tmux_name("moved"))
        elif how == "human input":
            expired.srv._HUMAN_INPUT_AT["moved"] = time.time() + 1
        elif how == "files changed":
            Hd._received(expired.hid, wt=os.getcwd(), tree="0" * 40)
            monkeypatch.setattr(Hd, "tree_of", lambda wt: "1" * 40)
        else:
            expired.srv._prompt_queue.get_state = lambda t: 1 / 0
        got = Hd.abort(expired.hid)
        assert not got["ok"] and got["code"] == "in_use" and got["title"] == "moved"

    def test_input_before_the_hold_ends_is_not_a_takeover(self, expired):
        """A held copy never takes input (nothing types into it); note_input
        marks only a copy whose hold ended."""
        with Hd._LOCK:
            Hd._RECEIVED[expired.hid]["state"] = "applied"
        Hd.note_input("moved")
        assert not Hd.received(expired.hid).get("touched")

    def test_the_sender_closes_nothing_and_says_both_exist(self, monkeypatch):
        from backend.web.addons.todo import store as todos
        from backend.web.core import remote as R

        posted = []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            return 409, {
                "ok": False,
                "code": "in_use",
                "title": "build",
                "why": "its brief was sent to its agent",
            }

        monkeypatch.setattr(R, "post_json", post_json)
        msg = asyncio.run(
            Hd._rollback_remote(
                {"key": "rig", "host": "ML-Rig"},
                "build",
                hid="abc123def456",
                keep_into="build",
            )
        )
        assert posted == ["/api/placement/handoff/abc123def456/abort"]  # no close
        assert "exists twice" in msg and "ML-Rig" in msg
        assert any("runs on two computers" in i["text"] for i in todos.list_items())

    def test_a_persons_input_marks_it_taken_over(self, expired, monkeypatch):
        """R3 wiring: the two ways input reaches an agent mark the copy."""
        from backend.session import tmux
        from backend.web.core import agent_sessions as AS
        from backend.web.core import state_events as SE

        monkeypatch.setattr(SE, "_server", lambda: expired.srv)
        SE._note_human_input("moved")
        assert Hd.received(expired.hid).get("touched")
        with Hd._LOCK:
            Hd._RECEIVED[expired.hid].pop("touched")
        monkeypatch.setattr(
            AS._proc, "run_capped", lambda *a, **k: SimpleNamespace(returncode=1)
        )
        AS._send_to_agent(tmux.to_mindflock_tmux_name("moved"), "hi")
        assert Hd.received(expired.hid).get("touched")

    # -- R5: one bad record never stops the sweep ------------------------
    def test_a_corrupt_record_is_dropped_and_frees_its_hold(self, expired):
        from backend.web.core import input_hold as IH

        insts = expired.srv.ENGINE.instances
        insts["other"] = SimpleNamespace(Title="other")
        insts["third"] = SimpleNamespace(Title="third")
        with Hd._LOCK:
            # A bad field (armed_at "soon"), then a good record after it.
            Hd._RECEIVED["bbb123def456"] = {
                "title": "other",
                "state": "pending",
                "armed_at": "soon",
            }
            Hd._RECEIVED_INST["bbb123def456"] = insts["other"]
            Hd._RECEIVED["ccc123def456"] = {
                "title": "third",
                "state": "pending",
                "armed_at": time.time() - Hd.RECEIVED_TTL - 1,
            }
            Hd._RECEIVED_INST["ccc123def456"] = insts["third"]
        IH.hold("other", "being handed over")
        assert IH.reason("other") == ""  # dropped, hold freed
        assert Hd.received("bbb123def456") is None
        assert any(r["kind"] == "move.record_dropped" for r in L.rows())
        assert Hd.received("ccc123def456")["state"] == "expired"  # still swept

    # -- a dropped record still tells the person about its copy -------------
    def _open_todos(self, key):
        from backend.web.addons.todo import store as todos

        return [
            i for i in todos.list_items() if not i.get("done") and i.get("key") == key
        ]

    def test_a_dropped_record_leaves_one_todo_naming_its_copy(self, expired):
        """The sender, told "gone", closes nothing: the copy parked here
        must not be left with only a log line. ONE To-do per record."""
        from backend.web.addons.todo import store as todos

        key = Hd.DROPPED_TODO_KEY + expired.hid
        with Hd._LOCK:
            Hd._RECEIVED[expired.hid]["expired_at"] = "soon"  # unreadable
        Hd.receiving("moved")  # the sweep drops it
        assert Hd.received(expired.hid) is None
        got = self._open_todos(key)
        assert len(got) == 1, got
        assert got[0]["session"] == "moved"
        assert "moved" in got[0]["text"] and "parked here" in got[0]["text"]
        d = got[0]["details"]
        assert "laptop" in d and "close this copy" in d and "resume" in d
        # Its "may still be running" To-do is superseded, not doubled.
        assert self._open_todos(Hd.PARKED_TODO_KEY + "moved") == []
        # More sweeps, and the same record dropped again (a save that never
        # landed), even after the person ticked it off: still that one.
        for _ in range(3):
            Hd.receiving("moved")
        todos.patch_item(got[0]["id"], {"done": True})
        with Hd._LOCK:
            Hd._RECEIVED[expired.hid] = {
                "title": "moved",
                "state": "x",
                "armed_at": "soon",
                "from": "laptop",
            }
            Hd._RECEIVED_INST[expired.hid] = expired.srv.ENGINE.instances["moved"]
        Hd.receiving("moved")
        assert Hd.received(expired.hid) is None
        assert self._open_todos(key) == []
        assert len([i for i in todos.list_items() if i.get("key") == key]) == 1

    def test_a_dropped_record_without_a_copy_here_raises_none(self, expired):
        with Hd._LOCK:
            Hd._RECEIVED["bbb123def456"] = {
                "title": "nothere",
                "state": "closing",
                "closing_at": "soon",  # unreadable: the first field read
                "from": "laptop",
            }
        Hd.receiving("moved")
        assert Hd.received("bbb123def456") is None
        assert any(
            r["kind"] == "move.record_dropped" and r.get("session") == "nothere"
            for r in L.rows()
        )
        assert self._open_todos(Hd.DROPPED_TODO_KEY + "bbb123def456") == []

    # -- a copy being closed is not offered Cancel move ---------------------
    def test_a_closing_copy_says_so_and_refuses_cancel_plainly(self, expired):
        assert Hd.row_state("moved") is None  # expired: not arriving
        assert Hd.abort(expired.hid)["ok"]  # the sender's abort: closing
        assert Hd.received(expired.hid)["state"] == "closing"
        row = Hd.row_state("moved")
        assert row["receiving"] is True and row["from"] == "laptop"
        assert row["closing"] is True
        got = Hd.cancel_receiving("moved")
        assert got["ok"] is False and got["code"] == "closing"
        assert "already being closed" in got["error"] and "laptop" in got["error"]
        Hd.abort_failed(expired.hid)  # the close failed: given back
        assert Hd.row_state("moved") is None

    # -- R6: Cancel this move -------------------------------------------
    @pytest.fixture
    def arriving(self, monkeypatch):
        from datetime import datetime, timezone

        flags = []
        inst = SimpleNamespace(
            Title="moved",
            OnWorktreeReady=None,
            Prompt="",
            CreatedAt=datetime.fromtimestamp(time.time() - 5, timezone.utc),
            Started=lambda: True,
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"moved": inst}),
            _HUMAN_INPUT_AT={},
            _prompt_queue=SimpleNamespace(
                set_flags=lambda t, **k: flags.append((t, k)),
                get_state=lambda t: {"held": True, "enabled": False},
                list_queue=lambda t: [{"id": "1", "text": "BRIEF"}],
            ),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        hid = "abc123def456"
        Hd.arm_receive(
            inst,
            "moved",
            {"id": hid, "transfer": "", "file": Hd.PATCH_NAME, "tree": "t"},
            in_place=False,
            repo_path="",
            sender="laptop",
        )
        Hd._received(hid, state="applied", tree="t", verified=True)
        return SimpleNamespace(hid=hid, flags=flags, inst=inst)

    def test_cancel_parks_frees_and_tells_the_sender(self, arriving):
        from backend.web.addons.todo import store as todos
        from backend.web.core import input_hold as IH

        assert Hd.row_state("moved")["from"] == "laptop"
        got = Hd.cancel_receiving("moved")
        assert got == {"ok": True, "title": "moved", "from": "laptop"}
        assert ("moved", {"held": True, "enabled": False}) in arriving.flags
        assert IH.reason("moved") == "" and Hd.row_state("moved") is None
        assert Hd.status_of(arriving.hid)["state"] == "cancelled"
        assert Hd.release(arriving.hid)["code"] == "cancelled"  # never starts it
        assert any(
            "may still be running on laptop" in i["text"] for i in todos.list_items()
        )
        assert any(r["kind"] == "move.cancelled" for r in L.rows())
        # The sender, still checking, rolls back: an untouched copy closes.
        assert Hd.abort(arriving.hid)["ok"]

    def test_an_arriving_row_is_not_closing(self, arriving):
        assert Hd.row_state("moved") == {
            "receiving": True,
            "from": "laptop",
            "since": Hd.received(arriving.hid)["armed_at"],
            "closing": False,
        }

    def test_the_row_says_it_is_arriving(self, arriving, monkeypatch):
        """R6: the rail row and tile read ``handoff`` off the session's row."""
        from backend import session
        from backend.web import server

        for k in (
            "_session_last_prompt",
            "_session_last_prompt_full",
            "_session_conversation",
        ):
            monkeypatch.setattr(server, k, lambda i: None)
        monkeypatch.setattr(server, "_session_stage", lambda i: {"stage": "agent"})
        monkeypatch.setattr(server, "_session_tokens", lambda i: {})
        inst = session.NewInstance(
            session.InstanceOptions(
                title="moved", path=".", program="claude", in_place=True
            )
        )
        for row in (
            server._session_snapshot(inst, {}),
            server._session_snapshot_cheap(inst, {}, None),
        ):
            assert row["handoff"]["receiving"] and row["handoff"]["from"] == "laptop"

    def test_the_sender_sees_a_cancel_before_and_right_before_the_close(
        self, monkeypatch
    ):
        from backend.web.core import remote as R

        async def get_json(dev, path, timeout=0):
            return 200, {"state": "cancelled"}

        monkeypatch.setattr(R, "get_json", get_json)
        got = asyncio.run(Hd._wait_verified({"key": "rig"}, "abc123def456"))
        assert got == {"state": "failed", "error": "a person on rig cancelled the move"}
        why = asyncio.run(Hd._still_wanted_there({"key": "rig"}, "abc123def456"))
        assert why == "a person on rig cancelled the move"

    def test_right_before_the_close_a_restart_there_is_waited_for(self, monkeypatch):
        """No answer may be a restart (its record of the copy survives one):
        giving up at once undid the move while nothing there could be asked to
        close the copy, which stayed running beside the original."""
        from backend.web.core import remote as R

        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.0)
        answers = [
            (0, None),
            (0, None),
            (200, {"state": "pending"}),
            (200, {"state": "ok"}),
        ]

        async def get_json(dev, path, timeout=0):
            return answers.pop(0)

        monkeypatch.setattr(R, "get_json", get_json)
        assert asyncio.run(Hd._still_wanted_there({"key": "rig"}, "a" * 12)) == ""
        assert answers == []
        # Gone for good: given up on after the silence, in plain words.
        monkeypatch.setattr(Hd, "VERIFY_SILENCE_S", 0.05)
        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.01)

        async def silent(dev, path, timeout=0):
            return 0, None

        monkeypatch.setattr(R, "get_json", silent)
        why = asyncio.run(Hd._still_wanted_there({"key": "rig"}, "a" * 12))
        assert why == "rig stopped confirming the copy (no answer)"

    def test_a_cancel_right_before_the_close_keeps_it_here(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        w.there_now = "a person on rig cancelled the move"
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "cancelled_there"
        assert w.closed_here == []

    def test_a_target_that_never_answers_again_never_closes_the_original(
        self, tmp_path, monkeypatch
    ):
        """The whole move, with the REAL last look: the copy was verified,
        then the other computer goes silent for good. Nothing closes here,
        and the reason is the silence, not a person's cancel."""
        from backend.web.core import remote as R

        real = Hd._still_wanted_there
        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_still_wanted_there", real)
        monkeypatch.setattr(Hd, "VERIFY_SILENCE_S", 0.05)
        monkeypatch.setattr(Hd, "VERIFY_POLL", 0.01)
        asked = []
        before = R.get_json

        async def silent(dev, path, timeout=0):
            if path.startswith("/api/placement/handoff/") and w.created:
                asked.append(path)
                return 0, None
            return await before(dev, path, timeout)

        monkeypatch.setattr(R, "get_json", silent)
        res = w.move()
        assert len(asked) > 1, asked
        assert res["state"] == "rolled_back" and res["code"] == "not_confirmed"
        assert "stopped confirming the copy (no answer)" in res["error"]
        assert w.closed_here == [] and w.released == []

    # -- R7: launches while held ------------------------------------------
    def test_a_received_copy_may_launch_held_but_not_seed(self, arriving, monkeypatch):
        from backend.web import server
        from backend.web.core import agent_sessions as AS

        monkeypatch.setattr(server, "_live_session_name", lambda n: None)
        monkeypatch.setattr(AS, "_is_paused", lambda i: False)
        assert Hd.may_launch_held(arriving.inst, "moved")
        arriving.inst.Prompt = "seeded task"
        assert not Hd.may_launch_held(arriving.inst, "moved")
        _, err = AS._ensure_agent_session(arriving.inst, "moved")
        assert err == AS.MOVING_REFUSED
        arriving.inst.Prompt = ""
        arriving.inst.GetWorktreePath = lambda: (_ for _ in ()).throw(
            RuntimeError("went on to launch")
        )
        with pytest.raises(RuntimeError, match="went on to launch"):
            AS._ensure_agent_session(arriving.inst, "moved")

    @pytest.mark.parametrize("why", ["paused", "turn", "not started"])
    def test_a_source_whose_agent_isnt_running_is_not_offered(self, monkeypatch, why):
        from backend.web.core import launch_gate

        srv = SimpleNamespace(
            _live_session_name=lambda n: None,
            _worker_order_driver=SimpleNamespace(
                agent_deferred=lambda i: why == "turn"
            ),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(launch_gate, "waiting", lambda t: None)
        inst = SimpleNamespace(Paused=lambda: why == "paused")
        got = Hd._not_running(inst, "w")
        assert (
            got
            == {
                "paused": "it is paused",
                "turn": "it is waiting its turn in its worker order",
                "not started": "its agent isn't running (not started yet)",
            }[why]
        )
        srv._live_session_name = lambda n: n
        if why in ("turn", "not started"):
            assert Hd._not_running(inst, "w") == ""

    @pytest.mark.parametrize("why", ["memory", "asleep"])
    def test_asleep_and_waiting_for_memory_may_move(self, monkeypatch, why):
        """T-102: memory pressure makes exactly these, and nothing of theirs
        needs a live process; a paused one still never moves."""
        from backend.web.core import launch_gate
        from backend.web.core import sleep as S

        srv = SimpleNamespace(
            _live_session_name=lambda n: None,
            _worker_order_driver=SimpleNamespace(agent_deferred=lambda i: False),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(
            launch_gate, "waiting", lambda t: {"at": 1} if why == "memory" else None
        )
        monkeypatch.setattr(S, "is_sleeping", lambda t: why == "asleep")
        inst = SimpleNamespace(Paused=lambda: False)
        assert Hd._not_running(inst, "w") == ""
        assert Hd.dormant("w") == (
            Hd.DORMANT_WAITING if why == "memory" else Hd.DORMANT_ASLEEP
        )
        inst.Paused = lambda: True
        assert Hd._not_running(inst, "w") == "it is paused"

    def test_a_move_whose_agent_isnt_running_is_refused(self, tmp_path, monkeypatch):
        """R7: the check every move runs (and Settings shows the reason)."""
        w = _World(tmp_path, monkeypatch)
        w.not_running = "it is waiting its turn in its worker order"
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "not_running"
        assert "waiting its turn" in res["error"] and w.created == []

    def test_a_refusal_carries_its_question(self, tmp_path, monkeypatch):
        """R2: a move back asked over the link gets the same question."""
        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_draft_in_box", lambda inst, t: None)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "unchecked"
        assert res["ask"] and res["unchecked"]


class TestFinalReview:
    """The final review's S1-S5."""

    @pytest.fixture
    def expired(self, monkeypatch):
        return TestRound4.expired.__wrapped__(self, monkeypatch)

    # -- S3: the close happens under the hold, after a second look ---------
    def test_an_abort_holds_the_copy_while_it_closes(self, expired):
        from backend.web.core import input_hold as IH

        assert IH.reason("moved") == ""
        assert Hd.abort(expired.hid)["ok"]
        assert IH.reason("moved")  # nothing lands while it closes
        assert Hd.received(expired.hid)["state"] == "closing"
        Hd.drop_received(expired.hid)  # the route, once closed
        assert IH.reason("moved") == ""

    def test_input_landing_before_the_hold_stops_the_close(self, expired, monkeypatch):
        """Input between the first look and the hold: the second look sees
        it; nothing closes, the record is as it was, its input free."""
        from backend.web.core import input_hold as IH

        real = Hd._received

        def landing(hid, **kw):
            real(hid, **kw)
            if kw.get("state") == "closing":
                expired.srv._HUMAN_INPUT_AT["moved"] = time.time() + 5
            return None

        monkeypatch.setattr(Hd, "_received", landing)
        got = Hd.abort(expired.hid)
        assert not got["ok"] and got["code"] == "in_use"
        assert Hd.received(expired.hid)["state"] == "expired"
        assert IH.reason("moved") == ""

    def test_a_failed_close_gives_the_copy_back(self, expired):
        from backend.web.core import input_hold as IH

        assert Hd.abort(expired.hid)["ok"]
        Hd.abort_failed(expired.hid)
        assert Hd.received(expired.hid)["state"] == "expired"
        assert IH.reason("moved") == ""

    def test_a_close_that_never_finished_is_given_back(self, expired):
        from backend.web.core import input_hold as IH

        assert Hd.abort(expired.hid)["ok"]
        with Hd._LOCK:
            Hd._RECEIVED[expired.hid]["closing_at"] = time.time() - 999
        assert IH.reason("moved") == ""  # the sweep reopened it
        assert Hd.received(expired.hid)["state"] == "expired"

    # -- S5a: typed straight into its terminal ------------------------------
    @pytest.mark.parametrize("act", ["after", "before", "none", "unreadable"])
    def test_typing_into_its_terminal_counts(self, expired, monkeypatch, act):
        ended = Hd.received(expired.hid)["expired_at"]

        def activity(name):
            if act == "unreadable":
                raise RuntimeError("no tmux")
            return {"after": ended + 30, "before": ended - 30, "none": None}[act]

        monkeypatch.setattr(Hd, "_tmux_activity", activity)
        got = Hd.abort(expired.hid)
        assert got["ok"] is (act in ("before", "none")), got

    @pytest.mark.parametrize(
        "clients, want",
        [("", 100.0), ("150\n90\n", 150.0), (None, "raises")],
    )
    def test_tmux_activity_takes_an_attached_clients_keys_too(
        self, monkeypatch, clients, want
    ):
        """A tmux whose session_activity lagged a client's keys never hides
        them: the latest client_activity counts too; unreadable clients
        raise (and _in_use counts that as in use)."""
        from backend.session import mux

        def run(argv, **kw):
            if argv[1] == "has-session":
                return SimpleNamespace(returncode=0, stdout="")
            if argv[1] == "display-message":
                return SimpleNamespace(returncode=0, stdout="100\n")
            assert argv[1] == "list-clients" and "#{client_activity}" in argv
            if clients is None:
                return SimpleNamespace(returncode=1, stdout="")
            return SimpleNamespace(returncode=0, stdout=clients)

        monkeypatch.setattr(mux, "run", run)
        if want == "raises":
            with pytest.raises(RuntimeError):
                _REAL_TMUX_ACTIVITY("copy")
        else:
            assert _REAL_TMUX_ACTIVITY("copy") == want

    def test_tmux_activity_is_a_clients_input(self, monkeypatch, tmp_path):
        """The real read, on a private tmux server ($TMUX unset, its own 0700
        socket dir; its session killed by name, never kill-server): output
        written to the pane with no client (an idle CLI redrawing its screen)
        does NOT count; keys from an attached client do.

        The client needs a TERM tmux can draw on (CI has none: ``tmux
        attach`` then exits at once with "open terminal failed"), its pty is
        drained (a full pty would stall it), and every step waits for its
        effect rather than a fixed time."""
        import pty
        import shutil
        import tempfile
        import threading

        if not shutil.which("tmux"):
            pytest.skip("no tmux")
        d = tempfile.mkdtemp(prefix="mfha", dir="/tmp")
        os.chmod(d, 0o700)
        monkeypatch.delenv("TMUX", raising=False)
        monkeypatch.setenv("TMUX_TMPDIR", d)
        monkeypatch.setenv("TERM", "xterm-256color")
        name = "mfha_copy"

        def tmux(*args):
            return subprocess.run(
                ["tmux", *args], capture_output=True, text=True, timeout=10
            )

        version = tmux("-V").stdout.strip()
        seen = []  # what the client printed (its error, when it fails)

        def fmt(f):
            return tmux("display-message", "-p", "-t", "=" + name + ":", f).stdout

        def state(note=""):
            return "%s %s | session_activity=%s window_activity=%s clients=%r%s" % (
                note,
                version,
                fmt("#{session_activity}").strip(),
                fmt("#{window_activity}").strip(),
                tmux(
                    "list-clients", "-t", "=" + name, "-F", "#{client_activity}"
                ).stdout.split(),
                " client said: %r" % b"".join(seen)[-300:] if seen else "",
            )

        def until(pred, what, timeout=10.0):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if pred():
                    return
                time.sleep(0.1)
            pytest.fail(state("timed out waiting for " + what + ":"))

        client = None
        master = None
        try:
            assert _REAL_TMUX_ACTIVITY(name) is None
            # A screen that redraws every 0.2 s, nobody attached.
            subprocess.run(
                [
                    "tmux",
                    "new-session",
                    "-d",
                    "-s",
                    name,
                    "-x",
                    "80",
                    "-y",
                    "24",
                    "-c",
                    str(tmp_path),
                    "sh -c 'while :; do date +%s%N; sleep 0.2; done'",
                ],
                check=True,
            )
            created = _REAL_TMUX_ACTIVITY(name)
            until(lambda: int(fmt("#{window_activity}")) >= created + 2, "redraws")
            got = _REAL_TMUX_ACTIVITY(name)
            assert got == created, state("output counted as input:")
            # A person attaches (a terminal of its own) and types.
            master, slave = pty.openpty()
            client = subprocess.Popen(
                ["tmux", "attach-session", "-t", "=" + name],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            )
            os.close(slave)

            def drain(fd=master):
                while True:
                    try:
                        chunk = os.read(fd, 4096)
                    except OSError:
                        return
                    if not chunk:
                        return
                    seen.append(chunk)
                    del seen[:-20]

            threading.Thread(target=drain, daemon=True).start()
            until(
                lambda: tmux("list-clients", "-t", "=" + name).stdout.strip() != "",
                "the client to attach",
            )
            attached = _REAL_TMUX_ACTIVITY(name)
            assert attached >= created, state("attach went back:")
            # Output alone, with the client attached, still isn't input.
            until(lambda: time.time() >= attached + 2.2, "two seconds")
            got = _REAL_TMUX_ACTIVITY(name)
            assert got == attached, state("output counted as input:")
            before = int(time.time())
            os.write(master, b"x")
            until(lambda: _REAL_TMUX_ACTIVITY(name) >= before, "the key to count")
            assert before > attached, state()
        finally:
            subprocess.run(
                ["tmux", "kill-session", "-t", "=" + name], capture_output=True
            )
            if client is not None:
                try:
                    client.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    client.kill()
            if master is not None:
                os.close(master)
            shutil.rmtree(d, ignore_errors=True)

    # -- S4: the shell's tmux session needs the same certainty --------------
    @pytest.mark.parametrize("shell_is", ["the copy's", "a person's", "absent"])
    def test_an_orphans_shell_ends_only_when_it_is_the_copys(
        self, monkeypatch, shell_is
    ):
        armed = time.time() - 60
        killed = []
        srv = SimpleNamespace(
            _kill_agent_session=lambda t: killed.append("agent"),
            _kill_named_session=lambda n: killed.append(n),
            _shell_tmux_name=lambda t: t + "_sh",
            _prompt_queue=SimpleNamespace(remove_item=lambda t, i: None),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        ids = {
            "the copy's": {"path": "/w/moved", "created": armed + 1},
            "a person's": {"path": "/home/me", "created": armed - 3600},
            "absent": None,
        }
        monkeypatch.setattr(Hd, "_tmux_identity", lambda n: ids[shell_is])
        monkeypatch.setattr(Hd, "copy_stopped", lambda t, timeout=0: True)
        rec = {"title": "moved", "wt": "/w/moved", "armed_at": armed, "brief_ids": []}
        Hd._end_orphan("abc123def456", rec, kill=True)
        assert killed == (
            ["agent", "moved_sh"] if shell_is == "the copy's" else ["agent"]
        )

    # -- S5b: a pasted-token link can't take Move anyway --------------------
    def test_move_anyway_asked_again_says_why_and_where(self, monkeypatch):
        from backend.web.core import remote as R
        from backend.web.core import send_session as SS

        monkeypatch.setattr(
            Hd,
            "move_by_id",
            lambda mid: {
                "state": "done",
                "device": "rig",
                "remote_title": "moved",
                "title": "moved",
            },
        )
        monkeypatch.setattr(
            SS, "resolve_device", lambda d: {"key": "rig", "host": "ML-Rig"}
        )

        async def post_json(dev, path, body, timeout=0):
            return 409, {"state": "refused", "code": "unchecked", "ask": True}

        monkeypatch.setattr(R, "post_json", post_json)
        got = asyncio.run(Hd.undo("m1", unchecked_ok=True))
        move = got["move"]
        assert not got["ok"] and not move["ask"]
        assert move["code"] == "unchecked_unverified"
        assert (
            "isn't verified" in move["error"] and "from ML-Rig itself" in move["error"]
        )
        # Not yet asked: the question stands.
        got = asyncio.run(Hd.undo("m1"))
        assert got["move"]["ask"] is True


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

    def test_a_copy_that_could_not_start_says_why_to_its_sender_only(
        self, client, monkeypatch
    ):
        """Its session and record are gone: the sender still hears why, not
        "no such move" (which it read as "it restarted")."""
        from backend.web.core import remote, remote_origin

        c, _inst = client
        hid = "abc123def458"
        rec = {"from": "laptop", "from_verified": True}
        Hd._received(hid, title="gone-one", state="applied", tree="t", want="t", **rec)
        Hd.note_start_failed({"id": hid}, "tmux session already exists: x")
        Hd.forget_received("gone-one")
        url = "/api/placement/handoff/" + hid
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        for who, code in (
            ({"device": "intruder", "verified": True}, 404),
            ({"device": "laptop", "verified": False}, 404),
            ({}, 404),
            ({"device": "laptop", "verified": True}, 200),
        ):
            monkeypatch.setattr(remote_origin, "caller", lambda request, w=who: w)
            r = c.get(url)
            assert r.status_code == code, (who, r.text)
        assert r.json() == {
            "state": "failed",
            "error": "its agent could not start there: tmux session already exists: x",
        }
        assert "tmux" not in c.get("/api/placement/handoff/abc123def459").text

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
        # The session is listed (the route otherwise waits 30 x 0.5 s for its
        # row to appear, which this test is not about).
        monkeypatch.setattr(
            Hd, "_row", lambda t: {"title": t, "activity": "idle", "status": "ready"}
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
        # T-101: the ladder proposes only what may move by itself; here it may.
        monkeypatch.setattr(Hd, "stays", lambda title: "")
        # The session is here (T-105 drops a gone one's proposal).
        monkeypatch.setattr(O, "_session_gone", lambda title: False)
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

    def test_cpu_watch_and_fair_share_never_offer_one_session_twice(
        self, world, monkeypatch
    ):
        """Fair share calls offer_offload itself, and since T-146 the ladder's
        CPU watch here acts on a busy CPU on every OS: whichever offers a
        session first, the other never offers it again (the cooldown)."""
        from backend.web.core import cpu_level as C
        from backend.web.core import placement_headroom as H

        hot = {
            "cpu": {"level": "overloaded", "free_cores": 0},
            "memory": {"level": "ok"},
            "heavy": self.CAND,
        }
        monkeypatch.setattr(H, "headroom", lambda: hot)
        # memory reads ok: this is the CPU watch alone
        monkeypatch.setattr(world.O, "_memory_snapshot", lambda: {"level": "ok"})
        monkeypatch.setattr(world.O, "_fair_share_handles_cpu", lambda: True)
        C._reset_for_tests()
        try:
            assert world.P.offer_offload(self.CAND)  # fair share offered it
            C._force("busy", since=1000.0)
            for t in (0, world.O.SUSTAIN + 1, world.O.SUSTAIN * 3):
                world.O.tick(now=1000.0 + t)
            titles = [p["title"] for p in world.O.proposals()]
            assert titles.count(self.CAND[0]["title"]) == 1
            assert world.moved == []
        finally:
            C._reset_for_tests()


class TestRoutes4:
    """Fourth review, through the routes."""

    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        from fastapi.testclient import TestClient

        from backend.web import server

        inst = SimpleNamespace(Title="moved", CreatedAt=None)
        monkeypatch.setattr(server.ENGINE, "instances", {"moved": inst})
        return TestClient(server.app), inst

    @pytest.fixture
    def seen(self, monkeypatch):
        """What the handoff route passed on as unchecked_ok."""
        got = {}

        def checks(title, **kw):
            got["checks"] = kw.get("unchecked_ok")
            return SimpleNamespace(Title=title), {}

        monkeypatch.setattr(Hd, "checks", checks)
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda title, device, **kw: got.update(start=kw.get("unchecked_ok"))
            or {"state": "running"},
        )
        monkeypatch.setattr(Hd, "_row", lambda t: {"title": t})
        return got

    @pytest.mark.parametrize(
        "who, counts",
        [
            ("the person here", True),
            ("a browser that isn't privileged", False),
            ("a guest link", False),
            ("another computer, not a move back", False),
            ("an unverified move back", False),
            ("a verified move back", True),
        ],
    )
    def test_move_anyway_counts_only_from_the_person(
        self, client, seen, monkeypatch, who, counts
    ):
        """R1."""
        from backend.web.core import auth, guests, remote, remote_origin

        c, _inst = client
        # privileged() says yes to everyone but the plain browser: the
        # guest and relayed checks must hold on their own.
        monkeypatch.setattr(
            auth,
            "privileged",
            lambda scope: _aw(who != "a browser that isn't privileged"),
        )
        monkeypatch.setattr(
            guests,
            "scope_guest",
            lambda r: {"id": "g"} if who == "a guest link" else None,
        )
        far = who.startswith(("another", "an unverified", "a verified"))
        monkeypatch.setattr(remote, "from_remote", lambda r: far)
        verified = who == "a verified move back"
        monkeypatch.setattr(
            remote_origin,
            "caller",
            lambda r: {"device": "laptop", "verified": verified},
        )
        # A link never verified (no pinned key): the move back is allowed, but
        # its "Move anyway" does not count.
        monkeypatch.setattr(
            remote_origin,
            "placed_from",
            lambda t, inst=None: {
                "device": "laptop",
                "verified": who != "an unverified move back",
            },
        )
        device = "mac" if who.startswith("another") else "laptop"
        r = c.post(
            "/api/instances/moved/handoff",
            json={"device": device, "unchecked_ok": True},
        )
        if who == "a guest link":
            assert r.status_code == 403
            return
        if who.startswith("another"):
            assert r.status_code == 403  # a device may only move it back
            return
        assert r.status_code == 202, r.text
        assert seen["checks"] is counts and seen["start"] is counts

    def test_accepting_a_proposal_asks_and_keeps_it(self, client, monkeypatch):
        """R2: an overload proposal for a CLI whose box can't be read asks the
        Move dialog's question; Move anyway (the person here) accepts it."""
        from backend.web.core import auth
        from backend.web.core import placement_offload as O

        c, _inst = client
        started = []
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(True))

        def checks(title, *, unchecked_ok=False, auto=False):
            if not unchecked_ok:
                raise Hd.Refusal(
                    409,
                    "unchecked",
                    "Couldn't check whether its prompt box holds text for moved. Move it anyway?",
                    unchecked=["its prompt box"],
                    ask=True,
                )
            return SimpleNamespace(), {}

        monkeypatch.setattr(Hd, "checks", checks)
        # The device still passes the target rules (re-checked on accept).
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda t, d, **kw: started.append(kw.get("unchecked_ok"))
            or {"state": "running"},
        )
        with O._LOCK:
            O._PROPOSALS["p1"] = {
                "id": "p1",
                "title": "moved",
                "device": "rig",
                "reason": "busy",
                "at": time.time(),  # just made: not past the cooldown (T-105)
            }
        r = c.post("/api/placement/proposals/p1/accept")
        assert (
            r.status_code == 409 and r.json()["code"] == "unchecked" and r.json()["ask"]
        )
        assert "Move it anyway?" in r.json()["error"] and started == []
        assert "p1" in O._PROPOSALS  # kept for Move anyway
        r = c.post("/api/placement/proposals/p1/accept", json={"unchecked_ok": True})
        assert r.status_code == 202 and started == [True]

    def test_move_it_back_asks_and_carries_the_answer(self, client, monkeypatch):
        """R2: Undo gets the other device's question; Move anyway sends it
        back with unchecked_ok (honoured there only from this, verified,
        device)."""
        from backend.web.core import auth
        from backend.web.core import remote as R
        from backend.web.core import send_session as SS

        c, _inst = client
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(True))
        monkeypatch.setattr(
            Hd,
            "move_by_id",
            lambda mid: {
                "state": "done",
                "device": "rig",
                "remote_title": "moved",
                "title": "moved",
            },
        )
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": "rig"})
        bodies = []

        async def post_json(dev, path, body, timeout=0):
            bodies.append(body)
            if body.get("unchecked_ok"):
                return 200, {"state": "done"}
            return 409, {
                "state": "refused",
                "code": "unchecked",
                "ask": True,
                "unchecked": ["its prompt box"],
                "error": "Couldn't check its prompt box for moved. Move it anyway?",
            }

        monkeypatch.setattr(R, "post_json", post_json)
        r = c.post("/api/placement/moves/m1/undo")
        assert (
            r.status_code == 409 and r.json()["ask"] and "anyway" in r.json()["error"]
        )
        r = c.post("/api/placement/moves/m1/undo", json={"unchecked_ok": True})
        assert r.status_code == 200 and bodies[-1]["unchecked_ok"] is True
        # Not the person here: the answer is not carried.
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(False))
        c.post("/api/placement/moves/m1/undo", json={"unchecked_ok": True})
        assert "unchecked_ok" not in bodies[-1]

    def test_abort_closes_only_the_copy_and_never_one_in_use(self, client, monkeypatch):
        """R3/R4 at the route: taken over → 409, nothing closed; a session
        of that name that isn't the copy is never closed."""
        from backend.web import server

        c, inst = client
        closed = []

        async def end(title, wipe=False):
            closed.append(title)
            from fastapi.responses import JSONResponse

            return JSONResponse({"ok": True})

        monkeypatch.setattr(server, "_end_session_response", end)
        monkeypatch.setattr(Hd, "received", lambda hid: {"title": "moved"})
        monkeypatch.setattr(
            Hd, "abort", lambda hid: {"ok": False, "code": "in_use", "title": "moved"}
        )
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 409 and closed == []
        monkeypatch.setattr(Hd, "abort", lambda hid: {"ok": True, "title": "moved"})
        monkeypatch.setattr(Hd, "is_copy", lambda hid, i: False)
        dropped = []
        monkeypatch.setattr(Hd, "drop_received", lambda hid: dropped.append(hid))
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 200 and closed == [] and dropped == ["abc123def456"]
        monkeypatch.setattr(Hd, "is_copy", lambda hid, i: i is inst)
        c.post("/api/placement/handoff/abc123def456/abort")
        assert closed == ["moved"]

    def test_an_abort_with_no_session_here_settles_it_as_an_orphan(
        self, client, monkeypatch
    ):
        """Review S1 (receiver): no session here — never dropped blind; the
        orphan check decides (its tmux session ends only when certain)."""
        from backend.web import server

        c, _inst = client
        monkeypatch.setattr(server.ENGINE, "instances", {})
        calls = []
        monkeypatch.setattr(Hd, "received", lambda hid: {"title": "moved"})
        monkeypatch.setattr(Hd, "abort", lambda hid: {"ok": True, "title": "moved"})
        monkeypatch.setattr(Hd, "settle_missing", lambda hid: calls.append("settle"))
        monkeypatch.setattr(Hd, "drop_received", lambda hid: calls.append("drop"))
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 200 and calls == ["settle"]

    def test_a_failed_close_is_refused_and_given_back(self, client, monkeypatch):
        """Review S3: the close failed — 409, the record as it was."""
        from fastapi.responses import JSONResponse

        from backend.web import server

        c, inst = client
        calls = []

        async def end(title, wipe=False):
            return JSONResponse({"error": "no"}, status_code=500)

        monkeypatch.setattr(server, "_end_session_response", end)
        monkeypatch.setattr(Hd, "received", lambda hid: {"title": "moved"})
        monkeypatch.setattr(Hd, "abort", lambda hid: {"ok": True, "title": "moved"})
        monkeypatch.setattr(Hd, "is_copy", lambda hid, i: True)
        monkeypatch.setattr(Hd, "abort_failed", lambda hid: calls.append("back"))
        monkeypatch.setattr(Hd, "drop_received", lambda hid: calls.append("drop"))
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 409 and r.json()["code"] == "close_failed"
        assert calls == ["back"]

    def test_the_conversation_is_undone_only_after_the_close(self, client, monkeypatch):
        """Third read of #584, finding 6: the abort closes the copy's agent
        FIRST and undoes its conversation's placement only once that close
        succeeded; a close that failed undoes nothing (the copy keeps
        running on it) and keeps the record that undoes it later."""
        from fastapi.responses import JSONResponse

        from backend.web import server

        c, inst = client
        calls = []
        status = {"code": 200}
        conv = {"name": "mindflock_moved", "state": "continued"}

        async def end(title, wipe=False):
            calls.append("close")
            return JSONResponse({}, status_code=status["code"])

        monkeypatch.setattr(server, "_end_session_response", end)
        monkeypatch.setattr(
            Hd, "received", lambda hid: {"title": "moved", "conversation": conv}
        )
        monkeypatch.setattr(Hd, "abort", lambda hid: {"ok": True, "title": "moved"})
        monkeypatch.setattr(Hd, "is_copy", lambda hid, i: True)
        monkeypatch.setattr(
            Hd,
            "finish_abort",
            lambda hid, cv, title, *w: calls.append(("undo", hid, cv, title)) or True,
        )
        # Fourth read, item 1: the agent really stopped (tmux answered) before
        # the undo; session_teardown's own wait is pinned in
        # test_carry_conversation_abort.
        monkeypatch.setattr(
            Hd, "copy_stopped", lambda t, timeout=0: calls.append("stopped") or True
        )
        monkeypatch.setattr(Hd, "abort_failed", lambda hid: calls.append("back"))
        monkeypatch.setattr(Hd, "drop_received", lambda hid: calls.append("drop"))
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 200
        assert calls == [
            "close",
            "stopped",
            ("undo", "abc123def456", conv, "moved"),
            "drop",
        ]
        calls.clear()
        status["code"] = 500
        r = c.post("/api/placement/handoff/abc123def456/abort")
        assert r.status_code == 409 and r.json()["code"] == "close_failed"
        assert "keeps running" in r.json()["error"]
        assert calls == ["close", "back"]  # nothing undone, the record kept

    def test_undo_says_what_the_other_device_said(self, client, monkeypatch):
        """Review S5b: the toast reads ``error``."""
        c, _inst = client

        async def undo(mid, unchecked_ok=False):
            return {"ok": False, "move": {"error": "move it from ML-Rig itself"}}

        monkeypatch.setattr(Hd, "undo", undo)
        r = c.post("/api/placement/moves/m1/undo")
        assert r.status_code == 409 and "ML-Rig itself" in r.json()["error"]

    def test_cancel_is_the_person_heres_only(self, client, monkeypatch):
        """R6."""
        from backend.web.core import auth, remote

        c, _inst = client
        calls = []
        monkeypatch.setattr(
            Hd,
            "cancel_receiving",
            lambda t: calls.append(t) or {"ok": True, "title": t},
        )
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(False))
        assert c.post("/api/instances/moved/handoff/cancel").status_code == 403
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(True))
        monkeypatch.setattr(remote, "from_remote", lambda r: True)
        assert c.post("/api/instances/moved/handoff/cancel").status_code == 403
        monkeypatch.setattr(remote, "from_remote", lambda r: False)
        r = c.post("/api/instances/moved/handoff/cancel")
        assert r.status_code == 200 and calls == ["moved"]

    def test_cancel_of_a_closing_copy_is_a_readable_409(self, client, monkeypatch):
        """Its sender's abort is closing it: no cancel, and the reason says so."""
        from backend.web.core import auth, remote

        c, _inst = client
        monkeypatch.setattr(auth, "privileged", lambda scope: _aw(True))
        monkeypatch.setattr(remote, "from_remote", lambda r: False)
        with Hd._LOCK:
            Hd._RECEIVED_LOADED = True
            Hd._RECEIVED["abc123def456"] = {
                "title": "moved",
                "state": "closing",
                "closing_from": "expired",
                "closing_at": time.time(),
                "armed_at": time.time() - 60,
                "from": "ML-Rig",
            }
        r = c.post("/api/instances/moved/handoff/cancel")
        assert r.status_code == 409
        body = r.json()
        assert body["code"] == "closing" and body["ok"] is False
        assert body["error"] == (
            "moved is already being closed here: ML-Rig took the move back, "
            "and the original stays there"
        )
        assert Hd.received("abc123def456")["state"] == "closing"  # untouched

    def test_settings_say_which_agents_move_by_themselves(self, client):
        """R2: the agents whose prompt box can be read move by themselves."""
        c, _inst = client
        got = c.get("/api/placement/movable-agents").json()
        assert {"claude", "aider", "goose"} <= set(got["by_itself"])
        assert "codex" in got["by_hand"] and not set(got["by_itself"]) & set(
            got["by_hand"]
        )


async def _aw(v):
    return v


# --------------------------------------------------------------------------- #
# A move that made nothing here: its sender's transfers leave the inbox
# (second read #3)
# --------------------------------------------------------------------------- #
def _landed(root, device, tid, *, verified=False, kind="files"):
    """One received transfer in a scratch inbox, as inbox._finish writes it."""
    import json

    dest = os.path.join(root, device, tid)
    os.makedirs(dest)
    with open(os.path.join(dest, "handoff.patch"), "w") as f:
        f.write("diff")
    rec = {
        "id": tid,
        "kind": kind,
        "from_device": device,
        "from_verified": verified,
        "path": dest,
    }
    with open(dest + ".json", "w") as f:
        json.dump(rec, f)
    return dest


class TestDiscardSent:
    @pytest.fixture
    def inbox(self, tmp_path, monkeypatch):
        from backend.web.core import inbox as I

        root = str(tmp_path / "inbox")
        monkeypatch.setattr(I, "root", lambda: root)
        return root

    @pytest.fixture
    def client(self, monkeypatch):
        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        from fastapi.testclient import TestClient

        from backend.web import server

        monkeypatch.setattr(server.ENGINE, "instances", {})
        return TestClient(server.app)

    def test_only_what_that_device_sent_is_dropped(self, inbox, client, monkeypatch):
        from backend.web.core import remote, remote_origin

        mine = _landed(inbox, "laptop", "20261224-101010-aaaaaaaa")
        theirs = _landed(inbox, "intruder", "20261224-101010-bbbbbbbb")
        sure = _landed(inbox, "laptop", "20261224-101010-cccccccc", verified=True)
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        monkeypatch.setattr(
            remote_origin,
            "caller",
            lambda request: {"device": "laptop", "verified": False},
        )
        ids = [os.path.basename(p) for p in (mine, theirs, sure)]
        r = client.post(
            "/api/placement/handoff/abc123def456/abort", json={"transfers": ids}
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"ok": True, "gone": True, "discarded": [ids[0]]}
        assert not os.path.exists(mine) and not os.path.exists(mine + ".json")
        # Another device's, and a verified one for an unverified caller: kept.
        assert os.path.isdir(theirs) and os.path.isdir(sure)

    def test_this_devices_own_callers_drop_nothing(self, inbox, client, monkeypatch):
        """Only the sending device asks (over the device link): a local
        caller, a guest link, or no list drops nothing."""
        mine = _landed(inbox, "laptop", "20261224-101010-aaaaaaaa")
        tid = os.path.basename(mine)
        r = client.post(
            "/api/placement/handoff/abc123def456/abort", json={"transfers": [tid]}
        )
        assert r.json() == {"ok": True, "gone": True, "discarded": []}
        r = client.post("/api/placement/handoff/abc123def456/abort")
        assert r.json() == {"ok": True, "gone": True}
        assert os.path.isdir(mine)

    def test_nothing_goes_while_a_copy_exists_or_a_session_works_in_it(
        self, inbox, monkeypatch
    ):
        mine = _landed(inbox, "laptop", "20261224-101010-aaaaaaaa")
        tid = os.path.basename(mine)
        work = SimpleNamespace(
            Title="b", Path=os.path.join(mine, "repo"), GetWorktreePath=lambda: ""
        )
        srv = SimpleNamespace(ENGINE=SimpleNamespace(instances={"b": work}))
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        # A session's folder is inside it (a bundle's checkout): kept.
        assert Hd.discard_sent("abc123def456", [tid], "laptop") == []
        srv.ENGINE.instances = {}
        # A copy was made for this move: its abort closes it instead.
        monkeypatch.setattr(Hd, "received", lambda hid: {"title": "b"})
        assert Hd.discard_sent("abc123def456", [tid], "laptop") == []
        monkeypatch.setattr(Hd, "received", lambda hid: None)
        assert Hd.discard_sent("abc123def456", [tid, "../x", 5], "laptop") == [tid]
        assert not os.path.exists(mine)


def test_a_folder_shared_with_another_person_never_moves(tmp_path, monkeypatch):
    """Only the sandbox here holds what runs in it: the copy on the other
    computer would run as the owner."""
    w = _World(tmp_path, monkeypatch)
    inst = w.srv.ENGINE.instances["build"]
    inst.PeerShare = "a" * 20
    r = w.move(reason="moved by hand")
    assert r["state"] != "moved" and r.get("code") == "peer_share", r
    assert not w.created
