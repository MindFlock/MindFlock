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
        assert ok["state"] == "ok"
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
    ):
        from backend.web.core import remote as R
        from backend.web.core import send_files as SF
        from backend.web.core import send_session as SS

        self.src = _repo(str(tmp_path / "src"))
        _dirty(self.src)
        self.closed_here = []
        self.rolled_back = []
        self.created = []
        inst = SimpleNamespace(
            Title="build", Program="claude", Spawned=False, Path=self.src
        )
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances={"build": inst}),
            _end_session_response=self._end,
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
            return "build", {"title": "build"}

        monkeypatch.setattr(SS, "_create", create)

        async def verified(dev, name, timeout=0):
            if change_during:
                with open(os.path.join(self.src, "app.py"), "a") as f:
                    f.write("# typed during the move\n")
            if verify == "ok":
                return {"state": "ok", "tree": "x"}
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
        monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})
        from backend.web.core import remote_origin

        monkeypatch.setattr(remote_origin, "note_placed_out", lambda d, t: None)

    async def _end(self, title, wipe=False):
        self.closed_here.append((title, wipe))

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
