/** A press never answers a question that came up under it — on every place
 * that answers, not only Needs you's deck (wave 1.20, the follow-up to D4).
 *
 * The corner card, a tile's Yes/No, the ask pop-up and the answer strips
 * keep one clock (lib/deckHold `nextShowing`): for ANSWER_GUARD_MS after
 * what they show appears or becomes ANOTHER question, a press is not taken
 * (`pressVerdict`), and when it replaced a question the person had not
 * answered there the card says so (`signChange`, "This just changed").
 * Another question is judged as the deck's hold judges it (`sameAsk`): a
 * prompt that was only read, or redrawn, is the same one. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
const run = vi.fn(async (..._a: unknown[]) => true);
vi.mock("../lib/decisionsRun", async (orig) => ({ ...((await orig()) as object), runDecision: (...a: unknown[]) => run(...a) }));

const { ANSWER_GUARD_MS } = await import("../lib/askGuard");
const { sameAsk, nextShowing, pressVerdict, signChange, dialogFace, NOTHING_SHOWN, CHANGED_NOW, TOP_SETTLE_MS } = await import("../lib/deckHold");
const { decisionCards } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { tileCard, pressOnTile } = await import("../components/grid/PaneDecision");
const { cornerFace, cornerSays } = await import("../components/decisions/CornerCard");
const { popupFace } = await import("../components/dialogs/AskDialog");

const face = (key: string, title: string, kind: string, want = "", loading = false) => ({ key, title, kind, want, loading });

/** An element as signChange and notYet use it. */
function fakeEl() {
  const attrs = new Map<string, string>();
  return {
    attrs,
    setAttribute: (k: string, v: string) => void attrs.set(k, v),
    removeAttribute: (k: string) => void attrs.delete(k),
  } as unknown as Element & { attrs: Map<string, string> };
}

beforeEach(() => {
  run.mockClear();
  toast.mockClear();
  storage.clear();
});

describe("one guard, one constant", () => {
  it("every place uses ANSWER_GUARD_MS (500 ms)", () => {
    expect(ANSWER_GUARD_MS).toBe(500);
    expect(TOP_SETTLE_MS).toBe(ANSWER_GUARD_MS);
  });
});

