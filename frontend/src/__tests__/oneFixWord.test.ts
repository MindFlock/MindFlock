/** Judge 3, point 8: the stop dialog said "Ask agent to fix" next to a
 * card's "Please fix it", and Escape didn't close the stop dialog.
 *
 * Now every surface that hands a failed stop to its agent says the
 * failed-stop card's own Yes in the browser's word set (lib/buttonWords
 * askFix), and a dialog whose first field it can't focus (the stop dialog's
 * is under its closed "Its settings") focuses its panel, so Esc reaches it. */

import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const STORE = new Map<string, string>();
(globalThis as { localStorage?: unknown }).localStorage = {
  getItem: (k: string) => (STORE.has(k) ? STORE.get(k)! : null),
  setItem: (k: string, v: string) => void STORE.set(k, String(v)),
  removeItem: (k: string) => void STORE.delete(k),
  clear: () => STORE.clear(),
};

const { askFix, buttonWords, WORDS_KEY } = await import("../lib/buttonWords");
const { focusOnOpen } = await import("../components/ui/Dialog");

describe("one word for handing a failed stop to its agent", () => {
  for (const set of ["plain", "friendly", "casual"] as const) {
    it(set + ": the card's own Yes", () => {
      STORE.set(WORDS_KEY, set);
      expect(askFix()).toBe(buttonWords("failed_stop", set)[0]);
      STORE.clear();
    });
  }
  it("is 'Please fix it' by default, the word the card shows", () => {
    expect(askFix()).toBe("Please fix it");
  });
  it("every surface draws it: the stop dialog, its strip, its menu, the stop's menu, the Verify card, the bell", () => {
    expect(code("components/flights/StopDialog.tsx")).toMatch(/fix: \[p\.fixLabel \|\| askFix\(\),/);
    expect(code("components/flights/FlightStrip.tsx")).toContain("{askFix()}");
    expect(code("components/flights/useChainMenu.tsx")).toMatch(/label: askFix\(\),/);
    expect(code("lib/stopEditing.ts")).toMatch(/key: "fix",\s*label: askFix\(\),/);
    expect(code("components/behaviors/BehaviorsCard.tsx")).toMatch(/flightAction\(askFix\(\),/);
    expect(code("components/outbox/WaitingRow.tsx")).toContain("{askFix()}");
    for (const f of ["components/flights/StopDialog.tsx", "components/flights/FlightStrip.tsx", "components/flights/useChainMenu.tsx", "lib/stopEditing.ts", "components/behaviors/BehaviorsCard.tsx", "components/outbox/WaitingRow.tsx"])
      expect(code(f)).not.toMatch(/Ask agent to fix|ASK_FIX/);
  });
});

describe("a dialog takes focus, so Esc closes it", () => {
  type Fake = { name: string; contains(n: unknown): boolean; focus(): void };
  const setup = (firstFocusable: boolean) => {
    const doc = { activeElement: { name: "body" } as unknown };
    const panel: Fake = {
      name: "panel",
      contains: (n) => n === panel || n === first,
      focus: () => void (doc.activeElement = panel),
    };
    const first: Fake = {
      name: "field",
      contains: (n) => n === first,
      // A field inside a closed <details> can't take focus: nothing happens.
      focus: () => void (firstFocusable && (doc.activeElement = first)),
    };
    return { doc, panel, first };
  };
  it("the first field, when it can take focus", () => {
    const { doc, panel, first } = setup(true);
    focusOnOpen(panel, first, doc as Document);
    expect((doc.activeElement as Fake).name).toBe("field");
  });
  it("the panel, when the first field can't (the stop dialog's, under its closed 'Its settings')", () => {
    const { doc, panel, first } = setup(false);
    focusOnOpen(panel, first, doc as Document);
    expect((doc.activeElement as Fake).name).toBe("panel");
  });
  it("nothing moves when something inside already has focus", () => {
    const { doc, panel, first } = setup(true);
    doc.activeElement = panel;
    focusOnOpen(panel, first, doc as Document);
    expect((doc.activeElement as Fake).name).toBe("panel");
  });
  it("useModalFocus opens with it", () => {
    expect(code("components/ui/Dialog.tsx")).toMatch(/focusOnOpen\(el, initial\?\.current \?\? el\.querySelector<HTMLElement>\(FIELD\) \?\? el, document\)/);
  });
});
