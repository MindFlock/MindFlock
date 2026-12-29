/** The New Session folder browser says "Loading…" until its first listing
 * lands, instead of an empty list. Rendered with renderToString (node env, no
 * jsdom): effects never run there, so the render is exactly the moment before
 * /api/browse answers. */

import { createElement } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { code, css, cssRule } from "./sourceText";

const { FolderBrowser } = await import("../components/dialogs/newSession/FolderBrowser");

const render = () =>
  renderToString(
    createElement(FolderBrowser, {
      initialPath: "/home/me",
      selected: "",
      onSelect: () => {},
      onPick: () => {},
    })
  );

describe("FolderBrowser before the first listing", () => {
  it("shows Loading… inside the list", () => {
    const html = render();
    expect(html).toMatch(/<div id="rb-list"[^>]*><p class="rb-loading">Loading…<\/p>/);
    // No rows and no "use this folder" yet: there is nothing to use.
    expect(html).not.toContain("rb-use");
  });

  it("is styled as a muted line", () => {
    expect(css("components/dialogs/NewSessionDialog.css")).toMatch(/\.rb-loading\s*\{[^}]*color:\s*var\(--muted\)/);
  });
});

// Judge 6 newcomer, words read twice: "use this folder — home" in italics in
// a dashed box looked like a placeholder, not a button.
describe("Use this folder reads as a button", () => {
  it("sentence case with its folder, an icon, a solid outline, no italics", () => {
    const src = code("components/dialogs/newSession/FolderBrowser.tsx");
    expect(src).toContain('(target.is_git ? "Use this repo: " : "Use this folder: ") + leafName(target.path)');
    // It names the highlighted row when one is, and uses that one (judge 11,
    // finding 11: "Use this folder: home" while webapp was selected).
    expect(src).toContain("const chosen = (data.entries || []).find((e) => e.path === selected);");
    expect(src).toContain("onClick={() => onPick(target.path)}");
    expect(src).not.toContain('"use this folder — "');
    const rule = cssRule(css("components/dialogs/NewSessionDialog.css"), ".rb-use");
    expect(rule).toContain("border: 1px solid var(--border)");
    expect(rule).not.toContain("italic");
    expect(rule).not.toContain("dashed");
  });
});
