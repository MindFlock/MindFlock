/** Workspace sweep (2026-12-14): a "needs you" toast for a session whose tile
 * is in front of you only repeated its amber band and chip (and the rail's
 * chip). lib/toastOnScreen decides; EventToasts asks before each of the three
 * session toasts (a question, a permission/clarify, a crash). */
import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { toastRepeatsScreen, type ToastScreen } from "../lib/toastOnScreen";
import TOASTS_SRC from "../components/EventToasts.tsx?raw";

const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, status: "running", program: "claude", ...extra }) as unknown as Instance;
const list = ["a", "b", "c", "d", "e"].map((t) => inst(t));
const screen = (over: Partial<ToastScreen> = {}): ToastScreen => ({
  focused: true,
  view: "grid",
  instances: list,
  layout: { hidden: new Set(), viewMode: "4", mru: [], order: ["a", "b", "c", "d", "e"] },
  ...over,
});

describe("a needs-you toast is skipped only when its tile is in front of you", () => {
  it("skips a session whose pane is on screen in a focused Terminals view", () => {
    expect(toastRepeatsScreen("a", screen())).toBe(true);
  });

  it("keeps it for a session past the layout's panes (5th of 4)", () => {
    expect(toastRepeatsScreen("e", screen())).toBe(false);
  });

  it("keeps it for a hidden pane, a popped-out session, another view, a window in the background", () => {
    expect(toastRepeatsScreen("a", screen({ layout: { ...screen().layout, hidden: new Set(["a"]) } }))).toBe(false);
    expect(toastRepeatsScreen("a", screen({ layout: { ...screen().layout, poppedOut: new Set(["a"]) } }))).toBe(false);
    expect(toastRepeatsScreen("a", screen({ view: "sky" }))).toBe(false);
    expect(toastRepeatsScreen("a", screen({ focused: false }))).toBe(false);
  });

  it("EventToasts asks before the question, clarify and crash toasts — after the desktop notification", () => {
    const src = TOASTS_SRC;
    for (const kind of ['"clarify"', '"offline"', '"question"']) {
      const at = src.indexOf("notifyOnce(env.session, " + kind);
      expect(at, kind).toBeGreaterThan(0);
      const before = src.slice(Math.max(0, at - 260), at);
      expect(before, kind).toContain("if (repeatsScreen(env.session)) return;");
    }
    // The OS notification still goes first (the window in the background).
    const clar = src.indexOf('notifyOnce(env.session, "clarify"');
    expect(src.lastIndexOf("desktopNotify(", clar)).toBeLessThan(src.lastIndexOf("repeatsScreen(env.session)", clar));
  });
});
