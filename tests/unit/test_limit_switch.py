"""Switch account at a usage limit and continue (core.limit_switch, T-113).

Every test runs on a temp ``$HOME``, temp account dirs, a temp MindFlock home
and thread-marker dir, a fake server (no tmux, no engine, no real CLI) and an
explicit clock. Nothing signs in or out; no login is read but the fake ones
written here.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import types

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend import session
from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph
from backend.providers import thread_markers as tm
from backend.session import tmux
from backend.web.core import events
from backend.web.core import limit_switch as ls
from backend.web.core import prompt_queue as pq
from backend.web.core import queue_driver as qd
from backend.web.core import turn_pause as tp

NOW = 2_000_000.0
RESET = NOW + 3 * 3600
LINE = "⟳ Continued on Work (Personal hit its limit)"


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class Inst:
    def __init__(self, title, program="claude", profile="personal", wt=""):
        self.Title = title
        self.Program = program
        self.ProfileId = profile
        self.ProfileModel = ""
        self.Status = session.Running
        self.Spawned = False
        self.PeerShare = ""
        self.Path = wt
        self._wt = wt

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self._wt


class Srv:
    """The slice of ``backend.web.server`` the switch uses."""

    def __init__(self):
        self.ENGINE = types.SimpleNamespace(instances={})
        self._EVENT_SNAPSHOT: dict = {}
        self._EVENT_SNAPSHOT_LOCK = threading.Lock()
        self.limited: dict = {}
        self.fresh: dict = {}  # title -> what an uncached probe reads now
        self.launched: dict = {}  # tmux name -> account launched as ("" = own)
        self.calls: list = []
        self.typed: list = []
        self.relaunched: list = []
        self.route_status = 200
        self.relaunch_error = None
        self.no_record = False  # a launch that leaves no record on tmux
        self.screens: dict = {}  # title -> its screen (the model notice check)

    def _session_limited_until(self, title):
        return self.limited.get(title, 0.0)

    def _agent_activity(self, inst, title):
        if title in self.fresh:
            return self.fresh[title]
        return (self._EVENT_SNAPSHOT.get(title) or {}).get("activity")

    async def set_instance_profile(self, title, body):
        self.calls.append((title, dict(body)))
        if self.route_status >= 500:
            # The real route saved the pin and killed the agent, which did
            # not come back: no tmux session, so no launch record.
            self.launched.pop(tmux.to_mindflock_tmux_name(title), None)
        if self.route_status != 200:
            return JSONResponse({"error": "nope"}, status_code=self.route_status)
        inst = self.ENGINE.instances[title]
        inst.ProfileId = body["profile_id"]
        self.launched[tmux.to_mindflock_tmux_name(title)] = (
            "" if body["profile_id"] == "default" else body["profile_id"]
        )
        return JSONResponse({"ok": True, "profile_id": body["profile_id"]})

    def _send_to_agent(self, name, text, submit=True):
        self.typed.append((name, text))
        return True

    def _kill_agent_session(self, title):
        self.relaunched.append(title)
        self.launched.pop(tmux.to_mindflock_tmux_name(title), None)

    def _ensure_agent_session(self, inst, title):
        name = tmux.to_mindflock_tmux_name(title)
        if self.relaunch_error:
            self.launched.pop(name, None)  # no tmux session, no launch record
            return name, self.relaunch_error
        if not self.no_record:
            self.launched[name] = ap.effective_profile_id(inst.ProfileId)
        return name, None

    # what the prompt-queue drain's own sweeps read
    def _budget_overrides(self):
        return {}

    def _forget_budget(self, title):
        pass

    # helpers for the tests
    def add(self, title, driven=True, pool_pin=True, **kw):
        """A session; ``driven``: MindFlock has a prompt queued for it;
        ``pool_pin``: its account is the pool's pick at the start (False: a
        person picked it, or nobody knows who)."""
        inst = Inst(title, **kw)
        self.ENGINE.instances[title] = inst
        name = tmux.to_mindflock_tmux_name(title)
        self.launched[name] = ap.effective_profile_id(inst.ProfileId)
        tm.record(name, "1111aaaa-%s" % title)
        if pool_pin and inst.ProfileId:
            ls.note_pool_pin(title, inst.ProfileId)
        if driven:
            pq.enqueue(title, "next step")
        return inst

    def at_limit(self, *titles, until=RESET):
        for t in titles:
            self._EVENT_SNAPSHOT[t] = {"activity": "limit"}
            self.limited[t] = until
            qd._LIMIT_STATE[t] = until
            qd._LIMIT_RESET[t] = until

    def act(self, title, activity):
        self._EVENT_SNAPSHOT[title] = {"activity": activity}
        if activity != "limit":
            self.limited.pop(title, None)


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "MINDFLOCK_AUTH_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "mf"))
    (tmp_path / "mf").mkdir()
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "markers"))
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "queues.json"))
    monkeypatch.setenv("MINDFLOCK_TURN_PAUSE_FILE", str(tmp_path / "turn_pause.json"))
    # The lease file (sleep.hold_lease) sits next to this one.
    monkeypatch.setenv("MINDFLOCK_SLEEP_FILE", str(tmp_path / "mf" / "sleeping.json"))
    from backend.web.core import placement_offload as off

    monkeypatch.setitem(off._STATE, "last_move", 0.0)  # step 3 moved nothing
    tp._reset_for_tests()
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: False)
    monkeypatch.setattr(ph, "LIMIT_SWAP_WIRED", True)
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "on")
    # What a pool that really shares answers: both accounts read one folder.
    monkeypatch.setattr(
        ph,
        "carry_transcript",
        lambda *a: {"ok": True, "how": "shared", "path": "", "reason": ""},
    )
    readings: dict = {}
    monkeypatch.setattr(ph, "_reading", lambda prov, pid: readings.get(pid))
    s = Srv()
    s.readings = readings
    monkeypatch.setattr(ph, "_launch_profile", lambda name: s.launched.get(name))
    monkeypatch.setattr(ls, "_screen", lambda title: s.screens.get(title, ""))
    # The queue driver's screen and keyboard checks: a quiet, ready agent.
    s.human = set()
    monkeypatch.setattr(qd, "_human_at_keys", lambda t, probe_tmux=True: t in s.human)
    monkeypatch.setattr(qd, "_resume_on_usage_reset", lambda: True)
    monkeypatch.setattr(qd, "_ready_for_prompt", lambda *a: True)
    monkeypatch.setattr(qd, "_pane_holds_agent", lambda *a: True)
    monkeypatch.setattr(qd, "_dialog_on_screen", lambda *a: False)
    monkeypatch.setattr(qd, "_idle_settled", lambda *a, **k: True)
    monkeypatch.setattr(qd, "_QUEUE_BOOT_GRACE", 0.0)
    s.waits = []
    monkeypatch.setattr(qd, "_announce_waiting", lambda t, w: s.waits.append((t, w)))
    monkeypatch.setattr(ls, "_summary", lambda inst: "SUMMARY OF %s" % inst.Title)
    s.events = []
    unsub = events.BUS.subscribe(
        lambda env: s.events.append(env) if env["event"] == ls.EVENT else None
    )
    ls._reset_for_tests()
    qd._LIMIT_STATE.clear()
    qd._LIMIT_RESET.clear()
    qd._QUEUE_STATE.clear()
    S.invalidate()
    s.tmp = tmp_path
    yield s
    unsub()
    tp._reset_for_tests()
    ls._reset_for_tests()
    qd._LIMIT_STATE.clear()
    qd._LIMIT_RESET.clear()
    qd._QUEUE_STATE.clear()
    S.invalidate()


def _accounts(tmp_path, *names, provider="claude"):
    S.set_auth_profiles(
        [
            dict(
                id=n,
                label=n.capitalize(),
                kind="account",
                provider=provider,
                config_dir=str(tmp_path / "acct" / n),
            )
            for n in names
        ]
    )
    cred = ph.spec_for(provider).credential_file
    for n in names:
        d = tmp_path / "acct" / n
        d.mkdir(parents=True, exist_ok=True)
        (d / cred).write_text(
            json.dumps({"claudeAiOauth": {"refreshToken": "rt-" + n}, "tokens": n})
        )


def _restart():
    """A server restart: every in-memory piece is gone, the journal stays."""
    ls._reset_for_tests()
    qd._LIMIT_STATE.clear()
    qd._LIMIT_RESET.clear()
    qd._QUEUE_STATE.clear()


def _typed_to(srv, title):
    name = tmux.to_mindflock_tmux_name(title)
    return [t for n, t in srv.typed if n == name]


# --------------------------------------------------------------------------- #
# switch and continue
# --------------------------------------------------------------------------- #
def test_personal_limit_moves_its_driven_sessions_to_work_once(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.add("flaky-ci")
    srv.at_limit("api-auth", "flaky-ci")

    assert sorted(ls.tick(srv, NOW)) == ["api-auth", "flaky-ci"]

    # Through the account chip's own path, keeping the conversation.
    assert sorted(srv.calls) == [
        ("api-auth", {"profile_id": "work", "keep_thread": True}),
        ("flaky-ci", {"profile_id": "work", "keep_thread": True}),
    ]
    assert [e["data"]["line"] for e in srv.events] == [LINE, LINE]
    assert {e["data"]["to_label"] for e in srv.events} == {"Work"}
    assert len({e["data"]["batch"] for e in srv.events}) == 1  # one bell entry
    assert all(e["old"] == "personal" and e["new"] == "work" for e in srv.events)
    # The spent account cools until its reset; the old hold is dropped.
    assert ph.cooling_until("claude", "personal", NOW) == RESET
    assert "api-auth" not in qd._LIMIT_STATE
    assert ls.in_flight("api-auth")

    # The agents come back up at their prompt: the continue line, once each.
    srv.act("api-auth", "idle")
    srv.act("flaky-ci", "idle")
    ls.tick(srv, NOW + 30)
    for t in ("api-auth", "flaky-ci"):
        [line] = _typed_to(srv, t)
        assert LINE in line and "do not repeat it" in line
        assert line.startswith("[MindFlock note")
        assert not ls.in_flight(t)

    # The stale limit reading comes back before any turn on Work: not a new
    # limit, nothing switches again.
    srv.at_limit("api-auth", "flaky-ci")
    for k in range(5):
        ls.tick(srv, NOW + 60 + k * 30)
    assert len(srv.calls) == 2 and len(srv.events) == 2
    assert len(srv.typed) == 2


def test_a_new_limit_after_a_turn_on_the_new_account_switches_again(srv):
    _accounts(srv.tmp, "personal", "work", "spare")
    ap.set_pool("claude", {"reserve_id": ""})
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    srv.act("api-auth", "working")  # a turn on Work
    ls.tick(srv, NOW + 60)
    srv.at_limit("api-auth")  # and Work's own limit
    ls.tick(srv, NOW + 120)
    assert [c[1]["profile_id"] for c in srv.calls] == ["work", "spare"]


def test_pacing_starts_at_most_two_switches_per_ten_seconds(srv):
    _accounts(srv.tmp, "personal", "work")
    for t in ("a", "b", "c"):
        srv.add(t)
    srv.at_limit("a", "b", "c")
    assert len(ls.tick(srv, NOW)) == 2
    assert len(ls.tick(srv, NOW + 5)) == 0
    assert len(ls.tick(srv, NOW + 11)) == 1
    assert len(srv.calls) == 3


# --------------------------------------------------------------------------- #
# the gate: when it does NOTHING
# --------------------------------------------------------------------------- #
def _nothing_happened(srv):
    assert srv.calls == [] and srv.events == [] and srv.typed == []
    assert srv.relaunched == []


def test_a_single_account_changes_nothing_at_all(srv):
    _accounts(srv.tmp, "personal")
    srv.add("api-auth", pool_pin=False)  # a pool of one never picks
    srv.at_limit("api-auth")
    for k in range(3):
        assert ls.tick(srv, NOW + k * 30) == []
    _nothing_happened(srv)
    assert srv.waits == []  # not even a sentence: exactly as before
    assert ph.cooling_until("claude", "personal", NOW) is None
    assert not (srv.tmp / "mf" / "limit_switch.json").exists()
    assert qd._LIMIT_STATE["api-auth"] == RESET  # the limit hold is untouched


def test_an_updaters_pool_waits_and_only_says_when_it_resets(srv):
    # Two accounts from before this version, nothing stored: the pool's
    # on_limit is "wait" by default (SPEC §14.3), so no switch, no card.
    _accounts(srv.tmp, "personal", "work")
    doc = S.load_settings().to_dict()
    doc["auth_profiles"].pop("pools", None)  # as an older version left it
    S.settings_path().write_text(json.dumps(doc))
    S.invalidate()
    assert ap.pool("claude")["on_limit"] == "wait"
    srv.add("api-auth")
    srv.at_limit("api-auth")
    for k in range(3):
        assert ls.tick(srv, NOW + k * 30) == []
    _nothing_happened(srv)
    assert ls.cards(NOW) == []
    line = ls.waiting_line("api-auth")
    assert line == ls.wait_sentence("Personal", RESET, NOW)
    assert srv.waits == [("api-auth", line)]  # announced once


def test_no_account_at_all_changes_nothing(srv):
    srv.add("api-auth", profile="")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert srv.waits == []
    assert ls.cards(NOW) == []


def test_the_switch_off_changes_nothing(srv, monkeypatch):
    monkeypatch.setattr(ph, "LIMIT_SWAP_WIRED", False)
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)


def test_a_session_the_person_is_typing_in_is_not_switched(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.human.add("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    srv.human.clear()  # they stopped typing: now it goes
    assert ls.tick(srv, NOW + 30) == ["api-auth"]


def test_never_under_a_turn_in_progress(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.fresh["api-auth"] = "working"  # the state tick lags; the probe doesn't
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)


def test_a_session_a_person_drives_by_hand_waits_and_is_asked(srv, monkeypatch):
    """Review finding 8: the usage-reset nudge is on for every session, so it
    no longer counts as MindFlock driving it. A "switch" pool's session with
    nothing of MindFlock's to run is never relaunched under the person (an
    unsent draft would be lost): it waits with the reset sentence and the
    Ask-me card offers the switch."""
    monkeypatch.setattr(qd, "_resume_on_usage_reset", lambda: True)
    _accounts(srv.tmp, "personal", "work")
    assert ap.pool("claude")["on_limit"] == "switch"
    srv.add("api-auth", driven=False)
    srv.at_limit("api-auth")
    for k in range(3):  # long past the typing hold
        assert ls.tick(srv, NOW + k * 60) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth") == ls.wait_sentence("Personal", RESET, NOW)
    [card] = ls.cards(NOW)
    assert card["headline"] == "Personal hit its limit. Continue api-auth on Work?"
    # Yes: the person chose it, so it switches.
    ls.answer(card["_acts"]["yes"][0]["path"].split("/")[3], "yes")
    assert ls.tick(srv, NOW + 200) == ["api-auth"]


@pytest.mark.parametrize("what", ["queue", "route", "autopilot", "held turn"])
def test_mindflock_drives_it_with_something_of_its_own_to_run(srv, monkeypatch, what):
    from backend.web.core import autopilot, flights

    srv.add("api-auth", driven=False)
    assert not ls._driven("api-auth")
    if what == "queue":
        pq.enqueue("api-auth", "next step")
    elif what == "route":
        monkeypatch.setattr(
            flights, "for_session", lambda t: {"state": "running", "session": t}
        )
    elif what == "autopilot":
        monkeypatch.setattr(autopilot, "get", lambda t: {"state": "running"})
    else:
        monkeypatch.setattr(tp, "waiting", lambda t, now=None: {"what": ["mail"]})
    assert ls._driven("api-auth")


def test_a_held_queue_or_a_paused_route_is_not_driving(srv, monkeypatch):
    from backend.web.core import flights

    srv.add("api-auth", driven=False)
    pq.enqueue("api-auth", "next step")
    pq.set_flags("api-auth", held=True)
    monkeypatch.setattr(flights, "for_session", lambda t: {"state": "paused"})
    assert not ls._driven("api-auth")


def test_a_session_on_an_account_outside_the_pool_is_not_switched(srv):
    _accounts(srv.tmp, "personal", "work")
    S.set_auth_profiles(
        [
            dict(
                id=n,
                label=n.capitalize(),
                kind="account",
                provider="claude",
                config_dir=str(srv.tmp / "acct" / n),
            )
            for n in ("personal", "work")
        ]
        + [dict(id="key", label="Key", kind="api_key", provider="claude", key="sk-x")]
    )
    srv.add("api-auth", profile="key")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)


def test_not_on_the_limit_hold_is_not_switched(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv._EVENT_SNAPSHOT["api-auth"] = {"activity": "limit"}  # no hold set
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)


def test_paused_or_shared_folder_sessions_are_not_switched(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("paused").Status = session.Paused
    srv.add("shared").PeerShare = "link-1"
    srv.at_limit("paused", "shared")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)


# --------------------------------------------------------------------------- #
# wait, and nowhere to go
# --------------------------------------------------------------------------- #
def test_wait_waits_and_says_when_it_resets(srv):
    _accounts(srv.tmp, "personal", "work")
    ap.set_pool("claude", {"on_limit": "wait"})
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    line = ls.waiting_line("api-auth")
    assert line == ls.wait_sentence("Personal", RESET, NOW)
    assert line.startswith("Waits for Personal's limit to reset at ")
    assert qd.gate_full_reason("api-auth") == line  # the row's queue.waiting
    assert srv.waits == [("api-auth", line)]  # announced once
    ls.tick(srv, NOW + 30)
    assert len(srv.waits) == 1


def test_every_account_out_waits_with_the_choosers_sentence(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.readings["work"] = {"percent_used": 100, "fetched_at": NOW - 60}
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth").startswith(
        "Every Claude account is at its limit: Personal and Work."
    )
    assert "It carries on by itself at" in ls.waiting_line("api-auth")
    assert ph.cooling_until("claude", "personal", NOW) == RESET


def test_a_signed_out_account_is_never_signed_in(srv):
    _accounts(srv.tmp, "personal", "work")
    (srv.tmp / "acct" / "work" / ".credentials.json").unlink()
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    line = ls.waiting_line("api-auth")
    assert line.startswith("Work needs signing in again. It carries on by itself at")
    assert not (srv.tmp / "acct" / "work" / ".credentials.json").exists()


def test_codex_switches_from_a_summary_never_the_newest_rollout(srv, monkeypatch):
    """Spike T-008 B0b: Codex never resumes its rollout under another
    account (the earlier turns' encrypted reasoning is bound to the
    organization). It starts a NEW conversation on the next account from a
    summary, and the pane line says so and why."""
    from backend.web.core import session_handoff as SH

    _accounts(srv.tmp, "personal", "work", provider="codex")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: pytest.fail("never the raw rollout")
    )
    srv.add("cx", program="codex")
    srv.at_limit("cx")
    assert ls.tick(srv, NOW) == ["cx"]
    assert srv.calls == [("cx", {"profile_id": "work", "fresh_thread": True})]
    ev = srv.events[0]["data"]
    assert ev["how"] == "summary" and ev["reason"] == ph.CODEX.switch_note
    assert ph.CODEX.switch_note.startswith(SH.FROM_SUMMARY)
    srv.act("cx", "idle")
    ls.tick(srv, NOW + 30)
    [text] = _typed_to(srv, "cx")
    assert LINE in text and "SUMMARY OF cx" in text
    assert "Continued from a summary: Codex can't take a conversation" in text
    # A failed first turn is not "refused": there is no resume to fall from.
    assert ls.last_switch("cx")["how"] == "summary"


def test_codex_without_a_summary_waits_and_says_why(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work", provider="codex")
    monkeypatch.setattr(ls, "_summary", lambda inst: "")
    srv.add("cx", program="codex")
    srv.at_limit("cx")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.waiting_line("cx") == (
        "Couldn't carry this conversation to Work, so this session waits on "
        "Personal."
    )


def test_codex_in_a_prepared_workspace_waits(srv):
    """Its launcher resumes the folder's newest conversation by itself."""
    _accounts(srv.tmp, "personal", "work", provider="codex")
    inst = srv.add("cx", program="codex")
    inst.Provisioned = True
    srv.at_limit("cx")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert "prepared workspace can't start fresh" in ls.waiting_line("cx")


