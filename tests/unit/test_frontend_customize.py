"""Customize (Sidebar · Pane header) and the bell (a feed since the To-do hub) —
source-level pins, so they hold before the bundle is rebuilt.

The owner's ask: Prompts stops being a top-bar destination and becomes a tab
of a real Customize dialog, the Outbox is dropped as a place altogether, and
everything that waits on you lives in the bell. These pin the wiring that
makes that true — and that the old doors are ABSENT, since a leftover button
is exactly how a surface ends up with two names.
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def _src(rel: str) -> str:
    return (_SRC / rel).read_text(encoding="utf-8")


def _code(rel: str) -> str:
    """Source with comments stripped (they explain what is gone, by name)."""
    code = re.sub(r"/\*.*?\*/", "", _src(rel), flags=re.S)
    code = re.sub(r"\{/\*.*?\*/\}", "", code, flags=re.S)
    return re.sub(r"(?m)^\s*//[^\n]*|\s//[^\n]*", "", code)


def test_customize_is_sidebar_and_pane_header_and_prompts_is_its_own_dialog():
    """Customize is two pages — Sidebar and Pane header (the owner asked for a
    customize tab for the top banner too), drawn since T-070 as the Sidebar
    and Tile head cards of Settings › Appearance › Layout; the old window's
    door ("customize") hands off to them. Prompts left Customize: it is a
    sidebar bar (switched on in Customize, like the Assistant) with its own
    Prompts dialog behind "Manage"."""
    src = _src("components/customize/CustomizeDialog.tsx")
    assert 'useUi((s) => s.openDialog === "customize")' in src
    assert 'if (open) openLayout(page === "pane" ? "pane" : "sidebar");' in src
    assert "PromptsPanel" not in src
    layout = _src("components/settings/screens/Layout.tsx")
    assert "<SidebarBarsPicker />" in layout
    assert "<PaneHeaderPicker />" in layout
    assert 'id={"layout-reset-" + page}' in layout
    assert "PromptsPanel" not in layout
    assert "<LayoutCards />" in _src("components/settings/screens/Appearance.tsx")
    code = _code("components/customize/CustomizeDialog.tsx")
    assert "Outbox" not in code and '"outbox"' not in code
    # Settings closes through the shared Modal shell, Prompts through
    # ui/Dialog (T-025); the dialog leaves an Escape some child already
    # claimed (defaultPrevented) alone.
    assert "<Modal" in _src("components/settings/SettingsPage.tsx")
    assert "e.defaultPrevented" in _src("components/ui/Dialog.tsx")
    dialog = _src("components/dialogs/PromptsDialog.tsx")
    assert "export function PromptsDialog()" in dialog
    assert 'id="prompts-dialog"' in dialog
    assert 'useUi((s) => s.openDialog === "prompts")' in dialog
    assert "<Dialog" in dialog
    app = _code("App.tsx")
    assert "<CustomizeDialog />" in app and "<PromptsDialog />" in app
    assert "OutboxDialog" not in app
    keymap = _src("lib/keymap.ts")
    assert "OVERLAY_SELECTOR" in keymap  # any dialog holds the end shortcuts
    store = _src("state/store.ts")
    assert '| "customize"' in store
    assert '| "outbox"' not in store
    assert not (_SRC / "components/outbox/OutboxDialog.tsx").exists()


def test_customize_css_is_registered_in_the_components_layer():
    index = _src("styles/index.css")
    outbox = index.index('@import "../components/outbox/Outbox.css" layer(components);')
    cust = index.index(
        '@import "../components/customize/CustomizeDialog.css" layer(components);'
    )
    assert outbox < cust
    assert "CustomizeDialog.css" not in _src("components/customize/CustomizeDialog.tsx")


def test_the_footer_customize_is_one_plain_button():
    src = _code("components/sidebar/FooterCustomize.tsx")
    assert 'id="foot-customize-btn"' in src
    assert 'onClick={() => openDialogFor("customize")}' in src
    # An icon with its tooltip, like Recently closed and Favorites (SPEC §5.2).
    assert 'aria-label="Customize"' in src
    assert '<Icon name="gear" size={14} />' in src
    assert "<Tooltip label={CUSTOMIZE_TIP}>" in src
    assert "foot-customize-menu" not in src
    assert "foot-customize-menu" not in _src("styles/regions.css")
    picker = _src("components/customize/SidebarBarsPicker.tsx")
    assert "orderedBars(barOrder, extBars)" in picker
    assert "toggleBarHidden(b.key)" in picker
    assert "Show in the sidebar" in picker
    assert 'link: { label: "Manage prompts", dialog: "prompts" }' in picker


def test_the_top_bar_has_no_outbox_prompts_or_recent_and_its_top_box_finds_sessions():
    src = _code("components/TopBar.tsx")
    for gone in ('id="outbox-btn"', 'id="prompts-btn"', 'id="recent-btn"'):
        assert gone not in src, gone
    # Prompts and Recently closed are rows of ⋯ More since 1.0 (SPEC §5.1).
    assert 'row("prompts", "Prompts", "send", null, a.prompts),' in src
    assert 'row("recent", "Recently closed", "restart", "reopen", a.recent),' in src
    # The top box (T-020, SPEC §5.6) tells your agents or finds a session;
    # its key chip is the platform's (Ctrl Space, ⌘K on a Mac).
    assert "<TopBoxField after={showMic ? <TopBarMic /> : undefined} />" in src
    box = _code("components/omnibox/TopBox.tsx")
    assert 'aria-label="Tell your agents anything, or find a session"' in box
    assert "const key = topBoxKey(mac);" in box
    # The box is the bar's centre: before the right group, which ends at ⚙.
    bar = src[src.index("export function TopBar(") :]
    assert bar.index("<TopBoxSlot") < bar.index('id="settings-btn"')


def test_verify_is_not_on_the_top_bar():
    """docs/behaviors.md §4: Verify stopped being a place — it is a stop on the
    route. 1.0's upper bar (SPEC §5.1) is + New, the top box, the bell, ⋯ More,
    ? and ⚙; Incoming is the lower bar's first tab; Alt+V and the palette fly
    to the behaviors."""
    src = _code("components/TopBar.tsx")
    assert 'id="verify-btn"' not in src
    assert 'openDialogFor("verify")' not in src
    assert 'id="flights-btn"' not in src
    bar = src[src.index("export function TopBar(") :]
    assert (
        bar.index('id="new-btn"')
        < bar.index("<TopBoxSlot")
        < bar.index('id="settings-btn"')
    )
    assert 'id: "intake-btn",' in _code("components/LowerBar.tsx")


def test_schedule_is_found_without_the_command_prompt():
    """The owner couldn't find templates ("only through the command prompt").
    The upper bar lost its Schedule button in 1.0 (SPEC §5.1) and ⋯ More its
    Schedule row (T-185, SPEC §8 "What moved"): Schedule is Incoming ›
    Scheduled, a tab of the lower bar's Incoming page that says how many
    runs failed, and Alt+S opens it (SPEC §8.4.2, T-053; its own tab since
    T-055: the Schedule window retired into it). One click from the upper
    bar comes back only as a Layout switch that starts off (SPEC §12.0)."""
    src = _code("components/TopBar.tsx")
    assert 'openDialogFor("schedule")' not in src
    assert 'row("schedule"' not in src
    assert "{showScheduled && <ScheduledItem />}" in src
    assert 'run: () => useUi.getState().openDialogFor("intake", "scheduled"),' in _code(
        "lib/keymap.ts"
    )
    tabs = _code("components/work/IncomingTab.tsx")
    assert '{t.key === "scheduled" && <ScheduledFailedMark />}' in tabs
    page = _code("components/work/IncomingTab.tsx")
    assert "<ScheduledTab target={target} />" in page
    assert "TemplatesDialog" not in page
    css = (_SRC / "components" / "TopBar.css").read_text()
    assert "#schedule-btn" not in css
    assert "#flights-btn" not in css


def test_the_bell_is_a_feed_and_its_waiting_rows_live_in_todo():
    """docs/vision/todo.md: what waits on you moved from the bell to the To-do
    dialog's Blocking group (the same rows, components/todo/BlockingRow); the
    bell is the feed of what happened, with one "N waiting on you → To-do"
    line."""
    src = _code("components/NotificationsBell.tsx")
    row = _code("components/todo/BlockingRow.tsx")
    assert 'import { WaitingRow } from "../outbox/WaitingRow";' in row
    # Every clarify row answers in place; only a family's can redirect.
    assert 'variant="bell"' in row
    # The bell still reads THE one Needs-you list (lib/needsYou), for its line.
    assert "const needs = useNeedsYou();" in src
    assert "blockingRows(needs)" in src
    assert "NotifToggle" not in src and "mf-notify-state" not in src
    assert '"mf-open-bell"' in src and '"mf-close-bell"' in src
    # The badge counts unread rows that need you (lib/notifClass); the
    # waiting rows are one line.
    assert "needCount > 99" in src and "needCount === 0" in src
    assert "bellCount(notifs, seenTs)" in src
    # Its one line prints THE count, the server's (lib/oneList, T-173).
    assert "const needN = oneCount ? oneCount.count : attn.length;" in src
    assert "{waitingLine(needN)}" in src
    # A run toast that needs you opens the bell; a finished one shows its
    # group where it lives (its rail header, else its lead's Thread).
    toasts = _src("components/EventToasts.tsx")
    assert 'new CustomEvent("mf-open-bell"' in toasts
    assert "else showGroup(n.run);" in toasts
    assert "revealGroup(" not in _code("components/EventToasts.tsx")
    assert 'openDialogFor("outbox"' not in _code("components/EventToasts.tsx")


def test_a_click_that_replaces_its_own_control_keeps_the_bell_open():
    """Controls that swap themselves out on click ("+N more", the preview's
    "edit" → a textarea): React commits before the document listener runs, so
    a `contains(target)` test saw a detached node and closed the bell under
    the user — the path at dispatch time doesn't."""
    src = _code("components/NotificationsBell.tsx")
    # The panel is a ui/Popover (T-024): it closes on a pointerdown outside,
    # read in the capture phase before React commits, so a control the click
    # replaces is still in the tree when it is checked.
    assert "<Popover" in src
    assert "popRef.current?.contains(t)" not in src
    place = _code("components/ui/placement.ts")
    assert 'document.addEventListener("pointerdown", onDown, true);' in place
    assert "if (inTree(t, ref.current.tree)) return;" in place
    # mf-open-bell naming a waiting row opens Decisions at that row (To-do
    # folded into it: lib/todoHub openWaiting). A group-level escalation (no
    # session) is sent as "run:<id>" and found by its run id.
    assert "openWaiting(row.key);" in src
    assert "r.waiting?.run?.id === runId" in src
    assert '"run:" + n.run' in _src("components/EventToasts.tsx")


