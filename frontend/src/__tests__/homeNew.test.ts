/** Home, step 5: + New is Home's field with "New session" chosen
 * (HOME-API.md v1, POST /api/home/plan and /api/home/start). One card a
 * line; "Continue there" only when the server is sure, with "Start a new
 * one" beside it; chips for a new one (project · computer · name · agent ·
 * route); several lines, one button; New's full form under Options; every
 * door to New lands here.
 *
 * Where New's first page's jobs went (HOME-DESIGN "New" table):
 *   Ctrl+N / Alt+N / + New / empty states → "the doors" below, and
 *     migration14.test "Alt+N and Ctrl+N: New", skyView.test "New is …"
 *   Task box, Enter starts, Shift+Enter one more line → "the field in New"
 *   Agent / folder / computer chips, route row → "a new card's chips"
 *   "This looks like X's work" + Send instead → "Continue there"
 *   @name in New sends → "the field in New"
 *   Several lines → several sessions, per-line place → "several lines"
 *   Start ▾ (idea, schedule, setup, ticket) → "Options"
 *   Often used › New in a project → oftenUsed.test "New opens Home's field…"
 *   Intake's Start together → paletteCreate.test (openHomeNew({ text }))
 *   Page 2 (every control, unchanged) → "Options" and newSession.test */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

const { api, ApiError } = vi.hoisted(() => {
  class ApiError extends Error {
    status: number;
    body: unknown;
    constructor(status: number, message: string, body: unknown) {
      super(message);
      this.status = status;
      this.body = body;
    }
  }
  return { api: vi.fn(), ApiError };
});
vi.mock("../api/client", () => ({ api, ApiError }));

const P = await import("../components/home/newPlan");
const Cards = await import("../components/home/PlanCards");
const O = await import("../components/home/homeOpen");
const { queryClient } = await import("../state/queries");
const { QueryClientProvider } = await import("@tanstack/react-query");
const { LATELY_KEY } = await import("../components/home/homeSay");
const { code } = await import("./sourceText");

type PlanItem = import("../components/home/newPlan").PlanItem;

function item(over: Partial<PlanItem> = {}): PlanItem {
  return {
    line: "fix the invoice total rounding",
    repo: { path: "/home/me/code/acme-billing", name: "acme-billing", why: "You named it" },
    computer: { name: "mac-mini", this_computer: false, why: "Most room now" },
    name: "invoice-rounding",
    agent: "claude",
    route: { id: "", label: "Just the agent" },
    fits: [],
    action: "new",
    stops: [],
    ...over,
  };
}
const sure = { title: "invoice-pdf", name: "invoice-pdf", computer: "rig", state: "idle", sure: "yes", why: "It changed src/totals.py today" };
const likely = { ...sure, sure: "likely", why: "Same project" };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const draw = (el: (p: any) => unknown, props: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, createElement(el as never, props as never)));

beforeEach(() => {
  api.mockReset();
  O.takeHomeNew();
});

describe("the plan's button", () => {
  it("says what one press does, as the server says it", () => {
    expect(P.planButton([{ action: "new" }])).toBe("Start");
    expect(P.planButton([{ action: "new" }, { action: "new" }])).toBe("Start 2");
    expect(P.planButton([{ action: "continue" }])).toBe("Continue there");
    expect(P.planButton([{ action: "continue" }, { action: "continue" }])).toBe("Send 2 to sessions that fit");
    expect(P.planButton([{ action: "new" }, { action: "new" }, { action: "continue" }])).toBe("Start 2, send 1 to a session that fits");
    expect(P.planButton([{ action: "new" }, { action: "continue" }, { action: "continue" }])).toBe("Start 1, send 2 to sessions that fit");
    // The same table as routes/home.py's _button (its server tests pin the
    // server's side).
  });
});

