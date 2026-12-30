"""``GET /api/instances/{title}/dialog`` and ``/answer``'s ``dialog_id`` / ``by``.

The UI's in-place answer buttons read the dialog an agent is blocked on as
data, then post the chosen key with the dialog's id: a click meant for one
prompt must never answer the next. tmux is stubbed at the seam
(``proc.run_capped``) with a screen the test controls; the providers are the
real ones, so the golden screens go through their own parsers.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.providers import dialogs
from backend.web import server
from backend.web.core import agent_io
from backend.web.server import app
from backend.web.core import proc

client = TestClient(app)
DATA = Path(__file__).parent / "data" / "dialogs"


def _screen(name: str) -> str:
    return (DATA / ("%s.screen.txt" % name)).read_text(encoding="utf-8")


class _Inst:
    def __init__(self, title, program="claude"):
        self.Title = title
        self.Program = program

    def GetWorktreePath(self):  # noqa: N802
        return "/tmp/wt"


class _Tmux:
    def __init__(self):
        self.calls: list = []
        self.alive = True
        self.screen = _screen("claude_bash")
        self.capture_rc = 0
        # What ``-S -<n>`` returns: the scrollback above the screen plus the
        # screen. None = the same as the screen (nothing scrolled off).
        self.with_back = None

    def __call__(self, args, *, timeout, **kw):
        self.calls.append(list(args))
        sub = args[1]
        if sub == "has-session":
            return subprocess.CompletedProcess(args, 0 if self.alive else 1)
        if sub == "capture-pane":
            out = self.screen
            if "-S" in args and self.with_back is not None:
                out = self.with_back
            return subprocess.CompletedProcess(
                args, self.capture_rc, out, "boom" if self.capture_rc else ""
            )
        if sub == "send-keys":
            return subprocess.CompletedProcess(args, 0)
        raise AssertionError("unexpected tmux call %r" % (args,))

    def sends(self):
        return [c[4:] for c in self.calls if c[1] == "send-keys"]


@pytest.fixture
def env(monkeypatch):
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    tm = _Tmux()
    monkeypatch.setattr(server, "_run_capped", tm)
    monkeypatch.setattr(proc, "run_capped", tm)
    monkeypatch.setattr(server, "_live_session_name", lambda n: n if tm.alive else None)
    monkeypatch.setattr(agent_io.time, "sleep", lambda s: None)
    monkeypatch.setattr(server, "_budget_locked", lambda t: False)
    state = SimpleNamespace(activity="clarify", cached="idle")
    monkeypatch.setattr(server, "_agent_activity", lambda i, t: state.activity)
    monkeypatch.setattr(server, "_agent_activity_cached", lambda i, t: state.cached)
    human: list = []
    monkeypatch.setattr(server, "_note_human_input", human.append)
    instances["w"] = _Inst("w")
    instances["cx"] = _Inst("cx", program="codex")
    instances["aid"] = _Inst("aid", program="aider")
    return SimpleNamespace(tm=tm, state=state, human=human)


def _dialog(title="w"):
    return client.get("/api/instances/%s/dialog" % title)


# --------------------------------------------------------------------------- #
# GET /dialog                                                                  #
# --------------------------------------------------------------------------- #
def test_dialog_parsed_claude_bash(env):
    r = _dialog()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["parsed"] is True
    assert body["question"] == (
        "Bash command — Add redis as a dependency. Do you want to proceed?"
    )
    assert body["command"] == "uv add redis"
    assert [(o["key"], o["kind"]) for o in body["options"]] == [
        ("1", "yes"),
        ("2", "always"),
        ("3", "no"),
    ]
    screen = _screen("claude_bash")
    want = dialogs.dialog_id(dialogs.parse_claude(screen), screen)
    assert body["id"] == want
    assert set(body) == {
        "id",
        "kind",
        "parsed",
        "question",
        "command",
        "options",
        "seq",
        "answer",
    }
    assert body["kind"] == "dialog" and isinstance(body["seq"], int)
    # The one answer block's model rides along (core.answer_block).
    assert body["answer"]["shape"] == "permission"
    assert body["answer"]["what"] == {"command": "uv add redis"}


def test_dialog_codex_uses_the_codex_parser(env):
    env.tm.screen = _screen("codex_exec")
    body = _dialog("cx").json()
    assert body["parsed"] is True and body["command"] == "uv add redis"
    assert body["options"][0]["label"] == "Yes, just this once"


def _cut_top(screen: str) -> str:
    """The screen of a short pane: the dialog's rule and heading scrolled off."""
    lines = screen.splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.strip().startswith("Do you want"))
    return "\n".join(lines[i:]) + "\n"


def test_a_dialog_whose_top_scrolled_off_is_read_from_the_scrollback(env):
    full = _screen("claude_bash")
    env.tm.screen, env.tm.with_back = _cut_top(full), full
    body = _dialog("w").json()
    assert body["parsed"] is True
    assert body["command"] == "uv add redis"
    assert [o["key"] for o in body["options"]] == ["1", "2", "3"]
    assert any("-S" in c for c in env.tm.calls if c[1] == "capture-pane")


