/** The Router window (components/router): the pure side — what a pick does,
 * the buttons a not-sure pick offers, the words on a bubble — and its
 * wiring into the top bar, the palette and the keymap. */

/// <reference types="vite/client" />
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
const apiMock = vi.fn();
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => apiMock(...a), ApiError: class extends Error {} }));

const m = await import("../components/router/routerModel");
const { useRouterUi, openRouter, toggleRouter } = await import("../lib/promptRouter");
const { KEYMAP } = await import("../lib/keymap");

const pick = (over: Partial<import("../components/router/routerModel").RoutePick> = {}) =>
  m.toPick({ target: "docs", confidence: "high", how: "model", choices: ["docs", "app", "voice"], reason: "about docs", ...over }, "typed");

describe("toPick / toItem / toState", () => {
  it("keeps only well-formed fields", () => {
    const p = m.toPick({ target: 5, confidence: "very", choices: ["a", 3, "", "b", "c", "d"], how: "magic", repo: { kind: "repo", path: "/r/app", name: "app" } }, "hi");
    expect(p).toMatchObject({ target: null, confidence: "low", how: "none", text: "hi", choices: ["a", "b", "c"] });
    expect(p.repo).toEqual({ kind: "repo", path: "/r/app", name: "app", why: "" });
    expect(m.toPick(null, "x").repo).toBeNull();
  });
  it("drops history lines without an id", () => {
    const s = m.toState({ items: [{ id: "a", text: "one", wrong: true }, { text: "no id" }, null], ask_first: true });
    expect(s.items.map((i) => i.id)).toEqual(["a"]);
    expect(s.items[0]).toMatchObject({ wrong: true, status: "sent" });
    expect(s.ask_first).toBe(true);
    expect(m.toState("garbage")).toEqual({ items: [], ask_first: false });
  });
});

describe("nextStep", () => {
  it("sends a sure pick after the Undo pause", () => {
    expect(m.nextStep(pick(), false)).toBe("countdown");
  });
  it("asks when not sure, for a new session, or when told to always ask", () => {
    expect(m.nextStep(pick({ confidence: "low" }), false)).toBe("ask");
    expect(m.nextStep(pick({ new: true, target: null }), false)).toBe("ask");
    expect(m.nextStep(pick(), true)).toBe("ask");
  });
  it("waits three seconds", () => {
    expect(m.UNDO_MS).toBe(3000);
  });
});

describe("choiceButtons", () => {
  it("leads with the pick, at most three, no repeats", () => {
    expect(m.choiceButtons({ target: "app", choices: ["docs", "app", "voice", "x"], new: false })).toEqual(["app", "docs", "voice"]);
  });
  it("leaves out the wrong one", () => {
    expect(m.choiceButtons({ target: "docs", choices: ["docs", "app"], new: false }, "docs")).toEqual(["app"]);
  });
  it("a new pick offers the sessions without a target", () => {
    expect(m.choiceButtons({ target: null, choices: ["a", "b"], new: true })).toEqual(["a", "b"]);
  });
});

describe("bubble words", () => {
  it("says how it was chosen, then why", () => {
    expect(m.whyLine({ how: "name", reason: "You named it." })).toBe("You named it");
    expect(m.whyLine({ how: "model", reason: "about speech" })).toBe("Picked by a small model — about speech");
    expect(m.whyLine({ how: "corrected", reason: "" })).toBe("You picked it after a wrong one");
  });
  it("says what happened to it", () => {
    expect(m.statusWord({ status: "sent", error: "", new: false })).toBe("");
    expect(m.statusWord({ status: "queued", error: "", new: false })).toBe("waiting its turn");
    expect(m.statusWord({ status: "started", error: "", new: true })).toBe("new session");
    expect(m.statusWord({ status: "failed", error: "paused", new: false })).toBe("didn't send: paused");
  });
  it("names where a new session would start", () => {
    expect(m.newLabel(null)).toBe("New session");
    expect(m.newLabel({ kind: "repo", path: "/r/app", name: "app", why: "" })).toBe("New session in app");
    expect(m.newLabel({ kind: "general", path: "", name: "", why: "" })).toBe("New session (General)");
  });
  it("reads a low-memory refusal and a failed send's item", () => {
    expect(m.memoryConfirmText({ result: { memory_confirm: true, message: "Memory is low" } })).toBe("Memory is low");
    expect(m.memoryConfirmText({ error: "x" })).toBe("");
    expect(m.failedItem({ item: { id: "z", status: "failed", error: "gone" } })).toMatchObject({ id: "z", error: "gone" });
  });
});