def test_the_relaunch_after_a_fresh_switch_never_resumes_the_newest(srv):
    """``fresh_thread`` marks the window: the Codex relaunch (a resume, the
    agent was killed) starts a new conversation instead of ``resume --last``
    — the folder's newest rollout, with history shared the other account's
    own — until the new conversation is recorded."""
    from backend.providers import codex as X
    from backend.providers.base import LaunchContext
    from backend.providers.config import BUILTIN_CONFIGS

    cfg = next(c for c in BUILTIN_CONFIGS if c.name == "codex")
    name = tmux.to_mindflock_tmux_name("cx")

    def relaunch():
        return X.CodexProvider(cfg).build_launch_command(
            LaunchContext(program="codex", resume=True, session_name=name)
        )

    base = "codex -c check_for_update_on_startup=false"
    assert relaunch() == base + " resume --last || " + relaunch().split(" || ", 1)[1]
    tm.record(name, "1111aaaa-cx", "personal")
    assert relaunch().startswith(base + " resume 1111aaaa-cx || ")
    assert tm.switch_profile(name, "personal", "work", fresh=True) == ""
    assert tm.starts_fresh(name)
    assert relaunch() == base  # a new conversation, no resume at all
    tm.record(name, "2222bbbb-cx", "work")  # the new one is its own now
    assert not tm.starts_fresh(name)
    assert relaunch().startswith(base + " resume 2222bbbb-cx || ")
    tm.switch_profile(name, "work", "work", fresh=True)
    tm.clear(name)  # a fresh start clears it too
    assert not tm.starts_fresh(name)
    assert " resume --last || " in relaunch()


