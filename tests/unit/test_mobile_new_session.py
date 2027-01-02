"""Starting a session from the phone (`/m`): structural contract checks.

Until this, the mobile head said *"No sessions yet. Create one from the desktop
view."* — it could drive every session on the flock and start none of them. The
Describe box (`POST /api/session-plan`) is what made that fixable: one sentence
fills in the same form fields the desktop New Session dialog owns, so the phone
needs two questions and no folder picker, no template list, no launch flags.

The load-bearing assertions here are the two safety properties, not the layout:

1. **The confirm gate.** A plan may propose a folder that does not exist yet,
   and creating a directory is the one thing it proposes that outlives the
   session — closing a session takes its worktree with it, but nobody ever comes
   back for the folder. So **Start refuses while the tick naming that folder is
   unticked**, and these tests exist so the gate cannot be deleted, defaulted on,
   or routed around without something going red.

2. **No folder NAME reaches ``POST /api/instances``.** ``_prepare_plain_repo``
   realpaths whatever it is handed against the *server's* cwd and then
   ``makedirs`` it, which is how typing ``api`` into the desktop dialog once
   created a ``MindFlock/api`` directory. Every folder this page can send came
   out of a walk of the filesystem the server did itself.

Same idiom as ``test_frontend_mobile.py``: ``mobile.{html,js,css}`` are
hand-written and ship exactly as served (no bundler, no build step), so the
wiring is pinned as text.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.web import server

client = TestClient(server.app)


def _js() -> str:
    return client.get("/mobile.js").text


def _html() -> str:
    return client.get("/m").text


def _css() -> str:
    return client.get("/mobile.css").text


def _start_fn(js: str) -> str:
    """The body of mobile.js's ``startSession``. It takes ``startAnyway``: the
    memory confirm's "Start anyway" calls it again with ``true``."""
    body = js.split("  function startSession(startAnyway) {")[1]
    return body.split("\n  function ")[0]


# --------------------------------------------------------------------------- #
# The entry points
# --------------------------------------------------------------------------- #
def test_mobile_has_a_new_session_entry_point():
    html = _html()
    # The "+" lives in the top bar rather than the git action row: that row acts
    # on the selected session and disables itself when there isn't one, which is
    # exactly the case this button exists for.
    assert 'id="new-btn"' in html
    assert 'id="new-sheet"' in html
    js = _js()
    assert (
        'document.getElementById("new-btn").addEventListener("click", openNewSheet);'
        in js
    )


def test_mobile_empty_placeholder_is_the_button_now():
    html = _html()
    # "Create one from the desktop view" is the one instruction a first-run user
    # holding a phone cannot follow.
    assert "Create one from the desktop view" not in html
    assert 'button type="button" id="empty"' in html
    assert 'emptyEl.addEventListener("click", openNewSheet);' in _js()
    # A button has to be un-styled back into the sentence it looks like, and then
    # marked as tappable — otherwise it is the old message with extra steps.
    empty_rule = _css().split("#empty {")[1].split("}")[0]
    assert "border: 0" in empty_rule
    assert "text-decoration: underline" in empty_rule


def test_mobile_new_sheet_reuses_the_bottom_sheet_pattern():
    html = _html()
    # Same .sheet / .sheet-box / .sheet-actions the commit sheet uses.
    assert '<div id="new-sheet" class="sheet hidden">' in html
    assert html.count('class="sheet-box"') >= 2


# --------------------------------------------------------------------------- #
# Two screens, one input each
# --------------------------------------------------------------------------- #
def test_mobile_new_sheet_is_two_screens_one_input_each():
    html = _html()
    for el in (
        'id="new-step1"',  # the sentence
        'id="new-text"',
        'id="new-go"',
        'id="new-cancel"',
        'id="new-step2"',  # the review
        'id="new-title"',
        'id="new-prompt"',
        'id="new-folder"',
        'id="new-back"',
        'id="new-start"',
        'id="new-folders"',  # the folder list (fallback + correction)
        'id="new-folder-list"',
    ):
        assert el in html, el
    # Only step 1 is visible on open; the other two screens start hidden.
    assert '<div id="new-step2" class="hidden">' in html
    assert '<div id="new-folders" class="hidden">' in html


def test_mobile_review_screen_shows_the_typed_sentence_as_the_prompt():
    js = _js()
    # The sentence IS the session's first prompt when the model didn't write one
    # — it is already an instruction, and an agent started with nothing to do is
    # worse than one started with the words that asked for it.
    assert "prompt: j.prompt || text," in js
    # ...and it is editable, not just displayed: what is in the box at Start time
    # is what gets sent.
    assert "newPlan.prompt = newPromptEl.value;" in js
    assert "function harvestPlan(" in js


def test_mobile_review_screen_has_one_mode_line():
    js = _js()
    assert "function modeLine(" in js
    for phrase in (
        '"A new folder"',
        '". The agent works in it directly."',
        # The default, in the desktop's own words (SPEC §9, §10).
        '"It starts on its own branch. Your folder stays as it is."',
        '"It works in your folder itself, on its current branch."',
        # Said BEFORE Start, as a warning, for a folder with no git.
        'NOT_GIT_LINE = "This folder is not a git project. The agent would'
        ' change your files directly.";',
    ):
        assert phrase in js, phrase
    # The retired word "worktree" is not what the phone says any more.
    mode = js.split("  function modeLine(p) {")[1].split("\n  }")[0]
    assert "worktree" not in mode
    # The server's own note is shown as well — it is the only sentence composed
    # from resolved facts (and the only one that can explain a clamp) — minus its
    # leading preamble, which tells the reader to "press Create" and there is no
    # Create button on this page.
    assert "newNoteEl.textContent = planNote(p.note);" in js
    assert (
        'NOTE_PREAMBLE = "Filled in from what you typed — check it and press Create. "'
        in js
    )
    # By exact prefix: if note_for's wording ever changes, the sentence comes
    # back rather than this silently eating a different one.
    assert "t.indexOf(NOTE_PREAMBLE) === 0 ? t.slice(NOTE_PREAMBLE.length) : t;" in js


