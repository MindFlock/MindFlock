"""Home on the phone (HOME-DESIGN.md step 8): mobile-thread.js's rules run
under node, and the page's wiring read as text.

The phone opens on Home's thread, the desktop's in one column; what needs
you is one line ("2 of yours need you · show"), never a stack of rows, with
no keyboard hints; a held part shows the server's places, at most four, each
with its reason; Undo is offered only when the server says it can; Home's
agent's close / delete / merge / push goes only on a person's press."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
THREAD = STATIC / "mobile-thread.js"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = (
        f"const T = require({json.dumps(str(THREAD))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def leg(**over):
    base = {
        "id": "l1",
        "text": "",
        "kind": "session",
        "session": "api-auth",
        "computer": "laptop",
        "this_computer": True,
        "state": "sent",
        "session_state": "working",
    }
    base.update(over)
    return base


@needs_node
def test_what_needs_you_is_the_one_list_with_its_first_cards():
    """Judge fault 1: Home's own "2 of yours need you" said a smaller number
    than the pill. Home shows the server's one list (GET /api/decisions,
    read by mobile-home.js): its count, its first cards, each opening the
    stack at that card."""
    assert run("[T.needsWords(1), T.needsWords(3)]") == ["1 needs you", "3 need you"]
    body = {
        "count": 5,
        "cards": [
            {
                "id": "a",
                "headline": "Allow npm test?",
                "session": {"title": "api-auth"},
            },
            {
                "id": "b",
                "headline": "Not sure where this goes: “x”",
                "session": None,
                "subject": "Home",
            },
            {
                "id": "c",
                "headline": "Who is it for?",
                "session": None,
                "subject": "Home",
            },
            {"id": "d", "headline": "d"},
        ],
    }
    got = run(f"T.needsRows({json.dumps(body)}, 3)")
    assert got["count"] == 5 and got["more"] == "and 2 more"
    assert [(r["id"], r["who"]) for r in got["rows"]] == [
        ("a", "api-auth"),
        ("b", "Home"),
        ("c", "Home"),
    ]
    assert run("T.needsRows(null, 3)") == {"count": 0, "rows": [], "more": ""}
    src = THREAD.read_text()
    assert "var body = Hm && Hm.decisions ? Hm.decisions() : null;" in src
    assert "St.open(id || undefined);" in src
    # The first-day words only while nothing waits.
    assert "!T.pending.length && !T.needCount) log.appendChild(firstDay());" in src
    # No keyboard hint anywhere on the phone's Home.
    for hint in ("Enter sends", "Shift+Enter", "Tab:", "Esc"):
        assert hint not in src


@needs_node
def test_entries_merge_by_id_and_live_messages_apply():
    got = run(
        "(() => {"
        " let p = {entries: [{id: 'a', at: 1, legs: []}, {id: 'b', at: 2, legs: []}], host: {}, agent: {}};"
        " p = T.applyLive(p, {type: 'entry', entry: {id: 'b', at: 2, legs: [], text: 'new'}});"
        " p = T.applyLive(p, {type: 'entry', entry: {id: 'c', at: 3, legs: []}});"
        " p = T.applyLive(p, {type: 'gone', ids: ['a']});"
        " return p.entries.map(e => e.id + (e.text || ''));"
        "})()"
    )
    assert got == ["bnew", "c"]


@needs_node
def test_a_held_part_shows_up_to_four_places_with_reasons():
    choices = [
        {
            "label": f"s{i}",
            "to": {"kind": "session", "title": f"s{i}", "why": f"why {i}"},
        }
        for i in range(6)
    ]
    got = run(
        f"T.heldChoices({json.dumps({'choices': choices})}).map(c => c.label + ':' + c.to.why)"
    )
    assert got == ["s0:why 0", "s1:why 1", "s2:why 2", "s3:why 3"]
    assert run("T.legActions({state: 'held', session: null})") == []


@needs_node
def test_a_good_send_is_two_lines():
    assert run(f"T.legWell({json.dumps(leg())})") is True
    assert run(f"T.legWell({json.dumps(leg(asking={'text': 'Allow?'}))})") is False
    assert run(f"T.legWell({json.dumps(leg(state='failed'))})") is False
    assert run(f"T.wellLine({json.dumps(leg())})") == "api-auth on laptop · working"


@needs_node
def test_a_computer_has_the_name_the_desktop_gives_it():
    """A Mac names itself "studio.local"; the desktop's Home and status bar
    say "studio". The phone says it the same way, so one computer never
    reads as two."""
    one = leg(computer="studio.local")
    assert run(f"T.wellLine({json.dumps(one)})") == "api-auth on studio · working"
    assert run(f"T.legPlace({json.dumps(one)})") == "api-auth · studio (this one)"
    assert run('T.computerWords("Studio.LOCAL")') == "Studio"
    assert run("T.computerWords(null)") == ""


@needs_node
def test_a_start_right_route_that_never_began_says_so_as_on_the_desktop():
    """start-right-everywhere: the desktop's line says "<name> has not
    started: ..." and what to do; the phone said "idle"."""
    stalled = leg(
        session_state="idle",
        start={
            "step": "started",
            "route": "Start right",
            "stalled": "api-auth has not started: its agent has not begun"
            " the first stop in 6 min",
            "stalled_how": "Open it, or stop the route.",
        },
    )
    assert run(f"T.startStalled({json.dumps(stalled)})") is True
    # Drawn whole, never folded to "api-auth on laptop · idle".
    assert run(f"T.legWell({json.dumps(stalled)})") is False
    going = leg(start={"step": "started", "route": "Start right"})
    assert run(f"T.startStalled({json.dumps(going)})") is False
    assert run(f"T.legWell({json.dumps(going)})") is True
    src = THREAD.read_text()
    assert 'if (startStalled(leg)) w = "has not started";' in src
    assert (
        'leg.start.stalled + "." + (leg.start.stalled_how ? " " + leg.start.stalled_how : "")'
        in src
    )


