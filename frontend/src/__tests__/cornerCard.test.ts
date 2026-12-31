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
const { CornerCard, cornerPick, cornerHidden, cornerKey, yesKey, overlaps, CORNER_FOOT, cornerQuestion, cornerPair, CORNER_LONG } = await import("../components/decisions/CornerCard");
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
    // Tune-up 1.35: one compact card — who, the question, Answer, Later;
    // no look-at line, no foot. This No needs its why: no Yes / No here.
    expect(h).not.toContain("It wants to run: npm test");
    expect(h).not.toContain("No thanks…");
    expect(h).not.toContain("Sure, just this once");
    expect(h).toContain(">Answer<");
    expect(h).not.toContain(CORNER_FOOT);
    expect(h).not.toContain("11 more in Needs you");
    expect(h).toContain(">Later<");
    // No keys shown until you go to it.
    expect(h).not.toContain("<kbd");
  });
  it("nothing with the setting off (Needs you and dialogs: cornerHidden above)", () => {
    POPUP.on = false;
    expect(html()).toBe("");
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain("const hidden = cornerHidden({ on, view, overlay: !!dialog || overlayOpen(), narrow });");
  });
  it("is in the app; the ask window is gone (w138), so Alt+A is the corner card's alone", () => {
    expect(code("App.tsx")).toContain("<CornerCard />");
    expect(code("App.tsx")).not.toContain("AskDialog");
  });
  it("answers through the server's card op, never with a key before you went to it", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('"/api/decisions/" + encodeURIComponent(card.id) + "/" + encodeURIComponent(btn.op)');
    expect(src).toContain("if (busy) return;");
    expect(src).toContain('if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);');
    // Beside the prompt's own answers, Y and N of a plain pair still answer
    // it (keysPair, cornerKeysRound2.test).
    expect(src).toContain('const a = cornerKey(e, pair || keysPair ? card : { ...card, no: null, yes: card.yes || { label: CORNER_ANSWER, effect: "", op: "open" } }, armed, !pair && !keysPair);');
    // Its keys live on the card itself: only a focused (armed) card hears them.
    expect(src).toContain("onKeyDown={onKeyDown}");
    expect(src).not.toMatch(/addEventListener\("keydown", onKeyDown/);
  });
});

