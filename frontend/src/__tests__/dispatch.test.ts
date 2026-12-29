/** Dispatch's UI (T-140, SPEC §8.3): the store that follows the server's
 * batches (send, Undo, move, pick, reading a batch again while it moves),
 * the trail's rows drawn from the server's words, the docked panel, and the
 * grid's two panes while it is open. The server is mocked: no model runs. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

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
vi.mock("../api/client", () => ({
  api: (...a: unknown[]) => apiMock(...a),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: FakeApiError,
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const S = await import("../components/dispatch/dispatchStore");
const DSP = await import("../components/dispatch/Dispatch");
const { sentLine, dropSent } = await import("../lib/tileState");
const { KEYMAP, DISPATCH_TOGGLE_EVENT } = await import("../lib/keymap");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in (after the store has loaded).
(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};


type Piece = import("../components/dispatch/dispatchStore").DPiece;
type Batch = import("../components/dispatch/dispatchStore").DBatch;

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

/** The prototype's six thoughts, as the engine answers them inside the
 * grace: five on their way, one held with its two best places. */
const six = (state: Piece["state"] = "waiting"): Batch => ({
  id: "b1",
  at: Date.now() / 1000,
  head: "6 thoughts · 5 sent · 1 needs you",
  pieces: [
    piece({ id: "p1", quote: "The CSV export should also handle refunds; the amounts were off in its test.", to: { kind: "session", title: "csv-export" }, state }),
    piece({ id: "p2", to: { kind: "session", title: "api-auth" }, state }),
    piece({ id: "p3", quote: "Look at why the date picker test flakes in Safari too.", to: { kind: "session", title: "flaky-ci" }, state }),
    piece({ id: "p4", quote: "Add a /health endpoint to acme-api that returns the build version.", to: { kind: "new", title: "add-health-endpoint" }, state, undo: { can: true, words: "Undo now and it never reaches a new session." } }),
    piece({
      id: "p5",
      quote: "Eventually: dark mode for the invoice PDF.",
      to: null,
      state: "held",
      why: "“eventually” reads like an idea, but ticket SC-1443 asks for the same thing",
      choices: [{ kind: "idea" }, { kind: "ticket", source: "shortcut", id: "SC-1443" }],
      undo: { can: false, words: "Nothing was sent. Pick where it goes." },
    }),
    piece({ id: "p6", quote: "Every Friday morning, update the dependencies.", to: { kind: "schedule", when: "Fridays at 9:00" }, state, undo: { can: true, words: "Undo now and it never reaches the schedule." } }),
  ],
});

const render = (el: ReturnType<typeof h>) => renderToStaticMarkup(h(QueryClientProvider, { client: new QueryClient() }, el));

/** A server render reads the store's initial state: put `over` there for
 * one render. */
function renderWith(over: Record<string, unknown>, el: ReturnType<typeof h>): string {
  const initial = S.useDispatch.getInitialState() as unknown as Record<string, unknown>;
  const was = Object.fromEntries(Object.keys(over).map((k) => [k, initial[k]]));
  Object.assign(initial, over);
  try {
    return render(el);
  } finally {
    Object.assign(initial, was);
  }
}
/** The words a person sees: the markup taken off. */
const textOf = (html: string) => html.replace(/<[^>]*>/g, "");
const SETTINGS = { grace_s: 5, start_new: true, ask_if_working: false, model: "auto" };
const row = (p: Piece) => render(h(DSP.PieceRow, { batch: "b1", piece: p, byTitle: new Map(), onCorrect: () => {} }));

beforeEach(() => {
  apiMock.mockReset();
  S.resetDispatch();
  // Settings known, so a send does not read the whole history too.
  useDispatchSettings(5);
  dropSent();
});
afterEach(() => {
  vi.useRealTimers();
  S.resetDispatch();
});

// --------------------------------------------------------------------------- //