@needs_node
def test_buttons_come_from_the_servers_state():
    def ids(**over):
        return [a["id"] for a in run(f"T.legActions({json.dumps(leg(**over))})")]

    assert ids(state="waiting", undo={"can": True, "words": ""}) == ["undo", "open"]
    # Undo only when the server says it can.
    assert ids(state="waiting", undo={"can": False, "words": "it already went"}) == [
        "open"
    ]
    assert ids(state="failed") == ["again", "open"]
    assert ids(asking={"text": "Allow uv add redis?"}) == ["answer", "open"]
    assert (
        run(f"T.legMoving({json.dumps(leg(state='waiting', goes_at=104))}, 100000)")
        == "goes in 4 s"
    )


@needs_node
def test_the_field_offers_ask_home_only_while_homes_agent_is_on():
    assert run("T.fieldModes({enabled: false}).map(m => m[1])") == [
        "Best place",
        "New session",
    ]
    assert run("T.fieldModes({enabled: true}).map(m => m[1])") == [
        "Best place",
        "New session",
        "Ask Home",
    ]


@needs_node
def test_new_session_says_what_one_press_does():
    assert run("T.planButton([{action: 'new'}])") == "Start"
    assert (
        run("T.planButton([{action: 'new'}, {action: 'new'}, {action: 'continue'}])")
        == "Start 2, send 1 to a session that fits"
    )
    assert run("T.planButton([{action: 'continue'}])") == "Continue there"
    item = {
        "line": "add a retry",
        "action": "new",
        "repo": {"path": "/code/acme-api", "name": "acme-api"},
        "computer": {"name": "mac-mini", "this_computer": False},
        "name": "add-retry",
        "agent": "claude",
        "route": {"id": "", "label": "Just the agent"},
        "fits": [],
        "stops": [],
    }
    assert (
        run(f"T.newCardLine({json.dumps(item)})")
        == "acme-api · mac-mini · claude · Just the agent"
    )
    assert run(f"T.startItems([{json.dumps(item)}])") == [
        {
            "line": "add a retry",
            "action": "new",
            "repo": "/code/acme-api",
            "computer": "mac-mini",
            "name": "add-retry",
            "agent": "claude",
            "route": "",
            "options": {},
        }
    ]
    stop = dict(
        item, stops=[{"kind": "plain_folder", "words": "acme-api is a plain folder."}]
    )
    assert run(f"T.planStops([{json.dumps(stop)}]).length") == 1


