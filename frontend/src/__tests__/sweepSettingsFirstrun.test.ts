/** The 2026-12-14 settings sweep (page by page, with the usability lab):
 *  - Settings search finds a setting by the words a person uses for the job
 *    ("slowed down", "keep awake", "long command", "git author", "ticket
 *    source", "hooks", "merge"), and "git author" no longer lands on Security
 *    nor "log in" on System logs;
 *  - every search anchor is an id its screen really renders;
 *  - Custom agents folds the agents that aren't installed into one closed
 *    "Not installed on this computer (N)";
 *  - Connections no longer calls 43 uninstalled agents "on this computer";
 *  - Notifications' 42 alerts sit in the server's 8 groups (T-065);
 *  - General's power fold is grouped by job and shows (closed) in basic mode;
 *  - Customize names the bundled extensions' bars;
 *  - Help lists the tours and How MindFlock works;
 *  - the nav's switch says "Show all settings" and names what it adds; two
 *    screens are renamed (IDE → Editor, Engine & updates → Updates &
 *    restart) and the old names still find them;
 *  - the welcome picture's three parts stay on one line at phone width. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SETTINGS_SEARCH, searchSettings } from "../components/palette/settingsSearch";
import { SECTIONS } from "../components/settings/SettingsDialog";
import { splitProviderRows, type Row } from "../lib/providerRows";
import { installableLine, otherAgentsView } from "../components/settings/screens/Connections";
import { NOTIFY_GROUPS, OTHER_GROUP, cellState, groupRules } from "../components/settings/screens/notifyCopy";
import { AdvancedFold } from "../components/settings/settingsMode";
import { resolveScreenKey } from "../components/settings/screenKeys";
import { ASSISTANT_SETTINGS_SCREENS } from "../lib/assistantHost";
import type { ConnectionRow } from "../api/types";
import { SOURCES, code, src } from "./sourceText";

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const REGISTRY = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));

const first = (q: string) => searchSettings(q, 3)[0]?.label;

describe("settings search finds a setting by the job's words", () => {
  const cases: Array<[string, string]> = [
    // This computer's rows live in Health since T-061 (SPEC §9.3).
    ["slowed down", "Health → Make room for new work"],
    ["cpu", "Health → Make room for new work"],
    ["long command", "General → Long-command alert"],
    ["command warning", "General → Long-command alert"],
    ["keep awake", "Health → Keep this computer awake"],
    ["lid", "Health → Keep this computer awake"],
    ["crash", "General → Restart agents when MindFlock starts again"],
    ["what's new", "General → What's new"],
    ["ticket source", "Connections → Ticket tracker"],
    ["git author", "Your computers → You"],
    ["email", "Your computers → You"],
    ["pre-commit", "Projects & git → Retryable pre-commit hooks"],
    ["merge", "Routes & checks → Default route for batches"],
    ["yolo", "Agents → Ask before it acts"],
    // The budgets are Accounts & limits' Spending card (SPEC §9.3).
    ["budget", "Accounts & limits → Per-session budget"],
    ["money", "Accounts & limits → Spending"],
    ["sleep", "Health → Put idle agents to sleep"],
  ];
  for (const [q, want] of cases) it(`"${q}" → ${want}`, () => expect(first(q)).toBe(want));

  it('"git author" no longer lands on Security, nor "log in" on System logs', () => {
    expect(first("git author")).not.toBe("Security");
    expect(searchSettings("log in", 2).map((e) => e.label)).not.toContain("System logs");
    expect(searchSettings("second account", 1)[0].label).toBe("Accounts");
    // Both kinds of hook, the commit's and your own scripts.
    expect(searchSettings("hooks", 2).map((e) => e.label).sort()).toEqual([
      "Agent teams → Checks before a start or a prompt",
      "Projects & git → Retryable pre-commit hooks",
    ]);
  });

  it("every anchor is an id or attribute the app's sources render", () => {
    for (const e of SETTINGS_SEARCH) {
      if (!e.anchor) continue;
      const id = /^#([\w-]+)$/.exec(e.anchor)?.[1];
      const attr = /^\[([\w-]+)="([\w.-]+)"\]$/.exec(e.anchor);
      // A registry row's id is its key, dotted ([id="engine.mode"]): drawn
      // by RegistryCard from the registry, so it must be a row the registry
      // places on the page the entry opens.
      if (attr && attr[1] === "id" && attr[2].includes(".")) {
        const def = REGISTRY.settings.find((d: { id: string }) => d.id === attr[2]);
        // The entry names the section, or a screen of it.
        const home = SECTIONS.find((x) => x.id === e.key || x.parts?.some((p) => p.screen === e.key))?.id;
        expect(def && !def.file_only && def.section, e.label + " " + e.anchor).toBe(home);
        continue;
      }
      const hit = Object.values(SOURCES).some((t) =>
        id ? t.includes('id="' + id + '"') : attr ? t.includes(attr[1] + "=") : false
      );
      expect(hit, e.label + " " + e.anchor).toBe(true);
    }
  });

  it("no entry turns advanced settings on any more: there is no mode", () => {
    expect(SETTINGS_SEARCH.filter((e) => "advanced" in e)).toEqual([]);
  });
});

const prow = (name: string, over: Partial<Extract<Row, { kind: "provider" }>> = {}): Row => ({
  kind: "provider",
  name,
  isDefault: false,
  installed: false,
  installLabel: "",
  installTitle: "",
  installHint: "",
  launchHint: "",
  signIn: "not-installed",
  signInLabel: "",
  signInDetail: "",
  canSignIn: false,
  binaryPath: "",
  binaryPinnedBy: "",
  ...over,
});

describe("Custom agents folds the agents that aren't installed", () => {
  it("keeps the default, installed, custom, pathed and broken rows open; folds the rest in order", () => {
    const rows: Row[] = [
      prow("claude", { isDefault: true, installed: true }),
      prow("codex"),
      prow("aider", { installed: true }),
      prow("goose"),
      prow("mycli"),
      prow("pi", { binaryPath: "/opt/pi" }),
      { kind: "error", file: "bad.toml", error: "parse" },
    ];
    const { shown, folded } = splitProviderRows(rows, (n) => n === "mycli");
    expect(shown.map((r) => (r.kind === "error" ? r.file : r.name))).toEqual(["claude", "aider", "mycli", "pi", "bad.toml"]);
    expect(folded.map((r) => r.name)).toEqual(["codex", "goose"]);
  });

  it("the screen draws the folded ones in one closed fold with their count", () => {
    const providers = src("components/settings/screens/Providers.tsx");
    // The Installed agents card's More options (ui/Card: closed, opened by search).
    expect(providers).toContain("summary: `Not installed on this computer (${folded.length})`,");
    expect(providers).toContain("count: folded.length,");
    expect(providers).toMatch(/<div id="prov-not-installed" className="set-agents-list">\s*\{folded\.map\(renderRow\)\}/);
  });
});

const conn = (id: string, status: ConnectionRow["status"]): ConnectionRow =>
  ({ id, name: id, kind: "agent", status, detail: "", action: null, test: null, provider: id }) as ConnectionRow;

describe("Connections' other agents", () => {
  it("counts only the agents on this computer; the rest is one line", () => {
    const v = otherAgentsView([conn("codex", "off"), conn("aider", "connected"), conn("goose", "needs_attention"), conn("pi", "off")]);
    expect(v.here.map((c) => c.id)).toEqual(["aider", "goose"]);
    expect(v.installable).toBe(2);
    expect(installableLine(2)).toBe("2 more agents can be installed.");
    expect(installableLine(1)).toBe("1 more agent can be installed.");
  });

  it("the fold's count is the installed ones, and the line points at Agents", () => {
    const c = src("components/settings/screens/Connections.tsx");
    expect(c).toContain("{`Other agents on this computer (${otherHere.length})`}");
    expect(c).not.toContain("Other agents on this computer (${otherAgents.length})");
    expect(c).toMatch(/id="connections-installable"[\s\S]*deps\.gotoScreen\("coding"\)[\s\S]*Set one up in Agents ›/);
  });
});

/** Every rule id the server ships (backend/web/addons/notify.py); the python
 * test tests/unit/test_settings_sweep_notify_groups.py pins this list there. */
