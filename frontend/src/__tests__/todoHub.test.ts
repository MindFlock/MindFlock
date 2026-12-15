/** What waits on you, in one place (docs/web-ui.md "Decisions: what waits on
 * you, in one place"; To-do folded into Decisions): the top bar's Decisions
 * item with its one count, the board (Needs you · Ready to check · the To-do
 * extension's own list), Pin as pane, the doors that open it, and the bell
 * turned into a feed with one line pointing here. Pure seams, a static
 * render of the board, and source pins for the wiring node can't render. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { NeedsYouRow } from "../lib/needsYou";
import { code, css, fn, has, src } from "./sourceText";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(() => Promise.resolve({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
let rows: NeedsYouRow[] = [];
vi.mock("../lib/needsYou", async (orig) => ({ ...((await orig()) as object), useNeedsYou: () => rows }));
vi.mock("../state/queries", async (orig) => ({
  ...((await orig()) as object),
  useInstances: () => ({ data: [{ title: "fix-login", status: "running", activity: "idle" }] }),
  useFlightKinds: () => ({ data: [] }),
}));
vi.mock("../state/runs", async (orig) => ({ ...((await orig()) as object), useRuns: () => ({ data: [] }), useOutbox: () => ({ data: [] }) }));
// The answer strip reads the session's live dialog; its own tests cover it.
// The To-do row reads the session's live dialog through useAnswerStrip; here
// nothing has been read yet (dialog null), so a row falls back to Answer.
vi.mock("../components/AnswerStrip", async (orig) => ({
  ...((await orig()) as object),
  AnswerStrip: (p: { title: string }) => createElement("div", { className: "flock-answer", "data-strip": p.title }),
  useAnswerStrip: () => ({
    state: { dialog: null, phase: "loading", picked: null, note: "" },
    pick: () => {},
    root: { current: null },
    reload: () => {},
  }),
}));

const { useUi } = await import("../state/store");
const { KEYMAP } = await import("../lib/keymap");
const { syncExtensions } = await import("../extensions/host");
const hub = await import("../lib/todoHub");
const { TodoBoard, ListView, pickForTarget, settlePick, viewForTarget } = await import("../components/todo/TodoDialog");
const { waitingList } = await import("../lib/waiting");
const { embedCtx } = await import("../components/todo/TodoListEmbed");
const { todoBadgeRefreshOn } = await import("../components/todo/useTodoBadge");
const { blockingRowFor } = await import("../components/NotificationsBell");

const row = (kind: NeedsYouRow["kind"], key: string, extra: Partial<NeedsYouRow> = {}): NeedsYouRow =>
  ({ key, title: key, rank: 1, kind, ...extra }) as NeedsYouRow;

function todoExt() {
  return {
    id: "todo",
    label: "To-do",
    enabled: true,
    origin: "builtin",
    extension: {
      module: "/extensions/todo/index.js",
      bar_label: "To-do",
      buttons: [],
      commands: [],
      surfaces: [{ id: "list", kind: "pane", title: "To-do" }],
      stylesheet: true,
      api_version: 1,
      badge: "/api/todo/badge",
    },
  } as never;
}

afterEach(() => {
  rows = [];
  syncExtensions([]);
  useUi.getState().closeDialog();
});

describe("Blocking an agent (lib/todoHub)", () => {
  it("is the Needs-you kinds an agent or a route is stopped on, in the list's order", () => {
    expect(hub.BLOCKING_KINDS).toEqual(["asking", "approval", "wait_for_me", "halted", "plan"]);
    const all = (["asking", "approval", "wait_for_me", "halted", "plan", "broken", "checks", "behaviors", "ready"] as const).map((k) =>
      row(k, k)
    );
    expect(hub.blockingRows(all).map((r) => r.kind)).toEqual(["asking", "approval", "wait_for_me", "halted", "plan"]);
  });
});

describe("the top bar's one count", () => {
  it("what needs you = lib/needsYou's count, nothing added; your to-dos marked for you said apart", () => {
    expect(hub.todoTally(2, { count: 7, needs_you: 1, open: 7, ready: 3 })).toEqual({ needYou: 2, blocked: 2, mine: 1, toCheck: 3, open: 7 });
    expect(hub.todoTally(0, { needs_you: 0, ready: 0, count: 4, open: 4 })).toEqual({ needYou: 0, blocked: 0, mine: 0, toCheck: 0, open: 4 });
  });
  it("reads an older server's answer ({count, title}) as open to-dos, anything malformed as 0", () => {
    expect(hub.todoTally(0, { count: 4, title: "4 open" })).toEqual({ needYou: 0, blocked: 0, mine: 0, toCheck: 0, open: 4 });
    expect(hub.todoTally(1, { count: 4, ready: 2 })).toMatchObject({ needYou: 1, toCheck: 2, open: 4 });
    for (const r of [null, undefined, "3", [3], {}, { count: "3" }, { count: -2, ready: NaN }])
      expect(hub.todoTally(0, r), JSON.stringify(r)).toEqual({ needYou: 0, blocked: 0, mine: 0, toCheck: 0, open: 0 });
  });
  it("one pill: the need-you count (attention), else quiet for the work to check, else none — each saying what it counts", () => {
    // The number labelled "need you" is exactly lib/needsYou's count.
    expect(hub.placePill(hub.todoTally(2, { needs_you: 1, ready: 5, open: 12 }))).toEqual({ n: 2, tone: "need", label: "2 need you" });
    expect(hub.placePill(hub.todoTally(1, { needs_you: 1 }))).toEqual({ n: 1, tone: "need", label: "1 needs you" });
    expect(hub.placePill(hub.todoTally(0, { needs_you: 0, ready: 5, open: 12 }))).toEqual({ n: 5, tone: "check", label: "5 to check" });
    // Your own to-dos (even marked for you) are never on the bar: nothing is
    // stopped on them.
    expect(hub.placePill(hub.todoTally(0, { needs_you: 2, ready: 0, open: 2 }))).toBeNull();
    expect(hub.placePill(hub.todoTally(0, { needs_you: 2, ready: 3 }))!.label).not.toContain("need");
    expect(hub.placePill(hub.todoTally(0, { needs_you: 0, ready: 0, open: 12 }))).toBeNull();
    expect(hub.placePill(hub.todoTally(0, null))).toBeNull();
  });
  it("say the breakdown in one line, zeros left out", () => {
    expect(hub.todoTallyLine(hub.todoTally(2, { needs_you: 1, ready: 5, open: 12 }))).toBe("2 need you · 5 to check · 12 open to-dos, 1 marked for you");
    expect(hub.todoTallyLine(hub.todoTally(1, {}))).toBe("1 needs you");
    expect(hub.todoTallyLine(hub.todoTally(0, { open: 4 }))).toBe("4 open to-dos");
    expect(hub.todoTallyLine(hub.todoTally(0, { open: 1 }))).toBe("1 open to-do");
    expect(hub.todoTallyLine(hub.todoTally(0, {}))).toBe("");
  });
  it("say each count in the tooltip", () => {
    expect(hub.placeTitle(hub.todoTally(0, null), " (Alt+J)")).toBe(
      "Needs you — everything waiting on you, in Decisions: agents stopped until you answer or approve, and finished work to check; your own list too. (Alt+J)"
    );
    // Two layers (E10): the plain verbs first, then exactly what is counted.
    expect(hub.placeTitle(hub.todoTally(1, null)).split("\n").slice(1)).toEqual([
      "The number: 1 needs you — sessions and routes stopped until you act.",
      "1 needs you",
    ]);
    expect(hub.placeTitle(hub.todoTally(2, { ready: 3, needs_you: 1, open: 4 })).split("\n").slice(2)).toEqual([
      "2 need you · 3 to check · 4 open to-dos, 1 marked for you",
    ]);
    expect(hub.placeTitle(hub.todoTally(0, { ready: 3, needs_you: 1, open: 4 })).split("\n")[1]).toBe("The number: 3 to check.");
  });
  it("refetch on the extension's events and on a check card changing", () => {
    expect(todoBadgeRefreshOn("addon.todo.changed")).toBe(true);
    expect(todoBadgeRefreshOn("todo.review")).toBe(true);
    expect(todoBadgeRefreshOn("session.created")).toBe(false);
    expect(todoBadgeRefreshOn(undefined)).toBe(false);
  });
  it("sit on an item right after Incoming work that never folds, one pill, nothing at zero", () => {
    const bar = code("components/TopBar.tsx");
    const intake = bar.indexOf('id="intake-btn"');
    const todo = bar.indexOf('id="todo-btn"');
    expect(intake).toBeGreaterThan(0);
    expect(todo).toBeGreaterThan(intake);
    expect(todo).toBeLessThan(bar.indexOf('id="schedule-btn"'));
    const tag = bar.slice(todo - 40, bar.indexOf("</button>", todo));
    expect(tag).not.toContain("data-fold");
    expect(tag).toContain("onClick={() => openWaiting()}");
    expect(has(tag, 'className={"tb-count tb-count-todo " + (todoCount.tone === "need" ? NEED_YOU_COUNT_CLASS : "is-quiet")}')).toBe(true);
    // Its word is "Needs you" (the unity A/B), and its name says what the
    // number counts ("Needs you, 6 need you").
    expect(hub.NEEDS_YOU_DOOR).toBe("Needs you");
    expect(tag).toContain("{NEEDS_YOU_DOOR}");
    expect(has(tag, 'aria-label={todoCount ? NEEDS_YOU_DOOR + ", " + todoCount.label : NEEDS_YOU_DOOR}')).toBe(true);
    expect((tag.match(/className=\{?"tb-count/g) || []).length).toBe(1);
    expect(has(bar, "const todo = todoTally(needsYouCount(needs), useTodoBadge());")).toBe(true);
    expect(has(bar, "const todoCount = placePill(todo);")).toBe(true);
    expect(has(bar, 'title={placeTitle(todo, keys("decisions")) + (outViews.has("todo") ? " — in its own window: click to show it" : "")}')).toBe(true);
    // ONE count on the bar: Your list's door (right after it) carries none,
    // and opens your list in Decisions (or its pinned pane).
    const mine = bar.indexOf('id="mylist-btn"');
    expect(mine).toBeGreaterThan(todo);
    expect(mine).toBeLessThan(bar.indexOf('id="schedule-btn"'));
    const door = bar.slice(mine - 40, bar.indexOf("</button>", mine));
    expect(door).toContain("onClick={() => openTodo()}");
    expect(door).toContain("{YOUR_LIST}");
    expect(door).not.toContain("tb-count");
    const raw = src("components/TopBar.tsx");
    expect(raw).toContain("New, Incoming work, Decisions and the palette never fold.");
    // The purple pill is gone: one colour (the attention fill) for what needs
    // you, an outline in the bar's own ink for work to check.
    expect(css("components/TopBar.css")).toContain("#topbar .tb-count.mf-count-need-you {");
    expect(css("components/TopBar.css")).toContain("#topbar .tb-count.tb-count-todo.is-quiet {");
    expect(css("components/TopBar.css")).not.toContain("#7d56f4");
    expect(bar).not.toContain("tb-count-blocking");
  });
});

describe("the doors", () => {
  it("land in Decisions unless pinned (and the pane exists only with the extension on)", () => {
    expect(hub.todoDoor(false, true)).toBe("dialog");
    expect(hub.todoDoor(false, false)).toBe("dialog");
    expect(hub.todoDoor(true, true)).toBe("pane");
    expect(hub.todoDoor(true, false)).toBe("dialog");
  });
  it("remember the pin in this browser", () => {
    const m = new Map<string, string>();
    const kv = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
    expect(hub.todoPinned(kv)).toBe(false);
    hub.setTodoPinned(true, kv);
    expect(m.get(hub.TODO_PINNED_KEY)).toBe("1");
    expect(hub.todoPinned(kv)).toBe(true);
    hub.setTodoPinned(false, kv);
    expect(hub.todoPinned(kv)).toBe(false);
  });
  it("Alt+T opens your list in Decisions (a free key; Ctrl+T is talk)", () => {
    const k = KEYMAP.find((e) => e.id === "todo")!;
    expect(k).toMatchObject({ key: "t", alt: true });
    expect(KEYMAP.filter((e) => e.key === "t" && e.alt && !e.mod)).toHaveLength(1);
    k.run({} as KeyboardEvent);
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart).toMatchObject({ tab: "todo" });
  });
  it("every one goes through openTodo: palette, voice, due reminder, the sidebar bar's Open", () => {
    expect(code("components/palette/CommandPalette.tsx")).toMatch(/label: YOUR_LIST \+ "…",\s*hint: "Alt\+T",[\s\S]{0,200}run: \(\) => openTodo\(\)/);
    expect(code("lib/assistantHost.ts")).toContain('if (name === "todo") openTodo();');
    expect(code("components/dialogs/TodoReminder.tsx")).toContain("openTodo();");
    expect(has(fn("extensions/ExtensionBar.tsx", "runBarButton"), "if (extId === TODO_EXT_ID && command === TODO_OPEN_COMMAND) openTodo();")).toBe(true);
    expect(code("extensions/ExtensionBar.tsx")).toContain("onClick={() => runBarButton(ext.id, b.command)}");
  });
  it("keeps the #todo address and the \"todo\" dialog name, both landing in Decisions; no dialog mounted", () => {
    expect(code("state/store.ts")).toContain('| "todo"');
    expect(code("lib/surfaceHash.ts")).toContain('todo: "todo",');
    expect(code("App.tsx")).not.toContain("<TodoDialog");
    useUi.getState().openDialogFor("todo");
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("decisions");
  });
  it("the pinned pane's way back is its head's Open as dialog", () => {
    const pane = code("components/grid/SpecialPane.tsx");
    expect(pane).toContain("{extKey === TODO_PANE_KEY && (");
    expect(pane).toContain("openTodoAsDialog();");
    expect(hub.TODO_PANE_KEY).toBe("todo:list");
  });
});

describe("the dialog's selection", () => {
  const rs = [row("asking", "a"), row("plan", "b", { plan: 2 })];
  it("a target names a Needs-you row by key, by session, by its run, or a card to check", () => {
    const g = row("approval", "run::r1", { title: "", waiting: { key: "run::r1", title: "", kind: "approve", run: { id: "r1" } } as never });
    expect(pickForTarget(rs, [], "b")).toEqual({ group: "blocking", key: "b" });
    expect(pickForTarget([...rs, g], [], "run:r1")).toEqual({ group: "blocking", key: "run::r1" });
    expect(pickForTarget(rs, [{ id: "rv_1", session: "z" } as never], "z")).toEqual({ group: "ready", id: "rv_1" });
    expect(pickForTarget(rs, [], "nope")).toBeNull();
    expect(pickForTarget(rs, [], null)).toBeNull();
    // Your list's views are tabs, not picks.
    expect(viewForTarget("couldnt-do")).toBe("couldnt");
    expect(viewForTarget("leftovers")).toBe("leftovers");
    expect(viewForTarget("todo:history")).toBe("history");
    expect(viewForTarget("b")).toBeNull();
  });
  it("keeps the pick while it is there, else the first Needs-you row, else the first card to check", () => {
    // The cards are lib/waiting's check group already (ONE filter, upstream:
    // review/model listedCards) — no second verdict filter here.
    const cards = [{ id: "rv_y" }, { id: "rv_x" }];
    expect(settlePick({ group: "blocking", key: "b" }, rs, cards)).toEqual({ group: "blocking", key: "b" });
    expect(settlePick({ group: "blocking", key: "gone" }, rs, cards)).toEqual({ group: "blocking", key: "a" });
    expect(settlePick({ group: "ready", id: "rv_x" }, rs, cards)).toEqual({ group: "ready", id: "rv_x" });
    expect(settlePick(null, [], cards)).toEqual({ group: "ready", id: "rv_y" });
    expect(settlePick(null, [], [])).toBeNull();
    // A to-do of yours stays picked, Blocking rows or not: the list says
    // when it is gone (onPick(null)).
    expect(settlePick({ group: "yours", id: "t1" }, rs, cards)).toEqual({ group: "yours", id: "t1" });
  });
  it("hands the extension's list ctx.embedded (and its History tab)", () => {
    expect(embedCtx("todo")).toEqual({ embedded: true });
    expect(embedCtx("history")).toEqual({ embedded: true, tab: "history" });
  });
  it("hands it the right pane, so a picked to-do draws there", () => {
    const host = {} as HTMLElement;
    const onPick = () => {};
    const onControls = () => {};
    expect(embedCtx("todo", { host, onPick, onControls })).toEqual({ embedded: true, detailHost: host, onPick, onControls });
    expect(embedCtx("history", { host: null, onPick, onControls })).toEqual({ embedded: true, tab: "history", onPick, onControls });
    const body = code("components/todo/TodoDialog.tsx");
    expect(body).toContain('id="todo-ext-detail" ref={setListHost} hidden={shown?.group !== "yours"}');
    expect(body).toContain('listCtl.pick("first");');
    expect(body).toContain("listCtl?.pick?.(null);");
  });
});

/** The board: what needs you (and the work to check), or your list. */
function render(target: string | null = null, yours = false) {
  const client = new QueryClient();
  const list = waitingList(rows, []);
  const board = yours
    ? createElement(ListView, { view: "todo", leave: () => {} })
    : createElement(TodoBoard, { parts: { needs: true, check: true }, list, target, leave: () => {} });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, board));
}