def test_an_old_dialog_in_the_scrollback_is_never_read_as_the_current_one(env):
    # The screen shows no options (the dialog was answered); an older dialog
    # sits in the scrollback. It must not come back as the current one.
    full = _screen("claude_bash")
    env.tm.screen = "● Added redis.\n\n❯ \n"
    env.tm.with_back = full + "● Added redis.\n\n❯ \n"
    r = _dialog("w")
    assert r.status_code != 200 or r.json().get("parsed") is not True
    assert not any("-S" in c for c in env.tm.calls if c[1] == "capture-pane")


_ASK = """● Two ways to go here.

────────────────────────────────────────────────────────────
 ☐ Database

Which database should the dashboard stats use?

❯ 1. Postgres
     what the API uses
  2. SQLite
     one file
  3. Redis
     fast, not durable
  4. Type something.
────────────────────────────────────────────────────────────
  5. Chat about this

Enter to select · ↑/↓ to navigate · Esc to cancel
"""


@pytest.mark.parametrize("rows", range(5, 18))
def test_a_question_reads_the_same_however_short_its_tile_is(env, rows):
    # A tile ten rows high scrolls the question AND its first option off.
    env.tm.with_back = _ASK
    env.tm.screen = "\n".join(_ASK.splitlines()[-rows:]) + "\n"
    body = _dialog("w").json()
    if rows < 7:  # no real option is left on the screen to check against
        assert body["parsed"] is False
        return
    assert body["parsed"] is True, env.tm.screen
    assert body["question"] == "Which database should the dashboard stats use?"
    assert [o["label"] for o in body["options"]][:3] == ["Postgres", "SQLite", "Redis"]


@pytest.mark.parametrize(
    "screen",
    [
        # The tail of ANOTHER question, under the same numbers.
        "  2. MySQL\n     one file\n  3. Redis\n     fast\n\nEsc to cancel\n",
        # Answered: the reply lists the same choices again.
        "  2. SQLite\n  3. Redis\n\nI picked Postgres.\n\n────────\n❯ \n────────\n",
    ],
)
def test_a_short_tile_never_brings_back_an_older_question(env, screen):
    env.tm.screen, env.tm.with_back = screen, _ASK + screen
    r = _dialog("w")
    assert r.status_code != 200 or r.json()["parsed"] is not True, r.text


def test_dialog_unparsed_falls_back_to_the_question_line(env):
    env.tm.screen = "Some CLI\nOverwrite config.yaml? [y/N]\n"
    body = _dialog("aid").json()
    assert isinstance(body.pop("seq"), int)
    assert body.pop("answer")["shape"] == "unread"
    assert body == {
        "id": dialogs.dialog_id(None, env.tm.screen),
        "kind": "dialog",
        "parsed": False,
        "question": "Overwrite config.yaml? [y/N]",
        "command": None,
        "options": [],
    }


def test_dialog_parser_crash_reads_as_unparsed(env, monkeypatch):
    from backend.providers.claude import ClaudeProvider

    def boom(self, screen):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(ClaudeProvider, "parse_dialog", boom)
    body = _dialog().json()
    assert body["parsed"] is False and body["question"] == "Do you want to proceed?"


#: A Claude screen mid-turn: no dialog anywhere on it.
_WORKING = (DATA / "claude2_working.screen.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("activity", ["limit", "offline"])
def test_dialog_409_on_limit_or_offline(env, activity):
    env.state.activity = activity
    r = _dialog()
    assert r.status_code == 409
    assert r.json() == {
        "error": "session is not waiting on a prompt (activity: %s)" % activity
    }
    assert not [c for c in env.tm.calls if c[1] == "capture-pane"]


@pytest.mark.parametrize("activity", ["idle", "working"])
def test_dialog_409_when_neither_clarify_nor_a_dialog_on_screen(env, activity):
    env.state.activity = activity
    env.tm.screen = _WORKING
    r = _dialog()
    assert r.status_code == 409
    assert r.json() == {
        "error": "session is not waiting on a prompt (activity: %s)" % activity
    }


@pytest.mark.parametrize("activity", ["idle", "working", "unknown"])
def test_dialog_on_screen_is_served_whatever_the_reading(env, activity, monkeypatch):
    """E2E defect A: a background sub-agent's permission prompt read as
    ``working`` (its siblings' tool events rewrote the hook marker) and
    /dialog answered 409 while the dialog sat on screen. A dialog the
    provider PARSES is screen evidence, and it beats the reading."""
    if activity == "unknown":

        def boom(i, t):
            raise RuntimeError("probe")

        monkeypatch.setattr(server, "_agent_activity", boom)
    else:
        env.state.activity = activity
    env.tm.screen = _screen("claude2_tool_use_tab")
    r = _dialog()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["parsed"] is True
    assert body["command"] == "hello-worker · mindflock — Spawn worker session"
    assert body["source"] == "general-purpose agent"
    assert "from the" not in body["question"]


def test_dialog_uses_the_uncached_activity(env):
    env.state.cached = "clarify"
    env.state.activity = "idle"
    env.tm.screen = _WORKING
    assert _dialog().status_code == 409


def test_dialog_activity_probe_failure_is_409(env, monkeypatch):
    def boom(i, t):
        raise RuntimeError("probe")

    monkeypatch.setattr(server, "_agent_activity", boom)
    env.tm.screen = _WORKING
    r = _dialog()
    assert r.status_code == 409 and "unknown" in r.json()["error"]


def test_dialog_errors(env):
    assert _dialog("ghost").status_code == 404
    env.tm.capture_rc = 1
    r = _dialog()
    assert r.status_code == 500 and r.json()["error"] == "boom"
    env.tm.alive = False
    r = _dialog()
    assert r.status_code == 409 and r.json()["error"] == "no live session"


# --------------------------------------------------------------------------- #
# POST /answer dialog_id                                                       #
# --------------------------------------------------------------------------- #
def _answer(body, title="w"):
    return client.post("/api/instances/%s/answer" % title, json=body)


def test_answer_with_the_current_dialog_id_presses_the_key(env):
    did = _dialog().json()["id"]
    r = _answer({"keys": ["1"], "dialog_id": did})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "activity_before": "clarify"}
    assert env.tm.sends() == [["1"]]


