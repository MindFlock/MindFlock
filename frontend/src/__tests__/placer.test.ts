/** T-056: the 0.x prompt window is gone and its engine sits under the top
 * box (components/omnibox/placer.ts). What it did, and where each thing
 * went:
 *
 *   type once, it goes to the right session, Undo  → the top box (Enter, 5 s, Undo)
 *   "@a @b text" goes to each                      → the top box (thoughts.leadingNames)
 *   not sure → pick a session or a new one         → the top box's held piece, the work box's Wrong one?
 *   the history, open a session from it            → Recently sent, in the top box
 *   Wrong one? on something already sent           → Recently sent's Wrong one?
 *   Always ask before sending · Clear              → Recently sent's head
 *   low memory → Start anyway                      → the trail's Start anyway (top box)
 *
 * plus the work box's Send: the toast "Sent to api-auth" with Undo for 4 s,
 * and nothing reaches the agent before then. */

/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ALL_CODE, SRC, code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
const apiMock = vi.fn();
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => apiMock(...a), instApi: vi.fn(), ApiError: class extends Error {} }));
const toastMock = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toastMock(...a) }));

const m = await import("../components/omnibox/placer");
const T = await import("../components/omnibox/thoughts");
const { enterLine } = await import("../components/omnibox/TopBox");
const { pieceOf } = await import("../components/omnibox/serverPlaces");
const { sentLine } = await import("../lib/tileState");
const { useUi } = await import("../state/store");
const { KEYMAP } = await import("../lib/keymap");

const item = (over: Partial<import("../components/omnibox/placer").SentItem> = {}) =>
  m.toItem({ id: "i1", text: "Add a FAQ", target: "docs", how: "model", status: "sent", at: 1000, ...over })!;

describe("the server's answers, made safe", () => {
  it("keeps only well-formed pick fields", () => {
    const p = m.toPick({ target: 5, confidence: "very", choices: ["a", 3, "", "b", "c", "d"], how: "magic", repo: { kind: "repo", path: "/r/app", name: "app" } }, "hi");
    expect(p).toMatchObject({ target: null, confidence: "low", how: "none", text: "hi", choices: ["a", "b", "c"] });
    expect(p.repo).toEqual({ kind: "repo", path: "/r/app", name: "app", why: "" });
    expect(m.toPick(null, "x").repo).toBeNull();
    expect(m.toPick({ target: "a", targets: ["a"] }, "x").targets).toEqual([]);
  });
  it("drops history lines without an id", () => {
    const s = m.toState({ items: [{ id: "a", text: "one", wrong: true }, { text: "no id" }, null], ask_first: true });
    expect(s.items.map((i) => i.id)).toEqual(["a"]);
    expect(s.items[0]).toMatchObject({ wrong: true, status: "sent" });
    expect(s.ask_first).toBe(true);
    expect(m.toState("garbage")).toEqual({ items: [], ask_first: false });
  });
});

describe("Recently sent's words", () => {
  it("lists the newest 20, newest first", () => {
    const xs = Array.from({ length: 25 }, (_, i) => item({ id: "i" + i }));
    const r = m.recentFirst(xs);
    expect(m.RECENT_MAX).toBe(20);
    expect(r).toHaveLength(20);
    expect(r[0].id).toBe("i24");
    expect(r[19].id).toBe("i5");
  });
  it("says how it was chosen, then why", () => {
    expect(m.whyLine({ how: "name", reason: "You named it." })).toBe("You named it");
    expect(m.whyLine({ how: "name", reason: "You named them." })).toBe("You named it");
    expect(m.whyLine({ how: "model", reason: "about speech" })).toBe("Picked by a small model — about speech");
    expect(m.whyLine({ how: "corrected", reason: "" })).toBe("You picked it after a wrong one");
  });
  // What happened to a send is its Home leg's words now (legMoving and
  // legPlace: topBoxComputers.test, dispatch.test "Home's legs").
  it("says when", () => {
    const now = 10_000_000_000;
    expect(m.agoWords(now / 1000 - 5, now)).toBe("just now");
    expect(m.agoWords(now / 1000 - 4 * 60, now)).toBe("4 min ago");
    expect(m.agoWords(now / 1000 - 2 * 3600, now)).toBe("2 h ago");
    expect(m.agoWords(now / 1000 - 86400, now)).toBe("yesterday");
    expect(m.agoWords(now / 1000 - 3 * 86400, now)).toBe("3 days ago");
    expect(m.agoWords(0, now)).toBe("");
  });
  // Wrong one? is Home's Move it… (dispatch.test "Move it… lists …").
  it("clips a long text for the toast", () => {
    expect(m.firstWords("  make   it\nfast ")).toBe("make it fast");
    expect(m.firstWords("x".repeat(80))).toHaveLength(60);
    expect(m.firstWords("x".repeat(80)).endsWith("…")).toBe(true);
  });
  // Its list (Wrong one?, the switch, the rows) is Home's thread now: every
  // send on every computer, with Send again and Move it… (homePane.test,
  // dispatch.test "Home's legs").
});

