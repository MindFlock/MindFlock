/**
 * Settings in plain words, one control per row (pass 2, M12), and the copy
 * slips the judge listed that live in Settings and Schedule (m1). The Voice
 * screen's own checks are in voiceScreen.test.ts ("plain words first").
 */
import { describe, expect, it } from "vitest";
import { SEARCH_PLACEHOLDER } from "../components/settings/SettingsSearch";
import { SURFACE_NOTES } from "../components/settings/screens/Appearance";
import { code, css } from "./sourceText";

describe("no first paragraph that restates the screen's head", () => {
  it("is gone from Orchestration, People, Custom agents, Disk cleanup, Extensions, Connections and Voice", () => {
    const gone: Array<[string, string]> = [
      ["components/settings/screens/AgentOrchestration.tsx", "Agents can see the other sessions"],
      ["components/settings/screens/PeerLinks.tsx", "Work with another person's MindFlock"],
      ["components/settings/screens/Providers.tsx", "Point an agent at a build MindFlock can't find"],
      ["components/settings/screens/Cleanup.tsx", "Only worktrees that are safe to lose go"],
      ["components/settings/screens/Extensions.tsx", "Each extension adds one sidebar bar"],
      ["components/settings/screens/Connections.tsx", "Connect sets one up; Test checks it now."],
      ["components/settings/screens/Voice.tsx", 'id="voice-intro"'],
    ];
    for (const [f, text] of gone) expect(code(f), f).not.toContain(text);
    // What "safe" means is still one click away, beside the control it governs.
    expect(code("components/settings/screens/Cleanup.tsx")).toMatch(/Clean up\{" "\}\s*<InfoTip label="What counts as safe">/);
  });
});

describe("Workspace and Agents say it without git jargon", () => {
  it("the first heading is where sessions keep their code, and the head no longer says it too", () => {
    const ws = code("components/settings/screens/Workspace.tsx");
    expect(ws).toContain('<Card title="Folders" sub="Where sessions keep their code">');
    expect(ws).not.toContain("Where your worktrees live");
    expect(code("components/settings/SettingsDialog.tsx")).toContain('lede: "Folders, branches and shipping."');
  });

  it("an agent that isn't installed is an offer on its tile, not 'Not installed'", () => {
    const cc = code("components/settings/screens/CodingCli.tsx");
    expect(cc).toContain('tile.state === "missing" ? { text: "Install…", icon: undefined }');
    expect(cc).not.toContain("Not installed — how to install");
  });
});

describe("Notifications: one control per row", () => {
  it("the always-on bell says so as text (SPEC §9.3), never a static green On", () => {
    const n = code("components/settings/screens/Notifications.tsx");
    expect(n).toMatch(/<Row id="notif-bell" label="The bell" help="Lists everything, always">\s*<span className="notif-always">Always on<\/span>/);
    expect(css("components/settings/screens/notifications.css")).toMatch(/\.notif-always \{[^}]*color: var\(--muted\)/);
    expect(n).not.toContain("notif-channel-state");
    expect(css("components/settings/screens/notifications.css")).not.toContain(".notif-channel-state");
    // A locked switch looks locked.
    expect(css("components/dialogs/smallDialogs.css")).toMatch(/\.ca-switch input:disabled\+\.ca-slider \{[^}]*cursor: not-allowed/);
  });
});

describe("Connections: one pill style, buttons act and links go", () => {
  const pill = (sheet: string, tone: string) =>
    css(sheet).match(new RegExp("\\.conn-pill\\.conn-" + tone + " \\{([^}]*)\\}"))?.[1] ?? "";

  it("every pill is outline and text in its tone, no fill, no dashes", () => {
    for (const [sheet, tone] of [
      ["components/settings/screens/ticketingConnections.css", "connected"],
      ["components/settings/screens/ticketingConnections.css", "attention"],
      ["components/settings/screens/connections.css", "needs_attention"],
      ["components/settings/screens/connections.css", "off"],
      ["components/settings/screens/connections.css", "neutral"],
    ]) {
      const body = pill(sheet, tone);
      expect(body, tone).toContain("background: transparent;");
      expect(body, tone).not.toContain("dashed");
    }
  });

  it("Docs is a link, not a button among the actions; the counts are a plain line, not a caps title", () => {
    const c = code("components/settings/screens/Connections.tsx");
    expect(c).toContain('<a className="conn-docs" href={c.docs}');
    expect(c).not.toContain('className="btn btn-secondary conn-docs"');
    expect(c).not.toMatch(/Status\{" "\}/);
    expect(c).toContain('<p className="set-hint conn-summary" data-tour="settings-status">');
  });
});

describe("Appearance: what sets each theme apart", () => {
  it("a name and one descriptor, never a parenthesis on top", () => {
    const a = code("components/settings/screens/Appearance.tsx");
    const quiet = a.match(/const SURFACES[\s\S]*?\["cardinal"/)?.[0] ?? "";
    expect(quiet).toContain('["", "Swallow"]');
    expect(quiet).not.toContain("(");
    for (const note of Object.values(SURFACE_NOTES)) expect(note).not.toMatch(/[()]/);
    expect(SURFACE_NOTES[""]).toBe("Default blue-grey");
  });

  it("the preview paints the page and a card on it, so the light sets differ", () => {
    expect(code("components/settings/screens/Appearance.tsx")).toContain('<span className="tp-card">');
    const sheet = css("components/settings/screens/Appearance.css");
    expect(sheet).toMatch(/\.theme-preview \.tp-win \{[^}]*background: var\(--bg\)/);
    expect(sheet).toMatch(/\.theme-preview \.tp-card \{[^}]*background: var\(--panel\);[^}]*border: 1px solid var\(--border\)/);
  });

  it("names the ways that still switch it (the top bar's theme button is gone), not a moon", () => {
    const a = code("components/settings/screens/Appearance.tsx");
    // "Every bird has both" read twice (newcomer judge 3, line 14).
    expect(a).toContain("Every theme below comes in light and dark. Ctrl+Shift+L or More in the top bar switches too");
    expect(a).not.toContain("Every bird has both");
    expect(a).not.toContain("The theme button");
    expect(a).not.toContain("The moon");
  });
});

describe("the copy slips (pass 2, m1)", () => {
  it("one line, two lines: the scroll speed's unit agrees with its number", () => {
    // Appearance › Terminal since T-061; the row's help says "per wheel notch".
    const g = code("components/settings/screens/Appearance.tsx");
    expect(g).toContain('const unit = (v: number) => (fmt(v) === "1" ? "line" : "lines");');
    expect(g).toContain("{fmt(pos / 3)} {unit(pos / 3)}");
    expect(g).toContain('help="How far the mouse wheel scrolls a terminal; below 1 a notch is damped"');
    expect(g).not.toContain(">lines per wheel notch<");
  });

  it("an ellipsis character and no spaces inside the parentheses", () => {
    expect(SEARCH_PLACEHOLDER).toBe("Search settings… (Ctrl+F)");
    for (const f of [
      "components/dialogs/RecentDialog.tsx",
      "components/intake/IssuesTab.tsx",
      "components/intake/PullRequestsTab.tsx",
      "components/intake/QueueTab.tsx",
      "components/intake/TicketsTab.tsx",
    ]) {
      expect(code(f), f).toContain("… (Ctrl+F)");
      expect(code(f), f).not.toContain("( Ctrl+F )");
    }
  });
});
