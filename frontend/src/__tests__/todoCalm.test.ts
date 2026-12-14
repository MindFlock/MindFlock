/** Calm To-do (the A/B in ~/MindFlock/ux-lab/orla-ab/TODO-REPORT.md): the
 * list most urgent first, ONE action per row with a ⋯ for the rest, the
 * picked item whole on the right under "Start here", + Add in the head, and
 * "One thing at a time" as the person's choice — every capability still
 * reachable. Pure seams, static renders, and source pins for what node can't
 * render (CSS, the extension's own DOM). */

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
vi.mock("../lib/needsYou", async (orig) => ({ ...((await orig()) as object), useNeedsYou: () => rows }));
vi.mock("../state/queries", async (orig) => ({
  ...((await orig()) as object),
  useInstances: () => ({ data: [{ title: "fix-login", status: "running", activity: "idle" }] }),
  useFlightKinds: () => ({ data: [] }),
}));
vi.mock("../state/runs", async (orig) => ({ ...((await orig()) as object), useRuns: () => ({ data: [] }) }));
vi.mock("../components/AnswerStrip", async (orig) => ({
  ...((await orig()) as object),
  useAnswerStrip: () => ({
    state: { dialog: null, phase: "loading", picked: null, note: "" },
    pick: () => {},
    root: { current: null },
    reload: () => {},
  }),
}));

const { TodoDialogBody } = await import("../components/todo/TodoDialog");
const { embedCtx } = await import("../components/todo/TodoListEmbed");
const layout = await import("../lib/todoLayout");

const row = (kind: NeedsYouRow["kind"], key: string, extra: Partial<NeedsYouRow> = {}): NeedsYouRow =>
  ({ key, title: key, rank: 1, kind, ...extra }) as NeedsYouRow;

function render() {
  const client = new QueryClient();
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(TodoDialogBody, { target: null })));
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

describe("most urgent first (lib/todoLayout)", () => {
  it("a prompt, then your steps, then a halted route, then a paused one; ties keep their order", () => {
    const list = [
      row("wait_for_me", "paused", { waiting: { kind: "flight_paused" } as never }),
      row("halted", "halted"),
      row("plan", "plan", { plan: 2 }),
      row("asking", "ask1"),
      row("wait_for_me", "step", { waiting: { kind: "flight_wait" } as never }),
      row("asking", "ask2"),
      row("approval", "approve"),
    ];
    expect(layout.byUrgency(list).map((r) => r.key)).toEqual(["ask1", "ask2", "plan", "step", "approve", "halted", "paused"]);
    expect(list[0].key).toBe("paused"); // a copy, not the caller's array
  });

  it("the lead over the picked item: Start here on the first, its place among the rest", () => {
    expect(layout.focusLead(0, 6)).toEqual({ label: "Start here", of: "1 of 6 that need you" });
    expect(layout.focusLead(2, 6)).toEqual({ label: "Needs you", of: "3 of 6 that need you" });
    expect(layout.focusLead(0, 1)).toEqual({ label: "Start here", of: "" });
  });

  it("the layout is the list unless the person chose one thing at a time, remembered", () => {
    const kv = memStorage();
    expect(layout.todoLayout(kv)).toBe("list");
    layout.setTodoLayout("focus", kv);
    expect(kv.m.get("mf_todo_layout")).toBe("focus");
    expect(layout.todoLayout(kv)).toBe("focus");
    layout.setTodoLayout("list", kv);
    expect(kv.m.has("mf_todo_layout")).toBe(false);
    // The A/B's other values (and junk) read as the default.
    for (const v of ["classic", "urgency", "split", "x"]) expect(layout.todoLayout(memStorage({ mf_todo_layout: v }))).toBe("list");
    expect(layout.todoLayout(null)).toBe("list");
    const broken = { getItem: () => { throw new Error("denied"); } };
    expect(layout.todoLayout(broken)).toBe("list");
  });
});

describe("the list (default)", () => {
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

  it("the head: + Add and ⋯ (One thing at a time, New window, Pin as pane), no counts", () => {
    rows = [row("asking", "fix-login")];
    const html = render();
    expect(html).toContain('id="todo-add-door"');
    expect(html).toContain(">+ Add<");
    expect(html).toMatch(/<details class="todo-menu" id="todo-menu">/);
    expect(code("components/todo/TodoDialog.tsx")).toContain('document.addEventListener("pointerdown", away, true);');
    expect(html).toMatch(/id="todo-layout-focus"[^>]*aria-pressed="false"/);
    expect(html).toContain(">One thing at a time<");
    expect(html).toContain('id="todo-pin"');
    expect(html).not.toContain("todo-tally");
    // The count is said once: in the To-do tab and the group's heading.
    expect(html).toMatch(/Need you<span class="todo-count mf-count-need-you">1<\/span>/);
  });

  it("+ Add goes to the Add box, opening your list if folded", () => {
    const dlg = code("components/todo/TodoDialog.tsx");
    expect(dlg).toContain('setFold("yours", true);');
    expect(dlg).toContain('document.querySelector<HTMLInputElement>("#todo-card .mfx-todo-add input")');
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

describe("one thing at a time (the person's choice)", () => {
  it("shows the most urgent thing whole on top, the groups folded under it with their counts", () => {
    vi.stubGlobal("localStorage", memStorage({ mf_todo_layout: "focus" }));
    rows = [row("plan", "docs", { plan: 1 }), row("asking", "fix-login", { attn: { p: 0, title: "fix-login", reason: "Question", question: "Which branch?" } })];
    const html = render();
    expect(html).toContain('data-layout="focus"');
    const top = html.indexOf('id="todo-focus"');
    expect(top).toBeGreaterThan(-1);
    expect(top).toBeLessThan(html.indexOf('id="todo-group-blocking"'));
    expect(html.slice(top, html.indexOf('class="todo-folds"'))).toContain("Which branch?");
    // Folded: its line says the name and count; the rows are there, hidden.
    expect(html).toMatch(/aria-expanded="false" aria-controls="todo-group-blocking-body"/);
    expect(html).toMatch(/<span class="todo-fold-label">Need you<\/span><span class="todo-count mf-count-need-you">2<\/span>/);
    expect(html).toMatch(/id="todo-group-blocking-body" hidden=""/);
    expect(html).toContain('<span class="todo-fold-label">Your list</span>');
    expect(html).toMatch(/id="todo-layout-focus"[^>]*aria-pressed="true"/);
    expect(html).toContain(">✓ One thing at a time<");
  });

  it("with nothing waiting, your list is open", () => {
    vi.stubGlobal("localStorage", memStorage({ mf_todo_layout: "focus" }));
    const html = render();
    expect(html).toMatch(/aria-expanded="true" aria-controls="todo-group-yours-body"/);
    expect(html).not.toContain('id="todo-group-blocking"');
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
