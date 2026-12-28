import { describe, expect, it } from "vitest";
import { MULTIPLEXER_LABEL, MULTIPLEXER_OPTIONS, multiplexerLine } from "../components/settings/screens/General";
import { searchSettings } from "../components/palette/settingsSearch";
import { SHOWN_IN_HERDR } from "../lib/sessionActions";

describe("Run sessions in", () => {
  it("offers automatic, tmux and herdr", () => {
    expect(MULTIPLEXER_LABEL).toBe("Run sessions in");
    expect(MULTIPLEXER_OPTIONS.map((o) => o.value)).toEqual(["", "tmux", "herdr"]);
  });

  it("says a different choice waits for a restart and moves nothing", () => {
    const line = multiplexerLine("herdr", "tmux");
    expect(line).toBe("Now tmux. herdr after MindFlock restarts; sessions running in tmux stay there");
    expect(multiplexerLine("herdr", "herdr")).toBe("Now herdr. A change applies after MindFlock restarts");
    expect(multiplexerLine("", "tmux")).toContain("Now tmux.");
  });

  it("is found by name in the settings search, in Health", () => {
    const hit = searchSettings("herdr")[0];
    expect(hit?.anchor).toBe("#general-multiplexer");
    expect(hit?.key).toBe("thiscomputer");
  });

  it("speaks plainly: no em dash on screen", () => {
    for (const words of [SHOWN_IN_HERDR, multiplexerLine("herdr", "tmux"), ...MULTIPLEXER_OPTIONS.map((o) => o.label)])
      expect(words).not.toContain("\u2014");
  });
});