describe("the clock follows the ask, as the deck's hold does", () => {
  const T = 1_000_000;

  it("appearing starts it, quietly; past the guard a press is taken", () => {
    const s = nextShowing(NOTHING_SHOWN, face("ask:api#3", "api", "permission", "npm test"), { now: T });
    expect(s).toMatchObject({ at: T, changed: false });
    expect(pressVerdict(s, T + ANSWER_GUARD_MS - 1)).toBe("settling");
    expect(pressVerdict(s, T + ANSWER_GUARD_MS)).toBe("take");
    expect(pressVerdict(NOTHING_SHOWN, T)).toBe("settling");
  });

  it("a prompt that was only read, or redrawn, keeps the clock", () => {
    const loading = nextShowing(NOTHING_SHOWN, face("ask:api@100", "api", "permission", "", true), { now: T });
    const read = nextShowing(loading, face("ask:api#3", "api", "choice", "Which database?"), { now: T + 2000 });
    expect(read.at).toBe(T);
    expect(pressVerdict(read, T + 2000)).toBe("take");
    // An older server's prompt redrawn at another width: a new id, the same words.
    const a = nextShowing(NOTHING_SHOWN, face("ask:api@d1", "api", "permission", "npm test"), { now: T });
    expect(nextShowing(a, face("ask:api@d2", "api", "permission", "npm test"), { now: T + 2000 }).at).toBe(T);
  });

  it("another question starts it again and is a change, unless the person answered the one before", () => {
    const s = nextShowing(NOTHING_SHOWN, face("ask:api#3", "api", "permission", "npm test"), { now: T });
    const other = nextShowing(s, face("ask:web#1", "web", "permission", "rm -rf build"), { now: T + 2000 });
    expect(other).toMatchObject({ at: T + 2000, changed: true });
    expect(pressVerdict(other, T + 2100)).toBe("changed");
    const mine = nextShowing(s, face("ask:web#1", "web", "permission", "rm -rf build"), { now: T + 2000, acted: (k) => k === "ask:api#3" });
    expect(pressVerdict(mine, T + 2100)).toBe("settling");
  });

  it("the same session asking again is another question: by ask number, by words", () => {
    // The same words, asked again: the server numbered them apart.
    expect(sameAsk(face("ask:api#3", "api", "permission", "npm test"), face("ask:api#4", "api", "permission", "npm test"))).toBe(false);
    // An older server's two prompts: other words are another prompt.
    expect(sameAsk(face("ask:api@d1", "api", "permission", "npm test"), face("ask:api@d2", "api", "permission", "rm -rf build"))).toBe(false);
    // One stop's ask, then the next stop's.
    expect(sameAsk(face("step:f1:a", "docs", "route_step", "At “Read it”"), face("step:f1:b", "docs", "route_step", "At “Publish”"))).toBe(false);
  });

  it("a prompt is keyed by its ask number, else its id, and compared by its words", () => {
    const d = (id: string, command: string, seq?: number) => ({ id, parsed: true, kind: "dialog", question: "Run it?", command, options: [], ...(seq !== undefined ? { seq } : {}) }) as unknown as Dialog;
    expect(dialogFace("api", d("d1", "npm test", 7))?.key).toBe("ask:api#7");
    expect(dialogFace("api", d("d1", "npm test"))?.key).toBe("ask:api@d1");
    expect(dialogFace("api", null)).toBeNull();
    expect(sameAsk(dialogFace("api", d("d1", "npm test"))!, dialogFace("api", d("d2", "npm test"))!)).toBe(true);
    expect(sameAsk(dialogFace("api", d("d1", "npm test", 7))!, dialogFace("api", d("d1", "npm test", 8))!)).toBe(false);
  });

  it("the sign: a change says so over the dimmed buttons; a fresh card only dims", () => {
    vi.useFakeTimers();
    try {
      const now = Date.now();
      const s = nextShowing(nextShowing(NOTHING_SHOWN, face("a", "api", "x", "one"), { now: now - 5000 }), face("b", "web", "x", "two"), { now });
      const el = fakeEl();
      expect(signChange(el, s, now + 10)).toBe("changed");
      expect(el.attrs.get("data-changed-now")).toBe(CHANGED_NOW);
      expect(el.attrs.has("data-not-yet")).toBe(true);
      vi.advanceTimersByTime(5000);
      expect(el.attrs.has("data-changed-now")).toBe(false);
      const fresh = fakeEl();
      expect(signChange(fresh, nextShowing(NOTHING_SHOWN, face("c", "api", "x"), { now }), now + 10)).toBe("settling");
      expect(fresh.attrs.has("data-changed-now")).toBe(false);
      expect(fresh.attrs.has("data-not-yet")).toBe(true);
      expect(signChange(fakeEl(), s, now + ANSWER_GUARD_MS)).toBe("take");
    } finally {
      vi.useRealTimers();
    }
    expect(code("styles/system.css")).toContain("content: attr(data-changed-now);");
    // system.css is a cascade layer: the deck card's own (unlayered) ::after
    // is its drag tint, so the sign is said again there or it never draws.
    expect(squash(code("components/decisions/Decisions.css"))).toContain(".dc-card[data-changed-now]::after { content: attr(data-changed-now); inset: auto 8px 8px 8px;");
  });
});

describe("the tile's Yes/No", () => {
  const NOW = 1_797_000_000;
  const asking = (title: string) =>
    ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "clarify", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, asking: { kind: "dialog", ts: NOW, dialog_id: "d1", parsed: true, text: "npm test", source: null } }) as unknown as Instance;
  const dlg = { id: "d1", parsed: true, kind: "dialog", question: "Bash command", command: "npm test", options: [{ key: "1", label: "Yes", kind: "yes" }, { key: "3", label: "No", kind: "no" }] } as unknown as Dialog;
  const permission = () => tileCard(decisionCards({ instances: [asking("billing-export")], dialogs: { "billing-export": dlg } }), "billing-export", new Set())!;
  const ctx = () => ({ dialog: dlg, loadedAt: Date.now(), hide: vi.fn(), returned: vi.fn() });
  const shownAs = (card: ReturnType<typeof permission>, at: number, changed: boolean) => ({ face: { key: card.key, title: card.title || "", kind: card.kind, want: card.want }, at, changed });

  it("a press just after the card became another question takes nothing and says so", () => {
    const card = permission();
    const el = fakeEl();
    pressOnTile(card, cardFace(card).yes!, undefined, ctx(), shownAs(card, Date.now(), true), el);
    expect(run).not.toHaveBeenCalled();
    expect(el.attrs.get("data-changed-now")).toBe(CHANGED_NOW);
  });

  it("a card that just appeared takes no press either (before, its first press always went)", () => {
    const card = permission();
    const el = fakeEl();
    pressOnTile(card, cardFace(card).yes!, undefined, ctx(), shownAs(card, Date.now(), false), el);
    expect(run).not.toHaveBeenCalled();
    expect(el.attrs.has("data-changed-now")).toBe(false);
  });

  it("past the guard the press goes", () => {
    const card = permission();
    pressOnTile(card, cardFace(card).yes!, undefined, ctx(), shownAs(card, Date.now() - ANSWER_GUARD_MS, true), fakeEl());
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("the tile's clock follows the ask, and its own answers are no change", () => {
    const src = squash(code("components/grid/PaneDecision.tsx"));
    expect(src).toContain("shown.current = nextShowing(shown.current, card ? { key: card.key, title: card.title || \"\", kind: card.kind, want: card.want, loading: !!card.loading } : null, {");
    expect(src).toContain("acted: (k) => k === sending || recentlyAnswered(log, Date.now()).has(k),");
    expect(src).toContain('if (!opens && !words && shown && pressVerdict(shown) !== "take") return void signChange(el, shown);');
    expect(src).toContain("onPress={(b, words) => onPress(card, b, words, box.current)}");
  });
});