@needs_node
def test_undos_words_come_back_above_the_words_in_the_field():
    assert run("T.withGivenBack('fix it', '')") == "fix it"
    assert run("T.withGivenBack('fix it', 'and more')") == "fix it\nand more"
    assert run("T.withGivenBack('fix it', 'fix it\\nand more')") == "fix it\nand more"


def test_close_delete_merge_push_go_only_on_a_persons_press():
    src = THREAD.read_text()
    assert "if (!ev || ev.isTrusted === false) return;" in src
    assert (
        'call("POST", "/api/home/confirm", { entry: entry.id, confirm: c.id, yes: yes })'
        in src
    )


def test_the_page_opens_on_home_and_the_list_comes_back_to_it():
    html = (STATIC / "mobile.html").read_text()
    assert (
        html.index('src="/mobile-thread.js"')
        < html.index('src="/mobile-dispatch.js"')
        < html.index('src="/mobile.js"')
    )
    src = THREAD.read_text()
    # First screen, unless the address names a place (a hash, or a session's
    # ?s= link: its terminal, not Home over it); sends say they came from the
    # phone; an answer-only phone gets no field.
    assert (
        "if (!location.hash && !linked) {\n"
        "        if (stackOpen()) T.away = true;\n        else show();" in src
    )
    # The link is noted before the read: mobile.js drops ?s= once it opened it.
    assert src.index("var linked = /[?&]s=[^&]/.test(location.search);") < src.index(
        "if (!location.hash && !linked)"
    )
    assert 'via: "phone"' in src
    assert (
        'call("GET", "/api/dispatch/settings").then(function () { T.canSend = true;'
        in src
    )
    dsp = (STATIC / "mobile-dispatch.js").read_text()
    assert (
        'var open = button("dsp-bar-open", "", function () { if (!thread()) show(false); });'
        in dsp
    )
    assert 'if (thread("new")) return;' in dsp
    mob = (STATIC / "mobile.js").read_text()
    assert (
        "window.MindFlockThread.hooks({ open: function (t) { if (instByTitle(t)) select(t); } });"
        in mob
    )


# ---- Before Home is the phone's first screen: what the phone could do the
# day before (the lead's three: pictures and the mic, New's card, answering).

DISPATCH = STATIC / "mobile-dispatch.js"
STACK = STATIC / "mobile-stack.js"


def test_the_field_attaches_and_listens_with_dispatchs_own_code():
    dsp = DISPATCH.read_text()
    assert "upload: upload, canSpeak: canSpeak, startSpeech: startSpeech," in dsp
    # Dispatch's own box listens through the same function.
    assert "D.rec = startSpeech(addWords, function (on) {" in dsp
    src = THREAD.read_text()
    assert "return D.upload(f).then(function (it) {" in src
    assert "T.rec = D.startSpeech(function (words) {" in src
    # A pasted picture is attached, as the paperclip would.
    assert 'field.addEventListener("paste", function (ev) {' in src
    assert "if (fs && fs.length) { ev.preventDefault(); attach(fs); }" in src
    # The page's own paste (a file into the open session) leaves Home's field alone.
    mob = (STATIC / "mobile.js").read_text()
    assert (
        'if (ev.target && ev.target.closest && ev.target.closest("#hth")) return;\n    var items = ev.clipboardData'
        in mob
    )
    # What is attached shows above the field, and goes with the send or start.
    assert src.index('var files = el("div", "hth-files hidden");') < src.index(
        'var field = el("textarea", "hth-field");'
    )
    assert "files: sendFiles(one.files)" in src
    assert "if (T.files.length) body.files = sendFiles(T.files);" in src


