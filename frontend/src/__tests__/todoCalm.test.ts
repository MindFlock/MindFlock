/** Calm To-do, now Decisions' List (the A/Bs in ~/MindFlock/ux-lab/orla-ab
 * TODO-REPORT.md and UNITY-REPORT.md): the list most urgent first, ONE action
 * per row with a ⋯ for the rest, the picked item whole on the right under
 * "Start here", + Add in the head, and One at a time / List as the person's
 * choice — every capability still reachable. Pure seams, static renders, and
 * source pins for what node can't render (CSS, the extension's own DOM). */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { NeedsYouRow } from "../lib/needsYou";
import { code, css } from "./sourceText";
// @ts-ignore -- untyped ES module outside src/
import * as view from "../../../backend/web/static/extensions/todo/view.js";
import EXT_CSS from "../../../backend/web/static/extensions/todo/style.css?raw";
import VIEW_JS from "../../../backend/web/static/extensions/todo/view.js?raw";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(() => Promise.resolve({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
let rows: NeedsYouRow[] = [];
vi.mock("../lib/needsYou", async (orig) => ({ ...((await orig()) as object), useNeedsYou: () => rows, useAttentionRows: () => rows }));
vi.mock("../state/queries", async (orig) => ({
  ...((await orig()) as object),
  useInstances: () => ({ data: [{ title: "fix-login", status: "running", activity: "idle" }] }),
  useFlightKinds: () => ({ data: [] }),
}));
vi.mock("../state/runs", async (orig) => ({ ...((await orig()) as object), useRuns: () => ({ data: [] }), useOutbox: () => ({ data: [] }) }));
vi.mock("../components/AnswerStrip", async (orig) => ({
  ...((await orig()) as object),
  useAnswerStrip: () => ({
    state: { dialog: null, phase: "loading", picked: null, note: "" },
    pick: () => {},
    root: { current: null },
    reload: () => {},
  }),
}));

const { TodoBoard } = await import("../components/todo/TodoDialog");
const { DecisionsView } = await import("../components/decisions/DecisionsView");
const { embedCtx } = await import("../components/todo/TodoListEmbed");
const { byUrgency } = await import("../lib/needsYou");
const { focusLead, waitingList } = await import("../lib/waiting");
const deck = await import("../lib/deckMode");

const row = (kind: NeedsYouRow["kind"], key: string, extra: Partial<NeedsYouRow> = {}): NeedsYouRow =>
  ({ key, title: key, rank: 1, kind, ...extra }) as NeedsYouRow;

/** Decisions' List: the board over what needs you and the work to check. */
function render() {
  const client = new QueryClient();
  const board = createElement(TodoBoard, { parts: { needs: true, check: true }, list: waitingList(rows, []), leave: () => {} });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, board));
}

/** The whole Decisions view (its head, tabs, and body in the chosen mode). */
function renderView() {
  const client = new QueryClient();
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(DecisionsView)));
}

function memStorage(init: Record<string, string> = {}) {
  const m = new Map(Object.entries(init));
  return {
    getItem: (k: string) => (m.has(k) ? (m.get(k) as string) : null),
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  };
}

afterEach(() => {
  rows = [];
  vi.unstubAllGlobals();
});

describe("most urgent first (lib/needsYou byUrgency — THE order)", () => {
  it("a prompt, then your steps (approval, Wait for me, plan), then a halted route, then a paused one; ties keep their order", () => {
    const list = [
      row("wait_for_me", "paused", { waiting: { kind: "flight_paused" } as never }),
      row("halted", "halted"),
      row("plan", "plan", { plan: 2 }),
      row("asking", "ask1"),
      row("wait_for_me", "step", { waiting: { kind: "flight_wait" } as never }),
      row("asking", "ask2"),
      row("approval", "approve"),
    ];
    expect(byUrgency(list).map((r) => r.key)).toEqual(["ask1", "ask2", "approve", "step", "plan", "halted", "paused"]);
    expect(list[0].key).toBe("paused"); // a copy, not the caller's array
  });

  it("the lead over the picked item: Start here on the first, its place among the rest", () => {
    expect(focusLead(0, 6)).toEqual({ label: "Start here", of: "1 of 6 that need you" });
    expect(focusLead(2, 6)).toEqual({ label: "Needs you", of: "3 of 6 that need you" });
    expect(focusLead(0, 1)).toEqual({ label: "Start here", of: "" });
  });

  it("the mode is one card at a time unless the person pressed List, remembered; older keys say nothing", () => {
    const kv = memStorage();
    expect(deck.DEFAULT_DECK_MODE).toBe("cards");
    expect(deck.deckMode(kv)).toBe("cards");
    deck.setDeckMode("list", kv);
    expect(kv.m.get("mf_decisions_mode_pick")).toBe("list");
    expect(deck.deckMode(kv)).toBe("list");
    deck.setDeckMode("cards", kv);
    expect(deck.deckMode(kv)).toBe("cards");
    // v0.19.0's key held a boot default as often as a choice: not read.
    expect(deck.deckMode(memStorage({ mf_decisions_mode: "list" }))).toBe("cards");
    expect(deck.deckMode(memStorage({ mf_todo_layout: "classic" }))).toBe("cards");
    for (const v of ["classic", "x"]) expect(deck.deckMode(memStorage({ mf_decisions_mode_pick: v }))).toBe("cards");
    expect(deck.deckMode(null)).toBe("cards");
    const broken = { getItem: () => { throw new Error("denied"); } };
    expect(deck.deckMode(broken)).toBe("cards");
  });
});

