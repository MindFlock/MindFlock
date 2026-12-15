/** ONE place for what waits on you (lib/waiting; docs/web-ui.md "Decisions:
 * what waits on you, in one place"): one list, one order and one count that
 * the deck, its List mode, the top bar, the bell and Ctrl+K N all read; and
 * the context start — a door opens Decisions on the session you were on (or
 * the row you pressed), the rest after it in that one order. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import type { NeedsYouRow } from "../lib/needsYou";
import { code, squash } from "./sourceText";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(() => Promise.resolve({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../state/queries", async (orig) => ({
  ...((await orig()) as object),
  useInstances: () => ({ data: [] }),
  useFlightKinds: () => ({ data: [] }),
}));
vi.mock("../state/runs", async (orig) => ({ ...((await orig()) as object), useRuns: () => ({ data: [] }), useOutbox: () => ({ data: [] }) }));
vi.mock("../components/AnswerStrip", async (orig) => ({
  ...((await orig()) as object),
  useAnswerStrip: () => ({ state: { dialog: null, phase: "loading", picked: null, note: "" }, pick: () => {}, root: { current: null }, reload: () => {} }),
}));

const { decisionCards, deckOrder, cardFor } = await import("../lib/decisions");
const { attentionRows, needsYouRows, needsYouCount, needsYouTitles } = await import("../lib/needsYou");
const { waitingList, startIndex, startAt, scoped, scopeWords } = await import("../lib/waiting");
const { placePill, todoTally, waitingLine } = await import("../lib/todoHub");
const { useUi, tabForTarget } = await import("../state/store");
const { setView } = await import("../lib/viewMode");
const { TodoBoard, pickForTarget } = await import("../components/todo/TodoDialog");
const { deckMode, setDeckMode, settleDeckMode, modeHintSeen, markModeHintSeen, modeHintWords } = await import("../lib/deckMode");

const NOW = 1_797_000_000;

function inst(title: string, extra: Partial<Instance> = {}): Instance {
  return {
    title,
    branch: "b/" + title,
    repo: "/r/" + (title.startsWith("web") ? "web" : "api"),
    folder: "/r",
    folder_label: "r",
    program: "claude",
    provider: "claude",
    path: "/w/" + title,
    status: "running",
    started: true,
    tmux_name: title,
    provisioned: true,
    workspace_strategy: "worktree",
    in_place: false,
    workspace_missing: false,
    has_origin: true,
    stage: "agent",
    activity: "idle",
    activity_since: NOW - 60,
    last_turn: null,
    ...extra,
  } as Instance;
}

const flight = (state: string, extra: Record<string, unknown> = {}) =>
  ({
    id: "f_" + state + String(extra.reason || ""),
    plan_name: "Ticket to merge",
    cursor: 1,
    total: 3,
    state,
    step: { id: "s2", kind: "agent", title: "Push", state: "running", actor: "you" },
    ...extra,
  }) as unknown as Instance["flight"];

const permission: Dialog = {
  id: "d1",
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command: "uv add redis",
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "3", label: "No (esc)", kind: "no" },
  ],
};

const review = (id: string, session: string, verdict: ReviewCard["verdict"], finished = NOW): ReviewCard => ({
  id,
  session,
  title: "Work of " + session,
  branch: "",
  base: "",
  ahead: 0,
  diff: { files: 0, added: 0, removed: 0 },
  pr: null,
  finished_at: finished,
  claims: [],
  steps: [],
  verdict,
  check: null,
});

/** Every kind that waits, in an order that is NOT the urgency order: a
 * paused route, a halted one, a plan waiting for Go, your step, an
 * approval, an agent asking — plus a card to check and pushed work. */
function sources() {
  return {
    instances: [
      inst("paused", { flight: flight("paused", { reason: "halt point" }) }),
      inst("halt", { flight: flight("halted") }),
      inst("plan", { redzone: { plan_pending: 2 } } as Partial<Instance>),
      inst("step", { flight: flight("waiting_you") }),
      inst("ship"),
      inst("web-ask", {
        activity: "clarify",
        asking: { kind: "dialog", text: null, ts: NOW - 30, dialog_id: "d1", parsed: true, source: null },
      } as Partial<Instance>),
      inst("pushed", { stage: "pushed" }),
      inst("z"),
    ],
    waiting: [{ key: "approve:ship", title: "ship", kind: "approve", step: "commit", actions: ["ship"] } as OutboxWaiting],
    dialogs: { "web-ask": permission },
    reviews: [review("c1", "z", { state: "open" }), review("c2", "halt", { state: "sent_back", at: NOW - 100 }, NOW)],
  };
}

afterEach(() => {
  useUi.setState({ view: "grid", focused: null, deckStart: null, deckScope: null, openDialog: null, dialogTarget: null });
  vi.unstubAllGlobals();
});