def test_answer_after_the_prompt_changed_is_409_and_types_nothing(env):
    did = _dialog().json()["id"]
    # The prompt was answered meanwhile; the NEXT one is up.
    env.tm.screen = _screen("claude_edit_file")
    r = _answer({"keys": ["2"], "dialog_id": did})
    assert r.status_code == 409
    # A plain sentence: a person reads it on a card, the phone or the CLI.
    assert r.json() == {
        "error": "The prompt changed before this answer arrived, so nothing was "
        "typed. Answer the one on screen now.",
        "dialog_changed": True,
    }
    assert env.tm.sends() == []


def test_answer_survives_a_moved_cursor(env):
    did = _dialog().json()["id"]
    env.tm.screen = env.tm.screen.replace(" ❯ 1. Yes", "   1. Yes").replace(
        "   2. Yes, and", " ❯ 2. Yes, and"
    )
    assert _answer({"keys": ["2"], "dialog_id": did}).status_code == 200


def test_answer_unreadable_screen_with_a_dialog_id_is_409(env):
    did = _dialog().json()["id"]
    env.tm.capture_rc = 1
    r = _answer({"keys": ["1"], "dialog_id": did})
    assert r.status_code == 409 and r.json()["dialog_changed"] is True
    assert env.tm.sends() == []


def test_answer_without_a_dialog_id_skips_the_check(env):
    env.tm.screen = _screen("claude_edit_file")
    assert _answer({"keys": ["1"]}).status_code == 200
    assert not [c for c in env.tm.calls if c[1] == "capture-pane"]


def test_answer_dialog_id_on_a_limit_menu(env):
    env.state.activity = "limit"
    env.tm.screen = "You've hit your limit\n ❯ 1. Stop and wait\n   2. Switch\n"
    did = dialogs.dialog_id(None, env.tm.screen)
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200


@pytest.mark.parametrize(
    "body,msg",
    [
        ({"keys": ["1"], "dialog_id": 5}, "dialog_id must be a non-empty string"),
        ({"keys": ["1"], "dialog_id": " "}, "dialog_id must be a non-empty string"),
        ({"keys": ["1"], "dialog_id": "x" * 65}, "dialog_id is too long"),
        ({"keys": ["1"], "by": "robot"}, "by must be one of: agent, user"),
    ],
)
def test_answer_guard_validation(env, body, msg):
    r = _answer(body)
    assert r.status_code == 400 and r.json()["error"] == msg
    assert env.tm.sends() == []


# --------------------------------------------------------------------------- #
# POST /answer by                                                              #
# --------------------------------------------------------------------------- #
def test_answer_by_user_counts_as_human_presence(env):
    did = _dialog().json()["id"]
    body = {"keys": ["1"], "dialog_id": did, "by": "user"}
    assert _answer(body).status_code == 200
    assert env.human == ["w"]


@pytest.mark.parametrize("body", [{"keys": ["1"]}, {"keys": ["1"], "by": "agent"}])
def test_answer_by_agent_is_not_presence(env, body):
    assert _answer(body).status_code == 200
    assert env.human == []


def test_refused_user_answer_is_not_presence(env):
    did = _dialog().json()["id"]
    env.tm.screen = _screen("claude_trust_folder")
    assert _answer({"keys": ["1"], "dialog_id": did, "by": "user"}).status_code == 409
    env.state.activity = "idle"
    env.tm.screen = _WORKING
    assert _answer({"keys": ["1"], "dialog_id": did, "by": "user"}).status_code == 409
    assert _answer({"keys": ["Down"], "by": "user"}).status_code == 409
    assert env.human == []


def test_parse_answer_meta_defaults():
    assert agent_io.parse_answer_meta({}) == (None, "agent", None)
    assert agent_io.parse_answer_meta(None) == (None, "agent", None)
    assert agent_io.parse_answer_meta({"dialog_id": " ab12 ", "by": "user"}) == (
        "ab12",
        "user",
        None,
    )


# --------------------------------------------------------------------------- #
# One answer per dialog (review 2026-10-05)                                    #
# --------------------------------------------------------------------------- #
def test_a_second_click_on_the_same_dialog_is_refused(env):
    """Two posts with the same dialog_id (a double click, the rail strip and
    the bell): the CLI has not redrawn yet, so the dialog check alone passes
    both — the second must be refused, not typed into the NEXT prompt."""
    did = _dialog().json()["id"]
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200
    r = _answer({"keys": ["1"], "dialog_id": did})
    assert r.status_code == 409
    assert r.json() == {
        "error": "that prompt was just answered",
        "dialog_answered": True,
    }
    assert env.tm.sends() == [["1"]]


