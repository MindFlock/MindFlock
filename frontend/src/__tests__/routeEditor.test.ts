/**
 * Routes › Saved: the list editor (T-043, SPEC §7.2). A saved route is a list
 * of stop rows (drag, + between, ⋯), a row opens in place with If it fails ·
 * Fix attempts · Pause before it and More settings; the route is drawn once,
 * as its rows; the four lane routes are fixed.
 * The markup is SSR (vitest runs in node).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { FlightPlan, FlightStep, StepKindDef } from "../lib/flights";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const RE = await import("../components/routes/RouteEditor");
const RL = await import("../components/routes/RouteList");

const fld = (name: string, type: string, extra: Record<string, unknown> = {}) => ({ name, type, label: name.replace(/_/g, " "), ...extra });
const KINDS = [
  { kind: "agent", label: "Agent", actor: "robot", summary: "The agent works", fields: [fld("prompt", "textarea"), fld("fresh", "bool"), fld("program", "text"), fld("model", "text")], default_title: "Agent works" },
  { kind: "test", label: "Test", actor: "robot", summary: "Runs the tests", fields: [fld("command", "textarea"), fld("expect", "select", { options: ["pass", "fail"], default: "pass" }), fld("rerun_failures", "bool", { default: true }), fld("timeout_minutes", "int", { default: 30 })], default_title: "Run the tests", default_on_fail: "agent" },
  { kind: "review", label: "Review", actor: "robot", summary: "Another agent reviews", fields: [fld("mode", "select", { options: ["bugs"], default: "bugs" }), fld("rounds", "int", { default: 3 })], default_title: "Second opinion" },
  { kind: "ship", label: "Ship", actor: "robot", summary: "Ships", fields: [fld("lane", "select", { options: ["commit", "push", "pr", "merge"], default: "push" })], default_title: "Push" },
  { kind: "checks", label: "CI checks", actor: "robot", summary: "Waits for CI", fields: [fld("timeout_minutes", "int", { default: 60 })], default_title: "CI checks" },
  { kind: "you", label: "Wait for me", actor: "you", summary: "Waits for you", fields: [fld("text", "textarea")], default_title: "Wait for me", can_fail: false },
] as unknown as StepKindDef[];

const step = (id: string, kind: string, title: string, extra: Partial<FlightStep> = {}): FlightStep => ({ id, kind, title, config: {}, on_fail: "halt", ...extra });
const plan = (id: string, name: string, steps: FlightStep[], extra: Partial<FlightPlan> = {}): FlightPlan => ({
  id,
  name,
  description: "",
  builtin: false,
  trigger: { kind: "manual", schedule: null, paused: false },
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps,
  updated: 1,
  ...extra,
});
const SHIP = plan(
  "p_ship",
  "Ship it",
  [step("a", "agent", "Agent works"), step("b", "test", "Run the tests"), step("c", "review", "Second opinion"), step("d", "ship", "Open a PR", { config: { lane: "pr" } }), step("e", "checks", "Wait for green CI")],
  { starred: true, order: 1, needs_you: "asks you once, at green CI" }
);
const SHORT = plan("p_short", "Quick push", [step("a", "agent", "Agent works"), step("b", "ship", "Push")], { starred: true, order: 2 });
const LANE = plan("builtin:lane-pr", "Open a PR", [step("a", "ship", "Open a PR", { config: { lane: "pr" } })], { builtin: true, lane: "pr" });
const NIGHTLY = plan("p_night", "Nightly chores", [step("a", "agent", "Agent works")], { trigger: { kind: "schedule", schedule: { at: "03:00", days: "daily" }, paused: false } });
const PLANS = [LANE, NIGHTLY, SHORT, SHIP];
const editor = (p: FlightPlan, initialOpen?: string) =>
  renderToStaticMarkup(createElement(RE.RouteEditor, { plan: p, plans: PLANS, kinds: KINDS, onDuplicate: () => {}, initialOpen }));

describe("what Save sends", () => {
  it("leaves the picker's place and the list's extras out, so the server keeps them", () => {
    const body = RE.routeBody({ ...SHIP, runs: [1] } as FlightPlan) as unknown as Record<string, unknown>;
    for (const k of ["starred", "order", "needs_you", "lane", "runs"]) expect(body, k).not.toHaveProperty(k);
    expect(body.id).toBe("p_ship");
    expect((body.steps as FlightStep[]).map((s) => s.title)).toEqual(SHIP.steps.map((s) => s.title));
  });
});

describe("If it fails, Fix attempts, Pause before it", () => {
  it("three choices; Stop and ask me keeps a stop that waits on you as it is", () => {
    expect(RE.FAIL_CHOICES.map((c) => c.label)).toEqual(["Stop and ask me", "Let the agent fix it", "Skip"]);
    expect(RE.failChoiceOf("halt")).toBe("ask");
    expect(RE.failChoiceOf("you")).toBe("ask");
    expect(RE.failChoiceOf("agent")).toBe("agent");
    expect(RE.onFailOf("agent", "halt")).toBe("agent");
    expect(RE.onFailOf("ask", "you")).toBe("you");
    expect(RE.onFailOf("ask", "agent")).toBe("halt");
  });

  it("fix attempts are the server's limit: 2, a Review its own rounds", () => {
    expect(RE.fixAttemptsWords(step("b", "test", "Run the tests"))).toBe("2 at most, then it asks you");
    expect(RE.fixAttempts(step("c", "review", "Second opinion", { config: { rounds: 4 } }))).toBe(4);
  });

  it("the open row shows the first fields; give up after and run again wait under More settings", () => {
    const t = RE.splitFields(step("b", "test", "Run the tests"), KINDS[1]);
    expect(t.main.map((f) => f.name)).toEqual(["command", "expect"]);
    expect(t.more.map((f) => f.name)).toEqual(["rerun_failures", "timeout_minutes"]);
    // An agent's CLI and model show only for a new session (fieldState).
    const a = RE.splitFields(step("a", "agent", "Agent works"), KINDS[0]);
    expect([...a.main, ...a.more].map((f) => f.name)).toEqual(["prompt", "fresh"]);
  });

  it("an open row draws them, read in the 1.0 words", () => {
    const html = editor(SHIP, "b");
    expect(html).toContain('class="re-row re-row-open"');
    expect(html).toContain("If it fails");
    expect(html).toContain("Stop and ask me");
    expect(html).toContain("Let the agent fix it");
    expect(html).toContain("Pause before it");
    expect(html).toContain("More settings");
    // Halt is picked: no fix attempts until the agent fixes it.
    expect(html).not.toContain("2 at most, then it asks you");
    const fixing = { ...SHIP, steps: SHIP.steps.map((s) => (s.id === "b" ? { ...s, on_fail: "agent" as const } : s)) };
    expect(editor(fixing, "b")).toContain("2 at most, then it asks you");
  });
});

describe("the rows", () => {
  it("one draggable row per stop, + between them, ⋯ on each, Add a stop at the foot", () => {
    const html = editor(SHIP);
    expect(html.match(/class="re-row"/g)).toHaveLength(5);
    expect(html.match(/draggable="true"/g)).toHaveLength(5);
    expect(html.match(/aria-label="Add a stop here"/g)).toHaveLength(4);
    expect(html.match(/aria-label="More for /g)).toHaveLength(5);
    expect(html).toContain("Add a stop");
    // Rename in place, the picker switch and its preview line.
    expect(html).toMatch(/aria-label="Route name" rows="1"[^>]*>Ship it<\/textarea>/);
    expect(html).toContain("Show in New");
    expect(html).not.toContain("In the picker");
    // The picker's preview words: the stop count (the sentence says when it asks).
    expect(html).toContain('<span class="re-does-count"> 5 stops.</span>');
  });

  it("stops go in under fresh ids, and a copy of a route is a new one, by hand", () => {
    const steps = RE.insertSteps(SHIP.steps, 1, [step("a", "you", "Look it over", { halt: true })]);
    expect(steps.map((s) => s.title).slice(0, 3)).toEqual(["Agent works", "Look it over", "Run the tests"]);
    expect(new Set(steps.map((s) => s.id)).size).toBe(6);
    expect(steps[1].halt).toBe(true);
    const copy = RE.duplicateOf(SHIP, PLANS);
    expect(copy.id).toBe("");
    expect(copy.name).toBe("Ship it (copy)");
    expect(copy.builtin).toBe(false);
    expect(copy.steps).toHaveLength(5);
    expect(RE.duplicateOf(SHIP, [...PLANS, { name: "Ship it (copy)" } as FlightPlan]).name).toBe("Ship it (copy 2)");
  });

  it("the picker switch adds at the end, takes out, and stops at nine", () => {
    expect(RE.starIds(PLANS, "p_night", true)).toEqual({ ids: ["p_ship", "p_short", "p_night"], why: "" });
    expect(RE.starIds(PLANS, "p_ship", false)).toEqual({ ids: ["p_short"], why: "" });
    const nine = Array.from({ length: 9 }, (_, i) => plan("p" + i, "R" + i, [], { starred: true, order: i + 1 }));
    expect(RE.starIds([...nine, NIGHTLY], "p_night", true).why).toContain("At most 9 routes");
  });
});

describe("the four lane routes are fixed", () => {
  it("drawn read-only, with Duplicate", () => {
    expect(RL.isFixedRoute(LANE)).toBe(true);
    expect(RL.isFixedRoute({ id: "builtin:lane-merge" })).toBe(true);
    expect(RL.isFixedRoute(SHIP)).toBe(false);
    const html = editor(LANE, "a");
    expect(html).toContain("Built in and fixed");
    expect(html).toContain("Duplicate</button>");
    expect(html).not.toContain('draggable="true"');
    expect(html).not.toContain("Add a stop");
    expect(html).not.toContain("re-row-open");
    expect(html).toMatch(/<h1 class="re-title">Open a PR<\/h1>/);
  });
});

describe("the route drawn once (the owner, 29 Dec: \"the routes page looks busy\")", () => {
  it("the editor draws the stops as rows only: no line of circles, no glyph chain", () => {
    const html = editor(SHIP);
    expect(html).not.toContain("pl-full");
    expect(html).not.toContain("re-preview");
    expect(html.match(/class="re-row"/g)?.length).toBe(5);
  });

  it("a picked route closes back to the list alone", () => {
    expect(editor(SHIP)).not.toContain("Close this route");
    const html = renderToStaticMarkup(createElement(RE.RouteEditor, { plan: SHIP, plans: PLANS, kinds: KINDS, onDuplicate: () => {}, onClose: () => {} }));
    expect(html).toContain('aria-label="Close this route"');
  });

  it("one sentence of what it does, then the picker's words", () => {
    const html = editor(SHIP);
    expect(html).toContain('<p class="re-does">Works, runs the tests, gets a second opinion, opens a PR and waits for green CI. Asks you once, at green CI.<span class="re-does-count"> 5 stops.</span></p>');
    // A route's own description does not say when it asks: the tail does.
    expect(editor({ ...SHIP, description: "Ship it carefully." })).toContain('Ship it carefully.<span class="re-does-count"> 5 stops · asks you once, at green CI.</span>');
  });

  it("a stop's line wraps, never cut; its grip and ⋯ show on hover or focus", () => {
    const sheet = code("components/routes/routeEditor.css");
    const help = sheet.slice(sheet.indexOf(".re-row-help {"), sheet.indexOf("}", sheet.indexOf(".re-row-help {")));
    expect(help).not.toContain("ellipsis");
    expect(help).not.toContain("nowrap");
    expect(sheet).toMatch(/\.re-grip,\n\.re-row \.re-row-more \{\n  opacity: 0;/);
    expect(sheet).toContain(".re-row:focus-within .re-row-more,");
    expect(sheet).toMatch(/@media \(hover: none\)/);
  });
});

describe("the list", () => {
  it("your routes first (starred ones first, with a star), Ready-made folded; one plain line each", () => {
    const html = renderToStaticMarkup(
      createElement(RL.RouteListView, {
        plans: PLANS,
        picked: "p_ship",
        onPick: () => {},
        running: new Map([["Ship it", 1]]),
        onBlank: () => {},
        onDescribe: () => {},
        onDuplicate: () => {},
      })
    );
    expect(html).toContain('placeholder="Find a route"');
    expect(html).toContain("New route");
    const at = (s: string) => html.indexOf(s);
    expect(at('data-route="p_ship"')).toBeLessThan(at('data-route="p_short"'));
    expect(at('data-route="p_short"')).toBeLessThan(at('data-route="p_night"'));
    expect(at('data-route="p_night"')).toBeLessThan(at("Ready-made (1)"));
    expect(html).not.toContain('data-route="builtin:lane-pr"');
    expect(html).not.toContain("</h2>");
    // No glyph chain, no "By hand", only what is not by hand.
    expect(html).not.toContain("re-glyph");
    expect(html).not.toContain("By hand");
    expect(html).toContain('<span class="re-item-starts">Every day at 03:00 · </span>');
    expect(html).toContain("Runs the tests, gets a second opinion, opens a PR and 1 more; asks you once, at green CI");
    // The small mark only where a session is on it.
    expect(html).toMatch(/data-route="p_ship"[\s\S]*?aria-label="1 running"/);
    expect(html.match(/re-item-mark/g)?.length).toBe(1);
    expect(html).toContain('aria-current="true"');
  });

  it("the row's mark: waits for you before working", () => {
    expect(RL.rowMark(0, 0)).toBeNull();
    expect(RL.rowMark(2, 0)).toEqual({ icon: "st-working", label: "2 running" });
    expect(RL.rowMark(2, 1)).toEqual({ icon: "st-waiting", label: "1 waits for you" });
  });

  it("the search reads names and stop titles", () => {
    expect(RL.routeListGroups(PLANS, "second opinion")).toEqual({ yours: [SHIP], ready: [] });
    expect(RL.routeListGroups(PLANS, "nightly").yours).toEqual([NIGHTLY]);
    expect(RL.routeListGroups(PLANS, "open a pr").ready).toEqual([LANE]);
  });

  it("what starts a route, in words", () => {
    expect(RL.routeStarts(SHIP)).toBe("By hand");
    expect(RL.routeStarts(NIGHTLY)).toBe("Every day at 03:00");
    expect(RL.routeStarts({ trigger: { kind: "ticket", schedule: null, paused: true } })).toBe("Each new ticket (paused)");
  });

  it("New route: Blank · Describe it in a sentence · Duplicate… (every route)", () => {
    const e = RL.newRouteEntries(PLANS, { onBlank: () => {}, onDescribe: () => {}, onDuplicate: () => {} });
    expect(e.map((x) => ("label" in x ? x.label : ""))).toEqual(["Blank", "Describe it in a sentence", "Duplicate…"]);
    const dup = e[2] as { submenu: { label: string }[] };
    expect(dup.submenu.map((x) => x.label)).toEqual(PLANS.map((p) => p.name));
  });
});

describe("Describe it", () => {
  it("'test, review, open a PR' drafts three stops, even with no model to ask", () => {
    const steps = RE.draftFromWords("test, review, open a PR", KINDS);
    expect(steps.map((s) => s.kind)).toEqual(["test", "review", "ship"]);
    expect(steps.map((s) => s.title)).toEqual(["Run the tests", "Second opinion", "Open a PR"]);
    expect(steps[2].config.lane).toBe("pr");
    expect(new Set(steps.map((s) => s.id)).size).toBe(3);
    expect(RE.draftFromWords("push then merge when green", KINDS).map((s) => s.config.lane)).toEqual(["push", "merge"]);
    expect(RE.draftFromWords("make it nice", KINDS)).toEqual([]);
    expect(RE.nameFromWords("test, review, open a PR.")).toBe("Test, review, open a PR");
  });

  it("the dialog asks in a sentence and drafts", () => {
    const html = renderToStaticMarkup(createElement(RE.DescribeRouteDialog, { kinds: KINDS, onCancel: () => {}, onDrafted: () => {} }));
    expect(html).toContain("Describe a route");
    expect(html).toContain('placeholder="test, review, open a PR"');
    expect(html).toContain("Draft the route");
  });
});

describe("after a stop is added (judge 9, finding 7)", () => {
  it("focus goes to that stop's row, after the catalog's own focus-back, so a stray key never reaches Add a stop", async () => {
    const { code } = await import("./sourceText");
    const src = code("components/routes/RouteEditor.tsx");
    const add = src.slice(src.indexOf("const addFromCatalog = (drop: CatalogDrop) => {"), src.indexOf("const toggleStar = async"));
    // a stop of a kind, and a whole route's stops (its first)
    expect(add.match(/setFocusStep\(steps\[at\]\?\.id \?\? null\);/g)).toHaveLength(2);
    const fx = src.slice(src.indexOf("const [focusStep, setFocusStep]"), src.indexOf("}, [focusStep]);"));
    expect(fx).toContain("setTimeout(() => {");
    expect(fx).toContain(`'.re-row[data-step="' + CSS.escape(focusStep) + '"] .re-row-main'`);
    expect(fx).toContain("row?.focus({ preventScroll: true });");
    // the row it lands on is the stop's own button: Space or Enter there only
    // opens or folds its settings, never adds or removes a stop
    expect(src).toContain('className="re-row-main"');
    expect(src).toContain("onClick={() => setOpen(isOpen ? null : s.id)}");
  });
});