describe("sending", () => {
  it("POSTs the whole text once and shows the server's batch in the top box", async () => {
    apiMock.mockResolvedValueOnce({ batch: six() }).mockResolvedValue({ batches: [six()], settings: { grace_s: 5, start_new: true, ask_if_working: false, model: "auto" } });
    const b = await S.useDispatch.getState().send("  the six thoughts  ");
    expect(apiMock.mock.calls[0]).toEqual(["/api/dispatch", { method: "POST", json: { text: "the six thoughts" } }]);
    expect(b.head).toBe("6 thoughts · 5 sent · 1 needs you");
    expect(S.shownBatch(S.useDispatch.getState())?.id).toBe("b1");
    expect(S.useDispatch.getState().sending).toBe(false);
  });

  it("a refusal keeps the server's words and shows no batch", async () => {
    apiMock.mockRejectedValueOnce(new FakeApiError(403, "Forbidden", { error: "This phone can only answer the agents' questions." }));
    await expect(S.useDispatch.getState().send("hi")).rejects.toThrow("This phone can only answer the agents' questions.");
    expect(S.shownBatch(S.useDispatch.getState())).toBeNull();
  });

  it("closing the box hides the trail; what waits still goes (the server sends it)", async () => {
    apiMock.mockResolvedValue({ batch: six() });
    await S.useDispatch.getState().send("x");
    S.useDispatch.getState().hideTrail();
    expect(S.shownBatch(S.useDispatch.getState())).toBeNull();
    expect(S.useDispatch.getState().batches).toHaveLength(1);
  });
});

describe("following the server", () => {
  it("reads a batch again while a grace runs, and stops once nothing moves", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ batch: six("waiting") });
    await S.useDispatch.getState().send("x");
    apiMock.mockResolvedValueOnce({ batch: { ...six("sent"), head: "6 thoughts · 5 sent · 1 needs you" } });
    await vi.advanceTimersByTimeAsync(1100);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1");
    const calls = apiMock.mock.calls.length;
    await vi.advanceTimersByTimeAsync(10000);
    // Only the held piece is left, and nothing changes it by itself.
    expect(apiMock.mock.calls.length).toBe(calls);
  });

  it("a piece that reaches a session: its tile says You sent", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ batch: six("waiting") });
    await S.useDispatch.getState().send("x");
    expect(sentLine("csv-export", { state: "idle" })).toBeNull();
    const sent = six("sent");
    sent.pieces[0].result = { typed: ["csv-export"] };
    apiMock.mockResolvedValueOnce({ batch: sent });
    await vi.advanceTimersByTimeAsync(1100);
    expect(sentLine("csv-export", { state: "working" })).toContain("The CSV export should also handle refunds");
    expect(sentLine("api-auth", { state: "working" })).toContain("Make the reset tokens");
    // The session a piece started says it too, and offers Move it… (a
    // wrong start is often seen only there, judge 10 D3).
    expect(sentLine("add-health-endpoint", { state: "working" })).toContain("Add a /health endpoint");
  });

  it("how soon: 1 s in a grace, 3 s while a session starts or a queue waits, never when still", () => {
    expect(S.readAgainIn({ pieces: [piece({ state: "waiting" })] })).toBe(1000);
    expect(S.readAgainIn({ pieces: [piece({ state: "stopping" })] })).toBe(3000);
    expect(S.readAgainIn({ pieces: [piece({ state: "queued" })] })).toBe(3000);
    expect(S.readAgainIn({ pieces: [piece({ state: "sent", stopping: { words: "Stopping add-health-endpoint…" } })] })).toBe(3000);
    expect(S.readAgainIn({ pieces: [piece({ state: "sent" }), piece({ state: "held" }), piece({ state: "undone" })] })).toBeNull();
  });
});

