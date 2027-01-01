"""Calm surface, the sidebar and rail (WP2): source-level pins.

The sidebar is your sessions first. Each automation bar has ONE name — the
Intake tab it opens — and that name is the button; the first run has one less
banner; and the native dialogs that do nothing in the desktop app (Electron has
no confirm/alert/prompt) are gone from the rail and from Recently closed.

Source-level, comments stripped (the comments explain WHY a call is gone and so
quote it). The behaviour is unit-tested in frontend/src/__tests__ (barDefs,
recentRows, runs/flockRail SSR-render the real Sidebar).
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def _src(rel: str) -> str:
    return (_SRC / rel).read_text(encoding="utf-8")


def _code(rel: str) -> str:
    """The file with block, JSX and line comments removed."""
    code = re.sub(r"/\*.*?\*/", "", _src(rel), flags=re.S)
    return re.sub(r"(?<!:)//[^\n]*", "", code)


# --- No native dialogs -------------------------------------------------------------

_NATIVE_FREE = {
    "components/sidebar/AutomationBar.tsx": (
        'alert(`MindFlock ${start ? "start" : "stop"} failed: `',
    ),
    "components/sidebar/useGithubToggleBar.ts": (
        'alert(`${toggleLabel} ${enable ? "on" : "off"} failed: `',
    ),
    "components/sidebar/SidebarRow.tsx": (
        "PERMANENTLY remove its worktree directory?",
        'alert("Cleanup failed: "',
    ),
    "components/dialogs/RecentDialog.tsx": (
        "if (!confirm(msg)) return;",
        "alert(nothingMessage(pre));",
        "if (!confirm(pruneMessage(pre))) return;",
        "includeDirty = confirm(dirtyMessage(pre));",
        'alert("Reopen failed: "',
        'alert("Delete failed: "',
        'alert("Forget failed: "',
    ),
}


def test_the_rail_and_recently_closed_never_call_a_native_dialog():
    for rel, old_sites in _NATIVE_FREE.items():
        code = _code(rel)
        for absent in ("confirm(", "alert(", "prompt("):
            assert absent not in code, (rel, absent)
        # The exact old call sites, so a rename of the helper can't hide one.
        for old in old_sites:
            assert old not in _src(rel), (rel, old)
        # Failures go to an error card instead (the row's menu actions live in
        # the session menu's model, lib/sessionMenu.ts).
        if rel == "components/sidebar/SidebarRow.tsx":
            code = _code("lib/sessionMenu.ts")
        assert "errorPop(" in code, rel


def test_switch_failures_are_titled_with_the_intake_switch_they_mirror():
    # Named exactly as the Intake tabs name the switches (GLOSSARY: auto-start).
    assert 'errorPop("Auto-start tickets failed", errMsg(err));' in _code(
        "components/sidebar/AutomationBar.tsx"
    )
    assert "errorPop(`${toggleLabel} failed`, errMsg(err));" in _code(
        "components/sidebar/useGithubToggleBar.ts"
    )
    assert 'toggleLabel: "Auto-address review comments"' in _code(
        "components/sidebar/PrReviewBar.tsx"
    )
    assert 'toggleLabel: "Auto-start new issues"' in _code(
        "components/sidebar/GitIssueBar.tsx"
    )


def test_delete_asks_inline_in_two_steps():
    """The row menu ends a session in exactly two ways: Close (moves it to
    Recently closed) and Delete… (removes worktree and branch), the latter
    asked first in a ui/Confirm (T-024) — never a native confirm(), which the
    desktop app lacks. The verbs' words are the session action table's."""
    # The row's ⋯ and the pane's ⋯ draw one menu (SessionMenu + lib/sessionMenu).
    menu = _code("components/sidebar/SessionMenu.tsx")
    model = _code("lib/sessionMenu.ts")
    table = _code("lib/sessionActionTable.ts")
    row = _code("components/sidebar/SidebarRow.tsx")
    assert "<SessionMenu" in row
    # Picking Delete… asks; it never runs on the first click.
    assert (
        "if (it.confirm) confirmDelete(it, name, (how) => go(it, how), it.row);" in menu
    )
    assert 'label: sessionAction("delete").short!,' in model
    assert 'short: "Delete…",' in table
    # Round 5: the confirm names the branch and says uncommitted work is lost.
    assert "confirm: deleteConfirmText(inst)," in model
    ask = menu[
        menu.index("export function confirmDelete(") : menu.index("function runner(")
    ]
    assert "<Confirm" in ask and "body={item.confirm}" in ask
    assert "destructive" in ask
    # Focus lands on "Keep it", never on the dialog where Enter runs the verb:
    # a second Enter can't delete.
    assert "initialFocus={keep}" in ask
    assert '".ui-confirm .ui-dlg-cancel"' in ask
    assert "window.confirm" not in menu and "confirm(" not in menu.replace(
        "confirmDelete(", ""
    )
    # Close is the other verb; the table says where the session goes (a ui/Menu
    # row has room only for a short note, so the sentence stays the palette's).
    assert 'note: actionNote("close", ctx),' in model
    assert (
        "const note = it.note && it.note.length <= DETAIL_MAX ? it.note : undefined;"
        in menu
    )
    assert 'note: "stops the agent and moves it to Recently closed",' in table
    assert 'run: () => sessionAction("close").run(title),' in model
    assert 'sessionAction("close").run(title)' in row  # the row's own ✕
    for gone in ("Delete + wipe", "End session", "wipeArmed"):
        assert gone not in row, gone


def test_recently_closed_asks_in_one_inline_bar():
    dlg = _code("components/dialogs/RecentDialog.tsx")
    assert (
        "const [ask, setAskState] = useState<(Ask & { seq: number }) | null>(null);"
        in dlg
    )
    assert 'id="recent-ask"' in dlg
    # The sweep keeps its id (capability gating) and its two-step question,
    # the second answered by buttons rather than OK / Cancel.
    assert 'id="recent-prune"' in dlg
    assert "dirtyChoices(pre)" in dlg
    assert "run: () => sweep(true)," in dlg
    assert "run: () => sweep(false)" in dlg
    assert "OK — delete all" not in _src("components/dialogs/recentRows.ts")


# --- Bars: one name each, and the name is the door ----------------------------------


def test_bar_labels_are_the_intake_tab_names():
    defs = _code("components/sidebar/barDefs.ts")
    assert '{ key: "ingestion", label: "Tickets" }' in defs
    assert '{ key: "pr-review", label: "GitHub PRs" }' in defs
    assert '{ key: "issue-handling", label: "GitHub issues" }' in defs
    for old in ("Ticket Ingestion", "PR Review", "Issue Handling"):
        assert old not in defs, old
    # 1.0 (SPEC §5.2, OD-22): the Tools bars start off for a new install;
    # Usage and Memory are the out-of-the-box set.
    assert 'DEFAULT_VISIBLE_BARS = ["usage", "memory"]' in defs


def test_each_bar_label_is_one_door_button_keeping_its_old_id():
    for rel, bid, label, tab in (
        (
            "components/sidebar/AutomationBar.tsx",
            "mindflock-tickets-btn",
            "Tickets",
            "tickets",
        ),
        (
            "components/sidebar/PrReviewBar.tsx",
            "pr-review-prs-btn",
            "GitHub PRs",
            "prs",
        ),
        (
            "components/sidebar/GitIssueBar.tsx",
            "git-issue-repos-btn",
            "GitHub issues",
            "issues",
        ),
    ):
        code = _code(rel)
        at = code.index(f'id="{bid}"')
        button = code[code.rindex("<button", 0, at) : code.index("</button>", at)]
        assert 'className="dc-label dc-open"' in button, rel
        # The title names the tab as Incoming › Arrived names it.
        tab_name = {"tickets": "Tickets", "prs": "Pull requests", "issues": "Issues"}[
            tab
        ]
        assert f'title="Open Incoming › Arrived › {tab_name}"' in button, rel
        assert f'openDialogFor("intake", "{tab}")' in button, rel
        assert button.rstrip().endswith(label), rel
        # No second label span, and no separate open button beside the switch.
        assert '<span className="dc-label">' not in code, rel
        assert 'className="dc-toggle"' not in code, rel
        # The switch keeps its class (the Tickets one also adds "paused").
        assert '"dc-switch"' in code or "'dc-switch'" in code, rel


def test_the_door_style_exists():
    css = _src("components/sidebar/toolbars.css")
    assert ".dc-open" in css
    assert "#mindflock-bar .dc-open:focus-visible" in css


def test_the_assistant_bar_is_chat_and_agent():
    # The to-do list is its own extension now (addons/todo), not a button here.
    bars = _code("components/sidebar/SidebarBars.tsx")
    assert 'id="assistant-chat-btn"' in bars
    assert 'id="assistant-todo-btn"' not in bars
    assert 'id="assistant-agent-btn"' in bars
    assert 'openDialogFor("assistant-agent")' in bars


# --- Sidebar: fewer banners, one link, one picker ------------------------------------


def test_no_welcome_hint_and_the_customize_hint_points_at_prompts():
    side = _code("components/sidebar/Sidebar.tsx")
    assert 'id="welcome"' not in side
    assert "Welcome to MindFlock." not in side
    # The tip rides the rail's one notices line (first-time judge, finding 7).
    assert "<RailNotices tip={!calm} />" in side
    notices = _code("components/sidebar/RailNotices.tsx")
    # The foot shows a gear, not the word (newcomer judge 5); short enough
    # for two lines, never cut (judge 7).
    assert '"Add saved prompts and more: the gear below."' in notices
    assert "Outbox" not in side
    footer = _code("components/sidebar/FooterCustomize.tsx")
    assert '<Icon name="gear" size={14} />' in footer
    assert 'aria-label="Customize"' in footer
    assert "Choose which bars the sidebar shows" in footer


def test_doctor_chip_waits_out_the_first_run_card():
    side = _code("components/sidebar/Sidebar.tsx")
    # The grid card's own rule (setupModel.showSetupCard), not a local copy.
    assert "const firstRunCard = showSetupCard({" in side
    assert "config?.onboarded === false" not in side
    assert "doctorWarn.failing && !doctorWarn.dismissed && !firstRunCard" in side
    # It opens the Setup checklist, and sits in the footer beside the
    # "Setup 3/5" chip (no longer a fixed chip mounted by App).
    assert 'ui.openDialogFor("setup")' in side
    assert 'openDialogFor("settings", "doctor")' not in side
    # The 1.0 footer (SidebarFooter, SPEC §5.3): the doctor row is one of
    # its children, drawn above its tools row, which holds the setup chip's slot.
    foot = side[side.index("<SidebarFooter") :]
    # The chip decides when it shows (setupModel showFinish: something
    # counted left, not hidden — SPEC §5.2), so the slot always holds it.
    assert "setupChip={<SetupChip />}" in foot
    assert "showFinish({ status, dismissed: f.hidden" in _code(
        "components/setup/SetupChip.tsx"
    )
    assert 'id="doctor-warn"' in foot[: foot.index("</SidebarFooter>")]
    footer = _code("components/sidebar/SidebarFooter.tsx")
    assert footer.index("{children}") < footer.index('className="setup-chip-slot"')
    assert "<SetupChip />" not in _code("App.tsx")
    for bid in (
        'id="doctor-warn"',
        'id="doctor-warn-open"',
        'id="doctor-warn-dismiss"',
    ):
        assert bid in side, bid


def test_recently_closed_is_a_link_under_the_list_never_a_rail_row():
    side = _code("components/sidebar/Sidebar.tsx")
    # The 1.0 footer (SPEC §5.3): an icon button in SidebarFooter, after the
    # list closes, its tag a <button>, not an <li> (the rail's SSR tests split
    # the markup on '<li class="').
    assert side.index("</ul>") < side.index("<SidebarFooter")
    assert "closedCount={closedCount}" in side
    footer = _code("components/sidebar/SidebarFooter.tsx")
    at = footer.index('id="recent-btn"')
    tag = footer[footer.rindex("<", 0, at) :]
    assert tag.startswith("<button"), tag[:40]
    assert "{closedCount > 0 && (" in footer
    assert 'onClick={() => openDialogFor("recent")}' in footer
    # Same key and endpoint as the Verify dialog, refreshed when a session closes.
    assert 'queryKey: ["recently-closed"]' in side
    assert '"/api/recently-closed"' in side
    assert 'ev.subscribe("session.deleted"' in side
    assert "window.mindflock?.events" in side


def test_the_view_buttons_and_footer_icons_are_back():
    """The owner missed them: Auto / 1 / 2 / 4 / 9, and the views beside them.
    Since 1.0 (T-019) they are the lower bar's: Terminals ▾ holds Panes on
    screen, and the views are its tabs, each with its own glyph. The rail's
    View row is gone."""
    side = _code("components/sidebar/Sidebar.tsx")
    assert 'id="view-modes"' not in side
    assert "<ViewRow" not in side
    lower = _code("components/LowerBar.tsx")
    assert 'id="panes-btn"' in lower
    assert 'head={{ title: "Panes on screen" }}' in lower
    assert "setViewMode(v);" in lower
    # Each view's own glyph (the icon set since T-026: Needs you is the
    # "Asks you" mark, Terminals the v-terminals tile, Routes the route).
    for glyph in ('icon: "st-asks",', 'icon: "v-terminals",', 'icon: "route",'):
        assert glyph in lower
    # The Needs you count reads the one list (lib/needsYou, round 21).
    # THE server's count (lib/oneList, T-173), else lib/needsYou's rows.
    assert "todoTally(oneCount ? oneCount.count : ownNeeds, useTodoBadge())" in lower
    assert "const ownNeeds = needsYouCount(useNeedsYou());" in lower
    assert "vm-sky" not in side
    assert 'id="view-mode-select"' not in side
    # The shortcut sheet is a row of the upper bar's ? Help menu
    # (components/help/HelpMenu.tsx, SPEC §5.7, OD-61): one Help, one place,
    # so the footer (SidebarFooter.tsx, T-021) ends its tools row at
    # Customize, with no ? of its own.
    assert "<SidebarFooter" in side
    foot = _code("components/sidebar/SidebarFooter.tsx")
    assert "HelpMenu" not in foot
    tools = foot[foot.index('<div className="foot-row foot-tools">') :]
    tools = tools[: tools.index("</div>\n    </footer>")]
    assert tools.rstrip().endswith("<FooterCustomize />")
    help_menu = _code("components/help/HelpMenu.tsx")
    assert 'id="tb-help-btn"' in help_menu
    assert 'label: "Keyboard shortcuts"' in help_menu
    assert 'shortcuts: () => useUi.getState().openDialogFor("shortcuts"),' in help_menu
    top = _code("components/TopBar.tsx")
    assert "{showHelp && <HelpMenu />}" in top
    assert "⌨ Shortcuts" not in side
    assert "⌨ Shortcuts" not in foot
    css = _src("components/sidebar/SidebarRow.css")
    assert "#view-modes" not in css
    side_css = _src("components/sidebar/Sidebar.css")
    assert "#view-modes" not in side_css
    assert "#foot-customize-menu" not in side_css
    assert ".fc-item" not in side_css


def test_the_views_always_show_and_calm_hides_nothing_of_them():
    """The views are always reachable: the lower bar's tabs draw in every
    hour (no calm gate), and Panes on screen is one ▾ away (T-019)."""
    lower = _code("components/LowerBar.tsx")
    row = lower[lower.index("export function LoopTabs") :]
    row = row[: row.index("\n}\n")]
    assert "calm" not in row.lower()
    assert "<PanesMenu />" in row


# --- Rail rows ------------------------------------------------------------------------


def test_a_lane_line_waiting_on_you_opens_the_bell():
    row = _code("components/sidebar/SidebarRow.tsx")
    # Only lines the bell holds a row for: an approval, or a group line that
    # needs you / failed. A halted fast-track is "escalated" too, but the bell
    # has nothing for it, so it stays plain text.
    assert '(ship.state === "escalated" || ship.state === "approve")' not in row
    assert 'ship.state === "approve"' in row
    assert '(runTaskState === "needs_you" || runTaskState === "failed")' in row
    assert 'new CustomEvent("mf-open-bell", { detail: { title } })' in row
    assert 'role: "button"' in row
    assert "onMouseDown: (e: MouseEvent) => e.stopPropagation()," in row
    assert ".inst .lineage.opens-bell" in _src("components/sidebar/SidebarRow.css")


def test_merge_is_named_for_what_it_merges():
    row = _src("components/sidebar/SidebarRow.tsx")
    table = _src("lib/sessionActionTable.ts")
    menu = _src("lib/sessionMenu.ts")
    assert "Merge to staging" not in row and "Merge to staging" not in table
    assert 'label: "Merge PR",' in table
    ship = menu[menu.index("const ship = keep([") :]
    assert 'fromTable("merge")' in ship[: ship.index("]);")]


def test_only_a_lane_line_waiting_on_you_is_a_door():
    row = _code("components/sidebar/SidebarRow.tsx")
    # The class, the tooltip line and the button props are all gated on the
    # one flag, so a running/merged/queued line stays plain text.
    assert '(shipOpensBell ? " opens-bell" : "")' in row
    assert 'shipOpensBell ? "Click to open it in the bell" : ""' in row
    assert "{...(shipOpensBell\n" in row
    assert "tabIndex: 0," in row
    # Keyboard: Enter and Space both open it, and neither reaches the row.
    keys = row[row.index("onKeyDown: (e: React.KeyboardEvent)") :]
    keys = keys[: keys.index("},\n")]
    assert 'e.key !== "Enter" && e.key !== " "' in keys
    assert "e.preventDefault();" in keys and "e.stopPropagation();" in keys
    assert "openBell();" in keys
    # The click is the line's own (act() stops it), never the row's select.
    assert "onClick: (e: MouseEvent) => act(openBell, e)," in row
    assert "onDoubleClick: (e: MouseEvent) => e.stopPropagation()," in row


def test_delete_only_fires_from_the_armed_state_and_closing_disarms():
    row = _code("components/sidebar/SidebarRow.tsx")
    menu = _code("components/sidebar/SessionMenu.tsx")
    model = _code("lib/sessionMenu.ts")
    # Closing the menu unmounts it; the question is a ui/Confirm of its own.
    assert "{menuAt && !pending && (" in row
    # Only the Confirm's verb runs the item; Keep it (and Esc) just close it.
    ask = menu[
        menu.index("export function confirmDelete(") : menu.index("function runner(")
    ]
    assert "onCancel={done}" in ask
    yes = ask[ask.index("onConfirm={() => {") :]
    assert yes.index("done();") < yes.index("onYes();")
    assert (
        "if (it.confirm) confirmDelete(it, name, (how) => go(it, how), it.row);" in menu
    )
    # The POST /cleanup itself lives in lib/sessionActions.deleteSession.
    assert model.count("deleteSession(") == 1
    assert "run: (how?: DeleteHow) => deleteSession(title, true, how)," in model
    assert '"/cleanup"' not in row and '"/cleanup"' not in model
    actions = _code("lib/sessionActions.ts")
    # The branch goes with unmerged commits only when the box was ticked;
    # the Shell tab's programs end only on "End them and delete" (judge 14);
    # programs MindFlock didn't start stay, the folder moving under them,
    # only on "Delete anyway" (judge 17, Z2).
    assert (
        "const json = { ...(how.deleteBranch ? { delete_branch: true } : {}), "
        "...(how.endShell ? { end_shell: true } : {}), "
        "...(how.anyway ? { anyway: true } : {}) };"
    ) in actions
    assert (
        'instApi<EndResult>(title, "/cleanup", Object.keys(json).length ? '
        '{ method: "POST", json } : { method: "POST" })'
    ) in actions
    # A 409 "folder in use" is drawn on the row (setInUse), not swallowed.
    assert "if (inUse) onInUse?.(inUse);" in menu
    assert "onInUse={setInUse}" in row
    assert 'className="folder-in-use"' in row


def test_merge_keeps_its_browser_fallback_mark():
    menu = _code("components/sidebar/SessionMenu.tsx")
    model = _code("lib/sessionMenu.ts")
    table = _code("lib/sessionActionTable.ts")
    merge = table[table.index("  merge: {") :]
    assert "external: (c) => !c.prSupport," in merge[: merge.index("\n  },")]
    # The "opens elsewhere" mark is the external icon since T-026, still drawn:
    # since T-024 as the row's icon in ui/Menu's icon column (the merge item
    # has no glyph of its own), in the ⋯ menu and the plain list alike...
    assert 'icon: it.icon ?? (it.external ? "external" : undefined),' in menu
    assert "<MenuRowContent item=" in menu
    ui_menu = _code("components/ui/Menu.tsx")
    assert ": item.icon ? <Icon name={item.icon} size={14} /> : null}" in ui_menu
    # ...and in the tile head's ⋯ Git ▸ (T-022), over the row's own glyph.
    tile = _code("lib/paneHeader.ts")
    assert (
        'icon: item.checked === undefined ? (item.icon ?? (item.external ? "external" : ICON_OF[item.key])) : undefined,'
        in tile
    )
    assert "title: ext ? PR_FALLBACK_HINT : undefined," in model


# --- Recently closed: one question at a time -----------------------------------------


def test_closed_sessions_are_sent_to_recently_closed_by_its_one_name():
    """The top-bar "Recent…" button is gone; every pointer at it names the
    surviving door, "Recently closed" under the session list."""
    for rel in _SRC.rglob("*.ts*"):
        if "__tests__" in rel.parts:
            continue
        assert "Recent…" not in rel.read_text(encoding="utf-8"), rel
    actions = _code("lib/sessionActions.ts")
    # Round 5: the toast is itself the Undo.
    # ...and it shows at the click, before the server has answered.
    assert "const said = closedToastText(name);" in actions
    assert "click to Undo (Ctrl+Shift+T)" in actions
    server = (_SRC.parents[1] / "backend" / "web" / "server.py").read_text(
        encoding="utf-8"
    )
    assert "from Recent to finish" not in server
    assert "from Recently closed to finish or discard that work" in server


def test_the_sweep_never_runs_before_it_is_answered():
    dlg = _code("components/dialogs/RecentDialog.tsx")
    ask = dlg.index("text: pruneMessage(pre),")
    # Every sweep( call sits inside an answer, after the first question.
    assert all(m.start() > ask for m in re.finditer(r"\bsweep\((?:true|false)\)", dlg))
    assert "if (!pre.dirty_count) return sweep(false);" in dlg
    # All-dirty: no third answer, so "Delete anyway" or Cancel.
    assert (
        "alt: choice.clean ? { label: choice.clean, run: () => sweep(false) } : undefined,"
        in dlg
    )
    # Nothing to remove is a notice: no run, one button (never "OK").
    assert 'setAsk({ text: nothingMessage(pre), okLabel: "Got it" });' in dlg
    assert 'okLabel: "OK"' not in dlg


def test_a_follow_up_question_refocuses_its_harmless_answer():
    """The dirty follow-up replaces the first question in place. Unkeyed, React
    kept the bar mounted: autoFocus never re-ran and focus stayed on the button
    just pressed — by position now "Delete all N", so a second Enter took the
    worktrees with uncommitted work. Each question keys a fresh bar."""
    dlg = _code("components/dialogs/RecentDialog.tsx")
    assert "setAskState(a && { ...a, seq: ++askSeq.current })" in dlg
    bar = dlg[dlg.index('id="recent-ask"') :]
    assert bar.index("key={ask.seq}") < bar.index("</div>")
    # The harmless answer (Cancel, or the lone Got it) holds the focus.
    assert re.search(r"autoFocus\s+onClick=\{\(\) => setAsk\(null\)\}", bar)


def test_row_failures_raise_a_titled_card():
    dlg = _code("components/dialogs/RecentDialog.tsx")
    for title in ("Delete failed", "Forget failed"):
        assert f'errorPop("{title}", (err as Error).message);' in dlg, title
    # Reopen is one action for the dialog, the sidebar and the Undo of a
    # close (lib/sessionActions.ts): its failure raises the card there.
    assert 'errorPop("Reopen failed", errMsg(err));' in _code("lib/sessionActions.ts")
    assert "Reopen failed" not in dlg


# --- Bars and sidebar ----------------------------------------------------------------


def test_the_rename_kept_every_persisted_bar_key():
    """Saved hiddenBars / barOrder in localStorage are keyed, not labelled.
    (The "verify" bar is retired — Verify is a stop on the route; a saved
    order naming it resolves fine, unknown keys drop.)"""
    defs = _code("components/sidebar/barDefs.ts")
    block = defs[
        defs.index("SIDEBAR_BARS: BarDef[] = [") : defs.index(
            "];", defs.index("SIDEBAR_BARS")
        )
    ]
    keys = re.findall(r'key: "([^"]+)"', block)
    assert keys == [
        "usage",
        "memory",  # the machine's memory, under Usage (2026-11-05)
        "ingestion",
        "pr-review",
        "issue-handling",
        "assistant",
        "hub",  # Shared files, out of the top bar's ⋯ (2026-11-23)
        "prompts",
    ]


def test_the_assistant_bar_no_longer_takes_a_dialog_opener():
    bars = _code("components/sidebar/SidebarBars.tsx")
    cbs = bars[
        bars.index("interface ContentCbs {") : bars.index(
            "}", bars.index("interface ContentCbs {")
        )
    ]
    assert "openDialogFor" not in cbs
    assert "DialogName" not in bars
    assert "assistant-instructions" not in bars and ">Instructions<" not in bars
    assert "barContent(key, { onOpenChat })" in _code("components/sidebar/Sidebar.tsx")


def test_the_view_buttons_offer_the_seven_modes():
    lower = _code("components/LowerBar.tsx")
    # Seven pane counts behind Terminals ▾, nothing else in that menu (SPEC
    # §5.1, OD-88, T-182): Auto draws four at most; 6 and 9 are small panes.
    for choice in (
        '{ value: "auto", label: "Auto", detail: "up to 4" },',
        '{ value: "1", label: "1" },',
        '{ value: "2", label: "2" },',
        '{ value: "3", label: "3" },',
        '{ value: "4", label: "4" },',
        '{ value: "6", label: "6", detail: "small panes" },',
        '{ value: "9", label: "9", detail: "small panes" },',
    ):
        assert choice in lower
    choices = lower[lower.index("PANE_CHOICES") :]
    assert choices[: choices.index("];")].count('{ value: "') == 7
    # The views are tabs with words (SPEC §5.1); folded short, icons only,
    # with the name as the aria-label.
    assert 'role="tab"' in lower
    assert '{!iconOnly && <span className="lb-label">{t.label}</span>}' in lower
