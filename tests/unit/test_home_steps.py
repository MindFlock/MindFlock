"""Home's agent at work, live (routes/home_steps.py, routes/home.py): the
steps read from its transcript, the one line an open reply shows, a second
question waiting its turn, Stop, and an end in words when the agent stops
or never wakes. The transcript is a Claude Code JSONL written here, read by
the real decoder (core.transcript_blocks); never a real agent."""

from __future__ import annotations

import datetime as dt
import json
import time

import pytest

from backend.web.core import home as core
from backend.web.routes import home_steps as hs
from tests.unit.test_dispatch import client  # noqa: F401 — the app
from tests.unit.test_home import home  # noqa: F401 — Home's routes, isolated

AGENT = {"x-mindflock-agent": "home"}


# --------------------------------------------------------------------------- #
# A transcript, as Claude Code writes it
# --------------------------------------------------------------------------- #
class Transcript:
    def __init__(self, path):
        self.path = path
        self.n = 0
        path.write_text("")

    def _put(self, rec, at):
        rec["timestamp"] = (
            dt.datetime.fromtimestamp(at, dt.timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def asked(self, entry_id, words="how is api-auth doing?", at=None, queued=False):
        text = "[Home entry %s · from the person on laptop]\n%s" % (entry_id, words)
        if queued:
            self._put(
                {"type": "queue-operation", "operation": "enqueue", "content": text},
                at or time.time(),
            )
        else:
            self._put(
                {"type": "user", "message": {"role": "user", "content": text}},
                at or time.time(),
            )

    def tool(self, name, args, at=None, error=False):
        self.n += 1
        tid = "toolu_%d" % self.n
        at = at or time.time()
        self._put(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "tool_use", "id": tid, "name": name, "input": args}
                    ],
                },
            },
            at,
        )
        self._put(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": tid,
                            "content": "ok",
                            "is_error": error,
                        }
                    ],
                },
                "toolUseResult": {"ok": True},
            },
            at + 0.1,
        )

    def calls(self, name, args, at=None):
        """A tool call with no result yet: the tool is running."""
        self.n += 1
        self._put(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_%d" % self.n,
                            "name": name,
                            "input": args,
                        }
                    ],
                },
            },
            at or time.time(),
        )

    def says(self, text, at=None):
        self._put(
            {
                "type": "assistant",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": text}],
                },
            },
            at or time.time(),
        )


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "tool,summary,words",
    [
        (
            "mcp__mindflock__read_output",
            '{"title": "api-auth"}',
            "Reading what api-auth last said",
        ),
        ("mcp__mindflock__list_sessions", "{}", "Looking at your sessions"),
        (
            "mcp__mindflock__get_session",
            '{"title": "billing-export"}',
            "Looking at billing-export",
        ),
        (
            "mcp__mindflock__get_diff",
            '{"title": "api-auth", "files": ["a.py"]}',
            "Reading api-auth's changes",
        ),
        (
            "mcp__mindflock__search_sessions",
            "redis queue",
            "Searching sessions for “redis queue”",
        ),
        (
            "mcp__mindflock__home_reply",
            '{"entry": "e1", "text": "All green."}',
            "Sending the answer",
        ),
        ("Read", "/work/acme-api/src/auth/session.py", "Reading session.py"),
        ("Grep", "def refresh_token", "Searching for “def refresh_token”"),
        ("Bash", "git log --oneline -5", "Running git log --oneline -5"),
        ("WebFetch", "https://docs.example.com/guide", "Reading docs.example.com"),
        ("mcp__other__frobnicate_things", "{}", "Using frobnicate things"),
    ],
)
def test_a_tool_call_is_said_in_plain_words(tool, summary, words):
    assert hs.words_for(tool, summary) == words


def test_bookkeeping_says_nothing_and_its_own_words_are_one_quoted_line():
    assert hs.words_for("mcp__mindflock__whoami", "{}") is None
    assert hs.words_for("TodoWrite", "{}") is None
    assert (
        hs.said_words("Let me check its tests. Then the diff.")
        == "“Let me check its tests.”"
    )
    assert len(hs.said_words("x" * 500)) <= hs.WORDS_MAX


