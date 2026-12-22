/** A session held by the launch gate says the REAL reason.
 *
 * A tester clicked a sleeping session with 39% memory free: the row said
 * "Waiting for a free agent slot", the pane over its terminal said "Waiting
 * for memory", and Settings › Agents said sessions "have no limit". The
 * pane now reads the row's own reason, and the Settings line is true. */

import { describe, expect, it } from "vitest";
import { gateCover, SESSIONS_AT_ONCE_HINT } from "../lib/waitWhy";
import { notSentLine } from "../lib/terminals";
import { code } from "./sourceText";

describe("the pane's cover over a waiting terminal", () => {
  it("says the agent limit when that is what holds it", () => {
    expect(gateCover({ why: "cap" })).toEqual({
      head: "Waiting for a free agent slot",
      body: "It starts by itself when a running agent finishes or goes to sleep.",
    });
  });
  it("says memory only when memory holds it", () => {
    expect(gateCover({ why: "memory" }).head).toBe("Waiting for memory");
    expect(gateCover({ why: "queue", position: 3 }).head).toBe("Queued — 2 ahead");
  });
  it("guesses no reason before the list says one", () => {
    expect(gateCover(undefined).head).toBe("Waiting to start");
    expect(notSentLine("waiting", "memory")).toBe("Waiting to start — that wasn't sent");
  });
  it("is what the pane draws", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain('<p className="term-cover-head">{gateCover(wait).head}</p>');
    expect(pane).toContain("wait={inst.waiting_for_memory}");
    expect(pane).not.toContain('<p className="term-cover-head">Waiting for memory</p>');
  });
});

describe("Settings › Agents › Sessions running at once", () => {
  it("no longer says there is no limit", () => {
    expect(SESSIONS_AT_ONCE_HINT).not.toMatch(/have no limit/);
    expect(SESSIONS_AT_ONCE_HINT).toContain("the agent limit is reached");
    expect(SESSIONS_AT_ONCE_HINT).toContain("max_live_agents");
    expect(code("components/settings/screens/CodingCli.tsx")).toContain("{SESSIONS_AT_ONCE_HINT}");
  });
});