def test_mobile_note_preamble_matches_the_server_that_writes_it():
    """The dropped sentence is the real one `note_for` emits, not a guess."""
    from backend.web.core import session_plan

    note = session_plan.note_for(
        rel="~/code/x",
        is_new=True,
        is_git=False,
        has_commits=False,
        want_worktree=False,
        in_place=True,
        init_repo=False,
        git_ok=True,
        chosen=None,
    )
    # Read out of the shipped JS rather than retyped here: a copy of the string
    # in this file would be a second place for it to drift.
    preamble = _js().split('var NOTE_PREAMBLE = "')[1].split('";')[0]
    assert note.startswith(preamble)
    # ...and dropping it leaves the part worth reading on a phone.
    assert note[len(preamble) :].startswith("Using ~/code/x")


# --------------------------------------------------------------------------- #
# The plan turn
# --------------------------------------------------------------------------- #
def test_mobile_new_session_asks_the_plan_route():
    js = _js()
    assert 'fetch(devicePath(dev, "/api/session-plan"), {' in js
    assert "body: JSON.stringify({ text: text.slice(0, PLAN_MAX_CHARS) })," in js
    # session_plan.MAX_SENTENCE, matched by the box's own maxlength.
    assert "PLAN_MAX_CHARS = 2000" in js
    assert 'maxlength="2000"' in _html()


def test_mobile_plan_button_shows_a_pending_state():
    js = _js()
    # A real model turn is ~10-25s; a button that never changes reads as a hung
    # page. Same 8s relabel the desktop Describe button does.
    assert "NEW_SLOW_MS = 8000" in js
    assert 'setPlanBusy(true, "Reading…");' in js
    assert 'newGoBtn.textContent = "Still reading…";' in js
    assert "newGoBtn.disabled = on;" in js


def test_mobile_plan_answers_are_sequence_guarded():
    js = _js()
    # Closing the sheet bumps the counter, which makes a late answer a no-op
    # whenever it lands — the subprocess is a read-only one-shot and runs to its
    # own timeout either way.
    assert "planSeq += 1;" in js
    assert js.count("if (seq !== planSeq) return;") >= 2


def test_mobile_plan_answer_defaults_are_the_fail_safe_direction():
    js = _js()
    # An absent `in_place` means in-place: of the two ways to be wrong about a
    # missing value, only `false` opens a worktree and writes a branch into
    # somebody's repo.
    assert "in_place: j.in_place !== false," in js
    # An absent `folder_exists` means the folder is NOT there. Being wrong that
    # way costs one extra tick on a folder that already exists; the other way
    # round is a directory created on the user's disk with nobody confirming it.
    assert "folder_exists: j.folder_exists === true," in js


# --------------------------------------------------------------------------- #
# No model? Not a dead end.
# --------------------------------------------------------------------------- #
def test_mobile_plan_failure_reaches_the_folder_list():
    js = _js()
    # /api/session-plan answers 502 with one human sentence when there is no CLI
    # installed, when it times out, or when the answer can't be read. On a phone
    # that must not be the end of the road: the sentence is shown and the folder
    # list takes over inside the same sheet.
    plan_fn = js.split("  function describeIt() {")[1].split("\n  function ")[0]
    assert "loadFolders(" in plan_fn
    assert 'errText(err, "couldn\'t read that")' in plan_fn
    assert 'fetch(devicePath(newTarget, "/api/repos/suggest"))' in js
    # The typed sentence still becomes the prompt on the manual path.
    assert "prompt: (newPlan && newPlan.prompt) || newTextEl.value.trim()," in js


def test_mobile_folder_list_is_reachable_from_the_review_screen():
    js = _js()
    # A plan that picked the wrong repo has to be correctable without a desktop.
    assert 'newFolderBtn.addEventListener("click", function () {' in js
    # The "2" is which screen Back returns to — see
    # test_mobile_folder_list_back_returns_to_the_screen_it_came_from.
    assert 'loadFolders("Pick the folder this session should work in.", 2);' in js


def test_mobile_folder_rows_are_built_as_text():
    js = _js()
    # Directory names off the user's own disk reach the DOM as text, the same
    # rule the diff panel holds for repo content.
    row_fn = js.split("  function folderRow(row) {")[1].split("\n  function ")[0]
    assert "name.textContent = row.name || row.path" in row_fn
    assert "innerHTML =" not in row_fn


def test_mobile_hand_picked_folder_mirrors_the_create_route_clamp():
    js = _js()
    # A non-git folder has no HEAD to fork a worktree from and the server forces
    # in-place, so a review screen that said "worktree" over it would promise
    # something the 202 quietly does not do.
    assert "in_place: !git || !!(newPlan && newPlan.asked_in_place)," in js
    # git init is never ticked for a folder chosen off a list of folders that
    # already exist — that is a decision nobody made.
    assert "init_repo: false," in js


# --------------------------------------------------------------------------- #
# THE CONFIRM GATE
# --------------------------------------------------------------------------- #
def test_mobile_start_is_guarded_by_the_confirm_tick():
    """The gate, pinned at its narrowest point: Start cannot reach the create
    route while a not-yet-existing folder is unconfirmed."""
    js = _js()
    assert "function startBlockReason(" in js
    assert "if (!p.folder_exists && !newConfirmEl.checked)" in js
    start_fn = _start_fn(js)
    # The guard runs FIRST and returns — the POST is downstream of it, so the
    # gate cannot be bypassed by any path through this function.
    assert "var blocked = startBlockReason(newPlan);" in start_fn
    assert "if (blocked) { newError(blocked); return; }" in start_fn
    assert start_fn.index("startBlockReason(") < start_fn.index('"/api/instances"')
    # The memory confirm's Start anyway is a second startSession call, so it
    # passes the same guard rather than POSTing around it.
    assert "memoryConfirm(err, function () { startSession(true); })" in start_fn
    # And there is exactly one place that creates a session in a folder the
    # person named. The one other create is Left over's Start a session here
    # (startInFolder): in place, in the folder Put back just returned, and it
    # never asks for a folder to be made, so a missing one is refused ("No
    # folder at …") and the tick above has nothing to guard there.
    assert js.count('fetch(devicePath(p.device, "/api/instances"), {') == 1
    assert js.count('fetch("/api/instances", {') == 1
    start_in = js[js.index("function startInFolder(") :]
    start_in = start_in[: start_in.index("\n  }\n")]
    assert 'fetch("/api/instances", {' in start_in
    assert "in_place: true" in start_in and "create_folder" not in start_in


