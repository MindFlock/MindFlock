/** Every button in Decisions is the design system's (styles/system.css,
 * components/ui/Button): `btn` + a variant, on all five tabs and in both
 * modes — rows, details, footers, empty states, the head. A raw `<button>`
 * draws the browser's grey box (Left over's Open and Select all safe did,
 * 0.19.0), so this renders each tab with items and empty and fails on any
 * button that wears neither the system's classes nor one of the few controls
 * below that have a look of their own on purpose. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import type { Leftover } from "../components/tidy/tidyModel";
import type { CouldntDoItem } from "../lib/couldntDo";
import { css } from "./sourceText";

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
const { DecisionsView } = await import("../components/decisions/DecisionsView");
const { ListView } = await import("../components/todo/TodoDialog");
const { LEFTOVERS_KEY } = await import("../components/tidy/useLeftovers");
const { COULDNT_DO_KEY } = await import("../lib/couldntDo");
const { REVIEW_KEY } = await import("../components/todo/review/data");
const { CheckCardDetail } = await import("../components/todo/review/CheckCardDetail");
// Left over's page comes with the pages that load on first open
// (lazyPages.ts): have that chunk in, as a warmed app does, so one render draws it.
await (await import("../lib/pagesChunk")).loadPages();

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

/** A button may wear its own look only when it is one of these, each a
 * control that is not a button in the design system's sense: */
const OWN_LOOK = new Set([
  "dlg-tab", // the tab strip (Modal.tsx DialogTabs)
  "infotip-btn", // the ? beside the title (InfoTip)
  "dc-mode-btn", // the head's One at a time | List segmented control
  "dc-mode-hint-x", // the one-time hint's ×
  "dc-session", // the card's session name, a link to it
  "dc-row", // a choice card's answer: a whole row with its key
  "dc-fold", // a card's fold title: opens that fold
  "dc-q-btn", // a row of the queue: shows that card
  "linklike", // a link in a sentence ("Show all", "Turn it on in Settings")
  "cd-row", // a Couldn't do row: the whole row picks it
  "rv-row", // a Ready to check row: the whole row picks it
  "rv-x", // the check card's × close
]);
const SYSTEM = /(^|\s)btn(\s|$)/;
const VARIANT = /(^|\s)btn-(primary|secondary|ghost|danger)(\s|$)/;

/** Every `<button>` and menu `<summary>` (one with attributes: a bare
 * `<summary>` is a disclosure's "▸ Details", not a button) whose classes are
 * not the system's (`btn btn-<variant>`) or an own-look control above. */
function strays(html: string): string[] {
  const out: string[] = [];
  for (const m of html.matchAll(/<(button\b|summary\s)([^>]*)>/g)) {
    const cls = /\bclass="([^"]*)"/.exec(m[2])?.[1] ?? "";
    const own = cls.split(/\s+/).some((c) => OWN_LOOK.has(c));
    if (own) continue;
    if (SYSTEM.test(cls) && VARIANT.test(cls)) continue;
    out.push(m[0].slice(0, 160));
  }
  return out;
}

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({
    title,
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "idle",
    activity_since: NOW,
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    ...extra,
  }) as Instance;
const permission: Dialog = {
  id: "d1",
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command: "npm test",
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "No (esc)", kind: "no" },
  ],
};
const halted = {
  id: "f1",
  plan_name: "R",
  cursor: 0,
  total: 2,
  state: "halted",
  step: { id: "s1", kind: "command", title: "Test", state: "failed", actor: "agent" },
} as unknown as Instance["flight"];
const leftover = (title: string, action: Leftover["action"], kind: Leftover["kind"]): Leftover => ({
  title,
  parent: "lead",
  parent_gone: false,
  kind,
  action,
  safe: action === "close",
  intake: false,
  reason: "Finished, nothing to lose",
  branch: "b/" + title,
  repo: "/r",
  folder: "/r",
  since: NOW - 3600,
  age_s: 3600,
  asleep: false,
  report: null,
  held_by: "",
  commits: 0,
  jobs: [],
});
const couldnt: CouldntDoItem = {
  id: "c1",
  created: NOW - 60,
  updated: NOW - 60,
  task: "Add the stats endpoint",
  what_went_wrong: "500 on the fixture",
  reason: "",
  session: "worker",
  repo: "/r/web",
  program: "claude",
  model: "",
  models_offered: [],
  tries: [],
  state: "open",
  source: "report",
};
const check: ReviewCard = {
  id: "k1",
  session: "docs",
  title: "Rewrite the guide",
  branch: "b/docs",
  base: "main",
  ahead: 2,
  diff: { files: 2, added: 9, removed: 1 },
  pr: null,
  finished_at: NOW - 30,
  claims: [{ text: "Wrote it", evidence: { result: "none" } }],
  steps: [{ text: "Open the page", expect: "It reads well", result: null }],
  verdict: { state: "open" },
  check: null,
};

