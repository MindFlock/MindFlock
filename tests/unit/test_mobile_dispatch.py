"""Dispatch on the phone (T-140, SPEC §8.3 and §11): mobile-dispatch.js's
rules run under node, and the page's wiring read as text.

The bar on the 1.0 Home opens Dispatch full screen; every piece is drawn
from the server's batch, its actions from the server's state and
``undo.can`` (never "taken back" unless the server says ``undone``); an
answer-only phone, which the gate refuses, never gets the bar."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
DISPATCH = STATIC / "mobile-dispatch.js"
HTML = STATIC / "mobile.html"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = (
        f"const D = require({json.dumps(str(DISPATCH))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def labels(piece: dict) -> list:
    return [a["label"] for a in run(f"D.actionsFor({json.dumps(piece)})")]


@needs_node
def test_where_a_piece_went_and_its_places_as_buttons():
    got = run(
        "["
        "D.placeLabel({kind: 'session', title: 'api-auth', also: ['flaky-ci']}),"
        "D.placeLabel({kind: 'new', title: 'add-health-endpoint'}),"
        "D.placeLabel({kind: 'idea'}),"
        "D.placeLabel({kind: 'schedule', when: 'Fridays at 9:00'}),"
        "D.placeLabel({kind: 'ticket', id: 'SC-1443'}),"
        "D.choiceLabel({kind: 'idea'}),"
        "D.choiceLabel({kind: 'ticket', id: 'SC-1443'}),"
        "D.choiceLabel({kind: 'session', title: 'api-auth'}),"
        "D.choiceLabel({kind: 'new'})"
        "]"
    )
    assert got == [
        "api-auth, flaky-ci",
        "New session · add-health-endpoint",
        "Saved as an idea",
        "Scheduled · Fridays at 9:00",
        "Started SC-1443",
        "Save as an idea",
        "Start SC-1443",
        "Send to api-auth",
        "Start a new session",
    ]


@needs_node
def test_a_schedule_with_no_time_never_reads_as_scheduled_on_the_phone():
    """Judge 8 finding 2: a schedule without a time is not "Scheduled". The
    phone draws no route schedules (Incoming has no list there); its one
    schedule word is a placed piece's, and it never fills in a time."""
    got = run(
        "[D.placeLabel({kind: 'schedule'}), D.placeLabel({kind: 'schedule', when: ''}),"
        " D.choiceLabel({kind: 'schedule'})]"
    )
    assert got == ["Not scheduled yet", "Not scheduled yet", "Schedule it"]
    import pathlib
    import re

    static = pathlib.Path(__file__).resolve().parents[2] / "backend/web/static"
    for f in static.glob("mobile*.js"):
        text = f.read_text()
        # No route schedule on the phone, and no default time anywhere.
        assert "schedule_label" not in text, f.name
        assert "On a schedule" not in text, f.name
        assert not re.search(r"\bat: ?[\"']\d{1,2}:\d{2}[\"']", text), f.name


@needs_node
def test_the_actions_follow_the_servers_state_and_undo_can():
    session = {"kind": "session", "title": "api-auth"}
    # Inside the grace: Undo, Move it.
    assert labels({"state": "waiting", "to": session, "undo": {"can": True}}) == [
        "Undo",
        "Move it…",
    ]
    # Typed into an agent: it cannot be taken back.
    assert labels({"state": "sent", "to": session, "undo": {"can": False}}) == [
        "Send a correction…",
        "Move it…",
    ]
    # A new session still starting: no action until the server says more.
    assert (
        labels({"state": "stopping", "to": {"kind": "new"}, "undo": {"can": False}})
        == []
    )
    # Held: its two places, the first filled, then Elsewhere.
    held = run(
        "D.actionsFor({state: 'held', to: null, undo: {can: false},"
        " choices: [{kind: 'idea'}, {kind: 'ticket', id: 'SC-1443'}]})"
    )
    assert held == [
        {"act": "pick", "label": "Save as an idea", "primary": True, "choice": 0},
        {"act": "pick", "label": "Start SC-1443", "primary": False, "choice": 1},
        {"act": "elsewhere", "label": "Elsewhere…"},
    ]
    assert labels({"state": "undone", "to": session, "undo": {"can": False}}) == [
        "Send it again",
        "Elsewhere…",
    ]
    assert labels(
        {
            "state": "failed",
            "to": {"kind": "new"},
            "memory_confirm": True,
            "undo": {"can": False},
        }
    ) == ["Start anyway", "Elsewhere…"]


