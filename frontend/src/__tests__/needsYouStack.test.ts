/** T-034 — the Needs you stack (SPEC §6.4, §6.6): one queue (groups in
 * order, the oldest first in each, how long each card has waited), one card,
 * one count shared with the lower bar's tab, the keys (Enter, and → / ← for
 * one release with a hint), plain doors at the oldest card, a deep link to a
 * card, List as the queue laid wide with the same card, and the old tabs'
 * new places. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => {
  const api = vi.fn(async () => ({}));
  return { api, instApi: api, ApiError: class extends Error {} };
});
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { useUi } = await import("../state/store");
const Q = await import("../components/decisions/Queue");
const V = await import("../components/decisions/DecisionsView");
const hub = await import("../lib/todoHub");
const { setView } = await import("../lib/viewMode");
const { parseViewHash } = await import("../lib/surfaceHash");
const { cardFor, decisionCards } = await import("../lib/decisions");
const { DecisionsView } = V;

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  title: "MindFlock",
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  dispatchEvent: () => true,
};
(globalThis as Record<string, unknown>).window ??= globalThis;

const nowS = () => Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({
    title,
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "idle",
    activity_since: nowS(),
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    ...extra,
  }) as Instance;
/** A session asking a yes/no question `ago` seconds ago. */
const asks = (title: string, ago: number, text = "Go on?") =>
  inst(title, { asking: { kind: "question", text, ts: nowS() - ago, dialog_id: null, parsed: false, source: null } } as Partial<Instance>);

function render(instances: Instance[]) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["instances"], instances);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(DecisionsView)));
}

beforeEach(() => {
  storage.clear();
  useUi.setState({ deckStart: null, deckReturn: null, deckScope: null, focused: null } as never);
});

describe("the order: groups in turn, the oldest first in each [OD-8]", () => {
  const c = (key: string, kind: string, since: number, todo = false) => ({ key, kind, since, ...(todo ? { todo: { id: key } } : {}) }) as never;
  it("waiting on you, stopped or failing, to check, from your list; oldest first; a card with no time last in its group", () => {
    const cards = [
      c("check-new", "ready_to_check", 300),
      c("ask-new", "permission", 200),
      c("mine", "team", 50, true),
      c("stopped", "agent_stopped", 400),
      c("ask-none", "question", 0),
      c("ask-old", "plan", 100),
      c("check-old", "ready_to_check", 10),
    ];
    expect(Q.stackOrder(cards).map((x: { key: string }) => x.key)).toEqual(["ask-old", "ask-new", "ask-none", "stopped", "check-old", "check-new", "mine"]);
  });
  it("a failed stop and a failed scheduled run are Stopped or failing, as SPEC §6.4 files them", () => {
    expect(Q.groupOf({ kind: "halted" } as never)).toBe("stopped");
    expect(Q.groupOf({ kind: "unattended" } as never)).toBe("stopped");
    expect(Q.groupOf({ kind: "agent_stopped" } as never)).toBe("stopped");
    expect(Q.groupOf({ kind: "route_paused" } as never)).toBe("waiting");
    expect(Q.groupOf({ kind: "ready_for_pr" } as never)).toBe("check");
  });
  it("names each group as the SPEC does, and says its parts with the empty ones left out", () => {
    expect(Q.GROUPS.map((g) => Q.GROUP_WORDS[g])).toEqual(["Waiting on you", "Stopped or failing", "To check", "From your list"]);
    expect(Q.partsWords({ waiting: 5, stopped: 3, check: 3, yours: 1 })).toBe("5 waiting · 3 stopped · 3 to check · 1 from your list");
    expect(Q.partsWords({ waiting: 0, stopped: 0, check: 2, yours: 0 })).toBe("2 to check");
    expect(Q.partsWords({ waiting: 0, stopped: 0, check: 0, yours: 0 })).toBe("");
  });
  it("how long a card has waited, in the words of the queue", () => {
    const t = 1_800_000_000;
    expect(Q.queueAge(t - 12 * 60, t * 1000)).toBe("12 min");
    expect(Q.queueAge(t - 20, t * 1000)).toBe("now");
    expect(Q.queueAge(t - 3 * 3600, t * 1000)).toBe("3 h");
    expect(Q.queueAge(0, t * 1000)).toBe("");
  });
});