# --------------------------------------------------------------------------- #
# the conversation: shared, carried, or a summary
# --------------------------------------------------------------------------- #
def test_sharing_off_carries_the_one_transcript_first(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    seen = []

    def carry(agent, frm, to, tid, wt):
        seen.append((agent, frm, to, tid, wt))
        return {"ok": True, "how": "copied", "path": "x", "reason": ""}

    monkeypatch.setattr(ph, "carry_transcript", carry)
    srv.add("api-auth", wt="/w/api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    assert seen == [("claude", "personal", "work", "1111aaaa-api-auth", "/w/api-auth")]
    assert srv.calls == [("api-auth", {"profile_id": "work", "keep_thread": True})]
    assert srv.events[0]["data"]["how"] == "resume"


def test_sharing_pending_carries_too(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "pending")
    seen = []
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: seen.append(a) or {"ok": True}
    )
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    assert len(seen) == 1


def test_sharing_on_still_makes_the_transcript_readable_on_the_next_account(
    srv, monkeypatch
):
    """The pool reads "on", but Work's own history still waits for a session
    to let go (not linked yet): the one transcript is carried, so the resume
    finds it. Where both read one folder carry_transcript says "shared"."""
    _accounts(srv.tmp, "personal", "work")
    seen = []
    monkeypatch.setattr(
        ph,
        "carry_transcript",
        lambda *a: seen.append(a) or {"ok": True, "how": "copied"},
    )
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == ["api-auth"]
    assert len(seen) == 1
    assert srv.calls == [("api-auth", {"profile_id": "work", "keep_thread": True})]


@pytest.mark.parametrize("sharing", ["on", "pending", "off"])
def test_a_failed_carry_never_resumes_whatever_the_sharing_state(
    srv, monkeypatch, sharing
):
    # carry_transcript answers ok where both accounts read one folder, so a
    # failure with sharing on means the next account cannot read the
    # transcript (folders differ, or it was not found): a resume there would
    # open a conversation that is not there.
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: sharing)
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: {"ok": False, "reason": "no transcript"}
    )
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == ["api-auth"]
    assert srv.calls == [("api-auth", {"profile_id": "work", "fresh_thread": True})]
    assert srv.events[0]["data"]["how"] == "summary"


def test_sharing_on_and_a_failed_carry_with_no_summary_waits(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "on")
    monkeypatch.setattr(ph, "carry_transcript", lambda *a: {"ok": False})
    monkeypatch.setattr(ls, "_summary", lambda inst: "")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth") == (
        "Couldn't carry this conversation to Work, so this session waits on Personal."
    )


