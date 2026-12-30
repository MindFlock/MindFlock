"""The computer's push sender (T-153; relay/CONTRACT.md §4, §6).

The settings (on by default, no relay address by default, this computer's
own), the address rules, the switch's reads, every answer of §4's table, the
proving timer, the hold, the 429 pause, one call per pairing and a bounded
number in all, the hooks, the Settings status and test routes, nothing
secret in any log line, and the reference ``ComputerClient`` and this
sender agreeing state for state on randomized answers. Scratch stores, no
network (one loopback server checks the real transport follows no redirect
and no proxy).
"""

from __future__ import annotations

import asyncio
import http.server
import json
import logging
import os
import random
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as settings_store
from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from backend.web.core import settings_sync

from . import push_sender_kit as kit

RELAY_DIR = Path(__file__).resolve().parents[2] / "relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from mindflock_relay import client as ref_client  # noqa: E402
from mindflock_relay import e2e as ref_e2e  # noqa: E402


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    settings_store.invalidate()
    ps.SWITCH.forget()
    old = ps.set_sender(None)
    yield tmp_path
    cur = ps.set_sender(old)
    if cur is not None:
        cur.stop()
    ps.SWITCH.forget()


def run(coro):
    return asyncio.run(coro)


# --- A. the settings -----------------------------------------------------------


def test_the_switch_is_on_by_default_and_no_relay_is_set():
    n = settings_store.NotificationSettings()
    assert n.app_push is True and n.app_push_relay == ""
    assert "app_push" not in n.to_dict() and "app_push_relay" not in n.to_dict()
    off = settings_store.NotificationSettings.from_dict(
        {"app_push": False, "app_push_relay": " https://r.example "}
    )
    assert off.app_push is False and off.app_push_relay == "https://r.example"
    assert off.to_dict()["app_push"] is False
    assert settings_store.NotificationSettings.from_dict(off.to_dict()) == off


def test_both_settings_are_this_computers_own_never_synced():
    assert {"app_push", "app_push_relay"} <= set(settings_sync.LOCAL["notifications"])
    assert not {"app_push", "app_push_relay"} & set(
        settings_sync.SYNCED["notifications"]
    )