describe("Undo, honestly", () => {
  it("Undo answers stopping while the new session starts: the row says the server's words, no Undo", async () => {
    vi.useFakeTimers();
    apiMock.mockResolvedValueOnce({ batch: six("sent") });
    await S.useDispatch.getState().send("x");
    const stopping = six("sent");
    stopping.pieces[3] = { ...stopping.pieces[3], state: "stopping", undo: { can: false, words: "Stopping add-health-endpoint: it was still starting. It is removed as soon as it appears." } };
    apiMock.mockResolvedValueOnce({ batch: stopping, piece: stopping.pieces[3] });
    await S.useDispatch.getState().undo("b1", "p4");
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p4/undo", { method: "POST", json: {} });
    const p = S.useDispatch.getState().batches[0].pieces[3];
    expect(p.state).toBe("stopping");
    const html = row(p);
    expect(html).toContain("Stopping add-health-endpoint: it was still starting.");
    expect(html).not.toContain(">Undo<");
    expect(html).not.toContain("Taken back");
    // Read again until it is gone.
    const undone = six("sent");
    undone.pieces[3] = { ...undone.pieces[3], state: "undone", reached: true, undo: { can: false, words: "Taken back from a new session." } };
    apiMock.mockResolvedValueOnce({ batch: undone });
    await vi.advanceTimersByTimeAsync(3100);
    const after = S.useDispatch.getState().batches[0].pieces[3];
    expect(after.state).toBe("undone");
    expect(row(after)).toContain("Taken back from a new session.");
  });

  it("a 409 cannot_undo never reads as taken back: the server's words stay on the piece", async () => {
    apiMock.mockResolvedValueOnce({ batch: six("waiting") });
    await S.useDispatch.getState().send("x");
    const typed = six("sent");
    apiMock
      .mockRejectedValueOnce(new FakeApiError(409, "Conflict", { error: "api-auth already has it: a prompt typed into an agent can't be taken back. Send a correction instead.", cannot_undo: true }))
      .mockResolvedValueOnce({ batch: typed });
    await S.useDispatch.getState().undo("b1", "p2");
    const st = S.useDispatch.getState();
    expect(S.noteFor(st, "b1", "p2")).toBe("api-auth already has it: a prompt typed into an agent can't be taken back. Send a correction instead.");
    expect(st.batches[0].pieces[1].state).toBe("sent");
  });

  it("a prompt typed into an agent offers Send a correction…, not Undo", () => {
    const html = row(piece({ state: "sent", undo: { can: false, words: "api-auth already has it: a prompt typed into an agent can't be taken back. Send a correction instead." } }));
    expect(html).toContain("Send a correction…");
    expect(html).not.toContain(">Undo<");
    // Landed somewhere: moved, in the tile's own words (judge 10, D3).
    expect(html).toContain("Move it…");
  });

  it("inside the grace: Undo and Move it…, and how long it waits", () => {
    const html = row(piece({ state: "waiting", goes_at: Date.now() / 1000 + 3.2 }));
    expect(html).toContain(">Undo<");
    expect(html).toContain("Move it…");
    expect(html).toContain("goes in 4 s");
    expect(html).toContain('title="Undo now and it never reaches api-auth."');
  });

  it("taken back: struck through, the server's words, Send it again", () => {
    const html = row(piece({ state: "undone", undo: { can: false, words: "Taken back · it never reached api-auth." } }));
    expect(html).toContain("is-gone");
    expect(html).toContain("Taken back · it never reached api-auth.");
    expect(html).toContain("Send it again");
  });

  it("moved away from a typed prompt: kept_by's words; a start that is stopping: its words", () => {
    const html = row(
      piece({
        to: { kind: "idea" },
        state: "waiting",
        kept_by: { place: { kind: "session", title: "api-auth" }, words: "api-auth keeps it: it was already typed in." },
        stopping: { session: "add-health-endpoint", words: "Stopping add-health-endpoint: it was still starting." },
      })
    );
    expect(html).toContain("api-auth keeps it: it was already typed in.");
    expect(html).toContain("Stopping add-health-endpoint: it was still starting.");
    expect(html).toContain("Saved as an idea");
  });
});

describe("held and failed pieces", () => {
  it("held: amber words, the model's reason, its two places as buttons (the first filled), Elsewhere…", () => {
    const html = row(six().pieces[4]);
    expect(html).toContain("Not sure where this goes");
    expect(html).toContain("“eventually” reads like an idea, but ticket SC-1443 asks for the same thing");
    expect(html).toMatch(/class="btn btn-primary btn-sm"[^>]*>Save as an idea</);
    expect(html).toContain(">Start SC-1443<");
    expect(html).toContain("Elsewhere…");
  });

  it("a pick sends the choice's index; Elsewhere on a held piece is a pick with a place", async () => {
    apiMock.mockResolvedValue({ batch: six() });
    await S.useDispatch.getState().pick("b1", "p5", 1);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p5/pick", { method: "POST", json: { choice: 1 } });
    await S.useDispatch.getState().pick("b1", "p5", { kind: "session", title: "api-auth" });
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p5/pick", { method: "POST", json: { to: { kind: "session", title: "api-auth" } } });
  });

  it("the rest of a long message is a held piece like any other", () => {
    const html = row(piece({ id: "p12", quote: "the rest", to: null, state: "held", why: "Dispatch sends 11 thoughts at a time; the rest waits here as one piece.", choices: [{ kind: "new" }, { kind: "idea" }] }));
    expect(html).toContain("Dispatch sends 11 thoughts at a time; the rest waits here as one piece.");
    expect(html).toContain(">Start a new session<");
  });

  it("failed for memory: Start anyway moves it to the same place with start_anyway", async () => {
    const html = row(piece({ to: { kind: "new" }, state: "failed", memory_confirm: true, error: "Memory is tight", undo: { can: false, words: "It never went: Memory is tight" } }));
    expect(html).toContain("Didn&#x27;t go");
    expect(html).toContain("It never went: Memory is tight");
    expect(html).toContain("Start anyway");
    apiMock.mockResolvedValue({ batch: six() });
    await S.useDispatch.getState().move("b1", "p4", undefined, true);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p4/move", { method: "POST", json: { start_anyway: true } });
    await S.useDispatch.getState().move("b1", "p4", { kind: "idea" });
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p4/move", { method: "POST", json: { to: { kind: "idea" } } });
  });
});

