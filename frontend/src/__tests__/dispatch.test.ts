/** What Dispatch's docked panel did, now in Home (HOME-DESIGN step 4): the
 * quick form (Ctrl+P) sends through POST /api/home/say; a send made while
 * Home is off screen gets one notice (Undo, Choose, or Open in Home); each
 * part is changed from Home's leg (Undo, Move it…, Elsewhere…, Start anyway,
 * Send a correction…, Send it again); Ctrl+Shift+Space opens Home; and the
 * store still follows Dispatch's batches so the tiles say "You sent: …".
 * The panel's tests, one by one, and where each went:
 *
 *   sending: POSTs once                 → "the quick form sends to Home"
 *   a refusal keeps the server's words  → "the quick form sends to Home"
 *   closing the box hides the trail     → gone with the trail: the notice
 *   following the server (3)            → "following the server" (kept)
 *   Undo answers stopping               → "Home's legs": stopping's words
 *   409 cannot_undo                     → homeField "Undo refused …"
 *   typed prompt: Send a correction…    → "Home's legs"
 *   inside the grace: Undo, Move it…    → "Home's legs"
 *   taken back: Send it again           → "Home's legs"
 *   kept_by / stopping words            → "Home's legs" (the server's words,
 *                                         in leg.undo.words)
 *   held: reason, two choices, Else…    → "Home's legs"
 *   pick with an index / a place        → "Home's legs"
 *   the rest of a long message          → "Home's legs"
 *   failed for memory: Start anyway     → "Home's legs"
 *   the trail, the panel, empty, count  → Home's thread (homePane.test)
 *   Ctrl+Shift+Space                    → "Ctrl+Shift+Space opens Home"
 *   no markup: text only                → "no markup"
 *   the grid while docked               → gone: Home opens over the grid
 *                                         (homeField "where Home opens") */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code, codeFilesWith } from "./sourceText";

class FakeApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, message: string, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}
const apiMock = vi.fn();
const toastMock = vi.fn();
vi.mock("../api/client", () => ({
  api: (...a: unknown[]) => apiMock(...a),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: FakeApiError,
}));
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toastMock(...a) }));

const S = await import("../components/dispatch/dispatchStore");
const Q = await import("../components/home/quickSend");
const Acts = await import("../components/home/homeActs");
const { LegView } = await import("../components/home/HomeThread");
const { sentLine, dropSent } = await import("../lib/tileState");
const { KEYMAP, HOME_TOGGLE_EVENT } = await import("../lib/keymap");
const { topBoxDraft } = await import("../lib/topBoxOpen");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
};

type Piece = import("../components/dispatch/dispatchStore").DPiece;
type Batch = import("../components/dispatch/dispatchStore").DBatch;
type HomeLeg = import("../components/home/homeApi").HomeLeg;
type HomeEntry = import("../components/home/homeApi").HomeEntry;

const piece = (over: Partial<Piece>): Piece => ({
  id: "p1",
  quote: "Make the reset tokens last 15 minutes, not 30.",
  text: "Make the reset tokens last 15 minutes, not 30.",
  to: { kind: "session", title: "api-auth" },
  why: "you named api-auth",
  state: "waiting",
  undo: { can: true, words: "Undo now and it never reaches api-auth." },
  ...over,
  ...(over.quote && !over.text ? { text: over.quote } : {}),
});

const six = (state: Piece["state"] = "waiting"): Batch => ({
  id: "b1",
  at: Date.now() / 1000,
  head: "6 thoughts · 5 sent · 1 needs you",
  pieces: [
    piece({ id: "p1", quote: "The CSV export should also handle refunds; the amounts were off in its test.", to: { kind: "session", title: "csv-export" }, state }),
    piece({ id: "p2", to: { kind: "session", title: "api-auth" }, state }),
    piece({ id: "p3", quote: "Look at why the date picker test flakes in Safari too.", to: { kind: "session", title: "flaky-ci" }, state }),
    piece({ id: "p4", quote: "Add a /health endpoint to acme-api that returns the build version.", to: { kind: "new", title: "add-health-endpoint" }, state }),
    piece({ id: "p5", quote: "Eventually: dark mode for the invoice PDF.", to: null, state: "held", undo: { can: false, words: "Nothing was sent. Pick where it goes." } }),
  ],
});

