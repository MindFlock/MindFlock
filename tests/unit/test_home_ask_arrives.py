"""A question for Home's agent arrives, and its reply always ends
(routes/home.py "A question for Home's agent arrives"). The owner, 22:37:
asked with Home's agent asleep, its CLI started, its terminal showed an
empty prompt and no question, and the entry said "answering" for good.

Now: a question typed and not in the agent's transcript is given once more
when its input box is drawn (Enter alone when it sits there unsent), then
ended in words; "answering" always ends; one left open from before a
restart is settled at the first look. The transcript is a Claude Code JSONL
written here and read by the real decoder; the agent's screen and keys are
stand-ins. Never a real agent."""

from __future__ import annotations

import datetime as dt
import json
import time

import pytest

from backend.web.core import home as core
from backend.web.core import home_agent as ha
from backend.web.routes import home as _rt
from backend.web.routes import home_steps as hs
from tests.unit.test_dispatch import client  # noqa: F401 — the app
from tests.unit.test_home import home  # noqa: F401 — Home's routes, isolated

AGENT = {"x-mindflock-agent": "home"}
#: The real follower (the fixture replaces it with nothing).
REAL_FOLLOW = _rt._follow


class Transcript:
    """Home's agent's transcript, as Claude Code writes it."""

    def __init__(self, path):
        self.path = path

    def _put(self, rec):
        rec["timestamp"] = (
            dt.datetime.fromtimestamp(time.time(), dt.timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def begin(self):
        self.path.write_text("")

    def asked(self, entry_id, queued=False):
        text = "[Home entry %s · from the person on laptop]\nhow is api-auth doing?" % (
            entry_id
        )
        if queued:
            self._put(
                {"type": "queue-operation", "operation": "enqueue", "content": text}
            )
        else:
            self._put({"type": "user", "message": {"role": "user", "content": text}})

    def calls(self, name, args):
        self._put(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "tool_use", "id": "t1", "name": name, "input": args}
                    ],
                },
            }
        )


@pytest.fixture
def ask(home, tmp_path, monkeypatch):  # noqa: F811
    """Home's routes with a transcript of their own, a screen whose input box
    the test draws, and the keys typed into Home's agent recorded."""
    rt = home.home_rt
    t = Transcript(tmp_path / "agent.jsonl")
    where = {"path": None}  # None: no transcript yet (a fresh conversation)
    monkeypatch.setattr(
        rt,
        "_agent_transcript",
        lambda: ((where["path"], "claude") if where["path"] else (None, "")),
    )
    fresh = {"v": True}
    monkeypatch.setattr(
        rt, "_transcript_fresh", lambda: fresh["v"] and not where["path"]
    )
    from backend.web.core import transcript_blocks as tb

    monkeypatch.setattr(
        rt,
        "_STEPS",
        hs.Reader(
            lambda: rt._agent_transcript(),
            lambda p, k, a, m: tb.read_blocks(p, k, a, m),
        ),
    )
    box = {"v": "ready"}
    monkeypatch.setattr(rt, "_agent_box", lambda text: box["v"])
    home.agent.update(state="idle")

    def written():
        where["path"] = str(t.path)
        if not t.path.exists():
            t.begin()
        return t

    home.t, home.written, home.box, home.fresh, home.where = (
        t,
        written,
        box,
        fresh,
        where,
    )
    return home


def _asked(c, words="how is api-auth doing?"):
    """An Ask Home question, typed into the agent (its reply "answering")."""
    r = c.post("/api/home/say", json={"text": words, "mode": "ask"})
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    core.set_reply_state(e["id"], "answering")
    return e["id"]


def _reply(entry_id):
    return core.get(entry_id)["reply"]


def _ticks(rt, start, seconds, step=1.0):
    n = 0.0
    while n <= seconds:
        rt._watch_replies(now=start + n)
        n += step


# --------------------------------------------------------------------------- #
# The owner's fault: a question typed while its agent woke, lost
# --------------------------------------------------------------------------- #
def test_asked_asleep_its_cli_slow_to_draw_its_prompt_the_question_is_typed_once_more(
    ask, monkeypatch
):
    """The real ask(): asleep → woken → its state says idle before the CLI
    drew its prompt → typed into nothing. Its input box takes a while to
    draw: nothing is typed again meanwhile. Once it is drawn the question
    goes in once more, arrives, and the answer lands."""
    rt = ask.home_rt
    typed_by_ask = []
    monkeypatch.setattr(ha, "_enabled", lambda: True)
    monkeypatch.setattr(ha, "_running", lambda: False)
    monkeypatch.setattr(ha, "_start", lambda: None)
    monkeypatch.setattr(ha, "_activity", lambda: "idle")  # too early: no prompt yet
    monkeypatch.setattr(ha, "_type", lambda text: typed_by_ask.append(text) or True)
    # A CLI whose box no sign can read: the ready gate goes on its state
    # alone (core.home_agent._wait_ready), so this first typing is lost.
    monkeypatch.setattr(ha, "_box", lambda: "unknown")
    r = ask.post(
        "/api/home/say", json={"text": "how is api-auth doing?", "mode": "ask"}
    )
    e1 = r.json()["entry"]["id"]
    ha.ask(core.get(e1), background=False)
    assert len(typed_by_ask) == 1 and _reply(e1)["state"] == "answering"
    # Lost: no transcript, the box not drawn yet (a slow first draw).
    ask.box["v"] = "busy"
    now = time.time()
    _ticks(rt, now, 20)
    assert ask.typed == [] and _reply(e1)["state"] == "answering"
    ask.box["v"] = "ready"
    _ticks(rt, now + 21, 2)
    assert ask.typed == [(e1, False)]  # once, whole
    _ticks(rt, now + 24, 5)
    assert ask.typed == [(e1, False)]  # never a third
    ask.written().asked(e1)  # it arrived
    ask.agent.update(state="working")
    _ticks(rt, now + 30, 60)
    assert _reply(e1)["state"] == "answering" and ask.typed == [(e1, False)]
    r = ask.post(
        "/api/home/reply",
        json={"entry": e1, "text": "api-auth is green."},
        headers=AGENT,
    )
    assert r.status_code == 200 and _reply(e1)["state"] == "done"


