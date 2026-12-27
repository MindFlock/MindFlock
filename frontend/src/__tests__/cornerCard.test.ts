/** The corner card (SPEC §6.6.1, OD-83, T-179): an ask from a session you
 * can't see shows at the bottom right, never takes your typing, answers by
 * key only after a click or Alt+A, and never presses an outward Yes with
 * plain Y. The centred pop-up no longer opens by itself. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const LIST = { current: null as unknown };
const COUNT = { current: null as unknown };
const POPUP = { on: true };
vi.mock("../lib/oneList", async (orig) => ({
  ...((await orig()) as object),
  useOneList: () => LIST.current,
  useOneCount: () => COUNT.current,
}));
vi.mock("../lib/ask", async (orig) => ({ ...((await orig()) as object), useAskPopup: () => POPUP.on }));

// This page has the synced prefs (the hint waits for them: cornerOnce.test).
const PULLED = { now: true };
vi.mock("../lib/prefsSync", async (orig) => ({ ...((await orig()) as object), prefsPulled: () => PULLED.now }));
const { CornerCard, cornerPick, cornerHidden, cornerKey, yesKey, moreWords, overlaps, CORNER_FOOT } = await import("../components/decisions/CornerCard");
const { CAREFUL_LINE, OUTWARD_LINE } = await import("../lib/outwardKeys");

type Over = Record<string, unknown>;
function card(over: Over = {}) {
  return {
    id: "c-" + (over.title || "api-auth"),
    kind: "permission",
    glyph: "k-permission",
    band: "blocked",
    session: { title: (over.title as string) || "api-auth", agent: "claude" },
    subject: "",
    since: Date.now() / 1000 - 120,
    headline: "Wants to run: npm test",
    short: "Permission",
    ref: "session:" + ((over.title as string) || "api-auth"),
    look_at: { text: "npm test", kind: "command" },
    yes: { label: "Sure, just this once", effect: "Runs this one command", op: "yes", outward: false, careful: false },
    no: { label: "No thanks…", effect: "Answers No and tells it why", op: "no", note_required: true },
    extras: [],
    ...over,
  } as never;
}
const none = { later: new Set<string>(), answered: new Set<string>(), onScreen: () => false };

describe("which ask the corner shows", () => {
  it("the first Waiting on you card of a session that is not on screen", () => {
    const cards = [card({ band: "to_check", title: "a" }), card({ title: "b" }), card({ title: "c" })];
    expect((cornerPick(cards, none) as { id: string } | null)?.id).toBe("c-b");
    expect((cornerPick(cards, { ...none, onScreen: (t) => t === "b" }) as { id: string } | null)?.id).toBe("c-c");
  });
  it("one at a time: Later and an answer given here take it off until the question changes", () => {
    const cards = [card({ title: "b" }), card({ title: "c" })];
    expect((cornerPick(cards, { ...none, later: new Set(["c-b"]) }) as { id: string } | null)?.id).toBe("c-c");
    expect((cornerPick(cards, { ...none, answered: new Set(["session:b"]) }) as { id: string } | null)?.id).toBe("c-c");
    // A new question on b is a new card id: it shows again.
    expect((cornerPick([card({ title: "b", id: "c-b2" })], { ...none, later: new Set(["c-b"]) }) as { id: string } | null)?.id).toBe("c-b2");
  });
  it("nothing for a card with no session (MindFlock's own)", () => {
    expect(cornerPick([card({ session: null })], none)).toBeNull();
  });
  it("never over Needs you, a dialog or a menu, a narrow window, or with the setting off", () => {
    const ok = { on: true, view: "grid", overlay: false, narrow: false };
    expect(cornerHidden(ok)).toBe(false);
    expect(cornerHidden({ ...ok, view: "decisions" })).toBe(true);
    expect(cornerHidden({ ...ok, overlay: true })).toBe(true);
    expect(cornerHidden({ ...ok, narrow: true })).toBe(true);
    expect(cornerHidden({ ...ok, on: false })).toBe(true);
  });
  it("the foot counts the rest of the one list", () => {
    expect(moreWords(12)).toBe("11 more in Needs you");
    expect(moreWords(1)).toBe("");
  });
  it("moves to the top when it would cover the pane with the keyboard", () => {
    const corner = { top: 600, bottom: 760, left: 900, right: 1280 };
    expect(overlaps(corner, { top: 400, bottom: 800, left: 640, right: 1280 })).toBe(true);
    expect(overlaps(corner, { top: 0, bottom: 400, left: 640, right: 1280 })).toBe(false);
    expect(overlaps(corner, { top: 400, bottom: 800, left: 0, right: 640 })).toBe(false);
  });
});

describe("its keys", () => {
  const Y = { key: "y" };
  const SHIFT_Y = { key: "Y", shiftKey: true };
  it("take nothing until you went to it", () => {
    for (const k of ["y", "n", "Enter", " ", "Escape"]) expect(cornerKey({ key: k }, card(), false)).toBeNull();
  });
  it("once armed: Y yes, N no, Esc back to your work; Enter and Space are not its keys", () => {
    expect(cornerKey(Y, card(), true)).toEqual({ act: "yes" });
    expect(cornerKey({ key: "n" }, card(), true)).toEqual({ act: "no" });
    expect(cornerKey({ key: "Escape" }, card(), true)).toEqual({ act: "back" });
    expect(cornerKey({ key: "Enter" }, card(), true)).toBeNull();
    expect(cornerKey({ key: " " }, card(), true)).toBeNull();
    expect(cornerKey({ key: "y", altKey: true }, card(), true)).toBeNull();
    expect(yesKey(card())).toBe("Y");
  });
  it("an outward Yes: plain Y says why, Shift+Y presses it on a clean card", () => {
    const out = card({ kind: "branch_moved", yes: { label: "Rebase and push", effect: "", op: "yes", outward: true, careful: false } });
    expect(cornerKey(Y, out, true)).toEqual({ act: "say", line: OUTWARD_LINE });
    expect(cornerKey(SHIFT_Y, out, true)).toEqual({ act: "yes" });
    expect(yesKey(out)).toBe("⇧Y");
  });
  it("a careful Yes has no key, even after going to it", () => {
    const careful = card({ kind: "budget", yes: { label: "Raise for 1 hour", effect: "", op: "yes", outward: false, careful: true } });
    expect(cornerKey(Y, careful, true)).toEqual({ act: "say", line: CAREFUL_LINE });
    expect(cornerKey(SHIFT_Y, careful, true)).toEqual({ act: "say", line: CAREFUL_LINE });
    expect(yesKey(careful)).toBe("no key");
  });
});

describe("the card", () => {
  beforeEach(() => {
    POPUP.on = true;
    LIST.current = { count: 12, counts: {}, groups: [], head: "", parts: "", cards: [card()] };
    COUNT.current = { count: 12 };
  });
  const html = () => renderToStaticMarkup(createElement(CornerCard));

  it("shows who asks, what, the two buttons and how to answer with keys — and takes no focus", () => {
    const h = html();
    expect(h).toContain('class="corner-card"');
    expect(h).toContain('data-armed="false"');
    expect(h).toContain('tabindex="-1"');
    expect(h).not.toContain("autofocus");
    expect(h).toContain("api-auth");
    expect(h).toContain("asks you · 2 min ago");
    expect(h).toContain("Wants to run: npm test");
    expect(h).toContain("It wants to run: npm test");
    expect(h).toContain("No thanks…");
    expect(h).toContain("Sure, just this once");
    expect(h).toContain(CORNER_FOOT);
    expect(h).toContain("11 more in Needs you");
    // Not before this page has the synced prefs: the hint may have been
    // seen on another page or device (cornerOnce.test).
    PULLED.now = false;
    expect(html()).not.toContain(CORNER_FOOT);
    PULLED.now = true;
    expect(h).toContain('aria-label="Later"');
    // No keys shown until you go to it.
    expect(h).not.toContain("<kbd");
  });
  it("nothing with the setting off (Needs you and dialogs: cornerHidden above)", () => {
    POPUP.on = false;
    expect(html()).toBe("");
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain("const hidden = cornerHidden({ on, view, overlay: !!dialog || overlayOpen(), narrow });");
  });
  it("is in the app, beside the pop-up that now opens only when asked for", () => {
    expect(code("App.tsx")).toContain("<CornerCard />");
    const ask = code("components/dialogs/AskDialog.tsx");
    expect(ask).not.toContain("askArm.set(false)");
    expect(ask).not.toContain('openDialogFor("ask", item.title)');
    // Alt+A is the corner card's alone: the pop-up never opens on it.
    expect(ask).not.toContain("openAsk(");
  });
  it("answers through the server's card op, never with a key before you went to it", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('"/api/decisions/" + encodeURIComponent(card.id) + "/" + encodeURIComponent(btn.op)');
    expect(src).toContain("if (busy) return;");
    expect(src).toContain('if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);');
    expect(src).toContain("const a = cornerKey(e, card, armed, !!sf?.read);");
    // Its keys live on the card itself: only a focused (armed) card hears them.
    expect(src).toContain("onKeyDown={onKeyDown}");
    expect(src).not.toMatch(/addEventListener\("keydown", onKeyDown/);
  });
});