describe("the trail and the panel", () => {
  it("the top box's trail: the server's head as given, its six rows, and the panel's door", () => {
    const html = renderWith({ settings: SETTINGS }, h(DSP.DispatchTrail, { batch: six(), variant: "box", onMore: () => {} }));
    expect(textOf(html)).toContain("6 thoughts · 5 sent · 1 needs you");
    expect(html).toContain('<span class="dsp-warn">1 needs you</span>');
    expect(html).toContain("each waits 5 s, so Undo stops it");
    expect((html.match(/class="dsp-piece/g) || []).length).toBe(6);
    expect(html).toContain("Everything you have sent, and room to write more");
    expect(html).toContain("csv-export");
    expect(html).toContain("New session · add-health-endpoint");
    expect(html).toContain("Scheduled · Fridays at 9:00");
  });

  it("the panel: head, the log, the box with its live count, Send", () => {
    const html = renderWith({ panelOpen: true, batches: [six()] }, h(DSP.DispatchPanel));
    expect(html).toContain('class="dsp-dock"');
    expect(html).toContain('aria-label="Dispatch"');
    expect(html).toContain("Write it all at once. Each thought goes where it belongs.");
    expect(textOf(html)).toContain("6 thoughts · 5 sent · 1 needs you");
    expect(html).toContain('placeholder="Tell your agents anything…"');
    expect(html).toContain("Enter sends · Shift+Enter for a new line");
    expect(html).toContain("Send");
    expect(html).not.toContain("modal");
  });

  it("empty: the explainer and Try an example; closed: nothing", () => {
    expect(renderWith({ panelOpen: true, batches: [] }, h(DSP.DispatchPanel))).toContain("Try an example");
    expect(renderWith({ panelOpen: false }, h(DSP.DispatchPanel))).toBe("");
  });

  it("the live count and the box's growth", () => {
    expect(DSP.thoughtsSoFar("")).toBe("");
    expect(DSP.thoughtsSoFar("Fix the login. Also add a test.")).toBe("2 thoughts so far");
    expect(DSP.thoughtsSoFar(Array.from({ length: 20 }, (_, i) => "Thought " + i + ".").join(" "))).toBe("12 thoughts so far");
    expect(DSP.boxRows("")).toBe(4);
    expect(DSP.boxRows("a\nb\nc\nd\ne\nf\ng\nh\ni\nj\nk")).toBe(9);
  });

  it("Ctrl+Shift+Space opens or closes it; the trail never opens it by itself", () => {
    const k = KEYMAP.find((e) => e.id === "dispatch")!;
    expect(k).toMatchObject({ key: " ", mod: "ctrl", shift: true });
    expect(DISPATCH_TOGGLE_EVENT).toBe("mindflock:dispatch-toggle");
    const store = code("components/dispatch/dispatchStore.ts");
    const send = store.slice(store.indexOf("async send(text)"), store.indexOf("undo: (batch, piece)"));
    expect(send).not.toContain("panelOpen");
  });

  it("no markup from a session or the model: text only", () => {
    for (const f of ["components/dispatch/Dispatch.tsx", "components/dispatch/dispatchStore.ts"]) expect(code(f)).not.toContain("dangerouslySetInnerHTML");
    const html = row(piece({ quote: "<img src=x onerror=alert(1)>", why: "<b>bold</b>" }));
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });
});

describe("the grid while the panel is docked: two panes, stacked", () => {
  it("the focused one and the first other, in their order", () => {
    expect(S.dockedRows([["a", "b"], ["c", "d"]], "c")).toEqual([["a"], ["c"]]);
    expect(S.dockedRows([["a", "b"], ["c", "d"]], null)).toEqual([["a"], ["b"]]);
    expect(S.dockedRows([["a"]], "a")).toEqual([["a"]]);
    expect(S.dockedRows([], null)).toEqual([]);
  });
  it("the grid reads it (and not while a pane is dragged)", () => {
    const grid = code("components/grid/TerminalGrid.tsx");
    expect(grid).toContain("return docked && !drag ? dockedRows(out, focused) : out;");
  });
});

function useDispatchSettings(grace: number) {
  S.useDispatch.setState({ settings: { grace_s: grace, start_new: true, ask_if_working: false, model: "auto" } });
}
