import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

/** Stability sweep (2026-11-12): a new session's guessed title must ride the
 * callbacks, never be read off a stale render — a refused create (or a server
 * title that differs from the guess) left the guess pinned in the saved
 * layout, where the next session of that name then sat. Since wave 1.20 the
 * Canvas's New is the New dialog, and its create path hands the guess to the
 * Canvas's landing host (dialogs/newSession/landing). */

describe("a session started from New on the Canvas tidies its guessed title away", () => {
  it("the guess rides the landing callbacks", () => {
    const submit = code("lib/newSessionSubmit.ts");
    expect(submit).toContain("landingPending(landing, guess);");
    expect(submit).toContain("landingCreated(landing, inst.title, guess);");
    expect(submit).toContain("landingFailed(landing, guess);");
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toMatch(/failed: \(at, guess\) => \{\s*landedAt\.current\.delete\(at\);\s*setLayout\(\(l\) => tidySkyLayout\(l, guess\)\);/);
    expect(sky).toContain("if (guess && guess !== title) setLayout((l) => tidySkyLayout(l, guess));");
  });
});