def test_a_group_row_in_the_bell_reveals_its_header_on_the_rail():
    """No Outbox to open on a group: the bell's history row (and a needs-you
    row that was already answered) shows the group where it lives — its rail
    header, scrolled to and flashed; a split / one-for-all group has no
    header, so its lead's Team run tab (else a member row). Nothing left of the
    group is a quiet no-op."""
    bell = _code("components/NotificationsBell.tsx")
    assert 'openDialogFor("outbox"' not in bell
    assert bell.count("showGroup(n.run);") == 2
    assert "revealGroup(" not in bell
    assert "openTeamRun(n.lead);" in bell
    show = _code("lib/showGroup.ts")
    assert "if (!runId || revealGroup(runId)) return;" in show
    assert 'if ("lead" in to) openTeamRun(to.lead);' in show
    assert "else selectSession(to.row);" in show
    reveal = _code("lib/revealGroup.ts")
    assert (
        'document.querySelectorAll<HTMLElement>("li.run-group-head[data-run]")'
        in reveal
    )
    assert "el.dataset.run === runId" in reveal
    assert "if (!head) return false;" in reveal
    assert "head.classList.add(FLASH);" in reveal
    assert "data-run={group.id}" in _src("components/sidebar/RunGroupHeader.tsx")
    css = _src("components/sidebar/RunGroup.css")
    assert ".run-group-head.rg-flash {" in css
    assert "animation: notif-flash 1.4s ease-out;" in css