describe("requests", () => {
  beforeEach(() => apiMock.mockReset());
  it("route, send, history and the switch go to the router routes", async () => {
    apiMock.mockResolvedValueOnce({ target: "docs", confidence: "high", how: "name", text: "Add a FAQ" });
    const p = await m.routePrompt("@docs add a FAQ");
    expect(apiMock).toHaveBeenLastCalledWith("/api/router/route", expect.objectContaining({ method: "POST", json: { text: "@docs add a FAQ" } }));
    expect(p.text).toBe("Add a FAQ");
    apiMock.mockResolvedValueOnce({ item: { id: "i1", text: "x", target: "docs" } });
    expect((await m.sendRouted({ text: "x", target: "docs", how: "picked" }))?.id).toBe("i1");
    expect(apiMock).toHaveBeenLastCalledWith("/api/router/send", { method: "POST", json: { text: "x", target: "docs", how: "picked" } });
    apiMock.mockResolvedValueOnce({ items: [{ id: "a" }], ask_first: false });
    expect((await m.loadSent()).items).toHaveLength(1);
    expect(apiMock).toHaveBeenLastCalledWith("/api/router");
    apiMock.mockResolvedValueOnce({ items: [], ask_first: true });
    expect((await m.setAskFirst(true)).ask_first).toBe(true);
    expect(apiMock).toHaveBeenLastCalledWith("/api/router/settings", { method: "POST", json: { ask_first: true } });
  });
  // A low-memory refusal: Home's leg offers Start anyway (memoryRefusal,
  // dispatch.test "failed for memory").
});

describe("Send to a session: 4 s with Undo, then it goes", () => {
  let sent: import("../components/omnibox/placer").SendBody[];
  beforeEach(() => {
    vi.useFakeTimers();
    toastMock.mockReset();
    sent = [];
    m.setSender(async (b) => {
      sent.push(b);
      return item({ target: b.target, text: b.text });
    });
  });
  afterEach(() => {
    m.setSender(null);
    vi.useRealTimers();
  });

  it("toasts 'Sent to <session>' with Undo, and nothing reaches the session for 4 s", async () => {
    m.sendLater({ text: "make the reset tokens last 15 minutes", target: "api-auth", how: "words" });
    expect(toastMock).toHaveBeenCalledTimes(1);
    const [msg, opts] = toastMock.mock.calls[0] as [string, { duration: number; action: { label: string } }];
    expect(msg).toBe("Sent to api-auth — “make the reset tokens last 15 minutes”");
    expect(opts.action.label).toBe("Undo");
    expect(opts.duration).toBe(4000);
    expect(m.SEND_UNDO_MS).toBe(4000);
    await vi.advanceTimersByTimeAsync(3900);
    expect(sent).toEqual([]);
    await vi.advanceTimersByTimeAsync(200);
    expect(sent.map((b) => b.target)).toEqual(["api-auth"]);
  });
  it("then the tile says 'You sent: …'", async () => {
    m.sendLater({ text: "run the flaky test again", target: "flaky-ci", how: "name" });
    await vi.advanceTimersByTimeAsync(4100);
    const idle = { state: "idle", inBell: false, restartable: false, tone: "attention", label: "" } as never;
    expect(sentLine("flaky-ci", idle, Date.now())).toBe("run the flaky test again");
  });
  it("Undo inside the 4 s: it never reaches the session, and the words come back", async () => {
    const back: string[] = [];
    m.sendLater({ text: "wrong place", target: "api-auth" }, { onUndo: (t) => back.push(t) });
    const opts = toastMock.mock.calls[0][1] as { action: { onClick(): void } };
    await vi.advanceTimersByTimeAsync(2000);
    opts.action.onClick();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(sent).toEqual([]);
    expect(back).toEqual(["wrong place"]);
  });
  it("Undo after the 4 s does nothing: it already went", async () => {
    const back: string[] = [];
    const id = m.sendLater({ text: "x", target: "api-auth" }, { onUndo: (t) => back.push(t) });
    await vi.advanceTimersByTimeAsync(4100);
    expect(m.undoSend(id)).toBe(false);
    (toastMock.mock.calls[0][1] as { action: { onClick(): void } }).action.onClick();
    expect(back).toEqual([]);
    expect(sent).toHaveLength(1);
  });
  it("a failed send says so", async () => {
    m.setSender(async () => {
      throw new Error("paused");
    });
    m.sendLater({ text: "x", target: "api-auth" });
    await vi.advanceTimersByTimeAsync(4100);
    expect(toastMock).toHaveBeenLastCalledWith("Couldn't send to api-auth: paused", { error: true });
  });
});