describe("the view", () => {
  it("opens at the oldest card: its row is current, each row says how long it waited, the head says Needs you and the count", () => {
    const html = render([asks("young", 2 * 60, "Young one?"), asks("old", 12 * 60 + 5, "Old one?")]);
    // The oldest is on top (the card), and current in the queue.
    expect(html).toContain('<h2 class="dc-want">Old one?</h2>');
    // Each row says the decision on top, its session under it (w152).
    expect(html).toMatch(/<li class="dc-q dc-q-now"[^>]*><button[^>]*aria-current="true"[^>]*><span class="dc-q-mark"[\s\S]*?<span class="dc-q-name dc-q-head">Old one\?<\/span><span class="dc-q-age">12 min<\/span><span class="dc-q-words">old<\/span>/);
    expect(html).toMatch(/<span class="dc-q-name dc-q-head">Young one\?<\/span><span class="dc-q-age">2 min<\/span><span class="dc-q-words">young<\/span>/);
    expect(html.indexOf(">old<")).toBeLessThan(html.indexOf(">young<"));
    // One count: the title's number is the stack's pill, what the lower
    // bar shows while it is open.
    expect(html).toMatch(/<h1 class="dc-title" id="dc-title">Needs you<span class="dc-pill" id="dc-count" aria-label="2 need you">2<\/span><\/h1>/);
    expect(html).toContain('<span class="dc-parts" id="dc-parts">2 waiting</span>');
    // Your list and Your answers are the lower bar's, never also a foot of
    // the queue (the judge read them twice on one screen).
    expect(html).not.toContain('id="dc-queue-foot"');
    expect(html).not.toContain('id="dc-yourlist-link"');
    expect(html).not.toContain(">Your answers<");
    // No other running time: the only "min" figures are the two waits and
    // the card's own "· 12 min ago".
    const mins = html.replace(/<[^>]+>/g, " ").match(/\d+ min\b/g) || [];
    expect(mins.sort()).toEqual(["12 min", "12 min", "2 min"]);
  });

  it("a deep link names a card: #needs-you/<card id> starts on it", () => {
    const instances = [asks("young", 60, "Young one?"), asks("old", 600, "Old one?")];
    const key = decisionCards({ instances }).find((c) => c.title === "young")!.key;
    expect(cardFor(decisionCards({ instances }), key)!.title).toBe("young");
    expect(parseViewHash("#needs-you/" + encodeURIComponent(key))).toEqual({ view: "decisions", focus: key });
    useUi.setState({ deckStart: { target: key, n: 7 } } as never);
    const html = render(instances);
    expect(html).toContain('<h2 class="dc-want">Young one?</h2>');
  });

  it("List: the queue takes the width and the same card sits on its right", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const html = render([asks("a", 60), asks("b", 120)]);
    expect(html).toContain('<div class="dc-split is-list" data-mode="list">');
    expect(html).toContain('class="dc-queue-col is-full"');
    expect(html.match(/class="dc-card/g)).toHaveLength(1);
    expect(html).not.toContain("todo-board");
  });
});

describe("one count: the stack's head and the lower bar's tab", () => {
  it("the stack's pill follows placePill's rule: what needs you, else the work to check", () => {
    expect(hub.stackPill({ needs: 3, check: 2 })).toEqual({ n: 3, tone: "need", label: "3 need you" });
    expect(hub.stackPill({ needs: 0, check: 2 })).toEqual({ n: 2, tone: "check", label: "2 to check" });
    expect(hub.stackPill({ needs: 0, check: 0 })).toBeNull();
  });
  it("while the stack is open its number is the one the lower bar reads; closed, the bar reads its own", () => {
    hub.setStackPill({ n: 4, tone: "need", label: "4 need you" });
    expect(hub.stackPillNow()).toEqual({ n: 4, tone: "need", label: "4 need you" });
    hub.setStackPill(null);
    expect(hub.stackPillNow()).toBeNull();
    hub.setStackPill(undefined);
    expect(hub.stackPillNow()).toBeUndefined();
    // The server's one count (lib/oneList, T-173), when there is one, is the
    // number either way.
    expect(code("components/LowerBar.tsx")).toContain("const shown = live === undefined || oneCount ? pill : live;");
  });
});

describe("the doors", () => {
  it("a plain door (Alt+J, the lower bar's tab, the View switch) starts at the oldest card; a named one at its card", () => {
    useUi.setState({ focused: "api", view: "grid" } as never);
    hub.openWaiting();
    expect(useUi.getState().deckStart).toMatchObject({ target: "" });
    hub.openWaiting("ask:api@1");
    expect(useUi.getState().deckStart).toMatchObject({ target: "ask:api@1" });
    useUi.setState({ view: "grid" } as never);
    setView("decisions");
    expect(useUi.getState().deckStart).toMatchObject({ target: "" });
  });
  it("every old tab has a place, and the lower bar's middle reaches Your list and Your answers", () => {
    expect(V.OLD_TABS).toEqual({
      "Needs you": "the stack",
      "Your list": "Your list",
      "Couldn't do": "a tab of Your list",
      "Left over": "a tab of Your list",
      History: "Your answers",
    });
    const bar = code("components/LowerBar.tsx");
    expect(bar).toContain('id="lb-yourlist"');
    expect(bar).toContain('id="lb-answers"');
  });
});

describe("the keys", () => {
  const body = { tagName: "BODY" } as unknown as Element;
  const inView = { tagName: "MAIN", closest: (s: string) => (s === "#decisions-view" ? {} : null) } as unknown as Element;
  const button = { tagName: "BUTTON", closest: () => ({}) } as unknown as Element;
  const elsewhere = { tagName: "DIV", closest: () => null } as unknown as Element;
  it("Enter, → and ← count only with the focus on the page or the view, with no modifier, not held", () => {
    expect(V.stackKey({ key: "Enter" }, body)).toBe("enter");
    expect(V.stackKey({ key: "ArrowRight" }, inView)).toBe("right");
    expect(V.stackKey({ key: "ArrowLeft" }, null)).toBe("left");
    expect(V.stackKey({ key: "Enter" }, button)).toBeNull();
    expect(V.stackKey({ key: "ArrowRight" }, elsewhere)).toBeNull();
    expect(V.stackKey({ key: "ArrowRight", shiftKey: true }, body)).toBeNull();
    expect(V.stackKey({ key: "Enter", ctrlKey: true }, body)).toBeNull();
    expect(V.stackKey({ key: "ArrowLeft", repeat: true }, body)).toBeNull();
    expect(V.stackKey({ key: "y" }, body)).toBeNull();
  });
  it("→ and ← say once that Y and N are the keys now; Enter goes to No when Yes is not the filled button", () => {
    expect(V.ARROW_HINT).toBe("→ and ← answer for this release only. Y is yes and N is no.");
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain('return run({ cmd: isAnyway(face?.yes) ? "reject" : "approve" });');
    expect(view).toContain('return run({ cmd: more === "right" ? "approve" : "reject" });');
  });
  it("the key line says why plain Y is off on a card whose Yes sends work out, in one piece (judge 6 daily 9)", () => {
    const yes = { label: "Push", effect: "", key: "", outward: true, run: { do: "approve" } };
    // A clean card: ⇧Y says yes, and why plain Y does not; no second Y.
    const face = { yes, no: null, rows: [], quiet: [], extras: [], tone: "attention" } as never;
    const line = V.keysLine(face);
    expect(line[0]).toEqual({ key: "⇧Y", word: "yes (plain Y is off: this sends work out)" });
    expect(line.filter((k: { key: string }) => k.key === "Y")).toEqual([]);
    // A careful card has no key: the line says to click.
    const careful = { yes: { ...yes, careful: true }, no: null, rows: [], quiet: [], extras: [], tone: "attention" } as never;
    expect(V.keysLine(careful)[0]).toEqual({ key: "Y", word: "is off: click Yes, this sends work out" });
    expect(V.keysLine(careful).some((k: { key: string }) => k.key === "⇧Y")).toBe(false);
  });
});

describe("nothing waits", () => {
  it("says the agents are working only while one is", () => {
    expect(V.emptyWords(0)).toBe(V.EMPTY_IDLE_WORDS);
    expect(V.emptyWords(2)).toBe(V.EMPTY_WORDS);
    const html = render([{ title: "busy", activity: "working" } as unknown as Instance, { title: "idle", activity: "idle" } as unknown as Instance]);
    expect(html).toContain("<h2>" + V.EMPTY_WORDS + "</h2>");
  });
  it("says so with the resting flock and the way to Your list", () => {
    // No agent is at work: never "Your agents are working" (newcomer judge 4).
    const html = render([]);
    expect(html).toContain("<h2>" + V.EMPTY_IDLE_WORDS + "</h2>");
    expect(html).not.toContain("are working");
    expect(V.EMPTY_IDLE_WORDS).toBe("Nothing waits on you. No agent is working right now.");
    expect(V.EMPTY_WORDS).toBe("Nothing waits on you. Your agents are working.");
    // What is running, by name (tune-up 1.35).
    expect(V.runningWords([])).toBe("");
    expect(V.runningWords(["billing-export"])).toBe("Running now: billing-export.");
    expect(V.runningWords(["a", "b"])).toBe("Running now: a and b.");
    expect(V.runningWords(["a", "b", "c", "d", "e"])).toBe("Running now: a, b, c and 2 more.");
    expect(V.sentWords("billing-export")).toBe("Sent to billing-export.");
    expect(html.match(/class="dc-bird"/g)).toHaveLength(3);
    expect(html).toContain('id="dc-empty-yourlist"');
  });
});