@pytest.mark.parametrize(
    "raw, want",
    [
        ("https://push.example.org", "https://push.example.org"),
        ("HTTPS://Push.Example.org/", "https://push.example.org"),
        ("https://push.example.org:8443/relay/", "https://push.example.org:8443/relay"),
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080"),
        ("http://localhost:9", "http://localhost:9"),
        ("http://[::1]:9", "http://[::1]:9"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_a_good_relay_address(raw, want):
    assert ps.check_relay_address(raw) == (want, "")


@pytest.mark.parametrize(
    "raw",
    [
        "http://push.example.org",  # plain http off loopback
        "ftp://push.example.org",
        "push.example.org",
        "https://user:pw@push.example.org",  # pragma: allowlist secret
        "https://user@push.example.org",
        "https://push.example.org/?x=1",
        "https://push.example.org/#f",
        "https://push.example.org/ a",
        "https://push.exämple.org",
        "https://push.example.org:99999",
        "https://",
    ],
)
def test_a_bad_relay_address_is_refused_with_a_sentence(raw):
    address, problem = ps.check_relay_address(raw)
    assert address == ""
    assert problem.startswith("The push relay address") and problem.endswith(".")


def test_a_bad_address_in_settings_is_treated_as_none():
    settings_store.update_settings(notifications={"app_push_relay": "http://x.org"})
    assert ps.relay_address() == "" and ps.switch_on() is False
    doc = ps.sender().status()
    assert doc["relay_set"] is False and "https://" in doc["relay_problem"]


def test_the_environment_sets_the_address(monkeypatch):
    assert ps.switch_on() is False  # nothing set: off, nothing ever called
    monkeypatch.setenv(ps.ENV_RELAY, "https://self.hosted")
    ps.SWITCH.forget()
    assert ps.relay_address() == "https://self.hosted" and ps.switch_on() is True
    assert pp.relay_address() == "https://self.hosted" and pp.switch_on() is True
    assert pp.header_value() == "on"


# --- B. the switch's reads --------------------------------------------------------


def test_switch_on_reads_no_file_per_call(monkeypatch):
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    assert ps.switch_on() is True
    reads, stats = [], []
    real_read, real_stat = Path.read_text, os.stat
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda self, *a, **k: reads.append(1) or real_read(self, *a, **k),
    )
    monkeypatch.setattr(ps.os, "stat", lambda p: stats.append(1) or real_stat(p))
    for _ in range(2000):
        assert ps.switch_on() is True and pp.switch_on() is True
    assert reads == [] and len(stats) <= 2  # a stat every RECHECK_S at most


def test_a_save_in_this_process_is_seen_at_once():
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    assert ps.switch_on() is True
    settings_store.update_settings(notifications={"app_push": False})
    assert ps.switch_on() is False and pp.header_value() == "off"
    settings_store.update_settings(notifications={"app_push": True})
    assert ps.switch_on() is True


def test_another_process_save_is_seen_within_a_few_seconds(monkeypatch):
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    assert ps.switch_on() is True
    path = settings_store.settings_path()
    doc = json.loads(path.read_text())
    doc["notifications"]["app_push"] = False
    # Another process writes the file: this process's cache never hears it.
    tmp = path.with_suffix(".other")
    tmp.write_text(json.dumps(doc))
    os.replace(tmp, path)
    t = [time.monotonic()]
    monkeypatch.setattr(ps.time, "monotonic", lambda: t[0])
    t[0] += ps.RECHECK_S + 0.01
    assert ps.RECHECK_S <= 3
    assert ps.switch_on() is False
    # The sender reads it fresh at every call, without waiting.
    doc["notifications"]["app_push"] = True
    tmp.write_text(json.dumps(doc))
    os.replace(tmp, path)
    assert ps.sender().is_on() is True


# --- C. answers ------------------------------------------------------------------------

ANSWERS = [
    (200, b'{"ok":true}', {}),
    (202, b'{"ok":true}', {}),
    (400, b'{"error":"bad_blob"}', {}),
    (401, b'{"error":"unauthorized"}', {}),
    (404, b'{"error":"not_registered"}', {}),
    (404, b'{"error":"no_activity"}', {}),
    (408, b'{"error":"timeout"}', {}),
    (409, b'{"error":"too_many_activities"}', {}),
    (410, b'{"error":"gone"}', {}),
    (413, b'{"error":"too_large"}', {}),
    (429, b'{"error":"rate_limited"}', {"Retry-After": "30"}),
    (500, b'{"error":"internal"}', {}),
    (502, b'{"error":"apple"}', {}),
    (503, b'{"error":"busy"}', {"retry-after": "2"}),
    (503, b"Service Unavailable", {}),
    (302, b"", {"Location": "https://elsewhere.example"}),
]


@pytest.mark.parametrize("status, body, headers", ANSWERS)
def test_every_answer_reads_as_the_reference_reads_it(status, body, headers):
    mine = ps.answer(status, headers, body)
    theirs = ref_client.answer(status, headers, body)
    assert mine.result.value == theirs.result.value
    assert (mine.status, mine.code, mine.retry_after) == (
        theirs.status,
        theirs.code,
        theirs.retry_after,
    )


def _one(answers, **kw):
    clock = kit.Clock()
    rec, k = kit.pair("p1", now=clock())
    script = kit.Script(answers)
    return kit.sender(script, clock=clock, **kw), script, clock, k


def test_a_card_is_sealed_for_the_phone_and_202_proves_the_pairing():
    s, script, clock, k = _one([202])
    a = s.card_now(
        "p1", "k-review", {"id": "c1", "headline": "Ship it?"}, badge=3, thread="t"
    )
    assert a == ps.Result.SENT
    url, headers, body = script.requests[0]
    assert url == kit.RELAY + "/v1/send"
    assert headers["Authorization"] == "Bearer " + k.sender_token
    assert (
        set(json.loads(body)) == {"kind", "c"}
        and json.loads(body)["kind"] == "k-review"
    )
    msg = kit.opened(k, body)
    assert msg["v"] == 3 and msg["card"]["headline"] == "Ship it?"
    assert msg["badge"] == 3 and msg["thread"] == "t"
    assert msg["exp"] - msg["iat"] == 86400
    rec = pp.get("p1")
    assert not rec.unproven and not rec.gone and rec.tried_at is None
    assert rec.last_ok_at == clock() and rec.last_problem == ""


def test_410_holds_the_phone_until_its_word_and_only_the_proving_clear_goes():
    s, script, clock, k = _one([(410, b'{"error":"gone"}')])
    assert s.card_now("p1", "k-stop", {"id": "a"}) == ps.Result.GONE
    rec = pp.get("p1")
    assert rec.gone and rec.unproven and rec.retry_in == ps.DAILY_TRY
    assert s.card_now("p1", "k-stop", {"id": "b"}) == ps.Result.GONE  # held
    assert s.card_now("p1", "clear", {"id": "b"}) == ps.Result.GONE
    assert len(script.requests) == 1
    clock.advance(ps.DAILY_TRY)
    assert s.prove_now("p1") == ps.Result.SENT  # goes through the hold
    assert json.loads(script.requests[1][2])["kind"] == "clear"
    assert kit.opened(k, script.requests[1][2])["card"] == {"id": ""}
    assert not pp.get("p1").gone


def test_the_phones_word_ends_a_hold():
    s, script, clock, _k = _one([(410, b"{}")])
    s.card_now("p1", "k-stop", {"id": "a"})
    pp.registered("p1", True, now=clock())
    assert pp.get("p1").gone is False
    assert s.card_now("p1", "k-stop", {"id": "a"}) == ps.Result.SENT


def test_404_not_registered_shows_not_set_up_but_not_for_the_proving_clear():
    s, script, clock, _k = _one([(404, b'{"error":"not_registered"}')] * 2)
    assert s.prove_now("p1") == ps.Result.NOT_REGISTERED
    rec = pp.get("p1")
    assert rec.last_problem == "" and rec.unproven and rec.retry_in == ps.DAILY_TRY
    assert s.card_now("p1", "k-plan", {"id": "x"}) == ps.Result.NOT_REGISTERED
    assert pp.get("p1").last_problem == "not_registered"


def test_429_drops_the_push_and_pauses_the_pairing_until_retry_after():
    s, script, clock, _k = _one(
        [(429, b'{"error":"rate_limited"}', {"Retry-After": "90"})]
    )
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    assert s.card_now("p1", "k-plan", {"id": "x"}) == ps.Result.RATE_LIMITED
    clock.advance(89)
    paused = s.card_now("p1", "k-plan", {"id": "y"})
    assert paused == ps.Result.RATE_LIMITED and paused.code == "paused"
    assert len(script.requests) == 1  # nothing to this pairing, nothing queued
    clock.advance(1)
    assert s.card_now("p1", "k-plan", {"id": "z"}) == ps.Result.SENT
    assert len(script.requests) == 2


@pytest.mark.parametrize("retry, back", [(90, 7200), (99999, 0)])
def test_a_pause_ends_within_max_pause_whatever_the_wall_clock_does(retry, back):
    """The pause is a wall-clock instant: the clock set back two hours (or a
    Retry-After of a day) never makes it last past MAX_PAUSE."""
    s, script, clock, _k = _one(
        [(429, b'{"error":"rate_limited"}', {"Retry-After": str(retry)})]
    )
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    assert s.card_now("p1", "k-plan", {"id": "x"}) == ps.Result.RATE_LIMITED
    clock.advance(-back)
    clock.advance(min(retry, ps.MAX_PAUSE) - 1 if not back else 1)
    assert s.card_now("p1", "k-plan", {"id": "y"}) == (
        ps.Result.SENT if back else ps.Result.RATE_LIMITED
    )
    clock.advance(1)
    assert s.card_now("p1", "k-plan", {"id": "z"}) == ps.Result.SENT


def test_429_pauses_one_pairing_and_not_another():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    kit.pair("p2", now=clock())
    script = kit.Script([(429, b"{}", {"Retry-After": "60"})])
    s = kit.sender(script, clock=clock)
    assert s.card_now("p1", "k-plan", {}) == ps.Result.RATE_LIMITED
    assert s.card_now("p2", "k-plan", {}) == ps.Result.SENT
    assert s.card_now("p1", "k-plan", {}) == ps.Result.RATE_LIMITED
    assert len(script.requests) == 2


@pytest.mark.parametrize(
    "answer, result, retry",
    [
        ((502, b'{"error":"apple"}'), ps.Result.FAILED, ps.PROVE_RETRY),
        ((503, b'{"error":"busy"}', {"Retry-After": "900"}), ps.Result.BUSY, 900),
        ((503, b"plain"), ps.Result.BUSY, ps.PROVE_RETRY),
        ((500, b'{"error":"internal"}'), ps.Result.FAILED, ps.PROVE_RETRY),
        ((408, b'{"error":"timeout"}'), ps.Result.TIMEOUT, ps.PROVE_RETRY),
        ((429, b"{}", {"Retry-After": "1200"}), ps.Result.RATE_LIMITED, 1200),
        ((400, b'{"error":"bad_blob"}'), ps.Result.INVALID, ps.DAILY_TRY),
        ((401, b"{}"), ps.Result.INVALID, ps.DAILY_TRY),
        ((413, b"{}"), ps.Result.INVALID, ps.DAILY_TRY),
        ((302, b""), ps.Result.FAILED, ps.PROVE_RETRY),
        (ConnectionRefusedError("no"), ps.Result.FAILED, ps.PROVE_RETRY),
    ],
)
def test_a_dropped_push_is_never_retried_and_the_proof_waits(answer, result, retry):
    s, script, clock, _k = _one([answer])
    a = s.prove_now("p1")
    assert a == result
    rec = pp.get("p1")
    assert rec.unproven and rec.tried_at == clock() and rec.retry_in == retry
    s.tick()
    assert s.wait_idle()
    assert len(script.requests) == 1  # nothing again before it is due
    clock.advance(retry)
    assert s.prove_now("p1") == ps.Result.SENT


def test_a_card_that_fails_is_not_sent_again():
    s, script, clock, _k = _one([(502, b'{"error":"apple"}')])
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    assert s.card_now("p1", "k-question", {"id": "q"}) == ps.Result.FAILED
    for _ in range(3):
        clock.advance(ps.DAILY_TRY)
        s.tick()
    assert s.wait_idle() and len(script.requests) == 1
    assert pp.get("p1").last_problem == "apple"


def test_the_proving_clear_is_due_at_once_after_pairing_and_at_most_300s_late():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script([(404, b'{"error":"not_registered"}')])
    s = kit.sender(script, clock=clock)
    assert s.tick() == 1 and s.wait_idle()
    assert script.paths == ["/v1/send"]
    # Checked every CHECK_EVERY seconds: a clear due at t goes by t + 60.
    assert ps.CHECK_EVERY <= ps.TRY_LATE
    for _ in range(int(ps.DAILY_TRY // ps.CHECK_EVERY) - 1):
        clock.advance(ps.CHECK_EVERY)
        s.tick()
    assert s.wait_idle() and len(script.requests) == 1
    clock.advance(ps.CHECK_EVERY)
    s.tick()
    assert s.wait_idle() and len(script.requests) == 2


def test_tries_stop_after_30_quiet_days_and_the_word_starts_them_again():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script([(404, b"{}")] * 40)
    s = kit.sender(script, clock=clock)
    for _ in range(40):
        s.tick()
        s.wait_idle()
        clock.advance(ps.DAILY_TRY)
    sent = len(script.requests)
    assert 30 <= sent <= 32  # about one a day, for 30 days
    clock.advance(ps.DAILY_TRY)
    s.tick()
    assert s.wait_idle() and len(script.requests) == sent
    pp.registered("p1", False, now=clock())
    s.word("p1")
    assert s.wait_idle() and len(script.requests) == sent + 1


def test_a_clock_that_steps_back_makes_the_try_due_at_once():
    s, script, clock, _k = _one([(502, b"{}")])
    s.prove_now("p1")
    clock.advance(-5)
    assert s.prove_now("p1") == ps.Result.SENT


def test_a_restart_keeps_a_proof_owed_and_does_not_start_a_day_again():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    s = kit.sender(kit.Script([(410, b"{}")]), clock=clock)
    s.prove_now("p1")
    # The computer restarts: a new process, a new sender, the store re-read.
    pp._CACHE.update(path=None, sig=None, phones={})
    clock.advance(3600)
    script = kit.Script()
    s2 = kit.sender(script, clock=clock)
    assert s2.tick() == 0 and pp.get("p1").gone  # not due: no new day started
    assert s2.card_now("p1", "k-stop", {}) == ps.Result.GONE  # still held
    clock.advance(ps.DAILY_TRY - 3600)
    assert s2.tick() == 1 and s2.wait_idle() and script.paths == ["/v1/send"]


def test_a_long_card_is_shortened_to_fit():
    s, script, clock, k = _one([202])
    card = {"id": "c", "headline": "x" * 5000, "look": "y" * 3000, "session": "s"}
    assert s.card_now("p1", "k-review", card) == ps.Result.SENT
    msg = kit.opened(k, script.requests[0][2])
    assert "look" not in msg["card"] and len(msg["card"]["headline"]) <= 160
    assert msg["card"]["id"] == "c"


def test_a_pairing_without_keys_is_sent_nothing():
    pp.note_version("p9")
    script = kit.Script()
    s = kit.sender(script)
    assert s.card_now("p9", "k-review", {}) == ps.Result.NO_PUSH
    assert s.send_card("k-review", {}) == 0 and script.requests == []


def test_an_unknown_kind_is_a_bug():
    with pytest.raises(ValueError):
        kit.sender(kit.Script()).send_card("k-nope", {})


# --- C. lanes: one call per pairing, a bounded number in all -------------------------


class Held:
    """A transport whose calls wait until released; counts calls in flight."""

    def __init__(self, slow=()):
        self.slow = set(slow)
        self.release = threading.Event()
        self.lock = threading.Lock()
        self.now = {}
        self.total = 0
        self.most = {}
        self.most_total = 0
        self.done = []

    def __call__(self, url, headers, body):
        tok = headers["Authorization"]
        with self.lock:
            self.now[tok] = self.now.get(tok, 0) + 1
            self.total += 1
            self.most[tok] = max(self.most.get(tok, 0), self.now[tok])
            self.most_total = max(self.most_total, self.total)
        try:
            if tok in self.slow or not self.slow:
                self.release.wait(10)
            return 202, {}, b'{"ok":true}'
        finally:
            with self.lock:
                self.now[tok] -= 1
                self.total -= 1
                self.done.append(tok)


def test_one_call_per_pairing_and_a_bounded_number_in_all():
    clock = kit.Clock()
    for i in range(7):
        kit.pair("p%d" % i, now=clock())
        pp.update("p%d" % i, lambda r: setattr(r, "unproven", False))
    t = Held()
    s = kit.sender(t, clock=clock)
    for _ in range(3):
        assert s.send_card("k-review", {"id": "c"}) == 7
    time.sleep(0.3)
    assert t.most_total == ps.MAX_CALLS
    t.release.set()
    assert s.wait_idle(10)
    assert max(t.most.values()) == 1 and len(t.done) == 21


def test_one_slow_phone_never_delays_another():
    clock = kit.Clock()
    _, slow_keys = kit.pair("slow", now=clock())
    kit.pair("fast", now=clock())
    for pid in ("slow", "fast"):
        pp.update(pid, lambda r: setattr(r, "unproven", False))
    t = Held(slow={"Bearer " + slow_keys.sender_token})
    s = kit.sender(t, clock=clock)
    for _ in range(3):
        s.send_card("k-review", {"id": "c"})
    deadline = time.monotonic() + 5
    while t.done.count("Bearer " + pp.get("fast").sender_token) < 3:
        assert time.monotonic() < deadline, "the fast phone waited for the slow one"
        time.sleep(0.01)
    assert "Bearer " + slow_keys.sender_token not in t.done
    t.release.set()
    assert s.wait_idle(10)


def test_what_waits_behind_a_call_is_bounded_and_dropped_beyond():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    pp.update("p1", lambda r: setattr(r, "unproven", False))
    t = Held()
    s = kit.sender(t, clock=clock)
    sent = sum(s.send_card("k-review", {"id": str(i)}) for i in range(20))
    assert sent == 1 + ps.MAX_WAITING
    t.release.set()
    assert s.wait_idle(10) and len(t.done) == 1 + ps.MAX_WAITING


def test_the_timer_thread_sends_a_due_clear_by_itself():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script()
    s = kit.sender(script, clock=clock)
    s.start(every=0.05)
    try:
        deadline = time.monotonic() + 5
        while not script.requests:
            assert time.monotonic() < deadline
            time.sleep(0.02)
    finally:
        s.stop(1.0)
    assert script.paths[0] == "/v1/send" and not pp.get("p1").unproven


def test_the_timer_costs_nothing_without_a_phone(monkeypatch):
    s = kit.sender(kit.Script())
    calls = []
    monkeypatch.setattr(s, "tick", lambda: calls.append(1))
    s.start(every=0.01)
    time.sleep(0.1)
    s.stop(1.0)
    assert calls == [] and s._pool is None  # no thread pool was even made


# --- D. the hooks and switching on ------------------------------------------------------


def test_sign_out_sends_one_unregister_with_the_old_token_and_never_blocks():
    clock = kit.Clock()
    _, k = kit.pair("p1", now=clock())
    t = Held()
    s = kit.sender(t, clock=clock)
    ps.set_sender(s)
    started = time.monotonic()
    pp.delete("p1")  # the real hook
    # The call waits (Held: 10 s); the sign-out not. Half that is room for
    # any runner and still far from a wait.
    assert time.monotonic() - started < 5
    t.release.set()
    assert s.wait_idle(10)
    assert t.done == ["Bearer " + k.sender_token] and pp.get("p1") is None


def test_sign_out_while_off_sends_nothing():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script()
    s = kit.sender(script, clock=clock, switch=kit.Switch(on=False))
    ps.set_sender(s)
    pp.delete("p1")
    assert s.wait_idle() and script.requests == []


def test_the_word_proven_false_sends_the_proving_clear_now():
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script([202])
    s = kit.sender(script, clock=clock)
    ps.set_sender(s)
    s.prove_now("p1")  # proven
    clock.advance(10)
    pp.registered("p1", True, now=clock())
    pp.call_word("p1")  # the real hook: proven true does nothing more
    assert s.wait_idle() and len(script.requests) == 1
    pp.registered("p1", False, now=clock())
    pp.call_word("p1")
    assert s.wait_idle() and len(script.requests) == 2
    assert kit.opened(pp.get("p1").keys(), script.requests[1][2])["kind"] == "clear"


def test_switching_on_makes_every_pairing_due_at_once_and_off_starts_nothing():
    clock = kit.Clock()
    for pid in ("a", "b"):
        kit.pair(pid, now=clock())
    script = kit.Script()
    sw = kit.Switch()
    s = kit.sender(script, clock=clock, switch=sw)
    s.tick()
    assert s.wait_idle() and len(script.requests) == 2
    assert not pp.get("a").unproven
    sw.on = False
    s.switch_changed()
    assert s.wait_idle() and pp.get("a").off_seen
    clock.advance(86400)
    assert s.send_card("k-review", {}) == 0
    s.tick()
    assert s.wait_idle() and len(script.requests) == 2  # nothing while off
    sw.on = True
    # Even across a restart: the mark is on disk.
    pp._CACHE.update(path=None, sig=None, phones={})
    s2 = kit.sender(script, clock=clock, switch=sw)
    s2.tick()
    assert s2.wait_idle() and len(script.requests) == 4
    assert {pp.get(p).off_seen for p in "ab"} == {False}


def test_a_switch_saved_in_this_process_marks_the_pairings():
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    clock = kit.Clock()
    kit.pair("p1", now=clock())
    script = kit.Script()
    s = ps.Sender(script, clock=clock, paired=kit.anyone)
    ps.set_sender(s)
    assert ps.switch_on() is True
    s.tick()
    assert s.wait_idle() and not pp.get("p1").unproven
    settings_store.update_settings(notifications={"app_push": False})
    assert ps.switch_on() is False  # the answer's header: noticed here
    assert s.wait_idle() and pp.get("p1").off_seen
    settings_store.update_settings(notifications={"app_push": True})
    assert ps.switch_on() is True
    assert s.wait_idle() and len(script.requests) == 2  # due at once, sent


# --- F. the status and the test route -----------------------------------------------------

BROWSER = {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"}


def _client():
    from backend.web.server import app

    return TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5000))


def _phone(monkeypatch, pid="p1", name="My iPhone"):
    from backend.web.core import mobile_access as ma

    monkeypatch.setattr(
        ma,
        "list_phones",
        lambda: [{"id": pid, "name": name, "created": 1.0, "last_seen": None}],
    )


def test_status_lists_each_phone_with_one_plain_sentence(monkeypatch):
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    _phone(monkeypatch)
    clock = kit.Clock()
    _, k = kit.pair("p1", now=clock())
    s = ps.Sender(
        kit.Script([(410, b'{"error":"gone"}')]), clock=clock, paired=kit.anyone
    )
    ps.set_sender(s)
    s.card_now("p1", "k-stop", {"id": "x", "headline": "CARD TEXT"})
    r = _client().get("/api/mobile/push", headers=BROWSER)
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["on"] is True and doc["relay_set"] is True and doc["relay_problem"] == ""
    (row,) = doc["phones"]
    assert set(row) == {
        "phone_id",
        "name",
        "push",
        "held",
        "version_message",
        "last_ok_at",
        "last_problem",
    }
    assert row["push"] and row["held"] and row["name"] == "My iPhone"
    assert row["last_problem"] == ps.PROBLEMS["gone"]
    for secret in (
        k.sender_token,
        k.aead_key.hex(),
        pp.get("p1").phone_uid,
        "CARD TEXT",
    ):
        assert secret not in r.text
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "headers",
    [
        {},  # no browser fetch: a script or an agent
        {**BROWSER, "authorization": "Bearer something"},  # the app, the CLI, an agent
        {**BROWSER, "x-mindflock-remote": "1"},  # relayed by another MindFlock
    ],
)
def test_status_and_test_are_for_the_person_at_the_computer(headers):
    c = _client()
    assert c.get("/api/mobile/push", headers=headers).status_code == 403
    assert (
        c.post(
            "/api/mobile/push/test", json={"phone_id": "p1"}, headers=headers
        ).status_code
        == 403
    )


def test_a_phone_or_a_guest_is_refused(monkeypatch):
    from backend.web.addons import notify_app
    from backend.web.core import guests, phone_gate

    monkeypatch.setattr(phone_gate, "is_phone", lambda scope: True)
    assert _client().get("/api/mobile/push", headers=BROWSER).status_code == 403
    monkeypatch.setattr(phone_gate, "is_phone", lambda scope: False)
    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"label": "g"})
    assert _client().get("/api/mobile/push", headers=BROWSER).status_code == 403
    assert notify_app._person_here is not None