describe("ONE list: one order everywhere", () => {
  it("what needs you comes most urgent first — asking, your steps, halted, paused — in the list, the deck and Ctrl+K N alike", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    expect(list.needs.map((r) => r.title)).toEqual(["web-ask", "ship", "step", "plan", "halt", "paused"]);
    // The deck: one card per item, in the SAME order (then check, then PR).
    const cards = decisionCards(src);
    expect(cards.map((c) => c.title)).toEqual(list.items.map((it) => it.title));
    expect(cards.map((c) => c.rowKey)).toEqual(list.items.map((it) => it.key));
    // Ctrl+K N walks the same sessions in the same order.
    expect(needsYouTitles(src.instances, src.waiting)).toEqual(list.needs.map((r) => r.title));
  });

  it("one count: the top bar's number, the list's head and the deck's Needs you tab are lib/needsYou's count", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    const n = needsYouCount(needsYouRows(src));
    expect(list.count).toBe(n);
    expect(n).toBe(6);
    expect(placePill(todoTally(n, { needs_you: 3, ready: 2, open: 9 }))).toEqual({ n: 6, tone: "need", label: "6 need you" });
    // Nothing needs you: the work to check, quiet — never your to-dos.
    expect(placePill(todoTally(0, { needs_you: 3, ready: 2, open: 9 }))).toEqual({ n: 2, tone: "check", label: "2 to check" });
    expect(placePill(todoTally(0, { needs_you: 3, open: 9 }))).toBeNull();
    expect(waitingLine(6)).toBe("6 need you → Decisions");
  });

  it("one filter for work to check: a card sent back and finished again is in the list AND the deck", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    expect(list.checks.map((c) => c.id).sort()).toEqual(["c1", "c2"]);
    const deckChecks = decisionCards(src).filter((c) => c.kind === "ready_to_check").map((c) => c.review);
    expect(deckChecks.sort()).toEqual(["c1", "c2"]);
    // Looked at and kept as it is: out of both.
    const done = { ...src, reviews: [review("c3", "z", { state: "looks_good", at: NOW })] };
    expect(waitingList(attentionRows(done), done.reviews).checks).toEqual([]);
    expect(decisionCards(done).some((c) => c.kind === "ready_to_check")).toBe(false);
  });
});

describe("the context start", () => {
  it("a door on session X puts X's card on top; the rest follow in THE order", () => {
    const cards = decisionCards(sources());
    const start = cardFor(cards, "halt")!;
    expect(start.kind).toBe("halted");
    const deck = deckOrder(cards, [], new Set(), start.key);
    expect(deck[0].title).toBe("halt");
    expect(deck.slice(1).map((c) => c.key)).toEqual(cards.filter((c) => c.key !== start.key).map((c) => c.key));
    // No start (or one the deck doesn't have): the most urgent first.
    expect(deckOrder(cards, [], new Set(), "nope")[0].title).toBe("web-ask");
    expect(cardFor(cards, "z")?.kind).toBe("ready_to_check");
    expect(cardFor(cards, "nobody")).toBeNull();
  });

  it("a row's key wins over a session title; run:<id> finds a team run's row", () => {
    const items = [
      { key: "a", title: "s" },
      { key: "check:c2", title: "s" },
      { key: "w", title: "", row: { waiting: { run: { id: "r1" } } } as Pick<NeedsYouRow, "waiting"> },
    ];
    expect(startIndex(items, "s")).toBe(0);
    expect(startIndex(items, "check:c2")).toBe(1);
    expect(startIndex(items, "run:r1")).toBe(2);
    expect(startIndex(items, "")).toBe(-1);
    expect(startAt(["a", "b", "c", "d"], 2)).toEqual(["c", "a", "b", "d"]);
    expect(startAt(["a", "b"], -1)).toEqual(["a", "b"]);
  });

  it("every door into Decisions starts at the focused session: the View switch, Alt+J, #decisions, the top bar", () => {
    useUi.setState({ focused: "halt" });
    setView("decisions");
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart).toMatchObject({ target: "halt" });
    const n = useUi.getState().deckStart!.n;
    // Again from elsewhere (a bell row): its key, a new request.
    useUi.getState().openDecisions({ target: "flight:f_halted" });
    expect(useUi.getState().deckStart).toEqual({ target: "flight:f_halted", n: n + 1 });
  });

  it("the old To-do doors land in the right spot of the one place", () => {
    useUi.getState().openDialogFor("todo", "couldnt-do");
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart).toMatchObject({ tab: "couldnt" });
    useUi.getState().openDialogFor("todo", "leftovers");
    expect(useUi.getState().deckStart).toMatchObject({ tab: "leftovers" });
    // Alt+T, the palette's To-do, voice "open To-do", the due reminder: your list.
    useUi.getState().openDialogFor("todo", "todo:list");
    expect(useUi.getState().deckStart).toMatchObject({ tab: "todo" });
    // An old #todo/<row> link, the bell's row: what needs you, on that row.
    useUi.getState().openDialogFor("todo", "approve:ship");
    expect(useUi.getState().deckStart).toMatchObject({ target: "approve:ship" });
    expect(useUi.getState().deckStart?.tab).toBeUndefined();
    expect(tabForTarget("todo:history")).toBe("history");
    expect(tabForTarget("halt")).toBeNull();
  });

  it("List mode opens on the door's item, under its place among those that need you", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    expect(pickForTarget(list.needs, list.checks, "halt")).toEqual({ group: "blocking", key: list.needs[4].key });
    expect(list.needs[4].title).toBe("halt");
    expect(pickForTarget(list.needs, list.checks, "check:c1")).toEqual({ group: "ready", id: "c1" });
    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: new QueryClient() },
        createElement(TodoBoard, { parts: { needs: true, check: true }, list, target: "step", leave: () => {} })
      )
    );
    expect(html).toMatch(/aria-current="true" data-needs="step"/);
    expect(html).toMatch(/<span class="todo-focus-label">Needs you<\/span><span class="muted">3 of 6 that need you<\/span>/);
    expect(html).toMatch(/Needs you<span class="todo-count mf-count-need-you">6<\/span>/);
  });
});

