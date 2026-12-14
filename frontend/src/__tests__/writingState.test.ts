/** "Writing…" (owner request 2026-12-04): a prompt typed into a session's
 * agent box and left unsent for 5 s while the person is in another session
 * reads "Writing…" instead of "Awaiting task", so a half-written prompt is not
 * forgotten. The server sets the row's `draft` only after 5 s of quiet
 * (backend core/draft.py); the row decides the rest here. Pinned:
 *
 *  - Writing… needs a draft AND another focused session;
 *  - working, a question, a limit and offline all win over it;
 *  - it beats the calm idle readings (uncommitted, Verified);
 *  - its chip: own tone, the tooltip, no ship-stage chip in its place;
 *  - the store's setFocused feeds the default focus. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(() => Promise.resolve({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { deriveSessionState, showsDraft, WRITING_LABEL } = await import("../lib/sessionState");
const { chipState } = await import("../lib/stage");
const { useUi } = await import("../state/store");

const NOW = 1_800_000_000_000;
const row = (over: Partial<Instance> = {}): Partial<Instance> => ({
  title: "a",
  status: "running",
  activity: "idle",
  draft: { at: NOW / 1000 - 8 },
  ...over,
} as Partial<Instance>);
const state = (inst: Partial<Instance>, focused: string | null = "b", activity = inst.activity || "idle") =>
  deriveSessionState(inst, { now: NOW, focused, activity });

describe("showsDraft", () => {
  it("is a draft on a session you are not in", () => {
    expect(showsDraft(row(), "b")).toBe(true);
    expect(showsDraft(row(), null)).toBe(true);
    expect(showsDraft(row(), "a")).toBe(false);
    expect(showsDraft(row({ draft: null }), "b")).toBe(false);
    expect(showsDraft(row({ draft: { at: 0 } }), "b")).toBe(false);
    expect(showsDraft(row({ draft: undefined }), "b")).toBe(false);
  });
});

describe("Writing… state", () => {
  it("reads Writing… for an idle session with a draft, elsewhere focused", () => {
    const ss = state(row());
    expect(ss).toMatchObject({ state: "idle", label: WRITING_LABEL, tone: "writing", inBell: false });
    expect(ss.hint).toBe("Unsent text in the prompt box");
  });

  it("keeps Idle in the session you are in, and with no draft", () => {
    expect(state(row(), "a").label).toBe("Awaiting task");
    expect(state(row({ draft: null })).label).toBe("Awaiting task");
  });

  it("loses to working, a question, a limit and offline", () => {
    expect(state(row({ activity: "working" })).label).toBe("Working");
    expect(state(row({ activity: "clarify" })).state).toBe("needs_you");
    expect(state(row({ activity: "limit" })).state).toBe("limit");
    expect(state(row({ activity: "offline" })).state).toBe("offline");
    expect(state(row({ status: "paused" } as Partial<Instance>)).label).toBe("Paused");
  });

  it("beats the calm idle readings", () => {
    const uncommitted = row({
      activity_since: NOW / 1000 - 3600,
      diff_stat: { uncommitted: { files: 3, additions: 10, deletions: 2 } },
    } as Partial<Instance>);
    expect(state({ ...uncommitted, draft: null }).uncommitted).toBeTruthy();
    expect(state(uncommitted).label).toBe(WRITING_LABEL);
  });

  it("paints its own chip, never the ship stage", () => {
    const inst = row({ stage: "committed" } as Partial<Instance>);
    const chip = chipState(inst, state(inst));
    expect(chip.label).toBe(WRITING_LABEL);
    expect(chip.cls).toContain("tone-writing");
    expect(chip.title).toBe("Unsent text in the prompt box");
  });

  it("reads the store's focus by default", () => {
    useUi.getState().setFocused("a");
    expect(deriveSessionState(row(), { now: NOW, activity: "idle" }).label).toBe("Awaiting task");
    useUi.getState().setFocused("b");
    expect(deriveSessionState(row(), { now: NOW, activity: "idle" }).label).toBe(WRITING_LABEL);
  });
});