def test_mobile_confirm_tick_defaults_off_and_names_the_folder():
    js = _js()
    html = _html()
    # Unticked for every plan that lands, including a second plan naming the
    # same folder: the tick means "I read THIS folder name and said yes".
    assert "newConfirmEl.checked = false;" in js
    assert (
        'newConfirmLabel.textContent =\n      "Create the folder " + '
        "(p.folder_display || p.repo_path" in js
    )
    # Shown only when the folder isn't there yet.
    assert 'newConfirmRow.classList.toggle("hidden", !!p.folder_exists);' in js
    # The markup ships unchecked — nothing to un-tick on first render.
    confirm_input = html.split('id="new-confirm"')[0].rsplit("<input", 1)[1]
    assert "checked" not in confirm_input


def test_mobile_confirm_refusal_says_why_and_names_the_folder():
    js = _js()
    # A sentence, not a disabled button: a greyed-out control with no
    # explanation is the version of a safety gate people learn to ignore.
    assert '"This would create " + (p.folder_display || p.repo_path) +' in js
    assert "tick the box to confirm that folder first." in js
    assert "newStartBtn.disabled = true;" in js  # only while the POST is in flight
    assert "newStartBtn.disabled = false;" in js


def test_mobile_confirm_copy_separates_the_directory_from_git_init():
    html = _html()
    # "Create a git repo in this folder" (init_repo) and "create the folder" are
    # different things and can both be true at once. The gate is about the
    # directory; the copy has to say so where the tick is.
    hint = html.split('id="new-confirm-row"')[1].split("</label>")[0]
    assert "makes\n                the directory itself" in hint
    assert "not the same thing as creating a\n                git repo" in hint
    # ...and the mode line says the other half when a plan asks for both.
    assert '", with a git repo created inside it"' in _js()


def test_mobile_confirm_gate_is_visually_a_question_not_prose():
    css = _css()
    rule = css.split(".new-confirm {")[1].split("}")[0]
    assert "border:" in rule and "background:" in rule
    # 20px, not the ~13px a phone renders by default.
    box = css.split(".new-confirm input {")[1].split("}")[0]
    assert "width: 20px" in box and "height: 20px" in box


# --------------------------------------------------------------------------- #
# Creating the session
# --------------------------------------------------------------------------- #
def test_mobile_create_sends_five_keys_and_no_more():
    js = _js()
    start_fn = _start_fn(js)
    for key in (
        "title: p.title,",
        "repo_path: p.repo_path,",
        "prompt: p.prompt,",
        "in_place: !!p.in_place,",
        "init_repo: !!p.init_repo,",
        "from_main: true,",
    ):
        assert key in start_fn, key
    # Three that ride along only when they mean something: create_folder for a
    # folder the confirm gate named, profile_model for a model actually
    # picked, start_anyway on the memory confirm's retry.
    assert "}, p.folder_exists ? {} : { create_folder: true }," in start_fn
    assert "model ? { profile_model: model } : {}," in start_fn
    assert "startAnyway === true ? { start_anyway: true } : {}))," in start_fn
    assert start_fn.count("start_anyway:") == 1
    assert start_fn.count("create_folder:") == 1
    assert start_fn.count("profile_model:") == 1
    # Every one of these inherits the user's configured default when the key is
    # absent, which is exactly why the phone doesn't ask about any of them.
    for key in (
        "program",
        "launch_args",
        "profile_id",
        "provisioned",
        "workspace_strategy",
    ):
        assert '"%s"' % key not in start_fn, key
        assert "%s:" % key not in start_fn, key


def test_mobile_create_never_sends_a_bare_folder_name():
    js = _js()
    # There is no free-text folder input on the page at all — the folder line in
    # step 2 is a BUTTON into a server-built list.
    html = _html()
    assert '<button type="button" id="new-folder" class="new-row">' in html
    assert 'id="new-folder"' not in html.replace(
        '<button type="button" id="new-folder" class="new-row">', ""
    )
    # And the create path refuses anything that isn't absolute anyway: a bare
    # name is realpath'd against the SERVER's cwd and then makedirs'd.
    assert 'if (!p.repo_path || p.repo_path.charAt(0) !== "/")' in js


def test_mobile_create_keeps_the_sheet_open_on_failure():
    js = _js()
    start_fn = _start_fn(js)
    # A 409 on a duplicate name is fixed by editing the name on screen, and
    # #status lives behind this sheet where nobody could read it.
    # rsplit: the inner ``r.json().catch(…)`` is the response-parsing idiom every
    # fetch on this page uses, not the failure handler.
    fail = start_fn.rsplit(".catch(", 1)[1]
    assert "closeNewSheet();" not in fail
    assert "newError(" in fail
    # apiError: an Error carrying the status + body, so the memory confirm can
    # read a 409 ``memory_confirm`` off it.
    assert 'if (!r.ok) throw apiError((j && j.error) || "create failed (' in start_fn


def test_mobile_create_selects_the_new_session_when_it_lands():
    js = _js()
    # POST /api/instances answers 202: the instance registers as Loading and its
    # real start runs in a background task, so the row arrives a poll later.
    assert "function claimPending(" in js
    assert "claimPending();" in js
    claim = js.split("  function claimPending() {")[1].split("\n  function ")[0]
    assert "select(title);" in claim
    # The TITLE comes back from the server — an auto-named session can be
    # re-numbered under the engine lock, and waiting for a name we invented
    # would be waiting for a row that never appears.
    assert "var title = (j && j.title) || p.title;" in js
    # A create that fails after its 202 never joins the list, and nothing here
    # listens for session.create_failed, so the wait is bounded.
    assert "PENDING_NEW_MS = 120000" in js
    assert "didn't start — open it on the desktop to see why" in claim


# --------------------------------------------------------------------------- #
# Phone details that are not optional
# --------------------------------------------------------------------------- #
def test_mobile_new_sheet_inputs_clear_the_ios_zoom_floor():
    css = _css()
    rule = css.split("#new-text, #new-title, #new-prompt, #new-mkdir-name {")[1].split(
        "}"
    )[0]
    # Below 16px iOS Safari zooms the whole page on focus.
    assert "font-size: 16px" in rule


