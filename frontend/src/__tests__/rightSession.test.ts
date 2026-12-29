/** Wave 1.28, the right session: Move it… on a tile's "You sent: …" line
 * (lib/tileSent, dispatch/sentMove, dispatch/MoveSent), Dispatch's "Send
 * without undoing" after a move the first agent already acted on, and the
 * quiet "This looks like api-auth's work" line under a session's message
 * box (dispatch/elsewhere, dispatch/ElsewhereHint). The server is mocked. */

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
const TILE = await import("../lib/tileState");
const MV = await import("../components/dispatch/sentMove");
const MS = await import("../components/dispatch/MoveSent");
const EW = await import("../components/dispatch/elsewhere");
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

beforeEach(() => {
  apiMock.mockReset();
  TS.dropSent();
  EW.resetElsewhere();
  S.resetDispatch();
});

describe("the You sent memory (lib/tileSent)", () => {
  it("keeps the words and when, and tileState still reads it", () => {
    TS.noteSent("api-auth", "  Make the reset   tokens last 15 minutes ", 1000);
    expect(TS.sentEntry("api-auth", 2000)).toEqual({ text: "Make the reset tokens last 15 minutes", at: 1000 });
    expect(TILE.sentLine("api-auth", { state: "working" }, 2000)).toBe("Make the reset tokens last 15 minutes");
    TILE.dropSent("api-auth");
    expect(TS.sentEntry("api-auth")).toBeNull();
  });

  it("tells a listener when a send is noted or moved", () => {
    const seen: number[] = [];
    const off = TS.onSentChange(() => seen.push(1));
    TS.noteSent("a", "x");
    TS.dropSent("a");
    off();
    TS.noteSent("a", "y");
    expect(seen.length).toBe(2);
  });
});

describe("Move it… (dispatch/sentMove)", () => {
  it("asks the server to move the words, with when they went, and the tile follows", async () => {
    TS.noteSent("docs-refresh", "Rebuild the search index", 5_000);
    apiMock.mockResolvedValueOnce({ plan: "tell", words: "Moved to search-index. docs-refresh was told to disregard it.", to: "search-index" });
    const moved = await MV.moveSent("docs-refresh", TS.sentEntry("docs-refresh", 6_000)!, { kind: "session", title: "search-index" });
    expect(apiMock).toHaveBeenCalledWith("/api/router/move", {
      method: "POST",
      json: { from: "docs-refresh", text: "Rebuild the search index", to: { kind: "session", title: "search-index" }, sent_at: 5 },
    });
    expect(moved.words).toBe("Moved to search-index. docs-refresh was told to disregard it.");
    expect(TS.sentEntry("docs-refresh")).toBeNull();
    expect(TS.sentEntry("search-index")?.text).toBe("Rebuild the search index");
  });

  it("an agent that already acted: says so, and sends only when asked again with anyway", async () => {
    TS.noteSent("docs-refresh", "Rebuild the search index", 5_000);
    const words = "docs-refresh already acted on it. Nothing there is undone. Send it to search-index anyway?";
    apiMock.mockRejectedValueOnce(new FakeApiError(409, words, { acted: true, error: words }));
    const to = { kind: "session" as const, title: "search-index" };
    await expect(MV.moveSent("docs-refresh", TS.sentEntry("docs-refresh", 6_000)!, to)).rejects.toMatchObject({ message: words, to });
    expect(TS.sentEntry("docs-refresh", 6_000)).not.toBeNull(); // nothing moved yet
    apiMock.mockResolvedValueOnce({ plan: "acted", words: "Sent to search-index too.", to: "search-index" });
    await MV.moveSent("docs-refresh", TS.sentEntry("docs-refresh", 6_000)!, to, true);
    expect(apiMock.mock.calls[1][1].json.anyway).toBe(true);
  });

  it("draws Move it… only while the tile remembers a send", () => {
    expect(render(h(MS.MoveSent, { title: "api-auth" }))).toBe("");
    TS.noteSent("api-auth", "Make the reset tokens last 15 minutes");
    expect(textOf(render(h(MS.MoveSent, { title: "api-auth" })))).toBe("Move it…");
  });

  it("the tile line carries it while it says You sent, never on someone else's session", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("after={!theirs && (status.sentence.startsWith(SENT_PREFIX) || sentEntry(title)) ? <MoveSent title={title} /> : null}");
    expect(code("components/grid/PaneStatus.tsx")).toContain('<span className="tile-status-after">{after}</span>');
  });

  it("the Queue box notes what it sent, so its tile offers Move it…", () => {
    expect(code("components/grid/QueueTab.tsx")).toContain("noteSent(title, text);");
  });
});