@needs_node
def test_a_batch_is_read_again_only_while_something_in_it_moves():
    got = run(
        "["
        "D.readAgainIn({pieces: [{state: 'waiting'}]}),"
        "D.readAgainIn({pieces: [{state: 'stopping'}]}),"
        "D.readAgainIn({pieces: [{state: 'sent', stopping: {words: 'x'}}]}),"
        "D.readAgainIn({pieces: [{state: 'sent'}, {state: 'held'}, {state: 'undone'}]}),"
        "D.movingWords({state: 'waiting', goes_at: 103.2}, 100000),"
        "D.movingWords({state: 'queued'}, 0),"
        "D.thoughtsSoFar('Fix the login. Also add a test.'),"
        "D.thoughtsSoFar(Array.from({length: 20}, (_, i) => 'Thought ' + i + '.').join(' '))"
        "]"
    )
    assert got == [
        1000,
        3000,
        3000,
        None,
        "goes in 4 s",
        "in its queue",
        "2 thoughts so far",
        "12 thoughts so far",
    ]


def test_text_from_sessions_and_the_model_is_never_markup():
    src = DISPATCH.read_text()
    assert "innerHTML" not in src
    assert "insertAdjacentHTML" not in src
    # Every piece string goes in through el(…, text) → textContent.
    assert "if (text != null) e.textContent = String(text);" in src


def test_only_a_phone_that_may_dispatch_gets_the_bar():
    src = DISPATCH.read_text()
    probe = src[src.index("function mount()") :]
    assert 'call("GET", "/api/dispatch/settings").then(function () {' in probe
    assert "D.ok = true;\n      mountBar();" in probe
    # And Dispatch full screen never opens without it.
    assert "function show(withVoice) {\n    if (!D.ok) return;" in src


def test_the_page_loads_it_after_the_home_and_before_mobile_js():
    html = HTML.read_text()
    a, b, c = (
        html.index('<script src="/%s"></script>' % f)
        for f in ("mobile-home.js", "mobile-dispatch.js", "mobile.js")
    )
    assert a < b < c


def test_every_phone_may_load_the_script_but_an_answer_only_phone_cannot_dispatch():
    from backend.web.core import phone_gate

    assert phone_gate.answer_only_allowed("http", "GET", "/mobile-dispatch.js")
    for method, path in (
        ("GET", "/api/dispatch/settings"),
        ("POST", "/api/dispatch"),
        ("POST", "/api/dispatch/b1/p1/undo"),
    ):
        assert not phone_gate.answer_only_allowed("http", method, path), path


@needs_node
def test_where_each_thought_goes_shows_before_send_with_a_change():
    """Judge 5 daily 2: the phone showed the place only after Send. Now the
    line above Send says where each thought goes and why, and Change picks
    another place; Send then posts the split it showed."""
    new = {"kind": "new", "title": "add-csv-header-row-test"}
    busy = {"kind": "session", "title": "billing-export"}
    why = "billing-export is waiting on you, so this starts a new session (shares: csv, export)."
    piece = {
        "quote": "Add a CSV header row test",
        "to": new,
        "why": why,
        "choices": [busy],
    }
    got = run(
        "["
        f"D.planLine({json.dumps(piece)}),"
        f"D.planLine({json.dumps(piece)}, {json.dumps(busy)}),"
        "D.planLine({quote: 'x', to: null, why: 'Not sure'}),"
        f"D.changePlaces({json.dumps(piece)}, null, ['billing-export', 'docs-refresh']),"
        "]"
    )
    assert got[0] == {
        "where": "→ New session · add-csv-header-row-test",
        "why": why,
        "held": False,
        "picked": False,
    }
    assert got[1] == {
        "where": "→ billing-export",
        "why": "You picked it",
        "held": False,
        "picked": True,
    }
    assert got[2]["held"] is True and got[2]["where"] == "Not sure where this goes"
    # The busy session first (its own other place), never where it goes now.
    assert got[3] == [
        busy,
        {"kind": "session", "title": "docs-refresh"},
        {"kind": "idea"},
    ]
    # Send posts the split it showed: the place shown, or the one picked.
    preview = {"text": "Add a CSV header row test", "pieces": [piece]}
    body = run(f"D.sendBody('Add a CSV header row test', {json.dumps(preview)}, {{}})")
    assert body == {
        "text": "Add a CSV header row test",
        "pieces": [{"quote": piece["quote"], "to": new}],
    }
    body = run(
        f"D.sendBody('Add a CSV header row test', {json.dumps(preview)}, {{0: {json.dumps(busy)}}})"
    )
    assert body["pieces"] == [{"quote": piece["quote"], "to": busy, "picked": True}]
    # A preview of other words is never sent: the text alone.
    assert run(f"D.sendBody('something else', {json.dumps(preview)}, {{}})") == {
        "text": "something else"
    }