describe("the board", () => {
  it("with nothing waiting, says so", () => {
    const html = render();
    expect(html).not.toContain("todo-group-blocking");
    // One line, one column: not a "nothing" on each side.
    expect(html).toContain('<div class="todo-body is-empty" data-layout="list"><p class="todo-empty-line muted" id="todo-list-empty">Nothing needs you right now.');
    expect(html).not.toContain("todo-detail-pane");
  });

  it("your list with the extension off says where to turn it on; on, it mounts the extension's list", () => {
    let html = render(null, true);
    expect(html).toContain('id="todo-ext-off"');
    expect(html).toContain("Turn it on in Settings → Extensions");
    syncExtensions([todoExt()]);
    html = render(null, true);
    expect(html).not.toContain("todo-ext-off");
    expect(html).toContain('class="todo-ext-embed"');
  });

  it("lists Needs-you rows first, each with its action in the row, the first selected with its detail", () => {
    rows = [
      row("asking", "fix-login", { rank: 0, attn: { p: 0, title: "fix-login", reason: "Question", question: "Which branch?" } }),
      row("plan", "docs", { plan: 3 }),
    ];
    const html = render();
    expect(html).toContain('id="todo-group-blocking"');
    // Its count wears the attention tone, like every need-you count.
    expect(html).toMatch(/Needs you<span class="todo-count mf-count-need-you">2<\/span>/);
    // One row component for every item: name, chip, then its own action —
    // a question in words gets Answer, the plan its Open.
    expect(html.match(/class="todo-row[ "]/g)?.length).toBe(2);
    expect(html).toContain('<span class="todo-row-name">fix-login</span><span class="todo-chip mf-chip mf-chip-sm mf-tone-attention"');
    expect(html).toContain(">Question</span>");
    expect(html).toContain('title="Read the plan on the session&#x27;s Map and press Go">Open</button>');
    // The first row is selected; the right side is its detail.
    expect(html).toMatch(/aria-current="true" data-needs="fix-login"/);
    expect(html).toContain('class="todo-detail todo-blocking-detail"');
    expect(html).toContain('class="todo-prompt"');
    expect(html).toContain("Which branch?");
    expect(html).toContain(">Answer<");
    expect(html).not.toContain("Answer…");
    expect(html).toContain(">Open session<");
  });

  it("opens on the row its target names", () => {
    rows = [row("asking", "fix-login", { attn: { p: 0, title: "fix-login", reason: "Question" } }), row("plan", "docs", { plan: 1 })];
    const html = render("docs");
    expect(html).toMatch(/aria-current="true" data-needs="docs"/);
    expect(html).toContain(">Open the plan<");
  });

  it("builds the Ready to check group and its detail from the review module's interface", () => {
    const dlg = code("components/todo/TodoDialog.tsx");
    expect(dlg).toContain('import { CheckCardDetail, ReadyToCheckList, type ReviewCard } from "./review";');
    expect(dlg).toContain("onSelect={(id) => pickHere({ group: \"ready\", id })}");
    expect(dlg).toContain("<CheckCardDetail id={shown.id} onClose={() => setPick(null)} />");
  });
});