def test_navigation_keys_do_not_count_as_an_answer(env):
    did = _dialog().json()["id"]
    assert _answer({"keys": ["Down"], "dialog_id": did}).status_code == 200
    assert _answer({"keys": ["Enter"], "dialog_id": did}).status_code == 200
    assert _answer({"keys": ["2"], "dialog_id": did}).status_code == 409
    assert env.tm.sends() == [["Down"], ["Enter"]]


def test_the_same_prompt_asked_again_is_answerable(env, monkeypatch):
    """An identical prompt (the same command again) has the same id: it is
    answerable once another dialog was seen in between, or once the hold
    has passed — the UI's strip releases its latch on the same clock."""
    now = [1000.0]
    monkeypatch.setattr(agent_io.time, "monotonic", lambda: now[0])
    did = _dialog().json()["id"]
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200
    env.tm.screen = _screen("claude_edit_file")
    _dialog()  # a different dialog was up in between
    env.tm.screen = _screen("claude_bash")
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200
    # ...and by the clock alone.
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 409
    now[0] += agent_io.ANSWERED_HOLD_S - 0.1
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 409
    now[0] += 0.2
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200
    assert env.tm.sends() == [["1"]] * 3


def test_concurrent_answers_to_one_dialog_type_once(env, monkeypatch):
    """Both requests read the screen before either sends: the per-session
    lock must make the second one see the first one's answer."""
    import threading

    did = _dialog().json()["id"]
    real = agent_io.current_dialog
    gate = threading.Barrier(2, timeout=0.5)

    def slow(name, program):
        try:
            gate.wait()  # only passes if both are inside the read at once
        except threading.BrokenBarrierError:
            pass
        return real(name, program)

    monkeypatch.setattr(agent_io, "current_dialog", slow)
    out: list = []

    def post():
        out.append(_answer({"keys": ["1"], "dialog_id": did}).status_code)

    threads = [threading.Thread(target=post) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(out) == [200, 409]
    assert env.tm.sends() == [["1"]]


# --------------------------------------------------------------------------- #
# Screen evidence beats the activity reading (E2E defect A, 2026-10-05)        #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("activity", ["working", "idle"])
def test_a_click_on_a_visible_dialog_is_never_refused_for_its_reading(env, activity):
    """Twice in the live run a click on a strip already showing was refused
    with "not waiting on a prompt (activity: working)" and then "(idle)"
    while the dialog was on screen."""
    env.tm.screen = _screen("claude2_tool_use_tab")
    did = _dialog().json()["id"]
    env.state.activity = activity
    r = _answer({"keys": ["1"], "dialog_id": did, "by": "user"})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "activity_before": "clarify"}
    assert env.tm.sends() == [["1"]]
    # Once per screen read: the evidence and the id check share a capture.
    assert len([c for c in env.tm.calls if c[1] == "capture-pane"]) == 2


@pytest.mark.parametrize("activity", ["working", "idle"])
def test_no_dialog_on_screen_still_refuses_a_working_or_idle_agent(env, activity):
    env.tm.screen = _WORKING
    env.state.activity = activity
    r = _answer({"keys": ["1"]})
    assert r.status_code == 409
    assert "not waiting on a prompt (activity: %s)" % activity in r.json()["error"]
    assert env.tm.sends() == []


def test_an_offline_session_is_never_answered_from_its_screen(env):
    env.tm.screen = _screen("claude2_tool_use_tab")
    env.state.activity = "offline"
    assert _answer({"keys": ["1"]}).status_code == 409
    assert env.tm.sends() == []


def test_a_resize_between_fetch_and_click_keeps_the_dialog_id(env):
    """E2E defect C: the strip fetched the dialog at 79 columns, the page
    opening reflowed the pane to 164, and the click was refused as "the
    prompt changed" for the very same prompt."""
    env.tm.screen = _screen("claude2_create_file_narrow")
    did = _dialog().json()["id"]
    env.tm.screen = _screen("claude2_create_file_wide")
    assert _dialog().json()["id"] == did
    r = _answer({"keys": ["1"], "dialog_id": did, "by": "user"})
    assert r.status_code == 200, r.text
    assert env.tm.sends() == [["1"]]


@pytest.mark.parametrize(
    "fetched,clicked",
    [
        ("claude2_stop_session_w100", "claude2_stop_session_w164"),
        ("claude2_stop_session_w164", "claude2_stop_session_w100"),
        ("claude2_spawn_w164", "claude2_spawn_w100"),
        ("claude2_spawn_w62", "claude2_spawn_w79"),
    ],
)
def test_a_cut_option_survives_the_resize_between_fetch_and_click(
    env, fetched, clicked
):
    """Second live run: option 2 ("don't ask again … in ~/.mindflock/work…")
    is cut to the width, which used to drop the question and the options
    from the id — 624c4ddd433a at 100 columns, 740f2d6ad10f at 164."""
    env.tm.screen = _screen(fetched)
    did = _dialog().json()["id"]
    env.tm.screen = _screen(clicked)
    r = _answer({"keys": ["1"], "dialog_id": did, "by": "user"})
    assert r.status_code == 200, r.text
    assert env.tm.sends() == [["1"]]


