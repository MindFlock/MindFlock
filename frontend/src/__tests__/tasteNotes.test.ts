/** Judge 5 daily 11, three taste notes: the voice list says each voice once
 * and has a filter; Recently closed rows lead with the session's name, the
 * branch under it; choosing a default agent that isn't signed in says so on
 * the spot. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), instApi: vi.fn(), ApiError: class extends Error {} }));

const { systemVoiceOptions, FIND_A_VOICE } = await import("../components/settings/screens/Voice");
const { entryLabel } = await import("../components/dialogs/recentRows");
const { defaultSignInLine } = await import("../components/settings/screens/defaultAgent");

describe("the voice list", () => {
  it("says each voice once (macOS lists Aman twice)", () => {
    const opts = systemVoiceOptions(["Aman (English (India))", "Aman (English (India))", "Eddy (English (UK))"], "");
    expect(opts.map((o) => o.label)).toEqual(["The system's default", "Aman (English (India))", "Eddy (English (UK))"]);
  });

  it("has a find row named for voices, on both voice pickers", () => {
    expect(FIND_A_VOICE).toBe("Find a voice…");
    const voice = code("components/settings/screens/Voice.tsx");
    expect(voice.match(/searchPlaceholder=\{FIND_A_VOICE\}/g)?.length).toBe(2);
    expect(code("components/settings/useSettings.tsx")).toContain("searchPlaceholder={props.searchPlaceholder}");
  });
});

describe("Recently closed rows", () => {
  it("lead with the session's name; the branch is under it", () => {
    const row = { id: "1", source: "closed", title: "export-throttle", branch: "crustacean/export-throttle-for-big-csv-files" } as Parameters<typeof entryLabel>[0];
    expect(entryLabel(row)).toBe("export-throttle");
    const dlg = code("components/dialogs/RecentDialog.tsx");
    expect(dlg).toContain("{e.branch && e.branch !== label(e) && (");
  });
});

describe("a default agent that isn't signed in", () => {
  it("says so under the tiles, at once", () => {
    expect(defaultSignInLine({ label: "Codex", state: "sign-in" })).toBe(
      "Codex is the default now, but it isn't signed in: new sessions with it stop at its sign-in. Sign in below."
    );
    for (const state of ["signed-in", "api-key", "installed"] as const) expect(defaultSignInLine({ label: "Codex", state })).toBe("");
    expect(defaultSignInLine(undefined)).toBe("");
    const screen = code("components/settings/screens/CodingCli.tsx");
    expect(screen).toContain("const signInLine = defaultSignInLine(tiles.find((t) => t.name === current));");
    expect(screen).toContain('role="status" id="default-agent-signin"');
  });
});