def test_the_test_route_sends_one_harmless_note_every_10_seconds(monkeypatch):
    settings_store.update_settings(notifications={"app_push_relay": kit.RELAY})
    _phone(monkeypatch)
    _, k = kit.pair("p1")
    script = kit.Script()
    s = ps.Sender(script, paired=kit.anyone)
    ps.set_sender(s)
    c = _client()
    r = c.post("/api/mobile/push/test", json={"phone_id": "p1"}, headers=BROWSER)
    assert r.status_code == 200 and r.json() == {
        "ok": True,
        "result": "sent",
        "problem": "",
    }
    msg = kit.opened(k, script.requests[0][2])
    assert msg["kind"] == "k-followup" and msg["card"]["test"] is True
    again = c.post("/api/mobile/push/test", json={"phone_id": "p1"}, headers=BROWSER)
    assert again.status_code == 429 and 1 <= int(again.headers["retry-after"]) <= 10
    assert len(script.requests) == 1
    assert (
        c.post(
            "/api/mobile/push/test", json={"phone_id": "nope"}, headers=BROWSER
        ).status_code
        == 404
    )
    assert c.post("/api/mobile/push/test", json={}, headers=BROWSER).status_code == 400


def test_the_test_route_says_why_it_cannot_send(monkeypatch):
    _phone(monkeypatch)
    kit.pair("p1")
    tests = []

    def post(_url, _headers, body):
        # Switching on also sends the proving clear, whenever its lane gets
        # to it: only the test notification meets the refusal.
        if json.loads(body)["kind"] == "clear":
            return 202, {}, b"{}"
        tests.append(body)
        return 502, {}, b'{"error":"apple"}'

    ps.set_sender(ps.Sender(post, paired=kit.anyone))
    c = _client()
    no_relay = c.post("/api/mobile/push/test", json={"phone_id": "p1"}, headers=BROWSER)
    assert no_relay.status_code == 409 and "relay" in no_relay.json()["error"]
    settings_store.update_settings(
        notifications={"app_push_relay": kit.RELAY, "app_push": False}
    )
    off = c.post("/api/mobile/push/test", json={"phone_id": "p1"}, headers=BROWSER)
    assert off.status_code == 409 and "off" in off.json()["error"]
    settings_store.update_settings(notifications={"app_push": True})
    failed = c.post("/api/mobile/push/test", json={"phone_id": "p1"}, headers=BROWSER)
    assert failed.json() == {
        "ok": False,
        "result": "failed",
        "problem": ps.PROBLEMS["apple"],
    }
    assert len(tests) == 1


