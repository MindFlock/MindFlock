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
const { deckMode, setDeckMode, dropOldDeckMode, modeHintSeen, markModeHintSeen, modeHintWords } = await import("../lib/deckMode");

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
    expect(waitingLine(6)).toBe("6 need you → Needs you");
  });

  it("one filter for work to check: a card sent back and finished again is in the list AND the deck", () => {
    const src = sources();
    const list = waitingList(attentionRows(src), src.reviews);
    // c2's session ("halt") has a halted route: that card is its one card,
    // and its check card waits until the halt is settled — in both.
    expect(list.checks.map((c) => c.id).sort()).toEqual(["c1"]);
    const deckChecks = decisionCards(src).filter((c) => c.kind === "ready_to_check").map((c) => c.review);
    expect(deckChecks.sort()).toEqual(["c1"]);
    // Once nothing else is open on that session, its card is in both.
    const calm = { ...src, instances: src.instances.filter((i) => i.title !== "halt").concat([inst("halt")]) };
    expect(waitingList(attentionRows(calm), calm.reviews).checks.map((c) => c.id).sort()).toEqual(["c1", "c2"]);
    expect(decisionCards(calm).filter((c) => c.kind === "ready_to_check").map((c) => c.review).sort()).toEqual(["c1", "c2"]);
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

  it("a plain door (the View switch, Alt+J, the lower bar's tab) starts at the oldest card; one that names a card starts there (T-034)", () => {
    useUi.setState({ focused: "halt" });
    setView("decisions");
    expect(useUi.getState().view).toBe("decisions");
    // SPEC §6.6: the oldest card of the first group, not the focused session.
    expect(useUi.getState().deckStart).toMatchObject({ target: "" });
    expect(useUi.getState().deckStart!.back).toBeUndefined();
    const n = useUi.getState().deckStart!.n;
    // Again from elsewhere (a bell row): its key, a new request.
    useUi.getState().openDecisions({ target: "flight:f_halted" });
    expect(useUi.getState().deckStart).toEqual({ target: "flight:f_halted", n: n + 1, named: true });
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
    expect(scopeWords({ device: "" })).toBe("Only this computer");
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
    // The 1.0 group label is a muted name and count (SPEC §5.2): no
    // needs-you pill on it any more; a row's own status icon is its door.
    const rail = squash(code("components/sidebar/Sidebar.tsx"));
    expect(rail).not.toContain("dev-needs-btn");
  });
});

describe("one at a time or the list (lib/deckMode)", () => {
  it("one card at a time unless the person pressed List; the press is remembered", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v), removeItem: (k: string) => void kv.delete(k) };
    expect(deckMode(store)).toBe("cards");
    setDeckMode("list", store);
    expect(kv.get("mf_decisions_mode_pick")).toBe("list");
    expect(deckMode(store)).toBe("list");
    setDeckMode("cards", store);
    expect(deckMode(store)).toBe("cards");
  });

  it("v0.19.0's stored mode can't tell its default from a choice: dropped once at boot, everyone back on the deck", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v), removeItem: (k: string) => void kv.delete(k) };
    // v0.19.0 wrote "list" at boot for anyone who had not used the deck.
    kv.set("mf_decisions_mode", "list");
    kv.set("mf_todo_layout", "classic");
    expect(deckMode(store)).toBe("cards");
    dropOldDeckMode(store);
    expect(kv.has("mf_decisions_mode")).toBe(false);
    expect(kv.has("mf_todo_layout")).toBe(false);
    // A press on List from now on is a choice, and dropping never touches it.
    setDeckMode("list", store);
    dropOldDeckMode(store);
    expect(deckMode(store)).toBe("list");
    // The store drops them when it loads, before any view is set; nothing
    // writes a mode at boot any more.
    const STORE = code("state/store.ts");
    expect(STORE.indexOf("dropOldDeckMode();")).toBeGreaterThan(0);
    expect(STORE.indexOf("dropOldDeckMode();")).toBeLessThan(STORE.indexOf("export const useUi = create"));
    expect(STORE).not.toContain("settleDeckMode");
    // Only the toggle writes the choice: the lower bar's (T-034 took the
    // view's own toggle out of its head).
    expect(squash(code("components/decisions/DecisionsView.tsx"))).not.toContain("setDeckMode(");
    expect(squash(code("components/LowerBar.tsx"))).toContain("onChange={(v) => setDeckMode(v)}");
  });

  it("the first open shows a one-time hint at the toggle, in words for the mode it opened in", () => {
    const kv = new Map<string, string>();
    const store = { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v) };
    expect(modeHintSeen(store)).toBe(false);
    markModeHintSeen(store);
    expect(modeHintSeen(store)).toBe(true);
    // It points at the other view: All at once, from the deck everyone opens on.
    expect(modeHintWords("cards")).toBe("One card at a time. To see everything on one screen, switch to All at once here.");
    expect(modeHintWords("list")).toContain("For one card at a time, switch here.");
    // A new key: everyone v0.19.0 put on the List is told once where it went.
    expect(kv.has("mf_decisions_mode_hint2")).toBe(true);
    // The view no longer draws it (T-034): the switch is always in the lower
    // bar's middle while Needs you is open, so there is nothing to point at.
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    expect(view).not.toContain("modeHintSeen(");
    expect(view).not.toContain("dc-mode-hint");
  });
});