def test_steps_merge_without_repeats_and_keep_the_newest():
    a = [{"at": 1, "words": "Looking at your sessions"}]
    got = hs.merged(
        a,
        [
            {"at": 2, "words": "Looking at your sessions"},
            {"at": 3, "words": "Reading x"},
        ],
    )
    assert [s["words"] for s in got] == ["Looking at your sessions", "Reading x"]
    many = [{"at": i, "words": "w%d" % i} for i in range(100)]
    assert (
        len(hs.merged([], many)) == hs.STEPS_MAX
        and hs.merged([], many)[-1]["words"] == "w99"
    )


# --------------------------------------------------------------------------- #
# The reader: one cursor, each block to the question being worked on
# --------------------------------------------------------------------------- #
def _reader(t):
    from backend.web.core import transcript_blocks as tb

    return hs.Reader(
        lambda: (str(t.path), "claude"), lambda p, k, a, m: tb.read_blocks(p, k, a, m)
    )


def test_the_reader_gives_each_question_its_own_steps_even_when_one_queues(tmp_path):
    t = Transcript(tmp_path / "t.jsonl")
    t.says("something from an older conversation")
    r = _reader(t)
    t.asked("e1")
    t.tool("mcp__mindflock__read_output", {"title": "api-auth"})
    got = r.look(["e1", "e2"])
    assert got["e1"]["found"] and got["e1"]["last"] == "tool_result"
    assert [s["words"] for s in got["e1"]["steps"]] == [
        "Reading what api-auth last said"
    ]
    assert got["e2"]["found"] is False and got["e2"]["steps"] == []
    # e2 typed while e1 runs: queued; e1's steps go on, e2 waits its turn.
    t.asked("e2", "and billing?", queued=True)
    t.says("Let me check its tests.")
    t.calls("Bash", {"command": "pytest -q tests/auth"})
    got = r.look(["e1", "e2"])
    assert [s["words"] for s in got["e1"]["steps"]] == [
        "“Let me check its tests.”",
        "Running pytest -q tests/auth",
    ]
    assert got["e1"]["last"] == "tool_call" and got["e2"]["found"] is False
    # e1 answered: what follows is e2's.
    t.tool("mcp__mindflock__home_reply", {"entry": "e1", "text": "api-auth is green."})
    t.tool("mcp__mindflock__get_session", {"title": "billing-export"})
    got = r.look(["e1", "e2"])
    assert got["e1"]["answered"] and [s["words"] for s in got["e1"]["steps"]] == [
        "Sending the answer"
    ]
    assert got["e2"]["found"] and [s["words"] for s in got["e2"]["steps"]] == [
        "Looking at billing-export"
    ]


def test_the_reader_reads_only_what_is_new_and_at_most_the_tail_first(tmp_path):
    t = Transcript(tmp_path / "t.jsonl")
    with open(t.path, "a") as f:
        f.write(("x" * 1000 + "\n") * 1200)  # 1.2 MB of an old conversation
    seen = []
    from backend.web.core import transcript_blocks as tb

    def read(p, k, after, most):
        seen.append(after)
        return tb.read_blocks(p, k, after, most)

    r = hs.Reader(lambda: (str(t.path), "claude"), read)
    size = t.path.stat().st_size
    r.look(["e1"])
    assert seen[-1] >= size - hs.TAIL_BYTES
    t.asked("e1")
    r.look(["e1"])
    assert seen[-1] >= size  # from where it stopped, not from the start


def test_no_transcript_means_no_steps_and_says_so(tmp_path):
    r = hs.Reader(lambda: (None, ""), lambda *a: {"blocks": []})
    got = r.look(["e1"])
    assert got["e1"]["readable"] is False and got["e1"]["steps"] == []


# --------------------------------------------------------------------------- #
# The routes: the live line, the answer keeps its steps, Stop, the ends
# --------------------------------------------------------------------------- #
def _ask(c, words="how is api-auth doing?"):
    r = c.post("/api/home/say", json={"text": words, "mode": "ask"})
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    core.set_reply_state(e["id"], "answering")
    return e["id"]


@pytest.fixture
def live(home, tmp_path, monkeypatch):  # noqa: F811
    rt = home.home_rt
    t = Transcript(tmp_path / "agent.jsonl")
    monkeypatch.setattr(rt, "_agent_transcript", lambda: (str(t.path), "claude"))
    from backend.web.core import transcript_blocks as tb

    monkeypatch.setattr(
        rt,
        "_STEPS",
        hs.Reader(
            lambda: (str(t.path), "claude"),
            lambda p, k, a, m: tb.read_blocks(p, k, a, m),
        ),
    )
    monkeypatch.setattr(rt, "_SEEN", {})
    monkeypatch.setattr(rt, "_ASKED", {"at": 0.0})
    pressed = []
    monkeypatch.setattr(rt, "_stop_agent", lambda: pressed.append(1) or True)
    home.agent.update(state="working")
    home.t, home.pressed = t, pressed
    return home


