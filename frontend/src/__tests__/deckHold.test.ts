/** Needs you: the card on top never changes under the hand. A more urgent
 * card queues behind the one being read and is announced; a decision right
 * after any change of the top card is ignored; and two identical prompts in
 * a row are two cards. */

import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { decisionCards, deckOrder } = await import("../lib/decisions");
const { heldKey, holdTop, newAhead, newAheadWords, tooSoon, decides, TOP_SETTLE_MS, seenNow, yields, OPEN_SETTLE_MS } = await import("../lib/deckHold");
const VIEW_SRC = code("components/decisions/DecisionsView.tsx");
const { sameDialogShape } = await import("../lib/flockActions");

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const dialog = (id: string, command = "npm test", seq?: number): Dialog => ({
  id,
  ...(seq !== undefined ? { seq } : {}),
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command,
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "No (esc)", kind: "no" },
  ],
});
const asking = (title: string, id: string, seq?: number) =>
  inst(title, { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: id, parsed: true, source: null, ...(seq !== undefined ? { seq } : {}) } });
const k = (key: string, title = key, kind = "permission") => ({ key, title, kind });

describe("the top card is held", () => {
  it("a card that would sort first queues behind the held one", () => {
    const natural = [k("urgent"), k("held"), k("other")];
    expect(holdTop(natural, "held").map((c) => c.key)).toEqual(["held", "urgent", "other"]);
  });

  it("with nothing held, or the held card gone, the deck's own order stands", () => {
    const natural = [k("a"), k("b")];
    expect(holdTop(natural, "").map((c) => c.key)).toEqual(["a", "b"]);
    expect(holdTop(natural, "gone").map((c) => c.key)).toEqual(["a", "b"]);
    expect(holdTop(natural, "a")).toEqual(natural);
  });

  it("the hold follows its card through a key change, and lets go when the card is gone", () => {
    const held = { key: "ask:api@100", title: "api", kind: "permission" };
    expect(heldKey([k("ask:api@100", "api")], held)).toBe("ask:api@100");
    // An older server's prompt, once read: the same session's card of the same kind.
    expect(heldKey([k("ask:web@1", "web"), k("ask:api@d1", "api")], held)).toBe("ask:api@d1");
    // Another kind of card for that session is not the card that was held.
    expect(heldKey([k("check:c1", "api", "ready_to_check")], held)).toBe("");
    expect(heldKey([k("ask:web@1", "web")], held)).toBe("");
    expect(heldKey([k("x")], null)).toBe("");
  });

  it("a new, more urgent card is announced, not shown in the held card's place", () => {
    const seen = new Set(["held", "other"]);
    const natural = [k("urgent"), k("held"), k("other"), k("late")];
    // Only what arrived since the hold began AND sorts before the held card.
    expect(newAhead(natural, "held", seen).map((c) => c.key)).toEqual(["urgent"]);
    expect(newAhead([k("held"), k("late")], "held", seen)).toEqual([]);
    expect(newAheadWords(0)).toBe("");
    expect(newAheadWords(1)).toBe("1 new, more urgent. It is next.");
    expect(newAheadWords(3)).toBe("3 new, more urgent. They are next.");
  });

  it("the whole thing, on real cards: a permission prompt arriving does not take the top", () => {
    const reading = decisionCards({ instances: [asking("web", "d1", 5)], dialogs: { web: dialog("d1", "npm test", 5) } });
    const held = { key: reading[0].key, title: "web", kind: reading[0].kind };
    // Another session asks; the list's own order puts it first (it is first in the rows).
    const both = decisionCards({
      instances: [asking("api", "d9", 2), asking("web", "d1", 5)],
      dialogs: { api: dialog("d9", "rm -rf build", 2), web: dialog("d1", "npm test", 5) },
    });
    const natural = deckOrder(both, []);
    expect(natural[0].title).toBe("api");
    const shown = holdTop(natural, heldKey(natural, held));
    expect(shown.map((c) => c.title)).toEqual(["web", "api"]);
    expect(newAhead(natural, shown[0].key, new Set([held.key])).map((c) => c.title)).toEqual(["api"]);
  });

  it("the deck applies both rules", () => {
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    // A stale card comes first; else the card just answered stays on top
    // while it flies off (u10: no flash of the next card under it); else the
    // held top.
    expect(view).toContain("const d = staleNow ? [staleNow, ...natural] : flying ? [flying, ...natural.filter((c) => c.key !== flying.key)] : holdTop(natural, holdKey);");
    // Then the top card's group comes next (queuePlace.test.ts).
    expect(view).toContain("return groupNext(d, cards, g, new Set(later));");
    expect(view).toContain('if (decides(c.cmd) && pressVerdict(topChange.current) !== "take") return void signChange(topCardEl(), topChange.current);');
    // The time of the change is taken in render, before any key can arrive,
    // and watched by what the card shows, not only its key (a prompt read
    // under the same key is a change too).
    expect(view).toContain("topChange.current = nextShowing(topChange.current, top ? heldOf(top) : null, { id: top ? sidOf(top) : undefined, acted });");
    expect(view).toContain('id="dc-new-ahead" role="status" aria-live="polite"');
  });
});