describe("a scope (a rail device header's count)", () => {
  it("narrows the list and its count, and says so", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    const web = scoped(list, { repo: "web" }, src.instances);
    expect(web.items.map((it) => it.title)).toEqual(["web-ask"]);
    expect(web.count).toBe(1);
    expect(scopeWords({ repo: "web" })).toBe("Only web");
    expect(scopeWords({ device: "mini" })).toBe("Only mini");
    expect(scopeWords({ device: "" })).toBe("Only this device");
    expect(scoped(list, null, src.instances)).toBe(list);
  });

  it("the door: a device header's need-you count opens Decisions with only that device's; every other door shows all", () => {
    useUi.getState().openDecisions({ target: "", scope: { device: "mini" } });
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckScope).toEqual({ device: "mini" });
    // The top bar's Needs you (openWaiting), Alt+J, a bell row: everything.
    useUi.getState().openDecisions({ target: "halt" });
    expect(useUi.getState().deckScope).toBeNull();
    useUi.getState().openDecisions({ target: "", scope: { device: "" } });
    expect(useUi.getState().deckScope).toEqual({ device: "" });
    setView("grid");
    setView("decisions");
    expect(useUi.getState().deckScope).toBeNull();
    // The header's pill is its own button (not the fold toggle) wired to it,
    // for this device and every other one.
    const rail = squash(code("components/sidebar/Sidebar.tsx"));
    expect(rail).toContain('className={"dev-needs dev-needs-btn " + NEED_YOU_COUNT_CLASS}');
    expect(rail).toContain('onNeeds={() => useUi.getState().openDecisions({ target: "", scope: { device: "" } })}');
    expect(rail).toContain('onNeeds={() => useUi.getState().openDecisions({ target: "", scope: { device: dkey } })}');
  });
});

describe("one at a time or the list (lib/deckMode)", () => {
  it("remembers the choice; To-do's old One thing at a time starts on the cards", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v), removeItem: (k: string) => void kv.delete(k) };
    const first = deckMode(store);
    expect(["cards", "list"]).toContain(first);
    setDeckMode("list", store);
    expect(deckMode(store)).toBe("list");
    kv.clear();
    kv.set("mf_todo_layout", "focus");
    expect(deckMode(store)).toBe("cards");
    setDeckMode("list", store);
    expect(kv.has("mf_todo_layout")).toBe(false);
  });

  it("settled once at boot: the deck's users keep the cards, everyone else starts on the List, a choice made stays", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v), removeItem: (k: string) => void kv.delete(k) };
    // Nothing used before: the List, and stored — so opening Decisions on it
    // (which writes mf_view) never flips the next load to the cards.
    expect(settleDeckMode(store)).toBe("list");
    kv.set("mf_view", "decisions");
    expect(settleDeckMode(store)).toBe("list");
    expect(deckMode(store)).toBe("list");
    // Left the app on the deck before List existed: the cards.
    kv.clear();
    kv.set("mf_view", "decisions");
    expect(settleDeckMode(store)).toBe("cards");
    expect(deckMode(store)).toBe("cards");
    // Dismissed a card for good: the cards.
    kv.clear();
    kv.set("mf.decisions.dismissed", "[]");
    expect(settleDeckMode(store)).toBe("cards");
    // A choice made is never overridden.
    kv.clear();
    kv.set("mf.decisions.dismissed", "[]");
    kv.set("mf_decisions_mode", "list");
    expect(settleDeckMode(store)).toBe("list");
    // The store settles it when it loads, before any view is set.
    expect(code("state/store.ts").indexOf("settleDeckMode();")).toBeLessThan(code("state/store.ts").indexOf("export const useUi = create"));
  });

  it("the first open shows a one-time hint at the toggle, in words for the mode it opened in", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v) };
    expect(modeHintSeen(store)).toBe(false);
    markModeHintSeen(store);
    expect(modeHintSeen(store)).toBe(true);
    expect(modeHintWords("list")).toContain("Prefer one card at a time? Switch here.");
    expect(modeHintWords("cards")).toContain("switch to List here");
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    expect(view).toContain("const [hint, setHint] = useState(() => !windowed && !modeHintSeen());");
    expect(view).toContain('<span className="dc-mode-hint" id="dc-mode-hint" role="note">');
  });
});
