"""Calm start: a first-time user sees one welcome at a time and one box in New.

Source-level (frontend/src), not bundle-level: every check here is about which
code path exists at all, and Vite's rewrites of the bundle would only add noise
to that. Comments are stripped first where a check bans a call, because the
modules document the retired calls in prose so nobody reinvents them.
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def _read(rel: str) -> str:
    return (_SRC / rel).read_text(encoding="utf-8")


def _code(text: str) -> str:
    """Source with block, JSX and line comments removed (the ``[^:"'`]`` guard
    keeps a ``https://`` inside a string from reading as a comment)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(^|[^:\"'`\\])//.*$", r"\1", text, flags=re.M)


# NewSessionDialog.tsx and the modules it was split into, the dialog first and
# the rest in the order the form draws them, so the ordering checks below still
# read top-down.
_NEW_FILES = (
    "components/dialogs/NewSessionDialog.tsx",
    "components/dialogs/newSession.ts",
    "components/dialogs/newSession/DescribeSection.tsx",
    "components/dialogs/newSession/TemplatesStrip.tsx",
    "components/dialogs/newSession/FolderPicker.tsx",
    "components/dialogs/newSession/FolderBrowser.tsx",
    "components/dialogs/newSession/AgentAccount.tsx",
    "components/dialogs/newSession/WorkspaceFold.tsx",
    "components/dialogs/newSession/PromptFold.tsx",
    "components/dialogs/newSession/LaunchFold.tsx",
    "components/dialogs/newSession/FooterActions.tsx",
    "lib/newSessionSubmit.ts",
)


def _new() -> str:
    return "\n".join(_read(rel) for rel in _NEW_FILES)


class TestNewDialog:
    def test_saving_a_prompt_never_calls_window_prompt(self):
        # Electron implements no prompt(): the old Save… asked for a name with
        # window.prompt and silently did nothing in the desktop app.
        code = _code(_new())
        assert "window.prompt" not in code
        assert not re.search(r"(?<![\w.])prompt\(", code)
        # The form's one save is "Save as template…", an inline name row
        # (never a prompt()); prompts themselves are added in the Prompts
        # dialog, which New's Manage… opens and which hands back to New.
        assert 'id="new-save-tpl-name"' in code
        assert 'id="new-save-tpl-save"' in code
        assert "Insert saved text…" in code
        assert 'openDialogFor("prompts", "new")' in code

    def test_new_has_no_tab_strip(self):
        # T-051 (decision 87, SPEC §8.4.1): one dialog, one screen, no tabs.
        # The Session/Ticket strip (once drawn only with a tracker) is gone,
        # whatever is connected.
        code = _code(_new())
        assert "ticketingOk" not in code
        assert "shownTab" not in code
        assert "NEW_TABS" not in code
        assert "nf-tabs" not in code
        # Filing a ticket is Start ▾'s "File it as a ticket…" (T-166, ledger
        # I19): its own dialog over New, holding the box's words, not a tab.
        assert code.count("<NewTicketPane") == 1
        assert '<Dialog size="M" title="File it as a ticket"' in code
        assert "<NewWorkHead" in code

    def test_page_one_start_reads_for_one_session_and_starts_a_list(self):
        # 2026-12-01: the separate "Let the agent pick the folder…" button is
        # gone; page 1's Start IS that read for one session (the form opens
        # for review), and a list's Start still starts its rows.
        code = _code(_new())
        assert 'id="new-describe-go"' not in code
        assert "onClick={runMode ? () => void startRun() : startReview}" in code

    def test_the_help_line_sits_under_the_box_not_under_options(self):
        # "Your coding CLI reads this…" explains the box; with the Options fold
        # between them, "this" read as the fold.
        code = _code(_new())
        # The help is the "Start: <agent> picks the folder…" line, drawn
        # right under the box, before the options (the "Runs in" line it
        # replaced is gone, 2026-12-01).
        assert 'id="new-describe-help"' in code
        assert "StartsInLine" not in code
        # Since 0f8fbc541 page 1 draws no options at all (they were a
        # batch's, and New takes no batch): the help comes straight after
        # the box, with no fold between them.
        assert "<RunOptions" not in code
        box, help_ = code.index('id="new-describe-text"'), code.index(
            'id="new-describe-help"'
        )
        assert box < help_
        between = code[box:help_]
        assert "<details" not in between and "-fold" not in between

    def test_page_one_is_only_the_prompt(self):
        # The owner: "too much on that new first page — I should be able to
        # just prompt and it fills out the second menu if I want more detail,
        # or I just create session". Options (Fast-track, "Starts in") draw on
        # page 1 for an Intake batch only; Auto-split lives on the form.
        code = _code(_new())
        # Options drew on page 1 for an Intake batch only; since 0f8fbc541
        # New takes no batch (Incoming's Start together goes to Home's
        # field), so page 1 draws none at all.
        assert "<RunOptions" not in code
        assert "batch &&" not in code
        # The Route row sits on the form above its fold (SPEC §7.3: never
        # under More options); Auto-split stays in the fold.
        assert code.index('id="new-ft-row"') < code.index('id="new-advanced"')
        assert code.index('id="new-advanced"') < code.index('id="new-split-row"')
        # Review details first is back for every single-session prompt.
        # (A run is now only the form's auto-split: no list mode.)
        assert "const runMode = splitOn;" in code

    def test_a_start_shows_each_choice_with_its_value_a_press_away(self):
        # The promise New's Options fold kept ("a first-time user's New is
        # one box and three buttons, and the choices are a click away with
        # their value already on screen"; a list kept every row on screen)
        # lives in Home's field since 0f8fbc541 took New's batch, the fold's
        # only user. Each card's choices are chips that show their value
        # (the route among them), and several lines show their group's two
        # choices, one PR or each its own and how many at once, by value.
        code = _code(_read("components/home/PlanCards.tsx"))
        assert (
            '<MenuChip icon="route" label={item.route.label || "Just the agent"} title="Route" entries={route} />'
            in code
        )
        assert (
            '<MenuChip icon="pr" label={g.grouping === "together" ? "One PR for all " + n : "Each its own PR"}'
            in code
        )
        assert (
            '<MenuChip icon="queue" label={g.concurrency >= n ? "All at once" : g.concurrency + " at a time"}'
            in code
        )
        # New's form keeps one session's Route on screen, above its fold
        # (test_page_one_is_only_the_prompt); the fold of the batch is gone.
        assert 'id="new-options"' not in _code(_read("components/dialogs/NewList.tsx"))

    def test_split_box_is_absent_on_a_server_that_cannot_split(self):
        code = _code(_read("components/dialogs/SplitCheck.tsx"))
        assert "if (!gate.ok && gate.reason === SERVER_NO_SPLIT) return null;" in code

    def test_copy_points_at_the_bell_and_the_row_not_the_outbox(self):
        for rel in (*_NEW_FILES, "lib/runStart.ts", "lib/laneActions.ts"):
            code = _code(_read(rel))
            assert "in the Outbox" not in code, rel
            assert "Outbox first" not in code, rel


class TestFirstRun:
    def test_the_welcome_is_one_card_that_hands_over_to_the_coach_tour(self):
        """1.0 (T-085, SPEC §10.1): the welcome is one card in the corner
        after the first session starts — "Your first bird is flying", Got it
        and "Show me around (1 min)", which starts the one coach tour. It
        never takes the keyboard. No slide ever sends a 0-session user into
        Intake's tracker wizard again ("Set up now"), and no exit stacks a
        second checklist modal ("Open Setup")."""
        src = _read("components/onboarding/WelcomeTour.tsx")
        assert 'BIRD_TITLE = "Your first bird is flying"' in src
        assert 'SHOW_ME_AROUND = "Show me around (1 min)"' in src
        assert 'ui.openCoachTour("welcome")' in src
        assert 'role="group"' in src and "autoFocus" not in src
        assert "Set up now" not in src and "Open Setup" not in src
        assert "const SLIDES" not in src and "LEGACY_SCREEN_TABS" not in src

    def test_setup_never_opens_itself(self):
        """The Setup modal opens from the chip, the doctor chip, the palette and
        `?setup=1` — never from a failing doctor probe (the old rule, a third
        first-run surface on top of the tour and the grid card)."""
        for rel in (
            "components/dialogs/SetupDialog.tsx",
            "components/setup/DoctorList.tsx",
        ):
            src = _code(_read(rel))
            assert "shouldAutoShowSetup" not in src
            assert "sessions > 0" not in src
        doctor = _code(_read("components/setup/DoctorList.tsx"))
        assert "consumeSetupIntent()" in doctor
        model = _read("components/setup/setupModel.ts")
        assert 'v !== "1" && v !== "install"' in model

    def test_app_never_opens_the_tour(self):
        """App never opens it: only the palette, the ? sheet and Settings →
        General → Help do (a new install starts on Home; pinned in
        tours.test.ts); seen is the synced `welcome_tour` pref, never a
        per-browser flag."""
        app = _code(_read("App.tsx"))
        assert "tourDecision" not in app and "openTour" not in app
        store = _code(_read("state/store.ts"))
        assert "tourDone" not in store and "mf_tour_done" not in store
        palette = _read("components/palette/CommandPalette.tsx")
        assert "run: () => showWelcome()" in palette and "replayTour" not in palette
        assert "showWelcome(" in _read("components/settings/screens/General.tsx")
        assert "shortcuts-tour" in _read("components/palette/ShortcutsSheet.tsx")

    def test_setup_has_no_account_test_forms(self):
        src = _read("components/setup/SetupChecklist.tsx")
        # GitHub is the Connect GitHub dialog (its own Test), not a fold test;
        # a tracker's token goes in its Intake source, not a second form here.
        assert "setup-test-github" not in src
        assert "openConnectGitHub()" in src
        assert "setup-test-shortcut" not in src
        assert "setup-shortcut-token" not in src
        assert "Tokens live in" not in src

    def test_checklist_is_one_component_in_three_groups(self):
        src = _read("components/setup/SetupChecklist.tsx")
        for step in ("tools", "agent_login", "repo", "github", "tracker", "phone"):
            assert 'step("%s")' % step in src, step
        for group in ("start", "connect", "later"):
            assert 'data-group="%s"' % group in src, group
        # The phone is folded under "Optional, later", never a getting-started step.
        later = src.index('className="setup-later"')
        assert src.index('data-step="phone"') > later
        # Both surfaces render the same component.
        assert "<SetupChecklist />" in _read("components/grid/TerminalGrid.tsx")
        assert "<SetupChecklist />" in _read("components/dialogs/SetupDialog.tsx")
        # Round 5: the phone extra is ONE line pointing at Settings → Your
        # phone — no Tailscale install/fix (sudo) commands and no QR in the
        # first-hour checklist (r5-firsthour #5–#7).
        assert '"install-tailscale"' not in src and '"fix-tailscale"' not in src
        assert "Set up in Settings → Your phone" in src
        assert 'data-phone="qr"' not in src  # the QR lives in Settings → Your phone now

    def test_grid_card_says_get_set_up(self):
        src = _read("components/grid/TerminalGrid.tsx")
        assert "<h2>Get set up</h2>" in src
        assert "Three steps to your first agent" in src
        assert "⋯ menu" not in src
        assert "Click a session's row in the sidebar to show it." in src