type Tab = "todo" | "couldnt" | "leftovers" | "history" | undefined;

function render(tab: Tab, full: boolean) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  if (full) {
    const asking = inst("api", { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
    const w: OutboxWaiting = { key: "a", title: "web", kind: "approve", step: "push", actions: ["ship"] };
    c.setQueryData(["instances"], [asking, inst("web"), inst("r", { flight: halted }), inst("docs")]);
    c.setQueryData(["dialog", "api"], permission);
    c.setQueryData(["outbox"], { groups: { waiting: [w] } });
    c.setQueryData(REVIEW_KEY, [check]);
    c.setQueryData(LEFTOVERS_KEY, {
      items: [leftover("done-one", "close", "finished"), leftover("kept", "close_keep_branch", "unmerged"), leftover("dirty", "open", "dirty")],
      count: 3,
      safe: 1,
    });
    c.setQueryData(COULDNT_DO_KEY, { items: [couldnt], counts: { unclear: 0, no_check: 0, model_limit: 0, unsorted: 1 }, open: 1 });
  } else {
    c.setQueryData(["instances"], []);
    c.setQueryData(LEFTOVERS_KEY, { items: [], count: 0, safe: 0 });
    c.setQueryData(COULDNT_DO_KEY, { items: [], counts: { unclear: 0, no_check: 0, model_limit: 0, unsorted: 0 }, open: 0 });
    c.setQueryData(REVIEW_KEY, []);
  }
  // A server render reads the store's first state (zustand), so a tab is
  // drawn by the component Decisions mounts for it, under the same head.
  const body = tab ? createElement(ListView, { view: tab, leave: () => {} }) : createElement(DecisionsView);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, body));
}

beforeEach(() => storage.clear());

describe("every button in Decisions is the design system's", () => {
  const tabs: Array<[string, Tab]> = [
    ["Needs you", undefined],
    ["Your list", "todo"],
    ["Couldn't do", "couldnt"],
    ["Left over", "leftovers"],
    ["History", "history"],
  ];
  for (const mode of ["cards", "list"] as const) {
    for (const [name, tab] of tabs) {
      for (const full of [true, false]) {
        it(`${name} · ${mode} · ${full ? "with items" : "empty"}`, () => {
          if (mode === "list") storage.set("mf_decisions_mode_pick", "list");
          const html = render(tab, full);
          expect(html.length).toBeGreaterThan(100);
          expect(strays(html)).toEqual([]);
        });
      }
    }
  }

  it("the renders reach the rows and details the rule is about", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const left = render("leftovers", true);
    expect(left).toMatch(/class="btn btn-secondary btn-sm tidy-open"/);
    expect(left).toMatch(/class="btn btn-secondary btn-sm" id="tidy-close"/);
    const cd = render("couldnt", true);
    expect(cd).toContain(">Mark done<");
    expect(cd).toMatch(/class="btn btn-danger"[^>]*>Remove from the list</);
    const list = render(undefined, true);
    // List (T-034): the queue the width, the same card on its right.
    expect(list).toContain('class="dc-split is-list" data-mode="list"');
    expect(list).toContain('class="dc-queue-col is-full"');
    expect(list).toContain('class="dc-stage"');
    expect(list).not.toContain("todo-blocking-detail");
    storage.clear();
    const deck = render(undefined, true);
    expect(deck).toContain('class="dc-stage"');
    expect(deck).toMatch(/class="btn btn-primary dc-btn dc-yes dc-approve"/);
  });

  it("List · a Ready to check card is the same card as One at a time (CheckCardDetail retired, T-034)", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
    c.setQueryData(["instances"], [inst("docs")]);
    c.setQueryData(REVIEW_KEY, [check]);
    const html = renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(DecisionsView)));
    expect(html).not.toContain('class="rv-detail"');
    expect(html).toContain('data-kind="ready_to_check"');
    expect(html).toMatch(/class="btn btn-primary dc-btn dc-yes dc-approve"[^>]*>[\s\S]*?<span class="dc-btn-label">Looks great: /);
    expect(strays(html)).toEqual([]);
  });

  it("the checker itself catches a raw button, a bare btn and an unknown own class", () => {
    expect(strays('<button type="button">Open</button>')).toHaveLength(1);
    expect(strays('<button class="btn">Open</button>')).toHaveLength(1);
    expect(strays('<button class="tidy-open">Open</button>')).toHaveLength(1);
    expect(strays('<summary title="More">⋯</summary>')).toHaveLength(1);
    expect(strays('<summary class="btn btn-ghost">⋯</summary><summary>Details</summary><button class="dc-q-btn">api</button>')).toEqual([]);
  });
});

