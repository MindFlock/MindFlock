/** Settings, UX round 2: Notifications never shows a template placeholder
 * and groups its events; Connections leads with what you use and shows other
 * agents neutrally; the palette finds settings by the words people type. */
import { describe, expect, it } from "vitest";
import type { ConnectionRow } from "../api/types";
import { groupRules, hasPlaceholder, NOTIFY_GROUPS, ruleCopy } from "../components/settings/screens/notifyCopy";
import {
  isCoreRow,
  plainDetail,
  rowName,
  shownStatus,
  splitRows,
  summaryLine,
} from "../components/settings/screens/Connections";
import { flagsPlaceholder } from "../components/settings/screens/CodingCli";
import { SECTIONS } from "../components/settings/SettingsDialog";
import { SETTINGS_SEARCH, searchSettings, settingsActions } from "../components/palette/settingsSearch";
import dialogSrc from "../components/settings/SettingsDialog.tsx?raw";
import paletteSrc from "../components/omnibox/TopBox.tsx?raw";
import notifSrc from "../components/settings/screens/Notifications.tsx?raw";
import codingSrc from "../components/settings/screens/CodingCli.tsx?raw";
import generalSrc from "../components/settings/screens/General.tsx?raw";

/** Every rule id the server ships (backend/web/addons/notify.py), with the
 * templated title/body it sends — the screen must never show these bodies. */
const SERVER_RULES = [
  ["session_offline", "The agent process is gone — Restart it from the rail."],
  ["needs_input", "The agent is waiting on a clarification."],
  ["pr_closed", "The pull request is no longer open."],
  ["pr_approved", "A reviewer approved the pull request — it is ready to merge."],
  ["pr_changes_requested", "A reviewer asked for changes on the pull request."],
  ["budget_exceeded", "The session's estimated cost crossed its configured budget."],
  ["usage_limit", "The agent hit its usage limit."],
  ["usage_restored", "The provider's window reset — {session} can run again."],
  ["session_idle", "The agent finished its turn."],
  ["run_needs_you", "{detail}"],
  ["run_finished", "{detail}"],
  ["run_task_shipped", "{detail}"],
  ["precommit_running", "A commit triggered the pre-commit hooks."],
  ["precommit_failed", "A commit was blocked by the pre-commit hooks — re-commit to continue."],
  ["verify_plan_ready", "The agent finished writing the checklist for this work."],
  ["verify_plan_failed", "No checklist was written — open Verify for the reason."],
  ["verify_run_finished", "The agent worked the checklist — open Verify for what it found."],
  ["verify_run_gave_up", "The run recorded no answers — the plan is back to unchecked."],
  ["red_zone_blocked", "MindFlock {detail}."],
  ["red_zone_breached", "The agent {detail}."],
  ["red_zone_tampered", "{detail}."],
  ["device_join", "{detail}"],
].map(([id, body]) => ({ id, label: id, title: "{session}: x", body, enabled: true }));

describe("Notifications copy", () => {
  it("shows the server's label and description, never its templated title or body", () => {
    // The plain words live on the server (notify.py `description`, pinned in
    // tests/unit/test_notify_rules.py); the row prefers them over the body.
    for (const r of SERVER_RULES) {
      const c = ruleCopy({ ...r, label: "Plain label", description: "One plain line." });
      expect(c, r.id).toEqual({ label: "Plain label", desc: "One plain line." });
    }
  });

  it("a rule from before descriptions keeps a finished body, never a template", () => {
    expect(hasPlaceholder("{detail}")).toBe(true);
    expect(ruleCopy({ id: "a", label: "A", body: "Done." }).desc).toBe("Done.");
    expect(ruleCopy({ id: "b", label: "B", body: "{detail}" }).desc).toBe("");
    expect(ruleCopy({ id: "c", label: "C", description: "{detail}", body: "Done." }).desc).toBe("Done.");
  });

  it("an unknown rule never shows a templated body or a {placeholder} title", () => {
    expect(ruleCopy({ id: "new_rule", label: "Something new", body: "{detail}" })).toEqual({
      label: "Something new",
      desc: "",
    });
    expect(ruleCopy({ id: "x", title: "{session} did it", body: "Done." })).toEqual({
      label: "Another event",
      desc: "Done.",
    });
  });

  it("groups: the server's 8 groups in the spec's order, every rule exactly once, a stranger under Other", () => {
    expect(NOTIFY_GROUPS.map((g) => g.title)).toEqual([
      "Sessions",
      "Routes",
      "Pull requests",
      "Needs you",
      "Verify",
      "Usage & money",
      "Safety",
      "This computer",
    ]);
    const tagged = SERVER_RULES.map((r, i) => ({ ...r, group: i === 0 ? "nowhere" : NOTIFY_GROUPS[i % 8].id }));
    const groups = groupRules(tagged);
    const shown = groups.flatMap((g) => g.rules.map((r) => r.id));
    // Every rule lands somewhere exactly once; an unknown group goes last.
    expect(shown.sort()).toEqual(SERVER_RULES.map((r) => r.id).sort());
    expect(groups[groups.length - 1]).toMatchObject({ id: "other", title: "Other" });
    expect(groups[groups.length - 1].rules.map((r) => r.id)).toEqual(["session_offline"]);
  });

  it("the screen renders our words, the channels block first, and never rule.body", () => {
    expect(notifSrc).toContain("ruleCopy(rule)");
    expect(notifSrc).not.toContain("{rule.body");
    expect(notifSrc.indexOf('title="Where alerts go"')).toBeLessThan(notifSrc.indexOf('title="What sends one"'));
    expect(notifSrc).toContain('label="This computer"');
    expect(notifSrc).not.toContain("Desktop / Chrome notifications");
  });
});