def test_a_transcript_that_cannot_be_carried_continues_from_a_summary(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    monkeypatch.setattr(
        ph,
        "carry_transcript",
        lambda *a: {"ok": False, "how": "", "path": "", "reason": "disk full"},
    )
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    # Never the half-there conversation: a fresh one on Work.
    assert srv.calls == [("api-auth", {"profile_id": "work", "fresh_thread": True})]
    ev = srv.events[0]["data"]
    assert ev["how"] == "summary"
    assert ev["reason"] == (
        "Couldn't make the conversation readable on Work; it starts fresh with a "
        "summary."
    )
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    [text] = _typed_to(srv, "api-auth")
    assert LINE in text and "SUMMARY OF api-auth" in text
    assert "Couldn't make the conversation readable on Work" in text
    # The summary is not kept once it went in.
    assert "summary" not in ls.last_switch("api-auth")


def test_no_summary_either_means_it_waits(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    monkeypatch.setattr(ph, "carry_transcript", lambda *a: {"ok": False})
    monkeypatch.setattr(ls, "_summary", lambda inst: "")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth") == (
        "Couldn't carry this conversation to Work, so this session waits on Personal."
    )


def test_a_refused_continue_falls_back_to_the_summary_once(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    # Work's first turn fails: the vendor refused the other account's
    # conversation (a StopFailure that is neither a limit nor a login).
    failure = {"kind": "error", "error": "permission_error", "cause": "refused"}

    class Prov:
        name = "claude"

        def turn_failure(self, name, since=None):
            return failure

    from backend import providers

    real = providers.resolve
    monkeypatch.setattr(
        providers, "resolve", lambda p: Prov() if p == "claude-x" else real(p)
    )
    srv.ENGINE.instances["api-auth"].Program = "claude-x"
    ls.tick(srv, NOW + 60)
    assert srv.calls[-1] == ("api-auth", {"profile_id": "work", "fresh_thread": True})
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 90)
    texts = _typed_to(srv, "api-auth")
    assert len(texts) == 2 and "SUMMARY OF api-auth" in texts[1]
    assert ls.SUMMARY_REASON in texts[1]
    for k in range(3):  # once: the summary's own failure does not loop
        ls.tick(srv, NOW + 120 + k * 30)
    assert len(srv.calls) == 2


def _fail_with(monkeypatch, srv, title, failures):
    """The provider reports the turn failures in ``failures`` (popped one
    per new turn: a failure belongs to the turn typed before it)."""
    from backend import providers

    class Prov:
        name = "claude"

        def turn_failure(self, name, since=None):
            typed = len(_typed_to(srv, title))
            if typed > len(failures):
                return None
            return failures[typed - 1]

    real = providers.resolve
    monkeypatch.setattr(
        providers, "resolve", lambda p: Prov() if p == "claude-x" else real(p)
    )
    srv.ENGINE.instances[title].Program = "claude-x"


def _switched_and_typed(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    assert len(_typed_to(srv, "api-auth")) == 1


def test_an_overloaded_first_turn_keeps_the_conversation(srv, monkeypatch):
    """Review finding 5: a passing fault is not a refusal. The continue line
    goes in once more; the conversation is never discarded for it."""
    _switched_and_typed(srv)
    overloaded = {"kind": "error", "error": "unknown", "cause": "transient"}
    _fail_with(monkeypatch, srv, "api-auth", [overloaded, overloaded])
    ls.tick(srv, NOW + 60)  # the failure: typed again after RETRY_S
    assert ls.in_flight("api-auth") and len(_typed_to(srv, "api-auth")) == 1
    ls.tick(srv, NOW + 60 + ls.RETRY_S)
    texts = _typed_to(srv, "api-auth")
    assert len(texts) == 2 and texts[1] == texts[0]  # the same continue line
    for k in range(4):  # it fails again: still no summary, no relaunch
        ls.tick(srv, NOW + 120 + ls.RETRY_S + k * 30)
    assert len(srv.calls) == 1 and len(_typed_to(srv, "api-auth")) == 2
    assert ls.last_switch("api-auth")["how"] == "resume"


def test_an_unnamed_failure_twice_falls_back_after_one_retry(srv, monkeypatch):
    _switched_and_typed(srv)
    unknown = {"kind": "error", "error": "unknown", "cause": ""}
    _fail_with(monkeypatch, srv, "api-auth", [unknown, unknown])
    ls.tick(srv, NOW + 60)
    ls.tick(srv, NOW + 60 + ls.RETRY_S)
    assert len(_typed_to(srv, "api-auth")) == 2 and len(srv.calls) == 1
    ls.tick(srv, NOW + 120 + ls.RETRY_S)  # the retry failed too
    assert srv.calls[-1] == ("api-auth", {"profile_id": "work", "fresh_thread": True})


def test_a_refusal_after_the_retry_still_falls_back(srv, monkeypatch):
    _switched_and_typed(srv)
    _fail_with(
        monkeypatch,
        srv,
        "api-auth",
        [
            {"kind": "error", "error": "unknown", "cause": "transient"},
            {"kind": "error", "error": "unknown", "cause": "refused"},
        ],
    )
    ls.tick(srv, NOW + 60)
    ls.tick(srv, NOW + 60 + ls.RETRY_S)
    ls.tick(srv, NOW + 120 + ls.RETRY_S)
    assert srv.calls[-1][1].get("fresh_thread") is True


def test_a_relaunch_that_keeps_failing_is_given_up_and_waits(srv):
    """Review finding 7: a switch stuck at ``decided`` stops after
    RELAUNCH_TRIES tries: the drain, limit watch and mail lane get the
    session back, it says why it waits, and the same limit never starts it
    again."""
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.route_status = 500  # the pin is saved, the agent never comes back
    ls.tick(srv, NOW)
    inst.ProfileId = "work"
    srv.relaunch_error = "tmux is gone"
    t = NOW
    for k in range(1, ls.RELAUNCH_TRIES):
        assert ls.in_flight("api-auth")
        t = NOW + k * ls.RETRY_S
        ls.tick(srv, t)
    rec = ls.last_switch("api-auth")
    assert rec["tries"] == ls.RELAUNCH_TRIES and rec["gave_up"] is True
    assert not ls.in_flight("api-auth")
    assert ls.waiting_line("api-auth") == "Couldn't restart it on Work. " + (
        ls.wait_sentence("Personal", RESET, t)
    )
    assert qd._LIMIT_STATE["api-auth"] == RESET  # an ordinary limited session
    tries = len(srv.relaunched) + len(srv.calls)
    for k in range(5):
        ls.tick(srv, t + (k + 1) * ls.RETRY_S)
    assert len(srv.relaunched) + len(srv.calls) == tries  # never again


# --------------------------------------------------------------------------- #
# a restart in the middle neither loses nor repeats it
# --------------------------------------------------------------------------- #
def test_a_restart_after_deciding_finishes_the_switch_once(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    real = ls._relaunch
    monkeypatch.setattr(ls, "_relaunch", lambda *a: None)  # the server dies here
    ls.tick(srv, NOW)
    assert srv.calls == []
    assert (
        json.loads((srv.tmp / "mf" / "limit_switch.json").read_text())["switches"][
            "api-auth"
        ]["stage"]
        == "decided"
    )

    _restart()
    monkeypatch.setattr(ls, "_relaunch", real)
    srv.at_limit("api-auth")  # the hold is read again after the restart
    ls.tick(srv, NOW + ls.RETRY_S)
    assert srv.calls == [("api-auth", {"profile_id": "work", "keep_thread": True})]
    assert len(srv.events) == 1
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + ls.RETRY_S + 30)
    ls.tick(srv, NOW + ls.RETRY_S + 60)
    assert len(_typed_to(srv, "api-auth")) == 1 and len(srv.calls) == 1


def test_a_restart_after_the_relaunch_types_the_line_once_and_never_switches_again(
    srv,
):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    _restart()
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    ls.tick(srv, NOW + 60)
    assert len(srv.calls) == 1 and len(srv.events) == 1
    assert len(_typed_to(srv, "api-auth")) == 1
    # A stale limit right after the restart: still the same limit.
    _restart()
    srv.at_limit("api-auth")
    ls.tick(srv, NOW + 90)
    assert len(srv.calls) == 1


def test_a_restart_after_the_pin_was_saved_relaunches_without_saving_again(srv):
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.route_status = 500  # pin saved, the agent did not come back
    ls.tick(srv, NOW)
    inst.ProfileId = "work"  # what the real route had saved before failing
    _restart()
    srv.route_status = 200
    ls.tick(srv, NOW + ls.RETRY_S)
    assert srv.relaunched == ["api-auth"]  # a plain relaunch on the saved pin
    assert len(srv.calls) == 1  # the route is not asked again
    assert len(srv.events) == 1
    assert srv.launched[tmux.to_mindflock_tmux_name("api-auth")] == "work"


def test_a_busy_reading_while_it_loads_does_not_lose_the_line(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "working")  # resuming a long conversation
    ls.tick(srv, NOW + 10)
    assert _typed_to(srv, "api-auth") == [] and ls.in_flight("api-auth")
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 40)
    assert len(_typed_to(srv, "api-auth")) == 1


@pytest.fixture()
def drain(srv, monkeypatch):
    """The real prompt-queue drain over the fake server, on a fake clock that
    turn_pause and the switch both read; ``drain(t)`` runs one pass at
    ``NOW + t``. Everything else the drain does is switched off."""
    clock = {"t": NOW}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    monkeypatch.setattr(qd, "_server", lambda: srv)
    monkeypatch.setattr(qd._prompt_queue, "all_titles", lambda: [])
    monkeypatch.setattr(qd, "_ports_sweep_due", lambda k, m: False)
    monkeypatch.setattr(qd, "_watch_limited_sessions", lambda: None)
    monkeypatch.setattr(qd, "_drain_mailboxes", lambda: None)

    def run(t):
        clock["t"] = NOW + t
        qd._drain_prompt_queues()

    run.clock = clock
    return run


def _pause(clock):
    """New turns pause now (memory critical past PAUSE_AFTER)."""
    tp._force_level("critical")
    tp.observe(clock["t"] - tp.PAUSE_AFTER - 1)
    assert tp.observe(clock["t"])


def _release():
    tp._force_level("low")
    assert not tp.observe()


def test_a_pause_longer_than_the_give_up_keeps_the_switch_and_its_summary(
    srv, drain, monkeypatch
):
    """Review finding 1, through the drain production runs: a switch under
    way keeps its record through a pause longer than TYPE_GIVE_UP_S and types
    its line, summary and all, after the release; a NEW limit during the
    pause does not start a switch until the release."""
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    monkeypatch.setattr(ph, "carry_transcript", lambda *a: {"ok": False})
    srv.add("api-auth")
    srv.add("flaky-ci")
    srv.at_limit("api-auth")
    drain(0)
    assert ls.last_switch("api-auth")["stage"] == "relaunched"
    srv.act("api-auth", "idle")
    _pause(drain.clock)
    srv.at_limit("flaky-ci")  # hits its limit during the pause
    for t in (10, 300, 700, 1300, 2 * ls.TYPE_GIVE_UP_S + 100):
        drain(t)
        assert _typed_to(srv, "api-auth") == [] and ls.in_flight("api-auth")
        assert ls.last_switch("flaky-ci") is None  # no new switch while paused
    assert tp.waiting("api-auth")["what"] == [ls.PAUSE_WHAT]
    _release()
    drain(2 * ls.TYPE_GIVE_UP_S + 110)
    [text] = _typed_to(srv, "api-auth")
    assert LINE in text and "SUMMARY OF api-auth" in text
    assert not ls.in_flight("api-auth")
    assert ls.last_switch("flaky-ci")["stage"] == "relaunched"  # now it goes


def test_a_dialog_that_stays_up_parks_the_line_first_in_the_queue(srv, monkeypatch):
    """Never drop a summary on give-up: the line can't be typed (a CLI
    dialog stays up), so it goes first in the session's queue, ahead of the
    queued prompt, and the queue drain types it when the agent is ready."""
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "off")
    monkeypatch.setattr(ph, "carry_transcript", lambda *a: {"ok": False})
    monkeypatch.setattr(qd, "_dialog_on_screen", lambda *a: True)
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    assert ls.in_flight("api-auth")
    ls.tick(srv, NOW + ls.TYPE_GIVE_UP_S + 1)
    assert not ls.in_flight("api-auth") and _typed_to(srv, "api-auth") == []
    first, second = [it["text"] for it in pq.list_queue("api-auth")]
    assert LINE in first and "SUMMARY OF api-auth" in first
    assert second == "next step"
    rec = ls.last_switch("api-auth")
    assert rec["parked"] is True and "summary" not in rec
    assert ls._driven("api-auth")  # the parked line is MindFlock's to run


def test_time_not_paused_still_counts_toward_the_give_up(srv, monkeypatch):
    from backend.web.core import turn_pause as tp

    paused = {"on": False}
    monkeypatch.setattr(tp, "hold", lambda t, what, now=None: paused["on"])
    monkeypatch.setattr(tp, "forget", lambda t, what="": None)
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "working")  # never shows its prompt
    ls.tick(srv, NOW + 100)
    paused["on"] = True
    ls.tick(srv, NOW + 200)
    ls.tick(srv, NOW + 900)
    paused["on"] = False
    # Paused from 200 until the release was seen at 1000: 800 s; 200 counted.
    ls.tick(srv, NOW + 1000)
    assert ls.in_flight("api-auth")
    assert ls.last_switch("api-auth")["paused_s"] == pytest.approx(800.0)
    ls.tick(srv, NOW + 1450)  # 1450 - 800 = 650 s >= 600: given up
    assert not ls.in_flight("api-auth") and _typed_to(srv, "api-auth") == []
    assert LINE in pq.list_queue("api-auth")[0]["text"]  # parked, not lost


def test_a_person_who_typed_after_the_relaunch_drives_it(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv._HUMAN_INPUT_AT = {"api-auth": NOW + 5}
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 40)
    assert _typed_to(srv, "api-auth") == [] and not ls.in_flight("api-auth")