describe("Left over: one calm place, one button per row", () => {
  it("no box to tick anywhere; each row its kind chip and one button that says what it does", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const html = render("leftovers", true);
    const row = (t: string) => html.slice(html.indexOf(`data-leftover="${t}"`), html.indexOf("</li>", html.indexOf(`data-leftover="${t}"`)));
    expect(html).not.toContain('type="checkbox"');
    const dirty = row("dirty");
    expect(dirty).toContain('class="tidy-tick tidy-tick-none"');
    const top = dirty.slice(dirty.indexOf('class="tidy-top"'), dirty.indexOf('class="tidy-reason"'));
    expect(top).toMatch(/class="mf-chip mf-chip-sm mf-tone-quiet tidy-chip tidy-chip-dirty"/);
    // Never closed from here: its one button is Open.
    expect(dirty).toMatch(/class="btn btn-secondary btn-sm tidy-open"[^>]*>Open</);
    expect(dirty).not.toContain("tidy-close-one");
    expect(row("done-one")).toMatch(/class="btn btn-secondary btn-sm tidy-close-one"[^>]*>Close</);
    expect(row("kept")).toContain(">Close, keep branch<");
  });

  it("one button closes every session with nothing to lose, and says what stays", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const html = render("leftovers", true);
    expect(html).toMatch(/<button type="button" class="btn btn-secondary btn-sm" id="tidy-close" title="Closes each finished session with nothing to lose: folder and branch stay; reopen any from Recently closed">Close all with nothing to lose</);
    // The system's disabled look (system.css, one for every tier): a solid
    // edge, never Settings' old dashed one leaking through.
    expect(css("styles/system.css")).toMatch(/\.btn:disabled,\s*\.btn-primary:disabled \{[^}]*border-style: solid;/);
  });
});

