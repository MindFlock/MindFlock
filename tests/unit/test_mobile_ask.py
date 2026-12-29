"""The phone (/m) answers "a session is asking you something": the row's
``asking`` reads as a Question (never Idle), and the ask sheet (mobile.js ASK
section) speaks the server contract — options → ``/answer`` with ``keys``, a
prose question → ``/send`` (dialog-safe), Later → ``/asking/dismiss``. The
behaviour itself is walked in headless Chrome by
``test_mobile_voice_browser.py``; these pin what that harness cannot see
without a browser."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"


def _js() -> str:
    return (STATIC / "mobile.js").read_text()


def _ask_section() -> str:
    js = _js()
    return js[
        js.index("  // ASK — a session is asking you something") : js.index(
            "  // ---- Reader: the session's text"
        )
    ]


def _fn(src: str, name: str) -> str:
    start = src.index("  function " + name + "(")
    end = src.index("\n  }\n", start)
    return src[start:end]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_asking_rows_read_as_a_question_and_rank_first():
    js = _js()
    src = js[js.index("  var SESSION_STATES = {") : js.index("  function poll() {")]
    rows = {
        "prose": {
            "title": "p",
            "activity": "idle",
            "asking": {"kind": "question", "text": "Add tests?", "ts": 1},
        },
        "dialog": {
            "title": "d",
            "activity": "working",
            "asking": {
                "kind": "dialog",
                "text": "Allow git push?",
                "ts": 2,
                "dialog_id": "x",
            },
        },
        "none": {"title": "n", "activity": "idle", "asking": None},
        "older": {"title": "o", "activity": "clarify"},
    }
    script = (
        "var localStorage = { getItem: function () { return null; }, setItem: function () {} };\n"
        + src
        + "\nvar rows = "
        + json.dumps(rows)
        + ";\nvar out = {};\n"
        "for (var k in rows) { var s = sessionState(rows[k]);"
        " out[k] = [s.label, s.hint, attnRank(rows[k])]; }\n"
        "console.log(JSON.stringify(out));\n"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out["prose"] == ["Asks you", "The agent asked you a question: Add tests?", 0]
    # A tool-approval dialog: the desktop's word (lib/stateWords.ts), so
    # the Sessions sheet and the header agree with Home's card.
    assert out["dialog"] == [
        "Asks you",
        "The agent asks permission: Allow git push?",
        0,
    ]
    assert out["none"][0] == "Idle" and out["none"][2] == 9
    assert out["older"][:2] == ["Asks you", "The agent asked you a question"]


def test_ask_sheet_speaks_the_server_contract():
    a = _ask_section()
    answer = _fn(a, "askAnswer")
    assert (
        'body: JSON.stringify({ keys: askOptKeys(opt), dialog_id: String(d.id), by: "user" })'
        in answer
    )
    assert "j.dialog_changed" in answer and "j.dialog_answered" in answer
    assert (
        "opt.keys && opt.keys.length ? opt.keys.map(String) : [String(opt.key)]"
        in _fn(a, "askOptKeys")
    )
    send = _fn(a, "askSend")
    assert "body: JSON.stringify(askSendBody(text))" in send
    body = _fn(a, "askSendBody")
    assert "var body = { text: text, dialog_safe: true };" in body
    assert 'if (voice.prefs.replies === "all") body.say = true;' in body
    assert "j.in_dialog" in send and "askInDialog(e.title)" in send
    later = _fn(a, "askLater")
    assert '"/asking/dismiss"' in later and 'body: "{}"' in later
    assert 'e.kind === "question"' in later  # a dialog is snoozed here, never dismissed
    assert "/dialog?quiet=1" in _fn(a, "askFetchDialog")
    assert 'fetch("/api/notify/ntfy")' in _fn(a, "askLoadSettings")
    assert "j.ask_popup" in _fn(a, "askLoadSettings")


def test_ask_sheet_open_rules_and_notifications():
    a = _ask_section()
    refresh = _fn(a, "askRefresh")
    # Nothing opens the sheet by itself (SPEC §6.6.1; judge 4, daily 2): the
    # only open in the refresh is the push's link, which the person tapped.
    assert "askShow(" not in refresh and "askOpenFor(" not in refresh
    assert "if (!ask.deepDone) askDeepLink();" in refresh
    assert "if (ask.open) { askRelist(); return; }" in refresh
    # A prose question is in the stepper only while it is the one shown.
    assert '(e.kind === "dialog" || shown)' in _fn(a, "askList")
    # A notification only for a hidden page; visible → a buzz, not while listening.
    announce = _fn(a, "askAnnounce")
    assert (
        'document.visibilityState !== "visible"' in announce
        and "askNotify(e)" in announce
    )
    assert "voiceIsListening()" in announce
    assert '"(" + n + ") " + ask.baseTitle' in _fn(a, "askTitleCount")
    # Dialogs first, then oldest first.
    assert 'a.kind === "dialog" ? -1 : 1' in _fn(a, "askOrder")


def test_ask_sheet_markup_and_no_native_dialogs():
    html = (STATIC / "mobile.html").read_text()
    sheet = html[html.index('<div id="asking-sheet"') :]
    assert 'class="sheet sheet-center hidden"' in sheet[:120]
    for el in (
        "asking-num",
        "asking-name",
        "asking-step",
        "asking-prev",
        "asking-next",
        "asking-kind",
        "asking-question",
        "asking-command",
        "asking-options",
        "asking-reply",
        "asking-text",
        "asking-mic",
        "asking-later",
        "asking-open",
        "asking-send",
        "asking-hear",
    ):
        assert 'id="' + el + '"' in sheet, el
    assert 'id="ask-notify-btn"' in html
    css = (STATIC / "mobile.css").read_text()
    centre = css[css.index(".sheet.sheet-center {") :].split("}")[0]
    assert "align-items: center;" in centre and "justify-content: center;" in centre
    # The desktop app has no prompt()/confirm()/alert(): every question is a sheet.
    a = _ask_section()
    for native in ("prompt(", "confirm(", "alert("):
        assert "window." + native not in a and "\n    " + native not in a


def test_docs_describe_the_phone_ask_sheet():
    doc = (ROOT / "docs" / "web-ui.md").read_text()
    phone = doc[doc.index("## Mobile UI (`/m`)") :]
    sec = phone[
        phone.index("### A session is asking you something") : phone.index(
            "### Voice: talking to a session"
        )
    ]
    for words in (
        "**Later**",
        "/asking/dismiss",
        "Notify me",
        "Home Screen",
        "ntfy",
        "1 of N",
    ):
        assert words in sec, words


def test_ask_sheet_answers_claude_select_questions():
    """GET /dialog's kind "select" (AskUserQuestion) is answered a step at a
    time in the same sheet: a pick posts the option's own keys pinned to
    the step; multi-select boxes are ticked here and Next posts the ones
    that differ from the server's ``checked``, then ``nav.next``, in ONE
    /answer; "Type something" posts its keys then ``{text, keys: ["Enter"]}``
    pinned to the same id; "Chat about this" its keys then /send; 204 after
    a move is the question answered; a 409 dialog_changed is the next
    step."""
    a = _ask_section()
    assert 'd.kind === "select"' in _fn(a, "askIsSelect")
    assert "return !!(st && st.submit);" in _fn(a, "askSelReview")
    tap = _fn(a, "askSelTap")
    assert "ask.sel.checked[opt.key] = !ask.sel.checked[opt.key];" in tap
    assert "askSelPost(askOptKeys(opt));" in tap
    nxt = _fn(a, "askSelNext")
    assert "!!ask.sel.checked[o.key] !== o.checked" in nxt
    assert "keys = keys.concat(askOptKeys(o));" in nxt and "nav.next" in nxt
    post = _fn(a, "askSelPost")
    assert 'var body = { keys: keys, dialog_id: String(d.id), by: "user" };' in post
    assert "x.j.dialog_changed || x.j.dialog_answered" in post
    refetch = _fn(a, "askSelRefetch")
    assert '"/dialog?quiet=1"' in refetch
    assert 'askSelDone(e, "answered")' in refetch
    text = _fn(a, "askSelSendText")
    assert (
        '{ text: text, keys: ["Enter"], dialog_id: String(d.id), by: "user" }' in text
    )
    assert 'if (opt.kind === "chat") { askSelChat(e, text, 0); return; }' in text
    assert "JSON.stringify(askSendBody(text))" in _fn(a, "askSelChat")
    # Every step it went through counts as answered (the rows lag a poll).
    assert 'ask.answered["d:" + e.title + ":" + id] = true;' in _fn(a, "askSelDone")
    # Voice: the router's free-text answer carries its words; "submit" before
    # the review runs nav.next up to it.
    voice = _fn(a, "askSelVoice")
    assert "askSelPost(res.keys.map(String), res.text);" in voice
    assert 'askSelNext(t === "submit" || t === "done");' in voice
    html = (STATIC / "mobile.html").read_text()
    for el in ("asking-steps", "asking-review", "asking-sel-prev", "asking-sel-next"):
        assert 'id="' + el + '"' in html, el


def test_prose_questions_never_pop_up():
    """No ask opens the sheet by itself: it opens on its row, its Answer or
    its notification (askOpenFor), and its notification still goes out."""
    a = _ask_section()
    refresh = _fn(a, "askRefresh")
    assert "askShow(" not in refresh
    entry = _fn(a, "askEntryOf")
    assert "parsed: a.parsed !== false" in entry
    # An older server's clarify stand-in is unparsed too (no `asking` at all).
    assert 'kind: "dialog", text: "", ts: since, dialogId: "", parsed: false' in entry
    # Announced (buzz / notification) whatever its kind.
    assert "askAnnounce(e);" in refresh
    assert "askOpenFor(e.title" in a


def test_the_sheet_never_goes_on_to_another_sessions_ask():
    """After an answer or a Later the sheet shows that session's next ask or
    closes; once the ask it shows is gone, the same (judge 4, daily 2: the
    sheet went on to another session's ask over the one opened)."""
    a = _ask_section()
    same = _fn(a, "askSameSession")
    assert "x.title === e.title" in same
    advance = _fn(a, "askAdvance")
    assert "askSameSession(" in advance and "list[0]" not in advance
    assert "if (!next) { askClose(); return; }" in advance
    relist = _fn(a, "askRelist")
    gone = relist.split("if (e && at < 0) {\n      // Gone")[1].split("} else if (!e)")[
        0
    ]
    assert "askSameSession(list, e)" in gone and "list[0]" not in gone


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_a_verify_checkers_question_never_asks_you():
    """A verify checker (any ``hidden_by``) is nowhere on screen: its agent's
    dialog or question opens no sheet and sends no notification — lib/ask.ts
    ``askingOf`` (``inst.hidden_by`` → null), as on the desktop."""
    a = _ask_section()
    script = (
        "var ask = { hints: {}, lastPollAt: 0 }, ASK_HINT_MS = 60000;\n"
        + _fn(a, "askHas")
        + "\n  }\n"
        + _fn(a, "askEntryOf")
        + "\n  }\n"
        + """
var q = { kind: "question", text: "Which port?", ts: 5 };
var d = { kind: "dialog", text: "Allow?", ts: 6, dialog_id: "x" };
console.log(JSON.stringify([
  askEntryOf({ title: "verify-p1", hidden_by: "verify", activity: "idle", asking: q }),
  askEntryOf({ title: "verify-p2", hidden_by: "verify", activity: "clarify", asking: d }),
  !!askEntryOf({ title: "work", activity: "idle", asking: q }),
]));
"""
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [None, None, True]


def test_the_phone_keys_an_ask_on_its_number_and_paints_from_the_push():
    """Two identical prompts in a row are two entries (the row's
    ``asking.seq``), the sheet shows the prompt the row carried before its
    own read comes back, the answer names the ask and outlives the page, and
    an answer made anywhere re-reads the rows at once."""
    js = _js()
    entry = _fn(js, "askEntryOf")
    assert '(seq !== null ? "#" + seq : (a.dialog_id || ts))' in entry
    assert 'a.dialog.kind !== "select" ? a.dialog : null' in entry
    read = _fn(js, "askFetchDialog")
    assert (
        'e.pushed && String(e.pushed.id || "") === e.dialogId ? e.pushed : null' in read
    )
    post = _fn(js, "askPostAnswer")
    assert 'typeof d.seq === "number") body.seq = d.seq;' in post
    assert "keepalive: true" in post
    assert 'ev === "session.answered"' in _fn(js, "askOnEvent")


def test_an_answer_made_anywhere_leaves_the_phone_at_once():
    """Measured with a real agent: answered in the desktop's terminal, the
    phone's entry went 2.7-4.4 s later — its event socket was open only for
    voice, and the re-read skipped when a poll had run within the second.
    The socket is open while the page shows; an answer drops the entry now
    and reads the rows whatever the last poll."""
    js = _js()
    on = _fn(js, "askOnEvent")
    branch = on.split('ev === "session.answered"')[1].split("} else if")[0]
    assert "ask.answered[e.key] = true" in branch
    assert "askRefresh();" in branch and "poll();" in branch
    assert "pollAsked >" not in branch  # never held back by the last poll
    assert "return !document.hidden;" in _fn(js, "voiceEventsWanted")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_count_drops_an_answered_card_at_once_never_a_newer_one():
    """The Home's "1 needs you" took 3.9 s to go after an answer (its read
    waited for a mark). session.answered takes that session's waiting card
    off now, and keeps it off while the server still lists it; another
    session's card and a newer prompt (a new id) still count."""
    home = STATIC / "mobile-home.js"
    script = (
        "global.window={};global.document={hidden:false};"
        "global.MindFlockMarks={due:()=>false,mark:()=>0,saw:()=>{}};"
        + home.read_text()
        + """
const H = window.MindFlockHome;
const card = (id, title, band) => ({id, band, session: {title}, headline: id});
const body = {count: 3, counts: {blocked: 2, trouble: 1}, parts: "2 waiting · 1 stopped",
  cards: [card("a1", "lg", "blocked"), card("b1", "other", "blocked"), card("c1", "lg", "trouble")]};
H.take(body);
const D = () => H.decisions();
const out = [H.needsYouCount(D())];
out.push(H.answered("lg"));
out.push(H.needsYouCount(D()), D().cards.map(c => c.id).join(","), D().counts.blocked);
H.take(body);  // the server still lists it a moment later
out.push(H.needsYouCount(D()));
H.take({count: 3, counts: {blocked: 2, trouble: 1},
  cards: [card("a2", "lg", "blocked"), card("b1", "other", "blocked"), card("c1", "lg", "trouble")]});
out.push(H.needsYouCount(D()));  // a newer prompt counts
out.push(H.answered("nobody"));
console.log(JSON.stringify(out));
"""
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [3, True, 2, "b1,c1", 1, 2, 3, False]
    js = _js()
    assert "window.MindFlockHome.answered(title)" in _fn(js, "askOnEvent")
    assert '"decisions.changed"' in js.split("voice.onEvent = function")[1][:400]


def test_the_phone_sheet_is_the_one_card_shape():
    """A Yes / No prompt shows exactly two buttons on the phone too — No at
    the left, Yes at the right and the only filled one, each with what it
    does — in the SAME words as the desktop card (frontend lib/buttonWords),
    and the prompt's other answers under More answers."""
    import re

    js = _js()
    render = _fn(js, "askRender")
    assert "var pair = askYesNoPair(d);" in render
    assert (
        '[[pair.no, "no", w.quits ? w.no : "\\u270e " + w.no, w.noDoes], [pair.yes, "yes", w.yes, w.yesDoes]]'
        in render
    )
    assert 'sum.textContent = "More answers";' in render
    # The words are the desktop's, set by set.
    words = (ROOT / "frontend" / "src" / "lib" / "buttonWords.ts").read_text()
    table = words[words.index("export const BUTTON_WORDS") :]
    block = table[table.index("  permission: {") : table.index("  failed_stop: {")]
    for name in ("plain", "friendly", "casual"):
        ts = re.search(name + r': \["([^"]+)", "([^"]+)"\]', block)
        mob = re.search(name + r': \["([^"]+)", "([^"]+)"\]', js)
        assert ts and mob, name
        assert [x.replace("\\u2026", "…") for x in mob.groups()] == list(ts.groups())
    assert 'localStorage.getItem("mf-card-words")' in _fn(js, "askPairWords")
    css = (STATIC / "mobile.css").read_text()
    assert ".asking-two .asking-yes { background: var(--accent);" in css
    # A No is not red: red means something failed.
    assert (
        '.asking-opt[data-kind="no"] .asking-opt-label { color: #f87171; }' not in css
    )