// --------------------------------------------------------------------------- //
// Newcomer judge 4, finding 7: never over a control of the page, never an ask
// the page itself shows (Routes › Running by itself)
// --------------------------------------------------------------------------- //
describe("never over the page's controls, never an ask the page shows", async () => {
  const { askOnPage, askSelectors, controlBoxes, cornerPlace, PAGE_CONTROL } = await import("../components/decisions/CornerCard");
  type R = { top: number; bottom: number; left: number; right: number; width: number; height: number };
  const rect = (top: number, bottom: number, left = 1000, right = 1080): R => ({ top, bottom, left, right, width: right - left, height: bottom - top });
  /** A fake element: its box and the ancestors `closest` finds. */
  const el = (r: R, inside: string[] = []) => ({
    getBoundingClientRect: () => r,
    closest: (s: string) => (s.split(",").some((x) => inside.includes(x.trim())) ? {} : null),
  });
  const docOf = (map: (sel: string) => unknown[]) => ({ querySelectorAll: map }) as unknown as Document;

  it("an ask the page lists itself is not repeated in the corner", () => {
    const cards = [card({ title: "search-index" }), card({ title: "flaky-ci" })];
    const shown = new Set(["search-index"]);
    const picked = cornerPick(cards, { ...none, onPage: (c) => shown.has((c as { session: { title: string } }).session.title) }) as { id: string } | null;
    expect(picked?.id).toBe("c-flaky-ci");
    // Running by itself's Needs you row, the away strip's row, Needs you's row.
    const sel = askSelectors({ id: "c-search-index", ref: "session:search-index", session: { title: "search-index" } } as never);
    expect(sel).toContain('[data-session="search-index"][data-group="needs"]');
    expect(sel).toContain('[data-card="c-search-index"]');
    expect(sel).toContain('[data-ref="session:search-index"]');
    expect(sel).toContain('[data-ask-shown="search-index"]');
    // On screen only: a row with no box (another tab, folded) does not count,
    // nor the corner card's own markup.
    const c = card({ title: "search-index" });
    expect(askOnPage(c, docOf(() => [el(rect(100, 140))]))).toBe(true);
    expect(askOnPage(c, docOf(() => [el(rect(0, 0, 0, 0))]))).toBe(false);
    expect(askOnPage(c, docOf(() => [el(rect(100, 140), [".corner-card"])]))).toBe(false);
  });

  it("finds the buttons under either corner, but not a terminal's own screen", () => {
    const bottom = { top: 560, bottom: 760, left: 890, right: 1270 };
    const top = { top: 50, bottom: 250, left: 890, right: 1270 };
    const stop = el(rect(600, 628)); // flaky-ci's "Stop here…" under the bottom corner
    const far = el(rect(400, 428)); // in the middle: under neither
    // A terminal pane's own (its hidden typing field, its tabs); Home is a
    // pane too, but its buttons count (cornerKeepsClear.test).
    const term = el(rect(700, 720), [".pane:not(.home-pane)"]);
    const own = el(rect(600, 628), [".corner-card"]);
    const seen: string[] = [];
    const got = controlBoxes([bottom, top], docOf((s) => (seen.push(s), [stop, far, term, own])));
    expect(seen).toEqual([PAGE_CONTROL]);
    expect(got).toEqual([{ top: 600, bottom: 628, left: 1000, right: 1080 }]);
    // A button under the bottom corner moves it to the top; under both, it waits.
    expect(cornerPlace(bottom, top, got)).toBe("top");
    expect(cornerPlace(bottom, top, [...got, { top: 60, bottom: 90, left: 1100, right: 1200 }])).toBe("off");
    // A terminal filling the screen with the keyboard in it still gets the card.
    const full = { top: 0, bottom: 800, left: 0, right: 1280 };
    expect(cornerPlace(bottom, top, controlBoxes([bottom, top], docOf(() => [term])), full)).toBe("top");
    for (const c of ["button", "a[href]", "input", '[role="button"]', '[role="tab"]']) expect(PAGE_CONTROL).toContain(c);
  });

  it("the card is placed with the page's controls in what it avoids, its top place under both top bars", () => {
    const css = code("components/decisions/CornerCard.css");
    expect(css).toContain("top: calc(var(--upper-bar-h) + var(--lower-bar-h) + var(--s3));");
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('const high = bar("--upper-bar-h", 38) + bar("--lower-bar-h", 34) + 12;');
    // The line being typed in the pane with the keyboard is avoided too
    // (cornerStays.test), and that pane's own text does not keep it off.
    // Home's field and the newer half of that pane's terminal too
    // (cornerKeepsClear.test).
    expect(src).toContain("const edit = [...editedBoxes().map((b) => b.getBoundingClientRect()), ...keepClearBoxes(), ...(band ? [band] : []), ...(screen ? [newerHalf(screen)] : [])];");
    expect(src).toContain("const controls = controlBoxes([bottomBox, topBox]);");
    expect(src).toContain("const read = readBoxes([bottomBox, topBox], probe);");
    expect(src).toContain("const cover = [...controls, ...outsidePane(read, termBox(kp))];");
    expect(src).toContain("onPage: (c) => askOnPage(c)");
  });
});