def test_mobile_new_sheet_survives_the_soft_keyboard():
    css = _css()
    js = _js()
    # #app is already sized to the visual viewport, so max-height:100% is the
    # keyboard-aware height: the box scrolls inside it instead of running off
    # the bottom. Scoped to this sheet — the commit sheet is a single field that
    # must keep growing with its message.
    rule = css.split("#new-sheet .sheet-box {")[1].split("}")[0]
    assert "max-height: 100%" in rule
    assert "overflow-y: auto" in rule
    # The safe-area inset still comes from the shared .sheet-box rule.
    assert "env(safe-area-inset-bottom)" in css.split(".sheet-box {")[1].split("}")[0]
    # Focusing any field in the sheet re-applies the viewport, the same nudge the
    # compose box gets (focusin/focusout bubble, so one pair covers them all).
    assert "function nudgeViewport(" in js
    assert 'newSheet.addEventListener("focusin", nudgeViewport);' in js
    assert 'newSheet.addEventListener("focusout", nudgeViewport);' in js
    assert 'composeEl.addEventListener("focus", nudgeViewport);' in js


def test_mobile_new_sheet_dismisses_like_the_commit_sheet():
    js = _js()
    assert (
        'newSheet.addEventListener("click", function (ev) {\n'
        "    if (ev.target === newSheet) closeNewSheet();" in js
    )
    # Enter continues, Shift+Enter keeps editing — the same bargain the compose
    # box strikes on the same keyboard.
    assert (
        'newTextEl.addEventListener("keydown", function (ev) {\n'
        '    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); describeIt(); }'
        in js
    )


def test_mobile_new_session_js_is_still_es5_shaped():
    """mobile.js ships exactly as written — no bundler, no transpile step."""
    js = _js()
    section = js.split('// --- new session ("+")')[1].split("// --- wiring")[0]
    for banned in ("=>", "const ", "let ", "async ", "await ", "..."):
        assert banned not in section, banned


# --------------------------------------------------------------------------- #
# The session you just created is still being provisioned
# --------------------------------------------------------------------------- #
def test_mobile_does_not_attach_while_the_instance_is_still_loading():
    """``POST /api/instances`` registers the instance as Loading *before* it
    answers 202, and ``GET /api/instances`` lists it on the very next poll — so
    "there is a row" is not "there is a PTY". Attaching that early gets the
    socket closed with 4409, which ``onclose`` treats as terminal."""
    js = _js()
    # The status the row actually carries, read the way activityOf reads its
    # activity (`nextAct` already keys off this exact value).
    assert "function statusOf(" in js
    assert 'return statusOf(title) === "loading";' in js
    select_fn = js.split("  function select(title) {")[1].split("\n  }\n")[0]
    assert "if (isLoading(title)) {" in select_fn
    # The guard is upstream of the only connect() in select(), so no path
    # through this function opens a websocket to a workspace that isn't there.
    # (Anchored with its indentation: "disconnect();" contains "connect();".)
    assert select_fn.count("\n      connect();") == 1
    assert select_fn.index("isLoading(title)") < select_fn.index("\n      connect();")
    assert "awaitingReady = title;" in select_fn


def test_mobile_loading_attach_is_retried_by_a_poll_tick():
    js = _js()
    # The recovery has to be driven by something that RE-FIRES. Re-picking the
    # same session can't: select() early-returns on the current title, a re-pick
    # of the selected <option> fires no `change` event, and renderPicker only
    # re-selects when poll's signature moves — attnRank does not move when a
    # status leaves "loading". Before this, the 4409 was permanent and the phone
    # kept a blank terminal for the session it had just started.
    assert "function attachWhenReady(" in js
    poll_fn = js.split("  function poll() {")[1].split("\n  }\n")[0]
    assert "attachWhenReady();" in poll_fn
    # After claimPending, which is what selected the new session this tick.
    assert poll_fn.index("claimPending();") < poll_fn.index("attachWhenReady();")
    attach = js.split("  function attachWhenReady() {")[1].split("\n  }\n")[0]
    assert "if (isLoading(current)) return;" in attach
    assert "connect();" in attach
    assert attach.index("if (isLoading(current)) return;") < attach.index("connect();")
    # A selection that moved on is not this wait's business any more.
    assert "if (awaitingReady !== current)" in attach


def test_mobile_provisioning_line_outlives_the_create_flash():
    js = _js()
    # flashStatus("starting X…") arms a 2500ms clear; the provisioning line for
    # that same session goes up ~1s later, and the flash then wiped it — leaving
    # a blank black terminal with no message at all on a first-run phone.
    set_status = js.split("  function setStatus(msg) {")[1].split("\n  }\n")[0]
    assert (
        "if (statusFlashTimer) { clearTimeout(statusFlashTimer); statusFlashTimer = null; }"
        in set_status
    )
    # So the wait itself is a plain status, not a flash.
    select_fn = js.split("  function select(title) {")[1].split("\n  }\n")[0]
    assert "flashStatus(" not in select_fn


# --------------------------------------------------------------------------- #
# The create is sequence-guarded, like the plan
# --------------------------------------------------------------------------- #
def test_mobile_create_is_sequence_guarded_in_both_branches():
    """Tap Start, dismiss the sheet mid-POST, tap "+" and start typing: the
    first create's answer must not touch the sheet the user is now in."""
    js = _js()
    close_fn = js.split("  function closeNewSheet() {")[1].split("\n  }\n")[0]
    assert "startSeq += 1;" in close_fn
    start_fn = _start_fn(js)
    assert "var seq = ++startSeq;" in start_fn
    # rsplit on the (err) signature: the inner `.catch(function () { return {}; })`
    # is the response-parsing idiom every fetch on this page uses.
    ok, fail = start_fn.split(".catch(function (err) {")
    assert "if (seq !== startSeq) return;" in ok
    assert "if (seq !== startSeq) return;" in fail
    # Success branch: the guard comes before the sheet is closed, so a 202 can
    # no longer close a REOPENED sheet and discard the sentence in it...
    assert ok.index("if (seq !== startSeq) return;") < ok.index("closeNewSheet();")
    # ...but the session was really created, so it is still tracked and selected.
    assert ok.index("pendingNew = deviceTitle(p.device, title);") < ok.index(
        "if (seq !== startSeq) return;"
    )
    # Failure branch: the mirror image — the PREVIOUS session's create failure
    # must not be written into the freshly reopened sheet.
    assert fail.index("if (seq !== startSeq) return;") < fail.index("newError(")