describe("the head: one aligned row that never clips", () => {
  it("the stack's head sits over the card, the queue runs the view's height on the left; ? and ⋯ are one group on the right", () => {
    const sheet = css("components/decisions/Decisions.css");
    // A page of the view (Your list, Your answers) keeps the sticky head
    // that pads itself; the stack's head is in the card's column.
    expect(sheet).toMatch(/#decisions-view \{[^}]*padding: 0 var\(--sp-5, 12px\) var\(--sp-5, 12px\);/);
    expect(sheet).toMatch(/\.dc-head \{\s*flex: 0 0 auto;\s*position: sticky;\s*top: 0;\s*z-index: 2;\s*background: var\(--bg\);\s*padding: var\(--sp-5, 12px\) 0 var\(--sp-4, 8px\);/);
    expect(sheet).toMatch(/\.dc-head-acts \{[^}]*margin-left: auto;/);
    expect(sheet).toMatch(/\.dc-split \{[^}]*grid-template-columns: 264px minmax\(0, 1fr\);/);
    expect(sheet).toMatch(/\.dc-main-col > \.dc-head,\n\.dc-main-col > \.dc-stage \{\s*max-width: 720px;/);
    expect(sheet).toMatch(/\.dc-queue-col \{[^}]*background: var\(--panel\);\s*border-right: 1px solid var\(--hair\);/);
    // No head toggle is left to style (it is the lower bar's, T-019).
    expect(sheet).not.toContain(".dc-mode-btn");
  });

  it("the head says Needs you and its one count, in both modes; no mode toggle in it; the keys are a fold and in the help", () => {
    for (const mode of ["cards", "list"]) {
      storage.set("mf_decisions_mode_pick", mode);
      const html = render(undefined, true);
      expect(html).toMatch(/<h1 class="dc-title" id="dc-title">Needs you<span class="dc-pill"/);
      expect(html).toMatch(/id="dc-head-acts"><button type="button" id="dc-help"/);
      expect(html).not.toContain('id="dc-mode"');
      expect(html).not.toContain('id="dc-tabs"');
      expect(html).toContain('id="dc-keys-tog"');
      expect(html).toContain("Keys: Y yes · ⇧Y yes when it sends work out of this computer · N no, with your why");
    }
  });
});

describe("Ready to check, picked: the pane's look, not a dialog's card", () => {
  it("no frame of its own, sentence-case labels, its status the system's chip", () => {
    const sheet = css("components/todo/review/review.css");
    const detail = sheet.slice(sheet.indexOf(".rv-detail {"), sheet.indexOf("}", sheet.indexOf(".rv-detail {")));
    expect(detail).not.toContain("border:");
    expect(detail).not.toContain("background:");
    const h4 = sheet.slice(sheet.indexOf(".rv-sec h4 {"), sheet.indexOf("}", sheet.indexOf(".rv-sec h4 {")));
    expect(h4).not.toContain("uppercase");
    // Needs you no longer draws this detail (its List shows the same card as
    // One at a time, T-034); while the component is still in the tree, its
    // status is still the system's chip.
    const board = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: (() => { const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } }); c.setQueryData(["instances"], [inst("docs")]); c.setQueryData(REVIEW_KEY, [check]); return c; })() },
        createElement(CheckCardDetail, { id: check.id })
      )
    );
    expect(board).toMatch(/class="mf-chip mf-chip-sm mf-tone-attention rv-status rv-status-no_proof">claims, no proof</);
  });
});

describe("Couldn't do: chips and actions", () => {
  it("the row's reason is the system's chip; the picker small buttons; Remove stands apart in red", () => {
    const html = render("couldnt", true);
    expect(html).toMatch(/class="mf-chip mf-chip-sm mf-tone-quiet cd-chip cd-chip-unsorted">Not sorted</);
    expect(html).toMatch(/role="radio" aria-checked="false" class="btn btn-secondary btn-sm cd-pick cd-pick-unclear"/);
    expect(html).toMatch(/class="btn btn-primary"[^>]*>Try again…</);
    const sheet = css("components/todo/CouldntDoView.css");
    expect(sheet).toMatch(/\.cd-detail \.todo-detail-acts > \.btn-danger \{\s*margin-left: auto;/);
    // "1 not sorted" is a line under the head, not a second heading.
    expect(sheet.slice(sheet.indexOf(".cd-summary {"), sheet.indexOf("}", sheet.indexOf(".cd-summary {")))).not.toContain("font-weight: 600");
  });
});

describe("empty tabs: one plain line, one column", () => {
  it("List, Couldn't do and Left over each say what would appear there, once", () => {
    storage.set("mf_decisions_mode_pick", "list");
    const list = render(undefined, false);
    // List is the stack laid wide (T-034): nothing waiting says so once.
    expect(list).toContain("<h2>Nothing waits on you. No agent is working right now.</h2>");
    expect(list.match(/Nothing waits on you/g)).toHaveLength(1);
    expect(list).not.toContain("todo-detail-pane");
    const cd = render("couldnt", false);
    expect(cd).toContain('class="todo-body cd-body is-empty"');
    expect(cd).toContain("Nothing here. Tasks an agent couldn’t finish land here");
    expect(cd).not.toContain("Pick something on the left");
    expect(cd).not.toContain('class="todo-count"');
    const left = render("leftovers", false);
    expect(left).toContain('id="tidy-empty"');
    expect(left).not.toContain("tidy-foot");
    // History: the list says it is empty; the pane points at nothing.
    expect(render("history", false)).not.toContain("Pick something on the left");
  });
});
