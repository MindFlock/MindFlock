"""Switch account at a usage limit and continue (core.limit_switch, T-113).

Every test runs on a temp ``$HOME``, temp account dirs, a temp MindFlock home
and thread-marker dir, a fake server (no tmux, no engine, no real CLI) and an
explicit clock. Nothing signs in or out; no login is read but the fake ones
written here.
"""

from __future__ import annotations

import asyncio
import json
import threading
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
from backend.web.core import queue_driver as qd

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

    def _session_limited_until(self, title):
        return self.limited.get(title, 0.0)

    def _agent_activity(self, inst, title):
        if title in self.fresh:
            return self.fresh[title]
        return (self._EVENT_SNAPSHOT.get(title) or {}).get("activity")

    async def set_instance_profile(self, title, body):
        self.calls.append((title, dict(body)))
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

    def _ensure_agent_session(self, inst, title):
        name = tmux.to_mindflock_tmux_name(title)
        self.launched[name] = ap.effective_profile_id(inst.ProfileId)
        return name, None

    # helpers for the tests
    def add(self, title, **kw):
        inst = Inst(title, **kw)
        self.ENGINE.instances[title] = inst
        name = tmux.to_mindflock_tmux_name(title)
        self.launched[name] = ap.effective_profile_id(inst.ProfileId)
        tm.record(name, "1111aaaa-%s" % title)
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
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: False)
    monkeypatch.setattr(ph, "LIMIT_SWAP_WIRED", True)
    monkeypatch.setattr(ph, "pool_share_state", lambda agent: "on")
    readings: dict = {}
    monkeypatch.setattr(ph, "_reading", lambda prov, pid: readings.get(pid))
    s = Srv()
    s.readings = readings
    monkeypatch.setattr(ph, "_launch_profile", lambda name: s.launched.get(name))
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
    srv.add("api-auth")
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


def test_a_session_mindflock_is_not_driving_is_not_switched(srv, monkeypatch):
    monkeypatch.setattr(qd, "_resume_on_usage_reset", lambda: False)
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == []
    _nothing_happened(srv)
    # Its queue has work for MindFlock to carry on: then it is driven.
    from backend.web.core import prompt_queue as pq

    pq.enqueue("api-auth", "next step")
    assert ls.tick(srv, NOW + 30) == ["api-auth"]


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
    assert ev["how"] == "summary" and ev["reason"] == ls.CODEX_SUMMARY_REASON
    assert ls.CODEX_SUMMARY_REASON.startswith(SH.FROM_SUMMARY)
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


def test_sharing_on_carries_nothing(srv, monkeypatch):
    _accounts(srv.tmp, "personal", "work")
    monkeypatch.setattr(
        ph, "carry_transcript", lambda *a: pytest.fail("nothing to carry")
    )
    srv.add("api-auth")
    srv.at_limit("api-auth")
    assert ls.tick(srv, NOW) == ["api-auth"]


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
    failure = {"kind": "error", "error": "permission_error"}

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


def test_a_memory_pause_longer_than_the_give_up_does_not_lose_the_line(
    srv, monkeypatch
):
    """Ladder step 4 (core.turn_pause) holds the continue line like any turn
    MindFlock starts by itself; the time it holds does not count toward
    TYPE_GIVE_UP_S, so a pause longer than that never costs the line."""
    from backend.web.core import turn_pause as tp

    paused = {"on": False}
    held = []
    monkeypatch.setattr(
        tp,
        "hold",
        lambda t, what, now=None: (
            (held.append((t, what)) or True) if paused["on"] else False
        ),
    )
    forgot = []
    monkeypatch.setattr(tp, "forget", lambda t, what="": forgot.append((t, what)))
    _accounts(srv.tmp, "personal", "work")
    srv.add("api-auth")
    srv.at_limit("api-auth")
    ls.tick(srv, NOW)
    srv.act("api-auth", "idle")
    paused["on"] = True
    for dt in (10, 300, 700, 2 * ls.TYPE_GIVE_UP_S):
        ls.tick(srv, NOW + dt)
        assert _typed_to(srv, "api-auth") == [] and ls.in_flight("api-auth")
    assert held and held[0] == ("api-auth", ls.PAUSE_WHAT)
    # A restart in the middle of the pause keeps what was counted.
    _restart()
    ls.tick(srv, NOW + 2 * ls.TYPE_GIVE_UP_S + 100)
    assert ls.in_flight("api-auth")
    paused["on"] = False
    ls.tick(srv, NOW + 2 * ls.TYPE_GIVE_UP_S + 110)
    assert len(_typed_to(srv, "api-auth")) == 1
    assert forgot == [("api-auth", ls.PAUSE_WHAT)]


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
