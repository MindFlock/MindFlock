/** A session on another computer (`<device>::<title>`) keeps its Say line on
 *  that computer: this server answers `GET /api/instances/<device>::<title>/voice`
 *  with 404. Focusing such a session, or asking whether it waits on a
 *  question, must not ask this server (the press-everything sweep, T-124,
 *  saw a console error each time the mac-mini session was focused). */

import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    instApi: vi.fn(async (title: string, suffix: string) => {
      calls.push(title + suffix);
      return { has_question: true, say: "Which one?" };
    }),
  };
});

import { hasLocalSayLine, questionPending } from "../lib/voiceDesktop";
import { src as source } from "./sourceText";

beforeEach(() => {
  calls.length = 0;
});

describe("another computer's session has no Say line here", () => {
  it("hasLocalSayLine is false for <device>::<title> and empty", () => {
    expect(hasLocalSayLine("billing-export")).toBe(true);
    expect(hasLocalSayLine("mac-mini::docs-search")).toBe(false);
    expect(hasLocalSayLine("")).toBe(false);
  });

  it("nor for a queued session: no agent yet, so no session on the server", () => {
    // GET /api/instances/nightly-deps/voice answered 404 while it waited
    // for a free agent slot (the sweep focused it from Find a session).
    expect(hasLocalSayLine("nightly-deps", { pending: true })).toBe(false);
    expect(hasLocalSayLine("nightly-deps", { pending: false })).toBe(true);
    expect(hasLocalSayLine("nightly-deps", null)).toBe(true);
  });

  it("questionPending does not ask this server about a remote session", async () => {
    expect(await questionPending("mac-mini::docs-search", "idle")).toBe(false);
    expect(calls).toEqual([]);
    expect(await questionPending("billing-export", "idle")).toBe(true);
    expect(calls).toEqual(["billing-export/voice"]);
  });

  it("the mic's refreshQuestion checks the same before its GET /voice", () => {
    const src = source("components/TopBarMic.tsx");
    const body = src.slice(src.indexOf("function refreshQuestion("), src.indexOf("function refreshQuestion(") + 400);
    // The row read once: no row (closed) or no Say line here, no GET (N8).
    expect(body).toContain("const row = instRow(title);");
    expect(body).toMatch(/if \(!row \|\| !hasLocalSayLine\(title, row\)\) return;/);
  });
});