@needs_node
def test_what_is_attached_stays_when_a_send_fails():
    assert run(
        "T.sendFiles([{name: 'shot.png', path: '/hub/k7m2/shot.png', ref: 'file:k7m2', thumb: 'blob:x'}])"
    ) == [{"name": "shot.png", "path": "/hub/k7m2/shot.png"}]
    src = THREAD.read_text()
    # The files ride on the pending send: Send again resends them, Back in
    # the field puts them back above the field.
    assert '"sending", files: T.files };\n    T.files = [];' in src
    assert "T.files = (p.files || []).concat(T.files);" in src
    # A start that fails keeps them (only a good start clears them).
    start = src[
        src.index("  function start(anyway) {") : src.index("  function send() {")
    ]
    ok, bad = start.split("}, function (err) {")
    assert "T.files = [];" in ok and "T.files" not in bad


@needs_node
def test_new_session_waits_for_a_project_when_the_server_has_none():
    card = {
        "line": "add a retry to the image upload",
        "action": "new",
        "repo": None,
        "computer": {"name": "laptop", "this_computer": True},
        "name": "add-retry",
        "agent": "claude",
        "route": {"id": "", "label": "Just the agent"},
        "fits": [],
        "stops": [],
    }
    c = json.dumps(card)
    assert run(f"T.projectWord({c})") == "Pick a project"
    assert run(f"T.newCardLine({c})").startswith("Pick a project · This computer")
    assert run(f"T.projectWaits([{c}]).length") == 1
    # No project is a choice; pressing it lets Start go.
    picked = f"T.applyChanges([{c}], {{'{card['line']}': {{repo: null}}}})"
    assert run(f"{picked}[0].repo_picked") is True
    assert run(f"T.projectWaits({picked}).length") == 0
    assert run(f"T.projectWord({picked}[0])") == "No project"
    # A changed project drops the server's plain-folder stop on the old one.
    stopped = dict(
        card,
        repo={"path": "/code/notes", "name": "notes"},
        stops=[{"kind": "plain_folder", "words": "x"}],
    )
    s = json.dumps(stopped)
    assert (
        run(
            f"T.applyChanges([{s}], {{'{card['line']}': {{repo: {{path: '/code/acme-api', name: 'acme-api'}}}}}})[0].stops"
        )
        == []
    )
    src = THREAD.read_text()
    assert "planStops(items).length > 0 || waits.length > 0" in src
    assert '"Pick a project first (or No project)"' in src


@needs_node
def test_the_cards_sheets_offer_guesses_no_project_and_computers_that_can_start_work():
    card = {
        "line": "x",
        "repo": None,
        "computer": {"name": "laptop", "this_computer": True},
    }
    recent = {"repos": [{"path": f"/code/p{i}", "name": f"p{i}"} for i in range(10)]}
    rows = run(f"T.repoChoices({json.dumps(recent)}, {json.dumps(card)})")
    assert [r["label"] for r in rows] == [f"p{i}" for i in range(8)] + ["No project"]
    assert rows[-1]["repo"] is None
    with_repo = dict(
        card, repo={"path": "/code/p3", "name": "p3", "why": "Your usual project"}
    )
    rows = run(f"T.repoChoices({json.dumps(recent)}, {json.dumps(with_repo)})")
    assert rows[0] == {
        "label": "p3",
        "sub": "Your usual project",
        "repo": {"path": "/code/p3", "name": "p3"},
        "on": True,
    }
    assert "p3" not in [r["label"] for r in rows[1:]]
    comps = [
        {"name": "laptop", "this_computer": True, "on": True},
        {"name": "mac-mini", "this_computer": False, "on": False},
        {"name": "rig", "this_computer": False, "on": True, "can_host": False},
    ]
    got = run(f"T.computerChoices({json.dumps(comps)}, {json.dumps(card)})")
    assert [(r["label"], r["off"], r["on"]) for r in got] == [
        ("This computer", False, True),
        ("mac-mini", True, False),
    ]
    assert run("T.cleanName('  fix  the retry ')") == "fix-the-retry"
    src = THREAD.read_text()
    for opener in ("projectSheet(it); }", "computerSheet(it); }", "nameSheet(it); }"):
        assert opener in src


