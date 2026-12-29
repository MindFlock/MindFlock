/** The routes sweep (2026-12-14): the "When <route> starts" dialog the owner
 * screenshotted ("looks bad") as a clean form — the trigger kinds asked as
 * one question (By hand · On a schedule · When something happens) with only
 * the chosen kind's fields, a switch whose words say what ON means, the agent
 * as Default + the installed ones + More… (search), Model / Check first /
 * spread / quiet folded under More options — and the schedule's own
 * Check first / spread fixed (the New form's label rule centred them) and
 * folded in Schedule's cards too. Plus: every section label in the area in
 * sentence case, and Incoming work no longer repeating Schedule's "next". */

import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";
import type { FlightPlan, FlightTrigger } from "../lib/flights";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("react-dom", async (orig) => ({ ...(await orig<typeof import("react-dom")>()), createPortal: (node: unknown) => node }));

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  documentElement: { classList: { contains: () => false, add() {}, remove() {}, toggle() {} } },
};

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const F = await import("../lib/flights");
const { TakeoffDialog } = await import("../components/flights/TakeoffDialog");
const { RouteStarts } = await import("../components/routes/RouteStarts");
const { AgentPick, agentShortList, agentMatches, AGENT_SHORT_MAX } = await import("../components/flights/AgentPick");
const { ScheduleExtrasFields, ScheduleWhen, extrasSet, extrasSummary } = await import("../components/dialogs/TemplateEditor");

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["settings"], {});
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const plan = (trigger: FlightTrigger, session: Partial<FlightPlan["session"]> = {}): FlightPlan => ({
  id: "p_n",
  name: "Nightly chores",
  description: "",
  builtin: false,
  trigger,
  session: { repo_path: "", program: "", model: "", in_place: false, ...session },
  steps: [{ id: "s1", kind: "agent", title: "Agent", config: {}, on_fail: "halt" }],
  updated: 1,
});
const SCHED: FlightTrigger = { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: true };
const WHEN = { days: "daily" as const, at: "03:00", date: "", cron: "", seeded: "", precheck: "", precheckTimeout: 0, spread: false };


describe("the trigger kinds: one question, then which thing", () => {
  it("three groups; every kind belongs to exactly one", () => {
    expect(F.TRIGGER_GROUPS.map((g) => g.label)).toEqual(["By hand", "On a schedule", "When something happens"]);
    const all = Object.keys(F.TRIGGER_LABEL) as Array<keyof typeof F.TRIGGER_LABEL>;
    expect(all.filter((k) => F.triggerGroup(k) === "event")).toEqual([...F.EVENT_TRIGGERS]);
    expect(F.triggerGroup("manual")).toBe("manual");
    expect(F.triggerGroup("schedule")).toBe("schedule");
    for (const k of F.EVENT_TRIGGERS) expect(F.EVENT_LABEL[k as keyof typeof F.EVENT_LABEL]).toBeTruthy();
  });

  it("picking a group keeps the event already chosen, else a ticket", () => {
    expect(F.kindOfGroup("event", "hook")).toBe("hook");
    expect(F.kindOfGroup("event", "manual")).toBe("ticket");
    expect(F.kindOfGroup("event", "schedule")).toBe("ticket");
    expect(F.kindOfGroup("schedule", "hook")).toBe("schedule");
    expect(F.kindOfGroup("manual", "main_red")).toBe("manual");
  });

  it("only a schedule or a watcher has an on/off", () => {
    expect(["schedule", "main_push", "main_red", "hook"].every((k) => F.triggerPausable(k as never))).toBe(true);
    expect(["manual", "ticket", "pr", "issue"].some((k) => F.triggerPausable(k as never))).toBe(false);
  });
});