function leg(id: string, over: Partial<HomeLeg> = {}): HomeLeg {
  return { id, text: "Make the reset tokens last 15 minutes, not 30.", kind: "session", session: "api-auth", computer: "laptop", this_computer: true, state: "sent", ...over };
}
function entry(legs: HomeLeg[], over: Partial<HomeEntry> = {}): HomeEntry {
  return { id: "e1", at: Date.now() / 1000, from: { computer: "laptop", this_computer: true, via: "quick" }, text: legs.map((l) => l.text).join(" "), mode: "auto", legs, state: "working", ...over };
}

const render = (el: ReturnType<typeof h>) => renderToStaticMarkup(h(QueryClientProvider, { client: new QueryClient() }, el));
const legHtml = (l: HomeLeg) => render(h(LegView, { leg: l, acts: h(Acts.LegActs, { entry: entry([l]), leg: l }) }));
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  apiMock.mockReset();
  toastMock.mockReset();
  S.resetDispatch();
  dropSent();
  topBoxDraft.save("");
});
afterEach(() => {
  vi.useRealTimers();
  S.resetDispatch();
});

// --------------------------------------------------------------------------- //

describe("the quick form sends to Home", () => {
  it("POSTs the whole text once, as the quick form, with the pieces placed by hand", async () => {
    apiMock.mockResolvedValueOnce({ entry: entry([leg("l1", { state: "sent" })]) });
    await Q.quickSend("Make the reset tokens last 15 minutes, not 30.", "flaky-ci", [{ quote: "x", to: { kind: "session", title: "api-auth" }, picked: true }]);
    const [url, init] = apiMock.mock.calls[0];
    expect(url).toBe("/api/home/say");
    expect(init.method).toBe("POST");
    expect(init.json).toMatchObject({ text: "Make the reset tokens last 15 minutes, not 30.", mode: "auto", here: "flaky-ci", via: "quick", pieces: [{ quote: "x", picked: true }] });
    expect(init.json.request_id).toMatch(/^[a-z0-9]{8,20}$/);
    expect(apiMock).toHaveBeenCalledTimes(1);
  });

  it("a refusal keeps the server's words (the box keeps the text: TopBox writes only after it went)", async () => {
    apiMock.mockRejectedValueOnce(new FakeApiError(503, "Home can't be reached", {}));
    await expect(Q.quickSend("x", null)).rejects.toThrow("Home can't be reached");
    const box = code("components/omnibox/TopBox.tsx");
    const send = box.slice(box.indexOf("const send = useCallback"), box.indexOf("const sendPicked"));
    expect(send.indexOf("await quickSend(")).toBeLessThan(send.indexOf('write("")'));
    expect(send).toContain("Couldn't send it: ");
  });

  it("the tiles' You sent line follows the batches a send made", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ entry: entry([leg("l1", { batch: "b1", piece: "p1", state: "waiting" })]) });
    const sent = six("sent");
    sent.pieces[0].result = { typed: ["csv-export"] };
    apiMock.mockResolvedValueOnce({ batch: sent });
    await Q.quickSend("x", null);
    await vi.advanceTimersByTimeAsync(10);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1");
    expect(sentLine("csv-export", { state: "working" })).toContain("The CSV export should also handle refunds");
  });
});