describe("the list", () => {
  it("draws each waiting item as one calm row: name, chip, one line, ONE action and ⋯", () => {
    rows = [
      row("plan", "docs", { plan: 3 }),
      row("asking", "fix-login", { attn: { p: 0, title: "fix-login", reason: "Question", question: "Which branch?" } }),
    ];
    const html = render();
    expect(html).toContain('data-layout="list"');
    // Most urgent first: the question before the plan, and it is picked.
    expect(html.indexOf('data-needs="fix-login"')).toBeLessThan(html.indexOf('data-needs="docs"'));
    expect(html).toMatch(/aria-current="true" data-needs="fix-login"/);
    // Every row has the ⋯ (CSS hides it when it would show nothing).
    expect(html.match(/class="btn btn-secondary btn-sm todo-more"/g)?.length).toBe(2);
    expect(html).toContain('aria-expanded="false" aria-label="More actions"');
    // No purpose line in the row: it is on the right, with the whole stop.
    expect(html).not.toContain("todo-row-purpose");
    // The picked one, whole, under "Start here".
    expect(html).toMatch(/<span class="todo-focus-label">Start here<\/span><span class="muted">1 of 2 that need you<\/span>/);
    expect(html).toContain('class="todo-detail todo-blocking-detail"');
    expect(html).toContain("Which branch?");
  });

  it("the group is headed like Ready to check, its count THE count in the need-you fill; no head line repeats it", () => {
    rows = [row("asking", "fix-login")];
    expect(render()).toMatch(/<h2 class="todo-group-head mf-section-label" id="todo-group-blocking-h">Needs you<span class="todo-count mf-count-need-you">1<\/span><\/h2>/);
    expect(render()).not.toContain("todo-tally");
    vi.stubGlobal("localStorage", memStorage({ mf_decisions_mode_pick: "list" }));
    const view = renderView();
    // Needs you's head says its count once, in the title (T-034): no tab
    // row repeating it, no second count line.
    expect(view).toMatch(/<h1 class="dc-title" id="dc-title">Needs you/);
    expect(view).not.toContain("dlg-tab-count");
    expect(view).not.toContain('class="dc-count"');
    expect((view.match(/class="dc-pill/g) || []).length).toBeLessThanOrEqual(1);
  });

  it("hands the embedded list the calm flag", () => {
    expect(embedCtx("todo", null, true)).toEqual({ embedded: true, calm: true });
    expect(embedCtx("todo", null)).toEqual({ embedded: true });
    expect(code("components/todo/TodoDialog.tsx")).toMatch(/<TodoListEmbed[^>]*\bcalm \/>/);
  });

  it("one action shows; the rest wait behind ⋯, in place; no ⋯ when there is nothing behind it", () => {
    const sheet = css("components/todo/TodoDialog.css");
    expect(sheet).toContain(".todo-row-acts:not(.is-open) > :not(:first-child):not(.todo-more) {");
    expect(sheet).toContain(".todo-row-acts:not(:has(> :nth-child(3))) > .todo-more {");
    expect(code("components/todo/TodoRow.tsx")).toContain('className={"todo-row-acts" + (more ? " is-open" : "")}');
  });
});

describe("Needs you's head: one place, every capability (T-034)", () => {
  it("the title and its one count; no tab row, no mode toggle; ⋯ with Pin; every old tab still reachable", () => {
    rows = [row("asking", "fix-login"), row("plan", "docs", { plan: 1 })];
    const html = renderView();
    expect(html).toContain('id="decisions-view"');
    expect(html).toContain('aria-label="Needs you"');
    expect(html).toMatch(/<h1 class="dc-title" id="dc-title">Needs you/);
    // The view's own tabs and toggle are gone: One at a time / List is the
    // lower bar's middle (T-019), and so are Your list and Your answers.
    expect(html).not.toContain('id="dc-tabs"');
    expect(html).not.toContain('id="dc-mode"');
    const bar = code("components/LowerBar.tsx");
    expect(bar).toContain('id: "lower.needsyou.mode",');
    expect(bar).toContain('id: "lower.needsyou.pages",');
    expect(bar).toContain('onClick={() => useUi.getState().openDecisions({ tab: "todo" })}>');
    expect(bar).toContain('onClick={() => useUi.getState().openDecisions({ tab: "history" })}>');
    // Where each old tab went: Your list holds Couldn't do and Left over as
    // its tabs, History is Your answers; the queue's foot opens both too.
    const v = code("components/decisions/DecisionsView.tsx");
    expect(v).toContain('const yourListTabs = listTabs.map((t) => (t.key === "history" ? { ...t, key: LIST_HISTORY_TAB, label: "Done or dismissed" } : t));');
    expect(v).toContain('onYourList={() => onPage("todo")}');
    // Your answers is reached from the lower bar alone (never also a foot of
    // the queue: nothing on screen twice).
    expect(v).not.toContain("onAnswers=");
    expect(code("components/LowerBar.tsx")).toContain('onClick={() => useUi.getState().openDecisions({ tab: "history" })}>');
    expect(v).toContain('{tab !== "history" && tab !== NOT_DONE_TAB && <AddDoor onAdd={addToList} />}');
    // ⋯: a window of its own, your list as a pane.
    expect(html).toMatch(/<details class="todo-menu dc-menu" id="dc-menu">/);
    expect(html).toContain('id="dc-pin"');
  });

  it("List mode draws the same stack, wide, under the same head", () => {
    vi.stubGlobal("localStorage", memStorage({ mf_decisions_mode_pick: "list" }));
    rows = [row("plan", "docs", { plan: 1 }), row("asking", "fix-login", { attn: { p: 0, title: "fix-login", reason: "Question", question: "Which branch?" } })];
    const html = renderView();
    expect(html).toContain('data-mode="list"');
    expect(html).toContain('class="dc-split is-list');
    expect(html).not.toContain('data-layout="list"');
    expect(html).not.toContain('id="dc-mode"');
    expect(html).toMatch(/<h1 class="dc-title" id="dc-title">Needs you/);
  });

  it("+ Add opens your list's tab and focuses its Add box; the ⋯ closes on a press elsewhere", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain('setTab("todo");\n    focusAddBox("#decisions-view");');
    expect(view).toContain('document.addEventListener("pointerdown", away, true);');
    expect(code("components/todo/TodoDialog.tsx")).toContain('document.querySelector<HTMLInputElement>(root + " .mfx-todo-add input")');
  });
});

describe("the embedded list, calm (the To-do extension)", () => {
  it("is calm only embedded and asked for", () => {
    expect(view.isCalm({ embedded: true, calm: true })).toBe(true);
    expect(view.isCalm({ embedded: true })).toBe(false);
    expect(view.isCalm({ calm: true })).toBe(false);
    expect(view.asksLabel(true)).toBe("For you");
    expect(view.asksLabel(false)).toBe("Needs you");
    expect(VIEW_JS).toContain('root.classList.toggle("is-calm", calm);');
    // Under "For you", a plain ask's "Needs you" chip would only repeat it.
    expect(VIEW_JS).toContain('!(calm && t.kind === "needs_you")');
  });

  it("drops its own tab strip and puts the Add box first", () => {
    expect(EXT_CSS).toContain(".mfx-todo.mfx-todo-root.is-calm .mfx-todo-head .mfx-todo-tabs {\n  display: none;");
    expect(EXT_CSS).toContain(".mfx-todo.mfx-todo-root.is-calm .mfx-todo-add {\n  order: -1;");
  });
});

describe("headings", () => {
  it("no level is skipped: the page's h2 sections, their groups h3", () => {
    // Drawn only when something waits, so a browser walk can miss it.
    expect(VIEW_JS).not.toContain('el("h4"');
    expect(VIEW_JS.match(/el\("h3", \{ class: "mfx-todo-tier-head/g)?.length).toBe(4);
  });
});
