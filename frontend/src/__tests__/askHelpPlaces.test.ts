/** Ask how something works: a Show me chip stays inside the panel (newcomer
 * judge 4, blocker 1: a long place name ran past the panel's edge, because
 * .btn never wraps). */
import { describe, expect, it } from "vitest";

async function read(rel: string): Promise<string> {
  const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
  return fs.readFileSync(new URL(rel, import.meta.url).pathname, "utf8");
}

function rule(css: string, selector: string): string {
  const at = css.indexOf(selector + " {");
  expect(at, selector).toBeGreaterThan(-1);
  return css.slice(at, css.indexOf("}", at));
}

describe("Show me chips", () => {
  it("wrap inside the panel instead of running past it", async () => {
    const css = await read("../components/helpAsk/AskHelp.css");
    const r = rule(css, "#ask-help .ask-place");
    expect(r).toMatch(/max-width:\s*100%/);
    expect(r).toMatch(/white-space:\s*normal/);
    expect(r).toMatch(/overflow-wrap:\s*anywhere/);
    // the row of chips wraps too
    expect(rule(css, "#ask-help .ask-places")).toMatch(/flex-wrap:\s*wrap/);
  });
});
