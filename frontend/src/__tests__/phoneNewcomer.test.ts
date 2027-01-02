/** The newcomer walk on the phone (P1–P6, leftovers-simple at 390). */

import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import { PHONE_LINE_LINK, PHONE_LINE_WORDS, showsPhoneLine } from "../components/banners/PhonePageLine";
import { TOUCH_HINT } from "../components/dialogs/newSession/FolderBrowser";
import { withoutKeys } from "../lib/touch";
import { RAIL_EMPTY_TEXT, railEmptyClosedWords } from "../components/sidebar/railPin";
import THREAD from "../../../backend/web/static/mobile-thread.js?raw";
import BROWSER from "../components/dialogs/newSession/FolderBrowser.tsx?raw";
import BASE from "../styles/base.css?raw";
import APP from "../App.tsx?raw";

describe("P1: the phone can start in any folder", () => {
  it("the project sheet offers Choose a folder… for a start on this computer, and it opens a folder picker", () => {
    expect(THREAD).toContain('var CHOOSE_FOLDER = "Choose a folder\\u2026";');
    expect(THREAD).toContain("if (!it.computer || it.computer.this_computer)");
    expect(THREAD).toContain('call("GET", "/api/browse"');
    expect(THREAD).toContain('"Use this folder"');
    // A tap opens a folder; "Use this folder" picks the one open.
    expect(THREAD).toMatch(/sheetRow\(\{ label: e\.name \+ " \\u203a"[^)]*\}, function \(\) \{ go\(e\.path\); \}\)/);
  });
});

describe("P2: / on a phone says where the phone page is", () => {
  it("only on a narrow touch screen, until dismissed", () => {
    expect(showsPhoneLine(true, true, false)).toBe(true);
    expect(showsPhoneLine(true, false, false)).toBe(false);
    expect(showsPhoneLine(false, true, false)).toBe(false);
    expect(showsPhoneLine(true, true, true)).toBe(false);
    expect(PHONE_LINE_WORDS + " " + PHONE_LINE_LINK).toBe("This is the desktop page. Open the phone page");
    expect(APP).toContain("<PhonePageLine />");
  });
});

describe("P3: the folder picker opens with a tap on ›", () => {
  it("each row has an Open button, and the touch hint says so", () => {
    expect(BROWSER).toMatch(/icon="chev-r"\s+className="rb-open"\s+aria-label=\{"Open " \+ e\.name\}/);
    expect(TOUCH_HINT).toBe("Tap a folder to select it, › to open it");
    expect(BROWSER).toContain("{isTouch() ? TOUCH_HINT : ");
  });
});

describe("P4: the phone's first-open line leads to a start that works", () => {
  it("says Choose a folder to start, ending at the new choice", () => {
    expect(THREAD).toContain('var FIRST_WHERE = "Choose a folder to start: New session \\u2192 Pick a project \\u2192 Choose a folder\\u2026";');
  });
});

describe("P5: no keyboard shortcuts on a touch screen", () => {
  it("hides every key chip on a coarse pointer, except the keyboard's own screens", () => {
    expect(BASE).toMatch(/@media \(pointer: coarse\) \{\s*kbd \{\s*display: none !important;/);
    expect(BASE).toContain(".kb-combos kbd,\n  .shortcuts-card kbd {");
  });

  it("drops a written shortcut from a sentence on touch only", () => {
    expect(withoutKeys(RAIL_EMPTY_TEXT, true)).toBe("No sessions yet — New starts one.");
    expect(withoutKeys(railEmptyClosedWords(3).tail, true)).toBe("Or New starts one.");
    expect(withoutKeys(RAIL_EMPTY_TEXT, false)).toBe(RAIL_EMPTY_TEXT);
    expect(withoutKeys("Close (Ctrl+W) it", true)).toBe("Close it");
  });
});

describe("P6: one card on the page at a time", () => {
  it("the session screen's own card and keys are not there under Home", () => {
    expect(THREAD).toContain('"#app.hth-open #wk-session, #app.hth-open #smart-keys { visibility: hidden; }"');
  });
});

// Keep the imports used (createElement / renderToStaticMarkup) for a smoke
// render of the line's words where no window exists: it renders nothing.
describe("the line renders nothing without a touch screen", () => {
  it("is empty in a test (no matchMedia)", async () => {
    const { PhonePageLine } = await import("../components/banners/PhonePageLine");
    expect(renderToStaticMarkup(createElement(PhonePageLine))).toBe("");
  });
});
