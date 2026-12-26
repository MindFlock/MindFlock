/** The selection bar and Select ▾ (T-174, SPEC §5.2.1, OD-86):
 *
 *  - Select ▾'s six state groups split the sessions with none left over, so
 *    they add up to Every session; "All waiting on you" is the server's
 *    Waiting on you group; a pick selects exactly that group;
 *  - each verb says how many it applies to, skips the rest and says which
 *    (2 working + 1 idle: Sleep applies to 1);
 *  - Message… types the text once into each, and the receipt counts
 *    ("3 of 3 sessions got it", naming any that could not take it);
 *  - Close takes the rows away at the click with one request, and one Undo
 *    reopens every one; it asks first when it would lose something;
 *  - with nothing selected the bar draws nothing;
 *  - Space and Shift+↑/↓ select from the keyboard. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const toast = vi.fn();
const api = vi.fn();
const instApi = vi.fn();
vi.mock("../lib/toast", () => ({
  toast: (...a: unknown[]) => toast(...a),
  retractToast: vi.fn(),
}));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn(), confirmPop: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
  instApi: (...a: unknown[]) => instApi(...a),
}));

const { QueryClientProvider } = await import("@tanstack/react-query");
const { queryClient } = await import("../state/queries");
const { useUi } = await import("../state/store");
const SB = await import("../components/sidebar/SelectionBar");
const SS = await import("../components/sidebar/SelectByState");
const { selectKey, selectionRowKey } = await import("../components/sidebar/Selection");

type J = import("../components/sidebar/SelectionBar").Judged;
const j = (title: string, state: J["state"], o: Partial<J> = {}): J => ({
  title,
  state,
  local: true,
  status: "running",
  canSleep: true,
  canWake: state === "asleep",
  canPause: true,
  sleepWhy: "",
  ...o,
});

const row = (title: string, o: Partial<Instance> = {}) => ({ title, status: "running", ...o }) as Instance;

beforeEach(() => {
  toast.mockReset();
  api.mockReset();
  instApi.mockReset();
  useUi.setState({ bulkSelected: new Set(), bulkAnchor: null, bulkMode: false, railOrder: [] });
  queryClient.setQueryData(["instances"], []);
});

// ---- Select ▾ ----------------------------------------------------------------

describe("Select ▾ by state", () => {
  it("puts every session in exactly one group; the groups add up to Every session", () => {
    const states = ["working", "asks", "paused", "review", "failed", "offline", "waiting", "idle", "asleep", "landed", "moving"] as const;
    const rows = states.map((s) => row("s-" + s));
    const stateOf = (i: Instance) => i.title.slice(2) as (typeof states)[number];
    for (const haveList of [true, false]) {
      const bands = new Map(haveList ? [["s-asks", "blocked" as const]] : []);
      const g = SS.groupSessions(rows, bands, haveList, stateOf);
      const sum = SS.STATE_GROUPS.reduce((n, x) => n + g[x.id].length, 0);
      expect(sum).toBe(g.all.length);
      expect(g.all.length).toBe(states.length);
      const seen = SS.STATE_GROUPS.flatMap((x) => g[x.id]);
      expect(new Set(seen).size).toBe(seen.length);
    }
  });

  it("'All waiting on you' is the server's Waiting on you group, the same number", () => {
    const rows = [row("a"), row("b"), row("c"), row("d")];
    const cards = [
      { band: "blocked" as const, session: { title: "a" } },
      { band: "to_check" as const, session: { title: "b" } },
      { band: "blocked" as const, session: { title: "b" } },
      { band: "trouble" as const, session: { title: "c" } },
      { band: "yours" as const, session: null },
    ];
    const bands = SS.bandsBySession(cards);
    expect(bands.get("b")).toBe("blocked");
    const g = SS.groupSessions(rows, bands, true, () => "idle");
    expect(g.waiting).toEqual(["a", "b"]);
    expect(g.waiting.length).toBe(cards.filter((c) => c.band === "blocked").length);
    expect(g.stopped).toEqual(["c"]);
    expect(g.idle).toEqual(["d"]);
  });

  it("finished is to check and landed; a row still being made is in none", () => {
    expect(SS.stateGroupOf("review", null, true)).toBe("finished");
    expect(SS.stateGroupOf("landed", null, true)).toBe("finished");
    expect(SS.stateGroupOf("asleep", null, true)).toBe("sleeping");
    // A sleeping session with work to check is with the sleeping ones (its icon).
    expect(SS.stateGroupOf("asleep", "to_check", true)).toBe("sleeping");
    expect(SS.stateGroupOf("waiting", null, true)).toBe("idle");
    expect(SS.stateGroupOf("asks", null, false)).toBe("waiting");
    const g = SS.groupSessions([row("p", { pending: true }), row("q")], new Map(), true, () => "review");
    expect(g.all).toEqual(["q"]);
    expect(g.finished).toEqual(["q"]);
  });

  it("each row has its count; a state with none is greyed; a pick selects exactly that group", () => {
    const g = { waiting: [], stopped: ["x"], finished: ["f1", "f2", "f3"], sleeping: [], working: ["w"], idle: [], all: ["x", "f1", "f2", "f3", "w"] };
    const picked: string[][] = [];
    const entries = SS.selectEntries(g, (t) => picked.push(t));
    const items = entries.filter((e) => e.kind !== "group") as Array<{ id: string; label: string; detail: string; disabled?: string; onSelect(): void }>;
    expect(items.map((i) => i.label)).toEqual([
      "All waiting on you",
      "All stopped or failing",
      "All finished",
      "All sleeping",
      "All working",
      "All idle or not started",
      "Every session",
    ]);
    expect(items.find((i) => i.id === "select.finished")!.detail).toBe("3");
    expect(items.find((i) => i.id === "select.sleeping")!.disabled).toBeTruthy();
    expect(items.find((i) => i.id === "select.all")!.detail).toBe("5");
    items.find((i) => i.id === "select.finished")!.onSelect();
    expect(picked).toEqual([["f1", "f2", "f3"]]);
    // Exactly those: what was picked before is let go.
    useUi.setState({ bulkSelected: new Set(["w"]), bulkMode: true });
    SS.selectExactly(["f1", "f2", "f3"]);
    expect([...useUi.getState().bulkSelected]).toEqual(["f1", "f2", "f3"]);
    expect(useUi.getState().bulkMode).toBe(true);
  });

  it("the head reads 'N selected' with Select ▾ and ✕ while picking", () => {
    expect(SS.selectedWords(3)).toBe("3 selected");
    expect(SS.selectedWords(0)).toBe("None selected");
    const head = code("components/sidebar/SidebarHead.tsx");
    expect(head).toContain("<SelectionHead sessions={sessions} />");
    expect(head).toContain("<SelectByState sessions={sessions} />");
  });
});

// ---- who each verb applies to ------------------------------------------------

describe("each verb says how many it applies to", () => {
  it("2 working + 1 idle: Sleep applies to the idle one only, and its tooltip says 1", () => {
    const rows = [j("w1", "working"), j("w2", "working"), j("idle", "idle")];
    const a = SB.sleepApplies(rows);
    expect(a.apply).toEqual(["idle"]);
    expect(a.skip.map((s) => s.title)).toEqual(["w1", "w2"]);
    const tips = SB.barTips(3, { sleep: a, wake: SB.wakeApplies(rows), pause: SB.pauseApplies(rows), route: SB.routeApplies(rows) });
    expect(tips.sleep).toContain("Puts 1 of them to sleep");
    expect(tips.pause).toContain("Pauses 2 of them at the end of their turn");
    expect(tips.wake).toBe("None of them is asleep: 3 are not asleep");
    expect(SB.doneLine("Put 1 of them to sleep", a.skip, (t) => t)).toBe("Put 1 of them to sleep · w1 and w2 are working");
  });

  it("greyed with the reason when none can", () => {
    const rows = [j("a", "working"), j("b", "asks")];
    const a = SB.sleepApplies(rows);
    expect(a.apply).toEqual([]);
    expect(SB.noneLine("None of them can sleep now", a.skip)).toBe("None of them can sleep now: 1 is working, 1 is asking you");
  });

  it("another computer's sessions are skipped where this one can't act", () => {
    const rows = [j("here", "idle"), j("pc::there", "idle", { local: false })];
    expect(SB.routeApplies(rows).apply).toEqual(["here"]);
    expect(SB.sleepApplies(rows).skip[0]).toMatchObject({ title: "pc::there", one: "is on another computer" });
    expect(SB.skippedLine(SB.routeApplies(rows).skip, (t) => t)).toBe("pc::there is on another computer");
  });

  it("Pause holds a working one until its turn ends, then pauses it", async () => {
    queryClient.setQueryData(["instances"], [row("busy", { activity: "working" } as Partial<Instance>)]);
    instApi.mockResolvedValue({});
    api.mockResolvedValue([]);
    SB.pauseWhenTurnEnds(["busy"]);
    expect(SB.pauseWaiting("busy")).toBe(true);
    expect(instApi).not.toHaveBeenCalled();
    queryClient.setQueryData(["instances"], [row("busy", { activity: "idle" } as Partial<Instance>)]);
    await vi.waitFor(() => expect(SB.pauseWaiting("busy")).toBe(false));
    expect(instApi).toHaveBeenCalledWith("busy", "/pause", { method: "POST" });
  });

  it("no plain key sends work out: the bar has no Push, pull request or Merge", () => {
    const src = code("components/sidebar/SelectionBar.tsx");
    for (const word of ["pushSession", "makePrSession", "mergeSession", "submitMakePr", "addEventListener(\"keydown\""]) expect(src).not.toContain(word);
  });
});

// ---- Message… ----------------------------------------------------------------

describe("Message… to several", () => {
  it("types the text once into each, and the receipt counts", async () => {
    instApi.mockResolvedValue({});
    const res = await SB.messageMany(["a", "b", "c"], "  run the tests  ");
    expect(res.got).toEqual(["a", "b", "c"]);
    const sends = instApi.mock.calls.filter((c) => c[1] === "/send");
    expect(sends.map((c) => c[0]).sort()).toEqual(["a", "b", "c"]);
    for (const c of sends) expect(c[2]).toEqual({ json: { text: "run the tests", dialog_safe: true } });
    expect(toast.mock.calls[0][0]).toBe("3 of 3 sessions got it");
  });

  it("names the one that could not take it", async () => {
    instApi.mockImplementation(async (t: string) => {
      if (t === "flaky-ci") throw new Error("it is at its account limit");
      return {};
    });
    await SB.messageMany(["a", "b", "flaky-ci"], "go");
    expect(toast.mock.calls[0][0]).toBe("2 of 3 sessions got it · flaky-ci: it is at its account limit");
  });

  it("a queued one has not got it yet: it is named as getting it later", async () => {
    instApi.mockImplementation(async (t: string) => (t === "usage-report" ? { sent: false, queued: true } : {}));
    const res = await SB.messageMany(["a", "b", "usage-report"], "go");
    expect(res.later).toEqual(["usage-report"]);
    expect(toast.mock.calls[0][0]).toBe("2 of 3 sessions got it · usage-report gets it when it can take it");
  });

  it("the receipt's words", () => {
    expect(SB.receiptText(1, 3, [{ name: "z", why: "gone" }], ["x", "y"])).toBe("1 of 3 sessions got it · x and y get it when they can take it · z: gone");
    expect(SB.receiptText(1, 1, [])).toBe("1 of 1 session got it");
    expect(SB.receiptText(0, 2, [{ name: "x", why: "gone\nmore" }, { name: "y", why: "busy" }])).toBe("0 of 2 sessions got it · x: gone; y: busy");
  });
});

// ---- Close -------------------------------------------------------------------

describe("Close for several", () => {
  it("the rows go at the click, one request, and one Undo reopens all of them", async () => {
    queryClient.setQueryData(["instances"], [row("f1"), row("f2"), row("f3"), row("other")]);
    useUi.setState({ bulkSelected: new Set(["f1", "f2", "f3"]), bulkMode: true });
    let answer!: (v: unknown) => void;
    api.mockImplementation((path: string) => {
      if (path === "/api/instances/end") return new Promise((r) => (answer = r));
      if (path === "/api/recently-closed")
        return Promise.resolve(["f1", "f2", "f3"].map((t, i) => ({ id: "id-" + t, title: t, closed_at: i, exists: true })));
      if (path.endsWith("/reopen")) return Promise.resolve({ title: path.split("/")[3] });
      return Promise.resolve([]);
    });
    const done = SB.closeMany(["f1", "f2", "f3"]);
    // At the click, before the server answers.
    const titles = () => (queryClient.getQueryData<Instance[]>(["instances"]) || []).map((i) => i.title);
    expect(titles()).toEqual(["other"]);
    expect(useUi.getState().bulkSelected.size).toBe(0);
    expect(api.mock.calls.filter((c) => c[0] === "/api/instances/end")).toHaveLength(1);
    const [said, opts] = toast.mock.calls[0];
    expect(said).toBe("Closed 3 sessions");
    expect(opts.action.label).toBe("Undo");
    answer({ ok: true, ended: ["f1", "f2", "f3"].map((t) => ({ title: t, wiped: false, children: [] })), in_use: {}, failed: {} });
    await done;
    opts.action.onClick();
    await vi.waitFor(() => expect(api.mock.calls.filter((c) => String(c[0]).endsWith("/reopen"))).toHaveLength(3));
    const reopened = api.mock.calls.map((c) => String(c[0])).filter((p) => p.endsWith("/reopen")).sort();
    expect(reopened).toEqual(["/api/recently-closed/id-f1/reopen", "/api/recently-closed/id-f2/reopen", "/api/recently-closed/id-f3/reopen"]);
  });

  it("asks first when closing would lose something a single Close asks about", () => {
    const rows = [
      row("busy"),
      row("dirty", { diff_stat: { uncommitted: { files: 3, additions: 1, deletions: 0 } } } as Partial<Instance>),
      row("calm"),
    ];
    const risks = SB.closeRisks(rows, (i) => (i.title === "busy" ? "working" : "idle"));
    expect(risks).toEqual(["busy is working: its turn stops", "dirty has 3 files nobody committed (kept in its folder)"]);
    expect(SB.closeRisks([row("calm")], () => "review")).toEqual([]);
  });

  it("a lead's unselected workers are named once (kept running unless ticked)", () => {
    const all = [row("lead"), row("w1", { parent: "lead" }), row("w2", { parent: "lead" }), row("solo")];
    expect(SB.unpickedWorkers(["lead"], all)).toEqual(["w1", "w2"]);
    expect(SB.unpickedWorkers(["lead", "w1", "w2"], all)).toEqual([]);
  });
});

// ---- the bar itself ----------------------------------------------------------

describe("the bar", () => {
  // The instance query's poll reads document.hidden; the suite runs in node.
  beforeEach(() => vi.stubGlobal("document", { hidden: false, querySelectorAll: () => [] }));
  afterEach(() => vi.unstubAllGlobals());
  const draw = () =>
    renderToStaticMarkup(
      createElement(QueryClientProvider, { client: queryClient }, createElement(SB.SelectionBar, { ctx: { view: "terminals", session: null }, folded: null, bar: "lower" })),
    );

  it("is not in the DOM with nothing selected", () => {
    queryClient.setQueryData(["instances"], [row("a"), row("b")]);
    expect(draw()).toBe("");
  });

  it("with a selection: the count, the verbs in order, and Esc clears", () => {
    queryClient.setQueryData(["instances"], [row("a", { activity: "working" } as Partial<Instance>), row("b"), row("c")]);
    // A server render reads the store's initial state (nothing selected), so
    // the view is drawn with the rows the bar would hand it.
    const rows = [row("a", { activity: "working" } as Partial<Instance>), row("b"), row("c")];
    const html = renderToStaticMarkup(
      createElement(QueryClientProvider, { client: queryClient }, createElement(SB.SelectionBarView, { rows, instances: rows, folded: null })),
    );
    expect(html).toContain("3 selected");
    const order = ["Message…", "Sleep", "Wake", "Pause", "Move to", "Put on a route", "Close", "Esc clears"].map((w) => html.indexOf(w));
    for (const at of order) expect(at).toBeGreaterThan(-1);
    expect([...order].sort((x, y) => x - y)).toEqual(order);
    // Wake applies to none: greyed (still showing why).
    expect(html).toMatch(/id="selbar-wake"[^>]*aria-disabled="true"/);
  });

  it("lives in the lower bar's middle on Terminals and a session's page", () => {
    const src = code("components/sidebar/SelectionBar.tsx");
    expect(src).toContain('view: ["terminals", "session"]');
    expect(src).toContain('"/api/flights/switch"');
  });
});

// ---- the keyboard ------------------------------------------------------------

type FakeRow = { title: string; focus: ReturnType<typeof vi.fn>; matches(s: string): boolean; getAttribute(n: string): string | null };

function fakeList(titles: string[]) {
  const rows: FakeRow[] = titles.map((title) => ({
    title,
    focus: vi.fn(),
    matches: (s: string) => s.startsWith("li.inst"),
    getAttribute: (n: string) => (n === "data-title" ? title : null),
  }));
  const list = {
    contains: (o: unknown) => rows.includes(o as FakeRow),
    querySelectorAll: () => rows,
  };
  return { list: list as unknown as Element, rows };
}

const k = (key: string, o: Partial<{ shiftKey: boolean; ctrlKey: boolean }> = {}) => ({ key, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...o });

describe("selecting from the keyboard", () => {
  it("which keys", () => {
    expect(selectKey(k(" "))).toBe("toggle");
    expect(selectKey(k("ArrowDown", { shiftKey: true }))).toBe("down");
    expect(selectKey(k("ArrowUp", { shiftKey: true }))).toBe("up");
    expect(selectKey(k("ArrowDown"))).toBeNull();
    expect(selectKey(k(" ", { ctrlKey: true }))).toBeNull();
  });

  it("Space adds or removes the focused row", () => {
    const { list, rows } = fakeList(["a", "b", "c"]);
    useUi.setState({ railOrder: ["a", "b", "c"] });
    expect(selectionRowKey(list, rows[1] as unknown as Element, k(" "))).toBe(true);
    expect([...useUi.getState().bulkSelected]).toEqual(["b"]);
    expect(useUi.getState().bulkMode).toBe(true);
    selectionRowKey(list, rows[1] as unknown as Element, k(" "));
    expect(useUi.getState().bulkSelected.size).toBe(0);
  });

  it("Shift+↓ extends the run from the focused row and moves there", () => {
    const { list, rows } = fakeList(["a", "b", "c"]);
    useUi.setState({ railOrder: ["a", "b", "c"] });
    selectionRowKey(list, rows[0] as unknown as Element, k("ArrowDown", { shiftKey: true }));
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "b"]);
    expect(rows[1].focus).toHaveBeenCalled();
    selectionRowKey(list, rows[1] as unknown as Element, k("ArrowDown", { shiftKey: true }));
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "b", "c"]);
    // Off the end: taken, nothing more.
    expect(selectionRowKey(list, rows[2] as unknown as Element, k("ArrowDown", { shiftKey: true }))).toBe(true);
  });

  it("a key on something that is not a row is left alone", () => {
    const { list } = fakeList(["a"]);
    expect(selectionRowKey(list, { matches: () => false } as unknown as Element, k(" "))).toBe(false);
  });
});