def test_the_moved_rows_keep_their_names():
    """Bundle pins find these by name — the move must not rename them."""
    src = _src("components/outbox/WaitingRow.tsx")
    for name in (
        "export function WaitingRow(",
        "function doWaitAction(",
        "function BudgetRow(",
        "function ApproveButtons(",
        "function ApprovePreview(",
        "const editedMessage = new Map",
        "export function RowMain(",
        "export function openSession(",
    ):
        assert name in src, name
    assert src.count('"/ship-now"') == 1


def test_no_native_dialog_calls_in_the_new_or_edited_files():
    """Electron has no window.prompt / confirm / alert: they do nothing there."""
    for rel in (
        "components/customize/CustomizeDialog.tsx",
        "components/customize/SidebarBarsPicker.tsx",
        "components/customize/PaneHeaderPicker.tsx",
        "components/customize/CustomizeRow.tsx",
        "components/sidebar/FooterCustomize.tsx",
        "components/dialogs/PromptsDialog.tsx",
        "components/outbox/WaitingRow.tsx",
        "components/outbox/outbox.ts",
        "components/NotificationsBell.tsx",
        "components/EventToasts.tsx",
        "components/TopBar.tsx",
        "components/palette/CommandPalette.tsx",
        "lib/keymap.ts",
        "lib/revealGroup.ts",
        "lib/showGroup.ts",
        "components/sidebar/RunGroupHeader.tsx",
        "components/grid/RunLeadPanel.tsx",
        "App.tsx",
    ):
        code = _code(rel)
        # A bare call or a window.* one; `pastePrompt(` and friends are fine.
        hits = re.findall(r"(?:(?<![\w.])|window\.)(?:confirm|alert|prompt)\(", code)
        assert not hits, (rel, hits)