const SERVER_IDS = [
  "session_offline", "needs_input", "pr_closed", "pr_approved", "pr_changes_requested", "budget_exceeded",
  "usage_limit", "usage_restored", "session_idle", "run_needs_you", "run_finished", "run_task_shipped",
  "precommit_running", "precommit_failed", "verify_plan_ready", "verify_plan_failed", "verify_plan_due",
  "verify_run_failed", "verify_needs_you", "verify_run_finished", "verify_run_gave_up", "long_command",
  "red_zone_blocked", "red_zone_breached", "red_zone_tampered", "device_join", "device_pair_unfinished",
  "flight_needs_you", "todo_due", "todo_answered", "todo_checked", "todo_approval_wanted", "todo_review_ready", "followup_needs_you",
  "flight_finished", "sessions_held", "sessions_slept", "helper_restarted", "cleanup_available", "template_run_failed",
  "template_run_skipped", "unattended_failed",
];

/** The server's groups (notify.py NOTIFY_GROUPS), in its order; the same
 * python test pins this copy against the server. */
const SERVER_GROUPS: Array<[string, string[]]> = [
  ["sessions", ["needs_input", "session_idle", "session_offline", "run_needs_you", "run_finished", "run_task_shipped"]],
  ["routes", ["flight_needs_you", "flight_finished"]],
  ["prs", ["pr_approved", "pr_changes_requested", "pr_closed"]],
  ["needs", ["todo_review_ready", "todo_approval_wanted", "todo_answered", "todo_checked", "todo_due", "followup_needs_you"]],
  ["verify", ["verify_plan_due", "verify_needs_you", "verify_run_failed", "verify_run_finished", "verify_run_gave_up", "verify_plan_ready", "verify_plan_failed"]],
  ["usage", ["usage_limit", "usage_restored", "budget_exceeded"]],
  ["safety", ["red_zone_breached", "red_zone_tampered", "red_zone_blocked", "device_join", "device_pair_unfinished"]],
  ["computer", ["long_command", "precommit_failed", "precommit_running", "unattended_failed", "template_run_failed", "template_run_skipped", "sessions_held", "sessions_slept", "helper_restarted", "cleanup_available"]],
];