const row = (over: Partial<ConnectionRow> & Record<string, unknown>): ConnectionRow =>
  ({ id: "x", name: "X", kind: "agent", status: "connected", detail: "", action: null, test: null, ...over }) as ConnectionRow;

describe("Connections leads with what you use", () => {
  const rows = [
    row({ id: "agent", provider: "claude", default: true, detail: "signed in (login state found in /h/.claude.json) · /usr/bin/claude" }),
    row({ id: "agent:codex", provider: "codex", status: "needs_attention", detail: "installed, not signed in · /x/codex" }),
    row({ id: "agent:aider", provider: "aider", status: "off", detail: "not installed — `aider` not found on PATH" }),
    row({ id: "agent:agy", provider: "antigravity", detail: "installed · sign-in can't be checked from here · /x/agy" }),
    row({ id: "github", kind: "github", status: "off", detail: "You are not logged into any GitHub hosts. To log in, run: gh auth login · PR review: no repos set" }),
    row({ id: "ticketing", kind: "tracker", status: "off", name: "Ticketing" }),
    row({ id: "devices", kind: "devices", status: "needs_attention" }),
  ];

  it("splits default agent + GitHub + tracker / other agents / the rest", () => {
    const { core, otherAgents, rest } = splitRows(rows);
    expect(core.map((r) => r.id)).toEqual(["agent", "github", "ticketing"]);
    expect(otherAgents.map((r) => r.id)).toEqual(["agent:codex", "agent:aider", "agent:agy"]);
    expect(rest.map((r) => r.id)).toEqual(["devices"]);
  });

  it("the header counts what you use — the same rows in both modes", () => {
    expect(summaryLine(rows.filter(isCoreRow))).toBe("1 connected · 0 need attention · 2 off");
  });

  it("an agent you never set up is neutral, not a warning", () => {
    expect(shownStatus(rows[1])).toMatchObject({ pill: "Not set up", tone: "neutral" });
    expect(shownStatus(rows[2])).toMatchObject({ pill: "Not installed", tone: "neutral" });
    expect(shownStatus(rows[3])).toMatchObject({ pill: "Installed", tone: "neutral" });
    expect(shownStatus(rows[0])).toMatchObject({ pill: "Connected", tone: "connected" });
  });

  it("a failing Test outranks a stored Connected (both screens then agree)", () => {
    expect(shownStatus(rows[0], { ok: false, text: "no login" })).toMatchObject({
      status: "needs_attention",
      pill: "Needs attention",
    });
  });

  it("names agents by product, with no file paths or raw gh output", () => {
    expect(rowName(rows[0])).toBe("Agent · Claude Code");
    expect(rowName(rows[5])).toBe("Ticket tracker");
    expect(plainDetail(rows[0])).toBe("Signed in");
    expect(plainDetail(rows[3])).not.toContain("/x/agy");
    expect(plainDetail(rows[4])).toBe("Not connected. Agents can't open pull requests yet.");
    expect(
      plainDetail(row({ kind: "github", account: "octo", detail: "authenticated as @octo (token from settings) · PR review on · org/a" }))
    ).toBe("Connected as @octo · PR review on · org/a");
  });
});