describe("Dispatch: Send without undoing", () => {
  it("a move refused because the agent acted offers to send anyway", async () => {
    const words = "api-auth already acted on it. Nothing there is undone. Send it to your ideas anyway?";
    apiMock.mockRejectedValueOnce(new FakeApiError(409, words, { acted: true, error: words }));
    apiMock.mockResolvedValueOnce({ batch: { id: "b1", text: "", at: 0, pieces: [], head: "" } });
    await S.useDispatch.getState().move("b1", "p1", { kind: "idea" });
    const st = S.useDispatch.getState();
    expect(S.noteFor(st, "b1", "p1")).toBe(words);
    expect(S.offerFor(st, "b1", "p1")).toEqual({ kind: "idea" });
    apiMock.mockResolvedValueOnce({ batch: { id: "b1", text: "", at: 0, pieces: [], head: "" } });
    await S.useDispatch.getState().move("b1", "p1", { kind: "idea" }, false, true);
    expect(apiMock).toHaveBeenLastCalledWith("/api/dispatch/b1/p1/move", { method: "POST", json: { to: { kind: "idea" }, anyway: true } });
    expect(S.offerFor(S.useDispatch.getState(), "b1", "p1")).toBeNull();
  });

  it("the piece row draws the offer under the server's words", () => {
    expect(code("components/dispatch/Dispatch.tsx")).toContain("d.move(batch, p.id, offer, false, true)");
    expect(DSP.PieceRow).toBeTypeOf("function");
  });
});

describe("the quiet line (dispatch/elsewhere)", () => {
  it("asks the server with the words and the session, and shows its hint", async () => {
    apiMock.mockResolvedValueOnce({ hint: { title: "api-auth", line: "This looks like api-auth's work. Send it there instead", how: "words" } });
    const hint = await EW.fetchElsewhere("docs-refresh", "The password reset tokens should expire");
    expect(apiMock).toHaveBeenCalledWith("/api/router/elsewhere", { method: "POST", json: { text: "The password reset tokens should expire", here: "docs-refresh" } });
    expect(hint?.title).toBe("api-auth");
  });

  it("never for a short text, and never again once ignored for that text", async () => {
    expect(await EW.fetchElsewhere("docs-refresh", "go")).toBeNull();
    EW.dismissElsewhere("docs-refresh", "The password reset tokens should expire");
    expect(await EW.fetchElsewhere("docs-refresh", "the password  reset tokens should expire")).toBeNull();
    expect(apiMock).not.toHaveBeenCalled();
    // Another box, the same words: still asked.
    apiMock.mockResolvedValueOnce({ hint: null });
    await EW.fetchElsewhere("flaky-ci", "The password reset tokens should expire");
    expect(apiMock).toHaveBeenCalledTimes(1);
  });

  it("a server that can't answer is no hint, never an error", async () => {
    apiMock.mockRejectedValueOnce(new Error("offline"));
    expect(await EW.fetchElsewhere("docs-refresh", "The password reset tokens should expire")).toBeNull();
  });

  it("the boxes never wait on it: sending ignores the hint for that text", () => {
    const q = code("components/grid/QueueTab.tsx");
    expect(q).toContain("dismissElsewhere(title, text);");
    expect(q).toContain("<ElsewhereHint");
    const sky = code("components/flights/useChainMenu.tsx");
    expect(sky).toContain("<ElsewhereHint");
    expect(sky).toContain("dismissElsewhere(title, text);");
  });
});

describe("Move it… lists the likeliest session first", () => {
  it("asks the router (words only) and never offers the session it came from", async () => {
    apiMock.mockResolvedValueOnce({ target: "worker-api", choices: ["worker-api", "api-auth", "docs-refresh"] });
    expect(await MV.likelyHome("worker-api", "The password reset tokens should expire")).toBe("api-auth");
    expect(apiMock).toHaveBeenCalledWith("/api/router/route", { method: "POST", json: { text: "The password reset tokens should expire" } });
    apiMock.mockRejectedValueOnce(new Error("offline"));
    expect(await MV.likelyHome("worker-api", "x")).toBe("");
  });
});

describe("typing is never slowed or broken by the hint", () => {
  it("the hint's effect sets no state of its own: only the timer's answer does", () => {
    // Seen in the preview: setHint(null) inside the effect, on every
    // keystroke, ran React past its update limit and lost a typed letter.
    const src = code("components/dispatch/ElsewhereHint.tsx");
    const effect = src.slice(src.indexOf("useEffect(() => {"), src.indexOf("}, [here, text]);"));
    expect(effect).toContain("if (live) setGot({ here, text, hint });");
    expect(effect.replace("if (live) setGot({ here, text, hint });", "").replace(/setTimeout\(/g, "")).not.toMatch(/\bset[A-Z]\w*\(/);
    expect(code("components/dispatch/MoveSent.tsx")).toContain("useSyncExternalStore(onSentChange, () => sentEntry(title), () => sentEntry(title))");
  });
});