describe("one notice while Home is not on screen", () => {
  it("waiting: Undo, for as long as it waits", () => {
    expect(Q.quickNotice(entry([leg("l1", { state: "waiting", seconds_left: 4.2, undo: { can: true, words: "Undo now" } })]))).toEqual({ words: "Sending it", act: "undo", ms: 4200 });
    expect(Q.quickNotice(entry([leg("l1", { state: "waiting", seconds_left: 3, undo: { can: true, words: "" } }), leg("l2", { state: "held" })]))?.words).toBe("Sending it · 1 not sent yet: Home shows it");
  });
  it("held: Choose (it opens Home); Home's agent: Open in Home; all went: nothing", () => {
    expect(Q.quickNotice(entry([leg("l1", { state: "held" }), leg("l2", { state: "held" })]))).toMatchObject({ words: "2 thoughts not sent yet: they need a place", act: "choose" });
    expect(Q.quickNotice(entry([leg("l1", { kind: "home", session: null, state: "sent" })]))?.act).toBe("open");
    expect(Q.quickNotice(entry([leg("l1", { state: "sent" })]))).toBeNull();
  });
  it("Undo takes back each waiting part through Home and puts the words back in the box", async () => {
    vi.useFakeTimers();
    const one = entry([leg("l1", { state: "waiting", seconds_left: 5, undo: { can: true, words: "Undo now" } })], { text: "Make the reset tokens last 15 minutes, not 30." });
    apiMock.mockResolvedValueOnce({ entry: one });
    await Q.quickSend(one.text, null);
    const opts = toastMock.mock.calls[0][1];
    expect(toastMock.mock.calls[0][0]).toBe("Sending it");
    expect(opts.action.label).toBe("Undo");
    apiMock.mockResolvedValueOnce({ entry: { ...one, legs: [{ ...one.legs[0], state: "undone" }] } });
    opts.action.onClick();
    await vi.advanceTimersByTimeAsync(10);
    expect(apiMock).toHaveBeenLastCalledWith("/api/home/leg", { method: "POST", json: { entry: "e1", leg: "l1", act: "undo" } });
    expect(topBoxDraft.read()).toBe("Make the reset tokens last 15 minutes, not 30.");
  });
  it("Undo too late gives nothing back, and says so with the way to Home", async () => {
    const one = entry([leg("l1", { state: "waiting", seconds_left: 5, undo: { can: true, words: "" } })]);
    apiMock.mockResolvedValueOnce({ entry: one });
    await Q.quickSend(one.text, null);
    apiMock.mockRejectedValueOnce(new FakeApiError(409, "it already went", {}));
    toastMock.mock.calls[0][1].action.onClick();
    await flush();
    await flush();
    expect(topBoxDraft.read()).toBe("");
    expect(toastMock.mock.calls[1][0]).toBe("Couldn't undo it: it already went");
    expect(toastMock.mock.calls[1][1].action.label).toBe("Open in Home");
  });
  it("a message that did not go, with Home off screen: said, and See it opens Home", () => {
    const failed = piece({ state: "failed", to: { kind: "session", title: "api-auth" }, undo: { can: false, words: "It never went: api-auth: the session is closed" } });
    S.sayFailed(six(), [failed]);
    expect(toastMock.mock.calls[0][0]).toBe("Your message didn't go to api-auth: the session is closed");
    expect(toastMock.mock.calls[0][1].action.label).toBe("See it");
    expect(code("components/dispatch/dispatchStore.ts")).toContain('action: { label: "See it", onClick: openHome }');
  });
});

describe("following the server", () => {
  it("reads a batch again while a grace runs, and stops once nothing moves", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ batches: [six("waiting")] });
    await S.useDispatch.getState().load();
    apiMock.mockResolvedValueOnce({ batch: six("sent") });
    await vi.advanceTimersByTimeAsync(1100);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1");
    const calls = apiMock.mock.calls.length;
    await vi.advanceTimersByTimeAsync(10000);
    expect(apiMock.mock.calls.length).toBe(calls);
  });

  it("a piece that reaches a session: its tile says You sent; a started session says it too", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ batch: six("waiting") });
    S.useDispatch.getState().follow("b1");
    await vi.advanceTimersByTimeAsync(10);
    expect(sentLine("csv-export", { state: "idle" })).toBeNull();
    const sent = six("sent");
    sent.pieces[0].result = { typed: ["csv-export"] };
    apiMock.mockResolvedValueOnce({ batch: sent });
    await vi.advanceTimersByTimeAsync(1100);
    expect(sentLine("csv-export", { state: "working" })).toContain("The CSV export should also handle refunds");
    expect(sentLine("add-health-endpoint", { state: "working" })).toContain("Add a /health endpoint");
  });

  it("how soon: 1 s in a grace, 3 s while a session starts or a queue waits, never when still", () => {
    expect(S.readAgainIn({ pieces: [piece({ state: "waiting" })] })).toBe(1000);
    expect(S.readAgainIn({ pieces: [piece({ state: "stopping" })] })).toBe(3000);
    expect(S.readAgainIn({ pieces: [piece({ state: "queued" })] })).toBe(3000);
    expect(S.readAgainIn({ pieces: [piece({ state: "sent" }), piece({ state: "held" }), piece({ state: "undone" })] })).toBeNull();
  });
});

