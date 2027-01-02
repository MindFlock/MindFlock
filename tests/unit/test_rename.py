"""A rename IS the title (backend.web.core.rename + rename_stores).

Never touches tmux (the tmux steps are monkeypatched), the live engine
(a stand-in engine), or the real config dir (HOME and every store file point
into tmp_path).
"""

from __future__ import annotations

import json
import os
import re
import threading
import types
from pathlib import Path

import pytest

from backend.session import tmux
from backend.web.core import aliases, events
from backend.web.core import rename
from backend.web.core import rename_stores  # noqa: F401 — registers the stores
from backend.web.core import start_right  # noqa: F401 — registers start_right.json

REPO = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """HOME (so config.GetConfigDir) in tmp_path, every load-once store
    reloaded from there, and no tmux."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".mindflock").mkdir(parents=True)
    from backend.web.core import (
        asking,
        guests,
        hidden_sessions,
        ownership,
        person_sessions,
        shared_branch,
    )
    from backend.web.core import budget
    from backend.web.core import terminal

    for mod, attr in (
        (aliases, "_ALIASES"),
        (hidden_sessions, "_HIDDEN"),
        (person_sessions, "_PERSON"),
        (shared_branch, "_SHARED"),
        (ownership, "_OWNERS"),
        (guests, "_LINKS"),
        (budget, "_BUDGET_OV"),
        (rename, "_MAP"),
    ):
        monkeypatch.setattr(mod, attr, None)
    monkeypatch.setattr(asking, "_STORE_LOADED", True)
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", tmp_path / "exit")
    monkeypatch.setattr(rename, "_tmux_rename", lambda o, n: True)
    monkeypatch.setattr(rename, "_pane_pid", lambda name: "4242")
    yield


class _Inst:
    def __init__(self, title, parent="", branch=""):
        self.Title = title
        self.Parent = parent
        self.Branch = branch
        self.PeerShare = ""
        self._tmux_session = types.SimpleNamespace(
            sanitized_name=tmux.to_mindflock_tmux_name(title)
        )
        self._git_worktree = types.SimpleNamespace(sessionName=title)


class _Engine:
    def __init__(self, *insts):
        self.instances = {i.Title: i for i in insts}
        self.lock = threading.RLock()
        self.saves = []

    def save(self, exclude_titles=()):
        self.saves.append(tuple(exclude_titles))


def _srv(*insts):
    """A stand-in for backend.web.server: what core.rename reaches for."""
    from backend.web.core import peer_guard

    eng = _Engine(*insts)
    srv = types.SimpleNamespace(
        ENGINE=eng,
        _aliases=aliases,
        _events=events,
        _peer_guard=peer_guard,
        _session_branches=lambda: {
            t: getattr(i, "Branch", "") for t, i in eng.instances.items()
        },
        # No agent tmux is running in the stand-in (the migration skips live ones).
        _live_session_name=lambda name: None,
    )
    return srv


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "name",
    ["", "  ", " lead", "trail ", "a/b", "a\\b", "dev::x", "a\x07b", "..", "x" * 121],
)
def test_invalid_names(name):
    assert rename.title_error(name)


@pytest.mark.parametrize(
    "name", ["fix-login", "Fix Login 2", "sc-123.v2", "a:b", "修复"]
)
def test_valid_names(name):
    assert rename.title_error(name) == ""


# --------------------------------------------------------------------------- #
# The rename
# --------------------------------------------------------------------------- #
def test_rename_moves_engine_key_instance_and_children():
    lead, kid = _Inst("old"), _Inst("kid", parent="old")
    srv = _srv(lead, kid)
    res = rename.rename_session(srv, "old", "new")
    assert res.status == 200 and res.body == {"title": "new", "from": "old"}
    assert set(srv.ENGINE.instances) == {"new", "kid"}
    assert srv.ENGINE.instances["new"] is lead and lead.Title == "new"
    assert lead._tmux_session.sanitized_name == "mindflock_new"
    assert lead._git_worktree.sessionName == "new"
    assert kid.Parent == "new"
    # Saved with the old title excluded = tombstoned for co-running servers.
    assert srv.ENGINE.saves == [("old",)]


def test_rename_refusals():
    srv = _srv(_Inst("a"), _Inst("b"), _Inst("c d"))
    assert rename.rename_session(srv, "nope", "x").status == 404
    assert rename.rename_session(srv, "a", "bad/name").status == 400
    r = rename.rename_session(srv, "a", "b")
    assert r.status == 409 and r.body["session"] == "b"
    # Two titles that share one tmux name ("cd" and "c d") cannot coexist.
    r = rename.rename_session(srv, "a", "cd")
    assert r.status == 409 and r.body["session"] == "c d"
    # A name another session SHOWS (its alias) is taken too.
    aliases.set_alias("b", "Login fix")
    assert rename.rename_session(srv, "a", "Login fix").status == 409
    assert rename.rename_session(srv, "dev::a", "x").status == 409
    assert srv.ENGINE.saves == []


def test_rename_refuses_peer_session():
    inst = _Inst("shared")
    inst.PeerShare = "share-1"
    srv = _srv(inst)
    r = rename.rename_session(srv, "shared", "mine")
    assert r.status == 409 and r.body.get("peer_share")


def test_same_name_is_a_noop():
    srv = _srv(_Inst("a"))
    r = rename.rename_session(srv, "a", " a ")
    assert r.status == 200 and r.body["unchanged"] is True
    assert srv.ENGINE.saves == []


def test_tmux_refusal_changes_nothing(monkeypatch):
    monkeypatch.setattr(rename, "_tmux_rename", lambda o, n: False)
    srv = _srv(_Inst("a"))
    assert rename.rename_session(srv, "a", "b").status == 409
    assert set(srv.ENGINE.instances) == {"a"}


def test_rename_emits_session_renamed_and_rekeys_snapshot(monkeypatch):
    events.set_sessions_snapshot(
        [{"title": "old", "branch": "b"}, {"title": "kid", "parent": "old"}]
    )
    seen = []
    unsub = events.BUS.subscribe(
        lambda e: seen.append(e) if e["event"] == "session.renamed" else None
    )
    try:
        rename.rename_session(
            srv := _srv(_Inst("old"), _Inst("kid", "old")), "old", "new"
        )
    finally:
        unsub()
        snap = events.sessions_snapshot()
        events.set_sessions_snapshot([])
    assert srv.ENGINE.instances["kid"].Parent == "new"
    assert [(e["session"], e["data"]["from"], e["data"]["to"]) for e in seen] == [
        ("old", "old", "new")
    ]
    assert {r["title"] for r in snap} == {"new", "kid"}
    assert [r for r in snap if r["title"] == "kid"][0]["parent"] == "new"


def test_alias_is_dropped_by_the_rename():
    aliases.set_alias("old", "Pretty")
    rename.rename_session(_srv(_Inst("old")), "old", "Pretty")
    assert aliases.all_aliases() == {}


# --------------------------------------------------------------------------- #
# Files named after the tmux name
# --------------------------------------------------------------------------- #
def test_marker_files_follow_the_tmux_name(tmp_path):
    from backend.providers import activity_markers, thread_markers
    from backend.web.core import voice

    act, thr, vf = (
        activity_markers.marker_dir(),
        thread_markers.marker_dir(),
        voice.flag_dir(),
    )
    for d in (act, thr, vf):
        d.mkdir(parents=True, exist_ok=True)
    (act / "mindflock_old.json").write_text("{}")
    (act / "mindflock_old.reply.json").write_text("{}")
    (act / "mindflock_old_sh.json").write_text("{}")
    (act / "mindflock_old-2.json").write_text("{}")  # another session's
    (thr / "mindflock_old.thread").write_text("sid")
    (thr / "mindflock_old@work.thread").write_text("sid2")
    (vf / "mindflock_old.flock").write_text("x")
    rename.rename_session(_srv(_Inst("old")), "old", "new")
    assert sorted(os.listdir(act)) == [
        "mindflock_new.json",
        "mindflock_new.reply.json",
        "mindflock_new_sh.json",
        "mindflock_old-2.json",
    ]
    assert sorted(os.listdir(thr)) == [
        "mindflock_new.thread",
        "mindflock_new@work.thread",
    ]
    assert os.listdir(vf) == ["mindflock_new.flock"]


def test_running_agents_exit_code_lands_under_the_new_name(tmp_path):
    from backend.web.core import terminal

    rename.rename_session(_srv(_Inst("old")), "old", "new")
    old_p = terminal._exit_marker_path("mindflock_old")
    assert old_p.is_symlink()
    # What the running wrapper does when the agent exits: `echo $? > old`.
    with open(old_p, "w") as fh:
        fh.write("137\n")
    assert terminal._read_exit_marker("mindflock_new") == 137
    # The session going takes the link with it.
    rename.forget("new")
    assert not old_p.is_symlink()


def test_finished_agents_exit_marker_is_moved():
    from backend.web.core import terminal

    p = terminal._exit_marker_path("mindflock_old")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("0\n")
    rename.rename_session(_srv(_Inst("old")), "old", "new")
    assert not p.exists() and terminal._read_exit_marker("mindflock_new") == 0


def test_mcp_run_file_carries_the_new_identity():
    from backend.providers import mcp_attach

    old_p = mcp_attach.run_file_path("mindflock_old")
    os.makedirs(os.path.dirname(old_p), exist_ok=True)
    doc = {
        "mcpServers": {
            mcp_attach.SERVER_NAME: {"env": {"MINDFLOCK_SESSION_TITLE": "old"}},
            "other": {"env": {}},
        }
    }
    Path(old_p).write_text(json.dumps(doc))
    mcp_attach._LAUNCHED["mindflock_old"] = True
    rename.rename_session(_srv(_Inst("old")), "old", "new")
    for p in (old_p, mcp_attach.run_file_path("mindflock_new")):
        got = json.loads(Path(p).read_text())
        assert got["mcpServers"][mcp_attach.SERVER_NAME]["env"] == {
            "MINDFLOCK_SESSION_TITLE": "new"
        }
    assert "mindflock_new" in mcp_attach._LAUNCHED
    rename.forget("new")
    assert not os.path.exists(old_p)


# --------------------------------------------------------------------------- #
# renamed_from: old titles keep reaching the session
# --------------------------------------------------------------------------- #
def test_renamed_from_chain_overlay_and_resolve():
    srv = _srv(_Inst("a"))
    rename.rename_session(srv, "a", "b")
    rename.rename_session(srv, "b", "c")
    assert rename.resolve("a") == "c" and rename.resolve("b") == "c"
    rows = [{"title": "c"}, {"title": "x", "device": "mac"}]
    rename.overlay(rows)
    assert rows[0]["renamed_from"] == ["a", "b"] and "renamed_from" not in rows[1]
    # Persisted.
    rename._reset_for_tests()
    assert rename.resolve("a") == "c"


def test_rewrite_path_only_for_dead_old_titles():
    rename._note_renamed("old", "new", "")
    live = {"new"}
    assert (
        rename.rewrite_path("/api/instances/old/send", live)
        == "/api/instances/new/send"
    )
    assert rename.rewrite_path("/api/instances/old", live) == "/api/instances/new"
    assert (
        rename.rewrite_path("/api/instances/other/x", live) == "/api/instances/other/x"
    )
    assert rename.rewrite_path("/api/sessions/old", live) == "/api/sessions/old"
    # The old name is a live session again: it is THAT session's now.
    assert rename.rewrite_path("/api/instances/old/x", {"old", "new"}) == (
        "/api/instances/old/x"
    )


def test_prune_drops_gone_and_relaunched():
    rename._note_renamed("a", "b", "100")
    rename._note_renamed("c", "d", "200")
    rename._note_renamed("e", "f", "300")
    pids = {"mindflock_b": "100", "mindflock_d": "999"}
    dropped = rename.prune({"b", "d"}, pane_pid=lambda n: pids.get(n, ""))
    # d relaunched (pane pid moved on); f is gone; b still runs as launched.
    assert sorted(dropped) == ["c", "e"]
    assert rename.resolve("a") == "b"


# --------------------------------------------------------------------------- #
# The stores
# --------------------------------------------------------------------------- #
PID = "01234567-89ab-cdef-0123-456789abcdef"


def test_stores_move_with_the_rename():
    from backend.web.core import (
        autopilot,
        finished_children,
        hidden_sessions,
        mailbox,
        person_sessions,
        ports,
        prompt_queue,
        sleep,
        worker_order,
    )

    hidden_sessions.set_hidden_by("old", "verify")
    person_sessions.set_person("old", PID)
    with sleep._LOCK:
        sleep._load()["old"] = {"since": 1.0, "reason": "idle", "freed_mb": 1}
        sleep._persist()
    prompt_queue._save({"old": {"items": [{"id": "1", "text": "hi"}]}})
    autopilot._save({"old": {"depth": "commit"}})
    port = ports.allocate("old")
    with mailbox._mutate() as data:
        mailbox._box(data, "old", create=True)["messages"].append(
            {"from": "lead", "to": "old", "text": "x"}
        )
        mailbox._box(data, "lead", create=True)["messages"].append(
            {"from": "old", "to": "lead", "text": "y"}
        )
    finished_children._save({"old": [{"title": "w1"}], "lead": [{"title": "old"}]})
    with worker_order.edit() as data:
        data.setdefault("parents", {})["lead"] = {
            "workers": {
                "old": {"after": ["w0"]},
                "w2": {"after": ["old"], "why": {"old": "r"}},
            },
            "planned": {"old": ["w3"]},
        }

    rename.rename_session(_srv(_Inst("old"), _Inst("lead")), "old", "new")

    assert hidden_sessions._load() == {"new": "verify"}
    assert person_sessions._load() == {"new": PID}
    assert list(sleep._load()) == ["new"]
    assert list(prompt_queue._load()) == ["new"]
    assert list(autopilot._load()) == ["new"]
    assert ports.get("new") == port and ports.get("old") is None
    boxes = mailbox._load()[0]["boxes"]
    assert set(boxes) == {"new", "lead"}
    assert boxes["new"]["messages"][0]["to"] == "new"
    assert boxes["lead"]["messages"][0]["from"] == "new"
    assert finished_children._load() == {
        "new": [{"title": "w1"}],
        "lead": [{"title": "new"}],
    }
    lead = worker_order.load()["parents"]["lead"]
    assert set(lead["workers"]) == {"new", "w2"}
    assert lead["workers"]["w2"] == {"after": ["new"], "why": {"new": "r"}}
    assert lead["planned"] == {"new": ["w3"]}


def test_hand_edit_note_and_ticket_chip_follow_the_rename():
    from types import SimpleNamespace

    from backend.web.core import hand_edits, session_tickets

    hand_edits.note("old", "src/app.py", 7, 7)
    story = SimpleNamespace(
        id="123",
        slug="sc-123",
        name="Fix it",
        app_url="https://t.test/123",
        state="To do",
    )
    session_tickets.remember("old", "shortcut", story, now=1.0)

    rename.rename_session(_srv(_Inst("old")), "old", "new")

    assert hand_edits.pending("old") == []
    line, _ = hand_edits.ride_enter("new")
    assert "src/app.py line 7" in line
    assert session_tickets.row_field("old") is None
    assert session_tickets.row_field("new")["key"] == "sc-123"


def test_flights_guests_and_fences_follow():
    from backend.config import red_zones
    from backend.web.core import flights, guests

    with flights._LOCK:
        flights._save_flights_locked(
            {
                "f1": {
                    "id": "f1",
                    "session": "old",
                    "steps": [{"title": "old"}],  # a step LABEL — left alone
                    "step_state": [{"detail": {"children": ["old", "w"]}}],
                }
            }
        )
    with guests._LOCK:
        guests._load()["L1"] = {"token": "t", "sessions": ["old", "x"]}
        guests._persist()
    wt = str(Path(os.environ["HOME"]) / "wt")
    os.makedirs(wt, exist_ok=True)
    red_zones.set_session_fence(
        wt, "mindflock_w", ["src/**"], owner="orch:old", by="old"
    )
    red_zones.set_session_fence(wt, "mindflock_old", ["docs/**"], owner="orch:lead")

    rename.rename_session(_srv(_Inst("old"), _Inst("w")), "old", "new")

    f = flights._load_flights_locked()["f1"]
    assert f["session"] == "new" and f["steps"] == [{"title": "old"}]
    assert f["step_state"][0]["detail"]["children"] == ["new", "w"]
    assert guests._load()["L1"]["sessions"] == ["new", "x"]
    sessions = red_zones._load()["worktrees"][os.path.realpath(wt)]["sessions"]
    assert set(sessions) == {"mindflock_w", "mindflock_new"}
    assert sessions["mindflock_w"]["owner"] == "orch:new"
    assert sessions["mindflock_w"]["by"] == "new"


def test_followups_follow_but_past_checks_keep_their_name(monkeypatch):
    from backend.web.addons.followup import store

    monkeypatch.delenv("MINDFLOCK_FOLLOWUPS_FILE", raising=False)
    rows = [
        {
            "id": "f1",
            "title": "rate",
            "question": "flat?",
            "session": "old",
            "status": "checking",
            "checking": {"session": "old", "started_at": 1.0},
            "checks": [{"session": "old", "verdict": "not_yet"}],
        },
        {"id": "f2", "title": "other", "question": "q", "session": "x"},
    ]
    store._dump(rows)

    rename.rename_session(_srv(_Inst("old")), "old", "new")

    got = {r["id"]: r for r in store._read(strict=True)}
    assert got["f1"]["session"] == "new"
    assert got["f1"]["checking"]["session"] == "new"
    assert got["f1"]["checks"][0]["session"] == "old"
    assert got["f2"]["session"] == "x"


def test_a_failing_store_never_stops_the_rename(monkeypatch):
    def boom(old, new):
        raise RuntimeError("x")

    rename.register("boom", boom)
    try:
        srv = _srv(_Inst("old"))
        r = rename.rename_session(srv, "old", "new")
    finally:
        rename.REGISTRY[:] = [s for s in rename.REGISTRY if s.name != "boom"]
    assert r.status == 200 and r.body["failed_stores"] == ["boom"]
    assert "new" in srv.ENGINE.instances


# --------------------------------------------------------------------------- #
# A new title-keyed store must be registered
# --------------------------------------------------------------------------- #
#: Config-dir JSON files that are NOT keyed by session title, and why.
NOT_SESSION_KEYED = {
    "danger_list.json": "the danger list (core.danger_list): groups of command and path patterns and MCP verbs, one list for the install; no title is a key",
    "left_running.json": "what a closed session left running (core.session_reap.note_left): rows keyed by pid and start time; the title is the closed session's name as it was, said in the row, not a key",
    "held.json": "a held folder's own record in the holding folder (core.holding): keyed by the held id, with the path it came from; no title is a key",
    "decisions.json": "dismissed decision-card ids (core.decisions): hashes of the ask, kept 14 days; no title is a key",
    "carry.json": "how far looks good goes (core.carry): rules keyed by project (repo slug or folder) and chips keyed by check-card id; no title is a key",
    "away.json": "While you were away (core.away): when the person last gave input, the last absence, and the sessions that landed with when; a record of what happened, read only for sessions that still exist under that name, no title is a key",
    "answers.json": "Your answers (core.needs_you): a record of past answers, each naming the session it went to then; history, no title is a key",
    "heavy_gate.json": "the heavy-job gate's machine-wide config (run dir): no session in it",
    "state.json": "the engine itself — renamed by core.rename directly",
    "teardowns.json": "sessions already out of the registry (core.session_teardown): nothing left to rename",
    "instances.json": "engine (legacy name)",
    "config.json": "engine config",
    "streaming_config.json": "a Moonshine model file in the voice dir (core.speech_moonshine.MODEL_FILES), not a store",
    "settings.json": "settings (no per-session keys)",
    "self_watch.json": "the memory watch's own record (core.self_watch), keyed by shared-server name: allowances, restart history, answers, the lease; no session key in it",
    "unattended_alive.json": "the missed-run watchdog's own marks (core.unattended: last_alive, missed_at, watch_since): no session in it",
    "unattended.json": "runs that didn't succeed (core.unattended), keyed by the run (flight id, schedule and start time, ticket); its `session` is only the link Open follows, and an item is cleared once its run succeeds",
    "memory_episodes.json": "memory episodes (core.memory_episode): what each one slept, moved and held, named as the sessions were called then; the open one's titles are a record of what happened, not keys",
    "turn_pause.json": "ladder step 4 (core.turn_pause): only when the standing pause began ({engaged_at}); which sessions wait is not kept",
    "placement.json": "device placement's settings and per-repo pins and hints (core.placement_store), keyed by repository, never by session",
    "long_commands.json": 'which long commands were announced / left (core.long_commands), keyed by process "pid:start" with a time; no session titles',
    "clean_stop.json": "when a server last stopped in an orderly way ({at, pid}; core.revive.note_clean_stop), no session keys",
    "status.json": "Reach my devices from anywhere's no-secrets status snapshot for the doctor (core.devices_anywhere), no session keys",
    "install.json": "install record",
    "feedback_drafts.json": "reports about MindFlock an agent drafted (core.feedback), keyed by draft id; `session` is only a label for who drafted it, and a draft is read within minutes",
    "update_auto.json": "what the automatic updater tried and reported, keyed by version",
    "worktree_gc.json": "the worktree garbage collector's notice + last-collection state, no keys",
    "worktree_gc_fetch.json": "disk cleanup's base-fetch throttle, keyed by repository path",
    "worktree_gc_sizes.json": "disk cleanup's size cache, keyed by folder path",
    "disk_ledger_sizes.json": "disk cleanup's size cache for the folders inside items (node_modules…), keyed by folder path",
    "registry.json": "GitNexus's own index registry (~/.gitnexus/registry.json, core.disk_ledger reads it and drops dead entries by path), not a MindFlock store",
    "info.json": "what a kept-work folder (~/.mindflock/kept-work/<time>_<name>/) saved from a removed worktree; one per folder, keyed by nothing",
    "pricing.json": "model prices",
    "recently_closed.json": "a closed session keeps the name it closed under",
    "recently_closed_removed.json": "how many Recently closed rows the age rule took since the person last saw it (core.recently_closed.removed_notice): a count and a time; no title at all",
    "ntfy_recent.json": "recent phone pushes, keyed by a hash of their words",
    "remote_devices.json": "devices",
    "fleet.json": "devices",
    "ssh_devices.json": "devices added over SSH (core.ssh_device), keyed by ssh target, no session titles",
    "fleet_pairing.json": "devices (pending pairings + their alarms)",
    "fleet_update.json": "devices",
    "settings_sync.json": "settings sync",
    "update_announced.json": "release notes",
    "update.json": "self-update",
    "session_templates.json": "templates (named by template)",
    "plans.json": "flight plans hold no session",
    "trigger_state.json": "flight triggers by plan",
    "hook_tokens.json": "flight hook tokens by flight",
    "sky_notes.json": "sky notes by plan",
    "window_refresh.json": "by provider",
    "dbclient.json": "db client",
    "dbclient_tests.json": "db client",
    "todos.json": "assistant todos",
    "guest_links.json": "registered (sessions lists)",
    "automation_here.json": "pipeline hand-over",
    "auth.json": "provider credentials",
    "hooks.json": "provider hook config",
    "endpoint.json": "shared MCP bridge",
    "bridge.json": "shared MCP bridge",
    "servers.json": "shared MCP bridge",
    "mcp.json": "peer MCP config",
    "opencode.json": "an agent CLI's own config file in a work tree (providers.config tree_config), not a MindFlock store",
    "kilo.json": "an agent CLI's own config file in a work tree (providers.config tree_config), not a MindFlock store",
    "crush.json": "an agent CLI's own config file in a work tree (providers.config tree_config), not a MindFlock store",
    "links.json": "peer links",
    "drivers.json": "db client drivers",
    "packages.json": "voice packages",
    "direct_url.json": "package metadata",
    "rename_migration.json": "core.rename's own once-marker",
    "test_plans.json": "registered",
    "pr_watch.json": "registered",
    "phones.json": "paired phones (core.mobile_access), keyed by phone id",
    "user_guards.json": "the person's guard hooks (core.user_guards): commands, not sessions",
    "user_guards_runs.json": "guard hooks' last runs, keyed by hook id; a title in an entry is history",
    "review_notes.json": "registered",
    "setup_trust.json": "registered (the sessions waiting on an approval)",
    "prefs.json": "session search's on/off switch (core.session_search), one per device",
    "profile_home.json": "account-profile options (providers.profile_home), keyed by profile id",
    "keybindings.json": "a file name in an agent CLI's own config dir (providers.profile_home), not a store",
    "version.json": "a file name in an agent CLI's own config dir (providers.profile_home), not a store",
    "models_cache.json": "a file name in an agent CLI's own config dir (providers.profile_home), not a store",
    "claude.json": "an agent login/config file name send_files never sends (core.send_files), not a store",
    "oauth_creds.json": "an agent login file name send_files never sends (core.send_files), not a store",
    "transfer.json": "an unfinished file transfer's manifest in the inbox (core.inbox), keyed by transfer id",
    # Frontend / editor project files the server reads, not stores.
    "package.json": "npm manifest",
    "tsconfig.json": "TypeScript config",
    "jsconfig.json": "editor config",
}


def _store_filenames():
    """``"<name>.json"`` literals in the server-side source: every JSON store."""
    names = set()
    for sub in (
        "backend/web",
        "backend/config",
        "backend/providers",
        "backend/ticket_ingestion",
    ):
        for p in (REPO / sub).rglob("*.py"):
            for m in re.finditer(
                r"[\"']([a-z][a-z0-9_]*\.json)[\"']", p.read_text("utf-8")
            ):
                names.add(m.group(1))
    return names


def test_every_json_store_is_registered_or_explained():
    registered = rename.registered_files()
    unknown = sorted(
        n
        for n in _store_filenames()
        if n not in registered and n not in NOT_SESSION_KEYED
    )
    assert not unknown, (
        "new JSON store(s) %s: if they key anything by session title, register a "
        "rename for them in backend/web/core/rename_stores.py; else add them to "
        "NOT_SESSION_KEYED here with the reason" % unknown
    )


def test_memory_dicts_still_exist():
    """The in-memory entries name module attributes; a renamed attribute would
    silently stop moving."""
    import importlib

    for modname, attr in rename_stores._MEMORY_DICTS + rename_stores._MEMORY_TMUX_DICTS:
        assert isinstance(getattr(importlib.import_module(modname), attr), dict), (
            modname,
            attr,
        )


# --------------------------------------------------------------------------- #
# Migration
# --------------------------------------------------------------------------- #
def test_migration_renames_free_valid_aliases(tmp_path):
    srv = _srv(_Inst("t1"), _Inst("t2"), _Inst("t3"), _Inst("taken"))
    aliases.set_alias("t1", "Login fix")
    aliases.set_alias("t2", "bad/name")
    aliases.set_alias("t3", "taken")
    aliases.set_alias("gone", "Whatever")
    assert rename.migrate_once(srv) == {"t1": "Login fix"}
    assert "Login fix" in srv.ENGINE.instances
    # The unmigratable stay aliases (displayName keeps showing them).
    assert aliases.all_aliases() == {
        "t2": "bad/name",
        "t3": "taken",
        "gone": "Whatever",
    }
    # Every start retries what is left: an alias that became valid moves.
    aliases.set_alias("t2", "fine-now")
    assert rename.migrate_once(srv) == {"t2": "fine-now"}
    assert rename.migrate_once(srv) == {}


def test_migration_leaves_a_running_agent_alone_until_it_is_down(tmp_path):
    """A running agent's MCP server holds the old title (and may predate rename
    support): renaming under it strands its identity. It migrates at a start
    when its agent is down."""
    srv = _srv(_Inst("busy"), _Inst("idle"))
    live = {"busy"}
    srv._live_session_name = lambda name: (
        name if any(name.endswith(t) for t in live) else None
    )
    aliases.set_alias("busy", "Busy one")
    aliases.set_alias("idle", "Idle one")
    assert rename.migrate_once(srv) == {"idle": "Idle one"}
    assert "busy" in srv.ENGINE.instances
    live.clear()
    assert rename.migrate_once(srv) == {"busy": "Busy one"}


# --------------------------------------------------------------------------- #
# MCP identity
# --------------------------------------------------------------------------- #
def _identity(title, pane_session=""):
    from backend.mcp.identity import Identity

    env = {"MINDFLOCK_SESSION_TITLE": title, "MINDFLOCK_MCP_MANAGED": "1"}
    if pane_session:
        env.update(TMUX="/tmp/x,1,0", TMUX_PANE="%1")

    def run(cmd, **kw):
        return types.SimpleNamespace(returncode=0, stdout=pane_session + "\n")

    return Identity(env=env, run=run)


def test_identity_follows_a_rename():
    rows = [{"title": "new", "tmux_name": "mindflock_new", "renamed_from": ["old"]}]
    assert _identity("old", "mindflock_new").resolve(rows) == "new"
    assert _identity("old").resolve(rows) == "new"


def test_identity_with_a_namesake_in_the_old_name():
    rows = [
        {"title": "new", "tmux_name": "mindflock_new", "renamed_from": ["old"]},
        {"title": "old", "tmux_name": "mindflock_old"},
    ]
    # We run in the renamed session's pane: we are it, not the namesake.
    assert _identity("old", "mindflock_new").resolve(rows) == "new"
    # The namesake's own MCP is the namesake.
    assert _identity("old", "mindflock_old").resolve(rows) == "old"


def test_identity_renamed_but_in_another_pane_fails_closed():
    rows = [
        {"title": "new", "tmux_name": "mindflock_new", "renamed_from": ["old"]},
        {"title": "x", "tmux_name": "mindflock_x"},
    ]
    ident = _identity("old", "mindflock_x")
    assert ident.resolve(rows) is None and "renamed" in ident.reason


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #
def test_route_and_old_title_routing(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    eng = _Engine(_Inst("old"))
    monkeypatch.setattr(server, "ENGINE", eng)
    client = TestClient(server.app)
    r = client.post("/api/instances/old/rename", json={"to": "new"})
    assert r.status_code == 200 and r.json() == {"title": "new", "from": "old"}
    assert list(eng.instances) == ["new"]
    r = client.post("/api/instances/new/rename", json={"to": ""})
    assert r.status_code == 400
    # A request still naming the old title reaches the renamed session.
    seen = []
    monkeypatch.setattr(
        server,
        "_inst_or_404",
        lambda t: (seen.append(t), (None, server.JSONResponse({}, 404)))[1],
    )
    client.get("/api/instances/old/budget")
    assert seen == ["new"]


def test_alias_seed_migrates_and_reports(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    eng = _Engine(_Inst("t1"), _Inst("t2"))
    monkeypatch.setattr(server, "ENGINE", eng)
    client = TestClient(server.app)
    r = client.post("/api/aliases", json={"aliases": {"t1": "Pretty", "t2": "a/b"}})
    assert r.json()["renamed"] == {"t1": "Pretty"}
    assert r.json()["aliases"] == {"t2": "a/b"}
    assert set(eng.instances) == {"Pretty", "t2"}


# --------------------------------------------------------------------------- #
# The CLI
# --------------------------------------------------------------------------- #
def test_cli_rename(monkeypatch, capsys):
    from backend import cli, client

    posted = []
    monkeypatch.setattr(client, "discover", lambda host, port: "http://x")
    monkeypatch.setattr(client, "get", lambda base, path: [{"title": "old-session"}])
    monkeypatch.setattr(
        client,
        "post",
        lambda base, path, payload=None: posted.append((path, payload))
        or {"title": "new", "from": "old-session"},
    )
    assert cli.main(["rename", "old-s", "new"]) == 0
    assert posted == [("/api/instances/old-session/rename", {"to": "new"})]
    assert "renamed old-session -> new" in capsys.readouterr().out


def test_held_entry_is_registered_and_safe_without_the_module():
    """core.held lands from another branch: its entry is declared now and is
    a no-op while the module is absent (and moves the key once it exists)."""
    assert "held.json" in rename.registered_files()
    import importlib.util

    if importlib.util.find_spec("backend.web.core.held") is None:
        rename_stores._held("a", "b")  # must not raise


def test_a_queued_launch_follows_the_rename(monkeypatch, tmp_path):
    """launch_queue.json (core.launch_gate): a session waiting for memory
    keeps its place under the new name, and its launch is rebuilt for that
    name (the queued one closed over the old title, so it would have found
    "the session was closed"); a worker waiting to be created keeps the
    renamed session as its parent, in the saved queue too."""
    from backend.web.core import launch_gate as gate

    monkeypatch.setenv("MINDFLOCK_LAUNCH_QUEUE_FILE", str(tmp_path / "q.json"))
    monkeypatch.setattr(gate, "PERSIST", True)
    ran = []
    monkeypatch.setitem(
        gate._FACTORIES, "test-wake", lambda rec: (lambda: ran.append(rec["title"]))
    )
    gate.enqueue("old", lambda: ran.append("stale"), kind="test-wake", args={})
    payload = {"title": "w1", "parent": "old", "prompt": "go"}
    gate.enqueue(
        "w1",
        lambda: None,
        kind="test-create",
        parent="old",
        creates=True,
        args={"payload": payload},
    )

    rename.rename_session(_srv(_Inst("old")), "old", "new")

    assert gate.waiting("old") is None
    assert [(i["title"], i["parent"]) for i in gate.items()] == [
        ("new", ""),
        ("w1", "new"),
    ]
    assert payload["parent"] == "new"  # what the queued create will send
    saved = json.loads((tmp_path / "q.json").read_text())["items"]
    assert [(i["title"], i["parent"]) for i in saved] == [("new", ""), ("w1", "new")]
    assert saved[1]["args"]["payload"]["parent"] == "new"
    assert gate.drain_once() == "new" and ran == ["new"]


# --------------------------------------------------------------------------- #
# Titles that cannot be a path segment (a branch typed as a Name)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "name, safe",
    [
        ("feature/sc-26339/v2-spelunk-1", "feature-sc-26339-v2-spelunk-1"),
        ("a\\b", "a-b"),
        ("dev::x", "dev-x"),
        ("/lead//trail/", "lead-trail"),
        ("fine-name", "fine-name"),
    ],
)
def test_safe_title(name, safe):
    assert rename.safe_title(name) == safe
    assert rename.title_error(rename.safe_title(name)) == ""


def test_unsafe_titles_are_renamed_even_under_a_running_agent():
    """A slashed title 404s on every per-session route (it can't even be
    closed), so it is renamed although its agent runs: tmux keeps the agent
    and the old name still resolves."""
    srv = _srv(
        _Inst("feature/sc-1/x"),
        _Inst("feature-sc-1-x"),
        _Inst("child", parent="feature/sc-1/x"),
        _Inst("ok"),
    )
    srv._live_session_name = lambda name: name
    assert rename.migrate_unsafe_titles(srv) == {"feature/sc-1/x": "feature-sc-1-x-2"}
    assert "feature/sc-1/x" not in srv.ENGINE.instances
    assert srv.ENGINE.instances["child"].Parent == "feature-sc-1-x-2"
    assert rename.resolve("feature/sc-1/x") == "feature-sc-1-x-2"
    assert rename.migrate_unsafe_titles(srv) == {}


def test_an_encoded_slash_title_reaches_the_renamed_session(monkeypatch):
    """The running agent's MCP server still says the old title, encoded as
    one segment (``%2F``): the decoded path lost where the title ends, so the
    middleware reads raw_path."""
    from fastapi.testclient import TestClient

    from backend.web import server

    srv = _srv(_Inst("feature/sc-1/x"))
    eng = srv.ENGINE
    assert rename.migrate_unsafe_titles(srv) == {"feature/sc-1/x": "feature-sc-1-x"}
    monkeypatch.setattr(server, "ENGINE", eng)
    seen = []
    monkeypatch.setattr(
        server,
        "_inst_or_404",
        lambda t: (seen.append(t), (None, server.JSONResponse({}, 404)))[1],
    )
    client = TestClient(server.app)
    client.get("/api/instances/feature%2Fsc-1%2Fx/budget")
    assert seen == ["feature-sc-1-x"]
    # A title that was never renamed is left to 404 as before.
    scope = {"raw_path": b"/api/instances/nope%2Fx/budget"}
    assert rename.rewrite_raw_path(scope, eng.instances) == ""


def test_a_kept_sentence_follows_the_rename(tmp_path, monkeypatch):
    """A person's sentence kept on a session (core.send_outcome) still names
    it after a rename, so Send again types it into the renamed session."""
    from backend.web.core import send_outcome as so

    monkeypatch.setenv("MINDFLOCK_KEPT_SENTENCES_FILE", str(tmp_path / "kept.json"))
    assert so.keep("old-name", "split the export", so.VIA_PERSON, so.WHY_NOT_SENT)
    rename_stores._send_outcome("old-name", "new-name")
    assert [k["text"] for k in so.kept("new-name")] == ["split the export"]
    assert so.kept("old-name") == []