@needs_node
def test_answering_happens_under_the_entry_in_the_stacks_own_block():
    def ent(eid, legs):
        return {"id": eid, "at": 1, "legs": legs}

    asks = lambda lid: {"id": lid, "session": "api-auth", "asking": {"text": "Allow?"}}
    entries = [
        ent("a", [asks("l1")]),
        ent("b", [{"id": "l2", "session": "x"}]),
        ent("c", [asks("l3")]),
    ]
    e = json.dumps(entries)
    # The newest asking part, unless another was chosen and still asks.
    assert run(f"T.answerTarget({e}, '')") == "c/l3"
    assert run(f"T.answerTarget({e}, 'a/l1')") == "a/l1"
    assert run(f"T.answerTarget({e}, 'gone/l9')") == "c/l3"
    assert run("T.answerTarget([], '')") == ""
    src = THREAD.read_text()
    # Leaving for the stack or a sheet, Home steps aside (and comes back).
    assert "St.inline(T.abHost, title, stepAside);" in src
    # The stack's swipe hint: the card in Home is answered by its buttons.
    assert ".hth-ab .v1s-hint { display: none; }" in src
    # Not a second answer block: the stack draws its own card, guard and all.
    for own in ("abEl(", "/api/decisions/", "Yes in all"):
        assert own not in src
    stack = STACK.read_text()
    assert "mount: mount, open: open, close: close, inline: inline," in stack
    assert "if (!S.isOpen) { paintInline(force); return; }" in stack
    inline = stack[
        stack.index("  function paintInline(force) {") : stack.index(
            "  // ---- answering"
        )
    ]
    assert "S.shown = nextShowing(S.shown, guardCardFace(c)" in inline
    assert (
        "I.host.appendChild(cardEl(c, f));" in inline
        and "thumbs(btns, c, f);" in inline
    )
    # A sheet, a question sheet or the session takes the person out of Home first.
    assert (
        "if (!S.isOpen && S.inline) { leaveInline(); open(id); S.homeAfter = true; }"
        in stack
    )
    assert "function leave(fn) {\n    leaveInline();" in stack
    mob = (STATIC / "mobile.js").read_text()
    link = mob[
        mob.index("if (window.MindFlockThread) window.MindFlockThread.stepAside();") :
    ]
    # Home steps aside first, then the card opens, as a link (it ends on top).
    assert (
        link.index("window.MindFlockStack.open({ id: id, session: id, link: true });")
        < 400
    )


def test_text_shared_to_the_phone_lands_in_homes_field():
    dsp = DISPATCH.read_text()
    assert (
        "if (T && T.ready && T.ready() && T.prefill) return T.prefill(p.text, p.note);"
        in dsp
    )


@needs_node
def test_a_parts_words_leave_out_the_file_paths_the_server_added():
    files = json.dumps([{"name": "shot.png", "path": "/hub/k7m2/shot.png"}])
    assert (
        run(f"T.legWords('The Save button is cut off\\n/hub/k7m2/shot.png', {files})")
        == "The Save button is cut off"
    )
    assert run("T.legWords('fix it', [])") == "fix it"


@needs_node
def test_a_project_under_the_home_folder_is_written_with_a_tilde():
    recent = json.dumps(
        {
            "home": "/Users/me",
            "repos": [
                {"path": "/Users/me/code/acme-api", "name": "acme-api"},
                {"path": "/srv/acme-web", "name": "acme-web"},
            ],
        }
    )
    rows = run(f"T.repoChoices({recent}, {{line: 'x', repo: null}})")
    assert [r["sub"] for r in rows] == ["~/code/acme-api", "/srv/acme-web", ""]