describe("the corner card", () => {
  it("is compared by the server's card id, stable for the life of an ask", () => {
    const card = { id: "ask-1", kind: "ask", headline: "Run npm test?", session: { title: "api" } } as never;
    expect(cornerFace(card)).toEqual({ key: "ask-1", title: "api", kind: "ask", want: "Run npm test?", loading: false });
  });

  it("a click and a key both go through the guard, and both get the sign", () => {
    const src = squash(code("components/decisions/CornerCard.tsx"));
    expect(src).toContain("shown.current = nextShowing(shown.current, card ? cornerFace(card) : null, { id: card?.id, acted: (k) => answered.has(k) || later.has(k), });");
    // The click (answer) and the key (onKeyDown) paths.
    expect(src.split('if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);').length - 1).toBe(2);
  });

  it("an answer that went nowhere because the question moved on says so on the card, in the server's words", () => {
    const moved = "The prompt changed before this answer arrived, so nothing was typed. Answer the one on screen now.";
    expect(cornerSays({ code: "changed", error: moved })).toBe(true);
    expect(cornerSays({ dialog_changed: true, error: moved })).toBe(true);
    expect(cornerSays({ code: "gone", error: "That card is no longer waiting: it was answered, or what it asked changed" })).toBe(true);
    expect(cornerSays({ code: "busy", error: "Held a moment" })).toBe(true);
    expect(cornerSays({ code: "refused", error: "nope" })).toBe(false);
    expect(cornerSays({ code: "gone" })).toBe(false);
    expect(cornerSays(null)).toBe(false);
  });
});

describe("the ask pop-up and the answer strips", () => {
  it("the pop-up compares what it shows: the prompt, or the question in words; nothing while it is read", () => {
    const d = { id: "d1", parsed: true, kind: "dialog", question: "Run it?", command: "npm test", options: [] } as unknown as Dialog;
    expect(popupFace("api", { key: "k" }, d, true)?.key).toBe("ask:api@d1");
    expect(popupFace("api", { key: "k" }, null, true)).toBeNull();
    expect(popupFace("api", { key: "q:1", text: "Which one?" }, null, false)).toEqual({ key: "q:1", title: "api", kind: "question", want: "Which one?" });
  });

  it("the pop-up's clicks and keys share one clock, and the next step of a walk answered here is quiet", () => {
    const src = squash(code("components/dialogs/AskDialog.tsx"));
    expect(src).toContain("showing.current = nextShowing(showing.current, popupFace(title, item, d, isDialog), { acted: (k) => answeredHere.current.has(k) });");
    expect(src).toContain('signChange(document.getElementById("ask-dialog"), showing.current);');
    // Clicks (mayAnswer), a select's keys and a prompt's keys.
    expect(src).toContain("return pastGuard();");
    expect(src.split("if (!pastGuard()) return;").length - 1).toBe(2);
    expect(src).not.toContain("keysLive(");
  });

  it("a strip's press, key or click, goes through the same clock (a click used to go through)", () => {
    const src = squash(code("components/AnswerStrip.tsx"));
    expect(src).toContain("showing.current = nextShowing(showing.current, dialogFace(title, state.dialog), { acted: (k) => answeredHere.current.has(k) });");
    expect(src).toContain('if (pressVerdict(showing.current) !== "take") { signChange(root.current, showing.current); return false; }');
    expect(src).not.toContain("A click is aimed, and goes through");
  });

  it("the deck keeps the same clock", () => {
    const src = squash(code("components/decisions/DecisionsView.tsx"));
    expect(src).toContain("topChange.current = nextShowing(topChange.current, top ? heldOf(top) : null, { id: top ? sidOf(top) : undefined, acted });");
  });
});