describe("requests", () => {
  it("posts to the router routes", async () => {
    apiMock.mockResolvedValueOnce({ target: "docs", confidence: "high", how: "name", text: "Add a FAQ" });
    const p = await m.routePrompt("@docs add a FAQ");
    expect(apiMock).toHaveBeenLastCalledWith("/api/router/route", expect.objectContaining({ method: "POST", json: { text: "@docs add a FAQ" } }));
    expect(p.text).toBe("Add a FAQ");
    apiMock.mockResolvedValueOnce({ item: { id: "i1", text: "x", target: "docs" } });
    const item = await m.sendRouted({ text: "x", target: "docs", how: "picked" });
    expect(item?.id).toBe("i1");
    expect(apiMock).toHaveBeenLastCalledWith("/api/router/send", { method: "POST", json: { text: "x", target: "docs", how: "picked" } });
  });
});

describe("open state and wiring", () => {
  it("opens and toggles", () => {
    openRouter();
    expect(useRouterUi.getState().open).toBe(true);
    toggleRouter();
    expect(useRouterUi.getState().open).toBe(false);
  });
  it("Alt+P, the old Router key, opens the top box (SPEC §5.6), and no other entry has Alt+P", () => {
    const k = KEYMAP.find((e) => e.id === "router");
    expect(k).toMatchObject({ key: "p", alt: true });
    expect(KEYMAP.filter((e) => e.key === "p" && e.alt && !e.shift)).toHaveLength(1);
    const km = code("lib/keymap.ts");
    const entry = km.slice(km.indexOf('id: "router",'), km.indexOf('id: "router",') + 300);
    expect(entry).toContain("run: () => _host?.togglePalette(),");
    expect(entry).toContain('"The top box (the old Router key)"');
  });
  it("is on its key and in the palette, and mounted once; the upper bar has no Router button (the top box takes its job, SPEC §5.1)", () => {
    expect(code("components/TopBar.tsx")).not.toContain('id="router-btn"');
    expect(code("components/palette/CommandPalette.tsx")).toContain("run: () => openRouter(),");
    expect(code("App.tsx")).toContain("<RouterWindow />");
  });
});

describe("one prompt for several named sessions", () => {
  // "@api-auth @billing-export pull the latest main" went to api-auth only.
  it("a pick with several targets goes to each of them", () => {
    const p = m.toPick({ target: "a", targets: ["a", "b"], confidence: "high", how: "name", reason: "You named them.", text: "Pull main" }, "@a @b pull main");
    expect(p.targets).toEqual(["a", "b"]);
    expect(m.pickTargets(p)).toEqual(["a", "b"]);
    expect(m.nextStep(p, false)).toBe("countdown");
    expect(m.pickTargets(pick())).toEqual(["docs"]);
    expect(m.toPick({ target: "a", targets: ["a"] }, "x").targets).toEqual([]);
    expect(m.namesLine(["a", "b"])).toBe("a and b");
    expect(m.namesLine(["a", "b", "c"])).toBe("a, b and c");
    expect(m.whyLine({ how: "name", reason: "You named them." })).toBe("You named it");
  });
  it("the window sends to all of them and says so before it does", () => {
    const win = code("components/router/RouterWindow.tsx");
    expect(win).toContain("for (const t of pickTargets(pick)) await sendTo(pick, typed, t, how);");
    expect(win).toContain("void sendAll(pick, typed, pick.how);");
    expect(win).toContain("namesLine(pickTargets(p.pick).map(windowName))");
    expect(win).toContain('"All " + p.pick.targets.length + ": "');
  });
});