@needs_node
def test_after_a_card_a_sheet_or_a_question_opened_from_home_the_person_is_back_in_home():
    # Nothing stepped aside: nothing comes back (a sheet opened from the
    # list closes onto the list).
    assert run("[T.back(), T.away()]") == [False, False]
    src = THREAD.read_text()
    # Home's card leaves for the stack's cards, its ⋯ sheet or the question
    # sheet by stepping aside, not by closing.
    assert "St.inline(T.abHost, title, stepAside);" in src
    assert "    hide();\n    T.away = true;" in src
    # Home's own "‹ Sessions" is the person choosing the list.
    # (and its history entry, when the list's bar opened it, goes too).
    assert (
        'button("hth-back", "", function () { forget(); hide(); dropEntry(); });' in src
    )
    stack = (STATIC / "mobile-stack.js").read_text()
    close = stack[
        stack.index("  function close(fromBack) {") : stack.index(
            "  function leave(fn) {"
        )
    ]
    assert "if (T && T.back) T.back();" in close
    leave = stack[
        stack.index("  function leave(fn) {") : stack.index("  // ---- the reads")
    ]
    # A session is where leave goes: Home stays aside, before the stack closes.
    assert leave.index("T.forget()") < leave.index("close(true);")
    page = (STATIC / "mobile.js").read_text()
    ask_close = page[
        page.index("  function askClose() {") : page.index("  // Answered (or sent)")
    ]
    assert "window.MindFlockThread.back()" in ask_close
    open_session = page[
        page.index("  function askOpenSession() {") : page.index(
            "  askLaterBtn.addEventListener"
        )
    ]
    assert open_session.index("MindFlockThread.forget()") < open_session.index(
        "askClose();"
    )
    select = page[
        page.index("  function select(title) {") : page.index(
            "  function select(title) {"
        )
        + 400
    ]
    assert "window.MindFlockThread.forget()" in select
    # A card link: Home is there again when the card closes.
    assert "window.MindFlockThread.stepAside();" in page
    # The card's ⋯ sheet from Home: Cancel closes the stack too, and an
    # answer from the sheet goes back to Home once it is in, not on to the
    # next card; a failed one stays on screen with its error.
    assert (
        "if (!S.isOpen && S.inline) { leaveInline(); open(id); S.homeAfter = true; }"
        in stack
    )
    assert "if (S.homeAfter && !quiet && S.isOpen) { close(); return; }" in stack
    ok = stack[
        stack.index("if (res.status >= 200 && res.status < 300 && j.ok !== false) {") :
    ]
    assert ok.index("if (S.homeAfter) { close(); return; }") < ok.index("S.id = next;")
    assert "S.isOpen = false;\n    S.homeAfter = false;" in close


# --------------------------------------------------------------------------- #
# Home's agent's answer, live, on the phone; Send now; Take it back
# --------------------------------------------------------------------------- #
@needs_node
def test_an_open_answer_shows_what_the_agent_does_now_and_the_time_so_far():
    r = {"state": "answering", "now": "Reading what api-auth last said", "since": 1000}
    assert run(
        "[T.replyOpen(%s), T.replyLine(%s, false), T.elapsedWords(1000, 1003000),"
        " T.elapsedWords(1000, 1012000), T.elapsedWords(1000, 1065000)]"
        % (json.dumps(r), json.dumps(r))
    ) == [True, "Reading what api-auth last said", "", "12 s", "1 min 5 s"]
    assert run(
        "[T.replyLine({state: 'waking'}, false), T.replyLine({state: 'answering'}, true),"
        " T.replyLine({state: 'waiting'}, false), T.replyLine({state: 'done'}, false),"
        " T.replyOpen({state: 'done'}), T.tookWords(19.4), T.tookWords(75)]"
    ) == [
        "Waking Home's agent…",
        "Home's computer is off: the answer comes when it is back.",
        "Home's agent has it next.",
        "",
        False,
        "Took 19 s",
        "Took 1 min 15 s",
    ]


def test_the_phone_draws_the_live_line_stop_and_how_it_got_this():
    src = THREAD.read_text()
    # One line that changes, the time so far beside it, Stop while it works.
    assert '"hth-live" + (r.queued ? " is-queued" : "")' in src
    assert 'live.appendChild(el("span", "hth-live-took", t));' in src
    assert 'call("POST", "/api/home/stop", { entry: entry.id })' in src
    # Stop is a person's press, never a script's.
    stop = src[src.index("function stopReply(") :]
    assert "ev.isTrusted === false" in stop[:200]
    # The answer lands whole under it, once sent; not while it works.
    assert 'if (r.text && !open) n.appendChild(el("div", "hth-reply", r.text));' in src
    # Under a finished answer: its steps, its time, behind one quiet press.
    assert '"How it got this " + (shown ? "▾" : "▸")' in src
    assert 'ol.appendChild(el("li", "hth-steps-took", took));' in src
    # The time so far keeps counting while an answer is open.
    assert "return replyOpen(e.reply) || e.legs.some(" in src
    # Never animated, never cut: the line wraps.
    css = src[src.index(".hth-live {") :]
    css = css[: css.index('",')]
    assert "animation" not in css and "text-overflow" not in css