# --- G. nothing secret leaks ------------------------------------------------------------------


def test_no_key_token_uid_or_card_text_in_any_log_line(caplog, monkeypatch):
    from backend import log

    lines = []

    class Rec:
        def Printf(self, fmt, *args):
            lines.append(fmt % args if args else fmt)

    monkeypatch.setattr(log, "ErrorLog", Rec())
    caplog.set_level(logging.DEBUG)
    clock = kit.Clock()
    rec, k = kit.pair("p1", now=clock())
    uid = pp.get("p1").phone_uid
    secret_card = {"id": "CARD-ID-77", "headline": "SECRET HEADLINE", "look": "LOOK"}
    token = k.sender_token
    answers = [body for body in ANSWERS] + [
        OSError("refused by " + token),
        ValueError(token + k.aead_key.hex()),
        TimeoutError("SECRET HEADLINE"),
    ]
    script = kit.Script(answers)
    s = kit.sender(script, clock=clock)
    texts = []
    for _ in answers:
        pp.update(
            "p1", lambda r: (setattr(r, "gone", False), setattr(r, "quiet_until", None))
        )
        a = s.card_now("p1", "k-review", secret_card, thread="SECRET THREAD")
        texts.append(repr(a) + str(a))
        clock.advance(ps.DAILY_TRY)
        texts.append(repr(s.prove_now("p1")))
    # A card too large even when shortened, and a sign-out's unregister.
    shorter = ps._shorter
    monkeypatch.setattr(ps, "_shorter", lambda card, step: dict(card, pad="z" * 4000))
    texts.append(repr(s.card_now("p1", "k-review", secret_card)))
    monkeypatch.setattr(ps, "_shorter", shorter)
    for bad in (OSError(token), (500, b"{}")):
        script.answers = [bad]
        s.unregister_now(pp.get("p1"))
    texts.append(json.dumps(s.status()))
    texts.append(repr(pp.get("p1")))
    everything = "\n".join(lines + [r.getMessage() for r in caplog.records] + texts)
    assert lines or caplog.records  # the failures were logged
    for secret in (
        token,
        k.aead_key.hex(),
        uid,
        pp.get("p1").private_key.hex(),
        "SECRET HEADLINE",
        "SECRET THREAD",
        "CARD-ID-77",
        "LOOK",
    ):
        assert secret not in everything