def test_the_palette_lists_commands_before_focus_rows():
    src = _src("components/palette/CommandPalette.tsx")
    order = [
        'label: "New session…"',
        'label: "Incoming…"',
        'label: "Customize…"',
        "label: `${actionLabel(id, c)} — ${name}`",
        'label: "Focus: " + windowName(inst.title)',
    ]
    at = [src.index(x) for x in order]
    assert at == sorted(at), order
    for label in (
        'label: "Prompts…", hint: "manage saved prompts"',
        'label: "Assistant instructions (agent file)…"',
        'label: "Recently closed…", hint: "reopen or delete closed sessions"',
        '  "pr",\n',
        '  "merge",\n',
        'label: "Go to the next Verify stop that needs you"',
        'label: "Show the Verify board"',
        'label: "Customize…", hint: "choose sidebar bars and the pane header"',
    ):
        assert label in src, label
    for gone in (
        "Start several sessions…",
        "Create PR —",
        "Merge PR to staging",
        "New from Recently closed…",
        'hint: "session"',
        # Ctrl+Shift+T reopens the LAST session; it never opened this dialog.
        'label: "Recently closed…", hint: "Ctrl+Shift+T"',
        # The Outbox is gone as a place.
        "Outbox",
        'openDialogFor("outbox")',
    ):
        assert gone not in src, gone


