import { describe, expect, it } from "vitest";
import { ANSI_DARK, ANSI_STATE_TOKENS, withStateColours } from "../lib/termPalette";

// T-120: the terminal's green, yellow and red are the app's state words
// (SPEC §4.3), so a CLI's pass, warning and failure match the status icons.
describe("the terminal's state colours", () => {
  it("are read from the state words", () => {
    expect(ANSI_STATE_TOKENS).toEqual({ green: "--done-text", yellow: "--attn-text", red: "--danger-text" });
    const read = (t: string) => ({ "--done-text": "#112233", "--attn-text": "#445566", "--danger-text": "#778899" })[t] ?? "";
    const p = withStateColours(ANSI_DARK, read);
    expect([p.green, p.yellow, p.red]).toEqual(["#112233", "#445566", "#778899"]);
    // Only those three: the rest of the palette is its own.
    expect(p.blue).toBe(ANSI_DARK.blue);
    expect(p.brightGreen).toBe(ANSI_DARK.brightGreen);
  });

  it("keep the fixed palette when a token can't be read", () => {
    const p = withStateColours(ANSI_DARK, (t) => (t === "--done-text" ? "color-mix(in srgb, red 50%, blue)" : ""));
    expect([p.green, p.yellow, p.red]).toEqual([ANSI_DARK.green, ANSI_DARK.yellow, ANSI_DARK.red]);
    expect(ANSI_DARK.green).toBe("#56d364"); // the input is not changed
  });
});
