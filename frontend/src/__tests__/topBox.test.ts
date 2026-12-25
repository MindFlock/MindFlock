/** The top box (T-020, SPEC §5.6): what its list shows for what is typed,
 * where each thought goes before it goes, the trail after Enter, its keys
 * the platform's way, and its markup. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const T = await import("../components/omnibox/thoughts");
const M = await import("../components/omnibox/omniModel");
const K = await import("../components/omnibox/platformKeys");
const D = await import("../components/omnibox/dispatchTrail");
const { piecesNow } = await import("../components/omnibox/usePlacements");
const { useUi } = await import("../state/store");
const { TopBox, TopBoxField } = await import("../components/omnibox/TopBox");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

import type { RoutePick } from "../components/omnibox/placer";

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in (after the store has loaded).
(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};


const pick = (over: Partial<RoutePick>): RoutePick => ({
  target: null,
  targets: [],
  new: false,
  confidence: "low",
  reason: "",
  choices: [],
  how: "none",
  text: "",
  repo: null,
  ...over,
});

const SESSIONS = ["csv-export", "api-auth", "flaky-ci"];

// --------------------------------------------------------------------------- //

describe("splitting what was written into thoughts", () => {
  it("the prototype's example is six thoughts", () => {
    const t = T.splitThoughts(M.EXAMPLE_TEXT);
    expect(t).toHaveLength(6);
    expect(t[0]).toBe("the csv export should also handle refunds, the amounts were off in its test.");
    // A leading "and" is not part of the thought.
    expect(t[4]).toBe("eventually dark mode for the invoice pdf.");
    expect(t[5]).toBe("every friday morning, update the dependencies");
  });

  it("a line is a thought too; empty pieces are dropped", () => {
    expect(T.splitThoughts("fix the login\n\nadd a test")).toEqual(["fix the login", "add a test"]);
    expect(T.splitThoughts("  ")).toEqual([]);
    expect(T.splitThoughts("version 1.2 is out")).toEqual(["version 1.2 is out"]);
  });
});

describe("where a thought goes before the router is asked", () => {
  it("a named session takes it, the addressing taken off", () => {
    const p = T.placeByCue("tell api-auth to make the reset tokens last 15 minutes, not 30.", SESSIONS)!;
    expect(p.to).toMatchObject({ kind: "session", title: "api-auth", how: "name", confidence: "high" });
    expect(p.text).toBe("Make the reset tokens last 15 minutes, not 30.");
    expect(T.placeByCue("api-auth: bump the timeout", SESSIONS)!.text).toBe("Bump the timeout");
    // Part of a longer word is not a name.
    expect(T.namedSession("the api-auth-v2 branch", SESSIONS)).toBeNull();
  });

  it("\"eventually\" is an idea", () => {
    expect(T.placeByCue("and eventually dark mode for the invoice pdf.", SESSIONS)!.to).toMatchObject({ kind: "idea" });
    expect(T.isIdeaCue("someday a dark theme")).toBe(true);
    expect(T.isIdeaCue("fix the login")).toBe(false);
  });

  it("\"every Friday morning\" is a schedule, at 9:00, the cue taken off the task", () => {
    const p = T.placeByCue("every friday morning, update the dependencies", SESSIONS)!;
    expect(p.to).toMatchObject({ kind: "schedule", when: "Fridays at 9:00", schedule: { cron: "0 9 * * 5" }, prompt: "Update the dependencies" });
    expect(T.scheduleCue("every weekday at 8 run the smoke tests")).toMatchObject({ schedule: { at: "08:00", days: "weekdays" }, when: "Every weekday at 8:00" });
    expect(T.scheduleCue("every night rebuild the index")).toMatchObject({ schedule: { at: "21:00", days: "daily" } });
    expect(T.scheduleCue("on Fridays at 5pm send the report")).toMatchObject({ schedule: { cron: "0 17 * * 5" } });
    // "on Monday" is a date, not a schedule.
    expect(T.scheduleCue("ship it on Monday")).toBeNull();
  });

  it("anything else is for the router", () => {
    expect(T.placeByCue("can someone look at why the date picker test flakes in safari too.", SESSIONS)).toBeNull();
  });
});

describe("the router's answer as a place", () => {
  const t = "the csv export should also handle refunds";
  it("a sure session takes it", () => {
    const p = T.placeFromPick(t, pick({ target: "csv-export", confidence: "high", how: "words" }));
    expect(p.to).toMatchObject({ kind: "session", title: "csv-export" });
    expect(p.to && T.placeWords(p.to)).toBe("csv-export");
  });

  it("nothing running fits: a new session, where the router would start it", () => {
    const p = T.placeFromPick(t, pick({ new: true, repo: { kind: "repo", path: "/w/acme", name: "acme-api", why: "" } }));
    expect(p.to).toMatchObject({ kind: "new", repoPath: "/w/acme" });
    expect(p.to && T.placeWords(p.to)).toBe("New session · in acme-api");
  });

  it("an unsure pick is held with its two best places, the likeliest first", () => {
    const p = T.placeFromPick(t, pick({ target: "csv-export", choices: ["api-auth", "flaky-ci"], reason: "Two sessions are close" }));
    expect(p.to).toBeNull();
    expect(p.choices.map(T.choiceWords)).toEqual(["Send to csv-export", "Send to api-auth"]);
    const lone = T.placeFromPick(t, pick({ target: "csv-export" }));
    expect(lone.choices.map(T.choiceWords)).toEqual(["Send to csv-export", "New session"]);
    const none = T.placeFromPick(t, pick({}));
    expect(none.choices.map(T.choiceWords)).toEqual(["New session", "Save as an idea"]);
  });

  it("the six thoughts: three to sessions, one new session, an idea, a schedule — and an unsure one held", () => {
    const thoughts = T.splitThoughts(M.EXAMPLE_TEXT);
    const picks = new Map<string, RoutePick>([
      [thoughts[0], pick({ target: "csv-export", confidence: "high", how: "words" })],
      [thoughts[2], pick({ target: "flaky-ci", confidence: "high", how: "model" })],
      [thoughts[3], pick({ new: true })],
    ]);
    const pieces = piecesNow(thoughts, SESSIONS, picks);
    expect(pieces.map((p) => p.to?.kind ?? "held")).toEqual(["session", "session", "session", "new", "idea", "schedule"]);
    // The router unsure about one: it is held until you pick.
    picks.set(thoughts[0], pick({ target: "csv-export", choices: ["flaky-ci"] }));
    const held = piecesNow(thoughts, SESSIONS, picks);
    expect(held.filter((p) => !p.to)).toHaveLength(1);
    expect(T.sendAllWords(held.length)).toBe("Send all 6 thoughts");
  });

  it("a thought still without an answer at Enter is held, never guessed", () => {
    const p = T.heldAsIs(T.waitingPiece("fix it"));
    expect(p.to).toBeNull();
    expect(p.choices.map(T.choiceWords)).toEqual(["New session", "Save as an idea"]);
  });
});

// --------------------------------------------------------------------------- //

describe("which list the box shows", () => {
  const rows = [
    { name: "api-auth", title: "api-auth" },
    { name: "Fix login", title: "sc-12" },
  ];
  it("empty, a session's exact name, one thought, several", () => {
    expect(M.boxMode("", rows)).toBe("empty");
    expect(M.boxMode("  api-auth ", rows)).toBe("name");
    expect(M.boxMode("fix login", rows)).toBe("name"); // the name its row shows
    expect(M.boxMode("api", rows)).toBe("one");
    expect(M.boxMode("fix the login. add a test.", rows)).toBe("many");
  });

  it("a short search may lead with its match; a task never does", () => {
    expect(M.looksLikeFind("budget")).toBe(true);
    expect(M.looksLikeFind("api auth")).toBe(true);
    expect(M.looksLikeFind("make the tokens last longer")).toBe(false);
    expect(M.looksLikeFind("fix it.")).toBe(false);
    expect(M.commandHolds("settings", "Open Settings")).toBe(true);
    expect(M.commandHolds("stg", "Open Settings")).toBe(false); // spread-out letters never lead
  });

  it("a Settings row reads Settings › screen · control", () => {
    expect(M.settingsRowLabel("General → Per-session budget")).toBe("Settings › General · Per-session budget");
    expect(M.settingsRowLabel("Notifications")).toBe("Settings › Notifications");
  });

  it("\"budget\" finds the per-session budget first", async () => {
    const { searchSettings } = await import("../components/palette/settingsSearch");
    const top = searchSettings("budget", 1)[0];
    // Its home is Accounts & limits' Spending card (SPEC §9.3, T-061).
    expect(top.label).toBe("Accounts & limits → Per-session budget");
    expect(top.key).toBe("spending");
    expect(top.anchor).toBe("#accounts-session-budget");
    expect(code("components/settings/screens/Spending.tsx")).toMatch(/id="accounts-session-budget"\s+group="general"\s+field="session_budget_usd"/);
  });

  it("the footer follows the state, keys the platform's way", () => {
    expect(M.footerWords("list", false)).toBe("↑↓ move · Enter open · Tab destinations · Esc close");
    expect(M.footerWords("many", false)).toBe("Enter sends all · Tab sends it to one place instead · Shift+Enter new line · Esc close");
    expect(M.footerWords("many", true)).toBe("Enter sends all · Tab sends it to one place instead · ⇧Enter new line · Esc close");
    expect(M.footerWords("sent", false)).toBe("Esc closes · each session's tile shows “You sent: …”");
  });

  it("the field grows to five lines", () => {
    expect(M.fieldRows("")).toBe(1);
    expect(M.fieldRows("a\nb\nc")).toBe(3);
    expect(M.fieldRows("x".repeat(1000))).toBe(M.MAX_LINES);
  });
});

describe("keys the platform's way (OD-62)", () => {
  it("on macOS: ⌘ ⌥ ⇧, and the box's Ctrl+Space is ⌘K", () => {
    expect(K.platformKey("Ctrl+Space", true)).toBe("⌘K");
    expect(K.platformKey("Ctrl Space", true)).toBe("⌘K");
    expect(K.platformKey("Alt+N", true)).toBe("⌥N");
    expect(K.platformKey("Ctrl+Shift+T", true)).toBe("⌘⇧T");
    expect(K.platformKey("Shift+Enter", true)).toBe("⇧Enter");
    expect(K.platformKey("?", true)).toBe("?");
    expect(K.topBoxKey(true)).toBe("⌘K");
  });

  it("elsewhere: as written", () => {
    expect(K.platformKey("Ctrl+Space", false)).toBe("Ctrl+Space");
    expect(K.platformKeys("Shift+Enter new line", false)).toBe("Shift+Enter new line");
    expect(K.topBoxKey(false)).toBe("Ctrl Space");
  });

  it("a sentence's keys, and nothing else in it", () => {
    expect(K.platformKeys("Alt+P opens it; Ctrl+Shift+K then a letter", true)).toBe("⌥P opens it; ⌘⇧K then a letter");
  });

  it("the keymap: Ctrl+Space and Alt+P open the box; on a Mac ⌘K does and the chords move to ⌘⇧K", () => {
    const km = code("lib/keymap.ts");
    expect(km).toMatch(/key: " ",\s*mod: "ctrl",\s*aliasOf: "palette",\s*when: \(\) => !onMac\(\),/);
    expect(km).toContain("run: () => (onMac() && !isPopoutWindow() ? _host?.togglePalette() : _enterChord()),");
    expect(km).toContain('{ key: "k", mod: true, shift: true, label: "the ⌘⇧K chord prefix on a Mac", popout: true, when: () => onMac(), run: () => _enterChord() },');
    expect(km).toContain('return (onMac() ? "⌘⇧K " : "Ctrl+K ") + chordKeyFor(id).toUpperCase();');
  });
});

// --------------------------------------------------------------------------- //

describe("the trail after Enter", () => {
  let sent: string[];
  beforeEach(() => {
    vi.useFakeTimers();
    sent = [];
    D.setPieceSender(async (p) => {
      sent.push(p.text);
    });
  });
  afterEach(() => {
    D.setPieceSender(null);
    vi.useRealTimers();
  });

  const session = (title: string): import("../components/omnibox/thoughts").Place => ({ kind: "session", title, how: "words", why: "", confidence: "high" });
  const six = () => [
    { quote: "a", text: "a", to: session("csv-export"), why: "", choices: [] },
    { quote: "b", text: "b", to: session("api-auth"), why: "", choices: [] },
    { quote: "c", text: "c", to: session("flaky-ci"), why: "", choices: [] },
    { quote: "d", text: "d", to: { kind: "new" as const, why: "" }, why: "", choices: [] },
    { quote: "e", text: "e", to: null, why: "unsure", choices: [{ kind: "idea" as const, why: "" }, { kind: "new" as const, why: "" }] },
    { quote: "f", text: "f", to: { kind: "schedule" as const, when: "Fridays at 9:00", schedule: { cron: "0 9 * * 5" }, prompt: "f", why: "" }, why: "", choices: [] },
  ];

  it("says Sent 5 of 6 · 1 needs a place, and sends nothing for five seconds", async () => {
    D.useTrail.getState().dispatch(six());
    const b = D.shownBatch(D.useTrail.getState())!;
    expect(D.trailHead(b.pieces)).toBe("Sent 5 of 6 · 1 needs a place");
    await vi.advanceTimersByTimeAsync(D.GRACE_MS - 100);
    expect(sent).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(sent.sort()).toEqual(["a", "b", "c", "d", "f"]);
    const after = D.shownBatch(D.useTrail.getState())!.pieces;
    expect(after.filter((p) => p.state === "sent")).toHaveLength(5);
    expect(after.find((p) => p.quote === "e")!.state).toBe("held");
  });

  it("Undo inside the wait: the piece reaches nobody; Send it again sends it", async () => {
    D.useTrail.getState().dispatch(six());
    const first = D.shownBatch(D.useTrail.getState())!.pieces[0];
    D.useTrail.getState().undo(first.id);
    expect(D.trailHead(D.shownBatch(D.useTrail.getState())!.pieces)).toBe("Sent 4 of 6 · 1 needs a place");
    await vi.advanceTimersByTimeAsync(D.GRACE_MS + 10);
    expect(sent).not.toContain("a");
    D.useTrail.getState().redo(first.id);
    await vi.advanceTimersByTimeAsync(D.GRACE_MS + 10);
    expect(sent).toContain("a");
  });

  it("a held piece goes where you pick, after its own wait", async () => {
    D.useTrail.getState().dispatch(six());
    const held = D.shownBatch(D.useTrail.getState())!.pieces[4];
    D.useTrail.getState().pick(held.id, { kind: "idea", why: "" });
    expect(D.trailHead(D.shownBatch(D.useTrail.getState())!.pieces)).toBe("Sent 6 of 6");
    await vi.advanceTimersByTimeAsync(D.GRACE_MS + 10);
    expect(sent).toContain("e");
  });

  it("closing the box is not Undo: what waits still goes", async () => {
    D.useTrail.getState().dispatch(six());
    D.useTrail.getState().hide();
    expect(D.shownBatch(D.useTrail.getState())).toBeNull();
    await vi.advanceTimersByTimeAsync(D.GRACE_MS + 10);
    expect(sent).toHaveLength(5);
  });

  it("a piece that fails says so and can try again", async () => {
    D.setPieceSender(async () => {
      throw new Error("the session is gone");
    });
    D.useTrail.getState().dispatch([six()[0]]);
    await vi.advanceTimersByTimeAsync(D.GRACE_MS + 10);
    const p = D.shownBatch(D.useTrail.getState())!.pieces[0];
    expect(p.state).toBe("failed");
    expect(p.error).toBe("the session is gone");
    expect(D.trailHead([p])).toBe("Sent 0 of 1 · 1 didn't go");
  });

  it("a session's piece goes through the router's send and its tile says You sent", () => {
    const src = code("components/omnibox/dispatchTrail.ts");
    expect(src).toContain('await api<{ item?: { status?: string } }>("/api/router/send", {');
    expect(src).toContain("for (const title of [to.title, ...(to.also || [])]) {");
    expect(src).toContain("noteSent(title, p.text);");
    expect(src).toContain('await api("/api/ideas", { json: { text: p.text } });');
  });
});

// --------------------------------------------------------------------------- //

describe("the markup", () => {
  const render = (el: ReturnType<typeof h>) =>
    renderToStaticMarkup(h(QueryClientProvider, { client: new QueryClient() }, el));

  it("the bar's box: the send glyph, the words, the key; a click opens it", () => {
    const html = render(h(TopBoxField, {}));
    expect(html).toContain('id="palette-btn"');
    expect(html).toContain("Tell your agents anything, or find a session…");
    expect(html).toContain("Tell your agents, or search");
    expect(html).toContain("Ctrl Space");
    expect(html).toContain('aria-keyshortcuts="Control+Space"');
  });

  it("open and empty: the hint card with Try an example, and the footer", () => {
    // A server render reads the store's initial state: open it there.
    const initial = useUi.getInitialState() as { openDialog: unknown };
    const was = initial.openDialog;
    initial.openDialog = "palette";
    const host = { togglePalette() {}, toggleShortcuts() {}, cycleWindow() {}, rowAt: () => null, openDoctor() {} };
    let html = "";
    try {
      html = render(h(TopBox, { host }));
    } finally {
      initial.openDialog = was;
    }
    expect(html).toContain('id="palette"');
    expect(html).toContain('role="dialog"');
    expect(html).toContain('id="palette-input"');
    expect(html).toContain('role="combobox"');
    expect(html).toContain("Write as much as you like.");
    expect(html).toContain("Try an example");
    expect(html).toContain("↑↓ move · Enter open · Tab destinations · Esc close");
    // No scrim: the panes stay as they are.
    expect(html).not.toContain('class="modal');
  });

  it("closed: only the past-session dialog's place", () => {
    const host = { togglePalette() {}, toggleShortcuts() {}, cycleWindow() {}, rowAt: () => null, openDoctor() {} };
    expect(render(h(TopBox, { host }))).not.toContain('id="palette"');
  });

  it("the work box sits under the field, its \"Wrong one?\" outside any option", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("<WorkBoxView");
    expect(box).toContain("foot={false}");
    const wb = code("components/work/WorkBox.tsx");
    const option = wb.slice(wb.indexOf('role="option"'), wb.indexOf("</div>", wb.indexOf('role="option"')));
    expect(option).not.toContain("<WrongOne");
    expect(wb).toContain('<span className="wb-wrong-at" style={{ gridRow: grid.rows[sendAt] }}>');
  });
});