describe("the agent picker: Default + a few + More…", () => {
  const NAMES = Array.from({ length: 45 }, (_, i) => "agent" + i);
  const INSTALLED = Object.fromEntries(NAMES.map((n, i) => [n, i === 3 || i === 7 || i === 30]));

  it("the short row is the installed agents (at most four) and the chosen one", () => {
    expect(agentShortList(NAMES, INSTALLED, "")).toEqual(["agent3", "agent7", "agent30"]);
    expect(agentShortList(NAMES, INSTALLED, "agent40")).toEqual(["agent3", "agent7", "agent30", "agent40"]);
    expect(agentShortList(NAMES, INSTALLED, "agent7")).toEqual(["agent3", "agent7", "agent30"]);
    const many = Object.fromEntries(NAMES.map((n) => [n, true]));
    expect(agentShortList(NAMES, many, "")).toHaveLength(AGENT_SHORT_MAX);
    // Nothing known about what is installed: the first four.
    expect(agentShortList(NAMES, null, "")).toEqual(["agent0", "agent1", "agent2", "agent3"]);
  });

  it("search matches anywhere, any case", () => {
    expect(agentMatches(["claude", "codex", "opencode"], "CODE")).toEqual(["codex", "opencode"]);
    expect(agentMatches(["a", "b"], "  ")).toEqual(["a", "b"]);
  });

  it("renders Default · <default>, the short row and More… — never a wall of 45 chips", () => {
    const html = render(createElement(AgentPick, { value: "", onChange() {}, names: NAMES, fallback: "agent3", installed: INSTALLED }));
    expect(html).toContain(">Default · agent3</button>");
    expect((html.match(/class="fl-pick/g) || []).length).toBe(1 + 3 + 1);
    expect(html).toMatch(/aria-expanded="false"[^>]*>More…</);
    expect(html).not.toContain("fl-agent-search");
  });
});

describe("Starts (where When … starts retired): labelled rows, only the chosen kind's fields", () => {
  const starts = (p: FlightPlan) => render(createElement(RouteStarts, { plan: p, onChange() {}, initialOpen: true }));
  const labels = (html: string) => [...html.matchAll(/class="re-set-label"[^>]*>([^<]+)</g)].map((m) => m[1]);

  it("a schedule: Starts, When, On, Repository, Agent — then More options, folded", () => {
    const html = starts(plan(SCHED));
    expect(labels(html)).toEqual(["Starts", "When", "On", "Repository", "Agent"]);
    expect(html).toMatch(/aria-checked="true"[^>]*>On a schedule</);
    expect(html).not.toContain("rs-event\"");
    // The when row is the schedule editor without its own fold.
    expect(html).toContain('id="tpl-days"');
    expect(html).not.toContain('class="tpl-sched-extras"');
    // Model, Check first and the spread live in the one fold, closed when unset.
    expect(html).toMatch(/class="re-more-toggle rs-more-toggle" aria-expanded="false"/);
    expect(html).not.toContain('id="tpl-precheck"');
  });

  it("the on/off says what ON means; a paused one is OFF, with the line that says so", () => {
    const html = starts(plan(SCHED, { repo_path: "/r" }));
    expect(html).toMatch(/role="switch" aria-checked="false"[^>]*aria-label="Starts by itself"/);
    expect(html).toContain("Paused: nothing is deleted, it just won&#x27;t start until you switch this back on.");
    const on = starts(plan({ ...SCHED, paused: false }));
    expect(on).toMatch(/role="switch" aria-checked="true"/);
    expect(on).not.toContain("Paused:");
    // No "Paused" switch label anywhere: that read as ON when paused.
    expect(html).not.toContain(">Paused</span>");
    expect(html).toContain('<span class="re-set-value">Starts by itself</span>');
  });

  it("the repository is the form's own input with Browse…, and says when it is needed", () => {
    const html = starts(plan(SCHED));
    expect(html).toContain('class="path-field fl-path rs-path"');
    expect(html).toContain("Needed: without a folder it can&#x27;t start by itself.");
    // By hand: nothing to switch off; its session's repository waits under More options.
    const byHand = starts(plan({ kind: "manual", schedule: null, paused: false }));
    expect(byHand).not.toContain("Needed:");
    expect(byHand).not.toContain("Starts by itself");
    expect(labels(byHand)).toEqual(["Starts"]);
  });

  it("something set under More options opens it: Model, Check first and the spread", () => {
    const html = starts(plan(SCHED, { model: "opus" }));
    expect(html).toMatch(/class="re-more-toggle rs-more-toggle" aria-expanded="true"/);
    expect(labels(html)).toEqual(["Starts", "When", "On", "Repository", "Agent", "Model", "Before it runs"]);
    for (const s of ['aria-label="Model"', 'id="tpl-precheck"', "Spread the start"]) expect(html).toContain(s);
    const byHand = starts(plan({ kind: "manual", schedule: null, paused: false }, { repo_path: "/r" }));
    expect(byHand).toContain("More options<span class=\"re-more-hint\">: repository set</span>");
  });

  it("the dialog is a door: it opens the route's Starts row and draws nothing", () => {
    expect(render(createElement(TakeoffDialog, { plan: plan(SCHED), onClose() {} }))).toBe("");
    const src = code("components/flights/TakeoffDialog.tsx");
    expect(src).toContain("focusStartsOf(plan.id);");
    expect(src).toContain('openRoutes("saved", { id: plan.id });');
    expect(src).not.toContain("<Modal");
  });
});

describe("a schedule's Check first and spread", () => {
  it("folded under More options; open when set, and its closed summary names what is on", () => {
    expect(extrasSet(WHEN)).toBe(false);
    expect(extrasSet({ ...WHEN, spread: true })).toBe(true);
    expect(extrasSet({ ...WHEN, days: "once", spread: true })).toBe(false);
    expect(extrasSummary({ ...WHEN, precheck: "./x.sh", spread: true })).toBe("check first, spread");
    const closed = renderToStaticMarkup(createElement(ScheduleExtrasFields, { form: WHEN, onForm() {} }));
    expect(closed).toMatch(/^<details class="tpl-sched-extras"><summary class="tpl-more">More options<\/summary>/);
    const open = renderToStaticMarkup(createElement(ScheduleExtrasFields, { form: { ...WHEN, precheck: "./has-work.sh" }, onForm() {} }));
    expect(open).toMatch(/^<details class="tpl-sched-extras" open="">/);
  });

  it("the caption sits over a full-width box; the spread is a label.check row", () => {
    const html = renderToStaticMarkup(createElement(ScheduleExtrasFields, { form: WHEN, onForm() {} }));
    expect(html).toContain('<label class="tpl-precheck" for="tpl-precheck">Check first</label>');
    expect(html).toContain('placeholder="A command, e.g. ./has-work.sh (optional)"');
    expect(html).toMatch(/<label class="check tpl-spread"><input type="checkbox"\/>Spread the start/);
    const sheet = css("components/dialogs/ScheduleDialog.css");
    expect(sheet).toMatch(/\.tpl-precheck-field #tpl-precheck\s*\{[^}]*width:\s*100%/);
    // The old flex rules (align-items: center, the 25px hang) are gone from New's sheet.
    expect(css("components/dialogs/NewSessionDialog.css")).not.toContain(".tpl-sched-extras");
  });

  it("Schedule's cards keep the fold; the trigger dialog leaves it out of its when row", () => {
    const card = renderToStaticMarkup(createElement(ScheduleWhen, { form: WHEN, onForm() {} }));
    expect(card).toContain('class="tpl-sched-extras"');
    const bare = renderToStaticMarkup(createElement(ScheduleWhen, { form: WHEN, onForm() {}, extras: false }));
    expect(bare).not.toContain("tpl-sched-extras");
  });
});

describe("sentence case, and one home for the schedule", () => {
  it("no section label in Schedule, Incoming work, the shelf, the catalog or the stop editor is uppercase", () => {
    for (const f of [
      "components/dialogs/ScheduleDialog.css",
      "components/intake/IntakeDialog.css",
      "components/flights/StopCatalog.css",
      "components/flights/StopParts.css",
      "components/flights/StopShelf.css",
      "components/flights/TakeoffDialog.css",
    ])
      expect(css(f), f).not.toMatch(/text-transform:\s*uppercase/);
    expect(css("components/flights/StopDialog.css")).toMatch(/#stop-dialog \.fl-group-head\s*\{[^}]*text-transform:\s*none/);
  });

  it("Incoming work no longer repeats Schedule's next run (Auto-start keeps the one pointer)", () => {
    for (const f of ["components/intake/IntakeDialog.tsx", "components/intake/QueueTab.tsx"]) {
      expect(code(f), f).not.toContain("Next to start on its own");
      expect(code(f), f).not.toContain("nextScheduledText");
    }
    expect(code("components/intake/QueueTab.tsx")).toContain("<ScheduledTemplates />");
  });
});

describe("the stop dialog says each thing once", () => {
  it("a Command's field note is not the kind's own description again", async () => {
    const E = await import("../lib/stopEditing");
    expect(E.fieldHint("command", "command")).not.toContain("non-zero exit fails the stop");
    expect(E.fieldHint("command", "command")).toContain("make test");
  });
});

describe("what 'When something happens' holds, before it is picked", () => {
  it("a muted line lists the events under By hand (not under a schedule); once picked, the Picker takes its place", () => {
    const byHand = render(createElement(RouteStarts, { plan: plan({ kind: "manual", schedule: null, paused: false }), onChange() {}, initialOpen: true }));
    expect(byHand).toContain('<p class="rs-hint rs-event-hint">' + F.EVENT_GROUP_HINT + "</p>");
    // Judge 8 (words read twice): under On a schedule it read as the schedule's own.
    const sched = render(createElement(RouteStarts, { plan: plan(SCHED), onChange() {}, initialOpen: true }));
    expect(sched).not.toContain("rs-event-hint");
    const issue = render(createElement(RouteStarts, { plan: plan({ kind: "issue", schedule: null, paused: false }), onChange() {}, initialOpen: true }));
    expect(issue).not.toContain("rs-event-hint");
    expect(issue).toContain('class="ui-picker rs-event"');
  });
});