def test_mobile_start_button_state_never_survives_a_dismiss():
    js = _js()
    # startBusy / "Starting…" are not reset by a stale answer, so open and close
    # own them: without this, a sheet dismissed while the POST was in flight
    # reopened with Start permanently disabled (startSession returns at
    # `if (startBusy) return;`) and nothing but a page reload fixed it.
    for fn in ("openNewSheet", "closeNewSheet"):
        body = js.split("  function %s() {" % fn)[1].split("\n  }\n")[0]
        assert "resetStartBtn();" in body, fn
    reset = js.split("  function resetStartBtn() {")[1].split("\n  }\n")[0]
    assert "startBusy = false;" in reset
    assert 'newStartBtn.textContent = "Start";' in reset  # round 5: one verb, Start


# --------------------------------------------------------------------------- #
# Back from the folder list
# --------------------------------------------------------------------------- #
def test_mobile_folder_list_back_returns_to_the_screen_it_came_from():
    js = _js()
    # "is there a plan" is not "which screen did I come from". describe → plan A
    # → Back → retype → Continue → 502 → folder list → Back used to land on
    # step 2 still showing plan A (showPlan never ran on that path), with its
    # confirm tick still set, and Start there created the FIRST sentence.
    back = js.split(
        'document.getElementById("new-folders-back").addEventListener'
        '("click", function () {'
    )[1].split("\n  });")[0]
    assert "newStep(foldersBack);" in back
    # Pinned inside the handler: the back target must not be DERIVED from the
    # plan again, by this or any other spelling.
    assert "newPlan" not in back
    assert "function loadFolders(msg, from, auto) {" in js
    assert "foldersBack = from === 2 ? 2 : 1;" in js
    # Both entry points say where they came from: the review screen's Change
    # button (2) and the plan failure's fallback (1).
    assert 'loadFolders("Pick the folder this session should work in.", 2);' in js
    plan_fn = js.split("  function describeIt() {")[1].split("\n  function ")[0]
    assert '" — pick the folder yourself.", 1, true);' in plan_fn


def test_mobile_redescribe_drops_the_previous_plan_and_its_tick():
    js = _js()
    plan_fn = js.split("  function describeIt() {")[1].split("\n  function ")[0]
    # Cleared when the re-describe STARTS, not when its answer lands: a plan
    # that fails never calls showPlan, so a previous plan left in place stays
    # reviewable — and a confirm box still ticked over a plan the user never
    # read is a confirm-gate failure, not only a navigation one.
    assert "newPlan = null;" in plan_fn
    assert "newConfirmEl.checked = false;" in plan_fn
    assert plan_fn.index("newPlan = null;") < plan_fn.index(
        'fetch(devicePath(dev, "/api/session-plan")'
    )


# --------------------------------------------------------------------------- #
# Which device the session runs on
# --------------------------------------------------------------------------- #
def test_mobile_device_picker_is_on_the_first_screen_and_hidden_by_default():
    html = _html()
    # On step 1, before Continue: the plan is read ON the target device (its
    # folders, its agent CLI), so the device has to be chosen before it.
    step1 = html.split('<div id="new-step1">')[1].split('<div id="new-step2"')[0]
    assert '<div id="new-device-row" class="hidden">' in step1
    assert '<select id="new-device"' in step1
    assert step1.index('id="new-device"') < step1.index('id="new-go"')
    # A native select at the 16px iOS zoom floor.
    rule = _css().split("#new-device, #new-model, #new-mkdir-parent {")[1].split("}")[0]
    assert "font-size: 16px" in rule


def test_mobile_device_picker_lists_only_startable_devices():
    js = _js()
    assert 'fetch("/api/devices")' in js
    load = js.split("  function loadDevices() {")[1].split("\n  function ")[0]
    # Connected (paired, permitted, answering) — an unreachable device would
    # only fail at Start.
    assert "all[i].connected && all[i].device" in load
    render = js.split("  function renderDevices() {")[1].split("\n  function ")[0]
    # Only shown once there is a second device to pick (or Auto is offered:
    # placement says more than one device answers).
    assert (
        'newDeviceRow.classList.toggle("hidden", !newDevices.length && !autoActive);'
        in render
    )
    assert '" (this computer)"' in render
    # Hostnames come off the network: text, never markup.
    assert "o.textContent = deviceLabel(" in render
    # A pick that went offline falls back to this device.
    picked = js.split("  function pickedDevice() {")[1].split("\n  function ")[0]
    assert 'return "";' in picked
    # Refreshed every time the sheet opens.
    opener = js.split("  function openNewSheet() {")[1].split("\n  function ")[0]
    assert "loadDevices();" in opener


def test_mobile_runs_on_auto_sends_place_auto():
    """Runs on = Auto (docs/placement.md): offered only when the placement
    endpoint says it is active; the plan and folders stay HERE (pickedDevice
    answers ""), and the create asks the server to place it."""
    js = _js()
    load = js.split("  function loadDevices() {")[1].split("\n  function ")[0]
    assert 'fetch("/api/placement/devices")' in load
    assert "autoActive = !!(j && j.active);" in load
    picked = js.split("  function pickedDevice() {")[1].split("\n  function ")[0]
    assert 'if (devicePick === AUTO) return "";' in picked
    start = js.split("  function startSession(startAnyway) {")[1].split(
        "\n  function "
    )[0]
    assert '!p.device && autoPicked() ? { place: "auto" } : {},' in start
    # The 202 of a session Auto sent elsewhere is already namespaced.
    assert "if (placed && !placed.here && j.device) pendingNew = title;" in start


def test_mobile_every_new_session_call_goes_to_the_picked_device():
    js = _js()
    # Same shape as the server's /api/devices/<device>/fwd/ allow-list and the
    # desktop's lib/devices.ts devicePath.
    assert (
        'return device ? "/api/devices/" + encodeURIComponent(device) + "/fwd" + path'
        " : path;" in js
    )
    plan_fn = js.split("  function describeIt() {")[1].split("\n  function ")[0]
    # The target is captured when Continue is pressed, so the folder list and
    # review talk about the device the plan was read on.
    assert "newTarget = pickedDevice();" in plan_fn
    assert "device: dev," in plan_fn
    pick = js.split("  function pickFolder(row, note) {")[1].split("\n  function ")[0]
    assert "device: newTarget," in pick
    # The select is frozen while a plan is being read on the device it named.
    busy = js.split("  function setPlanBusy(on, label) {")[1].split("\n  }")[0]
    assert "newDeviceEl.disabled = on;" in busy


def test_mobile_device_forwarded_routes_are_on_the_server_allow_list():
    """Every path the phone forwards must be one the gateway actually relays,
    or picking another device turns the sheet into a 404."""
    from backend.web.core import remote

    for path in ("/api/session-plan", "/api/repos/suggest", "/api/instances"):
        method = "GET" if path == "/api/repos/suggest" else "POST"
        assert (method, path) in remote._FWD_ALLOWED, path


