/** A ship whose PR step failed keeps its reason (judge 3, D10).
 *
 * The judge shipped release-notes with Shift+Y; the push went out, the PR
 * step failed, and the reason showed only in a 6-second toast. The card then
 * read "Pushed: … · Open a PR…" and the bell "release-notes · pushed". Now
 * the card says "Pushed, but couldn't open the PR: <why>" with Try again,
 * the bell says the same, and the phone's words (the server's) stay the
 * server's: Try again here opens the form, a door, so it keeps its own
 * line. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { decisionCards, prFailed } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { serverKeysFor } = await import("../lib/outwardKeys");
const { notifFromEvent } = await import("../components/NotificationsBell");

const NOW = 1_797_000_000;
const pushed = (autopilot: Record<string, unknown> | null) =>
  ({
    title: "release-notes",
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "pushed",
    activity: "idle",
    activity_since: NOW,
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    branch: "feat/release-notes",
    autopilot,
  }) as unknown as Instance;
const halted = { depth: "pr", state: "halted", step: "push", reason: "gh not available in the preview sandbox." };

describe("the card", () => {
  it("says it pushed but couldn't open the PR, why, and Try again", () => {
    const [card] = decisionCards({ instances: [pushed(halted)] });
    expect(card.kind).toBe("ready_for_pr");
    const f = cardFace(card);
    expect(f.headline).toBe("Pushed, but couldn't open the PR: gh not available in the preview sandbox");
    expect(f.tone).toBe("failed");
    expect(f.yes).toMatchObject({ label: "Try again…", effect: "Opens the PR form again. You pick the base and confirm" });
  });
  it("is the plain card when nothing failed, or the run only went to push", () => {
    expect(prFailed(pushed({ depth: "pr", state: "done", step: "pr", reason: "" }))).toBe("");
    expect(prFailed(pushed({ depth: "push", state: "halted", step: "push", reason: "stopped" }))).toBe("");
    const f = cardFace(decisionCards({ instances: [pushed(null)] })[0]);
    expect(f.headline).toBe("Its work is pushed. Open a pull request?");
    expect(f.yes?.label).toBe("Open a PR…");
  });
  it("takes the server's headline, but a door keeps its own line (it opens the form; the phone's posts)", () => {
    const [card] = decisionCards({ instances: [pushed(halted)] });
    const served = {
      id: "c1",
      kind: "ready_for_pr",
      band: "to_check",
      ref: "session:release-notes",
      headline: "Pushed, but couldn't open the PR: gh not available in the preview sandbox",
      yes: { label: "Try again", effect: "Opens the PR into main again", op: "yes", outward: true },
      no: { label: "Not yet…", effect: "The agent gets your why", op: "no", note_required: true },
    } as unknown as ServerCard;
    const f = cardFace(card, "friendly", serverKeysFor(card, [served]));
    expect(f.headline).toBe(served.headline);
    expect(f.yes?.effect).toBe("Opens the PR form again. You pick the base and confirm");
    expect(f.no?.effect).toBe("The agent gets your why");
  });
});

describe("the bell", () => {
  const env = (data: Record<string, unknown>) => ({ event: "session.autopilot_changed", session: "release-notes", ts: NOW, seq: 1, new: String(data.state || ""), data }) as never;
  it("says the same, and opens Needs you", () => {
    const n = notifFromEvent(env(halted));
    expect(n).toMatchObject({ text: "pushed, but couldn't open the PR: gh not available in the preview sandbox", cls: "n-warn", decisions: true });
  });
  it("says nothing for a run that is still going, finished, or stopped before its push", () => {
    expect(notifFromEvent(env({ ...halted, state: "running" }))).toBeNull();
    expect(notifFromEvent(env({ ...halted, state: "done" }))).toBeNull();
    expect(notifFromEvent(env({ ...halted, step: "commit" }))).toBeNull();
    expect(notifFromEvent(env({ ...halted, depth: "push" }))).toBeNull();
  });
});