@needs_node
def test_a_waiting_part_offers_undo_and_send_now_and_a_held_one_take_it_back():
    waiting = leg(
        state="waiting", batch="b1", seconds_left=4, undo={"can": True, "words": ""}
    )
    held = leg(state="held", batch="b1", undo={"can": True, "words": ""})
    group = leg(state="waiting", batch="", run="r1", undo={"can": True, "words": ""})
    got = run(
        "[%s, %s, %s].map(function (l) { return T.legActions(l).map(function (a) { return a.label; }); })"
        % (json.dumps(waiting), json.dumps(held), json.dumps(group))
    )
    assert got == [["Undo", "Send now", "Open"], ["Take it back"], ["Undo", "Open"]]
    src = THREAD.read_text()
    assert 'else if (a.id === "now") legAct(entry, leg, { act: "now" });' in src
    assert '(leg.state === "waiting" ? "→ " : "") + legPlace(leg)' in src


@needs_node
def test_a_picture_sent_from_home_shows_as_its_chip_on_the_phone_too():
    assert run("T.codeParts('why file:2wt2 fails?')") == [
        {"text": "why "},
        {"text": "file:2wt2", "code": "file:2wt2"},
        {"text": " fails?"},
    ]
    assert run("T.codeParts('open file:line and a/file:2wt2')") == [
        {"text": "open file:line and a/file:2wt2"}
    ]
    src = THREAD.read_text()
    # Where the code stands: its name (the server's) and small picture,
    # opening it; gone from Shared files, said so; never the bare code alone.
    assert 'n.appendChild(textWithFiles("hth-text", e.text, e.files));' in src
    assert '"/api/hub/items/" + encodeURIComponent(local[1]) + "/raw"' in src
    assert 'code + " · not in Shared files"' in src
    # The "With …" line keeps only files without a code: never listed twice.
    assert (
        "var paths = (e.files || []).filter(function (f) { return f && !f.code; });"
        in src
    )


# --------------------------------------------------------------------------- #
# The phone's links: #home opens Home; a card link ends on top of Home
# --------------------------------------------------------------------------- #
@needs_node
def test_the_home_hash_names_home():
    assert run(
        "['#home', '#home/', '#HOME', '#homework', '#needs-you', '', '#card=x']"
        ".map(T.isHomeHash)"
    ) == [True, True, True, False, False, False, False]
    src = THREAD.read_text()
    mount = src[src.index("  function mount() {") : src.index("  return {\n    mount:")]
    # Read at load and on each change of the address; the hash is cleared.
    assert "if (isHomeHash(location.hash)) clearHash();" in mount
    assert 'window.addEventListener("hashchange", function () {' in mount
    assert "goHome();" in mount


@needs_node
def test_home_never_covers_a_card_the_address_opened():
    src = THREAD.read_text()
    # Back from a card while another card is open: Home waits under it.
    back = src[src.index("  function back() {") : src.index("  function forget()")]
    assert back.index("if (stackOpen()) return false;") < back.index("T.away = false;")
    # Home's first read, after a fresh /m#card=… cleared the address: Home
    # goes under the card, not over it.
    mount = src[src.index("  function mount() {") : src.index("  return {\n    mount:")]
    assert "if (stackOpen()) T.away = true;\n        else show();" in mount
    # Nothing aside, nothing open: back does nothing.
    assert run("[T.back(), T.away()]") == [False, False]