describe("a decision right after the top card changed is ignored", () => {
  it("inside the settle window: ignored; after it: taken", () => {
    const at = 50_000;
    expect(tooSoon(at, at)).toBe(true);
    expect(tooSoon(at, at + TOP_SETTLE_MS - 1)).toBe(true);
    expect(tooSoon(at, at + TOP_SETTLE_MS)).toBe(false);
    expect(tooSoon(0, 10)).toBe(false);
    expect(TOP_SETTLE_MS).toBeGreaterThanOrEqual(300);
    expect(TOP_SETTLE_MS).toBeLessThanOrEqual(600);
  });

  it("only what decides is swallowed: never Undo, Not now, open or details", () => {
    expect(["approve", "reject", "pick", "extra"].every(decides)).toBe(true);
    expect(["undo", "later", "open", "details", "steer", "back"].some(decides)).toBe(false);
  });
});

describe("two identical prompts in a row are told apart", () => {
  it("the card is keyed on the ask's number: the same prompt asked again is a new card", () => {
    const first = decisionCards({ instances: [asking("api", "d1", 41)], dialogs: { api: dialog("d1", "npm test", 41) } })[0];
    const again = decisionCards({ instances: [asking("api", "d1", 42)], dialogs: { api: dialog("d1", "npm test", 42) } })[0];
    expect(first.key).toBe("ask:api#41");
    expect(again.key).toBe("ask:api#42");
    // So the first one, decided and hidden, does not hide the second.
    expect(deckOrder([again], [], new Set([first.key]))).toHaveLength(1);
  });

  it("a redraw (another dialog id, the same ask) is the same card, read or not", () => {
    const loading = decisionCards({ instances: [asking("api", "d1", 41)] })[0];
    const read = decisionCards({ instances: [asking("api", "d1", 41)], dialogs: { api: dialog("d1", "npm test", 41) } })[0];
    const redrawn = decisionCards({ instances: [asking("api", "d1b", 41)], dialogs: { api: dialog("d1b", "npm test", 41) } })[0];
    expect(loading.loading).toBe(true);
    expect(new Set([loading.key, read.key, redrawn.key]).size).toBe(1);
  });

  it("an older server (no number) keeps the dialog's id as the key", () => {
    const c = decisionCards({ instances: [asking("api", "d1")], dialogs: { api: dialog("d1") } })[0];
    expect(c.key).toBe("ask:api@d1");
  });

  it("a click meant for ask N is never retried into an identical ask N+1", () => {
    expect(sameDialogShape(dialog("d1", "npm test", 41), dialog("d1", "npm test", 41))).toBe(true);
    expect(sameDialogShape(dialog("d1", "npm test", 41), dialog("d1b", "npm test", 41))).toBe(true);
    expect(sameDialogShape(dialog("d1", "npm test", 41), dialog("d1", "npm test", 42))).toBe(false);
    // An older server on one side: the shape decides, as before.
    expect(sameDialogShape(dialog("d1", "npm test"), dialog("d1", "npm test", 42))).toBe(true);
  });
});

describe("a card whose key changed is not a new arrival", () => {
  const card = (key: string, title: string, kind = "permission") => ({ key, title, kind });

  it("remembers each card by its key and by its session and kind", () => {
    const seen = seenNow([card("ask:a@1", "a"), card("run:1", "", "team_run")]);
    expect(seen.has("ask:a@1")).toBe(true);
    expect(seen.has("run:1")).toBe(true);
    expect(seen.size).toBe(3); // a session-less card has only its key
  });

  it("does not announce the same prompt under its read key", () => {
    const seen = seenNow([card("ask:a@1", "a"), card("ask:b@1", "b")]);
    // a's prompt was read: its key changed, and it still sorts before b.
    const natural = [card("ask:a#7", "a"), card("ask:b@1", "b")];
    expect(newAhead(natural, "ask:b@1", seen)).toEqual([]);
  });

  it("still announces another session's card, and another kind from the same session", () => {
    const seen = seenNow([card("ask:b@1", "b")]);
    const natural = [card("ask:c@1", "c"), card("limit:b", "b", "usage_limit"), card("ask:b@1", "b")];
    expect(newAhead(natural, "ask:b@1", seen).map((c) => c.key)).toEqual(["ask:c@1", "limit:b"]);
  });
});

describe("the top card gives way only while nobody can have read it", () => {
  it("never, when the person chose it", () => {
    expect(yields(0, 1000, 1001)).toBe(false);
  });

  it("just after the deck put it there", () => {
    expect(yields(5000, 0, 5000 + TOP_SETTLE_MS - 1)).toBe(true);
    expect(yields(5000, 0, 5000 + TOP_SETTLE_MS)).toBe(false);
  });

  it("while the view is still opening, whichever piece of data came first", () => {
    expect(OPEN_SETTLE_MS).toBe(1500);
    expect(yields(1000, 1000, 1000 + OPEN_SETTLE_MS - 1)).toBe(true);
    expect(yields(1000, 1000, 1000 + OPEN_SETTLE_MS)).toBe(false);
  });

  it("is what the view asks before it holds, and a press in that time is ignored", () => {
    expect(VIEW_SRC).toContain("natural[0]?.key !== heldNow && yields(heldAuto.current, openedAt.current)");
    expect(VIEW_SRC).toContain("heldAuto.current = 0;");
    expect(VIEW_SRC).toContain("heldAuto.current = Date.now();");
    // Giving way changes the top card, which starts the ignore window again.
    expect(VIEW_SRC).toContain("topChange.current = nextShowing(topChange.current, top ? heldOf(top) : null, { id: top ? sidOf(top) : undefined, acted });");
  });
});