def test_a_refused_switch_changes_nothing_and_says_so(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.route_status = 409  # moving between devices, say
    ls.tick(srv, NOW)
    assert srv.events == [] and ls.last_switch("api-auth") is None
    assert ls.waiting_line("api-auth").startswith("Couldn't switch it to Work")


# --------------------------------------------------------------------------- #
# Ask me: one card per batch
# --------------------------------------------------------------------------- #
def _ask(srv):
    _accounts(srv.tmp, "personal", "work")
    ap.set_pool("claude", {"on_limit": "ask"})
    srv.add("api-auth")
    srv.add("flaky-ci")
    srv.at_limit("api-auth", "flaky-ci")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    [card] = ls.cards(NOW)
    return card


def test_ask_gives_one_card_for_the_batch(srv):
    card = _ask(srv)
    assert card["kind"] == ls.CARD_KIND and card["band"] == "yours"
    assert card["headline"] == (
        "Personal hit its limit. Continue api-auth and flaky-ci on Work?"
    )
    assert card["yes"]["label"] == "Continue on Work"
    assert card["no"]["label"] == "Wait for Personal"
    assert card["yes"]["effect"] == (
        "api-auth and flaky-ci restart on Work and carry on with the same "
        "conversation"
    )
    assert "when Personal resets at" in card["no"]["effect"]
    # It joins the needs-you list.
    from backend.web.core import decisions

    assert card["id"] in {
        c["id"] for c in decisions.build([], [], now=NOW, cards_in=ls.cards(NOW))
    }
    # Asking again does not add a second card.
    ls.tick(srv, NOW + 30)
    assert len(ls.cards(NOW + 30)) == 1


def test_ask_yes_switches_the_batch(srv):
    card = _ask(srv)
    call = card["_acts"]["yes"][0]
    bid = call["path"].split("/")[3]
    assert ls.answer(bid, "yes", call["json"]["titles"]) == {
        "ok": True,
        "titles": ["api-auth", "flaky-ci"],
    }
    assert ls.cards(NOW) == []
    assert sorted(ls.tick(srv, NOW + 5)) == ["api-auth", "flaky-ci"]
    assert {c[1]["profile_id"] for c in srv.calls} == {"work"}
    assert len(srv.events) == 2 and srv.events[0]["data"]["batch"] == bid


def test_ask_no_waits_for_the_reset_and_does_not_ask_again(srv):
    card = _ask(srv)
    bid = card["_acts"]["no"][0]["path"].split("/")[3]
    ls.answer(bid, "no")
    for k in range(3):
        ls.tick(srv, NOW + 30 * (k + 1))
    _nothing_happened(srv)
    assert ls.cards(NOW + 90) == []
    assert ls.waiting_line("api-auth").startswith("Waits for Personal's limit")


def test_a_session_that_joins_later_makes_it_a_new_question(srv):
    card = _ask(srv)
    srv.add("late")
    srv.at_limit("late")
    ls.tick(srv, NOW + 30)
    [card2] = ls.cards(NOW + 30)
    assert card2["id"] != card["id"]  # an old answer never covers "late"
    bid = card["_acts"]["yes"][0]["path"].split("/")[3]
    # The answer the person gave to what they saw: only those two.
    ls.answer(bid, "yes", ["api-auth", "flaky-ci"])
    [left] = ls.cards(NOW + 31)
    assert left["subject"] == "late"


def test_the_answer_route(srv):
    card = _ask(srv)
    from backend.web.routes import limit_switch as route

    app = FastAPI()
    app.include_router(route.router)
    client = TestClient(app)
    yes = card["_acts"]["yes"][0]
    assert client.post(yes["path"].replace("/yes", "/maybe")).status_code == 400
    r = client.post(yes["path"], json=yes["json"])
    assert r.status_code == 200 and r.json()["titles"] == ["api-auth", "flaky-ci"]
    assert client.post(yes["path"], json=yes["json"]).status_code == 404  # answered


def test_an_answer_for_an_account_that_is_no_longer_free_is_not_used(srv):
    card = _ask(srv)
    bid = card["_acts"]["yes"][0]["path"].split("/")[3]
    ls.answer(bid, "yes")
    srv.readings["work"] = {"percent_used": 100, "fetched_at": NOW}
    ls.tick(srv, NOW + 5)
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth").startswith(
        "Every Claude account is at its limit"
    )


def test_the_batch_survives_a_restart_without_asking_twice(srv):
    card = _ask(srv)
    _restart()
    srv.at_limit("api-auth", "flaky-ci")
    ls.tick(srv, NOW + 30)
    assert [c["id"] for c in ls.cards(NOW + 30)] == [card["id"]]


# --------------------------------------------------------------------------- #
# thread markers and the profile route
# --------------------------------------------------------------------------- #
def test_switch_profile_keep_thread_keeps_the_conversation(srv):
    tm.record("w", "aaaa-1111", "personal")
    assert tm.switch_profile("w", "personal", "work", keep_thread=True) == "aaaa-1111"
    assert tm.read("w") == "aaaa-1111"
    assert tm.remembered("w", "work") == "aaaa-1111"
    assert tm.remembered("w", "personal") == "aaaa-1111"


def test_switch_profile_fresh_starts_a_new_one_even_on_the_same_account(srv):
    tm.record("w", "aaaa-1111", "work")
    assert tm.switch_profile("w", "work", "work", fresh=True) == ""
    assert tm.read("w") == ""
    assert tm.previous("w") == "aaaa-1111"


def test_switch_profile_default_still_restores_each_accounts_own(srv):
    tm.record("w", "aaaa-1111", "personal")
    assert tm.switch_profile("w", "personal", "work") == ""
    assert tm.read("w") == ""
    tm.record("w", "bbbb-2222", "work")
    assert tm.switch_profile("w", "work", "personal") == "aaaa-1111"


def test_the_profile_route_takes_keep_thread_and_fresh_thread(srv, monkeypatch):
    from backend.web import server

    _accounts(srv.tmp, "personal", "work")
    inst = Inst("rt", profile="personal", wt="")
    name = tmux.to_mindflock_tmux_name("rt")
    tm.record(name, "cccc-3333", "personal")
    restarts = []
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (inst, None))
    monkeypatch.setattr(server, "ENGINE", types.SimpleNamespace(save=lambda: None))
    monkeypatch.setattr(server, "_kill_agent_session", lambda t: restarts.append(t))
    monkeypatch.setattr(server, "_ensure_agent_session", lambda i, t: (name, None))
    r = asyncio.run(
        server.set_instance_profile("rt", {"profile_id": "work", "keep_thread": True})
    )
    assert r.status_code == 200 and json.loads(r.body)["resumed"] is True
    assert tm.read(name) == "cccc-3333" and inst.ProfileId == "work"
    assert restarts == ["rt"]
    # The same account, a fresh conversation: it restarts, not "unchanged".
    r = asyncio.run(
        server.set_instance_profile("rt", {"profile_id": "work", "fresh_thread": True})
    )
    assert json.loads(r.body)["resumed"] is False and tm.read(name) == ""
    assert restarts == ["rt", "rt"]
    r = asyncio.run(
        server.set_instance_profile(
            "rt", {"profile_id": "work", "keep_thread": True, "fresh_thread": True}
        )
    )
    assert r.status_code == 400


def test_a_rename_keeps_the_switch_record(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    ls.rename_session("api-auth", "api-auth-2")
    assert ls.in_flight("api-auth-2") and not ls.in_flight("api-auth")


# --------------------------------------------------------------------------- #
# review of #584
# --------------------------------------------------------------------------- #
def _provider(monkeypatch, srv, title, turn_failure):
    """The session's provider answers ``turn_failure(name, since)`` with the
    function given (the real claude provider for everything else)."""
    from backend import providers

    real = providers.resolve("claude")

    class Prov:
        name = "claude"

        def __getattr__(self, attr):
            return getattr(real, attr)

        def turn_failure(self, name, since=None):
            return turn_failure(name, since)

    orig = providers.resolve
    monkeypatch.setattr(
        providers, "resolve", lambda p: Prov() if p == "claude-x" else orig(p)
    )
    srv.ENGINE.instances[title].Program = "claude-x"


# 1. a failed relaunch is never announced as a switch
def test_a_saved_pin_with_its_agent_gone_is_not_announced_as_a_switch(srv):
    """Item 1: the route saved the pin (it already names Work) and the agent
    never came back, so its tmux session carries no launch record. The pin
    proves nothing: no event, the tries run; only a real relaunch counts."""
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.route_status = 500
    ls.tick(srv, NOW)
    inst.ProfileId = "work"  # what the real route saved before failing
    name = tmux.to_mindflock_tmux_name("api-auth")
    assert name not in srv.launched  # tmux is gone
    srv.relaunch_error = "tmux is gone"
    ls.tick(srv, NOW + ls.RETRY_S)
    rec = ls.last_switch("api-auth")
    assert srv.events == [] and rec["stage"] == "decided" and rec["tries"] == 2
    assert ls.in_flight("api-auth")
    srv.relaunch_error = None  # now it comes back up, on Work
    ls.tick(srv, NOW + 2 * ls.RETRY_S)
    assert len(srv.events) == 1 and ls.last_switch("api-auth")["stage"] == "relaunched"
    assert srv.launched[name] == "work"


def test_a_relaunch_that_leaves_no_launch_record_is_not_a_switch(srv):
    """Item 1, the pin-saved branch: the relaunch answered no error but its
    tmux session carries no launch record naming Work: a failed try."""
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.route_status = 500
    ls.tick(srv, NOW)
    inst.ProfileId = "work"
    srv.no_record = True
    for k in range(1, ls.RELAUNCH_TRIES):
        ls.tick(srv, NOW + k * ls.RETRY_S)
    rec = ls.last_switch("api-auth")
    assert srv.events == [] and rec["gave_up"] is True
    assert ls.waiting_line("api-auth").startswith("Couldn't restart it on Work.")


# 2. the refusal watch covers the first turn only, and never a person
def _switched_typed_and_failing(srv, monkeypatch, failure):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 30)
    assert len(_typed_to(srv, "api-auth")) == 1
    _provider(monkeypatch, srv, "api-auth", lambda name, since: failure.get("now"))


REFUSED = {"kind": "error", "error": "unknown", "cause": "refused"}


def test_the_refusal_watch_ends_when_the_first_turn_ends_cleanly(srv, monkeypatch):
    failure: dict = {}
    _switched_typed_and_failing(srv, monkeypatch, failure)
    srv.act("api-auth", "working")  # the first turn on Work
    ls.tick(srv, NOW + 40)
    srv.act("api-auth", "idle")  # it ended without a failure
    ls.tick(srv, NOW + 50)
    assert ls.last_switch("api-auth")["watch_over"] is True
    failure["now"] = REFUSED  # a LATER turn's 403 is not this switch's
    for k in range(3):
        ls.tick(srv, NOW + 100 + k * 30)
    assert len(srv.calls) == 1 and len(_typed_to(srv, "api-auth")) == 1


def test_a_person_typing_ends_the_refusal_watch(srv, monkeypatch):
    failure = {"now": REFUSED}
    srv_typed = NOW + 35
    _switched_typed_and_failing(srv, monkeypatch, failure)
    srv._HUMAN_INPUT_AT = {"api-auth": srv_typed}  # a person at the keys
    for k in range(3):
        ls.tick(srv, NOW + 60 + k * 30)
    assert len(srv.calls) == 1 and len(_typed_to(srv, "api-auth")) == 1
    assert ls.last_switch("api-auth")["watch_over"] is True


def test_a_person_at_the_keys_now_ends_the_refusal_watch(srv, monkeypatch):
    _switched_typed_and_failing(srv, monkeypatch, {"now": REFUSED})
    srv.human.add("api-auth")
    ls.tick(srv, NOW + 60)
    srv.human.clear()
    ls.tick(srv, NOW + 90)
    assert len(srv.calls) == 1


def test_another_prompt_after_the_line_ends_the_refusal_watch(srv, monkeypatch):
    _switched_typed_and_failing(srv, monkeypatch, {"now": REFUSED})
    qd._QUEUE_STATE["api-auth"]["sent_at"] = NOW + 45  # the drain sent the next
    ls.tick(srv, NOW + 60)
    assert len(srv.calls) == 1