describe("what the person changes stays, by line", () => {
  it("keeps a card's changes, and continues only in a session the server named", () => {
    const items = [item(), item({ line: "add a CSV export", fits: [sure], action: "continue" })];
    const out = P.withChanges(items, {
      "fix the invoice total rounding": { name: "rounding-fix", agent: "codex", action: "continue" },
      "add a CSV export": { action: "new" },
    });
    expect(out[0].name).toBe("rounding-fix");
    expect(out[0].agent).toBe("codex");
    // No fit from the server: it can't continue anywhere.
    expect(out[0].action).toBe("new");
    expect(out[1].action).toBe("new");
    // A line with no change is the server's.
    expect(P.withChanges(items, {})[1]).toBe(items[1]);
  });
  it("a changed project or agent drops the stop that was about the old one", () => {
    const stopped = item({
      stops: [
        { kind: "plain_folder", words: "acme-billing is a plain folder" },
        { kind: "no_agent", words: "claude is not installed" },
      ],
    });
    expect(P.planStops([stopped])).toHaveLength(2);
    const moved = P.withChanges([stopped], { [stopped.line]: { repo: null, agent: "codex" } })[0];
    expect(moved.stops).toEqual([]);
    // A card that continues starts nothing: its stops don't stop Start.
    expect(P.planStops([{ ...stopped, action: "continue", fits: [sure] }])).toEqual([]);
  });
  it("a project + New came with (Often used) is every card's, until changed there", () => {
    const first = { path: "/home/me/code/acme-api", name: "acme-api" };
    const out = P.withChanges([item(), item({ line: "two" })], { two: { repo: null } }, first);
    expect(out[0].repo).toEqual(first);
    expect(out[1].repo).toBeNull();
  });
});

describe("the start", () => {
  it("names a continue's session and carries a new one's chips", () => {
    const items = [item(), item({ line: "add a CSV export", fits: [sure], action: "continue" }), item({ line: "three", computer: { name: "laptop", this_computer: true }, repo: null })];
    expect(P.startItems(items)).toEqual([
      { line: "fix the invoice total rounding", action: "new", repo: "/home/me/code/acme-billing", computer: "mac-mini", name: "invoice-rounding", agent: "claude", route: "", options: {} },
      { line: "add a CSV export", action: "continue", to: "invoice-pdf", computer: "rig" },
      // This computer and No project: empty, as the server takes them.
      { line: "three", action: "new", repo: "", computer: "", name: "invoice-rounding", agent: "claude", route: "", options: {} },
    ]);
  });
  it("POST /api/home/start: via new, a request id, the field's whole text; Lately is read again", async () => {
    const spy = vi.spyOn(queryClient, "invalidateQueries");
    api.mockResolvedValueOnce({ entry: { id: "h1" } });
    const got = await P.startPlan("fix the invoice total rounding", [item()]);
    expect(got).toEqual({ id: "h1" });
    const [url, opts] = api.mock.calls[0];
    expect(url).toBe("/api/home/start");
    expect(opts.method).toBe("POST");
    expect(opts.json.via).toBe("new");
    expect(opts.json.text).toBe("fix the invoice total rounding");
    expect(opts.json.request_id).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(opts.json.start_anyway).toBeUndefined();
    expect(spy).toHaveBeenCalledWith({ queryKey: LATELY_KEY });
    api.mockResolvedValueOnce({ entry: { id: "h2" } });
    await P.startPlan("x", [item()], { start_anyway: true });
    expect(api.mock.calls[1][1].json.start_anyway).toBe(true);
    spy.mockRestore();
  });
  it("reads a low-memory refusal, and only that", () => {
    expect(P.memoryLow(new ApiError(409, "x", { memory_confirm: true, message: "Memory is low: 1.2 GB free" }))).toBe("Memory is low: 1.2 GB free");
    expect(P.memoryLow(new ApiError(409, "x", { error: "taken" }))).toBe("");
    expect(P.memoryLow(new ApiError(500, "x", { memory_confirm: true }))).toBe("");
    expect(P.memoryLow(new Error("off line"))).toBe("");
  });
  it("POST /api/home/plan with the words and the session in front", async () => {
    api.mockResolvedValueOnce({ items: [item()], button: "Start" });
    const p = await P.fetchPlan("fix it", "billing-export");
    expect(api.mock.calls[0][0]).toBe("/api/home/plan");
    expect(api.mock.calls[0][1].json).toEqual({ text: "fix it", here: "billing-export" });
    expect(p.button).toBe("Start");
    api.mockResolvedValueOnce({});
    expect(await P.fetchPlan("fix it", null)).toEqual({ items: [], button: "" });
    expect(api.mock.calls[1][1].json).toEqual({ text: "fix it" });
  });
});