describe("Notifications' 42 alerts sit in 8 groups (T-065)", () => {
  it("every server rule is in one group, and the screen knows each group in the server's order", () => {
    const placed = SERVER_GROUPS.flatMap(([, ids]) => ids);
    expect(new Set(placed).size).toBe(placed.length);
    expect([...placed].sort()).toEqual([...SERVER_IDS].sort());
    expect(NOTIFY_GROUPS.map((g) => g.id)).toEqual(SERVER_GROUPS.map(([id]) => id));
    for (const g of NOTIFY_GROUPS) expect(g.help.length, g.id).toBeLessThanOrEqual(80);
  });

  it("the server's rules become 8 rows with the spec's counts; nothing is left out", () => {
    const groupOf = new Map(SERVER_GROUPS.flatMap(([g, ids]) => ids.map((id) => [id, g] as const)));
    const rules = SERVER_IDS.map((id) => ({ id, group: groupOf.get(id), enabled: true, phone: true }));
    const rows = groupRules(rules);
    expect(rows.map((g) => [g.title, g.rules.length])).toEqual([
      ["Sessions", 6],
      ["Routes", 2],
      ["Pull requests", 3],
      ["Needs you", 6],
      ["Verify", 7],
      ["Usage & money", 3],
      ["Safety", 5],
      ["This computer", 10],
    ]);
    expect(rows.reduce((n, g) => n + g.rules.length, 0)).toBe(42);
    // A rule the server adds in no known group is never lost: a ninth row.
    expect(groupRules([...rules, { id: "new_rule", group: "", enabled: true, phone: true }]).at(-1)).toMatchObject({
      id: OTHER_GROUP.id,
      rules: [{ id: "new_rule" }],
    });
    expect(cellState(rows[1].rules, "phone")).toEqual({ on: 2, total: 2, state: "on" });
  });
});

