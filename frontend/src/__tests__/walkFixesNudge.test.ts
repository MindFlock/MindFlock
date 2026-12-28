/** Walk item 4 (docs/qa/1.0-round-8.md): no toast — the notifications nudge
 * or an answer's own — sits over a card's Yes or No. */

import { describe, expect, it } from "vitest";
import { ANSWER_BUTTONS, ROOM, toastRoom, touches } from "../components/ui/toastRoom";
import { code } from "./sourceText";

const box = (left: number, top: number, w: number, h: number) => ({ left, top, right: left + w, bottom: top + h });

describe("the toast stack and the answers", () => {
  // 1280 × 800: the stack's foot at 800 − 32 (lower bar) − 12, 340 px wide.
  const nudge = box(928, 756 - 96, 340, 96);
  const answer = box(928, 756 - 96 - 8 - 56, 340, 56);

  it("stays in its corner while no answer is under a toast", () => {
    expect(toastRoom([nudge], [box(1100, 300, 120, 32)], 800)).toBeNull();
    expect(toastRoom([nudge], [box(300, 700, 120, 32)], 800)).toBeNull();
    expect(toastRoom([nudge], [box(1100, 700, 0, 0)], 800)).toBeNull(); // hidden
    expect(toastRoom([], [box(1100, 700, 120, 32)], 800)).toBeNull();
  });

  it("sits just above the highest Yes or No it would cover, the whole stack together", () => {
    const yes = box(1100, 700, 120, 32);
    const at = toastRoom([answer, nudge], [yes], 800);
    expect(at).toBe(800 - (700 - ROOM));
    // Lifted by that much, neither toast touches the Yes.
    const lift = 756 - (800 - (at as number));
    for (const t of [answer, nudge]) expect(touches({ ...t, top: t.top - lift, bottom: t.bottom - lift }, yes)).toBe(false);
  });

  it("goes to the top of the window when there is no room above", () => {
    // Lifted above the Yes it would land on the No above it.
    expect(toastRoom([nudge], [box(1100, 560, 120, 32), box(1100, 700, 120, 32)], 800)).toBe("top");
    // Too tall to fit above a Yes high in the window.
    expect(toastRoom([box(928, 60, 340, 96)], [box(1100, 80, 120, 32)], 800)).toBe("top");
    // At 390 px the stack spans the width: the phone-width card's No, low down.
    const narrow = box(12, 844 - 44 - 96, 366, 96);
    expect(toastRoom([narrow], [box(16, 60, 170, 44)], 844)).toBeNull();
    expect(toastRoom([narrow], [box(16, 740, 170, 44)], 844)).toBe(844 - (740 - ROOM));
  });

  it("reads a DOMRect, whose fields are getters (390 px: the No above the Yes, both under the lifted stack)", () => {
    class Rect {
      constructor(private l: number, private t: number, private w: number, private h: number) {}
      get left() { return this.l; }
      get top() { return this.t; }
      get right() { return this.l + this.w; }
      get bottom() { return this.t + this.h; }
    }
    // Measured on the round-8 fleet: the nudge at its foot, Sure (Yes) under No thanks.
    expect(toastRoom([new Rect(12, 714, 366, 84)], [new Rect(39, 606, 312, 57), new Rect(39, 673, 312, 57)], 844)).toBe("top");
  });

  it("names every card's Yes and No: the Needs you card, a pane's compact card, the corner card", () => {
    for (const c of [".dc-yes", ".dc-no", ".dcc-yes", ".dcc-no", ".corner-yes", ".corner-no"]) expect(ANSWER_BUTTONS).toContain(c);
  });

  it("the stack measures in its own corner and moves before the frame is painted, and looks again as cards come and go", () => {
    const t = code("components/ui/Toast.tsx");
    // Outside the corner stack (a sheet's own stack); in it, the corner
    // stack places the toasts with everything else (lib/cornerStack). The
    // "2 more · see them" line under folded toasts takes a place too (judge 5
    // daily 4).
    expect(t).toContain("useToastRoom(ref, inCorner ? 0 : shown.length + (folded.length ? 1 : 0), inCorner);");
    expect(t).toContain("const at = toastRoom(toasts, Array.from(answers).map((b) => b.getBoundingClientRect()), window.innerHeight);");
    expect(t).toContain("window.setInterval(place, ROOM_LOOK_MS)");
    expect(t).toContain("const seen = new MutationObserver(place);");
    expect(t).not.toMatch(/attributeFilter: \[[^\]]*"style"/);
  });
});