def _reply(c, entry_id):
    return core.get(entry_id)["reply"]


def test_an_open_reply_shows_what_the_agent_is_doing_from_its_transcript(live):
    rt = live.home_rt
    e1 = _ask(live)
    rt._watch_replies()
    assert _reply(live, e1)["now"] == "Handing it to Home's agent"
    live.t.asked(e1)
    rt._watch_replies()
    assert _reply(live, e1)["now"] == "Reading your question"
    live.t.calls("mcp__mindflock__read_output", {"title": "api-auth"})
    rt._watch_replies()
    r = _reply(live, e1)
    assert r["now"] == "Reading what api-auth last said"
    assert [s["words"] for s in r["steps"]] == ["Reading what api-auth last said"]
    assert r["since"] and r["state"] == "answering"
    live.t.tool("mcp__mindflock__list_sessions", {})
    rt._watch_replies()
    assert _reply(live, e1)["now"] == "Putting it together"
    # The page gets it as it is (the view carries the reply whole).
    got = live.get("/api/home").json()["entries"]
    view = next(x for x in got if x["id"] == e1)
    assert view["reply"]["steps"][-1]["words"] == "Looking at your sessions"


def test_the_answer_keeps_how_it_got_there(live):
    rt = live.home_rt
    e1 = _ask(live)
    # Asked 12 s ago: "since" is the question's own time.
    core.change(e1, lambda e: e.update(at=e["at"] - 12))
    rt._watch_replies()
    live.t.asked(e1)
    live.t.tool("mcp__mindflock__read_output", {"title": "api-auth"})
    live.t.calls(
        "mcp__mindflock__home_reply", {"entry": e1, "text": "api-auth is green."}
    )
    r = live.post(
        "/api/home/reply",
        json={"entry": e1, "text": "api-auth is green."},
        headers=AGENT,
    )
    assert r.status_code == 200, r.text
    rep = r.json()["entry"]["reply"]
    assert rep["state"] == "done" and rep["text"] == "api-auth is green."
    assert [s["words"] for s in rep["steps"]] == [
        "Reading what api-auth last said",
        "Sending the answer",
    ]
    assert rep["took"] >= 11


def test_a_second_question_waits_visibly_behind_the_first(live):
    rt = live.home_rt
    e1 = _ask(live)
    e2 = _ask(live, "and billing-export?")
    live.t.asked(e1)
    live.t.calls("mcp__mindflock__read_output", {"title": "api-auth"})
    live.t.asked(e2, "and billing-export?", queued=True)
    rt._watch_replies()
    assert _reply(live, e1)["queued"] is False
    assert _reply(live, e2)["queued"] is True
    assert _reply(live, e2)["now"] == "Next, once the answer above is sent"


def test_stop_presses_esc_only_for_the_question_it_is_on(live):
    rt = live.home_rt
    e1 = _ask(live)
    e2 = _ask(live, "and billing-export?")
    live.t.asked(e1)
    live.t.asked(e2, "and billing-export?", queued=True)
    rt._watch_replies()
    # The waiting one: it just stops; Esc would end the answer before it.
    r = live.post("/api/home/stop", json={"entry": e2})
    assert r.status_code == 200 and r.json()["stopped"] is True
    assert live.pressed == []
    rep = r.json()["entry"]["reply"]
    assert (
        rep["state"] == "failed"
        and rep["stopped"] is True
        and rep["text"].startswith("Stopped.")
    )
    # The one it is on: Esc in its terminal.
    assert live.post("/api/home/stop", json={"entry": e1}).json()["stopped"] is True
    assert live.pressed == [1]
    # An answer after Stop is refused: the person said it needs none.
    r = live.post("/api/home/reply", json={"entry": e1, "text": "late"}, headers=AGENT)
    assert r.status_code == 409 and r.json()["code"] == "stopped"
    assert _reply(live, e1)["text"].startswith("Stopped.")


def test_stop_is_the_persons_never_an_agents(live):
    e1 = _ask(live)
    r = live.post("/api/home/stop", json={"entry": e1}, headers=AGENT)
    assert r.status_code == 403 and live.pressed == []