def test_the_line_sits_above_send_and_asks_the_preview_once_per_text():
    src = DISPATCH.read_text(encoding="utf-8")
    # The place picker's computer rides along (wave 1.35).
    assert (
        'call("POST", "/api/dispatch/preview", Object.assign({ text: text }, '
        "D.computer ? { computer: D.computer } : {}))" in src
    )
    # Built after the field and before the row that holds Send.
    assert src.index('var plan = el("div", "dsp-plan hidden");') < src.index(
        'var row = el("div", "dsp-row");'
    )
    same = 'if (text + "\\n" + (D.computer || "") === (D.planFor || "")) return;'
    assert same in src
    # A repaint with the same text leaves the wait running: the timer is
    # cleared only after that check.
    body = src[src.index("function planSoon()") :]
    assert body.index(same) < body.index("clearTimeout(D.planTimer);")
    assert "expandedBody(sendBody(text, D.preview, D.picks))" in src
    # Send pressed before the line has its answer waits for it, not for long.
    assert "D.sendSoon = setTimeout(sendNow, SEND_WAIT_MS);" in src
    assert src.count("        sendNow();") == 2  # the answer, or none


@needs_node
def test_a_shared_file_in_the_text_keeps_the_place_you_picked():
    """The reference is written out in each thought, and each thought keeps
    its place: it used to send the text alone, and the pick was lost."""
    code = f"""
global.fetch = (url, init) => {{
  const text = JSON.parse(init.body).text;
  return Promise.resolve({{ ok: true, json: () => Promise.resolve({{ text: text.replace(/hub:ab12cd/, "/files/shot.png") }}) }});
}};
const D = require({json.dumps(str(DISPATCH))});
const text = "Match hub:ab12cd. Update the docs";
const body = {{ text, pieces: [
  {{ quote: "Match hub:ab12cd.", to: {{ kind: "session", title: "api-auth" }}, picked: true }},
  {{ quote: "Update the docs", to: {{ kind: "new" }} }},
] }};
Promise.all([D.expandedBody(body), D.expandedBody({{ text }})]).then((r) =>
  process.stdout.write(JSON.stringify([D.hasRef(text), ...r])));
"""
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    has, body, plain = json.loads(out.stdout)
    assert has is True
    assert body["pieces"] == [
        {
            "quote": "Match /files/shot.png.",
            "to": {"kind": "session", "title": "api-auth"},
            "picked": True,
        },
        {"quote": "Update the docs", "to": {"kind": "new"}},
    ]
    assert body["text"] == "Match /files/shot.png. Update the docs"
    assert plain == {"text": "Match /files/shot.png. Update the docs"}


VERB_CASES = ROOT / "frontend" / "src" / "__tests__" / "verbOnNameCases.json"


@needs_node
def test_a_command_word_and_part_of_a_name_asks_instead_of_starting_an_agent():
    """judge 6 daily 2: the top box's cases, run against the phone's copy of
    the rule. "close add-health" is a command on that session (the phone asks
    "Close add-health-endpoint-returns?" with a button to it); "close the file
    handle in export.py" is work and is sent."""
    data = json.loads(VERB_CASES.read_text())
    cases = data["cases"]
    assert len(cases) >= 20
    got = run(
        f"{json.dumps(cases)}.map(c => {{"
        f" const a = D.verbOnName(c.text, {json.dumps(data['sessions'])}, {json.dumps(data['computers'])}, {json.dumps(data['closed'])});"
        " return a ? Object.assign({verb: a.verb, hits: a.hits.map((h, i) => (a.closed[i] ? 'closed:' : '') + h.name), tie: a.tie, computer: a.computer}, a.to ? {to: a.to} : {}) : null; })"
    )
    for case, answer in zip(cases, got):
        assert answer == case["want"], case["text"]