describe("Continue there", () => {
  it("a sure fit: Continue in it, with why, and Start a new one beside it", () => {
    const html = draw(Cards.PlanCard, { item: item({ fits: [sure], action: "continue" }), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    expect(html).toContain("Continue in <b>invoice-pdf on rig</b>");
    expect(html).toContain("It changed src/totals.py today");
    expect(html).toContain("Start a new one");
    // No chips: they matter only for a new one.
    expect(html).not.toContain("home-plan-chips");
  });
  it("the only card: its Start a new one sits by the field's button", () => {
    const html = draw(Cards.PlanCard, { item: item({ fits: [sure], action: "continue" }), computers: [], thisComputer: "laptop", lone: true, change: () => {} });
    expect(html).not.toContain("Start a new one");
    const field = code("components/home/NewStart.tsx");
    expect(field).toContain("{lone ? (");
    expect(field).toContain("plan.change(lone.line, { action: \"new\" })");
  });
  it("a fit the server isn't sure of: a new card, saying the session may do it", () => {
    const html = draw(Cards.PlanCard, { item: item({ fits: [likely] }), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    expect(html).toContain("invoice-pdf on rig may do this already");
    expect(html).toContain("Continue there");
    expect(html).toContain("home-plan-chips");
  });
  it("a session on this computer is named without its computer", () => {
    expect(P.fitPlace(sure, "rig")).toBe("invoice-pdf");
    expect(P.fitPlace(sure, "laptop")).toBe("invoice-pdf on rig");
  });
});

describe("a new card's chips", () => {
  it("project · computer · name · agent · route, each a button", () => {
    const html = draw(Cards.PlanCard, { item: item(), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    for (const w of ["acme-billing", "mac-mini", "invoice-rounding", "claude", "Just the agent"]) expect(html).toContain(w);
    expect(html.match(/<button/g)?.length).toBe(5);
    expect(html).toContain('title="Project"');
    expect(html).toContain('title="Computer"');
    expect(html).toContain('title="Change the session&#x27;s name"');
    expect(html).toContain('title="Agent"');
    expect(html).toContain('title="Route"');
  });
  it("No project (picked) and This computer say so", () => {
    const html = draw(Cards.PlanCard, { item: item({ repo: null, repo_picked: true, computer: { name: "laptop", this_computer: true } }), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    expect(html).toContain("No project");
    expect(html).toContain("This computer");
  });
  it("no project from the server: the chip says Pick a project, and Start waits for that press", () => {
    const html = draw(Cards.PlanCard, { item: item({ repo: null }), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    expect(html).toContain("Pick a project");
    expect(html).toContain("is-ask");
    expect(html).not.toContain("No project");
    const waiting = item({ repo: null, line: "add a retry to the image upload" });
    expect(P.projectWaits([waiting, item()]).map((i) => i.line)).toEqual(["add a retry to the image upload"]);
    // No project is a choice: pressed, it counts as picked.
    const picked = P.withChanges([waiting], { [waiting.line]: { repo: null } });
    expect(picked[0].repo_picked).toBe(true);
    expect(P.projectWaits(picked)).toEqual([]);
    // So is a project; a continue card never waits.
    expect(P.projectWaits(P.withChanges([waiting], { [waiting.line]: { repo: { path: "/home/me/code/acme-api", name: "acme-api" } } }))).toEqual([]);
    expect(P.projectWaits([{ ...waiting, action: "continue", fits: [sure] }])).toEqual([]);
    const src = code("components/home/NewStart.tsx");
    expect(src).toContain("const can = !!text.trim() && !!items?.length && !starting && !stops.length && !waits.length && !tickets.pending && !ticketStop;");
    expect(src).toContain('waits.length ? "Pick a project first (or No project)" : hint');
  });
  it("what stops Start is said on its card", () => {
    const html = draw(Cards.PlanCard, { item: item({ stops: [{ kind: "plain_folder", words: "acme-billing is a plain folder, not a git project." }] }), computers: [], thisComputer: "laptop", lone: false, change: () => {} });
    expect(html).toContain("acme-billing is a plain folder, not a git project.");
    expect(code("components/home/NewStart.tsx")).toContain("!starting && !stops.length && !waits.length && !tickets.pending && !ticketStop;");
    expect(code("components/home/NewStart.tsx")).toContain("disabled={!can}");
  });
  it("the computer menu offers computers that can host, an off one not chosen", () => {
    const src = code("components/home/PlanCards.tsx");
    expect(src).toContain(".filter((c) => c.can_host !== false)");
    expect(src).toContain('disabled: c.on ? undefined : "off now"');
    expect(src).toContain('label: "Another folder…"');
    expect(src).toContain('label: "No project"');
  });
});

describe("several lines", () => {
  it("one card a line, one button for all", () => {
    const field = code("components/home/NewStart.tsx");
    expect(field).toContain("items.map((it) => (");
    expect(field).toContain("<PlanCard key={it.line}");
    expect(field).toContain("planButton(items || [{ action: \"new\" }])");
    expect(code("components/home/HomeField.tsx")).toContain('hint="Enter starts · Shift+Enter: one more session"');
  });
});

describe("the field in New", () => {
  it("Enter starts the plan; a typed @name is an order and goes at once", () => {
    const field = code("components/home/HomeField.tsx");
    expect(field).toContain('if (mode === "new" && !t.startsWith("@")) return startNow.current?.();');
    expect(field).toContain('sendSay({ text: t, mode: mode === "new" ? "auto" : mode, here: here || null, target: mode === "auto" ? talking?.title ?? "" : undefined });');
    // An @name draws no cards (they read no plan); the plan is read again as
    // the words change.
    expect(field).toContain('const newMode = mode === "new" && !text.trim().startsWith("@");');
    expect(field).toContain("{newMode ? (");
    expect(code("components/home/NewStart.tsx")).toContain("fetchPlan(t, here, ctl.signal)");
  });
  it("a start that didn't go keeps the words; low memory offers Start anyway", () => {
    const field = code("components/home/NewStart.tsx");
    expect(field).toContain("setErr({ words: low || refusalWords(e), memory: !!low });");
    expect(field).toContain("onClick={() => start(true)}");
    expect(field).toContain("Start anyway");
  });
});

describe("Options", () => {
  it("New's full form with the words as its task; Save as an idea; the rest of Start ▾ as panels under the cards", () => {
    const src = code("components/home/PlanCards.tsx");
    expect(src).toContain('label: "All of New\'s choices…"');
    expect(src).toContain("ui().openNewWith(words, { repo: first?.repo?.path || \"\", program: first?.agent || \"\", model: \"\" })");
    expect(src).toContain('label: "Save as an idea"');
    expect(src).not.toContain("Schedule it, save the setup or file a ticket…");
    expect(src).toContain('label: several ? "Schedule them instead…" : KEEP_LABELS.schedule');
    expect(src).toContain("onSelect: () => onKeep(\"setup\")");
    // A ticket is one task: not offered for several lines (as New's Start ▾).
    expect(src).toContain('...(several ? [] : [{ id: "ticket", label: KEEP_LABELS.ticket');
  });
  it("Save as an idea: one idea a line", async () => {
    api.mockResolvedValue({});
    expect(await P.saveIdeas("one\n\n two \n")).toBe(2);
    expect(api.mock.calls.map((c) => c[1].json.text)).toEqual(["one", "two"]);
    expect(api.mock.calls[0][0]).toBe("/api/ideas");
  });
  it("the full form is the lazy chunk's: app.js keeps its slot", () => {
    expect(code("App.tsx")).toContain("<NewSessionSlot />");
    expect(code("App.tsx")).not.toContain('from "./components/dialogs/NewSessionDialog"');
    expect(code("lazyPages.ts")).toContain('export { NewSessionDialog } from "./components/dialogs/NewSessionDialog";');
    expect(code("components/dialogs/NewSessionSlot.tsx")).toContain("return pages ? <pages.NewSessionDialog /> : null;");
  });
});

describe("the doors", () => {
  it("+ New asks Home's field for New session, once, with its words or project", () => {
    const seen: number[] = [];
    const off = O.onHomeNew(() => seen.push(1));
    O.openHomeNew({ text: "SC-1\nSC-2" });
    expect(seen).toEqual([1]);
    expect(O.takeHomeNew()).toEqual({ text: "SC-1\nSC-2" });
    expect(O.takeHomeNew()).toBeNull();
    off();
    O.openHomeNew({ repo: "/home/me/code/acme-api" });
    expect(seen).toEqual([1]);
    expect(O.takeHomeNew()).toEqual({ repo: "/home/me/code/acme-api" });
  });
  it("a ticket that waits in Home opens Home at its entry, once", () => {
    const seen: Array<string | null> = [];
    const off = O.onHomeAt(() => seen.push(O.peekHomeAt()));
    O.openHomeAt("e-42");
    expect(seen).toEqual(["e-42"]);
    expect(O.takeHomeAt()).toBe("e-42");
    expect(O.takeHomeAt()).toBeNull();
    off();
    // The thread brings it to the middle once a poll has it, with the
    // keyboard on its interview.
    const pane = code("components/home/HomePane.tsx");
    expect(pane).toContain("const [at, setAt] = useState<string | null>(() => peekHomeAt());");
    expect(pane).toContain("if (!at || !entries.some((e) => e.id === at)) return;");
    expect(pane).toContain('el?.scrollIntoView({ block: "center" });');
    expect(pane).toContain('el?.querySelector<HTMLElement>(".home-start :is(textarea, input, button)")?.focus({ preventScroll: true });');
  });
  it("Incoming's start that waits in Home: Answer in Home, never an empty session", () => {
    // The server's 202 carries the entry's id; TicketsTab passes it on.
    expect(code("components/intake/TicketsTab.tsx")).toContain(
      'return { message: r.words || "Waits in Home for a few answers", home: r.home || "" };'
    );
    const kit = code("components/intake/kit.tsx");
    expect(kit).toContain('toast(msg, { action: { label: "Answer in Home", onClick: () => openHomeAt(home) } });');
    expect(kit).toContain('} else toast(msg + " — starting, see the sidebar");');
    expect(kit).toContain("if (startedHome && !startedTitle) openHomeAt(startedHome);");
    expect(kit).toContain('? "Answer in Home ›"');
  });
  it("Ctrl+N, + New, the empty states and the checklist go through newSession", () => {
    expect(code("lib/viewMode.ts")).toContain("else openHomeNew();");
    expect(code("components/TopBar.tsx")).toContain("onClick={() => newSession()}");
    expect(code("components/onboarding/GridEmpty.tsx")).toContain("newSession();");
    expect(code("components/grid/TerminalGrid.tsx")).toContain("onClick={noneAtAll ? () => newSession() : undefined}");
    expect(code("components/setup/SetupChecklist.tsx")).toContain('if (name === "new-session" && !target) newSession();');
    expect(code("lib/oftenUsed.ts")).toContain("openHomeNew({ repo: p.path });");
    expect(code("components/intake/TicketsTab.tsx")).toContain("openHomeNew({ text });");
  });
  it("the field takes New session when it mounts or is asked", () => {
    const field = code("components/home/HomeField.tsx");
    expect(field).toContain("const w = takeHomeNew();");
    expect(field).toContain('setMode("new");');
    expect(field).toContain("return onHomeNew(take);");
  });
});

describe("New in Ctrl+P (the same cards, the same chunk)", () => {
  it("the New session chip or Ctrl+N / Alt+N switches the box; Enter starts what the cards say", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("const newPages = usePagesChunk(newOn);");
    // Ctrl+N / Alt+N (New, everywhere) switches the open box, not Home.
    expect(box).toContain("topBoxNew.now = () => setNewOn((v) => !v);");
    expect(code("lib/viewMode.ts")).toContain('if (s.openDialog === "palette" && topBoxNew.now) return topBoxNew.now();');
    expect(box).toContain("startNew.current?.();");
    expect(box).toContain("<newPages.NewStart");
    // A start the server held (the project isn't on that computer) says so
    // while Home is away, with Choose.
    expect(box).toContain("if (entry) noticeIfAway(entry);");
    expect(box).toContain("{newOn ? null : <PlacePicker");
    expect(box).toContain('className={chipClass({ selected: newOn }) + " tbx-new"}');
    // No dispatch preview while New is on: nothing is placed.
    expect(box).toContain("const wbText = !guest && !newOn && !stopAsk &&");
    expect(code("lazyPages.ts")).toContain('export { NewStart } from "./components/home/NewStart";');
  });
  it("with Ctrl+P open, New switches the box and leaves Home shut", async () => {
    const { newSession } = await import("../lib/viewMode");
    const { topBoxNew } = await import("../lib/topBoxOpen");
    const { useUi } = await import("../state/store");
    let switched = 0;
    topBoxNew.now = () => void switched++;
    useUi.setState({ openDialog: "palette" } as never);
    newSession();
    expect(switched).toBe(1);
    expect(O.takeHomeNew()).toBeNull();
    useUi.setState({ openDialog: null } as never);
    topBoxNew.now = null;
  });
  it("Home's field draws the same block", () => {
    expect(code("components/home/HomeField.tsx")).toContain("<NewStart");
    expect(code("components/home/HomeField.tsx")).not.toContain("<PlanCard ");
  });
});

describe("the thread folds for New session", () => {
  it("folded while New session is chosen, until one press (or Escape in the tile)", async () => {
    const { foldState } = await import("../components/home/HomePane");
    expect(foldState(true, false)).toBe(true);
    expect(foldState(true, true)).toBe(false);
    expect(foldState(false, false)).toBe(false);
    const pane = code("components/home/HomePane.tsx");
    // Open large, Escape closes Home at once, folded or not (it used to
    // unfold the thread first and close only on a second press).
    expect(pane).toContain("onEscape={() => (folded && !large ? (setOpened(true), true) : false)}");
    expect(code("components/home/HomeOverView.tsx")).toContain("<HomePane large />");
    // Folded, what needs you is its head line only (the one list's count).
    expect(pane).toContain("<HomeNeeds compact={folded} />");
    expect(pane).toContain("Your thread · show");
  });
});
