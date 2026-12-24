/** Pass-2 rail and top-bar fixes (judge-claude M11, m6, m12, m13): the Tools
 * popover, the one-row offline banner, one session finder, and the version's
 * new home. Structural (source text) where the node environment has no DOM;
 * the pure pieces are called directly. */

import { describe, expect, it } from "vitest";
import { closesTools } from "../components/sidebar/ToolsFold";
import { engineVersion } from "../components/sidebar/engineVersion";
import { code, css } from "./sourceText";

const attrs = (...names: string[]) => ({ hasAttribute: (n: string) => names.includes(n) });

describe("Tools is a popover (M11)", () => {
  const src = code("components/sidebar/ToolsFold.tsx");

  it("never remembers being open: a reload starts with the sessions in sight", () => {
    expect(src).not.toContain("localStorage");
    expect(src).not.toContain("mf_toolsopen");
    expect(src).toContain("useState(false)");
  });

  it("floats over the list instead of pushing it down", () => {
    const sheet = css("components/sidebar/Sidebar.css");
    expect(sheet).toMatch(/#rail-tools\.open #rail-tools-body \{[^}]*position: absolute;/);
    expect(sheet).toMatch(/#rail-tools \{[^}]*position: relative;/);
  });

  it("closes on Escape and on a press outside it", () => {
    expect(src).toContain('e.key !== "Escape"');
    expect(src).toContain('addEventListener("pointerdown", onDown, true)');
    expect(src).toContain("toggleRef.current?.focus()");
  });

  it("a plain tool button closes it; one that opens its own menu keeps it up", () => {
    expect(closesTools(attrs())).toBe(true);
    expect(closesTools(attrs("aria-haspopup"))).toBe(false);
    expect(closesTools(attrs("aria-expanded"))).toBe(false);
    expect(closesTools(null)).toBe(false);
  });
});

describe("the offline banner is one compact row (M11)", () => {
  const src = code("components/sidebar/OfflineBar.tsx");

  it("short words on the row, the full sentence in its tooltip", () => {
    expect(src).toContain('held.length + " offline after a crash"');
    expect(src).toContain('offline.length + " offline"');
    expect(src).toContain("title={tip(sentence)}");
    // Restart for one, Restart all for several (common.md: Offline's action is Restart).
    expect(src).toContain('<Icon name="play" size={12} /> {many ? "Restart all" : "Restart"}');
  });

  it("never wraps", () => {
    const sheet = css("components/sidebar/BulkBar.css");
    expect(sheet).toMatch(/#offline-bar \{[^}]*flex-wrap: nowrap;/);
    expect(sheet).not.toMatch(/#offline-bar \.ob-low \{[^}]*flex: 1 0 100%/);
  });
});

describe("one session finder (m12)", () => {
  it("the top bar's magnifier opens the rail's finder, not the full palette", () => {
    const top = code("components/TopBar.tsx");
    const at = top.indexOf('id="palette-btn"');
    const btn = top.slice(at, top.indexOf("</button>", at));
    expect(btn).toContain("onClick={() => openSessionFinder()}");
    expect(btn).toContain('aria-label="Find a session"');
    expect(btn).not.toContain('openDialogFor("palette")');
    // The rail's "Find a session" opens the same thing.
    expect(code("components/sidebar/RailFind.tsx")).toContain("onClick={() => openSessionFinder()}");
  });
});

describe("the version's home", () => {
  it("is beside the wordmark (the owner wants it seen, 2026-12-14), the logo's tooltip and Help → What's new", () => {
    const top = code("components/TopBar.tsx");
    const brand = top.slice(top.indexOf('className={"tb-brand"'), top.indexOf('<div className="tb-drag"'));
    expect(brand).toContain("v{version}");
    expect(top).toContain('"MindFlock" + (version ? " v" + version : "") + " — What\'s new"');
    const help = code("components/sidebar/HelpMenu.tsx");
    expect(help).toContain('aside: version ? { text: "v" + version');
  });

  it("shows no made-up version for a source tree", () => {
    expect(engineVersion("0.17.2")).toBe("0.17.2");
    expect(engineVersion("0+unknown")).toBe("");
    expect(engineVersion(undefined)).toBe("");
  });

  it("the top bar's gauges are the UI font, small and muted", () => {
    // They left the rail's foot for the top bar (usage/TopGauges); every
    // top-bar button inherits the page font (TopBar.css "#topbar button").
    const sheet = css("components/TopBar.css");
    const rule = sheet.match(/#topbar \.tb-gauge \{[^}]*\}/)?.[0] || "";
    expect(rule).toContain("font-size: 11px;");
    expect(rule).toContain("color: var(--muted);");
    expect(sheet).toMatch(/#topbar button \{[^}]*font-family: inherit;/);
  });
});

describe("another device's needs-you rows, out of sight (M11)", () => {
  it("says the count first and names the device; the tooltip names the sessions", async () => {
    const { farNeedsText, farNeedsTip, farName } = await import("../components/sidebar/railPin");
    expect(farNeedsText({ label: "ethans-mac-mini", titles: ["ethans-mac-mini::android-release"] })).toBe(
      "1 needs you on ethans-mac-mini"
    );
    expect(farNeedsText({ label: "mac", titles: ["a", "b"] })).toBe("2 need you on mac");
    const name = (t: string) => farName(t, { "mac::b": "Beta" });
    expect(farNeedsTip({ label: "mac", titles: ["mac::a", "mac::b"] }, name)).toBe(
      "a, Beta on mac — out of sight in the list. Click to show."
    );
  });

  it("is drawn under the list only for rows the observer saw out of sight", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb).toContain("useOutOfSight(farSections.flatMap((f) => f.titles))");
    expect(sb).toContain('className="far-needs"');
    expect(sb.indexOf("</ul>")).toBeLessThan(sb.indexOf('className="far-needs"'));
  });
});