# --- the reference and this sender agree, state for state ---------------------------------

RANDOM_ANSWERS = [
    (202, b'{"ok":true}', {}),
    (202, b'{"ok":true}', {}),
    (202, b'{"ok":true}', {}),
    (400, b'{"error":"bad_blob"}', {}),
    (401, b'{"error":"unauthorized"}', {}),
    (404, b'{"error":"not_registered"}', {}),
    (408, b'{"error":"timeout"}', {}),
    (410, b'{"error":"gone"}', {}),
    (413, b'{"error":"too_large"}', {}),
    (429, b'{"error":"rate_limited"}', {"Retry-After": "120"}),
    (429, b'{"error":"rate_limited"}', {"Retry-After": "7"}),
    (500, b'{"error":"internal"}', {}),
    (502, b'{"error":"apple"}', {}),
    (503, b'{"error":"busy"}', {"Retry-After": "2000"}),
    (503, b"Service Unavailable", {}),
]


@pytest.mark.parametrize("seed", range(12))
def test_the_reference_and_this_sender_agree_state_for_state(seed):
    rng = random.Random(seed)
    clock = kit.Clock()
    rec, k = kit.pair("p1", now=clock())
    answers = [rng.choice(RANDOM_ANSWERS) for _ in range(600)]
    theirs = list(answers)
    ref_calls = []

    async def ref_post(url, headers, body):
        ref_calls.append(url)
        status, raw, hdrs = theirs.pop(0)
        return status, hdrs, raw

    switch = {"on": True}
    ref = ref_client.ComputerClient(
        kit.RELAY,
        ref_e2e.PushKeys(aead_key=k.aead_key, sender_token=k.sender_token),
        ref_post,
        lambda: switch["on"],
        clock=clock,
    )
    ref.heard_at = rec.heard_at  # the pairing's moment, as add() keeps it
    script = kit.Script([(s, b, h) for s, b, h in answers])
    mine = kit.sender(script, clock=clock, switch=lambda: (switch["on"], kit.RELAY))

    def state():
        r = pp.get("p1")
        return (r.gone, r.unproven, r.tried_at, r.retry_in, r.heard_at)

    for step in range(150):
        action = rng.choice(
            ["card", "card", "clear", "tick", "word_true", "word_false", "toggle"]
        )
        if action == "card":
            a = run(ref.send_card("k-review", {"id": "c"}))
            b = mine.card_now("p1", "k-review", {"id": "c"})
            assert a.result.value == b.result.value, (step, action)
        elif action == "clear":
            a = run(ref.send_clear("c"))
            b = mine.card_now("p1", "clear", {"id": "c"})
            assert a.result.value == b.result.value, (step, action)
        elif action.startswith("word"):
            proven = action == "word_true"
            run(ref.phone_registered(proven))
            pp.registered("p1", proven, now=clock())
            mine.word("p1")
            assert mine.wait_idle()
        elif action == "toggle":
            switch["on"] = not switch["on"]
            if switch["on"]:
                ref.switched_on()
            mine.reconcile()
        run(ref.tick())
        mine.tick()
        assert mine.wait_idle()
        assert state() == (
            ref.gone,
            ref.unproven,
            ref.tried_at,
            ref.retry_in,
            ref.heard_at,
        ), (step, action)
        assert len(script.requests) == len(ref_calls), (step, action)
        clock.advance(rng.choice([121, 300, 600, 601, 3600, 82800, 82801, 86400 * 3]))
    assert len(ref_calls) > 20