def test_mobile_remote_session_is_claimed_by_its_namespaced_title():
    js = _js()
    # Another device's sessions are listed as <device>::<title>; the 202 names
    # it the way THAT device knows it.
    assert 'return device ? device + "::" + title : title;' in js
    from backend.web.core import remote

    assert remote.NS == "::"


def test_mobile_review_screen_names_the_device():
    js = _js()
    show = js.split("  function showPlan(p) {")[1].split("\n  }\n")[0]
    assert '"Folder on " + deviceLabel(p.device)' in show
    # The confirm gate says WHICH machine the directory is left on.
    assert "newConfirmWhere.textContent" in show
    assert 'id="new-confirm-where"' in _html()
    assert 'id="new-folder-label"' in _html()


def test_a_slow_read_offers_a_way_out():
    # "Still reading…" could last the target's whole model turn (and, on a Mac
    # waiting on a privacy prompt, forever). After NEW_SLOW_MS the sheet offers
    # the folder list directly; taking it abandons the read via planSeq so a
    # late answer can't overwrite the folder the user is picking.
    html = client.get("/m").text
    js = _js()
    assert 'id="new-skip"' in html
    assert 'class="new-skip hidden"' in html  # hidden until the read is slow
    assert 'newSkipBtn.classList.remove("hidden")' in js
    assert 'newSkipBtn.addEventListener("click", skipPlan)' in js
    skip = js[js.index("function skipPlan()") :]
    skip = skip[: skip.index("\n  }\n")]
    assert "++planSeq" in skip
    assert 'loadFolders("", 1)' in skip
    # And it goes away with the busy state, whichever way the read ends.
    busy = js[js.index("function setPlanBusy(") :]
    busy = busy[: busy.index("\n  }\n")]
    assert 'if (!on) newSkipBtn.classList.add("hidden")' in busy


# --------------------------------------------------------------------------- #
# A folder that is not there yet: the plan's `new:` folder, and "New folder…"
# --------------------------------------------------------------------------- #
def test_mobile_missing_folder_is_created_only_past_the_confirm_gate():
    """The server refuses a missing folder unless the create says
    ``create_folder`` (a typo must never become a directory), so a plan's new
    folder could never start from the phone before. It is sent only for a
    folder that is not there — which startBlockReason has already made the
    user tick for, by name, before the POST is reached."""
    js = _js()
    start_fn = _start_fn(js)
    assert start_fn.index("var blocked = startBlockReason(newPlan);") < start_fn.index(
        "create_folder: true"
    )
    gate = js.split("  function startBlockReason(p) {")[1].split("\n  function ")[0]
    assert "if (!p.folder_exists && !newConfirmEl.checked)" in gate


def test_mobile_folder_list_offers_a_new_folder_row():
    js = _js()
    load = js.split("  function loadFolders(msg, from, auto) {")[1].split(
        "\n  function "
    )[0]
    assert "mkdirParents = mkdirParentsFrom(suggestHome, rows);" in load
    assert "if (mkdirParents.length) newListEl.appendChild(mkdirRow());" in load
    # The old dead end is gone.
    assert "make one on the desktop first" not in js
    row = js.split("  function mkdirRow() {")[1].split("\n  function ")[0]
    assert 'b.textContent = "+ New folder…";' in row


def test_mobile_new_folder_takes_a_name_and_a_picked_parent_only():
    html = _html()
    screen = html.split('<div id="new-mkdir" class="hidden">')[1].split("</div>\n\n")[0]
    # A NAME box and a SELECT of parents — no path field.
    assert '<input id="new-mkdir-name" type="text"' in screen
    assert '<select id="new-mkdir-parent"' in screen
    assert screen.count("<input") == 1
    js = _js()
    parents = js.split("  function mkdirParentsFrom(home, rows) {")[1].split(
        "\n  function mkdirRow"
    )[0]
    # Only absolute paths the device reported: $HOME, then each row's parent.
    assert 'if (!d || d.charAt(0) !== "/" || out.indexOf(d) >= 0) return;' in parents
    assert "add(home);" in parents
    cont = js.split("  function mkdirContinue() {")[1].split("\n  function ")[0]
    # The parent must be one of those, and the path is parent + "/" + name.
    assert "mkdirParents.indexOf(parent) < 0" in cont
    assert "var path = mkdirJoin(parent, name);" in cont
    assert 'return (parent === "/" ? "" : parent) + "/" + name;' in js


def test_mobile_new_folder_name_is_one_path_segment():
    js = _js()
    check = js.split("  function folderNameError(name) {")[1].split("\n  function ")[0]
    for rule in (
        "if (!n.trim()) return",
        'if (n === "." || n === "..") return',
        'if (n.indexOf("/") >= 0 || n.indexOf("\\\\") >= 0)',
        'if (n.charAt(0) === "-") return',
        "if (n.length > 100) return",
    ):
        assert rule in check, rule
    cont = js.split("  function mkdirContinue() {")[1].split("\n  function ")[0]
    assert cont.index("folderNameError(name)") < cont.index("fetch(")


def test_mobile_new_folder_is_checked_on_the_target_and_goes_through_the_gate():
    js = _js()
    cont = js.split("  function mkdirContinue() {")[1].split("\n  function ")[0]
    # Asked on the TARGET device whether it is already there…
    assert (
        'fetch(devicePath(dev, "/api/repos/check?path=" + encodeURIComponent(path)))'
        in cont
    )
    assert "if (j.exists !== false) {" in cont
    # …and handed to the review as a folder that is NOT there, so the confirm
    # tick names it and Start makes it, with a git repo inside.
    for key in (
        "device: dev,",
        "repo_path: path,",
        "in_place: true,",
        "init_repo: true,",
        "folder_exists: false,",
    ):
        assert key in cont, key
    # Nothing is created on this screen: no mkdir call anywhere on the page.
    assert "/api/mkdir" not in js


def test_mobile_new_folder_routes_are_forwarded_to_other_devices():
    from backend.web.core import remote

    assert ("GET", "/api/repos/check") in remote._FWD_ALLOWED
    assert ("GET", "/api/providers") in remote._FWD_ALLOWED