def test_a_box_never_seen_drawn_is_typed_again_late_never_dropped(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.box["v"] = "unknown"
    now = time.time()
    _ticks(rt, now, rt.READY_GRACE_S - 2)
    assert ask.typed == []
    _ticks(rt, now + rt.READY_GRACE_S, 1)
    assert ask.typed == [(e1, False)]


def test_a_question_sitting_unsent_in_its_box_gets_its_enter_not_a_second_copy(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.box["v"] = "holds"
    _ticks(rt, time.time(), 10)
    assert ask.typed == [(e1, True)]


def test_not_taken_even_typed_twice_ends_in_words_with_what_to_do(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    now = time.time()
    _ticks(rt, now, 10)
    assert ask.typed == [(e1, False)]
    _ticks(rt, now + 11, rt.RETRY_GIVE_UP_S + 2)
    r = _reply(e1)
    assert r["state"] == "failed"
    assert r["text"] == (
        "Home's agent did not take the question, typed twice. Open it to see why, or ask again."
    )
    assert ask.typed == [(e1, False)]


# --------------------------------------------------------------------------- #
# Never typed twice when it did arrive
# --------------------------------------------------------------------------- #
def test_a_question_in_its_transcript_is_never_typed_again(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.written().asked(e1)
    _ticks(rt, time.time(), 20)
    assert ask.typed == []


def test_a_question_queued_behind_another_counts_as_arrived(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    t = ask.written()
    t.asked(e1)
    e2 = _asked(ask, "and billing-export?")
    t.asked(e2, queued=True)
    ask.agent.update(state="idle")
    _ticks(rt, time.time(), 12)
    assert ask.typed == []


def test_nothing_is_typed_again_while_the_agent_works_or_a_question_is_ahead(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    t = ask.written()
    ask.agent.update(state="working")
    _ticks(rt, time.time(), 40)
    assert ask.typed == []
    t.asked(e1)
    _asked(ask, "and billing-export?")  # behind e1, not in the transcript yet
    ask.agent.update(state="idle")
    _ticks(rt, time.time(), 12)
    assert ask.typed == []


def test_an_agent_whose_transcript_cannot_be_read_is_never_typed_into_twice(ask):
    """No proof it did not arrive: a second copy could run it twice. It
    still ends."""
    rt = ask.home_rt
    ask.fresh["v"] = False  # neither a transcript nor a fresh conversation
    e1 = _asked(ask)
    now = time.time()
    _ticks(rt, now, rt.UNREAD_QUIET_S - 5, step=5)
    assert ask.typed == [] and _reply(e1)["state"] == "answering"
    _ticks(rt, now + rt.UNREAD_QUIET_S + 1, 5, step=5)
    r = _reply(e1)
    assert ask.typed == [] and r["state"] == "failed"
    assert (
        r["text"]
        == "Home's agent did not answer. Open it to read what it wrote, or ask again."
    )


# --------------------------------------------------------------------------- #
# "answering" always ends
# --------------------------------------------------------------------------- #
def test_the_agent_killed_mid_answer_ends_in_words(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    t = ask.written()
    t.asked(e1)
    t.calls("mcp__mindflock__list_sessions", {})
    ask.agent.update(state="working")
    now = time.time()
    rt._watch_replies(now=now)
    ask.agent.update(state="asleep")  # its terminal gone
    rt._watch_replies(now=now + 1)
    assert _reply(e1)["state"] == "answering"  # a blink is not an end
    rt._watch_replies(now=now + 1 + rt.GONE_AFTER_S)
    r = _reply(e1)
    assert r["state"] == "failed"
    assert r["text"] == (
        "Home's agent stopped before it answered: its terminal closed. "
        "Ask again; it starts by itself."
    )
    # An answer that comes anyway still lands.
    ok = ask.post("/api/home/reply", json={"entry": e1, "text": "late"}, headers=AGENT)
    assert ok.status_code == 200 and _reply(e1)["text"] == "late"


def test_turned_off_mid_answer_says_where_to_turn_it_on(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.agent.update(state="off")
    now = time.time()
    rt._watch_replies(now=now)
    rt._watch_replies(now=now + rt.GONE_AFTER_S + 1)
    assert "Turn it on in Settings › Agents" in _reply(e1)["text"]


def test_taken_then_quiet_without_an_answer_ends(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.written().asked(e1)
    now = time.time()
    _ticks(rt, now, rt.QUIET_AFTER_S - 3)
    assert _reply(e1)["state"] == "answering"
    _ticks(rt, now + rt.QUIET_AFTER_S + 2, 2)
    r = _reply(e1)
    assert r["state"] == "failed"
    assert r["text"] == (
        "Home's agent stopped without answering here. Open it to read what it wrote, or ask again."
    )


def test_a_wake_that_never_comes_ends(ask):
    rt = ask.home_rt
    r = ask.post(
        "/api/home/say", json={"text": "how is api-auth doing?", "mode": "ask"}
    )
    e1 = r.json()["entry"]["id"]
    core.set_reply_state(e1, "waking")
    at = core.get(e1)["at"]
    rt._watch_replies(now=at + rt.WAKE_GIVE_UP_S - 1)
    assert _reply(e1)["state"] == "waking"
    rt._watch_replies(now=at + rt.WAKE_GIVE_UP_S + 1)
    r = _reply(e1)
    assert r["state"] == "failed" and r["text"].startswith(
        "Home's agent did not wake in "
    )
    assert r["text"].endswith("Open it to see why, or ask again.")


def test_still_working_after_the_cap_ends(ask):
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.written().asked(e1)
    ask.agent.update(state="working")
    at = core.get(e1)["at"]
    rt._watch_replies(now=at + rt.ANSWER_CAP_S - 1)
    assert _reply(e1)["state"] == "answering"
    rt._watch_replies(now=at + rt.ANSWER_CAP_S + 1)
    assert _reply(e1)["text"] == (
        "Home's agent did not answer in 15 minutes. Open it to see what it is doing, or ask again."
    )


def test_a_reply_left_open_before_a_restart_is_settled_at_the_first_look(
    ask, monkeypatch
):
    """The owner's 21:54 question still said "answering": the first read of
    the thread after a start ends it."""
    rt = ask.home_rt
    e1 = _asked(ask)
    e2 = _asked(ask, "and billing-export?")
    ask.written().asked(e2)
    ask.agent.update(state="working")  # on e2: it lives on across the restart
    monkeypatch.setattr(rt, "_BOOT", time.time() + 1)
    got = {e["id"]: e for e in ask.get("/api/home").json()["entries"]}
    assert got[e1]["reply"]["state"] == "failed"
    assert got[e1]["reply"]["text"] == (
        "Home's agent did not answer this before MindFlock restarted. Ask again."
    )
    assert got[e2]["reply"]["state"] == "answering"


def test_the_follower_looks_with_no_page_open_and_stops_when_none_is_open(
    ask, monkeypatch
):
    rt = ask.home_rt
    monkeypatch.setattr(rt, "FOLLOW_TICK_S", 0.02)
    monkeypatch.setattr(rt, "_FOLLOWER", {"t": None})
    looks = []
    monkeypatch.setattr(rt, "_watch_replies", lambda now=None: looks.append(1) or [])
    state = {"open": True}
    monkeypatch.setattr(
        rt._home,
        "all_entries",
        lambda: [
            {"id": "h1", "reply": {"state": "answering" if state["open"] else "done"}}
        ],
    )
    REAL_FOLLOW()
    first = rt._FOLLOWER["t"]
    REAL_FOLLOW()  # one follower at a time
    assert rt._FOLLOWER["t"] is first
    deadline = time.time() + 5
    while len(looks) < 3 and time.time() < deadline:
        time.sleep(0.02)
    assert len(looks) >= 3 and first.is_alive()
    state["open"] = False
    first.join(timeout=2)
    assert not first.is_alive()


def test_not_at_its_prompt_it_is_never_typed_into_and_ends_in_words(ask):
    """A sign-in or a menu on its screen: Enter there picks a row."""
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.box["v"] = "busy"
    now = time.time()
    _ticks(rt, now, rt.READY_GRACE_S - 2)
    assert ask.typed == [] and _reply(e1)["state"] == "answering"
    _ticks(rt, now + rt.READY_GRACE_S, 1)
    r = _reply(e1)
    assert ask.typed == [] and r["state"] == "failed"
    assert r["text"] == ha.NOT_AT_PROMPT


def test_a_persons_own_words_in_its_box_are_never_typed_into_or_sent(ask):
    """Someone writing in Home's agent's terminal: no Enter (it would send
    their half-written words), no second copy on the end of them."""
    rt = ask.home_rt
    e1 = _asked(ask)
    ask.box["v"] = "draft"
    _ticks(rt, time.time(), rt.READY_GRACE_S + 5)
    assert ask.typed == [] and _reply(e1)["state"] == "answering"