describe("Home's legs", () => {
  it("stopping: the server's words, no Undo, never Taken back", () => {
    const html = legHtml(leg("l4", { kind: "new", session: "add-health-endpoint", state: "stopping", undo: { can: false, words: "Stopping add-health-endpoint: it was still starting." } }));
    expect(html).toContain("Stopping add-health-endpoint: it was still starting.");
    expect(html).not.toContain(">Undo<");
    expect(html).not.toContain("Taken back");
  });

  it("a prompt typed into an agent offers Send a correction… and Move it…, not Undo", () => {
    const html = legHtml(leg("l2", { state: "sent", undo: { can: false, words: "api-auth already has it." } }));
    expect(html).toContain("Send a correction…");
    expect(html).toContain("Move it…");
    expect(html).not.toContain(">Undo<");
    expect(Acts.typedPrompt({ kind: "session", state: "sent", undo: { can: false, words: "" } })).toBe(true);
    expect(Acts.typedPrompt({ kind: "session", state: "waiting", undo: { can: true, words: "" } })).toBe(false);
  });

  it("inside the grace: Undo and Move it…, and how long it waits", () => {
    const html = legHtml(leg("l1", { state: "waiting", goes_at: Date.now() / 1000 + 3.2, undo: { can: true, words: "Undo now and it never reaches api-auth." } }));
    expect(html).toContain(">Undo<");
    expect(html).toContain("Move it…");
    expect(html).toContain("goes in 4 s");
    expect(html).toContain('title="Undo now and it never reaches api-auth."');
  });

  it("taken back: struck through, the server's words, Send it again, Elsewhere…", () => {
    const html = legHtml(leg("l1", { state: "undone", undo: { can: false, words: "Taken back · it never reached api-auth." } }));
    expect(html).toContain("is-gone");
    expect(html).toContain("Taken back · it never reached api-auth.");
    expect(html).toContain("Send it again");
    expect(html).toContain("Elsewhere…");
  });

  it("held: the reason, its places as numbered rows, Elsewhere…", () => {
    const html = legHtml(
      leg("l5", {
        state: "held",
        session: null,
        why: "“eventually” reads like an idea, but ticket SC-1443 asks for the same thing",
        choices: [
          { label: "Save as an idea", to: { kind: "idea" } },
          { label: "Start SC-1443", to: { kind: "ticket", id: "SC-1443" } },
        ],
      })
    );
    expect(html).toContain("Not sure where this goes");
    expect(html).toContain("“eventually” reads like an idea, but ticket SC-1443 asks for the same thing");
    expect(html).toMatch(/<button type="button" class="home-held-row">.*?>1<\/kbd>.*?>Save as an idea</);
    expect(html).toContain(">Start SC-1443<");
    expect(html).toContain("Elsewhere…");
  });

  it("the rest of a long message is a held leg like any other", () => {
    const html = legHtml(leg("l12", { state: "held", session: null, why: "Home sends 11 thoughts at a time; the rest waits here as one piece.", choices: [{ label: "Start a new session", to: { kind: "new" } }] }));
    expect(html).toContain("the rest waits here as one piece.");
    expect(html).toContain(">Start a new session<");
  });

  it("a pick sends the choice's index; Elsewhere on a held leg is a pick with a place; Move it… a move", async () => {
    apiMock.mockResolvedValue({ entry: entry([leg("l5")]) });
    await Acts.legAct("e1", "l5", { act: "pick", choice: 1 });
    expect(apiMock).toHaveBeenLastCalledWith("/api/home/leg", { method: "POST", json: { entry: "e1", leg: "l5", act: "pick", choice: 1 } });
    await Acts.legAct("e1", "l5", { act: "pick", to: { kind: "session", title: "api-auth" } });
    expect(apiMock).toHaveBeenLastCalledWith("/api/home/leg", { method: "POST", json: { entry: "e1", leg: "l5", act: "pick", to: { kind: "session", title: "api-auth" } } });
    const acts = code("components/home/homeActs.tsx");
    expect(acts).toContain('go={(to) => run(leg.state === "held" ? { act: "pick", to } : { act: "move", to })}');
  });

  it("Move it… lists the other sessions, a new one, an idea and Your list; never the leg's own", () => {
    const list = Acts.moveEntries({ state: "sent", session: "api-auth" }, ["api-auth", "flaky-ci", "csv-export"]);
    expect(list.map((e) => e.label)).toEqual(["flaky-ci", "csv-export", "Start a new session", "Keep it as an idea", "Put it on Your list"]);
    expect(list[0].to).toEqual({ kind: "session", title: "flaky-ci" });
    expect(Acts.moveEntries({ state: "held", session: null }, [])[1].label).toBe("Save as an idea");
    expect(Acts.canMove({ state: "held", kind: "session" })).toBe(true);
    expect(Acts.canMove({ state: "sent", kind: "home" })).toBe(false);
    expect(Acts.canMove({ state: "stopping", kind: "new" })).toBe(false);
  });

  it("failed for memory: Start anyway moves it to the same place with start_anyway", async () => {
    expect(Acts.memoryRefusal(new FakeApiError(409, "Memory is tight", { memory_confirm: true }))).toBe(true);
    expect(Acts.memoryRefusal(new FakeApiError(409, "Conflict", {}))).toBe(false);
    const html = legHtml(leg("l4", { kind: "new", state: "failed", error: "It never went: Memory is tight" }));
    expect(html).toContain("Didn&#x27;t go");
    expect(html).toContain("It never went: Memory is tight");
    expect(html).toContain("Send it again");
    apiMock.mockResolvedValue({ entry: entry([leg("l4")]) });
    await Acts.legAct("e1", "l4", { act: "move", start_anyway: true });
    expect(apiMock).toHaveBeenLastCalledWith("/api/home/leg", { method: "POST", json: { entry: "e1", leg: "l4", act: "move", start_anyway: true } });
    expect(Acts.againOffer(new FakeApiError(409, "Memory is tight", { memory_confirm: true }), { act: "move" })).toEqual({ label: "Start anyway", act: { act: "move", start_anyway: true } });
    expect(code("components/home/homeActs.tsx")).toContain("onClick={() => run(offer.act)}");
  });
});