def test_the_just_answered_guard_holds_across_a_resize(env):
    env.tm.screen = _screen("claude2_stop_session_w100")
    did = _dialog().json()["id"]
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 200
    # The CLI hasn't redrawn yet, but the pane was resized meanwhile.
    env.tm.screen = _screen("claude2_stop_session_w164")
    r = _answer({"keys": ["1"], "dialog_id": did})
    assert r.status_code == 409 and r.json()["dialog_answered"] is True
    assert env.tm.sends() == [["1"]]


def test_the_narrow_two_option_variant_refuses_a_wide_click(env):
    """ "2" is "Yes, and don't ask again" at 100 columns and "No" in the
    2-option variant Claude draws at 80: never press a key across them."""
    env.tm.screen = _screen("claude2_stop_session_w100")
    did = _dialog().json()["id"]
    env.tm.screen = _screen("claude2_stop_session_w80")
    r = _answer({"keys": ["2"], "dialog_id": did, "by": "user"})
    assert r.status_code == 409 and r.json()["dialog_changed"] is True
    assert env.tm.sends() == []


# --------------------------------------------------------------------------- #
# ?quiet=1: "not waiting" is no dialog, not an error (live run, 2026-10-05)    #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("activity", ["idle", "working", "limit", "offline"])
def test_quiet_not_waiting_is_204_without_a_body(env, activity):
    """The UI's strips fetched /dialog right after an answer, while their row
    still read clarify: ~8 409s per run, each one a console error."""
    env.state.activity = activity
    env.tm.screen = _WORKING
    r = client.get("/api/instances/w/dialog?quiet=1")
    assert r.status_code == 204 and r.content == b""


def test_quiet_not_waiting_without_a_live_session_is_204(env):
    env.state.activity = "idle"
    env.tm.alive = False
    assert client.get("/api/instances/w/dialog?quiet=1").status_code == 204


def test_quiet_still_serves_a_dialog_and_still_reports_real_errors(env):
    r = client.get("/api/instances/w/dialog?quiet=1")
    assert r.status_code == 200 and r.json()["parsed"] is True
    assert client.get("/api/instances/ghost/dialog?quiet=1").status_code == 404
    env.tm.capture_rc = 1
    assert client.get("/api/instances/w/dialog?quiet=1").status_code == 500
    env.tm.alive = False  # clarify, but no pane: an oddity worth a 409
    r = client.get("/api/instances/w/dialog?quiet=1")
    assert r.status_code == 409 and r.json()["error"] == "no live session"


# --------------------------------------------------------------------------- #
# The last answer per session (the voice router's answer guard, cycle 4)       #
# --------------------------------------------------------------------------- #
@pytest.fixture
def stamps(monkeypatch):
    from backend.web.core import voice_actions

    voice_actions._reset_for_tests()
    monkeypatch.setattr(agent_io, "_TOGGLE_IDS", {})
    yield voice_actions
    voice_actions._reset_for_tests()


def test_an_answer_stamps_the_session_for_the_voice_router(env, stamps):
    """A settling ``/answer`` — the strip, the pop-up, a voice answer — stamps
    when the session last got an answer; navigation and refusals don't. The
    voice router then never counts a phrase begun before it."""
    import time

    did = _dialog().json()["id"]
    assert _answer({"keys": ["Down"], "dialog_id": did}).status_code == 200
    assert stamps.answered_at("w") == 0.0
    env.tm.screen = _screen("claude_edit_file")  # the prompt changed
    assert _answer({"keys": ["1"], "dialog_id": did}).status_code == 409
    assert stamps.answered_at("w") == 0.0
    env.tm.screen = _screen("claude_bash")
    before = time.time()
    assert _answer({"keys": ["1"], "dialog_id": did, "by": "user"}).status_code == 200
    assert before <= stamps.answered_at("w") <= time.time()
    assert stamps.answered_at("cx") == 0.0


def test_an_unpinned_settling_answer_stamps_too(env, stamps):
    """An answer with no ``dialog_id`` (an ask-select's later step, a typed
    answer) still answered the dialog: it stamps like a pinned one, while
    an unpinned navigation key does not."""
    assert _answer({"keys": ["Down"]}).status_code == 200
    assert stamps.answered_at("w") == 0.0
    assert _answer({"keys": ["1"]}).status_code == 200
    assert stamps.answered_at("w") > 0.0


def test_a_multi_select_tick_does_not_stamp(env, stamps):
    """A tick leaves the same dialog (same id) up: not an answer, so the next
    tick by voice is not held back."""
    env.tm.screen = _screen("claude2_ask_multi_w100").partition("\n")[2]
    body = _dialog().json()
    assert body.get("multi") is True, body
    assert _answer({"keys": ["1"], "dialog_id": body["id"]}).status_code == 200
    assert stamps.answered_at("w") == 0.0


# --------------------------------------------------------------------------- #
# A person's answer says which prompt it is for (the pin is required)          #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "keys", [["1"], ["Enter"], ["Escape"], ["y"], ["Down", "Enter"]]
)
def test_a_persons_settling_answer_without_a_pin_is_400(env, keys):
    r = _answer({"keys": keys, "by": "user"})
    assert r.status_code == 400, r.text
    assert r.json()["pin_required"] is True
    assert env.tm.sends() == [] and env.human == []