# --- the real transport: no redirect followed, no proxy used ---------------------------------


class _Relay(http.server.BaseHTTPRequestHandler):
    hits: list = []

    def do_POST(self):  # noqa: N802
        type(self).hits.append((self.path, self.headers.get("Authorization")))
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        self.send_response(307)
        self.send_header(
            "Location", "http://127.0.0.1:%d/elsewhere" % self.server.server_port
        )
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


def test_the_real_transport_follows_no_redirect_and_uses_no_proxy(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Relay)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for var in (
            "HTTPS_PROXY",
            "https_proxy",
            "HTTP_PROXY",
            "http_proxy",
            "ALL_PROXY",
        ):
            monkeypatch.setenv(var, "http://127.0.0.1:9")  # nothing listens there
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        base = "http://127.0.0.1:%d" % server.server_port
        clock = kit.Clock()
        kit.pair("p1", now=clock())
        s = ps.Sender(clock=clock, switch=lambda: (True, base), paired=kit.anyone)
        a = s.prove_now("p1")
        assert a == ps.Result.FAILED and a.status == 307
        assert [p for p, _ in _Relay.hits] == ["/v1/send"]  # straight there, once
    finally:
        server.shutdown()
        server.server_close()


# --- the timer's lifespan ----------------------------------------------------------------------


def test_the_timer_starts_with_the_server_but_not_under_pytest_unless_asked(
    monkeypatch,
):
    from backend.web.addons import notify_app

    s = kit.sender(kit.Script())
    ps.set_sender(s)
    addon = notify_app.NotifyAppAddon(None)
    monkeypatch.delenv(notify_app.ENV_TIMER, raising=False)
    run(addon.on_startup(None))
    assert s._timer is None  # under pytest: off
    monkeypatch.setenv(notify_app.ENV_TIMER, "1")
    run(addon.on_startup(None))
    assert s._timer is not None and s._timer.is_alive()
    run(addon.on_shutdown(None))
    assert s._timer is None


def test_nothing_starts_at_import():
    import subprocess

    code = (
        "import threading, backend.web.core.push_sender as ps, "
        "backend.web.core.push_pairs, backend.web.addons.notify_app; "
        "print(sorted(t.name for t in threading.enumerate()), ps._SENDER)"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120
    )
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.strip() == "['MainThread'] None"