@needs_node
def test_the_phone_asks_close_which_one_and_names_the_session():
    sessions = json.dumps(json.loads(VERB_CASES.read_text())["sessions"])
    got = run(
        "["
        f"D.verbQuestion(D.verbOnName('close add-health', {sessions})),"
        f"D.verbQuestion(D.verbOnName('close add', {sessions})),"
        f"D.verbQuestion(D.verbOnName('sleep billing', {sessions})),"
        f"D.verbQuestion(D.verbOnName('move flaky-ci', {sessions}))"
        "]"
    )
    assert got == [
        "Close add-health-endpoint-returns?",
        "Close which one?",
        "Put billing-export to sleep?",
        "Move flaky-ci to another computer?",
    ]


@needs_node
def test_the_phone_asks_reopen_restart_and_rename_to_in_plain_words():
    """judge 7 daily 1: a closed session is reopened, a downed agent's row
    offers its restart, a running one is only opened, and "rename … to …"
    names the new name."""
    data = json.loads(VERB_CASES.read_text())
    sessions = json.dumps(
        [
            dict(s, offer="Restart" if s["name"] == "flaky-ci" else "")
            for s in data["sessions"]
        ]
    )
    closed = json.dumps(data["closed"])
    got = run(
        "["
        f"D.verbQuestion(D.verbOnName('reopen release-notes', {sessions}, [], {closed})),"
        f"D.verbQuestion(D.verbOnName('restart flaky-ci', {sessions}, [], {closed})),"
        f"D.verbQuestion(D.verbOnName('reopen theme', {sessions}, [], {closed})),"
        f"D.verbQuestion(D.verbOnName('rename usage-report to usage-sql', {sessions}, [], {closed})),"
        f"D.verbQuestion(D.verbOnName('rename usage-report', {sessions}, [], {closed}))"
        "]"
    )
    assert got == [
        "Reopen release-notes?",
        "Restart flaky-ci?",
        "theme-toggle is open and running. Open it?",
        "Rename usage-report to usage-sql?",
        "Rename usage-report?",
    ]


def test_the_phone_buttons_rename_reopen_and_restart_on_the_session():
    src = DISPATCH.read_text()
    assert 'button("dsp-act is-primary", "Rename " + r.name + " to " + to' in src
    assert (
        '"/api/instances/" + encodeURIComponent(title) + "/rename", { to: to }' in src
    )
    assert 'button("dsp-act is-primary", "Reopen " + r.name' in src
    assert '"/api/recently-closed/" + encodeURIComponent(r.id) + "/reopen"' in src
    assert 'button("dsp-act is-primary", r.offer + " " + r.name' in src
    assert 'button("dsp-act", "Undo"' in src
    mobile = (STATIC / "mobile.js").read_text()
    assert (
        "restart: function (t) { var ro = restartOffer(instByTitle(t)); if (ro && !ro.busy) restartSession(t, ro.how); },"
        in mobile
    )


def test_send_asks_instead_of_dispatching_a_command_on_a_session():
    src = DISPATCH.read_text()
    assert "if (verbAskNow(text)) { paintPlan(); return; }" in src
    assert 'button("dsp-act", "Send it anyway"' in src
    assert 'button("dsp-act is-primary", "Open " + r.name' in src
    mobile = (STATIC / "mobile.js").read_text()
    assert "window.MindFlockDispatch.hooks({" in mobile


#: What the scratch app's POST /api/dispatch/preview answered for v1-fleet
#: (the desktop's vitest reads the same file).
PREVIEWS = json.loads(
    (ROOT / "frontend/src/__tests__/fixtures/v1FleetPreviews.json").read_text("utf-8")
)


@needs_node
def test_the_phone_line_says_what_is_sent_for_the_real_previews():
    """judge 10 newcomer 1-2, daily 3: the line names the place Send uses,
    a reply's kind and the project; a held line is sent held."""
    texts = [
        "use postgres for the dashboard stats",
        "no, don't add redis, use the cache we already have",
        "update the README in acme-web",
        "tomorrow morning, bump the dependencies in acme-web",
        "later: bump the node version in CI",
        "fix the typo in the README footer",
    ]
    pieces = [PREVIEWS[t]["pieces"][0] for t in texts]
    got = run(
        "[" + ",".join(f"D.planLine({json.dumps(p)}).where" for p in pieces) + "]"
    )
    assert got == [
        "→ worker-schema · as its answer: Postgres",
        "→ billing-export · answers No, with your words",
        "→ New session · update-readme-acme-web · in acme-web",
        "→ Scheduled · Once tomorrow at 9:00 · in acme-web",
        "→ Saved as an idea",
        "Not sure where this goes",
    ]
    held = pieces[-1]
    assert run(
        "[" + ",".join(f"D.choiceLabel({json.dumps(c)})" for c in held["choices"]) + "]"
    ) == ["New session in acme-web", "New session in acme-api"]
    preview = {"text": texts[-1], "pieces": [held]}
    body = run(f"D.sendBody({json.dumps(texts[-1])}, {json.dumps(preview)}, {{}})")
    assert body["pieces"] == [{"quote": held["quote"], "held": True}]