def test_an_agent_killed_mid_answer_ends_in_words(live):
    rt = live.home_rt
    e1 = _ask(live)
    live.t.asked(e1)
    rt._watch_replies()
    live.agent.update(state="asleep")
    now = time.time()
    rt._watch_replies(now=now)
    assert _reply(live, e1)["state"] == "answering"  # a blink is not an end
    rt._watch_replies(now=now + rt.GONE_AFTER_S + 1)
    r = _reply(live, e1)
    assert (
        r["state"] == "failed"
        and "terminal closed" in r["text"]
        and "Ask again" in r["text"]
    )
    assert r["now"] is None


def test_a_wake_that_never_comes_ends_in_words(live):
    rt = live.home_rt
    e1 = _ask(live)
    core.set_reply_state(e1, "waking")
    live.agent.update(state="waking")
    now = time.time()
    rt._watch_replies(now=now)
    assert _reply(live, e1)["now"] == "Waking Home's agent…"
    rt._watch_replies(now=now + rt.WAKE_GIVE_UP_S + 1)
    r = _reply(live, e1)
    assert r["state"] == "failed" and "did not wake" in r["text"]


def test_an_agent_that_goes_quiet_without_answering_ends_in_words(live):
    rt = live.home_rt
    e1 = _ask(live)
    live.t.asked(e1)
    live.t.tool("mcp__mindflock__list_sessions", {})
    rt._watch_replies()
    live.agent.update(state="idle")
    rt._watch_replies(now=time.time() + rt.QUIET_AFTER_S + 2)
    r = _reply(live, e1)
    assert r["state"] == "failed" and "without answering here" in r["text"]


def test_an_agent_stuck_at_a_menu_in_its_terminal_says_so_steadily(live):
    """Seen with the real CLI at its sign-in menu: its state blinks between
    asking and idle; the line holds, says what to do, and the page offers
    its pane."""
    rt = live.home_rt
    e1 = _ask(live)
    now = time.time()
    seen = []
    for i, st in enumerate(["asks", "idle", "asks", "idle", "working", "asks", "idle"]):
        live.agent.update(state=st)
        rt._watch_replies(now=now + i * 3)
        r = _reply(live, e1)
        seen.append((r["now"], r["agent_asks"]))
    assert set(seen) == {(rt.STUCK_LINE, True)}
    assert "open Home's agent" in rt.STUCK_LINE
    # Once it has the question, a question in its terminal is about it.
    live.t.asked(e1)
    live.agent.update(state="asks")
    rt._watch_replies(now=now + 30)
    assert _reply(live, e1)["now"] == rt.ASKS_LINE
    # Past the hold, idle again: the menu is gone.
    live.agent.update(state="working")
    live.t.calls("mcp__mindflock__list_sessions", {})
    rt._watch_replies(now=now + 30 + rt.ASKS_HOLD_S + 1)
    r = _reply(live, e1)
    assert r["now"] == "Looking at your sessions" and r["agent_asks"] is False


def test_nothing_is_read_while_no_reply_is_open(live, monkeypatch):
    rt = live.home_rt
    looked = []
    monkeypatch.setattr(rt._STEPS, "look", lambda ids: looked.append(ids) or {})
    assert rt._watch_replies() == []
    assert looked == []


def test_stop_on_another_computer_goes_to_homes_and_says_when_it_is_off(
    live, monkeypatch
):
    rt = live.home_rt
    e1 = _ask(live)
    sent = []

    class Elsewhere:
        reachable = True

        def is_home(self):
            return False

        def home_device(self):
            return (
                {"key": "mac-mini", "reachable": self.reachable}
                if self.reachable
                else None
            )

        async def _post(self, dev, path, payload, timeout):
            sent.append((dev["key"], path, payload))
            return 200, {"entry": core.get(e1), "stopped": True}

    link = Elsewhere()
    monkeypatch.setattr(rt, "_link", lambda: link)
    r = live.post("/api/home/stop", json={"entry": e1})
    assert r.status_code == 200 and sent == [
        ("mac-mini", "/api/home/stop", {"entry": e1})
    ]
    assert live.pressed == []  # Esc is pressed on home's computer, not here
    link.reachable = False
    r = live.post("/api/home/stop", json={"entry": e1})
    assert r.status_code == 503 and r.json()["code"] == "computer_off"
    assert "Home's computer is off" in r.json()["error"]
