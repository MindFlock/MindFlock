/// <reference types="vite/client" />
/** The icon set (SPEC §4.5, ticket T-003): the sprite, `<Icon>` and ICONS.md
 * agree on one list of names; every name renders through react-dom/server;
 * the icon-only rule holds; the set stays one style and under 40 KB. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import provenance from "./ICONS.md?raw";
import { findUnlabelledIconOnly } from "./a11y";
import { Icon } from "./Icon";
import { ICON_FAMILIES, ICON_NAMES, STATE_TONE, STATE_WORD, stopIconName, type IconName } from "./names";
import { GLYPHS, SPRITE_SOURCE } from "./sprite";

const render = (name: IconName, extra: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(Icon, { name, ...extra }));

/** ICONS.md's table rows: `| \`name\` | family | what | source | licence | date | author |`. */
const rows = provenance
  .split("\n")
  .filter((l) => /^\| `[^`]+` \|/.test(l))
  .map((l) => l.split("|").slice(1, -1).map((c) => c.trim()));

describe("one list of names", () => {
  it("the sprite's symbols are exactly ICON_NAMES, each once", () => {
    const ids = Array.from(SPRITE_SOURCE.matchAll(/<symbol id="([^"]+)"/g), (m) => m[1]);
    expect(new Set(ids).size).toBe(ids.length);
    expect([...ids].sort()).toEqual([...ICON_NAMES].sort());
    expect(GLYPHS.size).toBe(ids.length);
  });

  it("holds the SPEC families, about 80 glyphs and one stop glyph per route stop kind", () => {
    expect(ICON_FAMILIES.States).toHaveLength(9);
    const nonStop = ICON_NAMES.filter((n) => !n.startsWith("stop-"));
    expect(nonStop.length).toBeGreaterThanOrEqual(70);
    expect(ICON_FAMILIES["Route stops"].length).toBeGreaterThanOrEqual(30);
  });

  it("ICONS.md has one row per glyph, each original, drawn for MindFlock, Apache-2.0, dated, with an author", () => {
    const names = rows.map((r) => r[0].replace(/`/g, ""));
    expect(new Set(names).size).toBe(names.length);
    expect([...names].sort()).toEqual([...ICON_NAMES].sort());
    for (const r of rows) {
      expect(r).toHaveLength(7);
      expect(r[3]).toBe("original, drawn for MindFlock");
      expect(r[4]).toBe("Apache-2.0");
      expect(r[5]).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(r[6]).not.toBe("");
    }
  });
});

describe("<Icon>", () => {
  it.each(ICON_NAMES.map((n) => [n]))("%s renders its shapes on the 24-unit grid at 1.6", (name) => {
    const html = render(name);
    expect(html).toMatch(/^<svg /);
    expect(html).toContain('viewBox="0 0 24 24"');
    expect(html).toContain('stroke="currentColor"');
    expect(html).toContain('stroke-width="1.6"');
    expect(html).toContain('data-icon="' + name + '"');
    expect(html).toMatch(/<(path|circle|rect) /);
  });

  it("is hidden from screen readers without a label, and an image with one", () => {
    const plain = render("gear");
    expect(plain).toContain('aria-hidden="true"');
    expect(plain).not.toContain("role=");
    const named = render("st-failed", { label: "Failed" });
    expect(named).toContain('role="img"');
    expect(named).toContain('aria-label="Failed"');
    expect(named).not.toContain("aria-hidden");
  });

  it("draws at 12, 14, 16, 18 and 24 px, 16 by default", () => {
    expect(render("x")).toContain('width="16" height="16"');
    for (const size of [12, 14, 16, 18, 24]) expect(render("x", { size })).toContain(`width="${size}" height="${size}"`);
  });

  it("gives each state glyph its colour: review amber, agent closed red, no blue", () => {
    expect(STATE_TONE["st-review"]).toBe("attn");
    expect(STATE_TONE["st-offline"]).toBe("danger");
    expect(STATE_TONE["st-landed"]).toBe("done");
    expect(STATE_TONE["st-working"]).toBe("text");
    expect(render("st-review")).toContain("mf-icon-attn");
    expect(render("st-waiting")).toContain("mf-icon-muted");
    expect(render("gear")).toBe(render("gear").replace(/mf-icon-(attn|danger|done|muted|text)/, ""));
    expect(Object.keys(STATE_WORD).sort()).toEqual([...ICON_FAMILIES.States].sort());
  });

  it("turns only the working ring", () => {
    const turning = ICON_NAMES.filter((n) => render(n).includes("i-turn"));
    expect(turning).toEqual(["st-working"]);
  });
});

describe("one style", () => {
  it("stays under 40 KB", () => {
    expect(new TextEncoder().encode(SPRITE_SOURCE).length).toBeLessThanOrEqual(40 * 1024);
  });

  it("fills only small dots, the paused bars and the bird", () => {
    const fillAllowed = new Set(["bird", "st-paused"]);
    for (const [name, body] of GLYPHS) {
      if (fillAllowed.has(name)) continue;
      for (const el of body.match(/<[^>]*fill="currentColor"[^>]*>/g) ?? []) {
        const r = /^<circle [^>]*r="([\d.]+)"/.exec(el);
        expect(r, `${name}: ${el}`).not.toBeNull();
        expect(Number(r![1]), `${name}: ${el}`).toBeLessThanOrEqual(3.2);
      }
    }
  });

  it("sets no stroke width, colour or size of its own inside a glyph", () => {
    for (const [name, body] of GLYPHS) {
      expect(body, name).not.toMatch(/stroke-width|#[0-9a-f]{3,6}\b|rgb\(|style=/i);
    }
  });

  it("no two state glyphs are the same shape", () => {
    const shapes = ICON_FAMILIES.States.map((n) => GLYPHS.get(n)!.replace(/ class="[^"]*"/g, ""));
    expect(new Set(shapes).size).toBe(shapes.length);
  });

  it("draws landed and the wait-for-you stop without the bird", () => {
    const birdBody = GLYPHS.get("bird")!;
    for (const name of ICON_NAMES) {
      if (name === "bird") continue;
      expect(GLYPHS.get(name), name).not.toBe(birdBody);
      expect(GLYPHS.get(name)!.includes('fill="currentColor" stroke="none" d='), name).toBe(false);
    }
    expect(stopIconName("you")).toBe("stop-you");
    expect(stopIconName("perch")).toBe("stop-you");
    expect(stopIconName("test")).toBe("stop-test");
    expect(stopIconName("something-new")).toBe("stop-other");
  });
});

describe("the icon-only rule", () => {
  const button = (attrs: Record<string, unknown>, label?: string) =>
    renderToStaticMarkup(createElement("button", attrs, createElement(Icon, { name: "more", label })));

  it("passes an icon-only button with an aria-label and a tooltip", () => {
    expect(findUnlabelledIconOnly(button({ "aria-label": "More", title: "More" }))).toEqual([]);
    expect(findUnlabelledIconOnly(button({ title: "More" }, "More"))).toEqual([]);
  });

  it("catches an icon-only button with no label or no tooltip", () => {
    expect(findUnlabelledIconOnly(button({}))).toHaveLength(1);
    expect(findUnlabelledIconOnly(button({ title: "More" }))).toHaveLength(1);
    expect(findUnlabelledIconOnly(button({ "aria-label": "More" }))).toHaveLength(1);
  });

  it("leaves a button with words beside its icon alone", () => {
    const html = renderToStaticMarkup(
      createElement("button", null, createElement(Icon, { name: "plus" }), "New")
    );
    expect(findUnlabelledIconOnly(html)).toEqual([]);
  });
});
