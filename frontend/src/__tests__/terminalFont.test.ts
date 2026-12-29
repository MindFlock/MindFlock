/** The one Terminal font size (lib/terminalFont, `ui.terminal_font_size`):
 * its range, the live change every open terminal follows, and the font itself. */
import { describe, expect, it } from "vitest";
import {
  clampTermFontSize,
  onTermFontChange,
  restyleTerm,
  setTermFontSize,
  TERM_FONT_FAMILY,
  TERM_FONT_SIZE_DEFAULT,
  TERM_FONT_SIZE_MAX,
  TERM_FONT_SIZE_MIN,
  termFontSize,
} from "../lib/terminalFont";

async function source(rel: string): Promise<string> {
  const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
  return fs.readFileSync(new URL(rel, import.meta.url).pathname, "utf8");
}

describe("clampTermFontSize", () => {
  it("is 13 when unset, blank or not a number", () => {
    expect(TERM_FONT_SIZE_DEFAULT).toBe(13);
    for (const v of [undefined, null, "", "abc", NaN, Infinity]) expect(clampTermFontSize(v)).toBe(13);
  });

  it("keeps a whole px inside the range", () => {
    expect(clampTermFontSize(15)).toBe(15);
    expect(clampTermFontSize("15")).toBe(15);
    expect(clampTermFontSize(14.6)).toBe(15);
    expect(clampTermFontSize(2)).toBe(TERM_FONT_SIZE_MIN);
    expect(clampTermFontSize(200)).toBe(TERM_FONT_SIZE_MAX);
  });
});

describe("setTermFontSize", () => {
  it("tells every listener once per real change, and stops after unsubscribe", () => {
    let seen = 0;
    const off = onTermFontChange(() => (seen += 1));
    setTermFontSize(15);
    expect(termFontSize()).toBe(15);
    setTermFontSize("15"); // same size: nothing to do
    expect(seen).toBe(1);
    off();
    setTermFontSize(16);
    expect(seen).toBe(1);
    setTermFontSize(null); // the server's "unset" is the default
    expect(termFontSize()).toBe(13);
  });

  it("one listener throwing does not stop the others", () => {
    let reached = false;
    const a = onTermFontChange(() => {
      throw new Error("boom");
    });
    const b = onTermFontChange(() => {
      reached = true;
    });
    setTermFontSize(17);
    a();
    b();
    setTermFontSize(13);
    expect(reached).toBe(true);
  });
});

describe("restyleTerm", () => {
  it("brings a terminal to the current size", () => {
    setTermFontSize(15);
    const term = { options: { fontSize: 13, fontFamily: TERM_FONT_FAMILY } };
    restyleTerm(term);
    expect(term.options.fontSize).toBe(15);
    expect(term.options.fontFamily).toBe(TERM_FONT_FAMILY);
    setTermFontSize(13);
  });

  it("is the computer's own monospace font, never the bundled one", () => {
    expect(TERM_FONT_FAMILY).toBe('ui-monospace, "Cascadia Code", Menlo, Consolas, monospace');
  });
});

describe("the terminals use it", () => {
  it("no xterm hard-codes a size or family any more, and both follow a change", async () => {
    for (const rel of ["../lib/terminals.ts", "../lib/wsTerm.ts"]) {
      const src = await source(rel);
      expect(src).toContain("fontSize: termFontSize()");
      expect(src).toContain("fontFamily: TERM_FONT_FAMILY");
      expect(src).not.toMatch(/fontSize:\s*\d/);
      expect(src).toContain("onTermFontChange(");
      expect(src).toContain("restyleTerm(");
    }
  });

  it("the synced setting reaches every page", async () => {
    const src = await source("../lib/prefsSync.ts");
    expect(src).toContain("setTermFontSize(ui.terminal_font_size)");
  });
});

describe("the bundled faces", () => {
  it("base.css declares both faces with swap and puts them first in --sans and --mono", async () => {
    const css = await source("../styles/base.css");
    const faces = css.match(/@font-face\s*{[^}]*}/g) || [];
    expect(faces.length).toBeGreaterThanOrEqual(2);
    for (const f of faces) expect(f).toContain("font-display: swap");
    expect(css).toMatch(/--sans:\s*"Inter",[^;]*sans-serif;/);
    expect(css).toMatch(/--mono:\s*"JetBrains Mono",[^;]*monospace;/);
    expect(css).toMatch(/body\s*{[^}]*font-family:\s*var\(--sans\)/);
  });

  it("every file a face names is in public/fonts, with both licences, under 250 KB together", async () => {
    const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as {
      statSync(p: string): { size: number };
      readdirSync(p: string): string[];
    };
    const css = await source("../styles/base.css");
    const dir = new URL("../../public/fonts/", import.meta.url).pathname;
    const files = fs.readdirSync(dir);
    const named = [...css.matchAll(/url\("\/fonts\/([^"]+)"\)/g)].map((m) => m[1]);
    expect(named.length).toBeGreaterThan(0);
    for (const n of named) expect(files).toContain(n);
    expect(files).toContain("Inter-LICENSE.txt");
    expect(files).toContain("JetBrainsMono-OFL.txt");
    const total = files.filter((f) => f.endsWith(".woff2")).reduce((sum, f) => sum + fs.statSync(dir + f).size, 0);
    expect(total).toBeLessThanOrEqual(250 * 1024);
  });
});
