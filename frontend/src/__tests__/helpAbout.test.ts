/** Help (T-143) and About this page (T-181): the card's words come from the
 * words table, one card per view; nothing opens by itself; the keys are F1
 * for Help, Ctrl+/ for the sheet, and "?" never from a focused terminal;
 * the sheet has three columns; Report a problem says where it went. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), ApiError: Error }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage ??= {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
};

const about = await import("../components/help/AboutPage");
const words = await import("../words");
const { barItem, FOLD } = await import("../components/bars/registry");
const { useHelpUi, docsUrl } = await import("../components/help/helpUi");
const { cardRows, sheetColumns, SHEET_COLUMNS } = await import("../components/palette/ShortcutsSheet");
const { doneLines } = await import("../components/help/ReportProblem");
const { KEYMAP } = await import("../lib/keymap");

describe("About this page: one card on each of the seven views", () => {
  it("knows the page from the view (Your list is a page of Needs you)", () => {
    expect(about.pageOf("terminals", "stack")).toBe("terminals");
    expect(about.pageOf("incoming", "stack")).toBe("incoming");
    expect(about.pageOf("routes", "stack")).toBe("routes");
    // Routes › Canvas (the sky) has its own card (judge 7 newcomer 7).
    expect(about.pageOf("routes", "stack", true)).toBe("canvas");
    expect(about.pageOf("needs-you", "stack")).toBe("needs-you");
    expect(about.pageOf("needs-you", "yours")).toBe("your-list");
    expect(about.pageOf("projects", "stack")).toBe("projects");
    expect(about.pageOf("reports", "stack")).toBe("reports");
    expect(about.pageOf("settings", "stack")).toBeNull();
  });

  it("is in the lower bar's right end, on every view, optional, and drops its words to the icon first", () => {
    const spec = barItem(about.ABOUT_ITEM_ID)!;
    expect([spec.bar, spec.zone, spec.optional, spec.view]).toEqual(["lower", "right", true, undefined]);
    expect(spec.foldAs).toEqual({ step: FOLD.aboutWords, to: "icon" });
    expect(FOLD.aboutWords).toBe(1);
  });

  it("draws its button with data-tour on all seven views, and only the icon when folded", () => {
    const Item = spec().render;
    for (const view of ["terminals", "incoming", "routes", "needs-you", "projects", "reports"] as const) {
      const html = renderToStaticMarkup(createElement(Item, { ctx: { view, session: null }, folded: null, bar: "lower" }));
      expect(html, view).toContain('data-tour="about-this-page"');
      expect(html, view).toContain(">About this page<");
      expect(html, view).toContain('aria-expanded="false"');
    }
    const narrow = renderToStaticMarkup(createElement(Item, { ctx: { view: "routes", session: null }, folded: "icon", bar: "lower" }));
    expect(narrow).toContain('aria-label="About this page"');
    expect(narrow).toContain("mf-bar-icononly");
    expect(narrow).not.toContain(">About this page<");
    expect(narrow).toContain('data-icon="help"');
  });

  it("at 1024 px and narrower the button is its icon alone, with its name kept", () => {
    const css = code("components/help/help.css");
    const rule = css.slice(css.indexOf("@media (max-width: 1024px)"));
    expect(rule.startsWith("@media (max-width: 1024px)")).toBe(true);
    expect(rule).toMatch(/#about-page-btn \.mf-bar-label \{\s*display: none;/);
    const Item = spec().render;
    const wide = renderToStaticMarkup(createElement(Item, { ctx: { view: "terminals", session: null }, folded: null, bar: "lower" }));
    expect(wide).toContain('aria-label="About this page"');
  });

  it("every card says the words table's three lines; Terminals adds the legend", () => {
    expect([...words.PAGE_IDS].sort()).toEqual(["canvas", "incoming", "needs-you", "projects", "reports", "routes", "terminals", "your-list"]);
    for (const id of words.PAGE_IDS) {
      const w = words.pageWords(id);
      const html = renderToStaticMarkup(createElement(about.AboutBody, { page: id }));
      for (const line of [w.for, w.rule, w.numbers]) expect(html, id).toContain(escape(line));
      expect(w.docs, id).toMatch(/\.md$/);
      expect(html.includes("about-legend"), id).toBe(id === "terminals");
    }
    const legend = renderToStaticMarkup(createElement(about.TerminalsLegend));
    for (const s of words.STATE_IDS) expect(legend).toContain(">" + escape(words.STATES[s].word) + "<");
    for (const t of words.pageWords("terminals").legend!.tones) expect(legend).toContain("pl-dot pl-t-" + t.tone);
    expect(legend).toContain("5-hour limit");
    expect(docsUrl("flights.md")).toBe("https://github.com/MindFlock/MindFlock/blob/main/docs/flights.md");
  });

  it("opens only when asked: never on its own, and never from an address found on a reload", () => {
    expect(useHelpUi.getState().about).toBeNull();
    expect(about.followedALink({ type: "reload" })).toBe(false);
    expect(about.followedALink({ type: "back_forward" })).toBe(false);
    expect(about.followedALink(undefined)).toBe(false);
    expect(about.followedALink({ type: "navigate" })).toBe(true);
    expect(about.aboutFromAddress("#routes/about", false)).toEqual({ open: null, replace: "#routes", back: "#routes" });
    expect(about.aboutFromAddress("#canvas/about", true)).toEqual({ open: "canvas", replace: null, back: "#routes/canvas" });
    expect(about.aboutFromAddress("#your-list/about", true)).toEqual({ open: "your-list", replace: null, back: "#needs-you" });
    expect(about.aboutFromAddress("#routes/saved", true).open).toBeNull();
    expect(about.aboutFromAddress("#settings/about", true).open).toBeNull();
    expect(about.aboutHash("needs-you")).toBe("#needs-you/about");
    // Nothing opens it but the button, a followed link and the Help row: three calls.
    const callers = ["components/help/AboutPage.tsx", "components/help/HelpMenu.tsx"].map((f) => code(f));
    expect(callers.join("\n").match(/openAbout\(/g)?.length).toBe(3);
  });
});

describe("the keys (SPEC §5.7, OD-61)", () => {
  const entry = (pred: (b: (typeof KEYMAP)[number]) => boolean) => KEYMAP.find(pred)!;

  it("F1 is Help; Ctrl+/ (⌘/) is the sheet from anywhere", () => {
    const help = entry((b) => b.id === "help");
    expect([help.key, help.mod, help.when]).toEqual(["F1", undefined, undefined]);
    const sheet = entry((b) => b.id === "sheet");
    expect([sheet.key, sheet.mod, sheet.when]).toEqual(["/", true, undefined]);
  });

  it('"?" opens the sheet only when no terminal or text field has the keyboard', () => {
    const q = entry((b) => b.key === "?" && b.aliasOf === "sheet");
    const fake = (el: unknown) => ((globalThis as Record<string, unknown>).document = { activeElement: el, getElementById: () => null });
    const xterm = { tagName: "TEXTAREA", closest: (s: string) => (s.includes(".xterm") ? {} : null) };
    const canvas = { tagName: "DIV", closest: (s: string) => (s.includes(".xterm") ? {} : null) };
    const field = { tagName: "INPUT", closest: () => null };
    const body = { tagName: "BODY", closest: () => null };
    try {
      fake(xterm);
      expect(q.when!()).toBe(false);
      fake(canvas);
      expect(q.when!()).toBe(false);
      fake(field);
      expect(q.when!()).toBe(false);
      fake(body);
      expect(q.when!()).toBe(true);
    } finally {
      delete (globalThis as Record<string, unknown>).document;
    }
  });
});

describe("the shortcut sheet's three columns", () => {
  it("Anywhere · A card in Needs you · A session, the card keys from the card view's own words", () => {
    const cols = sheetColumns(
      [
        ["Navigation", [["Ctrl+/ / ?", "This shortcut sheet", null]]],
        ["View", [["Ctrl+Shift+L", "Light theme / dark theme", null]]],
        ["Focused session", [["Ctrl+K R", "Rename", null]]],
        ["Dialogs", [["Esc", "Close", null]]],
      ],
      "Keys: Y yes · N no, with your why · 1–9 pick an answer. A Yes that sends work out is never plain Y."
    );
    expect(cols.map((c) => c.title)).toEqual([...SHEET_COLUMNS]);
    expect(cols[0].rows.map((r) => r[0])).toEqual(["Ctrl+/ / ?", "Ctrl+Shift+L", "Esc"]);
    expect(cols[1].rows).toEqual([
      ["Y", "Yes", null],
      ["N", "No, with your why", null],
      ["1–9", "Pick an answer", null],
    ]);
    expect(cols[1].note).toBe("A Yes that sends work out is never plain Y.");
    expect(cols[2].rows.map((r) => r[1])).toEqual(["Rename"]);
    // The live card keys parse into one row per key.
    expect(cardRows().rows.length).toBeGreaterThan(8);
  });
});

describe("Report a problem says where it went", () => {
  it("GitHub: nothing filed until Create; a file: its path", () => {
    expect(doneLines({ via: "github", shot: "" })).toEqual([
      "GitHub opened in your browser with the report filled in. Nothing is filed until you press Create there.",
    ]);
    expect(doneLines({ via: "file", path: "~/Downloads/mindflock-report-1.md", shot: "~/Downloads/s.png" })).toEqual([
      "Saved the report to ~/Downloads/mindflock-report-1.md.",
      "The screenshot is beside it: ~/Downloads/s.png",
    ]);
  });

  it("MindFlock sends nothing itself: the link opens in the browser, the file is written by this computer's server", () => {
    const src = code("components/help/ReportProblem.tsx");
    expect(src).toContain("openInBrowser(preview.url)");
    expect(src).not.toMatch(/fetch\(\s*["']https?:/);
    expect(src).not.toContain("/api/feedback/send");
    // The text shown is the text sent: Open waits for a fresh preview.
    expect(src).toContain("if (!preview || stale) return;");
  });
});

function spec() {
  return barItem(about.ABOUT_ITEM_ID)!;
}

function escape(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
}

describe("the Canvas explains itself, and Routes names its number (judge 7 newcomer 7)", () => {
  it("the Canvas's card says what the Canvas is, in its own words, not Routes'", async () => {
    const words = await import("../words");
    const c = words.pageWords("canvas");
    expect(c.name).toBe("Canvas");
    expect(c.for).toMatch(/^The Canvas draws every session's route on one board/);
    expect(c.for).not.toBe(words.pageWords("routes").for);
    expect(c.rule).toContain("for that session only");
  });
  it("Routes' count sentence names which number it means", async () => {
    const words = await import("../words");
    const n = words.pageWords("routes").numbers;
    expect(n).toContain("The number on the Routes tab is the sessions on a route now.");
    expect(n).toContain("Saved counts your saved routes");
    expect(n).not.toContain("The count on the tab");
  });
  it("the card and the Help menu ask for the Canvas when the sky is the view", () => {
    expect(code("components/help/AboutPage.tsx")).toContain('const canvas = useUi((s) => s.view === "sky");');
    expect(code("components/help/HelpMenu.tsx")).toContain('needsYouPage, view === "sky");');
  });
});