describe("the bell is a feed", () => {
  it("has no Needs-you section; its badge counts unread alerts (and says so); one line points at Decisions", () => {
    const bell = code("components/NotificationsBell.tsx");
    expect(bell).not.toContain("notif-attn");
    expect(bell).not.toContain("<AnswerStrip");
    expect(bell).not.toContain("<WaitingRow");
    expect(bell).toContain('className={"notif-badge unread" + (needCount === 0 ? " hidden" : "")}');
    expect(bell).toContain("{waitingLine(attn.length)}");
    expect(hub.waitingLine(3)).toBe("3 need you → Decisions");
    expect(hub.waitingLine(1)).toBe("1 needs you → Decisions");
  });
  it("an mf-open-bell naming a Needs-you row opens Decisions on it instead", () => {
    const rs = [row("asking", "fix-login"), row("approval", "run::r1", { title: "", waiting: { run: { id: "r1" } } as never })];
    expect(blockingRowFor(rs, "fix-login")?.key).toBe("fix-login");
    expect(blockingRowFor(rs, "run:r1")?.key).toBe("run::r1");
    expect(blockingRowFor(rs, "")).toBeNull();
    expect(blockingRowFor(rs, "other")).toBeNull();
    expect(code("components/NotificationsBell.tsx")).toContain("openWaiting(row.key);");
  });
});

describe("the extension host mounts a surface in place", () => {
  it("embeds without a pane or the extension dialog, and disposes on unmount", () => {
    const host = code("extensions/host.ts");
    expect(host).toContain('kind: "pane" | "dialog" | "embed";');
    expect(has(fn("extensions/host.ts", "mountExtEmbed"), "rec.embeds.set(key, runtime);")).toBe(true);
    expect(has(fn("extensions/host.ts", "deactivateExtension"), "for (const runtime of rec.embeds.values()) disposeRuntime(extId, runtime);")).toBe(true);
    expect(code("components/todo/TodoListEmbed.tsx")).toContain('mountExtEmbed(TODO_EXT_ID, "list", el, ctx, () => closeRef.current())');
  });
  it("is a no-op for an extension that is off", async () => {
    const { mountExtEmbed } = await import("../extensions/host");
    expect(mountExtEmbed("todo", "list", {} as HTMLElement).key).toBe("");
  });
});