describe("one thought for several named sessions goes to each", () => {
  // "@api-auth @billing-export pull the latest main" went to api-auth only.
  const NAMES = ["api-auth", "billing-export", "docs"];
  it("reads the names at the front", () => {
    expect(T.leadingNames("@api-auth @billing-export pull the latest main", NAMES)).toEqual({ titles: ["api-auth", "billing-export"], text: "Pull the latest main" });
    expect(T.leadingNames("@api-auth, @docs: hi", NAMES)?.titles).toEqual(["api-auth", "docs"]);
    expect(T.leadingNames("@api-auth pull main", NAMES)).toBeNull(); // one name: the usual path
    expect(T.leadingNames("@api-auth @nobody pull main", NAMES)).toBeNull(); // every name must match
    expect(T.leadingNames("@api-auth @docs", NAMES)).toBeNull(); // nothing to send
  });
  it("one place, both names; the trail names each (the engine sends to every one)", () => {
    const p = T.placeByCue("@api-auth @billing-export pull the latest main", NAMES)!;
    expect(p.to).toMatchObject({ kind: "session", title: "api-auth", also: ["billing-export"], how: "name" });
    expect(p.text).toBe("Pull the latest main");
    expect(T.placeWords(p.to!)).toBe("api-auth and billing-export");
    // The server's place for it is {kind: "session", title, also}: the
    // Enter row says both.
    expect(enterLine("one", pieceOf({ quote: "pull", to: { kind: "session", title: "api-auth", also: ["billing-export"] } }), true)).toMatch(/^Goes to api-auth and billing-export/);
  });
  it("the router's several targets become one place too", () => {
    const p = T.placeFromPick("@a @b pull", m.toPick({ target: "a", targets: ["a", "b"], confidence: "high", how: "name", text: "pull" }, "@a @b pull"));
    expect(p.to).toMatchObject({ kind: "session", title: "a", also: ["b"] });
    expect(m.pickTargets({ target: "a", targets: ["a", "b"] })).toEqual(["a", "b"]);
    expect(m.namesLine(["a", "b", "c"])).toBe("a, b and c");
  });
});

describe("Recently sent opens Home", () => {
  it("from anywhere: the palette closes and Home opens", async () => {
    const O = await import("../components/home/homeOpen");
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) });
    vi.stubGlobal("requestAnimationFrame", () => 0);
    useUi.getState().openDialogFor("palette");
    m.openRecentlySent();
    expect(useUi.getState().openDialog).toBeNull();
    expect(O.homeOnScreen()).toBe(true);
    O.closeHomeOver();
    vi.unstubAllGlobals();
  });
});

describe("no Router window, no Router word (T-056)", () => {
  it("the window, its stylesheet and its open state are gone", () => {
    expect(Object.keys(SRC).filter((p) => p.startsWith("components/router/") || p === "lib/promptRouter.ts")).toEqual([]);
    expect(ALL_CODE).not.toContain("Rout" + "erWindow");
    expect(ALL_CODE).not.toContain("openRouter");
    expect(ALL_CODE).not.toContain("router-card");
  });
  it("no UI string starts with the old window's name (the ticket's git grep)", () => {
    const needle = '"' + "Rout" + "er"; // spelled apart, so the grep finds no test either
    expect(Object.entries(SRC).filter(([, t]) => t.includes(needle))).toEqual([]);
  });
  it("Alt+P, the old key, opens the top box, and no other entry has Alt+P", () => {
    const k = KEYMAP.find((e) => e.id === "router");
    expect(k).toMatchObject({ key: "p", alt: true });
    expect(KEYMAP.filter((e) => e.key === "p" && e.alt && !e.shift)).toHaveLength(1);
    const km = code("lib/keymap.ts");
    const entry = km.slice(km.indexOf('id: "router",'), km.indexOf('id: "router",') + 300);
    expect(entry).toContain("run: () => _host?.togglePalette(),");
    expect(entry).toContain('"The top box, to tell your agents anything"');
  });
  it("Recently sent is in the palette and What's new, and opens Home; the upper bar has no Router button", () => {
    expect(code("components/TopBar.tsx")).not.toContain('id="router-btn"');
    const pal = code("components/palette/CommandPalette.tsx");
    expect(pal).toContain('label: "Recently sent…",');
    expect(pal).toContain("run: () => openRecentlySent(),");
    expect(code("components/omnibox/placer.ts")).toContain("openHome();");
    expect(code("components/whatsNew/actions.ts")).toContain("router: () => openRecentlySent(),");
  });
  it("the work box's Send and Start a new session go through Home, with its wait and Undo, never a bare send", () => {
    // The desktop walk: a session started from the top box's Start a new
    // session row was nowhere in Home's thread.
    const wb = code("components/work/WorkBox.tsx");
    expect(wb).toContain('quickStart(viaMatch ? data!.text : trimmed, { action: "continue", to: s.title })');
    expect(wb).toContain('await quickStart(trimmed, { action: "new",');
    expect(wb).not.toContain('"/api/router/send"');
    expect(wb).not.toContain('"Queued for "');
    // Home's start: an entry, Dispatch's batch followed, the notice with
    // Undo while Home is away.
    const qs = code("components/home/quickSend.ts");
    expect(qs).toContain('api<{ entry: HomeEntry }>("/api/home/start"');
    expect(qs).toContain('via: "quick",');
    expect(qs).toContain("if (!homeOnScreen()) sayQuickSent(entry);");
  });
});
