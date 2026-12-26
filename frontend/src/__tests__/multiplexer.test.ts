import { describe, expect, it } from "vitest";
import { MULTIPLEXER_OPTIONS, multiplexerLine } from "../components/settings/screens/General";
import { searchSettings } from "../components/palette/settingsSearch";

describe("Run sessions in", () => {
  it("offers automatic, tmux and herdr", () => {
    expect(MULTIPLEXER_OPTIONS.map((o) => o.value)).toEqual(["", "tmux", "herdr"]);
  });

  it("says a different choice waits for a restart and moves nothing", () => {
    const line = multiplexerLine("herdr", "tmux");
    expect(line).toContain("herdr is used after MindFlock restarts");
    expect(line).toContain("not moved");
    expect(multiplexerLine("herdr", "herdr")).toContain("Now: herdr.");
    expect(multiplexerLine("", "tmux")).toContain("Now: tmux.");
  });

  it("is found by name in the settings search", () => {
    expect(searchSettings("herdr")[0]?.anchor).toBe("#general-multiplexer");
  });
});
