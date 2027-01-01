/** The top box (T-020, SPEC §5.6): what its list shows for what is typed,
 * where each thought goes before it goes, the trail after Enter, its keys
 * the platform's way, and its markup. */

import { createElement as h } from "react";
import { setClock12 } from "../components/work/quickSchedule";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const T = await import("../components/omnibox/thoughts");
const M = await import("../components/omnibox/omniModel");
const K = await import("../lib/platform");
const { piecesNow } = await import("../components/omnibox/usePlacements");
const { useUi } = await import("../state/store");
const { TopBox, TopBoxField } = await import("../components/omnibox/TopBox");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

import type { RoutePick } from "../components/omnibox/placer";
import type { Piece as TPiece, Place as TPlace } from "../components/omnibox/thoughts";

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
    setClock12(true);
    const p = T.placeByCue("every friday morning, update the dependencies", SESSIONS)!;
    expect(p.to).toMatchObject({ kind: "schedule", when: "Fridays at 9:00 AM", schedule: { cron: "0 9 * * 5" }, prompt: "Update the dependencies" });
    expect(T.scheduleCue("every weekday at 8 run the smoke tests")).toMatchObject({ schedule: { at: "08:00", days: "weekdays" }, when: "Every weekday at 8:00 AM" });
    setClock12(null);
    expect(T.scheduleCue("every night rebuild the index")).toMatchObject({ schedule: { at: "21:00", days: "daily" } });
    expect(T.scheduleCue("on Fridays at 5pm send the report")).toMatchObject({ schedule: { cron: "0 17 * * 5" } });
    // "on Monday" is a date, not a schedule.
    expect(T.scheduleCue("ship it on Monday")).toBeNull();
  });

  it("\"tonight\" and \"tomorrow morning\" schedule it once; \"at 9\" alone does not move it", () => {
    const now = new Date(2026, 11, 26, 15, 20);
    expect(T.scheduleCue("Update the dependencies tonight", now)).toMatchObject({ schedule: { once: "2026-12-26T21:00" }, prompt: "Update the dependencies" });
    expect(T.scheduleCue("run the migrations tomorrow morning", now)).toMatchObject({ schedule: { once: "2026-12-27T09:00" }, prompt: "Run the migrations" });
    expect(T.scheduleCue("bump the version at 9", now)).toBeNull();
    expect(T.placeByCue("Update the dependencies tonight", SESSIONS)!.to).toMatchObject({ kind: "schedule", prompt: "Update the dependencies" });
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

  it("shared words with a session that waits on you: a new session, that one offered (judge 5 daily 2)", () => {
    const reason = "billing-export is waiting on you, so this starts a new session (shares: csv, export).";
    const p = T.placeFromPick(t, pick({ target: "billing-export", new: true, confidence: "low", how: "words", reason }));
    expect(p.to).toMatchObject({ kind: "new", why: reason });
    expect(p.choices.map(T.choiceWords)).toEqual(["Send to billing-export"]);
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
    // a part named as its page says it once (judge 9, finding 6)
    expect(M.settingsRowLabel("Updates → Updates")).toBe("Settings › Updates");
    expect(M.settingsRowLabel("Updates → updates → Update now")).toBe("Settings › Updates · Update now");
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
    expect(M.footerWords("list", false)).toBe("↑↓ move · Enter open · Shift+Enter new line · Tab destinations · Esc close");
    expect(M.footerWords("many", false)).toBe("Enter sends each to the session it is about, or starts one · Shift+Enter new line · Tab sends it all to one place · Esc close");
    expect(M.footerWords("many", true)).toBe("Enter sends each to the session it is about, or starts one · ⇧Enter new line · Tab sends it all to one place · Esc close");
    expect(M.footerWords("sent", false)).toBe("Esc closes · Undo stays a few seconds");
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

describe("Enter sends to Home", () => {
  // What happens to the send (Undo, moves, held parts) is Home's leg:
  // dispatch.test.ts; here, the box's side of it.
  it("the whole text goes to POST /api/home/say, kept in the box until the server has it", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("const lines = Object.keys(picks).length ? shown : await piecesForEnter(t, hereNow, shown);");
    expect(box).toContain("await quickSend(t, hereNow, plan.pieces);");
    expect(box).toContain('toast("Couldn\'t send it: " + (err as Error).message);');
    expect(box).toContain("if (many) void send(text);\n      else runRow(active);");
    const q = code("components/home/quickSend.ts");
    expect(q).toContain('homeSay({ text, mode: "auto", here, via: "quick", request_id: newRequestId(), pieces, ...choiceField() })');
    expect(code("components/home/homeSay.ts")).toContain('api<{ entry: HomeEntry }>("/api/home/say", {');
  });
  it("after Enter the box closes on an empty draft: no trail, no panel", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).not.toContain("DispatchTrail");
    expect(box).not.toContain("openDispatch");
    expect(box).not.toContain("RecentlySent");
  });
  it("past 12 thoughts the row says 11 go and the rest waits", async () => {
    const { sendManyWords } = await import("../components/omnibox/TopBox");
    expect(sendManyWords(6)).toBe("Send all 6 thoughts");
    expect(sendManyWords(12)).toBe("Send all 12 thoughts");
    expect(sendManyWords(15)).toBe("Send 11 thoughts; the rest waits for you");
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
    expect(html).toContain("↑↓ move · Enter open · Shift+Enter new line · Tab destinations · Esc close");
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


// --------------------------------------------------------------------------- //
// A request to stop (newcomer judge N1)
// --------------------------------------------------------------------------- //

describe("a request to stop", () => {
  const ROWS = [
    { name: "api-auth", title: "api-auth" },
    { name: "write-tests-delete-button", title: "write-tests-delete-button" },
  ];

  it("stop, stop all, stop everything, pause all, halt: Stop all…", () => {
    for (const t of ["stop", "stop all", "stop everything", "Stop everything!", "pause all", "halt", "please stop all agents", "kill all", "stop all sessions", "freeze everything", "pause the agents"])
      expect(M.stopRequest(t, ROWS), t).toEqual({ kind: "all" });
  });

  it("pause, stop, close with a session's name: that session's command", () => {
    expect(M.stopRequest("pause api-auth", ROWS)).toEqual({ kind: "one", action: "pause", title: "api-auth", name: "api-auth" });
    expect(M.stopRequest("stop api-auth", ROWS)).toMatchObject({ kind: "one", action: "pause" });
    expect(M.stopRequest("close the api-auth session", ROWS)).toMatchObject({ kind: "one", action: "close", title: "api-auth" });
  });

  it("a task that only mentions stopping is a task, for an agent", () => {
    for (const t of ["stop the server when the tests pass", "Update the dependencies and run the tests", "close the modal on escape", "pause ghost", "close", "stopwatch"])
      expect(M.stopRequest(t, ROWS), t).toBeNull();
  });

  it("leads with Stop all…, with Running by itself's own confirm, and never sends or starts", async () => {
    const box = code("components/omnibox/TopBox.tsx");
    // Its section comes first; Dispatch and the four destinations are left out.
    expect(box).toContain('out.push({ id: "stop", label: stopAsk.kind === "all" ? "Stop" : "Session", rows: stopRows(stopAsk, useUi.getState().focused) });');
    expect(box).toContain("if (!guest && !stopAsk && (mode === \"one\" || mode === \"many\")) {");
    expect(box).toContain("const wbText = !guest && !newOn && !stopAsk &&");
    expect(box).toContain("if (stopRequest(t, finderRows())) return;");
    // Enter opens Routes › Running by itself and asks its own Stop all.
    const { stopRows } = await import("../components/omnibox/TopBox");
    const { useStopAllAsk } = await import("../lib/routesPick");
    const { useRoutesTab } = await import("../components/routes/RoutesPage");
    const rows = stopRows({ kind: "all" }, null);
    expect(rows[0]).toMatchObject({ label: "Stop all…", kind: "lead", icon: "stop" });
    const before = useStopAllAsk.getState().asked;
    rows[0].run!();
    expect(useStopAllAsk.getState().asked).toBe(before + 1);
    expect(useRoutesTab.getState().tab).toBe("running");
    expect(useUi.getState().view).toBe("routes");
    // The page answers the ask with its confirm, once its list is read.
    const page = code("components/routes/RunningByItself.tsx");
    expect(page).toContain("const stopAsked = useStopAllAsk((s) => s.asked > s.done);");
    expect(page).toContain("if (parts && parts.total > 0) setAsking(true);");
  });
});

describe("what the colours, icons and dots mean", () => {
  it("colours, icons, legend, what do the dots mean: About this page's legend", () => {
    for (const t of ["colours", "colors", "icons", "legend", "what do the dots mean", "What does this icon mean?", "dots"]) expect(M.asksForLegend(t), t).toBe(true);
    for (const t of ["add a legend to the chart in the reports page please", "fix the dark mode colours on the invoice pdf", "api-auth", ""]) expect(M.asksForLegend(t), t).toBe(false);
  });

  it("its command opens Terminals' About this page, and is found by those words", async () => {
    const { LEGEND_ACTION } = await import("../components/omnibox/TopBox");
    expect(LEGEND_ACTION.label).toBe("What the colours and icons mean");
    for (const w of ["colours", "colors", "icons", "legend", "dots"]) expect(LEGEND_ACTION.keywords, w).toContain(w);
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain('window.location.hash = "#terminals/about";');
    expect(box).toContain('if (!hit && !closedHit && !guest && asksForLegend(text)) lead = { ...fromAction(LEGEND_ACTION, "lead", 0), icon: "help" };');
  });
});

describe("a hint in words keeps its spaces", () => {
  it("in Routes › Saved is words; Alt+N, /, ?, Ctrl+Shift+T are keys", () => {
    for (const k of ["Alt+N", "/", "?", "Ctrl+Shift+T", "Ctrl+B", "Ctrl+K G"]) expect(M.isKeyHint(k), k).toBe(true);
    for (const w of ["in Routes › Saved", "fresh session, task sent", "Alt+O while it shows", "About this page › Terminals", ""]) expect(M.isKeyHint(w), w).toBe(false);
  });
});

describe("the folder picker over the box", () => {
  it("the box steps under the folder picker window while it is open", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("const pickerOpen = !!useFolderPicker();");
    expect(box).toContain('className={"mf-float tbx" + (pickerOpen ? " is-under" : "")}');
    const css = code("components/omnibox/topBox.css");
    const fpw = code("components/FolderPickerWindow.css");
    const under = Number(/\.tbx\.is-under \{\s*z-index: (\d+);/.exec(css)![1]);
    const picker = Number(/\.fpw \{[^}]*z-index: (\d+);/.exec(fpw)![1]);
    expect(under).toBeLessThan(picker);
  });
});

// --------------------------------------------------------------------------- //
// D4: each line's place can be changed before Send; the several-lines words
// --------------------------------------------------------------------------- //
describe("each thought's place, before Send", () => {
  const P = (quote: string, to: TPlace | null = null): TPiece => ({ quote, text: quote, to, why: "", choices: [] });
  const api: TPlace = { kind: "session", title: "api-auth", how: "picked", why: "You picked it", confidence: "" };
  const ci: TPlace = { kind: "session", title: "flaky-ci", how: "picked", why: "You picked it", confidence: "" };
  const idea: TPlace = { kind: "idea", why: "You picked it" };

  it("no line placed by hand: each line goes where it showed; not known yet, the text alone", async () => {
    const TB = await import("../components/omnibox/TopBox");
    const shown = [P("Fix the login.", { ...api, wire: { kind: "session", title: "api-auth", answer: true } }), P("Dark mode")];
    expect(TB.sendPlan("Fix the login.\nDark mode", {}, shown, new Set())).toEqual({
      go: true,
      pieces: [
        { quote: "Fix the login.", to: { kind: "session", title: "api-auth", answer: true } },
        { quote: "Dark mode", held: true },
      ],
    });
    expect(TB.sendPlan("Fix the login.\nDark mode", {}, null, new Set())).toEqual({ go: true, pieces: null });
  });

  it("a line placed by hand: every line goes as the preview showed it, the split kept", async () => {
    const TB = await import("../components/omnibox/TopBox");
    expect(TB.quoteKey("  Dark mode for the  invoice PDF. ")).toBe("dark mode for the invoice pdf");
    const text = "Add a /health endpoint.\nDark mode for the invoice pdf\nTell flaky-ci to retry";
    const keys = TB.lineKeys(T.splitThoughts(text));
    const preview = [P("Add a /health endpoint."), P("Dark mode for the invoice pdf", idea), P("Tell flaky-ci to retry")];
    const plan = TB.sendPlan(text, { [keys[0]]: api }, preview, new Set(keys));
    expect(plan).toEqual({
      go: true,
      pieces: [
        { quote: "Add a /health endpoint.", to: { kind: "session", title: "api-auth" }, picked: true },
        { quote: "Dark mode for the invoice pdf", to: { kind: "idea" } },
        { quote: "Tell flaky-ci to retry", held: true },
      ],
    });
  });

  it("two lines that read the same keep their own picks", async () => {
    const TB = await import("../components/omnibox/TopBox");
    const text = "Pull main.\nPull main.";
    const keys = TB.lineKeys(T.splitThoughts(text));
    expect(keys).toEqual(["pull main#0", "pull main#1"]);
    const plan = TB.sendPlan(text, { [keys[0]]: api, [keys[1]]: ci }, [P("Pull main."), P("Pull main.")], new Set(keys));
    expect(plan.go && plan.pieces!.map((p) => p.to)).toEqual([
      { kind: "session", title: "api-auth" },
      { kind: "session", title: "flaky-ci" },
    ]);
  });

  it("an edit after the pick sends nothing and names the line to check", async () => {
    const TB = await import("../components/omnibox/TopBox");
    const before = "Add a /health endpoint.\nDark mode for the invoice pdf";
    const keys = TB.lineKeys(T.splitThoughts(before));
    const picks = { [keys[0]]: api, [keys[1]]: idea };
    // The picked first line was reworded after the pick.
    const after = "Add a /healthz endpoint.\nDark mode for the invoice pdf";
    const plan = TB.sendPlan(after, picks, [P("Add a /healthz endpoint."), P("Dark mode for the invoice pdf", idea)], new Set(keys));
    expect(plan).toEqual({ go: false, picks: { [keys[1]]: idea }, changed: ["add a /healthz endpoint#0"] });
    // The picked line deleted: nothing to point at, the whole list is to check.
    const gone = TB.sendPlan("Dark mode for the invoice pdf", picks, [P("Dark mode for the invoice pdf")], new Set(keys));
    expect(gone).toEqual({ go: false, picks: { [keys[1]]: idea }, changed: ["*"] });
    // Pressed again after looking: it goes, the kept pick with it.
    const again = TB.sendPlan(after, { [keys[1]]: idea }, [P("Add a /healthz endpoint."), P("Dark mode for the invoice pdf", idea)], new Set(keys));
    expect(again.go && again.pieces!.map((p) => !!p.picked)).toEqual([false, true]);
    expect(TB.LINE_CHANGED).toBe("This line changed: check where it goes");
  });

  it("Change offers a new session, an idea and every running session, the current one checked", async () => {
    const TB = await import("../components/omnibox/TopBox");
    const got: string[] = [];
    const entries = TB.changeEntries(["api-auth", "csv-export"], { kind: "session", title: "csv-export", how: "words", why: "", confidence: "high" }, (p) => got.push(p.kind));
    expect(entries.map((e) => ("label" in e ? e.label : ""))).toEqual(["New session", "Save as an idea", "Send to api-auth", "Send to csv-export"]);
    expect(entries.map((e) => ("checked" in e ? !!e.checked : false))).toEqual([false, false, false, true]);
    (entries[0] as { onSelect(): void }).onSelect();
    expect(got).toEqual(["new"]);
    const src = code("components/omnibox/TopBox.tsx");
    expect(src).toContain("<ChangePlace piece={p} pickKey={keys[i]} sessions={sessions} onPick={onPick} />");
    expect(src).toContain("const plan = sendPlan(t, picks, lines, pickedFrom.current);");
    expect(src).toContain("await quickSend(t, hereNow, plan.pieces);");
    expect(code("components/home/homeSay.ts")).toContain("pieces: b.pieces?.length ? b.pieces : null");
  });

  it("New, the top box and Settings › Keyboard say the same about several lines", async () => {
    const W = await import("../components/dialogs/newSession/startWords");
    expect(W.BOX_HINT).toBe("Shift+Enter adds a line: each line starts its own session. @name at the front sends it to a session that is already running.");
    const keymap = code("lib/keymap.ts");
    expect(keymap).toContain(W.SEVERAL_LINES_NEW);
    expect(keymap).toContain(W.SEVERAL_LINES_TOP);
    expect(code("components/omnibox/TopBox.tsx")).toContain('Enter sends it; with {SEVERAL_LINES_TOP}. {platformKey("Shift+Enter", onMac())} adds a line.');
    expect(M.footerWords("many", false)).toContain("Enter sends each to the session it is about, or starts one");
  });
});

// --------------------------------------------------------------------------- //
// An "@name" that is no session (newcomer judge 4, finding 4)
// --------------------------------------------------------------------------- //
describe("Pick one under Where should your task go?", () => {
  it("moves the highlight to the picked session's row, so Enter sends there", () => {
    // The desktop walk: after a pick, Enter still did what Send it said.
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("wb.viewProps.onPick(picked);");
    expect(box).toContain('setCursor(destAt(DEST_ORDER.indexOf("send")));');
  });
});

describe("an @name that matches nothing", () => {
  const NAMES = ["dark-mode", "api-auth", "flaky-ci"];

  it("is told apart from a session's name and from the server's near miss", () => {
    expect(T.unknownAtName("@zebra fix the header", NAMES, "")).toEqual({ name: "zebra", body: "Fix the header" });
    // Before the server answers, the name alone decides.
    expect(T.unknownAtName("@zebra fix the header", NAMES, undefined)?.name).toBe("zebra");
    // A session's own name, in any case, and several names that all match.
    expect(T.unknownAtName("@API-auth fix the header", NAMES, "")).toBeNull();
    expect(T.unknownAtName("@api-auth @flaky-ci pull main", NAMES, "")).toBeNull();
    // "@dark-mood": the server matched it to dark-mode by name; as today.
    expect(T.unknownAtName("@dark-mood fix the header", NAMES, "name")).toBeNull();
    // No "@" in front: not this.
    expect(T.unknownAtName("fix the header", NAMES, "")).toBeNull();
    expect(T.noSessionCalled("zebra")).toBe("No session called zebra");
  });

  it("leads with No session called zebra, the sessions to pick, then a new session, and Enter starts nothing", async () => {
    const { unknownNameRows, pickOrder } = await import("../components/omnibox/TopBox");
    const sessions = [
      { title: "api-auth", name: "api-auth" },
      { title: "zebra-stripes", name: "zebra-stripes" },
      { title: "flaky-ci", name: "flaky-ci" },
    ];
    const did: string[] = [];
    const rows = unknownNameRows({ name: "zebra", body: "Fix the header" }, sessions, {
      send: (t) => did.push("send " + t),
      startNew: () => did.push("new"),
      open: () => did.push("open"),
      newDetail: "Claude Code in acme-web · Just the agent · this computer",
    });
    expect(rows.map((r) => r.label)).toEqual([
      "No session called zebra",
      "Send to zebra-stripes",
      "Send to api-auth",
      "Send to flaky-ci",
      "Start a new session instead",
    ]);
    expect(rows[0].sub).toBe("Pick the session it is for");
    expect(rows[1].sub).toBe("“Fix the header”");
    // Enter is on the first row: it opens the list and chooses nothing,
    // however often it is pressed (newcomer judge 5, finding 3). The row
    // does not move the cursor, so the box puts it back on this row.
    rows[0].run!();
    rows[0].run!();
    rows[0].run!();
    expect(did).toEqual(["open", "open", "open"]);
    expect(rows[0].moves).toBeFalsy();
    expect(rows[0].keepOpen).toBe(true);
    const opened = unknownNameRows({ name: "zebra", body: "Fix the header" }, sessions, { send: () => {}, startNew: () => {}, open: () => {}, opened: true });
    expect(opened[0].sub).toBe("Choose one with ↓ or a click. Enter alone sends nothing");
    rows[1].run!();
    rows[4].run!();
    expect(did).toEqual(["open", "open", "open", "send zebra-stripes", "new"]);
    // Closest name first, then the finder's order, at most four.
    const many = Array.from({ length: 6 }, (_, i) => ({ title: "s" + i, name: "s" + i }));
    expect(pickOrder("zebra", many).map((s) => s.name)).toEqual(["s0", "s1", "s2", "s3"]);
    // No session at all: it says so, and a new session is the one way on.
    const none = unknownNameRows({ name: "zebra", body: "Fix it" }, [], { send: () => {}, startNew: () => {}, open: () => {} });
    expect(none.map((r) => r.label)).toEqual(["No session called zebra", "Start a new session instead"]);
    expect(none[0].sub).toBe("No session is running");
  });

  it("among several thoughts, its line is held as Dispatch holds it; a near miss is placed as before", () => {
    const thoughts = ["@zebra fix the header.", "@dark-mood make the toggle bigger."];
    const picks = new Map<string, RoutePick>([
      [thoughts[0], pick({ new: true, how: "words", choices: ["flaky-ci"] })],
      [thoughts[1], pick({ target: "dark-mode", confidence: "high", how: "name" })],
    ]);
    const [zebra, near] = piecesNow(thoughts, NAMES, picks);
    expect(zebra.to).toBeNull();
    expect(zebra.why).toBe("No session called zebra");
    expect(zebra.text).toBe("Fix the header.");
    expect(zebra.choices.map(T.choiceWords)).toEqual(["Send to flaky-ci", "New session"]);
    expect(near.to).toMatchObject({ kind: "session", title: "dark-mode" });
  });

  it("the box draws those rows in place of Send it, and Enter waits for the server's answer", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("if (unknownAt && !atWaiting && !hit && !closedHit) {");
    // Enter never walks down to a session: the first row only opens the
    // list, and the rows appear with the cursor on it.
    expect(box).not.toContain("setCursor((c) => c + 1)");
    expect(box).toContain("open: () => setUnknownOpen(true),");
    expect(box).toMatch(/setUnknownOpen\(false\);\s*if \(unknownKey\) setCursor\(0\);/);
    expect(box).toContain("} else if (!guest && !stopAsk && (mode === \"one\" || mode === \"many\")) {");
    expect(box).toMatch(/if \(r\.kind === "dispatch"\) \{\s*(\/\/[^\n]*\s*)?if \(atWaiting\) return;/);
    // The picked session gets the line as written, picked by hand.
    expect(box).toContain('await quickSend(t, hereFor(useUi.getState().focused), [{ quote: t, to: { kind: "session", title }, picked: true }]);');
  });
});

// --------------------------------------------------------------------------- //

describe("a word from a session's name opens it (judge 5 daily 1)", () => {
  // The v1-fleet scenario's sessions, in the rail's order.
  const FLEET = [
    "orchestrator",
    "billing-export",
    "worker-schema",
    "release-notes",
    "search-index",
    "docs-refresh",
    "flaky-ci",
    "db-migration",
    "nightly-deps",
    "usage-report",
    "api-docs",
    "worker-api",
    "theme-toggle",
    "export-throttle",
  ].map((n) => ({ name: n, title: n }));
  const first = (q: string) => M.nameMatches(q, FLEET)[0]?.name ?? null;

  it("twenty name searches each open the session they name, the best first", () => {
    const searches: [string, string][] = [
      ["migration", "db-migration"],
      ["schema", "worker-schema"],
      ["throttle", "export-throttle"],
      ["billing", "billing-export"],
      ["migr", "db-migration"],
      ["db", "db-migration"],
      ["flaky", "flaky-ci"],
      ["ci", "flaky-ci"],
      ["notes", "release-notes"],
      ["release", "release-notes"],
      ["index", "search-index"],
      ["refresh", "docs-refresh"],
      ["nightly", "nightly-deps"],
      ["deps", "nightly-deps"],
      ["usage", "usage-report"],
      ["toggle", "theme-toggle"],
      ["theme", "theme-toggle"],
      ["orch", "orchestrator"],
      ["worker api", "worker-api"],
      ["Docs Refresh", "docs-refresh"],
    ];
    expect(searches).toHaveLength(20);
    for (const [q, want] of searches) expect([q, first(q)]).toEqual([q, want]);
  });

  it("several matches are all Open rows, the best first", () => {
    expect(M.nameMatches("worker", FLEET).map((r) => r.name)).toEqual(["worker-schema", "worker-api"]);
    expect(M.nameMatches("export", FLEET).map((r) => r.name)).toEqual(["export-throttle", "billing-export"]);
    expect(M.nameMatches("docs", FLEET).map((r) => r.name)).toEqual(["docs-refresh", "api-docs"]);
    // A whole word beats a piece inside one.
    expect(M.nameMatches("api", FLEET).map((r) => r.name)).toEqual(["api-docs", "worker-api"]);
  });

  it("thirty task sentences, short ones too, still send", () => {
    const tasks = [
      "refactor",
      "deploy",
      "lint",
      "benchmark",
      "upgrade",
      "cleanup",
      "fix ci",
      "add tests",
      "bump versions",
      "write docs",
      "fix the flaky test",
      "make the csv export handle refunds",
      "add a /health endpoint to acme-api",
      "migrate the schema to v2",
      "update the release notes for 1.4",
      "why does the billing export round wrong?",
      "rename the theme toggle.",
      "every friday morning, update the dependencies",
      "look at why the date picker flakes in safari",
      "the docs search is slow on big pages",
      "add dark mode to the invoice pdf",
      "tell api-auth to make the reset tokens last 15 minutes",
      "speed up the search index build",
      "throttle the export when the queue is long",
      "check the usage report numbers against stripe",
      "write a migration for the new column",
      "split the worker into two jobs",
      "the orchestrator should retry failed workers",
      "make the nightly deps job skip weekends",
      "help",
    ];
    expect(tasks).toHaveLength(30);
    for (const t of tasks) expect([t, M.nameMatches(t, FLEET).length]).toEqual([t, 0]);
  });

  it("the box draws them as Open rows ahead of Send it; a command keeps its place", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain('const named = !verbAsk && !cmd && !hit && !closedHit && !stopAsk && !unknownAt && mode === "one" ? nameMatches(text, sessions).slice(0, OPEN_ROWS_MAX) : [];');
    expect(box).toContain('label: "Open " + nameWithComputer(r.title),');
    // The Open rows come before the Dispatch section, so Enter opens.
    const at = box.indexOf('out.push({ id: "open", label: "Open a session", rows: openRows });');
    expect(at).toBeGreaterThan(0);
    expect(at).toBeLessThan(box.indexOf('id: "dispatch",\n        label: "Home",\n        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many"'));
    expect(box).toContain("if (cmd) lead = commandRow(cmd, actions, themeLight);\n    else if (openRows.length) lead = null;");
  });
});

describe("the top box's words for a task (judge 9, finding 6)", () => {
  it("words that read as a task list no settings; a short search still does", () => {
    expect(M.readsAsTask("Update the README", "one")).toBe(true);
    expect(M.readsAsTask("fix this. and that.", "many")).toBe(true);
    expect(M.readsAsTask("updates", "one")).toBe(false);
    expect(M.readsAsTask("dark mode", "one")).toBe(false);
    expect(M.readsAsTask("", "empty")).toBe(false);
    const src = code("components/omnibox/TopBox.tsx");
    expect(src).toContain("const settingRows: Row[] = readsAsTask(text, mode)\n      ? []");
    expect(src).toContain(".filter((r, i, all) => all.findIndex((x) => x.label === r.label) === i)");
  });

  it("one start line: Send it going to a new session leaves Start a new session out", async () => {
    const { hiddenDest } = await import("../components/omnibox/TopBox");
    expect(hiddenDest("one", { to: { kind: "new" } as never })).toBe("new");
    // The Enter row names the session: the second "Send to x" goes.
    expect(hiddenDest("one", { to: { kind: "session", title: "x" } as never })).toBe("send");
    expect(hiddenDest("many", { to: { kind: "new" } as never })).toBe("");
    expect(hiddenDest("one", null)).toBe("");
    const src = code("components/omnibox/TopBox.tsx");
    // Wrong one? sits on the one row that names the session, and sends there.
    expect(src).toContain('{s.id === "dispatch" && !many && onePiece?.to?.kind === "session" ? (');
    expect(src).toContain("onPick={(o) => void sendPicked(text, o.title)}");
    // …and only there: the list under it draws none for the row it left out.
    expect(code("components/work/WorkBox.tsx")).toContain("const wrong = !!send && sendAt !== hideAt && (!!send.session || props.others.length > 0);");
    expect(src).toContain(".filter((r) => r.label !== hidden)");
    expect(src).toContain("hide={destHidden || undefined}");
    // the cursor finds a destination by its index, never by counting from the first
    expect(src).toContain("setCursor(destAt(next));");
    expect(src).not.toContain("destStart + ");
  });
});
