"""Calm surface, Intake / Verify / Settings half: source-level pins.

What these hold in place:

- ONE Fast-track ladder. The pane's ⏩, the row › menu and New's Options read
  Off / Commit / Push / Open PR / Merge when green; Intake's pickers used to
  add a sixth word ("Agent only") for what Off already does. The intake rows
  offer an explicit ``off`` (the start routes accept it) and the source / repo
  defaults show a stored ``agent`` as Off.
- The per-row pickers fold behind an "Options" toggle, with a one-line summary
  of what Start will use.
- Settings → Security and → Accounts confirm inline: the desktop app has no
  native ``confirm()``, so the OLD call sites must stay gone, not merely gain a
  new row beside them.
- The Settings nav is grouped, without moving a key or a label.
- Auto-start rows say "will auto-start" only when their section is on.

Source-level on purpose: these are statements about which words and calls the
components contain, which a bundle-wide search would answer for the whole app
rather than for the file that owns them.
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
_INTAKE = _SRC / "components" / "intake"
_SETTINGS = _SRC / "components" / "settings"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _code(path: Path) -> str:
    """The file with its comments removed, so a sentence ABOUT a word (or a
    call) is not mistaken for the word being rendered (or the call made)."""
    text = _read(path)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", text)


# --------------------------------------------------------------------------
# One ladder
# --------------------------------------------------------------------------


def test_no_intake_picker_renders_agent_only():
    for name in ("kit.tsx", "TicketsTab.tsx", "RepoSources.tsx"):
        code = _code(_INTAKE / name)
        assert "Agent only" not in code, name
        # ONE ladder: every picker draws its words from lib/autopilot's
        # LANE_LABEL, never a second table of its own.
        assert "DEPTH_LABELS" not in code, name


def test_the_ladder_has_no_agent_rung_to_render():
    src = _read(_INTAKE.parent.parent / "lib" / "autopilot.ts")
    assert (
        'export const SOURCE_DEPTHS: readonly Lane[] = ["commit", "push", "pr"];' in src
    )
    # "Agent only" is now the vocabulary's word for the bottom rung (leave —
    # nothing ships), not an agent rung on the ladder (docs/vocabulary.md).
    assert 'SOURCE_OFF_LABEL = "Agent only"' in src


def test_source_and_repo_pickers_drop_the_agent_rung():
    # Consolidation (2026-11-02): one "Goes as far as" control (PlanSelect)
    # replaces Fast-track-to + the Stops chips on both cards.
    for name in ("TicketsTab.tsx", "RepoSources.tsx"):
        code = _code(_INTAKE / name)
        assert "<PlanSelect" in code, name
        assert "Off — stop after the agent works" not in code, name
    # Its rungs come from the one source ladder (no agent rung, no Merge).
    flights = _read(_INTAKE.parent.parent / "lib" / "flights.ts")
    assert "const rung = capSourceDepth(src.depth);" in flights


def test_row_picker_offers_an_explicit_off_and_names_its_default():
    code = _code(_INTAKE / "kit.tsx")
    assert '{ id: "off", label: LANE_LABEL.leave }' in code
    # Offered only when the default is something other than Off.
    assert '...(!defaultIsOff ? [{ id: "off", label: LANE_LABEL.leave }] : []),' in code
    assert "SESSION_DEPTHS.map(" in code
    # "Default (…)" names what the empty choice resolves to — never the bare
    # "Configured (…)" jargon.
    assert '"Default (" + defaultDepth + ")"' in code
    assert '"Default (" + (configuredAgent || "app default") + ")"' in code
    assert "Configured (" not in code
    # The effort picker keeps its no-effort wording.
    assert "No effort (" in code


def test_a_stored_agent_rung_reads_as_off():
    # The one ladder folds every wire spelling of Off ("agent" included);
    # the row picker labels through it.
    ladder = _read(_INTAKE.parent.parent / "lib" / "autopilot.ts")
    assert 'if (s === "agent" || s === "off" || s === "none") return "leave";' in ladder
    assert "laneLabel(configuredDepth)" in _code(_INTAKE / "kit.tsx")
    # A source's stored "agent" reads as Stop after the agent, through the
    # same cap the server applies (capSourceDepth → normalizeLane).
    assert "export function capSourceDepth(" in ladder


def test_ticket_fast_track_hint_is_one_sentence_pair():
    src = re.sub(r"\s+", " ", _read(_INTAKE / "TicketsTab.tsx"))
    # Plain words (round 2): when it happens, and why Merge isn't offered here —
    # one line, because Fast-track now sits beside Agent in a two-column row
    # (edit in place), where a paragraph-length hint made the row ragged.
    # Consolidation: the card's one control is PlanSelect ("Goes as far as");
    # Merge stays per item, and the control's rungs say what each does.
    assert "<PlanSelect" in src
    plan_select = _read(_INTAKE.parent / "flights" / "PlanSelect.tsx")
    assert "Merge stays per item" in plan_select


# --------------------------------------------------------------------------
# Row options fold
# --------------------------------------------------------------------------


def test_row_pickers_fold_behind_options():
    code = _code(_INTAKE / "kit.tsx")
    assert '"linklike ik-item-opts"' in code
    assert "aria-expanded={showPicks}" in code
    # Shown when opened OR when any picker holds a pick — a choice that will be
    # applied is never hidden.
    assert "const showPicks = optsOpen || picked;" in code
    assert "{showPicks && (" in code
    assert '"ik-item-uses"' in code
    # The collapsed line names Fast-track the way New's Options summary does:
    # a bare "Off" beside Start now read as "this item is off".
    # Consolidation: the source's "Goes as far as" names the default, so the
    # collapsed line names only a pick made for this one item.
    assert 'depth ? "Just this one: " + laneLabel(depth) : ""' in code
    # The payload shapes the bundle pins rely on are untouched.
    for tab in ("PullRequestsTab.tsx", "IssuesTab.tsx", "TicketsTab.tsx"):
        assert "agent ? { agent } : {}" in _read(_INTAKE / tab), tab


# --------------------------------------------------------------------------
# Auto-start
# --------------------------------------------------------------------------


def test_auto_start_chip_depends_on_the_section_state():
    code = _code(_INTAKE / "QueueTab.tsx")
    assert 'eligible={s.state === "on"}' in code
    assert 'eligibleLabel={s.state === "on" ? "will auto-start" : ""}' in code
    # The unconditional chip is gone.
    assert not re.search(r"\beligible\s*\n\s*eligibleLabel=\"will auto-start\"", code)
    # ...and so is the toolbar's unconditional "N items will auto-start": it
    # counts only the sections that are on, and says "waiting" for the rest.
    assert '.filter((sec) => sec.state === "on")' in code
    assert 'total + " waiting · " + autoTotal + " will auto-start"' in code


# --------------------------------------------------------------------------
# Work first
# --------------------------------------------------------------------------


def test_github_tabs_have_no_repository_cards_under_the_work():
    # Add once, edit where it shows: no card list below the work. A watched
    # repository's heading carries Edit; "+ Add source" opens the add flow at
    # the FOOT of the tab (it grows downward, nothing on screen moves) — and
    # it is the only thing there while nothing is watched.
    for name in ("PullRequestsTab.tsx", "IssuesTab.tsx"):
        code = re.sub(r"\s+", " ", _code(_INTAKE / name))
        assert "RepoSourceList" not in code, name
        # Round 5: the wizard never opens by itself on an empty tab — one
        # setup card (Connect GitHub → pick a repo → turn on) leads instead.
        assert "const showAdd = !!adding;" in code, name
        assert '<WorkListPanel key="work"' in code, name
        # Order: the switch, the GitHub line, the work, Advanced, the add flow.
        order = [
            "<GithubSetupCard",
            "<AutoStartLink",
            "<GithubStatusLine",
            "? workList : null",
            "<summary>Advanced options</summary>",
            "{addFlow}",
        ]
        idx = [code.index(o) for o in order]
        assert idx == sorted(idx), (name, idx)


def test_watched_repositories_are_one_line_on_the_behaviors_board():
    """The Verify dialog is retired; its watched-repositories line moved to the
    Behaviors board's ⋯ settings (components/behaviors/WatchedRepositories.tsx)
    — one quiet "Watching …" line, Edit repositories opens the Intake editor."""
    code = re.sub(
        r"\s+",
        " ",
        _code(_SRC / "components" / "behaviors" / "WatchedRepositories.tsx"),
    )
    assert '<span className="ik-watching-label">Watching</span>' in code
    assert '<RepoEditor use="verify"' in code
    assert not (_SRC / "components" / "dialogs" / "VerifyDialog.tsx").exists()
    settings = _code(_SRC / "components" / "behaviors" / "BehaviorsSettings.tsx")
    assert "<WatchedRepositories liveBranch={liveBranch} />" in settings


def test_tickets_put_the_work_before_the_sources():
    code = _code(_INTAKE / "TicketsTab.tsx")
    body = code[code.index("export function TicketsTab(") :]
    assert body.index("<AssignedTickets") < body.index('id="ticketing-sources"')


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------


def test_security_and_accounts_never_call_a_native_confirm():
    for name in ("Security.tsx", "Accounts.tsx"):
        code = _code(_SETTINGS / "screens" / name)
        assert not re.search(r"\bconfirm\(", code), name
    # Both ask with ui/Confirm, the kit's dialog, which the desktop app draws
    # like any other (T-025 moved Security off the inline row).
    assert "<Confirm" in _code(_SETTINGS / "screens" / "Security.tsx")
    assert "<Confirm" in _code(_SETTINGS / "screens" / "Accounts.tsx")
    sec = _read(_SETTINGS / "screens" / "Security.tsx")
    assert 'verb="Turn it off"' in sec
    assert "Make a new token" in sec
    # Same server calls as before.
    assert '"/api/settings/auth-token/rotate"' in sec
    assert 's.saveField("general", "auth_mode", "off")' in sec
    acc = _read(_SETTINGS / "screens" / "Accounts.tsx")
    # A removal the server refuses (sessions still on it) asks once more.
    assert 'verb={removing.force ? "Remove anyway" : "Remove"}' in acc
    assert "!!r.force," in acc


def test_devices_screen_asks_inline_and_owns_settings_sync():
    """Settings → Your devices: Remove / Leave ask with ui/Confirm and codes are
    typed into inline inputs — the desktop app has no native confirm/prompt,
    so either would silently do nothing there. Settings sync moved here from
    Security (it only runs between your own devices)."""
    dev = _code(_SETTINGS / "screens" / "Devices.tsx")
    assert not re.search(r"\b(confirm|prompt|alert)\(", dev)
    assert "<Confirm" in dev
    for route in (
        '"/api/fleet"',
        '"/api/fleet/invite"',
        '"/api/fleet/join"',
        '"/api/fleet/request"',
        '"/api/fleet/add-paired"',
        '"/api/fleet/leave"',
        '"/api/devices/refresh"',
        '"/api/settings/sync"',
        '"/api/settings/sync/now"',
        '"/api/settings/sync/pin"',
    ):
        assert route in dev, route
    sec = _code(_SETTINGS / "screens" / "Security.tsx")
    assert "SettingsSyncRows" not in sec
    assert "/api/settings/sync" not in sec
    # Trusted Tailscale accounts moved under Your devices → Advanced.
    assert "TailnetTrustRows" not in sec
    assert "TailnetTrustRows" in _code(_SETTINGS / "screens" / "DevicesAdvanced.tsx")


def _screens_block() -> str:
    src = _read(_SETTINGS / "SettingsDialog.tsx")
    return src.split("const SCREENS = [", 1)[1].split("] as const", 1)[0]


def test_settings_nav_order_and_groups():
    # SPEC §9.3 (T-061): the screens keep their keys and order (deep links
    # and the CLI use them); the nav's groups are the 21 SECTIONS', each
    # section naming its group and the screens it holds.
    block = _screens_block()
    keys = re.findall(r'\{ key: "([^"]+)", label: "[^"]+",', block)
    assert keys == [
        "general",
        "appearance",
        "notifications",
        "coding",
        "accounts",
        "spending",
        "providers",
        "localmodel",
        "orchestration",
        "connections",
        # New work and Routes & checks: their own screens since T-071.
        "newwork",
        "routeschecks",
        "workspace",
        "ide",
        "cleanup",
        "voice",
        "keyboard",
        # Voice's and Your computers' drill-ins (SPEC §9.3, T-069): screens
        # of their own, opened from rows at their section's foot.
        "voicewords",
        "pronounce",
        "devices",
        "devicesync",
        "devicereach",
        "devicessh",
        "devicerollout",
        "mobile",
        "peer",
        "security",
        "extensions",
        "doctor",
        "logs",
        "thiscomputer",
        "advanced",
        "traffic",
        # SPEC §9.7: the last section, always in the nav (OD-82's Code tree).
        "experimental",
    ]
    # No screen carries a group or a mode of its own any more.
    assert ', group: "' not in block
    assert "advanced: true" not in block
    reg = re.sub(r"\s+", " ", _read(_SETTINGS / "SettingsDialog.tsx"))
    sections = reg.split("export const SECTIONS = [", 1)[1].split("] as const", 1)[0]
    found = re.findall(
        r'\{ id: "([a-z-]+)", group: "([a-z]+)", label: "([^"]+)"', sections
    )
    # Connections is its own page in Work since newcomer judge 5 (finding 7).
    assert [g for _, g, _ in found] == ["you"] * 5 + ["agents"] * 3 + ["work"] * 5 + [
        "devices"
    ] * 4 + ["mindflock"] * 4
    assert [label for _, _, label in found] == [
        "General",
        "Appearance",
        "Notifications",
        "Voice",
        "Keyboard",
        "Agents",
        "Accounts & limits",
        "Agent teams",
        "Incoming",
        "Routes & checks",
        "Projects & git",
        "Connections",
        "Disk cleanup",
        "Your computers",
        "Your phone",
        "People",
        "Access & security",
        "Health",
        "Updates",
        "Extensions",
        "Experimental",
    ]
    assert '{ key: "coding", label: "Agents", lede: ' in block


def test_settings_nav_draws_a_heading_per_group():
    # Settings is a page (SPEC §9.1): its nav (SettingsNav.tsx) draws the
    # sections under the registry's five groups, a heading before each.
    nav = _read(_SETTINGS / "SettingsNav.tsx")
    assert '"set-nav-group"' in nav
    assert "SETTINGS_GROUPS.map((g) => {" in nav
    reg = _read(_SETTINGS / "SettingsDialog.tsx")
    for g in ("You", "Agents", "Work", "Computers & people", "MindFlock"):
        assert (
            '{ id: "%s", label: "%s" }'
            % (
                {
                    "You": "you",
                    "Agents": "agents",
                    "Work": "work",
                    "Computers & people": "devices",
                    "MindFlock": "mindflock",
                }[g],
                g,
            )
            in reg
        ), g
    assert ".set-nav-group {" in _read(_SETTINGS / "SettingsDialog.css")


def test_notifications_no_longer_points_at_the_sidebar_header():
    assert "sidebar header" not in _read(_SETTINGS / "screens" / "Notifications.tsx")


def test_general_leads_with_getting_started_and_the_mcp_has_its_own_screen():
    src = _read(_SETTINGS / "screens" / "General.tsx")
    body = src[src.index("export function General(") :]
    body = body[: body.index("\n}\n")]
    # SPEC §9.3 (T-061): General opens on Help (Show the welcome again; no
    # tour list since T-085), then the Needs you card buttons, Sessions and
    # Start-up; no fold of its own.
    assert re.search(r"return \(\s*<>\s*<Help />\s*<CardWordsCard />", body)
    assert "AdvancedFold" not in src
    # The MCP rows moved out of General's fold to Agents → Agent orchestration.
    assert "Agent orchestration (MindFlock MCP)" not in src
    assert "AgentMcpRows" not in src
    orch = _read(_SETTINGS / "screens" / "AgentOrchestration.tsx")
    assert "function AgentMcpRows(" in orch and "<AgentMcpRows />" in orch
    assert "top bar" not in src
    # The plan-window budget moved to Accounts & limits › Spending.
    assert "sidebar's Usage bar" in _read(_SETTINGS / "screens" / "Spending.tsx")


def test_settings_copy_fixes():
    screens = _SETTINGS / "screens"
    assert '"IDE auto-adopt on"' in _read(screens / "Ide.tsx")
    assert "Cursor auto-adopt on" not in _read(screens / "Ide.tsx")
    ws = re.sub(r"\s+", " ", _read(screens / "Workspace.tsx"))
    # Round 2: the intro says what the screen is for, not what isn't on it.
    assert "nothing to set here per repo" not in ws
    assert "Ticketing source" not in ws
    assert 'toast("Saved");' in _read(_SETTINGS / "useSettings.tsx")
    ext = _read(screens / "Extensions.tsx")
    # One row grammar (T-061): the guide is a card, not a raw <details>.
    assert '<Card title="Write your own">' in ext
    assert "<details" not in ext


def test_platform_section_only_on_windows_or_when_set():
    src = _read(_SETTINGS / "screens" / "Advanced.tsx")
    assert "{showPlatform && (" in src
    assert "/Windows/.test(navigator.userAgent" in src
    assert '=== "win32"' in src
    assert 's.get("platform", "wsl_distro")' in src
    assert 's.get("platform", "wt_command")' in src