describe("Ctrl+Shift+Space opens Home", () => {
  it("the key sends Home's event, and Home listens for it", () => {
    const k = KEYMAP.find((e) => e.id === "home")!;
    expect(k).toMatchObject({ key: " ", mod: "ctrl", shift: true });
    expect(k.help?.[1]).toBe("Ctrl+Shift+Space");
    expect(k.help?.[2]).toBe("Home: everything you sent, on every computer");
    expect(HOME_TOGGLE_EVENT).toBe("mindflock:home-toggle");
    expect(code("components/home/homeOpen.ts")).toContain("window.addEventListener(HOME_TOGGLE_EVENT, toggleHome);");
    expect(KEYMAP.some((e) => e.id === "dispatch")).toBe(false);
  });
});

describe("the docked panel is gone", () => {
  it("no file, no import, no open state", () => {
    expect(codeFilesWith("components/dispatch/Dispatch\"")).toEqual([]);
    expect(codeFilesWith("DispatchPanel")).toEqual([]);
    expect(codeFilesWith("panelOpen")).toEqual([]);
    expect(codeFilesWith("dockedRows")).toEqual([]);
    expect(codeFilesWith("RecentlySent\"")).toEqual([]);
  });
});

describe("no markup", () => {
  it("from a session or the model: text only", () => {
    for (const f of ["components/home/quickSend.ts", "components/home/homeActs.tsx", "components/dispatch/dispatchStore.ts"]) expect(code(f)).not.toContain("dangerouslySetInnerHTML");
    const html = legHtml(leg("l1", { text: "<img src=x onerror=alert(1)>", why: "<b>bold</b>" }));
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });
});