describe("Agents screen", () => {
  it("never suggests a permission-skipping flag, and follows the agent", () => {
    expect(codingSrc).not.toContain('placeholder="--dangerously-skip-permissions"');
    expect(flagsPlaceholder("claude")).not.toMatch(/dangerous|skip|bypass|yes-always/);
    expect(flagsPlaceholder("aider")).toContain("--no-auto-commits");
    expect(flagsPlaceholder("goose")).toBe("");
    // Each agent's own flags (its row under Installed agents) show its own example.
    expect(codingSrc).toContain("placeholder={flagsPlaceholder(provider)}");
  });

  it("answers 'how many at once' plainly; the ticket limit is New work's, linked", () => {
    expect(codingSrc).toContain('id="coding-sessions-at-once"');
    // engine.max_sessions is New work › Ticket sessions' row (T-071); this one links to it.
    expect(codingSrc).not.toContain('field="max_sessions"');
    expect(codingSrc).toMatch(
      /<Row\s+id="coding-ticket-sessions-at-once"\s+label="Ticket sessions at once"[\s\S]{0,300}openSettingRow\("new-work", "engine\.max_sessions"\)/
    );
    // The agent limit itself is a live box now (general.max_live_agents, This computer).
    expect(codingSrc).toMatch(/id="coding-sessions-at-once"\s+group="general"\s+field="max_live_agents"\s+chips=\{\["This computer"\]\}/);
    expect(codingSrc).toContain("{SESSIONS_AT_ONCE_HINT}"); // lib/waitWhy: true about the agent limit (waitReason.test)
  });

  it("General carries no internal event id", () => {
    expect(generalSrc).not.toContain("session.budget_exceeded");
  });
});

describe("palette settings search", () => {
  it("every entry names a real screen or section, under a label the nav shows for it", () => {
    // A screen key reads as the screen's label or as the section that holds
    // it ("Accounts & limits → Per-session budget" lands on the Spending
    // card); a section id (a door section's row) reads as that section.
    const labels = new Map<string, string>();
    for (const m of dialogSrc.matchAll(/\{ key: "([a-z]+)", label: "([^"]+)"/g)) labels.set(m[1], m[2]);
    const holder = new Map<string, string>();
    for (const sec of SECTIONS) if ("parts" in sec) for (const part of sec.parts) holder.set(part.screen, sec.label);
    const sectionLabel = new Map<string, string>(SECTIONS.map((sec) => [sec.id, sec.label]));
    for (const e of SETTINGS_SEARCH) {
      const head = e.label.split(" → ")[0];
      if (labels.has(e.key)) expect([labels.get(e.key), holder.get(e.key)], e.label).toContain(head);
      else expect(sectionLabel.get(e.key), e.label).toBe(head);
    }
  });

  it("finds the screens by the words a new user types", () => {
    const first = (q: string) => searchSettings(q).map((e) => e.label);
    expect(first("github")).toContain("Connections → GitHub");
    expect(first("notification")[0]).toBe("Notifications");
    expect(first("worktree")).toContain("Projects & git");
    expect(first("parallel")).toContain("Agents → Sessions running at once");
    expect(first("concurrency")).toContain("Agents → Sessions running at once");
    expect(first("phone")).toEqual(expect.arrayContaining(["Notifications → Phone alerts", "Your phone"]));
    expect(first("token")).toEqual(expect.arrayContaining(["Connections → GitHub", "Access & security"]));
    expect(first("theme")).toEqual(["Appearance"]);
    expect(first("how many sessions")).toContain("Agents → Sessions running at once");
  });

  it("offers nothing for an empty or one-letter query, and labels rows 'Settings → …'", () => {
    expect(settingsActions("")).toEqual([]);
    expect(settingsActions("g")).toEqual([]);
    expect(settingsActions("github")[0].label).toMatch(/^Settings → /);
  });

  it("is merged into the top box's results in one place", () => {
    // The rows come from the settings index (lib/settingsSearch, T-062);
    // searchSettings and settingsMatchScore still say when a curated entry
    // leads a short search.
    expect(paletteSrc).toContain('import { searchSettings, settingsMatchScore } from "../palette/settingsSearch";');
    expect(paletteSrc).toContain('import { settingsIndexActions, useSettingsIndexSchema } from "../../lib/settingsSearch";');
    expect(paletteSrc.match(/settingsIndexActions\(/g)).toHaveLength(1);
    expect(paletteSrc).not.toMatch(/\bsettingsActions\(/);
  });
});
