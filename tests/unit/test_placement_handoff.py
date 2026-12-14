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
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(
            Hd, "_row", lambda t: {"title": t, "activity": "idle", "status": "ready"}
        )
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

        async def rollback(dev, name):
            self.rolled_back.append(name)
            return ""

        monkeypatch.setattr(Hd, "_rollback_remote", rollback)

        async def refresh(key):
            if refresh_fails:
                raise RuntimeError("the device list hiccuped")

        monkeypatch.setattr(R, "refresh_instances", refresh)

        async def post_json(dev, path, body, timeout=0):
            if path.endswith("/release"):
                world.released.append(path)
                # Released only after the close here.
                assert world.closed_here, "released before the source closed"
                return 200, {"ok": True}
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
        assert res["state"] == "done", res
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

    # -- review #4: input during the move -------------------------------------
    @pytest.mark.parametrize(
        "what",
        ["a queued prompt", "a message", "a new turn"],
    )
    def test_input_during_the_move_keeps_it_here(self, tmp_path, monkeypatch, what):
        from backend.web.core import mailbox

        def arrive(w):
            assert Hd.moving("build")  # /send and rename refuse meanwhile
            assert w.queue["build"]["enabled"] is False  # the queue is paused
            if what == "a queued prompt":
                w.queue["build"]["items"] = [{"id": "q1", "text": "also lint"}]
            elif what == "a message":
                monkeypatch.setattr(mailbox, "unread_count", lambda t: 1)
            else:
                monkeypatch.setattr(
                    Hd, "_row", lambda t: {"title": t, "activity": "working"}
                )

        w = _World(tmp_path, monkeypatch, during=arrive)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed", res
        assert w.closed_here == [] and w.rolled_back == ["build"]
        assert w.queue["build"]["enabled"] is True  # as it was before the move
        assert not Hd.moving("build")

    # -- review #5: a close that fails ----------------------------------------
    def test_a_failed_close_here_closes_the_copy_there(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        w.close_status = 409
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "close_failed", res
        assert w.rolled_back == ["build"] and w.released == []

    # -- review #7: queued, never started ------------------------------------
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

    def test_rollback_cancels_a_queued_create_too(self, monkeypatch):
        from backend.web.core import remote as R

        posted = []

        async def post_json(dev, path, body, timeout=0):
            posted.append(path)
            return 404, {}

        monkeypatch.setattr(R, "post_json", post_json)
        assert asyncio.run(Hd._rollback_remote({"key": "rig"}, "build")) == ""
        assert posted == ["/api/launch-gate/build/cancel", "/api/instances/build/close"]

    def test_a_restart_mid_move_keeps_the_source_and_cancels_the_copy(
        self, tmp_path, monkeypatch
    ):
        import json

        from backend.web.core import send_session as SS

        w = _World(tmp_path, monkeypatch)
        w.queue["build"]["enabled"] = False  # paused by the move
        os.makedirs(os.path.dirname(Hd.moves_path()), exist_ok=True)
        with open(Hd.moves_path(), "w") as f:
            json.dump(
                {
                    "build": {
                        "id": "abc",
                        "device": "rig",
                        "state": "running",
                        "remote_title": "build",
                        "queue_was": True,
                    },
                    "gone": {
                        "id": "def",
                        "device": "rig",
                        "state": "running",
                        "remote_title": "gone",
                        "closed_here": "gone",
                    },
                },
                f,
            )
        monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": d})
        out = asyncio.run(Hd.recover())
        assert {o["title"]: o["state"] for o in out} == {
            "build": "rolled_back",
            "gone": "done",
        }
        assert w.rolled_back == ["build"]  # only the copy that never took over
        assert w.queue["build"]["enabled"] is True
        assert json.load(open(Hd.moves_path())) == {}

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

    # -- review #9: size ----------------------------------------------------------
    def test_too_much_uncommitted_work_is_refused_before_sending(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("MINDFLOCK_HANDOFF_MAX_MB", "1")
        w = _World(tmp_path, monkeypatch)
        with open(os.path.join(w.src, "big.bin"), "wb") as f:
            f.write(os.urandom(2 * 1024 * 1024))
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "too_big", res
        assert "more than a move carries" in res["error"]
        assert w.created == [] and not hasattr(w, "patch")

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

    def test_send_and_rename_are_refused_while_it_moves(self, client, monkeypatch):
        from backend.web.core import rename as RN

        c, inst = client
        monkeypatch.setattr(Hd, "moving", lambda t: t == inst.Title)
        r = c.post("/api/instances/%s/send" % inst.Title, json={"text": "hi"})
        assert r.status_code == 409 and r.json().get("moving"), r.text
        from backend.web import server

        res = RN.rename_session(server, inst.Title, inst.Title + "-2")
        assert res.status == 409 and res.body.get("moving")

    def test_handoff_status_and_release_only_for_the_sender(self, client, monkeypatch):
        """Review #8: the record is the move's id; only this device or the
        device whose placement made the session may read or release it."""
        from backend.web.core import remote, remote_origin

        c, inst = client
        Hd._received("abc123def456", title="moved", state="applied", tree="t", want="t")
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
        from backend.web import server

        enabled = []
        monkeypatch.setattr(
            server._prompt_queue,
            "set_flags",
            lambda t, **kw: enabled.append((t, kw.get("enabled"))),
        )
        r = c.post("/api/placement/handoff/abc123def456/release")
        assert r.status_code == 200 and enabled == [("moved", True)]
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