def test_saved_prompts_own_pasting_into_running_sessions():
    """Saved prompts is the ONE place that pastes text into running sessions
    (the templates manager's send row is gone). Two surfaces — the sidebar
    Prompts bar (the daily door) and the Prompts dialog (Manage) — share ONE
    paste path, lib/promptPaste.ts, and one target picker model: the focused
    session, any other running one, or all of them."""
    paste = _code("lib/promptPaste.ts")
    assert paste.count('"/send"') == 1
    assert "submit: false, dialog_safe: true" in paste
    assert "pasteIntoAll(titles, send)" in paste
    assert "pastedAllToast(ok.length)" in paste
    assert "errorPop(" in paste
    assert "if (busy) return false;" in paste
    src = _code("components/dialogs/PromptsDialog.tsx")
    assert '"/send"' not in src
    assert "useInstances()" in src and '"/api/instances"' not in src
    assert "promptTargets(focused, running," in src
    bar = _code("components/sidebar/PromptsBar.tsx")
    assert '"/send"' not in bar
    # The bar pastes into the FOCUSED session only, then hands it the keyboard
    # so Enter sends; other targets (or all running) are the dialog's job.
    assert 'const target = focused || "";' in bar
    assert "if (await pastePrompt(target, [], p.prompt)) focusTerm(target);" in bar
    assert "prompts-bar-target" not in bar and "<select" not in bar
    assert "promptTargets(" not in bar
    assert 'openDialogFor("prompts")' in bar
    assert "PRESETS_CHANGED" in bar
    assert 'case "prompts":' in _code("components/sidebar/SidebarBars.tsx")
    src = _code("components/dialogs/PromptsDialog.tsx")
    # The target is a ui/Picker (one kind of drop-down), never a native select.
    assert "<Picker" in src and 'id="prompts-target"' in src and "<select" not in src
    assert 'useUi.getState().openDialog === "prompts"' in src
    lib = _src("lib/promptTargets.ts")
    assert "All running sessions (${running.length})" in lib
    assert "running.length >= 2" in lib
    assert "press Enter in each to send" in lib
    # The ⋮ crash: React clears e.currentTarget once the handler returns, so
    # the rect is read BEFORE setPop, never inside its updater.
    assert "const anchor = e.currentTarget.getBoundingClientRect();" in src
    for upd in re.findall(r"setPop\(\(cur\).*?\);", src, flags=re.S):
        assert "currentTarget" not in upd, upd


def test_prompts_bar_is_one_row_with_the_prompts_in_a_menu():
    """The bar is ONE row (label · "Paste ▾") at any number of saved
    prompts. Wrapping chips stacked one per line in the 260px sidebar (prompt
    names are phrases) and took ~150px of the session list."""
    bar = _code("components/sidebar/PromptsBar.tsx")
    assert 'id="prompts-bar-menu"' in bar
    assert 'Paste <Icon name="chev-d" size={12} />' in bar
    assert 'aria-haspopup="menu"' in bar
    assert "<PromptsMenu" in bar
    # The old layout is gone, not just joined by the new one.
    assert "pb-chip" not in bar and "prompts-bar-manage" not in bar
    css = _src("components/sidebar/toolbars.css")
    assert "pb-chip" not in css and "max-height: 104px" not in css
    assert ".pb-target" not in css
    bar_rule = re.search(r"#prompts-bar \{(.*?)\}", css, flags=re.S).group(1)
    assert "flex-direction: column" not in bar_rule
    # The menu is a ui/Menu (T-024): roles, keys and the portal are ui's.
    menu = _code("components/sidebar/PromptsMenu.tsx")
    assert 'id="prompts-menu"' in menu and "<Menu" in menu
    assert "Manage prompts…" in menu
    assert "onSelect: onManage" in menu and "onSelect: () => onPick(p)" in menu
    assert '"/send"' not in menu, "the menu never pastes; the bar does"
    # Arrows/Enter at the menu must not reach the session behind it.
    assert '"prompts-menu",' in _src("lib/keymap.ts")


def test_new_page_two_templates_strip_says_what_a_template_is():
    # The strip moved out of NewSessionDialog.tsx into its own component.
    src = _src("components/dialogs/newSession/TemplatesStrip.tsx")
    # Round 4: the head says what each part of a chip does (▶ runs, ⏰
    # schedules, the name fills the form), and the door to the dialog reads
    # "Open Schedule…" — the dialog's own name — rather than an edit-only
    # "Manage…" (or the "All templates…" that opened a dialog titled Schedule).
    assert '<span title="Your templates — one list on every computer">' in src
    # The marks are the play and schedule icons since T-026, the same two
    # the chip's own buttons draw.
    assert (
        '— <Icon name="play" size={12} /> runs one now · '
        '<Icon name="schedule" size={12} /> schedules it · its name fills the form'
    ) in src
    assert "onClick={() => onRun(t)}" in src and "onClick={() => onSchedule(t)}" in src
    run_btn = src[src.index("onClick={() => onRun(t)}") :]
    assert (
        run_btn[: run_btn.index("</button>")]
        .rstrip()
        .endswith('<Icon name="play" size={12} />')
    )
    sched_btn = src[src.index("onClick={() => onSchedule(t)}") :]
    assert (
        '<Icon name="schedule" size={12} />'
        in sched_btn[: sched_btn.index("</button>")]
    )
    assert "Open Schedule…" in src