def test_home_lies_under_the_phones_head_so_its_pills_stay_pressable():
    home_js = (STATIC / "mobile-home.js").read_text()
    # The head's height, for Home's top (0 where the head is not shown).
    assert (
        'document.documentElement.style.setProperty("--v1-head-h", (bar.offsetHeight || 0) + "px");'
        in home_js
    )
    assert "headHeight(els && els.loop ? els.loop.parentNode : null);" in home_js
    css = THREAD.read_text()
    assert "top: var(--v1-head-h, 0px); z-index: 40;" in css
    # A pill from Home: Need you steps Home aside for the cards (back when
    # they close); another pill is the person choosing that list.
    pills = home_js[home_js.index("  function pillFromHome(key) {") :]
    pills = pills[: pills.index("\n  }\n")]
    assert 'if (key === "needs") { if (T.stepAside) T.stepAside(); return; }' in pills
    assert pills.index("T.forget()") < pills.index("T.hide()")
    click = home_js[home_js.index("pillFromHome(p.key);") :][:200]
    assert click.index("pillFromHome(p.key);") < click.index("show(")


def test_home_opened_from_the_list_holds_a_history_entry_back_closes():
    """The list's bar and + open Home with an entry of its own, so the
    phone's Back closes Home instead of leaving the page (the journey:
    tests/e2e/test_leaving_and_returning.py). ‹ Sessions takes the entry
    with it; a card over Home keeps it (its own entry pops first); Home as
    the first screen holds none."""
    src = THREAD.read_text()
    opener = src[src.index("  function open(mode) {") :]
    opener = opener[: opener.index("\n  }\n")]
    assert 'history.pushState({ mfHome: true }, "");' in opener
    assert "if (!T.history" in opener
    pop = src[src.index("  function onPop() {") :]
    pop = pop[: pop.index("\n  }\n")]
    assert "if (!T.history || (history.state && history.state.mfHome)) return;" in pop
    assert "if (T.open) { forget(); hide(); }" in pop
    assert 'window.addEventListener("popstate", onPop);' in src
    assert (
        'var back = button("hth-back", "", function () { forget(); hide(); dropEntry(); });'
        in src
    )
    # The first screen is show(), not open(): no entry of its own.
    first = src[src.index("    read().then(function () {") :][:300]
    assert "else show();" in first
    bar = (STATIC / "mobile-dispatch.js").read_text()
    assert "(T.open || T.show)(mode)" in bar


@needs_node
def test_a_part_taken_back_says_what_became_of_it_in_the_servers_words():
    # u10: a held part taken back read "Kept as an idea · taken back" (its
    # kind, idea) though its words were back in the box; the desktop shows
    # the server's undo words (HomeThread "gone").
    back = leg(
        state="undone",
        kind="idea",
        session="",
        undo={"can": False, "words": "Back in the box: it never went anywhere."},
    )
    bare = leg(state="undone", kind="idea", session="", undo=None)
    assert run(
        "[T.wellLine(%s), T.wellLine(%s)]" % (json.dumps(back), json.dumps(bare))
    ) == [
        "Back in the box: it never went anywhere.",
        "Taken back.",
    ]
    src = THREAD.read_text()
    assert (
        '} else if (leg.state === "undone") {\n      head.appendChild(el("span", "hth-why", goneWords(leg)));'
        in src
    )


@needs_node
def test_a_first_open_says_work_happens_in_a_project_folder():
    # u10's walk: 0 projects, 0 sessions, and nothing said work needs a
    # project folder. Only when both counts are known and 0.
    def first(sessions, projects):
        return run(
            "(function () { global.window = { MindFlockHome: { sessionCount: function () { return %s; } },"
            " MindFlockProjects: { pill: function () { return { n: %s }; } } };"
            " return T.firstOpen(); })()" % (json.dumps(sessions), json.dumps(projects))
        )

    assert [first(0, 0), first(1, 0), first(0, 1), first(None, 0), first(0, None)] == [
        True,
        False,
        False,
        False,
        False,
    ]
    assert (
        run("T.FIRST_WHERE")
        == "Choose a folder to start: New session \u2192 Pick a project \u2192 Choose a folder\u2026"
    )


def test_the_attach_buttons_show_a_paper_clip_not_the_shared_files_folder():
    # u10's walk: the attach button looked like a folder.
    for name in ("mobile-thread.js", "mobile-dispatch.js"):
        src = (THREAD.parent / name).read_text()
        assert 'clip.appendChild(icon("attach", 18));' in src
        assert 'clip.appendChild(icon("shared", 18));' not in src