// --------------------------------------------------------------------------- //
// Newcomer judge 9, finding 8: never over text or a button the person needs;
// no free corner folds it to one line, and it still takes no key until you go
// to it (SPEC §6.6.1)
// --------------------------------------------------------------------------- //
describe("clear of what is read, folded to one line when no corner is free", async () => {
  const { cornerSpot, readBoxes, CORNER_LINE_PX, READ_STEP_X, READ_STEP_Y } = await import("../components/decisions/CornerCard");
  const whole = { bottom: { top: 560, bottom: 760, left: 890, right: 1270 }, top: { top: 84, bottom: 284, left: 890, right: 1270 } };
  const line = { bottom: { top: 760 - CORNER_LINE_PX, bottom: 760, left: 890, right: 1270 }, top: { top: 84, bottom: 84 + CORNER_LINE_PX, left: 890, right: 1270 } };

  it("text under a corner counts like a button: the whole card goes to the free one", () => {
    const choices = { top: 640, bottom: 700, left: 870, right: 1100 }; // a pane's answer choices (40-fleet)
    expect(cornerSpot(whole, line, [], [choices])).toEqual({ place: "top", fold: false });
    expect(cornerSpot(whole, line, [], [])).toEqual({ place: "bottom", fold: false });
  });

  it("with text under both corners it folds to one line where that line covers nothing", () => {
    const low = { top: 600, bottom: 700, left: 900, right: 1200 }; // "What it does" (121-dark-1024-routes)
    const high = { top: 130, bottom: 200, left: 900, right: 1200 };
    expect(cornerSpot(whole, line, [], [low, high])).toEqual({ place: "bottom", fold: true });
    // the bottom line over text too: the top line
    const lowLine = { top: 730, bottom: 750, left: 900, right: 1200 };
    expect(cornerSpot(whole, line, [], [low, high, lowLine])).toEqual({ place: "top", fold: true });
    // everything covered: not shown — never over a control or the line
    // being typed (tune-up 1.35); the count and the bell still say it
    const all = { top: 0, bottom: 800, left: 0, right: 1280 };
    expect(cornerSpot(whole, line, [], [all])).toEqual({ place: "off", fold: false });
    // only a panel being edited under both keeps it off
    expect(cornerSpot(whole, line, [all], [])).toEqual({ place: "off", fold: false });
  });

  it("at 200 % the line a little shorter: a narrow line where the full one would clip the end of a line of text (CI 623)", async () => {
    const { CORNER_SLIM_LINE_PX } = await import("../components/decisions/CornerCard");
    const slim = {
      bottom: { ...line.bottom, left: 1270 - CORNER_SLIM_LINE_PX },
      top: { ...line.top, left: 1270 - CORNER_SLIM_LINE_PX },
    };
    const low = { top: 600, bottom: 700, left: 900, right: 1200 };
    const high = { top: 90, bottom: 200, left: 880, right: 1270 }; // the pane's head, top right
    const status = { top: 735, bottom: 752, left: 300, right: 920 }; // a terminal's last line
    expect(cornerSpot(whole, line, [], [low, high, status])).toEqual({ place: "off", fold: false });
    expect(cornerSpot(whole, line, [], [low, high, status], null, slim)).toEqual({ place: "bottom", fold: true, narrow: true });
    // still never over a control: covered there too, it stays off
    const all = { top: 0, bottom: 800, left: 0, right: 1280 };
    expect(cornerSpot(whole, line, [], [all], null, slim)).toEqual({ place: "off", fold: false });
  });

  it("a terminal row drawn only of box lines (the rule over an input box) is not text being read", async () => {
    const { onlyRules } = await import("../components/decisions/CornerCard");
    expect(onlyRules("────────────────────────")).toBe(true);
    expect(onlyRules("  ╭──────╮  ")).toBe(true);
    expect(onlyRules("│ > fix the tests │")).toBe(false);
    expect(onlyRules("manual mode on · esc to interrupt")).toBe(false);
    expect(code("components/decisions/CornerCard.tsx")).toMatch(/if \(onlyRules\(row\.textContent \|\| ""\)\) return null;/);
  });

  it("the narrow line is drawn narrow, and the whole card's width is remembered for the next look", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain('data-narrow={fold && spot.narrow ? "true" : undefined}');
    expect(src).toMatch(/if \(!folded\) \{[\s\S]{0,80}wholeW\.current = r\.width;/);
    const css = code("components/decisions/CornerCard.css");
    expect(css).toMatch(/\.corner-card\[data-fold="true"\]\[data-narrow="true"\] \{\s*width: var\(--corner-slim-line\)/);
    // its two buttons stay whole: the "asks you · when" words give way, never Answer or ✕
    expect(css).toMatch(/\.corner-card\[data-narrow="true"\] \.corner-when \{\s*display: none;/);
    expect(css).toMatch(/\.corner-card\[data-narrow="true"\] \.corner-head > \.btn \{\s*flex: none;/);
  });

  it("looks under the corners point by point, a blank terminal line is not text", () => {
    const seen: [number, number][] = [];
    const words = { top: 600, bottom: 616, left: 900, right: 1000 };
    const got = readBoxes([whole.bottom], (x, y) => {
      seen.push([x, y]);
      return x >= words.left && x <= words.right && y >= words.top && y <= words.bottom ? words : null;
    });
    expect(got).toEqual([words]);
    // a grid over the whole corner, never a point twice inside a box found
    expect(seen.length).toBeLessThanOrEqual(Math.ceil(380 / READ_STEP_X) * Math.ceil(200 / READ_STEP_Y));
    expect(seen.length).toBeGreaterThan(100);
  });

  it("the folded card shows one line and unfolds only when you go to it (no key before)", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toContain("const folded = spot.fold && !armed;");
    expect(src).toContain('data-fold={fold ? "true" : undefined}');
    // folded: who asks and Answer, never a question cut on one line
    expect(src).not.toContain("asks you: {card.headline}");
    expect(src).toContain("{fold && answerBtn}");
    // a folded card's Yes and No are not drawn: Y and N reach nothing
    expect(src).toContain('{!fold && (\n        <div className="corner-buttons">');
    // a terminal's lines take no pointer: the line at that height is read, as far as its last letter
    expect(src).toContain('const term = under.closest(".xterm");');
    expect(src).toContain("if (term) return termTextAt(doc, term, x, y);");
    expect(src).toContain('term.querySelectorAll<HTMLElement>(".xterm-rows > div")');
    expect(src).toContain("return x <= end ? { top: r.top, bottom: r.bottom, left: r.left, right: end } : null;");
    // the text probe skips the card and its corner neighbours, and a terminal's hidden field
    expect(src).toContain('const NOT_THE_PAGE = ".corner-card, .corner-stack, .ui-toasts, .xterm-helpers";');
    const css = code("components/decisions/CornerCard.css");
    expect(css).toContain('.corner-card[data-fold="true"] {');
  });
});

describe("tune-up 1.35: small and out of the way", () => {
  it("the question whole in three lines, else whole sentences and Read it", () => {
    expect(cornerQuestion("Which database should the dashboard stats use?")).toEqual({ text: "Which database should the dashboard stats use?", fits: true });
    const long = "Paused before “Push”: you asked it to stop there. To push, add a remote in acme-api (git remote add origin <its address>), then run it again.";
    const q = cornerQuestion(long);
    expect(q.fits).toBe(false);
    expect(q.text).toBe("Paused before “Push”: you asked it to stop there.");
    expect(q.text).not.toContain("…");
    // Not one whole sentence fits: it says so, never a cut sentence.
    expect(cornerQuestion("word ".repeat(60))).toEqual({ text: CORNER_LONG, fits: false });
  });
  it("Yes and No only for a plain pair that is safe from here", () => {
    const plainOver = { kind: "device_takes", yes: { label: "Yes", effect: "", op: "yes" }, no: { label: "No", effect: "", op: "no" } };
    const plain = card(plainOver);
    const like = (over: Over) => card({ ...plainOver, ...over });
    expect(cornerPair(plain, true)).toBe(true);
    expect(cornerPair(plain, false)).toBe(false);
    expect(cornerPair(card(), true)).toBe(false); // its No needs a why
    expect(cornerPair(like({ yes: { ...plainOver.yes, outward: true } }), true)).toBe(false);
    expect(cornerPair(like({ yes: { ...plainOver.yes, careful: true } }), true)).toBe(false);
    expect(cornerPair(like({ trust: { hash: "h" } }), true)).toBe(false);
    expect(cornerPair(like({ kind: "choice" }), true)).toBe(false);
    expect(cornerPair(like({ yes: { ...plainOver.yes, label: "Yes, move every session to mac-mini now" } }), true)).toBe(false);
  });
  it("about 340 px, the question never clamped", () => {
    const css = code("components/decisions/CornerCard.css");
    expect(css).toMatch(/\.corner-card,\s*\.corner-card\[data-size="small"\] \{\s*width: 340px;/);
    expect(css).toMatch(/-webkit-line-clamp: none;/);
  });
});

describe("the folded line stays inside the card", () => {
  it("'asks you · when' gives way; THE count, Answer and Later are never pushed past the card's edge", () => {
    const css = code("components/decisions/CornerCard.css");
    const card = /^\.corner-card \{([^}]*)\}/m.exec(css)?.[1] || "";
    expect(card).toContain("grid-template-columns: minmax(0, 1fr);");
    const when = /^\.corner-when \{([^}]*)\}/m.exec(css)?.[1] || "";
    expect(when).toContain("min-width: 0;");
    expect(when).toContain("overflow: hidden;");
    expect(when).toContain("text-overflow: ellipsis;");
    // The buttons on that line do not give way.
    expect(css).toMatch(/\.corner-card\[data-fold="true"\] \.corner-need \{\s*white-space: nowrap;/);
  });
});
