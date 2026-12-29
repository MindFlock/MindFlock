/** Judge 10 D3: "Move it…" stays reachable after the "You sent" line has
 * gone, from the session a send wrongly started or joined and from what you
 * sent (Dispatch's trail), and it offers "Keep it as an idea" beside the
 * sessions. A wrong place is often seen only once the agent has answered:
 * before, the line went with the reply and Move it… went with it, and a
 * session Dispatch started never offered it at all. The server is mocked. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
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

const TS = await import("../lib/tileSent");
const MV = await import("../components/dispatch/sentMove");
const MS = await import("../components/dispatch/MoveSent");
const S = await import("../components/dispatch/dispatchStore");
const DSP = await import("../components/dispatch/Dispatch");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const render = (el: ReturnType<typeof h>) => renderToStaticMarkup(h(QueryClientProvider, { client: new QueryClient() }, el));
const textOf = (html: string) => html.replace(/<[^>]*>/g, "");

type Piece = import("../components/dispatch/dispatchStore").DPiece;
const piece = (over: Partial<Piece>): Piece => ({
  id: "p1",
  quote: "Fix the typo in the README footer",
  text: "Fix the typo in the README footer",
  to: { kind: "new", title: "fix-readme-footer" },
  why: "nothing running fits",
  state: "sent",
  undo: { can: false, words: "fix-readme-footer started; it can't be taken back now." },
  ...over,
});

beforeEach(() => {
  apiMock.mockReset();
  TS.dropSent();
  S.resetDispatch();
});

describe("the move outlives the You sent line", () => {
  it("the line goes with the reply, the words stay for Move it…, and the line never comes back", () => {
    TS.noteSent("worker-api", "Use the cache we already have", 0);
    expect(TS.sentLine("worker-api", { state: "working" }, 7_000)).toBe("Use the cache we already have");
    // The reply is in: no line…
    expect(TS.sentLine("worker-api", { state: "idle" }, 60_000)).toBeNull();
    // …but Move it… still has the words,
    expect(TS.sentEntry("worker-api", 60_000)?.text).toBe("Use the cache we already have");
    // and the line stays gone when the agent works again on something else.
    expect(TS.sentLine("worker-api", { state: "working" }, 90_000)).toBeNull();
    // Long after, it is let go.
    expect(TS.sentEntry("worker-api", TS.MOVE_KEEP_MS + 1)).toBeNull();
  });

  it("the tile still draws Move it… once its line has gone, with Keep it as an idea in its menu", () => {
    TS.noteSent("worker-api", "Use the cache we already have");
    TS.sentLine("worker-api", { state: "idle" }, Date.now() + TS.SENT_GRACE_MS + 1);
    expect(TS.sentLine("worker-api", { state: "idle" })).toBeNull();
    expect(textOf(render(h(MS.MoveSent, { title: "worker-api" })))).toBe("Move it…");
    expect(code("components/grid/Pane.tsx")).toContain("(status.sentence.startsWith(SENT_PREFIX) || sentEntry(title)) ? <MoveSent title={title} /> : null");
    expect(code("components/dispatch/MoveSent.tsx")).toContain('{ id: "idea", label: KEEP_AS_IDEA, icon: "idea" as IconName, onSelect: () => void go({ kind: "idea" }) }');
    expect(MV.KEEP_AS_IDEA).toBe("Keep it as an idea");
  });
});

describe("the session a send wrongly started", () => {
  it("a piece that started a session notes it there, with the piece, so Move it… moves that piece", async () => {
    vi.useFakeTimers();
    try {
      const at = Date.now() / 1000;
      apiMock.mockResolvedValueOnce({ batch: { id: "b7", at, head: "", pieces: [piece({ state: "waiting", undo: { can: true, words: "" } })] } });
      await S.useDispatch.getState().send("Fix the typo in the README footer");
      expect(TS.sentEntry("fix-readme-footer")).toBeNull();
      apiMock.mockResolvedValueOnce({ batch: { id: "b7", at, head: "", pieces: [piece({ result: { session: "fix-readme-footer" } })] } });
      await vi.advanceTimersByTimeAsync(1100);
      expect(TS.sentEntry("fix-readme-footer")).toMatchObject({ text: "Fix the typo in the README footer", from: { batch: "b7", piece: "p1" } });
    } finally {
      vi.useRealTimers();
    }
  });

  it("a batch seen first on a reload keeps its own time: an old send offers nothing", () => {
    expect(S.landedSessions(piece({}))).toEqual(["fix-readme-footer"]);
    expect(S.landedSessions(piece({ state: "stopping" }))).toEqual([]);
    expect(code("components/dispatch/dispatchStore.ts")).toContain("noteSent(title, p.text, before ? Date.now() : after.at * 1000, { batch: after.id, piece: p.id });");
  });

  it("Keep it as an idea moves the piece itself (its session is stopped, as Undo would)", async () => {
    TS.noteSent("fix-readme-footer", "Fix the typo in the README footer", Date.now(), { batch: "b7", piece: "p1" });
    apiMock.mockResolvedValueOnce({ batch: { id: "b7", pieces: [{ id: "p1", state: "waiting", stopping: { words: "Stopping fix-readme-footer…" } }] } });
    const moved = await MV.moveSent("fix-readme-footer", TS.sentEntry("fix-readme-footer")!, { kind: "idea" });
    expect(apiMock).toHaveBeenCalledWith("/api/dispatch/b7/p1/move", { method: "POST", json: { to: { kind: "idea" } } });
    expect(moved.words).toBe("Kept as an idea in Your list. Stopping fix-readme-footer…");
    expect(TS.sentEntry("fix-readme-footer")).toBeNull();
  });

  it("an agent that already acted on the piece: said, and sent only when asked again", async () => {
    TS.noteSent("worker-api", "Use the cache", Date.now(), { batch: "b8", piece: "p2" });
    const words = "worker-api already acted on it. Nothing there is undone. Send it to billing-export anyway?";
    apiMock.mockRejectedValueOnce(new FakeApiError(409, words, { acted: true, error: words }));
    const to = { kind: "session" as const, title: "billing-export" };
    await expect(MV.moveSent("worker-api", TS.sentEntry("worker-api")!, to)).rejects.toMatchObject({ message: words, to });
    apiMock.mockResolvedValueOnce({ batch: { id: "b8", pieces: [] } });
    await MV.moveSent("worker-api", TS.sentEntry("worker-api")!, to, true);
    expect(apiMock.mock.calls[1]).toEqual(["/api/dispatch/b8/p2/move", { method: "POST", json: { to, anyway: true } }]);
  });

  it("a send that was not Dispatch's keeps the session move, and can be kept as an idea too", async () => {
    TS.noteSent("worker-api", "Use the cache", 5_000);
    apiMock.mockResolvedValueOnce({ plan: "unqueued", words: "Moved to Your list. It never reached worker-api.", to: "" });
    const moved = await MV.moveSent("worker-api", TS.sentEntry("worker-api", 6_000)!, { kind: "idea" });
    expect(apiMock).toHaveBeenCalledWith("/api/router/move", { method: "POST", json: { from: "worker-api", text: "Use the cache", to: { kind: "idea" }, sent_at: 5 } });
    expect(moved).toEqual({ words: "Moved to Your list. It never reached worker-api.", to: "" });
  });
});

describe("what you sent: Dispatch's trail", () => {
  const row = (p: Piece) => render(h(DSP.PieceRow, { batch: "b7", piece: p, byTitle: new Map(), onCorrect: () => {} }));

  it("a piece that landed (started a session, typed in, queued) offers Move it…, past its Undo", () => {
    expect(textOf(row(piece({})))).toContain("Move it…");
    expect(textOf(row(piece({ to: { kind: "session", title: "worker-api" } })))).toContain("Move it…");
    expect(DSP.movesLanded({ state: "queued" })).toBe(true);
  });

  it("a held, taken-back or failed piece is sent elsewhere, not moved", () => {
    expect(DSP.movesLanded({ state: "held" })).toBe(false);
    expect(DSP.movesLanded({ state: "undone" })).toBe(false);
    expect(textOf(row(piece({ state: "undone", undo: { can: false, words: "Taken back." } })))).toContain("Elsewhere…");
    expect(code("components/dispatch/Dispatch.tsx")).toContain('label: moves ? KEEP_AS_IDEA : "Save as an idea"');
  });
});