@pytest.mark.parametrize("gate", ["turn", "dialog", "paused"])
def test_the_summary_fallback_waits_for_the_switch_gates(srv, monkeypatch, gate):
    _switched_typed_and_failing(srv, monkeypatch, {"now": REFUSED})
    if gate == "turn":
        srv.fresh["api-auth"] = "working"
    elif gate == "dialog":
        monkeypatch.setattr(qd, "_dialog_on_screen", lambda *a: True)
    else:
        monkeypatch.setattr(ls, "_paused_now", lambda: True)
    for k in range(3):
        ls.tick(srv, NOW + 60 + k * 30, paused=False)
    assert len(srv.calls) == 1  # no relaunch under any of them
    srv.fresh.pop("api-auth", None)
    monkeypatch.setattr(qd, "_dialog_on_screen", lambda *a: False)
    monkeypatch.setattr(ls, "_paused_now", lambda: False)
    ls.tick(srv, NOW + 200)
    assert srv.calls[-1] == ("api-auth", {"profile_id": "work", "fresh_thread": True})


# 3. the old limit banner never holds the continue line
def test_an_old_limit_banner_on_the_pane_does_not_hold_the_continue_line(
    srv, monkeypatch
):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    _provider(monkeypatch, srv, "api-auth", lambda name, since: None)
    srv.act("api-auth", "limit")  # the redrawn pane still shows Personal's banner
    ls.tick(srv, NOW + 30)
    assert len(_typed_to(srv, "api-auth")) == 1 and not ls.in_flight("api-auth")