# --------------------------------------------------------------------------- #
# The model
# --------------------------------------------------------------------------- #
def test_mobile_review_has_a_model_select_hidden_by_default():
    html = _html()
    step2 = html.split('<div id="new-step2" class="hidden">')[1].split(
        '<div id="new-folders"'
    )[0]
    assert '<div id="new-model-row" class="hidden">' in step2
    assert '<select id="new-model"' in step2


def test_mobile_models_come_from_the_target_devices_providers_api():
    js = _js()
    load = js.split("  function loadModels(p) {")[1].split("\n  function ")[0]
    assert 'fetch(devicePath(dev, "/api/providers"))' in load
    # The agent the phone's create launches: the device's default, by name.
    assert 'var name = (j && j.default_name) || "";' in load
    assert "all[i].name === name" in load
    # No model names are written into the page.
    for fam in ('"fable"', '"opus"', '"sonnet"', '"haiku"'):
        assert fam not in js, fam


def test_mobile_model_default_sends_no_key_and_resets_every_opening():
    js = _js()
    render = js.split("  function renderModels(p) {")[1].split("\n  function ")[0]
    assert 'def.value = "";' in render
    assert 'def.textContent = "Default (agent\'s own)";' in render
    assert 'newModelRow.classList.toggle("hidden", !list.length);' in render
    pick = js.split("  function planModel(p) {")[1].split("\n  function ")[0]
    # Only a model the target's agent offers is ever sent.
    assert 'return modelPick && list.indexOf(modelPick) >= 0 ? modelPick : "";' in pick
    opener = js.split("  function openNewSheet() {")[1].split("\n  function ")[0]
    assert 'modelPick = "";' in opener
    assert "modelsFor = {};" in opener


def test_mobile_new_folder_rules_behave(tmp_path):
    """Run folderNameError / mkdirParentsFrom / mkdirJoin themselves (mobile.js
    is plain ES5, so the functions lift out as they are)."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = _js()

    def fn(name: str, end: str = "\n  }\n") -> str:
        head = "  function %s(" % name
        body = js.split(head)[1]
        return head + body.split(end)[0] + end

    script = fn("folderNameError") + fn("mkdirParentsFrom") + fn("mkdirJoin") + """
var names = ["", "  ", "app", "my app", ".", "..", "a/b", "a\\\\b", "-rf", " app",
             new Array(102).join("x"), "a\\u0001b", "ok.v2"];
var out = {
  names: names.map(function (n) { return folderNameError(n) === ""; }),
  parents: mkdirParentsFrom("/home/me", [
    {path: "/home/me/code/a"}, {path: "/home/me/code/b"}, {path: "/home/me/x"},
    {path: "relative/y"}, {path: "/top"}, {path: ""}]),
  joins: [mkdirJoin("/home/me", "n"), mkdirJoin("/", "n")],
};
process.stdout.write(JSON.stringify(out));
"""
    f = tmp_path / "rules.js"
    f.write_text(script)
    got = json.loads(
        subprocess.run(
            [node, str(f)], capture_output=True, text=True, check=True
        ).stdout
    )
    assert got["names"] == [
        False,
        False,
        True,
        True,
        False,
        False,
        False,
        False,
        False,
        False,
        False,
        False,
        True,
    ]
    # $HOME first, then each row's parent once; never a relative one.
    assert got["parents"] == ["/home/me", "/home/me/code", "/"]
    assert got["joins"] == ["/home/me/n", "/n"]


# --------------------------------------------------------------------------- #
# Its own branch, named from the task (judge 2, daily, finding 2)
# --------------------------------------------------------------------------- #
def _run_lifted(tmp_path, names, vars_, body):
    """Lift mobile.js functions and ``var`` lines by name and run ``body`` in
    node; returns what it printed as JSON."""
    import json
    import re
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = _js()
    parts = []
    for v in vars_:
        m = re.search(r"\n  var %s = .*?;\n" % v, js, re.S)
        assert m, v
        parts.append(m.group(0))
    for name in names:
        head = "  function %s(" % name
        parts.append(head + js.split(head)[1].split("\n  }\n")[0] + "\n  }\n")
    f = tmp_path / "lifted.js"
    f.write_text("".join(parts) + body)
    out = subprocess.run([node, str(f)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_mobile_names_a_start_from_its_task_by_the_servers_rule(tmp_path):
    """When naming fails the name comes from the words of the task, the rule
    the server and the desktop already use (session_create.title_from_prompt,
    title_from_place), never from the folder the person picked ("acme-api")."""
    from backend.web.core import session_create as sc

    tasks = [
        "Add a /version endpoint",
        "Add a README section about setup",
        "  \n\nfix the login bug in acme-api please",
        "Update the dependencies and run the tests, then open a PR for it",
        "the a an",
        "!!!",
        "",
        "Supercalifragilisticexpialidocious-and-more-words-than-fit",
        "Make a small web page that keeps a to-do list",
        "Write tests for adding and removing to-dos",
        "fix the bug with",
        "file:rmbw make the header look like this",
        "Match this mock file@mac-mini:k3pq and hub:abcd",
        "file:rmbw",
    ]
    folders = ["/home/me/Allure/sitecheck-bot7", "/r/acme-api/", "", "C:\\code\\My App"]
    got = _run_lifted(
        tmp_path,
        ["titleFromPrompt", "titleFromFolder"],
        ["TITLE_FILLER", "TITLE_DANGLING", "TITLE_FROM_PROMPT_MAX"],
        "process.stdout.write(JSON.stringify({t: %s.map(titleFromPrompt), f: %s.map(titleFromFolder)}));"
        % (__import__("json").dumps(tasks), __import__("json").dumps(folders)),
    )
    assert got["t"] == [sc.title_from_prompt(t) for t in tasks]
    assert got["f"] == [sc.title_from_place(f) for f in folders]
    assert got["t"][0] == "add-version-endpoint"
    assert got["t"][8] == "make-small-web-page-keeps-to-do"
    assert got["t"][10] == "fix-bug"
    # A hand-picked folder leaves the Name empty (the server names it from the
    # task and numbers it), with the derived name as the field's placeholder.
    js = _js()
    pick = js.split("  function pickFolder(row, note) {")[1].split("\n  function ")[0]
    assert 'title: (newPlan && newPlan.title) || "",' in pick
    assert "row.name ||" not in pick
    assert "newTitleEl.placeholder = namePlaceholder();" in js


def test_mobile_start_is_on_its_own_branch_unless_chosen(tmp_path):
    """Every start from the phone is on its own branch, as on the desktop. Before
    this, a folder picked after a failed plan started in place, on main."""
    got = _run_lifted(
        tmp_path,
        ["modeLine", "canChooseMode", "obviousFolder", "pickFolder"],
        ["NOT_GIT_LINE"],
        """