@needs_node
def test_move_it_stays_on_what_you_sent_and_keeps_it_as_an_idea():
    """Judge 10 D3: a session a piece wrongly started is still moved once its
    Undo has passed, and the move offers Keep it as an idea beside the
    sessions. Held pieces are sent elsewhere, not moved."""
    started = {"state": "sent", "to": {"kind": "new", "title": "fix-footer"}}
    assert labels(dict(started, undo={"can": False})) == ["Move it…"]
    got = run(
        "[D.moveRowLabel({state: 'sent'}, false, {kind: 'idea'}),"
        " D.moveRowLabel({state: 'sent'}, false, {kind: 'session', title: 'api-auth'}),"
        " D.moveRowLabel({state: 'held'}, true, {kind: 'idea'})]"
    )
    assert got == ["Keep it as an idea", "Send to api-auth", "Save as an idea"]


@needs_node
def test_the_phone_finds_a_computer_however_it_is_spaced_or_cased():
    """The top box's rule (pass-sessions): "move flaky-ci to mac mini" in any
    spelling of the computer; any other "to …" is still a task."""
    data = json.loads(VERB_CASES.read_text())
    s, c = json.dumps(data["sessions"]), json.dumps(data["computers"])
    got = run(
        "['mac mini', 'Mac-Mini', 'macmini', 'ethans mac mini', 'the cloud', 'pc']"
        f".map(w => {{ const a = D.verbOnName('move flaky-ci to ' + w, {s}, {c}); return a && a.computer; }})"
    )
    assert got == ["mac-mini", "mac-mini", "mac-mini", "mac-mini", None, None]


@needs_node
def test_bring_back_on_a_moved_session_is_bring_back_not_a_reopen():
    data = json.loads(VERB_CASES.read_text())
    away = data["sessions"] + [
        {
            "name": "ledger-sync",
            "title": "mac-mini::ledger-sync",
            "device_label": "mac-mini",
            "moved": {"from": "laptop", "reason": "you"},
        }
    ]
    closed = data["closed"] + [
        {"name": "ledger-sync", "title": "ledger-sync", "id": "c9", "exists": True}
    ]
    a, s, c = json.dumps(away), json.dumps(closed), json.dumps(data["computers"])
    got = run(
        f"(() => {{ const b = D.verbOnName('bring back ledger-sync', {a}, [], {s});"
        f" const r = D.verbOnName('reopen ledger-sync', {a}, [], {s});"
        " return [b.bringBack, b.tie, b.hits.map(h => h.title), b.closed, D.verbQuestion(b),"
        " !!r.bringBack, r.hits.map(h => h.title)]; })()"
    )
    assert got[:5] == [
        True,
        False,
        ["mac-mini::ledger-sync"],
        [False],
        "Bring back ledger-sync to this computer?",
    ]
    # "reopen" says what it says: the closed one comes first, as before.
    assert got[5] is False
    assert got[6][0] == "ledger-sync"


@needs_node
def test_the_phone_shows_the_kinds_rows_in_the_desktops_words():
    """brief w130: a reminder, a question about a session, a question to the
    tool and a command show on the phone as on the desktop."""
    got = run(
        "["
        "D.placeLabel({kind: 'remind', when: 'Once tomorrow at 9:00'}),"
        "D.placeLabel({kind: 'remind', when: ''}),"
        "D.choiceLabel({kind: 'remind', when: 'Once Thu 31 Dec at 9:00'}),"
        "D.kindAction({to: null, ask: 'status', look: 'search-index'}),"
        "D.kindAction({to: null, ask: 'help'}),"
        "D.kindAction({to: null, offer_help: true}).kind,"
        "D.kindAction({to: null, ask: 'command', command: {verb: 'restart', title: 'db-migration'}, why: 'w'}).words,"
        "D.serverCommandText({verb: 'reopen', title: 'mac-mini::ledger-sync', back: true}),"
        "D.serverCommandText({verb: 'rename', title: 'usage-report', to: 'usage-monthly'}),"
        "D.kindAction({to: {kind: 'idea'}, ask: 'help'})"
        "]"
    )
    assert got == [
        "Your list · remind you tomorrow at 9:00",
        "Your list · remind you with no date",
        "Add to your list · Thu 31 Dec at 9:00",
        {"kind": "open", "title": "search-index", "label": "Open search-index"},
        {"kind": "ask", "label": "Ask MindFlock"},
        "ask",
        "restart db-migration",
        "bring back ledger-sync",
        "rename usage-report to usage-monthly",
        None,
    ]