def test_a_limit_the_agent_reports_after_the_relaunch_holds_the_line(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    reported = {"kind": "limit", "error": "rate_limit", "ts": NOW + 5}
    _provider(
        monkeypatch,
        srv,
        "api-auth",
        lambda name, since: (
            reported if since is None or reported["ts"] >= since else None
        ),
    )
    srv.act("api-auth", "limit")
    ls.tick(srv, NOW + 30)
    assert _typed_to(srv, "api-auth") == [] and ls.in_flight("api-auth")
    reported["ts"] = NOW - 5  # older than the relaunch: the old account's
    ls.tick(srv, NOW + 60)
    assert len(_typed_to(srv, "api-auth")) == 1


# 4. one model's limit is the model downshift's
MODEL_NOTICE = (
    "  \u23bf  You've hit your individual spend limit \u00b7 run /usage-credits "
    "to ask your admin for a\n     higher limit \u00b7 your Fable limit resets\n"
    "     Nov 30 at 11pm (America/New_York)\n\n\u276f \n"
)


def test_a_limit_on_one_model_is_left_to_the_model_downshift(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    srv.screens["api-auth"] = MODEL_NOTICE
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert srv.waits == [] and ls.cards(NOW) == []
    assert ph.cooling_until("claude", "personal", NOW) is None
    srv.screens["api-auth"] = "Claude usage limit reached\n\u276f \n"
    assert ls.tick(srv, NOW + 30) == ["api-auth"]  # the account's own: it goes


# 10. one server per config directory switches
def _lease_held_elsewhere():
    import os

    from backend.fsutil import atomic_write_json
    from backend.web.core import sleep as sl

    atomic_write_json(
        sl._lease_path(),
        {
            ls.LEASE: {
                "owner": "other-1",
                "pid": os.getppid(),
                "until": time.time() + 600,
            }
        },
    )


def test_a_second_server_on_the_config_dir_does_nothing(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    # The winner's journal: a switch of a session this server doesn't have.
    path = srv.tmp / "mf" / "limit_switch.json"
    doc = json.loads(path.read_text())
    doc["switches"]["elsewhere"] = {"stage": "relaunched", "to": "work"}
    path.write_text(json.dumps(doc))
    before = path.read_bytes()
    _lease_held_elsewhere()
    for k in range(3):
        assert ls.tick(srv, NOW + k * 30) == []
    _nothing_happened(srv)
    assert path.read_bytes() == before  # never cleared or rewritten
    assert ls.in_flight("elsewhere")  # and it reads what the winner wrote


def test_the_journal_is_read_again_after_another_server_wrote_it(srv):
    card = _ask(srv)
    bid = card["_acts"]["yes"][0]["path"].split("/")[3]
    path = srv.tmp / "mf" / "limit_switch.json"
    # The other server's answer route wrote the person's Yes.
    doc = json.loads(path.read_text())
    for st in doc["batches"][bid]["titles"].values():
        st["answer"] = "yes"
    path.write_text(json.dumps(doc))
    assert ls.cards(NOW) == []
    assert sorted(ls.tick(srv, NOW + 5)) == ["api-auth", "flaky-ci"]


# 11. the answer route is this device's own
def test_the_answer_route_refuses_the_device_link(srv):
    card = _ask(srv)
    from backend.web.core import remote
    from backend.web.routes import limit_switch as route

    app = FastAPI()
    app.include_router(route.router)
    client = TestClient(app)
    yes = card["_acts"]["yes"][0]
    r = client.post(yes["path"], json=yes["json"], headers={remote.REMOTE_HEADER: "1"})
    assert r.status_code == 403 and r.json()["code"] == "remote"
    assert len(ls.cards(NOW)) == 1  # not answered


# 13. the provider says how a session continues on another account
def test_no_agent_name_in_the_switch(srv):
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(ls))
    names = {
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    assert not names & {"claude", "codex"}
    assert ph.CLAUDE.switch_continues == "resume"
    assert ph.CODEX.switch_continues == "summary"


def test_an_agent_that_cannot_continue_elsewhere_waits(srv, monkeypatch):
    import dataclasses

    monkeypatch.setitem(
        ph.SPECS, "claude", dataclasses.replace(ph.CLAUDE, switch_continues="")
    )
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth") == (
        "Claude can't carry this conversation to another account yet, so this "
        "session waits on Personal."
    )


# the default: a person's pin never switches by itself
def test_a_session_a_person_pinned_is_asked_not_switched(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth", pool_pin=False)  # a person picked Personal
    srv.at_limit("api-auth")
    for k in range(3):
        assert ls.tick(srv, NOW + k * 30) == []
    _nothing_happened(srv)
    assert ls.waiting_line("api-auth") == ls.wait_sentence("Personal", RESET, NOW)
    [card] = ls.cards(NOW)
    assert card["headline"] == "Personal hit its limit. Continue api-auth on Work?"
    ls.answer(card["_acts"]["yes"][0]["path"].split("/")[3], "yes")
    assert ls.tick(srv, NOW + 200) == ["api-auth"]  # the person said Yes
    # Work hits its limit after a turn: still the person's choice to make.
    srv.act("api-auth", "idle")
    ls.tick(srv, NOW + 230)
    srv.act("api-auth", "working")
    ls.tick(srv, NOW + 260)
    _accounts(srv.tmp, "personal", "work", "spare")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW + 300) == []
    assert len(srv.calls) == 1 and len(ls.cards(NOW + 300)) == 1


def test_the_pools_pick_and_mindflocks_own_switch_may_switch(srv):
    _accounts(srv.tmp, "personal", "work", "spare")
    ap.set_pool("claude", {"reserve_id": ""})
    inst = srv.add("api-auth")  # the pool picked Personal at the start
    assert not ls._pinned_by_person(inst, "api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == ["api-auth"]
    assert inst.ProfileId == "work" and not ls._pinned_by_person(inst, "api-auth")
    inst.ProfileId = "spare"  # then a person picks Spare on the chip
    assert ls._pinned_by_person(inst, "api-auth")


def test_no_pin_is_not_a_persons_pin(srv):
    inst = srv.add("api-auth", profile="", pool_pin=False)
    assert not ls._pinned_by_person(inst, "api-auth")


def test_a_wait_pool_still_only_waits_for_a_persons_pin(srv):
    _accounts(srv.tmp, "personal", "work")
    ap.set_pool("claude", {"on_limit": "wait"})
    srv.add("api-auth", pool_pin=False)
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    assert ls.cards(NOW) == []
    assert ls.waiting_line("api-auth") == ls.wait_sentence("Personal", RESET, NOW)


def test_the_pool_pick_follows_a_rename_and_is_forgotten_with_the_session(srv):
    srv.add("api-auth")
    ls.rename_session("api-auth", "api-auth-2")
    assert ls._pins() == {"api-auth-2": "personal"}
    ls._tidy(srv)  # "api-auth-2" is not in the engine
    assert ls._pins() == {}


# --------------------------------------------------------------------------- #
# third read of #584: the switch side
# --------------------------------------------------------------------------- #
# 1. a person's pin is never switched without asking
def test_a_persons_pin_in_a_mixed_batch_stays_the_persons(srv):
    """An unpinned session opens the card, a person-pinned one joins it: the
    Yes carries each out as its own, so the person's pin stays a person's
    and its next limit asks again."""
    _accounts(srv.tmp, "personal", "work", "spare")
    ap.set_pool("claude", {"reserve_id": ""})
    srv.add("aaa", driven=False)  # the pool's pick, driven by hand: asked
    bbb = srv.add("bbb", pool_pin=False)  # a person's pin: asked
    srv.at_limit("aaa", "bbb")
    assert ls.tick(srv, NOW) == []
    [card] = ls.cards(NOW)
    assert card["subject"] == "aaa and bbb"
    ls.answer(card["_acts"]["yes"][0]["path"].split("/")[3], "yes")
    assert sorted(ls.tick(srv, NOW + 5)) == ["aaa", "bbb"]
    assert ls.last_switch("aaa")["person_pin"] is False
    assert ls.last_switch("bbb")["person_pin"] is True
    assert ls._pinned_by_person(bbb, "bbb")
    srv.act("bbb", "idle")
    ls.tick(srv, NOW + 40)
    srv.act("bbb", "working")
    ls.tick(srv, NOW + 60)
    calls = len(srv.calls)
    srv.at_limit("bbb")
    assert ls.tick(srv, NOW + 100) == []
    assert len(srv.calls) == calls  # never moved to Spare by itself
    assert [c["subject"] for c in ls.cards(NOW + 100)] == ["bbb"]


def _real_route(monkeypatch, inst):
    from backend.web import server

    name = tmux.to_mindflock_tmux_name(inst.Title)
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (inst, None))
    monkeypatch.setattr(server, "ENGINE", types.SimpleNamespace(save=lambda: None))
    monkeypatch.setattr(server, "_kill_agent_session", lambda t: None)
    monkeypatch.setattr(server, "_ensure_agent_session", lambda i, t: (name, None))
    return server


def test_an_account_chosen_on_the_chip_is_the_persons_even_the_pools_own(
    srv, monkeypatch
):
    """Picking another account and then the one the pool had chosen: still
    the person's pin (the route says so, whatever the id)."""
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("rt")  # the pool picked Personal at the start
    assert not ls._pinned_by_person(inst, "rt")
    server = _real_route(monkeypatch, inst)
    asyncio.run(server.set_instance_profile("rt", {"profile_id": "work"}))
    asyncio.run(server.set_instance_profile("rt", {"profile_id": "personal"}))
    assert inst.ProfileId == "personal"
    assert ls._pinned_by_person(inst, "rt")
    srv.launched[tmux.to_mindflock_tmux_name("rt")] = "personal"
    srv.at_limit("rt")
    assert ls.tick(srv, NOW) == [] and srv.calls == []
    assert [c["subject"] for c in ls.cards(NOW)] == ["rt"]


def test_the_switchs_own_route_call_is_not_a_persons_choice(srv, monkeypatch):
    """The switch relaunches through the same route; that call keeps
    MindFlock's pin (the route's note is skipped for it)."""
    _accounts(srv.tmp, "personal", "work", "spare")
    ap.set_pool("claude", {"reserve_id": ""})
    fake = srv.set_instance_profile

    async def route(title, body):  # the real route's note, then the fake
        ls.note_person_pin(title)
        return await fake(title, body)

    monkeypatch.setattr(srv, "set_instance_profile", route)
    inst = srv.add("a")
    srv.at_limit("a")
    assert ls.tick(srv, NOW) == ["a"]
    assert inst.ProfileId == "work" and not ls._pinned_by_person(inst, "a")
    assert ls.last_switch("a")["person_pin"] is False


def test_a_person_choosing_the_account_mid_switch_stops_it(srv, monkeypatch):
    """A switch decided but not relaunched yet (the route failed once):
    the person's own pick of an account wins; nothing relaunches onto the
    switch's account afterwards."""
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("a")
    srv.at_limit("a")
    srv.route_status = 500
    ls.tick(srv, NOW)
    assert ls.last_switch("a")["stage"] == "decided"
    srv.route_status = 200
    ls.note_person_pin("a", now=NOW + 1)  # the chip: Personal again
    inst.ProfileId = "personal"
    calls = len(srv.calls)
    ls.tick(srv, NOW + 40)
    assert len(srv.calls) == calls and srv.relaunched == []
    assert not ls.in_flight("a")
    assert ls.last_switch("a")["typed"] is False


# 2. a person typing first never loses the summary
def test_a_person_typing_first_after_a_summary_switch_keeps_the_summary(
    srv, monkeypatch
):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: {"ok": False, "reason": "no folder"}
    )
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    assert ls.last_switch("a")["how"] == "summary"
    srv._HUMAN_INPUT_AT = {"a": NOW + 3}  # the person typed before the line
    srv.act("a", "idle")
    ls.tick(srv, NOW + 60)
    ls.tick(srv, NOW + 90)
    rec = ls.last_switch("a")
    assert rec["stage"] == "done" and rec["typed"] is False and rec["parked"]
    assert _typed_to(srv, "a") == []  # nothing typed under the person
    items = pq.get_state("a")["items"]
    parked = [i for i in items if "SUMMARY OF a" in i["text"]]
    assert len(parked) == 1 and items[0] is parked[0]  # once, first
    assert parked[0]["carries"] is True


def test_a_parked_line_carries_the_conversation(srv):
    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    srv.act("a", "working")  # never ready for the line: parked
    ls.tick(srv, NOW + 60 + ls.TYPE_GIVE_UP_S)
    [first, *_] = pq.get_state("a")["items"]
    assert LINE in first["text"] and first["carries"] is True


# 7. the journal: one lock, fetched again by id, never typed twice
@contextlib.contextmanager
def _locked_elsewhere():
    """Another process holds the journal's file lock."""
    from backend import compat

    fd = os.open(str(ls._store_path()) + ".lock", os.O_CREAT | os.O_RDWR, 0o644)
    compat.flock(fd, compat.LOCK_EX)
    try:
        yield
    finally:
        os.close(fd)


def test_a_write_by_another_process_while_typing_never_types_twice(srv, monkeypatch):
    """Probed by the reader: another server rewrites the journal while this
    one types, and a reader reloads it; the stage must still reach done."""
    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.add("b", driven=False, pool_pin=False)
    srv.at_limit("a")
    ls.tick(srv, NOW)
    srv.act("a", "idle")
    real = srv._send_to_agent

    def send(*a, **k):
        p = ls._store_path()
        doc = json.loads(p.read_text())
        doc["pins"]["b"] = "work"  # the other server's create of "b"
        tmp = str(p) + ".x"
        with open(tmp, "w") as f:
            f.write(json.dumps(doc) + " ")
        os.replace(tmp, p)
        ls.in_flight("a")  # any poll reloads the document
        return real(*a, **k)

    monkeypatch.setattr(srv, "_send_to_agent", send)
    ls.tick(srv, NOW + 30)
    monkeypatch.setattr(srv, "_send_to_agent", real)
    assert ls.last_switch("a")["stage"] == "done"
    assert ls._pins()["b"] == "work"  # the other write is kept
    ls.tick(srv, NOW + 60)  # a short turn ended between passes
    assert len(_typed_to(srv, "a")) == 1


def test_a_held_journal_lock_never_loses_the_stage_nor_types_twice(srv, monkeypatch):
    monkeypatch.setattr(ls, "LOCK_WAIT_S", 0.05, raising=False)
    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    srv.act("a", "idle")
    with _locked_elsewhere():
        t0 = time.monotonic()
        ls.tick(srv, NOW + 30)
        assert time.monotonic() - t0 < 2.0
    # Nothing is typed before its stage could be written.
    assert _typed_to(srv, "a") == [] and ls.last_switch("a")["stage"] == "relaunched"
    real = srv._send_to_agent
    held = []

    def send(*a, **k):  # the lock is taken again before "done" is written
        cm = _locked_elsewhere()
        cm.__enter__()
        held.append(cm)
        return real(*a, **k)

    monkeypatch.setattr(srv, "_send_to_agent", send)
    ls.tick(srv, NOW + 35)
    held[0].__exit__(None, None, None)
    monkeypatch.setattr(srv, "_send_to_agent", real)
    assert len(_typed_to(srv, "a")) == 1
    assert ls.last_switch("a")["stage"] == "typing"  # not written yet
    ls.tick(srv, NOW + 40)  # idle again: written, never typed again
    assert len(_typed_to(srv, "a")) == 1
    rec = ls.last_switch("a")
    assert rec["stage"] == "done" and rec["typed"] is True


def test_a_pool_pick_noted_under_a_held_lock_never_waits_and_is_kept(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    with _locked_elsewhere():
        # A note that waited for the lock would wait LOCK_WAIT_S: made 30 s
        # here, so a wait is far past the bound (at 0.05 s it hid under it).
        monkeypatch.setattr(ls, "LOCK_WAIT_S", 30.0, raising=False)
        t0 = time.monotonic()
        srv.add("a")  # the pool's pick, noted from the create (event loop)
        assert time.monotonic() - t0 < 10
        monkeypatch.setattr(ls, "LOCK_WAIT_S", 0.05, raising=False)  # the pass
        assert ls._pins() == {}
        srv.at_limit("a")
        assert ls.tick(srv, NOW) == []  # the pass waits for the note
    assert ls.tick(srv, NOW + 1) == ["a"]  # the pool's pick may switch
    assert ls._pins() == {"a": "personal"}


def test_an_answer_reads_the_journal_afresh_under_the_lock(srv):
    """A write by another process this one has not noticed (its stamp
    looked the same) is never overwritten by an answer."""
    card = _ask(srv)
    bid = card["_acts"]["yes"][0]["path"].split("/")[3]
    p = ls._store_path()
    doc = json.loads(p.read_text())
    doc["switches"]["zzz"] = {"id": "x1", "stage": "relaunched", "to": "work"}
    p.write_text(json.dumps(doc))
    ls._SEEN[0] = ls._stamp(p)  # as if this process had read it already
    ls.answer(bid, "yes")
    assert json.loads(p.read_text())["switches"]["zzz"]["stage"] == "relaunched"


# 8. the lease is renewed before each act
def test_a_lease_lost_before_the_relaunch_does_nothing(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.at_limit("a")
    answers = iter([True])  # the pass starts holding it, then loses it
    monkeypatch.setattr(ls, "_hold_lease", lambda: next(answers, False))
    ls.tick(srv, NOW)
    assert srv.calls == [] and srv.relaunched == [] and srv.events == []
    assert ls.last_switch("a")["stage"] == "decided"  # the holder carries it on


def test_a_lease_lost_before_the_line_types_nothing(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    srv.act("a", "idle")
    answers = iter([True])
    monkeypatch.setattr(ls, "_hold_lease", lambda: next(answers, False))
    ls.tick(srv, NOW + 30)
    assert _typed_to(srv, "a") == []
    assert ls.last_switch("a")["stage"] == "relaunched"


# 9. a move's hold: the switch does nothing until it ends
def test_a_move_hold_between_the_saved_pin_and_the_relaunch(srv):
    from backend.web.core import input_hold as ih

    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("a")
    srv.at_limit("a")
    srv.relaunch_error = "x"
    srv.route_status = 500
    ls.tick(srv, NOW)
    inst.ProfileId = "work"  # the real route saved the pin first
    assert ls.last_switch("a")["stage"] == "decided"
    srv.relaunch_error = None
    srv.route_status = 200
    ih.hold("a", "moving")
    try:
        ls.tick(srv, NOW + 31)
        assert srv.relaunched == [] and ls.last_switch("a")["stage"] == "decided"
        assert ls.in_flight("a")  # what the move asks: it does not start
    finally:
        ih.release("a")
    ls.tick(srv, NOW + 62)
    assert srv.relaunched == ["a"]
    assert ls.last_switch("a")["stage"] == "relaunched"


def test_a_move_hold_keeps_the_line_back_until_it_ends(srv):
    from backend.web.core import input_hold as ih

    _accounts(srv.tmp, "personal", "work")
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    srv.act("a", "idle")
    ih.hold("a", "moving")
    try:
        ls.tick(srv, NOW + 30)
        ls.tick(srv, NOW + 30 + ls.TYPE_GIVE_UP_S)  # not parked either
        assert _typed_to(srv, "a") == [] and pq.get_state("a")["items"][0]["text"] == (
            "next step"
        )
        assert ls.last_switch("a")["stage"] == "relaunched"
    finally:
        ih.release("a")
    # Past the give-up by then: the line is parked once, never lost.
    ls.tick(srv, NOW + 40 + ls.TYPE_GIVE_UP_S)
    ls.tick(srv, NOW + 70 + ls.TYPE_GIVE_UP_S)
    assert _typed_to(srv, "a") == [] and ls.last_switch("a")["parked"] is True
    texts = [i["text"] for i in pq.get_state("a")["items"]]
    assert sum(LINE in t for t in texts) == 1


def test_a_session_closed_with_a_summary_untyped_says_so(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: {"ok": False, "reason": "no folder"}
    )
    srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    said = []
    monkeypatch.setattr(ls, "_info", lambda fmt, *a: said.append(fmt % a))
    del srv.ENGINE.instances["a"]
    ls.tick(srv, NOW + 30)
    assert ls.last_switch("a") is None
    assert any("a left this device" in s and "dropped" in s for s in said)


# --------------------------------------------------------------------------- #
# Fourth read of #584
# --------------------------------------------------------------------------- #
def _yes_then_paused(srv):
    """Personal → Work asked, answered Yes, held by a pause."""
    _accounts(srv.tmp, "personal", "work", "spare")
    ap.set_pool("claude", {"reserve_id": "", "on_limit": "ask"})
    inst = srv.add("a", driven=False)
    srv.at_limit("a")
    ls.tick(srv, NOW)
    [bid] = list(ls._batches())
    assert ls._batches()[bid]["to"] == "work"
    ls.answer(bid, "yes", now=NOW + 1)
    ls.tick(srv, NOW + 2, paused=True)
    assert srv.calls == []
    return inst, bid


def test_a_yes_is_not_carried_out_after_the_person_picks_another_account(
    srv, monkeypatch
):
    """Probed by the reader (item 2): the person says Yes, a pause holds it,
    then they choose Spare themselves (at its limit too). The old Yes must
    not move the session to Work."""
    inst, bid = _yes_then_paused(srv)
    server = _real_route(monkeypatch, inst)
    r = asyncio.run(server.set_instance_profile("a", {"profile_id": "spare"}))
    assert r.status_code == 200
    srv.launched[tmux.to_mindflock_tmux_name("a")] = "spare"
    assert bid not in ls._batches()  # the answered entry left with the choice
    srv.at_limit("a")
    ls.tick(srv, NOW + 60)
    assert srv.calls == [] and inst.ProfileId == "spare"


def test_a_yes_is_dropped_when_the_session_left_the_account_it_was_for(srv):
    """The same, with the account changed some other way (no note from the
    route): the Yes was for Personal, the session is on Spare."""
    inst, bid = _yes_then_paused(srv)
    inst.ProfileId = "spare"
    srv.launched[tmux.to_mindflock_tmux_name("a")] = "spare"
    srv.at_limit("a")
    ls.tick(srv, NOW + 60)
    assert srv.calls == []
    assert "a" not in (ls._batches().get(bid) or {}).get("titles", {})


def test_a_yes_counts_for_a_session_that_follows_a_default_that_changed(
    srv, monkeypatch
):
    """A session with no account of its own runs on what it was launched on
    (Personal). The app's default has changed since: the Yes for Personal is
    still carried out, once."""
    inst, bid = _yes_then_paused(srv)
    inst.ProfileId = ""
    real = ap.effective_profile_id
    monkeypatch.setattr(ap, "effective_profile_id", lambda pid="": real(pid or "spare"))
    srv.launched[tmux.to_mindflock_tmux_name("a")] = "personal"
    ls.tick(srv, NOW + 60)
    assert [(t, b["profile_id"]) for t, b in srv.calls] == [("a", "work")]


def test_back_on_its_old_account_a_summary_switch_says_nothing(srv, monkeypatch):
    """Item 4: a switch by summary went to Work; the person goes back to
    Personal before the line is typed. No "Continued on Work…" line is
    typed or queued there, and the session has its own conversation back
    (the real profile route restores Personal's thread)."""
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: {"ok": False, "reason": "no folder"}
    )
    inst = srv.add("a")
    name = tmux.to_mindflock_tmux_name("a")
    tm.record(name, "1111aaaa-a", "personal")  # Personal's conversation
    server = _real_route(monkeypatch, inst)

    async def route(title, body):  # the real route, then the launch record
        resp = await server.set_instance_profile(title, body)
        srv.calls.append((title, dict(body)))
        srv.launched[name] = ap.effective_profile_id(inst.ProfileId)
        return resp

    monkeypatch.setattr(srv, "set_instance_profile", route)
    srv.at_limit("a")
    ls.tick(srv, NOW)
    rec = ls.last_switch("a")
    assert rec["how"] == "summary" and rec["stage"] == "relaunched"
    assert tm.read(name) == ""  # Work starts a new conversation
    tm.record(name, "2222bbbb-a", "work")
    # The person picks Personal on the chip.
    r = asyncio.run(route("a", {"profile_id": "personal"}))
    assert r.status_code == 200
    assert tm.read(name) == "1111aaaa-a"  # its own conversation is back
    srv.act("a", "idle")
    ls.tick(srv, NOW + 60)
    ls.tick(srv, NOW + 90 + ls.TYPE_GIVE_UP_S)
    rec = ls.last_switch("a")
    assert rec["stage"] == "done" and rec["typed"] is False
    assert not rec.get("parked")
    assert _typed_to(srv, "a") == []
    texts = [i["text"] for i in pq.get_state("a")["items"]]
    assert not any("SUMMARY OF a" in t or "Continued on" in t for t in texts)


def test_a_summary_switch_left_without_a_note_says_nothing(srv, monkeypatch):
    """The same check on the line itself, when the account changed with no
    note from the route (a person's typing turn, or a restart lost it)."""
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: {"ok": False, "reason": "no folder"}
    )
    inst = srv.add("a")
    srv.at_limit("a")
    ls.tick(srv, NOW)
    inst.ProfileId = "personal"
    srv.launched[tmux.to_mindflock_tmux_name("a")] = "personal"
    srv.act("a", "idle")
    ls.tick(srv, NOW + 60)
    ls.tick(srv, NOW + 90 + ls.TYPE_GIVE_UP_S)
    assert ls.last_switch("a")["stage"] == "done"
    assert _typed_to(srv, "a") == []
    assert not any("SUMMARY OF a" in i["text"] for i in pq.get_state("a")["items"])


def test_notes_waiting_in_memory_are_written_by_a_server_without_the_lease(
    srv, monkeypatch
):
    """Item 5, probed by the reader: a server that does not switch still
    writes the notes it holds in memory, on its next pass."""
    monkeypatch.setattr(ls, "LOCK_WAIT_S", 0.05)
    _accounts(srv.tmp, "personal", "work")
    with _locked_elsewhere():
        srv.add("a")  # the pool's pick: noted from the event loop, deferred
    assert ls._PENDING
    monkeypatch.setattr(ls, "_hold_lease", lambda: False)
    ls.tick(srv, NOW)
    assert ls._PENDING == []
    assert json.loads(ls._store_path().read_text())["pins"] == {"a": "personal"}


def test_an_answer_that_could_not_be_saved_says_try_again(srv, monkeypatch):
    """Item 5: no "ok" for an answer kept only in memory. The route says to
    try again (503), nothing is recorded, and the card stays."""
    monkeypatch.setattr(ls, "LOCK_WAIT_S", 0.05)
    card = _ask(srv)
    from backend.web.routes import limit_switch as route

    app = FastAPI()
    app.include_router(route.router)
    client = TestClient(app)
    yes = card["_acts"]["yes"][0]
    with _locked_elsewhere():
        r = client.post(yes["path"], json=yes["json"])
    assert r.status_code == 503 and r.json()["code"] == "busy"
    assert "try again" in r.json()["error"].lower()
    assert ls._PENDING == []
    _restart()
    [still] = ls.cards(NOW)
    assert still["subject"] == card["subject"]
    assert client.post(yes["path"], json=yes["json"]).status_code == 200


def test_a_persons_choice_that_could_not_be_saved_changes_nothing(srv, monkeypatch):
    """Item 5: the route writes a person's choice before it changes the
    account, or changes nothing and says to try again. Probed by the
    reader: the choice kept only in memory, a restart, and the session was
    switched off the person's account without asking."""
    monkeypatch.setattr(ls, "PERSON_PIN_WAIT_S", 0.05)
    _accounts(srv.tmp, "personal", "work")
    inst = srv.add("a", driven=False)  # the pool picked Personal
    server = _real_route(monkeypatch, inst)
    asyncio.run(server.set_instance_profile("a", {"profile_id": "work"}))
    with _locked_elsewhere():
        r = asyncio.run(server.set_instance_profile("a", {"profile_id": "personal"}))
    assert r.status_code == 503 and json.loads(r.body)["code"] == "busy"
    assert inst.ProfileId == "work"  # unchanged
    assert ls._PENDING == []
    _restart()
    srv.launched[tmux.to_mindflock_tmux_name("a")] = "work"
    srv.at_limit("a")
    assert ls.tick(srv, NOW) == [] and srv.calls == []  # asked, not switched
    # Saved this time: still the person's after a restart.
    srv.act("a", "idle")
    r = asyncio.run(server.set_instance_profile("a", {"profile_id": "personal"}))
    assert r.status_code == 200 and inst.ProfileId == "personal"
    _restart()
    assert ls._pinned_by_person(inst, "a")
