/** Wave 1.36, router-moment: told in time, where you type.
 *
 *  - dispatch/fits: the one answer (POST /api/router/fits), and the older
 *    routes' answers turned into it while a server has no /fits;
 *  - dispatch/tileHint: asked only after the person's own keys in a tile,
 *    once typing pauses, one request at a time; an answer for words that
 *    changed is dropped; Enter before the hint puts it on the sent line;
 *    Move it there takes the words out of the box or copies them, and says
 *    which;
 *  - dialogs/newSession/ContinueThere: sure → the line; likely → only for
 *    the project's only other session, muted;
 *  - the tile's status row gives way to the line (no new row, no height).
 *
 * The server is mocked. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";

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
const toastMock = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toastMock(...a) }));

const F = await import("../components/dispatch/fits");
const TH = await import("../components/dispatch/tileHint");
const TS = await import("../lib/tileSent");
const CT = await import("../components/dialogs/newSession/ContinueThere");

const FIT = { title: "rig::billing-export", name: "billing-export", computer: "rig", state: "idle", sure: "yes", why: "You asked about the CSV header there 20 min ago", score: 3 };

function urls(): string[] {
  return apiMock.mock.calls.map((c) => String(c[0]));
}

beforeEach(() => {
  apiMock.mockReset();
  toastMock.mockReset();
  F.resetFits();
  TH.resetTileHints();
  TS.dropSent();
});

describe("fits", () => {
  it("asks /fits and keeps at most three, never the box itself", async () => {
    apiMock.mockResolvedValueOnce({ fits: [{ ...FIT, title: "acme-api" }, FIT, { ...FIT, title: "b" }, { ...FIT, title: "c" }], here_fits: false, new: false });
    const got = await F.fetchFits({ text: "fix the csv header", want: "place", here: "acme-api" });
    expect(apiMock.mock.calls[0][0]).toBe("/api/router/fits");
    expect(apiMock.mock.calls[0][1].json).toEqual({ text: "fix the csv header", want: "place", here: "acme-api" });
    expect(got.fits.map((f) => f.title)).toEqual(["rig::billing-export", "b"]);
    expect(got.fits[0].computer).toBe("rig");
  });

  it("a tile hears only a sure answer", async () => {
    apiMock.mockResolvedValueOnce({ fits: [{ ...FIT, sure: "likely" }], here_fits: false, new: false });
    expect((await F.fetchFits({ text: "fix the csv header", want: "tile", here: "acme-api" })).fits).toEqual([]);
  });

  it("without /fits it asks elsewhere, and says what you last asked there", async () => {
    apiMock.mockRejectedValueOnce(new FakeApiError(404, "Not Found", null));
    apiMock.mockResolvedValueOnce({ hint: { title: "rig::billing-export", line: "x", how: "words" } });
    const rows = [{ title: "rig::billing-export", device: "rig", device_label: "rig", display_title: "billing-export", last_prompt: "add the CSV header to the invoices export", activity: "working" }];
    const got = await F.fetchFits({ text: "fix the csv header", want: "tile", here: "acme-api" }, rows);
    expect(urls()).toEqual(["/api/router/fits", "/api/router/elsewhere"]);
    expect(got.fits[0]).toMatchObject({ name: "billing-export", computer: "rig", state: "working", sure: "yes" });
    expect(got.fits[0].why).toBe("You last asked it: add the CSV header to the invoices export");
    // Asked once: the next question goes straight to the older route.
    apiMock.mockResolvedValueOnce({ hint: null });
    await F.fetchFits({ text: "something else entirely", want: "tile", here: "acme-api" }, rows);
    expect(urls().slice(2)).toEqual(["/api/router/elsewhere"]);
  });

  it("without /fits a new one asks the route pick, sure only when high", async () => {
    apiMock.mockRejectedValueOnce(new FakeApiError(404, "Not Found", null));
    apiMock.mockResolvedValueOnce({ target: "billing-export", new: false, confidence: "medium" });
    const got = await F.fetchFits({ text: "fix the csv header", want: "new" }, [{ title: "billing-export" }]);
    expect(urls()).toEqual(["/api/router/fits", "/api/router/route"]);
    expect(got.fits[0]).toMatchObject({ title: "billing-export", sure: "likely", computer: "" });
  });

  it("an error is no answer", async () => {
    apiMock.mockRejectedValueOnce(new FakeApiError(500, "boom", null));
    expect(await F.fetchFits({ text: "fix the csv header", want: "place" })).toEqual(F.NO_FITS);
  });

  it("the tile line names the computer only when it is another one", () => {
    expect(F.tileLine(FIT)).toBe("This looks like billing-export's work, on rig");
    expect(F.tileLine({ ...FIT, computer: "" })).toBe("This looks like billing-export's work");
  });
});

describe("tile hint", () => {
  afterEach(() => vi.useRealTimers());

  function answer(box: string, fits: object[]) {
    apiMock.mockImplementation((url: string) => {
      if (url.endsWith("/box")) return Promise.resolve({ text: box });
      if (url === "/api/router/fits") return Promise.resolve({ fits, here_fits: false, new: false });
      return Promise.resolve({});
    });
  }

  it("asks only once typing pauses, after the person's own keys", async () => {
    vi.useFakeTimers();
    answer("fix the csv header in export", [FIT]);
    for (const ch of "fix the csv") TH.noteAgentKeys("acme-api", ch);
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS - 50);
    expect(apiMock).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(100);
    expect(urls()).toEqual(["/api/instances/acme-api/box", "/api/router/fits"]);
    expect(TH.tileHint("acme-api")?.fit.name).toBe("billing-export");
    // Nothing more without keys: no polling.
    await vi.advanceTimersByTimeAsync(60_000);
    expect(apiMock).toHaveBeenCalledTimes(2);
  });

  it("a key hides the line and drops an answer for words that changed", async () => {
    vi.useFakeTimers();
    let release: (v: unknown) => void = () => {};
    apiMock.mockImplementation((url: string) => {
      if (url.endsWith("/box")) return new Promise((r) => (release = () => r({ text: "fix the csv header in export" })));
      return Promise.resolve({ fits: [FIT], here_fits: false, new: false });
    });
    TH.noteAgentKeys("acme-api", "x");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    TH.noteAgentKeys("acme-api", "y"); // typed on while the box was read
    release(null);
    await vi.advanceTimersByTimeAsync(0);
    expect(TH.tileHint("acme-api")).toBeNull();
  });

  it("one request at a time per tile", async () => {
    vi.useFakeTimers();
    let open = 0;
    let most = 0;
    apiMock.mockImplementation((url: string) => {
      if (!url.endsWith("/box")) return Promise.resolve({ fits: [], here_fits: null, new: true });
      open++;
      most = Math.max(most, open);
      return new Promise((r) => setTimeout(() => (open--, r({ text: "fix the csv header" })), 2000));
    });
    TH.noteAgentKeys("acme-api", "a");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    TH.noteAgentKeys("acme-api", "b");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    await vi.advanceTimersByTimeAsync(5000);
    expect(most).toBe(1);
  });

  it("short or unreadable boxes are never asked about", async () => {
    vi.useFakeTimers();
    answer("ok", [FIT]);
    TH.noteAgentKeys("acme-api", "o");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    expect(urls()).toEqual(["/api/instances/acme-api/box"]);
    expect(TH.tileHint("acme-api")).toBeNull();
  });

  it("× closes it for those words in that tile", async () => {
    vi.useFakeTimers();
    answer("fix the csv header in export", [FIT]);
    TH.noteAgentKeys("acme-api", "f");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    apiMock.mockClear();
    TH.dismissTileHint("acme-api");
    expect(TH.tileHint("acme-api")).toBeNull();
    // Closing it is a correction: those words were not billing-export's.
    expect(urls()).toEqual(["/api/router/learn"]);
    expect(apiMock.mock.calls[0][1].json).toEqual({ text: "fix the csv header in export", away: "rig::billing-export" });
    TH.noteAgentKeys("acme-api", " ");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    expect(TH.tileHint("acme-api")).toBeNull();
  });

  it("Enter after the hint puts it on the sent line, with what was sent", async () => {
    vi.useFakeTimers();
    answer("fix the csv header in export", [FIT]);
    TH.noteAgentKeys("acme-api", "f");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    TH.noteAgentKeys("acme-api", "\r");
    expect(TH.tileHint("acme-api")).toBeNull();
    expect(TH.sentFit("acme-api")?.fit.title).toBe("rig::billing-export");
    expect(TS.sentEntry("acme-api")?.text).toBe("fix the csv header in export");
  });

  it("keys after the last read: Enter asks about the keys, not the old read", async () => {
    vi.useFakeTimers();
    answer("fix the csv", []);
    for (const ch of "fix the csv") TH.noteAgentKeys("acme-api", ch);
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS + 10);
    apiMock.mockReset();
    answer("", [FIT]);
    for (const ch of " header now") TH.noteAgentKeys("acme-api", ch);
    TH.noteAgentKeys("acme-api", "\r");
    await vi.advanceTimersByTimeAsync(0);
    expect(apiMock.mock.calls[0][1].json.text).toBe("fix the csv header now");
  });

  it("Enter before any read asks about the keys typed", async () => {
    vi.useFakeTimers();
    answer("", [FIT]);
    for (const ch of "fix the csv header") TH.noteAgentKeys("acme-api", ch);
    TH.noteAgentKeys("acme-api", "\r");
    await vi.advanceTimersByTimeAsync(0);
    expect(apiMock.mock.calls[0][1].json).toMatchObject({ text: "fix the csv header", want: "tile", here: "acme-api" });
    expect(TH.sentFit("acme-api")?.text).toBe("fix the csv header");
  });

  it("the terminal's own replies are no keys and never ask", async () => {
    vi.useFakeTimers();
    answer("fix the csv header in export", [FIT]);
    for (const reply of ["\x1b[?1;2c", "\x1b[>0;276;0c", "\x1b[I", "\x1b[O", "\x1b[12;40R", "\x1b]11;rgb:0000/0000/0000\x07", "\x1b[I\x1b[O"]) {
      expect(TH.isPersonKey(reply)).toBe(false);
      TH.noteAgentKeys("billing-export", reply);
    }
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS * 3);
    expect(apiMock).not.toHaveBeenCalled();
    for (const key of ["a", "\r", "\x7f", "\x1b[D", "\x1b[A", "\x15", "\x1b"]) expect(TH.isPersonKey(key)).toBe(true);
  });

  it("a reply while the box is read does not drop the answer", async () => {
    vi.useFakeTimers();
    answer("fix the csv header in export", [FIT]);
    TH.noteAgentKeys("acme-api", "f");
    await vi.advanceTimersByTimeAsync(TH.TILE_WAIT_MS - 10);
    TH.noteAgentKeys("acme-api", "\x1b[O");
    await vi.advanceTimersByTimeAsync(50);
    expect(TH.tileHint("acme-api")?.fit.name).toBe("billing-export");
  });

  it("the key buffer forgets an arrow-edited line", () => {
    expect(TH.bufStep("", true, "abc")).toEqual({ buf: "abc", ok: true });
    expect(TH.bufStep("abc", true, "\x7f")).toEqual({ buf: "ab", ok: true });
    expect(TH.bufStep("abc", true, "\x1b[D").ok).toBe(false);
    expect(TH.bufStep("abc", false, "\x15")).toEqual({ buf: "", ok: true });
  });

  it("Move it there takes the words out, sends them and offers Undo", async () => {
    apiMock.mockImplementation((url: string) => {
      if (url.endsWith("/box/take")) return Promise.resolve({ taken: true, why: "" });
      return Promise.resolve({ item: { status: "sent" } });
    });
    const ok = await TH.moveFromBox("acme-api", { text: "fix the csv header", fit: { ...FIT, state: "idle", sure: "yes" } as never });
    expect(ok).toBe(true);
    expect(urls()).toEqual(["/api/instances/acme-api/box/take", "/api/router/send", "/api/router/learn"]);
    expect(apiMock.mock.calls[1][1].json).toMatchObject({ text: "fix the csv header", target: "rig::billing-export", how: "tile" });
    // Typed here, belonged there: the router learns it (no other route sees it).
    expect(apiMock.mock.calls[2][1].json).toEqual({ text: "fix the csv header", away: "acme-api", to: "rig::billing-export" });
    expect(toastMock.mock.calls[0][0]).toBe("Moved to billing-export on rig: taken out of this box.");
    expect(toastMock.mock.calls[0][1].action.label).toBe("Undo");
    expect(TS.sentEntry("rig::billing-export")?.text).toBe("fix the csv header");
  });

  it("words it can't take out safely are copied, and it says so", async () => {
    apiMock.mockImplementation((url: string) => {
      if (url.endsWith("/box/take")) return Promise.resolve({ taken: false, why: "the cursor isn't at the end of them" });
      return Promise.resolve({});
    });
    await TH.moveFromBox("acme-api", { text: "fix the csv header", fit: FIT as never });
    expect(toastMock.mock.calls[0][0]).toBe("Copied to billing-export on rig. It is still in this box: clear it before Enter.");
    expect(toastMock.mock.calls[0][1].message).toBe("Not taken out: the cursor isn't at the end of them.");
  });

  it("a failed send puts taken words back", async () => {
    apiMock.mockImplementation((url: string) => {
      if (url.endsWith("/box/take")) return Promise.resolve({ taken: true });
      if (url === "/api/router/send") return Promise.reject(new FakeApiError(502, "not connected", null));
      return Promise.resolve({ put: true });
    });
    expect(await TH.moveFromBox("acme-api", { text: "fix the csv header", fit: FIT as never })).toBe(false);
    expect(urls()).toEqual(["/api/instances/acme-api/box/take", "/api/router/send", "/api/instances/acme-api/box/put"]);
  });

  it("a closed session is reopened with the words", async () => {
    apiMock.mockImplementation((url: string) => Promise.resolve(url.endsWith("/box/take") ? { taken: true } : { title: "billing-export-2" }));
    await TH.moveFromBox("acme-api", { text: "fix the csv header", fit: { ...FIT, title: "billing-export", state: "closed" } as never });
    expect(urls()[1]).toBe("/api/instances/billing-export/revive-send");
    expect(TS.sentEntry("billing-export-2")).not.toBeNull();
  });
});

describe("continue there (New)", () => {
  const rows = [
    { title: "billing-export", path: "/w/acme-api" },
    { title: "docs", path: "/w/docs" },
  ];

  it("sure → offered", () => {
    expect(CT.offerFor([FIT as never], rows, "/w/acme-api")?.tone).toBe("sure");
  });

  it("likely → only the project's one other session, muted", () => {
    const likely = { ...FIT, title: "billing-export", sure: "likely" } as never;
    expect(CT.offerFor([likely], rows, "/w/acme-api")?.tone).toBe("muted");
    expect(CT.offerFor([likely], [...rows, { title: "other", path: "/w/acme-api" }], "/w/acme-api")).toBeNull();
    expect(CT.offerFor([likely], rows, "")).toBeNull();
  });

  it("says who is on it, where, and why", () => {
    expect(CT.continueWords(FIT)).toBe("billing-export is on this, on rig: you asked about the CSV header there 20 min ago");
  });

  it("Start past the offer tells the router once: start new anyway", () => {
    apiMock.mockResolvedValue({ ok: true });
    CT.setShownOffer(null);
    CT.noteStartedAnyway("fix the csv header");
    expect(urls()).toEqual([]);
    CT.setShownOffer({ text: "fix the csv header", title: "billing-export" });
    CT.noteStartedAnyway("something else");
    expect(urls()).toEqual([]);
    CT.noteStartedAnyway("  fix the csv header ");
    expect(urls()).toEqual(["/api/router/learn"]);
    expect(apiMock.mock.calls[0][1].json).toEqual({ text: "fix the csv header", away: "billing-export" });
    CT.noteStartedAnyway("fix the csv header");
    expect(urls()).toEqual(["/api/router/learn"]);
  });

  it("learn is fire and forget: nothing without a place, an older computer's 404 is no error", async () => {
    F.learnRouter({ text: "x y" });
    F.learnRouter({ text: "  ", away: "a" });
    expect(urls()).toEqual([]);
    apiMock.mockRejectedValueOnce(new FakeApiError(404, "Not Found", null));
    expect(() => F.learnRouter({ text: "x y", away: "a" })).not.toThrow();
    await Promise.resolve();
    expect(urls()).toEqual(["/api/router/learn"]);
  });

  it("nothing until it has been asked", () => {
    const html = renderToStaticMarkup(h(CT.ContinueThere, { text: "fix the csv header", repoPath: "", rows: [], onDone: () => {} }));
    expect(html).toBe("");
  });
});

describe("the tile's line keeps its place", () => {
  it("takes the status row's place: no new row, no height", () => {
    const status = code("components/grid/PaneStatus.tsx");
    expect(status).toMatch(/\) : hint \? \(\s*hint\s*\) : \(/);
    const sheet = css("components/dispatch/tileHint.css");
    expect(sheet).not.toMatch(/height\s*:/);
    expect(code("components/dispatch/TileLine.tsx")).toContain('className="tile-status tile-hint"');
  });

  it("its buttons take no key and no focus", () => {
    const src = code("components/dispatch/TileLine.tsx");
    expect(src.match(/tabIndex=\{-1\}/g)?.length).toBeGreaterThanOrEqual(4);
    expect(src).toContain("onMouseDown={keepFocus}");
  });

  it("the keys reach the hint only after they went to the agent", () => {
    const term = code("lib/terminals.ts");
    const sent = term.indexOf("if (canSend()) ws!.send(data);");
    const heard = term.indexOf("for (const fn of agentKeyListeners)");
    expect(sent).toBeGreaterThan(0);
    expect(heard).toBeGreaterThan(sent);
  });
});
