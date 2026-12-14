/** To-do, the place for what waits on you (docs/vision/todo.md, phases 1 +
 * 2 UI): the top bar's To-do item with its one count, the To-do
 * dialog (Blocking an agent · Ready to check · the To-do extension's own
 * list), Pin as pane, the doors that open it, and the bell turned into a
 * feed with one line pointing here. Pure seams, a static render of the
 * dialog, and source pins for the wiring node can't render. */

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
vi.mock("../state/runs", async (orig) => ({ ...((await orig()) as object), useRuns: () => ({ data: [] }) }));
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
const { TodoDialog, TodoDialogBody, TODO_INTRO, rowForTarget, settlePick } = await import("../components/todo/TodoDialog");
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
  it("one pill: the need-you count (attention), else quiet for to-dos marked for you and work to check, else none — each saying what it counts", () => {
    // The number labelled "need you" is exactly lib/needsYou's count.
    expect(hub.todoPill(hub.todoTally(2, { needs_you: 1, ready: 5, open: 12 }))).toEqual({ n: 2, tone: "need", label: "2 need you" });
    expect(hub.todoPill(hub.todoTally(1, { needs_you: 1 }))).toEqual({ n: 1, tone: "need", label: "1 needs you" });
    expect(hub.todoPill(hub.todoTally(0, { needs_you: 0, ready: 5, open: 12 }))).toEqual({ n: 5, tone: "check", label: "5 in To-do: 5 to check" });
    expect(hub.todoPill(hub.todoTally(0, { needs_you: 2, ready: 3, open: 2 }))).toEqual({
      n: 5,
      tone: "check",
      label: "5 in To-do: 2 to-dos marked for you, 3 to check",
    });
    // Nothing quiet is ever called "need you".
    expect(hub.todoPill(hub.todoTally(0, { needs_you: 2, ready: 3 }))!.label).not.toContain("need");
    // Open to-dos that don't need you are not a count on the bar.
    expect(hub.todoPill(hub.todoTally(0, { needs_you: 0, ready: 0, open: 12 }))).toBeNull();
    expect(hub.todoPill(hub.todoTally(0, null))).toBeNull();
  });
  it("say the breakdown in one line, zeros left out", () => {
    expect(hub.todoTallyLine(hub.todoTally(2, { needs_you: 1, ready: 5, open: 12 }))).toBe("2 need you · 5 to check · 12 open to-dos, 1 marked for you");
    expect(hub.todoTallyLine(hub.todoTally(1, {}))).toBe("1 needs you");
    expect(hub.todoTallyLine(hub.todoTally(0, { open: 4 }))).toBe("4 open to-dos");
    expect(hub.todoTallyLine(hub.todoTally(0, { open: 1 }))).toBe("1 open to-do");
    expect(hub.todoTallyLine(hub.todoTally(0, {}))).toBe("");
  });
  it("say each count in the tooltip", () => {
    expect(hub.todoTitle(hub.todoTally(0, null), " (Alt+T)")).toBe(
      "To-do — what's waiting on you: agents stopped until you answer or approve, finished work to check, and your own list. (Alt+T)"
    );
    // Two layers (E10): the plain verbs first, then exactly what is counted.
    expect(hub.todoTitle(hub.todoTally(1, null), " (Alt+T)").split("\n")).toEqual([
      "To-do — what's waiting on you. 1 needs you: agents stopped until you answer or approve. Also here: finished work to check, and your own list. (Alt+T)",
      "Counted: sessions and routes stopped until you act.",
      "1 needs you",
    ]);
    expect(hub.todoTitle(hub.todoTally(2, { ready: 3, needs_you: 1, open: 4 })).split("\n").slice(1)).toEqual([
      "Counted: sessions and routes stopped until you act.",
      "2 need you · 3 to check · 4 open to-dos, 1 marked for you",
    ]);
    expect(hub.todoTitle(hub.todoTally(0, { ready: 3, needs_you: 1, open: 4 })).split("\n")[1]).toBe(
      "The number: 4 in To-do: 1 to-do marked for you, 3 to check"
    );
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
    expect(tag).toContain("onClick={() => openTodo()}");
    expect(has(tag, 'className={"tb-count tb-count-todo " + (todoCount.tone === "need" ? NEED_YOU_COUNT_CLASS : "is-quiet")}')).toBe(true);
    // Its name says what the number counts ("To-do, 6 need you").
    expect(has(tag, 'aria-label={todoCount ? "To-do, " + todoCount.label : "To-do"}')).toBe(true);
    expect((tag.match(/className=\{?"tb-count/g) || []).length).toBe(1);
    expect(has(bar, "const todo = todoTally(needsYouCount(needs), useTodoBadge());")).toBe(true);
    expect(has(bar, "const todoCount = todoPill(todo);")).toBe(true);
    expect(has(bar, 'title={todoTitle(todo, keys("todo")) + (outViews.has("todo") ? " — in its own window: click to show it" : "")}')).toBe(true);
    const raw = src("components/TopBar.tsx");
    expect(raw).toContain("New, Incoming work, To-do and the palette never fold.");
    expect(raw).not.toContain("Everything that waits on you is the\n * bell's");
    // The purple pill is gone: one colour (the attention fill) for what needs
    // you, an outline in the bar's own ink for work to check.
    expect(css("components/TopBar.css")).toContain("#topbar .tb-count.mf-count-need-you {");
    expect(css("components/TopBar.css")).toContain("#topbar .tb-count.tb-count-todo.is-quiet {");
    expect(css("components/TopBar.css")).not.toContain("#7d56f4");
    expect(bar).not.toContain("tb-count-blocking");
  });
});

describe("the doors", () => {
  it("land on the dialog unless pinned (and the pane exists only with the extension on)", () => {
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
  it("Alt+T opens the To-do dialog (a free key; Ctrl+T is talk)", () => {
    const k = KEYMAP.find((e) => e.id === "todo")!;
    expect(k).toMatchObject({ key: "t", alt: true });
    expect(KEYMAP.filter((e) => e.key === "t" && e.alt && !e.mod)).toHaveLength(1);
    k.run({} as KeyboardEvent);
    expect(useUi.getState().openDialog).toBe("todo");
  });
  it("every one goes through openTodo: palette, voice, due reminder, the sidebar bar's Open", () => {
    expect(code("components/palette/CommandPalette.tsx")).toMatch(/label: "To-do…",\s*hint: "Alt\+T",[\s\S]{0,200}run: \(\) => openTodo\(\)/);
    expect(code("lib/assistantHost.ts")).toContain('if (name === "todo") openTodo();');
    expect(code("components/dialogs/TodoReminder.tsx")).toContain("openTodo();");
    expect(has(fn("extensions/ExtensionBar.tsx", "runBarButton"), "if (extId === TODO_EXT_ID && command === TODO_OPEN_COMMAND) openTodo();")).toBe(true);
    expect(code("extensions/ExtensionBar.tsx")).toContain("onClick={() => runBarButton(ext.id, b.command)}");
  });
  it("is a dialog name with a #todo address, mounted in the app", () => {
    expect(code("state/store.ts")).toContain('| "todo"');
    expect(code("lib/surfaceHash.ts")).toContain('todo: "todo",');
    expect(code("App.tsx")).toContain("<TodoDialog />");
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
  it("a target names a Blocking row by key, by session, or by its group", () => {
    const g = row("approval", "run::r1", { title: "", waiting: { key: "run::r1", title: "", kind: "approve", run: { id: "r1" } } as never });
    expect(rowForTarget(rs, "b")?.key).toBe("b");
    expect(rowForTarget([...rs, g], "run:r1")?.key).toBe("run::r1");
    expect(rowForTarget(rs, "nope")).toBeNull();
    expect(rowForTarget(rs, null)).toBeNull();
  });
  it("keeps the pick while it is there, else the first Blocking row, else the first open card", () => {
    const cards = [
      { id: "rv_x", verdict: { state: "looks_good" as const } },
      { id: "rv_y", verdict: { state: "open" as const } },
    ];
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

/** The open dialog. (A static render reads the store's initial state, so the
 * open/closed switch itself is pinned by source.) */
function render(target: string | null = null) {
  const client = new QueryClient();
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(TodoDialogBody, { target })));
}

describe("the dialog", () => {
  it("draws nothing while closed", () => {
    const client = new QueryClient();
    expect(renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(TodoDialog)))).toBe("");
    expect(code("components/todo/TodoDialog.tsx")).toContain('const open = useUi((s) => s.openDialog === "todo");');
  });

  it("has its head: title, intro, History, Pin as pane, Close", () => {
    const html = render();
    expect(html).toContain('id="todo-dialog"');
    expect(html).toContain("top-dialog");
    expect(html).toContain('<h2 id="todo-title">To-do</h2>');
    expect(html).toContain(TODO_INTRO);
    for (const id of ["todo-history", "todo-pin", "todo-close"]) expect(html).toContain('id="' + id + '"');
  });

  it("with nothing waiting, says so — and with the extension off, where to turn it on", () => {
    const html = render();
    expect(html).not.toContain("todo-group-blocking");
    expect(html).toContain("Nothing is blocked on you and nothing is waiting to be checked.");
    expect(html).toContain('id="todo-ext-off"');
    expect(html).toContain("Turn it on in Settings → Extensions");
    // History and the pane are the extension's.
    expect(html).toMatch(/id="todo-history"[^>]*disabled/);
    expect(html).toMatch(/id="todo-pin"[^>]*disabled/);
  });

  it("with the extension on, mounts its list in place of the off line", () => {
    syncExtensions([todoExt()]);
    const html = render();
    expect(html).not.toContain("todo-ext-off");
    expect(html).toContain('class="todo-ext-embed"');
    expect(html).not.toMatch(/id="todo-pin"[^>]*disabled/);
  });

  it("lists Blocking rows first, each with its action in the row, the first selected with its detail", () => {
    rows = [
      row("asking", "fix-login", { rank: 0, attn: { p: 0, title: "fix-login", reason: "Question", question: "Which branch?" } }),
      row("plan", "docs", { plan: 3 }),
    ];
    const html = render();
    expect(html).toContain('id="todo-group-blocking"');
    // Its count wears the attention tone, like every need-you count.
    expect(html).toMatch(/Need you<span class="todo-count mf-count-need-you">2<\/span>/);
    // One row component for every item: name, chip, then its own action —
    // a question in words gets Answer, the plan its Open.
    expect(html.match(/class="todo-row[ "]/g)?.length).toBe(2);
    expect(html).toContain('<span class="todo-row-name">fix-login</span><span class="todo-chip mf-chip mf-chip-sm mf-tone-attention"');
    expect(html).toContain(">Question</span>");
    expect(html).toContain('title="Read the plan on the session&#x27;s Map and press Go">Open</button>');
    // The groups in order: Blocking, (Ready to check), your list.
    expect(html.indexOf("todo-group-blocking")).toBeLessThan(html.indexOf("todo-group-yours"));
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
    expect(dlg).toContain('import { CheckCardDetail, ReadyToCheckGroup, useReviewCards, type ReviewCard } from "./review";');
    expect(dlg).toContain("onSelect={(id) => pickHere({ group: \"ready\", id })}");
    expect(dlg).toContain("<CheckCardDetail id={shown.id} onClose={() => setPick(null)} />");
  });
});

describe("the bell is a feed", () => {
  it("has no Needs-you section; its badge counts unread alerts (and says so); one line points at To-do", () => {
    const bell = code("components/NotificationsBell.tsx");
    expect(bell).not.toContain("notif-attn");
    expect(bell).not.toContain("<AnswerStrip");
    expect(bell).not.toContain("<WaitingRow");
    expect(bell).toContain('className={"notif-badge unread" + (needCount === 0 ? " hidden" : "")}');
    expect(bell).toContain("{waitingLine(attn.length)}");
    expect(hub.waitingLine(3)).toBe("3 need you → To-do");
    expect(hub.waitingLine(1)).toBe("1 needs you → To-do");
  });
  it("an mf-open-bell naming a Blocking row opens To-do on it instead", () => {
    const rs = [row("asking", "fix-login"), row("approval", "run::r1", { title: "", waiting: { run: { id: "r1" } } as never })];
    expect(blockingRowFor(rs, "fix-login")?.key).toBe("fix-login");
    expect(blockingRowFor(rs, "run:r1")?.key).toBe("run::r1");
    expect(blockingRowFor(rs, "")).toBeNull();
    expect(blockingRowFor(rs, "other")).toBeNull();
    expect(code("components/NotificationsBell.tsx")).toContain('useUi.getState().openDialogFor("todo", row.key);');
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