@needs_node
def test_the_phone_shows_judge_12s_kinds_in_the_desktops_words():
    """Needs you, a diff, a waiting question and a ship are rows of their
    own; delete is the close question (the words verbOnName reads)."""
    got = run(
        "["
        "D.kindAction({to: null, ask: 'needs_you'}),"
        "D.kindAction({to: null, ask: 'status', look: 'api-docs', look_tab: 'diff'}).label,"
        "D.kindAction({to: null, ask: 'status', look: 'billing-export', look_tab: 'question'}).label,"
        "D.kindAction({to: null, ask: 'command', command: {verb: 'ship', title: 'docs-refresh'}}).label,"
        "D.kindAction({to: null, ask: 'command', command: {verb: 'close', title: 'worker-api'}, why: 'w'}).words"
        "]"
    )
    assert got == [
        {"kind": "needs", "label": "Open Needs you"},
        "Open api-docs\u2019s diff",
        "Open billing-export\u2019s question",
        "Open docs-refresh to ship it",
        "close worker-api",
    ]


@needs_node
def test_the_phone_keeps_the_typed_words_over_a_reload_until_sent():
    got = run(
        "(() => { const m = {}; global.localStorage = {"
        " setItem: (k, v) => { m[k] = String(v); }, getItem: (k) => (k in m ? m[k] : null),"
        " removeItem: (k) => { delete m[k]; } };"
        " D.keepDraft('tell flaky-ci to retry'); const a = D.keptDraft();"
        " D.keepDraft('   '); const b = D.keptDraft();"
        " D.keepDraft('x'); D.keepDraft(''); const c = D.keptDraft();"
        " return [a, b, c]; })()"
    )
    assert got == ["tell flaky-ci to retry", "", ""]


def test_the_phones_picker_agrees_with_its_lines():
    """The phone's "New sessions start on" never says one computer while its
    lines say another: hidden until the lines are in and when none starts
    new work; the words' computer ("from your words") until a pick, which
    wins (the top box's pickerView)."""
    src = DISPATCH.read_text(encoding="utf-8")
    view = src[
        src.index("function whereView(text) {") : src.index(
            "function paintWhere(text) {"
        )
    ]
    assert "if (!pv || pv.text !== text) return null;" in view
    assert "if (!fresh.length) return null;" in view
    assert 'if (D.computer) return { key: D.computer, label: "", why: "" };' in view
    assert 'why: said[key].words ? "from your words" : ""' in view
    assert 'return { key: "", label: "Where each line says", why: "" };' in view
    paint = src[
        src.index("function paintWhere(text) {") : src.index("function paintPlan() {")
    ]
    assert "pick.value = view.key;" in paint
    assert 'here.value = "here";' in paint


def test_a_held_piece_offers_every_place_with_its_reason():
    """Up to three sessions and a new one, as the desktop (Dispatch.tsx
    HELD_CHOICES), each with the fact that tells it apart."""
    held = {
        "state": "held",
        "to": None,
        "undo": {"can": False},
        "choices": [
            {"kind": "session", "title": "a", "why": "changed cart.py 5 min ago"},
            {"kind": "session", "title": "b", "why": "waits on you"},
            {"kind": "session", "title": "c", "why": "its PR is open"},
            {"kind": "new"},
        ],
    }
    got = run(f"D.actionsFor({json.dumps(held)})")
    picks = [a for a in got if a["act"] == "pick"]
    assert [a["choice"] for a in picks] == [0, 1, 2, 3]
    assert [a.get("why", "") for a in picks] == [
        "changed cart.py 5 min ago",
        "waits on you",
        "its PR is open",
        "",
    ]
    assert [a["primary"] for a in picks] == [True, False, False, False]
