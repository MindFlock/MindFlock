/** The corner card stays out of the way (judge 3, N3): its hint line shows
 * once per person, then never again; a card put away with Later doesn't come
 * back for the same ask, after a reload too; under 1200 px it is the small
 * one; and it never covers a panel being edited (a route's settings). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

// This person saw the hint on another device: the synced list says so.
const STORE = new Map<string, string>([["mf_tours_seen", JSON.stringify(["corner-hint"])]]);
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (STORE.has(k) ? STORE.get(k)! : null),
  setItem: (k: string, v: string) => void STORE.set(k, String(v)),
  removeItem: (k: string) => void STORE.delete(k),
  clear: () => STORE.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const LIST = { current: null as unknown };
vi.mock("../lib/oneList", async (orig) => ({
  ...((await orig()) as object),
  useOneList: () => LIST.current,
  useOneCount: () => ({ count: 3 }),
}));
vi.mock("../lib/ask", async (orig) => ({ ...((await orig()) as object), useAskPopup: () => true }));
vi.mock("../lib/prefsSync", async (orig) => ({ ...((await orig()) as object), prefsPulled: () => true }));

const { CornerCard, CORNER_FOOT, CORNER_HINT_SEEN, CORNER_READ, CORNER_SMALL_PX, SMALL_HEAD_CHARS, SMALL_LOOK_CHARS, cornerHint, cornerKey, cornerPlace, editedBoxes, keyboardPane, laterWith, smallFace } = await import("../components/decisions/CornerCard");

const ask = (id = "permission-aaa") => ({
  id,
  kind: "permission",
  band: "blocked",
  ref: "session:api-auth",
  session: { title: "api-auth", agent: "claude" },
  since: Date.now() / 1000 - 120,
  headline: "Wants to run: npm test",
  look_at: { text: "npm test" },
  yes: { label: "Sure, just this once", effect: "Answers Yes, this once", op: "yes", outward: false, careful: false },
  no: { label: "No thanks…", effect: "The agent gets your why", op: "no", note_required: true },
  extras: [],
});

describe("the hint line: once per person", () => {
  it("shows for someone who never saw it, stays on the card it first showed on, and never shows again", () => {
    expect(cornerHint([], "", "a")).toBe(true);
    expect(cornerHint([CORNER_HINT_SEEN], "a", "a")).toBe(true);
    expect(cornerHint([CORNER_HINT_SEEN], "a", "b")).toBe(false);
    expect(cornerHint([CORNER_HINT_SEEN], "", "b")).toBe(false);
  });
  it("counts as seen only once its card stayed on screen a while, not a card that showed for a moment", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/export const CORNER_HINT_MS = 2000;/);
    // Going to it, answering it or putting it away (Later) reads it at once.
    expect(src.match(/readHint\(\);/g)?.length).toBe(3);
    expect(src).toMatch(/const arm = \(\) => \{\s*if \(armed \|\| !root\.current\) return;\s*readHint\(\);/);
    expect(src).toMatch(/const putAway = \(\) => \{\s*readHint\(\);/);
    // and never while it is folded to one line (judge 9, finding 8): no hint shows there
    expect(src).toMatch(/if \(!hint \|\| !id \|\| off \|\| folded\) return;\s*const t = setTimeout\(\(\) => \{\s*hintCard = id;\s*markHintSeen\(\);\s*\}, CORNER_HINT_MS\);\s*return \(\) => clearTimeout\(t\);/);
  });
  it("waits for this page's synced prefs: a hint seen on another page never shows again (cornerCard.test renders it)", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/const \[pulled, setPulled\] = useState\(prefsPulled\);[\s\S]{0,120}firstPrefsPull\.then\(\(\) => live && setPulled\(true\)\)/);
    expect(src).toMatch(/const hint = pulled && !!card && !small && cornerHint\(/);
  });
  it("is kept in the synced tours_seen list, so another device knows too", () => {
    expect(code("components/decisions/CornerCard.tsx")).toMatch(/localStorage\.setItem\("mf_tours_seen"[\s\S]{0,80}notePrefWrite\("mf_tours_seen"\)/);
  });
  it("a person who has seen it, on any device, gets the card without it (cornerCard.test: one who hasn't gets it)", () => {
    LIST.current = { count: 1, counts: {}, groups: [], head: "", parts: "", cards: [ask("permission-new")] };
    const h = renderToStaticMarkup(createElement(CornerCard));
    expect(h).toContain("Wants to run: npm test");
    expect(h).not.toContain(CORNER_FOOT);
    expect(h).not.toContain("corner-foot\"><span></span></div>");
  });
});

describe("Later: the same ask doesn't come back", () => {
  beforeEach(() => STORE.clear());
  it("keeps the ids, newest last, at most 200", () => {
    expect(laterWith(["a", "b"], "a")).toEqual(["b", "a"]);
    const many = Array.from({ length: 200 }, (_, i) => "x" + i);
    const next = laterWith(many, "new");
    expect(next).toHaveLength(200);
    expect(next[0]).toBe("x1");
    expect(next.at(-1)).toBe("new");
  });
  it("is kept past a reload, and read when the page loads", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/const putOff = new Set<string>\(loadLater\(\)\)/);
    expect(src).toMatch(/localStorage\.setItem\(LATER_KEY/);
    expect(src).toMatch(/const putAway = \(\) => \{\s*readHint\(\);\s*putAwayId\(card\.id\)/);
  });
});

describe("under 1200 px it is the small one", () => {
  it("is the same compact card at every width now (tune-up 1.35): no plan, no look-at line, no hint", () => {
    expect(CORNER_SMALL_PX).toBe(1200);
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/window\.innerWidth < CORNER_SMALL_PX/);
    expect(src).toMatch(/data-size=\{small \? "small" : undefined\}/);
    expect(src).not.toMatch(/<PlanBlock/);
    expect(src).not.toMatch(/className="corner-look"/);
    expect(src).not.toMatch(/className="corner-foot"/);
    expect(src).toMatch(/const hint = pulled && !!card && !small && cornerHint/);
  });
});

describe("the small card never offers a Yes for what it can't show (judge 3)", () => {
  const card = (over: Record<string, unknown> = {}) => ({ kind: "permission", headline: "Wants to run a command", look_at: { text: "npm test", kind: "command" as const }, plan: null, ...over });
  it("keeps the look-at line when the headline doesn't show it", () => {
    expect(smallFace(card())).toEqual({ look: "It wants to run: npm test", read: false });
  });
  it("drops it when the headline already says all of it", () => {
    expect(smallFace(card({ headline: "Wants to run: npm test" }))).toEqual({ look: "", read: false });
    expect(smallFace(card({ headline: "“Push” failed: the remote refused the push.", look_at: { text: "the remote refused the push" } }))).toEqual({ look: "", read: false });
    expect(smallFace(card({ look_at: null }))).toEqual({ look: "", read: false });
  });
  it("a long command: not shown by the headline, too long for two lines: Read it", () => {
    const long = "npm run build && npm test -- --coverage --reporter=verbose && ./scripts/deploy.sh staging";
    expect(long.length).toBeGreaterThan(SMALL_LOOK_CHARS);
    expect(smallFace(card({ headline: "Wants to run: " + long, look_at: { text: long, kind: "command" } }))).toEqual({ look: "", read: true });
    expect(smallFace(card({ look_at: { text: long, kind: "command" } }))).toEqual({ look: "", read: true });
  });
  it("a cut headline: Read it, even when it holds the look-at text", () => {
    const head = "Wants to change services/search/limits.py, services/search/index.py and three more files";
    expect(head.length).toBeGreaterThan(SMALL_HEAD_CHARS);
    expect(smallFace(card({ headline: head, look_at: null }))).toEqual({ look: "", read: true });
  });
  it("a plan: Read it", () => {
    expect(smallFace(card({ kind: "plan", headline: "Wants to start on this plan", plan: { steps: [] }, look_at: null }))).toEqual({ look: "", read: true });
  });
  it("Read it stands in place of Yes, and Y does the same: it opens the card on Needs you", () => {
    expect(CORNER_READ).toBe("Read it");
    const yes = { yes: { label: "Yes", effect: "", op: "yes" }, no: { label: "No", effect: "", op: "no" }, extras: [] };
    expect(cornerKey({ key: "y" }, yes, true, true)).toEqual({ act: "read" });
    expect(cornerKey({ key: "Y", shiftKey: true }, yes, true, true)).toEqual({ act: "read" });
    expect(cornerKey({ key: "y" }, yes, true, false)).toEqual({ act: "yes" });
    expect(cornerKey({ key: "n" }, yes, true, true)).toEqual({ act: "no" });
    const src = code("components/decisions/CornerCard.tsx");
    // No plain pair here: Y opens the card (Answer, or Read it), N does nothing.
    expect(src).toMatch(/cornerKey\(e, pair \|\| keysPair \? card : \{ \.\.\.card, no: null, yes: card\.yes \|\| \{ label: CORNER_ANSWER, effect: "", op: "open" \} \}, armed, !pair && !keysPair\)/);
    expect(src).toMatch(/if \(a\.act === "read"\) return openCard\(\);/);
    expect(src).toMatch(/onClick=\{openCard\}>\s*\{q\.fits \? CORNER_ANSWER : CORNER_READ\}/);
    expect(src).toMatch(/\{pair && yes && \(/);
  });
});

describe("an invisible card is never armed", () => {
  it("with data-place off, Alt+A does not arm it and does not go to it", () => {
    const src = code("components/decisions/CornerCard.tsx");
    expect(src).toMatch(/const off = place === "off";/);
    expect(src).toMatch(/cornerCard\.set\(!!id && !off\)/);
    expect(src).toMatch(/if \(!isGoToAsk\(e\) \|\| useUi\.getState\(\)\.openDialog \|\| off\) return;/);
  });
});

describe("never over a panel being edited", () => {
  const box = (top: number, bottom: number, left = 900, right = 1280) => ({ top, bottom, left, right });
  const bottom = box(600, 760);
  const top = box(48, 208);
  it("bottom right when free, top right when the bottom is taken, else not shown", () => {
    expect(cornerPlace(bottom, top, [])).toBe("bottom");
    expect(cornerPlace(bottom, top, [box(500, 800)])).toBe("top");
    expect(cornerPlace(bottom, top, [box(0, 800)])).toBe("off");
    expect(cornerPlace(bottom, top, [box(0, 800, 0, 500)])).toBe("bottom");
  });
  it("the pane that has the keyboard only moves it: over a pane filling the screen it goes to the top, never off", () => {
    const full = box(0, 800, 0, 1280);
    expect(cornerPlace(bottom, top, [], full)).toBe("top");
    expect(cornerPlace(bottom, top, [], box(500, 800))).toBe("top");
    expect(cornerPlace(bottom, top, [], box(0, 300))).toBe("bottom");
    expect(cornerPlace(bottom, top, [box(0, 300)], full)).toBe("bottom");
    expect(cornerPlace(bottom, top, [box(0, 800)], full)).toBe("off");
  });

  type El = { matches(s: string): boolean; closest(s: string): El | null; name: string };
  const el = (name: string, is: string[], up: Record<string, El | null> = {}): El => ({
    name,
    matches: (s) => s.split(",").some((x) => is.includes(x.trim())),
    closest: (s) => {
      for (const x of s.split(",").map((y) => y.trim())) if (x in up) return up[x];
      return null;
    },
  });
  const doc = (active: El | null, open: El[] = []) =>
    ({ activeElement: active, body: { name: "body" }, querySelectorAll: () => open }) as unknown as Document;
  const names = (d: Document) => editedBoxes(d).map((e) => (e as unknown as El).name);

  it("a route's stop opened for its settings, even with the keyboard elsewhere", () => {
    expect(names(doc(null, [el("re-open", [])]))).toEqual(["re-open"]);
  });
  it("the panel of a field being typed in, and the pane that has the keyboard", () => {
    const side = el("rs-side", []);
    expect(names(doc(el("input", ["input"], { ".rs-side": side })))).toEqual(["rs-side"]);
    expect(names(doc(el("textarea", ["textarea"])))).toEqual(["textarea"]);
    const pane = el("pane", []);
    const term = el("term", []);
    // A pane's terminal is no panel being edited: it is the keyboard pane.
    expect(names(doc(el("xterm", ["textarea"], { ".pane": pane, ".xterm": term })))).toEqual([]);
    expect((keyboardPane(doc(el("xterm", ["textarea"], { ".pane": pane, ".xterm": term }))) as unknown as El).name).toBe("pane");
    // Home open large is a pane too, but its field is a field being typed in
    // (owner's laptop, update 2: the card stayed off under Home).
    expect(names(doc(el("home-input", ["textarea"], { ".pane": el("home-over", []) })))).toEqual(["home-input"]);
    expect(keyboardPane(doc(el("input", ["input"])))).toBe(null);
  });
  it("not a button that has focus, nor the corner card itself", () => {
    expect(names(doc(el("button", ["button"])))).toEqual([]);
    expect(names(doc(el("input", ["input"], { ".corner-card": el("corner", []) })))).toEqual([]);
  });
  it("draws nothing over it: hidden, not clickable", () => {
    expect(code("components/decisions/CornerCard.css")).toMatch(/\.corner-card\[data-place="off"\] \{\s*visibility: hidden;\s*pointer-events: none;/);
  });
});