def test_a_persons_typed_words_without_a_pin_are_400_too(env):
    r = _answer({"text": "Vue please", "keys": ["Enter"], "by": "user"})
    assert r.status_code == 400 and r.json()["pin_required"] is True
    assert env.tm.sends() == []


def test_navigation_and_an_agents_answer_need_no_pin(env):
    assert _answer({"keys": ["Down"], "by": "user"}).status_code == 200
    assert _answer({"keys": ["1"]}).status_code == 200
    assert _answer({"keys": ["1"], "by": "agent"}).status_code == 200


def test_typed_words_continue_the_step_they_are_pinned_to(env):
    """A select's "Type something": its digit, then the words + Enter, both
    pinned to the step (its id holds while the row is typed into). The
    second post is the same answer going on, not a double click."""
    env.tm.screen = _screen("claude2_ask_single_w100").partition("\n")[2]
    did = _dialog().json()["id"]
    assert _answer({"keys": ["4"], "dialog_id": did, "by": "user"}).status_code == 200
    env.tm.screen = _screen("claude2_ask_text_w100").partition("\n")[2]
    r = _answer(
        {"text": "Vue please", "keys": ["Enter"], "dialog_id": did, "by": "user"}
    )
    assert r.status_code == 200, r.text
    # A second click with no words is still a double click.
    r = _answer({"keys": ["Enter"], "dialog_id": did, "by": "user"})
    assert r.status_code == 409 and r.json()["dialog_answered"] is True


def test_typed_words_never_land_in_another_prompt(env):
    """The hole this closes: the digit lands, a permission prompt replaces
    the question, and the words + Enter used to go in unpinned — Enter
    confirms the highlighted Yes."""
    env.tm.screen = _screen("claude2_ask_single_w100").partition("\n")[2]
    did = _dialog().json()["id"]
    assert _answer({"keys": ["4"], "dialog_id": did, "by": "user"}).status_code == 200
    env.tm.screen = _screen("claude_bash")
    r = _answer(
        {"text": "Vue please", "keys": ["Enter"], "dialog_id": did, "by": "user"}
    )
    assert r.status_code == 409 and r.json()["dialog_changed"] is True
    assert env.tm.sends() == [["4"]]