describe("General's old power fold went to the sections its rows belong to (T-061)", () => {
  const general = src("components/settings/screens/General.tsx");
  it("General keeps sessions; spending is Accounts & limits'; this computer is Health's", () => {
    expect(general).not.toContain("AdvancedFold");
    expect(general).not.toContain("GENERAL_FOLD_SUMMARY");
    const sessions = general.slice(general.indexOf('<Card title="Sessions"'));
    for (const id of ['id="general-revive-on-start"', 'id="general-save-scrollback"', 'id="general-long-command"', "<SessionSearchRow />"])
      expect(sessions.slice(0, sessions.indexOf("</Card>")), id).toContain(id);
    expect(general).toMatch(/function SessionSearchRow\(\) \{[\s\S]*?<Row\s+id="general-session-search"/);
    const spending = src("components/settings/screens/Spending.tsx");
    for (const f of ["session_budget_usd", "window_budget_usd", "resume_on_usage_reset"]) {
      expect(spending, f).toContain('field="' + f + '"');
      expect(general, f).not.toContain('field="' + f + '"');
    }
    const rows = general.slice(general.indexOf("export function ThisComputerRows("));
    for (const row of [
      '<KeepAwakeRow chips={envChip("general.keep_awake")} />',
      '<FairShareRow chips={envChip("general.fair_share")} />',
      '<SelfWatchRow chips={envChip("general.self_watch")} />',
      "<SleepIdleRow />",
    ])
      expect(rows, row).toContain(row);
    expect(src("components/settings/screens/ThisComputer.tsx")).toContain("<ThisComputerRows envChip={envChip} />");
  });

  it("a rare setting outside a card still folds, closed: it doesn't disappear", () => {
    const html = renderToStaticMarkup(
      createElement(AdvancedFold, { id: "x-advanced", summary: "Rare things", defaultOpen: false, children: "row" })
    );
    expect(html).toContain("<span>More options · Rare things</span></summary>");
    expect(html).toContain("row");
    expect(html).not.toMatch(/<details[^>]*open/);
  });
});

describe("Customize and Help", () => {
  it("Customize names each bundled extension's bar, so two Usage rows can be told apart", () => {
    const picker = src("components/customize/SidebarBarsPicker.tsx");
    for (const k of ["ext:optimizer", "ext:workflow", "ext:dbclient"]) expect(picker, k).toContain('"' + k + '": {');
    expect(picker).toContain("Usage report extension");
  });

  it("Help holds SPEC §5.7's rows and no tour: the welcome lives in Settings → General's Help", () => {
    const help = src("components/help/HelpMenu.tsx");
    const rows = help.slice(help.indexOf("export function helpEntries"));
    const at = ['label: "Keyboard shortcuts"', 'label: "Docs"', "label: whatsNewLabel(s.version)", 'label: "Report a problem…"', 'label: "About this page"'].map((r) => rows.indexOf(r));
    expect(at.every((i) => i > 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(help).not.toMatch(/Replay a (guided )?tour|The welcome and how it works/);
    // Nothing in Help opens by itself (OD-83): no effect opens the menu but F1's ask.
    expect(help).toMatch(/if \(menuAsk\) m\.triggerProps\.onClick\(\);/);
  });
});

describe("the nav's switch and the renamed screens", () => {
  it("is gone: every section is always in the nav (SPEC §9.1)", () => {
    const nav = code("components/settings/SettingsNav.tsx");
    expect(nav).not.toMatch(/Show all settings|Show fewer|AdvancedToggle|set-mode-toggle/);
    expect(src("components/settings/settingsMode.tsx")).not.toMatch(/export (const|function) (SHOW_ALL|SHOW_FEWER|moreLine|AdvancedToggle)/);
  });

  it("keeps the keys and the old names: the term tooltip, search and the assistant's labels", () => {
    const dialog = src("components/settings/SettingsDialog.tsx");
    expect(dialog).toMatch(/\{ key: "ide", label: "Editor", [^\n]*term: "IDE"/);
    expect(dialog).toMatch(/\{ key: "advanced", label: "Updates", [^\n]*term: "Engine & updates"/);
    expect(ASSISTANT_SETTINGS_SCREENS.ide).toBe("Editor");
    expect(ASSISTANT_SETTINGS_SCREENS.advanced).toBe("Updates");
    expect(searchSettings("engine & updates")[0]?.key).toBe("advanced");
    expect(searchSettings("ide")[0]?.key).toBe("ide");
    expect(searchSettings("editor")[0]?.key).toBe("ide");
    expect(resolveScreenKey("advanced", ["advanced", "ide"])).toBe("advanced");
  });

  it("Updates opens on Updates, not on an 'Engine' heading over one pointer row", () => {
    const adv = src("components/settings/screens/Advanced.tsx");
    const body = adv.slice(adv.indexOf("export function Advanced("));
    expect(body).not.toContain(">Engine</h3>");
    expect(body).toMatch(/return \(\s*<>\s*<UpdatesBlock \/>/);
    expect(body.indexOf("<UpdatesBlock />")).toBeLessThan(body.indexOf('<Card title="Server">'));
  });
});

describe("first run: the welcome picture at phone width", () => {
  it("narrows the three cells so they stay on one line (no dangling arrow)", () => {
    const css = src("components/onboarding/Vision.css");
    const m = css.match(/@media \(max-width: 480px\) \{([\s\S]*?)\n\}/);
    expect(m, "phone-width rule").toBeTruthy();
    expect(m![1]).toMatch(/\.vp-cell[\s\S]*width: 88px/);
    // 3 cells + 2 arrows fit a 420px window's card (~340px of content).
    expect(3 * 88 + 2 * 20).toBeLessThanOrEqual(340);
  });
});

describe("pointers where people looked first (the first-click test)", () => {
  it("Agents points at the fair-share switch on Health › This computer, opening its fold", () => {
    // T-061 moved the switch from General to Health › This computer; the
    // pointer went to General, where it no longer is (fixed in T-066).
    const c = src("components/settings/screens/CodingCli.tsx");
    expect(c).toMatch(/id="coding-fair-share-pointer"[\s\S]*gotoScreen\("thiscomputer"\);\s*revealInSettings\("#general-fair-share"\);/);
    expect(src("components/settings/screens/ThisComputer.tsx")).toContain("<ThisComputerRows envChip={envChip} />");
    expect(src("components/settings/screens/General.tsx")).toContain('id="general-fair-share"');
  });

  it("Notifications' This computer group points at the long-command warning itself", () => {
    const n = src("components/settings/screens/Notifications.tsx");
    expect(n).toMatch(/group\.id === "computer"[\s\S]*id="notif-long-command-pointer"[\s\S]*revealInSettings\("#general-long-command"\)/);
    expect(SERVER_GROUPS.find(([g]) => g === "computer")?.[1]).toContain("long_command");
  });
});