var shown = [], newPlan = null, newTarget = "";
var newTextEl = {value: "Add a /version endpoint"};
function homeRel(p) { return p; }
function showPlan(p) { shown.push(p); }
pickFolder({path: "/r/acme-api", name: "acme-api", is_git: true});
pickFolder({path: "/r/notes", name: "notes", is_git: false});
newPlan = {title: "", in_place: true, asked_in_place: true};
pickFolder({path: "/r/acme-web", name: "acme-web", is_git: true}, "why");
// A folder with no git FORCES in place; that is not the person's choice and
// must not follow them to the git folder they pick next (the create went out
// in place, on main, before this).
newPlan = shown[1];
pickFolder({path: "/r/acme-api", name: "acme-api", is_git: true});
var git = shown[0], plain = shown[1], asked = shown[2], after = shown[3];
process.stdout.write(JSON.stringify({
  git: [git.in_place, git.is_git, git.title, git.prompt, modeLine(git), canChooseMode(git)],
  plain: [plain.in_place, plain.is_git, modeLine(plain), canChooseMode(plain)],
  asked: [asked.in_place, modeLine(asked), asked.note],
  after: [after.in_place, after.asked_in_place, modeLine(after)],
  newFolder: [modeLine({folder_exists: false, init_repo: true, in_place: true, is_git: true}),
              canChooseMode({folder_exists: false, is_git: true})],
  obvious: [
    (obviousFolder([{path: "/a", source: "recent"}, {path: "/b", source: "nearby"}]) || {}).path,
    (obviousFolder([{path: "/only", source: "nearby"}]) || {}).path,
    obviousFolder([{path: "/a", source: "nearby"}, {path: "/b", source: "nearby"}]),
    obviousFolder([]),
  ],
}));
""",
    )
    own = "It starts on its own branch. Your folder stays as it is."
    assert got["git"] == [False, True, "", "Add a /version endpoint", own, True]
    assert got["plain"] == [
        True,
        False,
        "This folder is not a git project. The agent would change your files directly.",
        False,
    ]
    # "Work in the folder itself", ticked before the folder changed, survives it.
    assert got["asked"][0] is True and got["asked"][1].startswith(
        "It works in your folder itself"
    )
    assert got["asked"][2] == "why"
    assert got["after"] == [False, False, own]
    assert got["newFolder"] == [
        "A new folder, with a git repo created inside it. The agent works in it directly.",
        False,
    ]
    # Not asked "Which folder?" when it is obvious (the last used, or the only
    # one); asked, one tap, when several are equally likely.
    assert got["obvious"] == ["/a", "/only", None, None]


def test_mobile_the_choice_and_the_warning_are_on_the_review():
    html = _html()
    assert 'id="new-inplace-row"' in html and 'id="new-inplace"' in html
    assert "Work in the folder itself" in html
    js = _js()
    show = js.split("  function showPlan(p) {")[1].split("\n  }\n")[0]
    assert 'newInplaceRow.classList.toggle("hidden", !canChooseMode(p));' in show
    assert (
        'newModeEl.classList.toggle("new-warn", p.folder_exists && !p.is_git);' in show
    )
    harvest = js.split("  function harvestPlan() {")[1].split("\n  }\n")[0]
    assert (
        "if (canChooseMode(newPlan)) newPlan.in_place = newPlan.asked_in_place"
        " = !!newInplaceEl.checked;" in harvest
    )
    # A failed plan goes to the obvious folder at once, not to the list.
    plan_fn = js.split("  function describeIt() {")[1].split("\n  function ")[0]
    assert '" — pick the folder yourself.", 1, true);' in plan_fn
    load = js.split("  function loadFolders(msg, from, auto) {")[1].split(
        "\n  function "
    )[0]
    assert "var obvious = auto ? obviousFolder(rows) : null;" in load
    assert "if (fseq !== foldersSeq) return;" in load
    # "More options" (the person asked for the list) never skips it.
    skip = js.split("  function skipPlan() {")[1].split("\n  }\n")[0]
    assert 'loadFolders("", 1);' in skip
    assert ".new-muted.new-warn" in _css()


def test_the_confirm_sheet_names_the_project_with_the_path_small(tmp_path):
    """Judge 7 daily 8: the phone's confirm sheet showed "/private/var/
    folders/…/repos/acme-web" in a long block; the desktop and the phone's
    own folder picker say "acme-web". The name reads first, the path small
    under it."""
    body = r"""
    function el() {
      return { kids: [], textContent: "", className: "",
               appendChild: function (c) { this.kids.push(c); } };
    }
    var document = { createElement: function () { return el(); } };
    function paint(path, shown) {
      var box = el();
      paintFolderName(box, path, shown);
      return box.kids.map(function (k) { return [k.className, k.textContent]; });
    }
    process.stdout.write(JSON.stringify({
      tmp: paint("/private/var/folders/6p/T/mfpv-x/repos/acme-web", "/private/var/folders/6p/T/mfpv-x/repos/acme-web"),
      home: paint("/home/me/code/acme-api", "~/code/acme-api"),
      slash: paint("/r/acme-api/", ""),
      win: paint("C:\\code\\My App", ""),
      bare: paint("", "acme-web"),
    }));
    """
    got = _run_lifted(tmp_path, ["folderNameOf", "paintFolderName"], [], body)
    assert got["tmp"] == [
        ["new-folder-proj", "acme-web"],
        ["new-folder-path", "/private/var/folders/6p/T/mfpv-x/repos/acme-web"],
    ]
    assert got["home"] == [
        ["new-folder-proj", "acme-api"],
        ["new-folder-path", "~/code/acme-api"],
    ]
    assert got["slash"][0] == ["new-folder-proj", "acme-api"]
    assert got["win"][0] == ["new-folder-proj", "My App"]
    # Nothing to put small when the name is all there is.
    assert got["bare"] == [["new-folder-proj", "acme-web"]]
    js = _js()
    assert "paintFolderName(newFolderNameEl, p.repo_path, p.folder_display);" in js
    css = _css()
    assert (
        "#new-folder-name .new-folder-path { color: var(--muted); font-size: 11px; }"
        in css
    )