# --------------------------------------------------------------------------- #
# Which ask: two identical prompts in a row are told apart (seq)               #
# --------------------------------------------------------------------------- #
@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(agent_io.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(agent_io, "_ASKS", {})
    monkeypatch.setattr(agent_io, "_ANSWERED", {})
    return now


def test_the_same_dialog_keeps_its_number_while_it_is_up(env, clock):
    a = _dialog().json()
    clock[0] += 60
    b = _dialog().json()
    assert a["id"] == b["id"] and a["seq"] == b["seq"]


def test_another_prompt_is_the_next_number(env, clock):
    a = _dialog().json()["seq"]
    env.tm.screen = _screen("claude_edit_file")
    b = _dialog().json()["seq"]
    env.tm.screen = _screen("claude_bash")
    c = _dialog().json()["seq"]
    assert (b, c) == (a + 1, a + 2)


def test_the_same_prompt_asked_again_is_a_new_number(env, clock):
    """Same command, same screen, same id: only the number tells the second
    ask from the first — once the first one's answer has had time to land."""
    first = _dialog().json()
    ok = {"keys": ["1"], "dialog_id": first["id"], "seq": first["seq"], "by": "user"}
    assert _answer(ok).status_code == 200
    clock[0] += agent_io.ANSWERED_HOLD_S - 0.5
    assert _dialog().json()["seq"] == first["seq"]  # not redrawn yet
    clock[0] += 1.0
    second = _dialog().json()
    assert second["id"] == first["id"] and second["seq"] == first["seq"] + 1


def test_a_click_on_the_first_asks_card_never_answers_the_second(env, clock):
    first = _dialog().json()
    stale = {"keys": ["1"], "dialog_id": first["id"], "seq": first["seq"], "by": "user"}
    assert _answer(dict(stale)).status_code == 200
    clock[0] += agent_io.ANSWERED_HOLD_S + 1
    r = _answer(dict(stale))  # another browser, still showing ask N
    assert r.status_code == 409, r.text
    assert r.json()["dialog_changed"] is True and r.json()["asked_again"] is True
    assert env.tm.sends() == [["1"]]
    fresh = _dialog().json()
    assert _answer({**stale, "seq": fresh["seq"]}).status_code == 200
    assert env.tm.sends() == [["1"], ["1"]]


def test_a_redraw_at_another_width_keeps_the_number(env, clock):
    env.tm.screen = _screen("claude2_stop_session_w164")
    a = _dialog().json()
    env.tm.screen = _screen("claude2_stop_session_w100")
    b = _dialog().json()
    assert a["parsed"] and b["parsed"] and a["seq"] == b["seq"]


def test_seq_validation(env):
    did = _dialog().json()["id"]
    for bad in ("7", -1, True, 1.5):
        r = _answer({"keys": ["1"], "dialog_id": did, "seq": bad})
        assert r.status_code == 400 and "seq" in r.json()["error"]
    assert env.tm.sends() == []


def test_ask_seq_units():
    asks = {}
    body = {
        "id": "a",
        "parsed": True,
        "command": "npm test",
        "options": [{"key": "1", "label": "Yes"}],
    }
    orig = agent_io._ASKS
    agent_io._ASKS = asks
    try:
        n = agent_io.ask_seq("t", body)
        assert agent_io.ask_seq("t", dict(body, id="b")) == n  # same shape, other id
        assert agent_io.ask_seq("t", dict(body, command="rm -rf x")) == n + 1
        assert agent_io.ask_seq("t", None) is None
        assert agent_io.ask_seq("t", {"parsed": False}) is None
        # Unparsed: only the id tells them apart.
        u = agent_io.ask_seq("u", {"id": "x", "parsed": False, "options": []})
        assert agent_io.ask_seq("u", {"id": "x", "parsed": False, "options": []}) == u
        assert (
            agent_io.ask_seq("u", {"id": "y", "parsed": False, "options": []}) == u + 1
        )
    finally:
        agent_io._ASKS = orig


# --------------------------------------------------------------------------- #
# the push: an answer is announced, and the row carries the prompt             #
# --------------------------------------------------------------------------- #
@pytest.fixture
def heard(monkeypatch):
    from backend.web.core import events

    got: list = []
    off = events.BUS.subscribe(got.append)
    yield lambda name="session.answered": [e for e in got if e["event"] == name]
    off()


def test_an_answer_is_announced_at_once(env, heard):
    """``session.answered`` says which prompt was answered, so every window
    drops the card, the row's state and the count without waiting for a
    poll."""
    from backend.web.core import events

    assert "session.answered" in events.EVENT_NAMES
    d = client.get("/api/instances/w/dialog").json()
    r = client.post(
        "/api/instances/w/answer",
        json={"keys": ["1"], "dialog_id": d["id"], "seq": d["seq"], "by": "user"},
    )
    assert r.status_code == 200
    (e,) = heard()
    assert e["session"] == "w"
    assert e["data"] == {"dialog_id": d["id"], "seq": d["seq"], "by": "user"}


def test_a_step_of_a_question_in_steps_is_its_own_event(env, heard):
    """A pick on a question tab with another after it leaves the question
    up: it is ``session.step_answered`` (the card stays), never
    ``session.answered`` (which takes the card off). A client that doesn't
    know the new event keeps the card, which is right."""
    from backend.web.core import events

    assert "session.step_answered" in events.EVENT_NAMES
    env.tm.screen = _screen("claude2_ask_tabs_w100")  # Color · Toppings · Submit
    d = _dialog().json()
    r = _answer({"keys": ["2"], "dialog_id": d["id"], "seq": d["seq"], "by": "user"})
    assert r.status_code == 200, r.text
    assert heard() == []
    (e,) = heard("session.step_answered")
    assert e["session"] == "w"
    assert e["data"] == {
        "dialog_id": d["id"],
        "seq": d["seq"],
        "by": "user",
        "step": 0,
        "of": 3,
        "goes_on": True,
    }


def test_the_answer_marks_its_card_answered(env, heard, stamps, monkeypatch):
    """The answer path marks the ask answered itself, so the Needs you list
    leaves the card out at once (core.decisions ``answered_off``) instead of
    when the row is read again; a step pick leaves the question's card up."""
    monkeypatch.setattr(agent_io, "_ASK_MARKS", {})
    d = _dialog().json()
    shown = {"dialog_id": d["id"], "seq": d["seq"]}
    assert not agent_io.ask_is_answered("w", shown)
    r = _answer({"keys": ["1"], "dialog_id": d["id"], "seq": d["seq"], "by": "user"})
    assert r.status_code == 200
    assert agent_io.ask_is_answered("w", shown)
    env.tm.screen = _screen("claude2_ask_tabs_w100")
    d = _dialog().json()
    _answer({"keys": ["2"], "dialog_id": d["id"], "seq": d["seq"], "by": "user"})
    assert not agent_io.ask_is_answered("w", {"dialog_id": d["id"], "seq": d["seq"]})


@pytest.mark.parametrize(
    "screen,keys,ends",
    [
        ("claude2_ask_tabs_w100", ["5"], True),  # Chat about this
        ("claude2_ask_tabs_w100", ["Escape"], True),  # cancel
        ("claude2_ask_review_w100", ["1"], True),  # Submit answers
        ("claude2_ask_single_w100", ["1"], True),  # one question: the last tab
        ("claude2_ask_multi_w100", ["2"], False),  # a tick keeps the boxes up
        ("claude2_ask_multi_w100", ["Enter"], False),  # Next: Submit follows
    ],
)
def test_what_ends_a_question_in_steps(env, heard, stamps, screen, keys, ends):
    env.tm.screen = _screen(screen)
    d = _dialog().json()
    r = _answer({"keys": keys, "dialog_id": d["id"], "by": "user"})
    assert r.status_code == 200, r.text
    assert len(heard()) == (1 if ends else 0)
    assert len(heard("session.step_answered")) == (0 if ends else 1)


def test_a_refused_answer_and_a_tick_announce_nothing(env, heard):
    d = client.get("/api/instances/w/dialog").json()
    r = client.post(
        "/api/instances/w/answer",
        json={"keys": ["1"], "dialog_id": "nope", "by": "user"},
    )
    assert r.status_code == 409
    # Navigation settles nothing.
    r = client.post(
        "/api/instances/w/answer",
        json={"keys": ["Down"], "dialog_id": d["id"], "by": "user"},
    )
    assert r.status_code == 200
    assert heard() == []


def test_an_agents_unpinned_answer_is_announced_too(env, heard):
    r = client.post("/api/instances/w/answer", json={"keys": ["1"]})
    assert r.status_code == 200
    (e,) = heard()
    assert e["data"] == {"dialog_id": None, "seq": None, "by": "agent"}


def test_the_row_is_followed_until_the_prompt_is_gone(monkeypatch):
    """After an answer the row is read again a few times, and no longer once
    it stopped showing the answered prompt."""
    rows = [
        {"activity": "clarify", "asking": {"dialog_id": "d1", "seq": 7}},
        {"activity": "working", "asking": None},
        {"activity": "idle", "asking": None},
    ]
    seen: list = []

    def republish(title):
        seen.append(title)
        return rows[len(seen) - 1]

    slept: list = []
    monkeypatch.setattr(server, "_republish_dialog", republish)
    assert server._follow_answer("a", "d1", 7, sleep=slept.append) == 2
    assert seen == ["a", "a"]
    assert slept == pytest.approx(
        [
            server._ANSWER_FOLLOW_DELAYS[0],
            server._ANSWER_FOLLOW_DELAYS[1] - server._ANSWER_FOLLOW_DELAYS[0],
        ]
    )


@pytest.mark.parametrize(
    "row",
    [
        {
            "activity": "clarify",
            "asking": {"dialog_id": "d2", "seq": 8},
        },  # the next prompt
        {"activity": "clarify", "asking": {"dialog_id": "d1", "seq": 8}},  # asked again
        None,
    ],
)
def test_the_follow_stops_at_another_prompt(monkeypatch, row):
    monkeypatch.setattr(server, "_republish_dialog", lambda title: row)
    assert server._follow_answer("a", "d1", 7, sleep=lambda s: None) == 1


def test_the_follow_gives_up_after_its_last_delay(monkeypatch):
    same = {"activity": "clarify", "asking": {"dialog_id": "d1", "seq": 7}}
    monkeypatch.setattr(server, "_republish_dialog", lambda title: same)
    n = server._follow_answer("a", "d1", 7, sleep=lambda s: None)
    assert n == len(server._ANSWER_FOLLOW_DELAYS)
    # The whole follow is well under the tick's own interval.
    assert server._ANSWER_FOLLOW_DELAYS[-1] <= 2.0


def test_the_follow_thread_is_off_under_pytest(env, monkeypatch):
    started: list = []
    monkeypatch.setattr(server.threading, "Thread", lambda **kw: started.append(kw))
    server._announce_answered("a", "d1", 1, "user")
    assert started == []


# --------------------------------------------------------------------------- #
# Claude's countdown inside a prompt is not part of what is asked
# --------------------------------------------------------------------------- #
_RULE, _DASH = "─" * 80, "╌" * 80


def _countdown_screen(note: str, command: str = "rm -rf $S/wt $S/*.patch") -> str:
    return f"""⏺ Cleaning up.

{_RULE}
 Bash command
 Delete my scratch output
{_DASH}
 │ {command}
{_DASH}
 │ Dangerous rm operation on possibly-empty variable path: $S/*.patch
{note}

 Do you want to proceed?
 ❯ 1. Yes
   2. No

 tab to amend · esc to cancel
"""


def _note(left: str) -> str:
    return (
        f" ⚠ Claude Code will automatically block this request in {left}, to avoid"
        " holding\n up an unattended session\n"
    )


def _id_of(screen: str) -> str:
    from backend import providers

    parsed = providers.resolve("claude").parse_dialog(screen)
    assert parsed and parsed["options"]
    return dialogs.dialog_id(parsed, screen)


def test_a_prompts_countdown_does_not_change_its_id():
    """Else every Yes was refused as "the prompt changed": a second had gone
    by between the card and the click."""
    ids = {_id_of(_countdown_screen(_note(t))) for t in ("1:54", "1:47", "0:09")}
    assert len(ids) == 1
    # The note wraps elsewhere in a narrow pane, and may not be there yet.
    wrapped = (
        " ⚠ Claude Code will automatically block this request\n in 1:12, to avoid\n"
        " holding up an unattended session\n"
    )
    assert _id_of(_countdown_screen(wrapped)) in ids
    assert _id_of(_countdown_screen("")) in ids
    # Another command under the same countdown is another prompt.
    assert _id_of(_countdown_screen(_note("1:54"), "rm -rf $S/other")) not in ids


def test_an_unread_prompts_countdown_does_not_change_its_id():
    a, b = (_countdown_screen(_note(t)) for t in ("1:54", "0:03"))
    assert dialogs.dialog_id(None, a) == dialogs.dialog_id(None, b)
    assert dialogs.dialog_id(None, a) != dialogs.dialog_id(
        None, _countdown_screen(_note("1:54"), "rm -rf $S/other")
    )
