/** T-023 · the tile's status line, its slots and its frame (SPEC §5.3, §5.4).
 *
 *  - grid/PaneStatus: icon + sentence in one row, never a Needs you card
 *    (the session's terminal is where it is answered; its cards live in
 *    Needs you); the route (T-041) folds into the row's right end; the full
 *    line replaces it on a tile alone;
 *  - grid/Pane rendered (SSR): the line under the head, no chip, no tint,
 *    no coloured border class, a hairline frame; an asleep session shows the
 *    ui/Empty body in place of its terminal. */

import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { TileStatus } from "../lib/tileState";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { Pane } = await import("../components/grid/Pane");
const { PaneFullLine, PaneStatus, PaneStatusBody } = await import("../components/grid/PaneStatus");
const { routeStripShown } = await import("../components/grid/PaneRouteStrip");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const st = (o: Partial<TileStatus> = {}): TileStatus => ({
  icon: "st-working",
  word: "Working",
  sentence: "Running the tests · 31 of 43 passed",
  tip: "",
  needsYou: false,
  body: null,
  ...o,
});

describe("PaneStatus: one row, and its two slots", () => {
  it("icon + sentence; the word is the icon's label and tooltip; no time after it", () => {
    const html = renderToStaticMarkup(createElement(PaneStatus, { status: st(), focused: false }));
    expect(html).toContain('class="tile-status" data-state="st-working"');
    expect(html).toContain('data-icon="st-working"');
    expect(html).toContain('aria-label="Working"');
    expect(html).toContain('<span class="tile-status-icon" title="Working">');
    expect(html).toContain(">Running the tests · 31 of 43 passed</span>");
    expect(html).not.toContain("tile-decision");
    expect(html).not.toContain("tile-route-strip");
  });

  it("with no card the route folds into the row's right end: one row", () => {
    const sizes: string[] = [];
    const html = renderToStaticMarkup(
      createElement(PaneStatus, {
        status: st(),
        focused: false,
        route: (size) => (sizes.push(size), createElement("i", { className: "route-here" }, size)),
      }),
    );
    expect(sizes).toEqual(["inline"]);
    expect(html).toMatch(/<div class="tile-status"[^>]*>.*<span class="tile-status-route"><i class="route-here">inline<\/i><\/span><\/div>/);
    expect(html).not.toContain("tile-route-strip");
  });

  it("a session that needs you keeps its sentence: no card over or above its terminal", () => {
    const html = renderToStaticMarkup(
      createElement(PaneStatus, {
        status: st({ icon: "st-asks", word: "Asks you", sentence: "Wants to run: uv add redis", needsYou: true }),
        focused: true,
        route: (size) => createElement("i", { className: "route-here" }, size),
      }),
    );
    expect(html).toContain("Wants to run: uv add redis");
    expect(html).toContain('<i class="route-here">inline</i>');
    expect(html).not.toContain("tile-decision");
    expect(html).not.toContain("tile-route-strip");
    // No slot for one: the tile takes no card (grid/Pane passes none).
    expect(code("components/grid/PaneStatus.tsx")).not.toMatch(/decision\??:/);
    expect(code("components/grid/Pane.tsx")).not.toMatch(/PaneDecision|TileAnswer|decision=/);
  });

  it("a strip is shown on a route or a lane; inline always (its Put on a route)", () => {
    expect(routeStripShown({ title: "a", flight: null, lane: undefined }, "strip")).toBe(false);
    expect(routeStripShown({ title: "a", flight: null, lane: undefined }, "inline")).toBe(true);
    expect(routeStripShown({ title: "a", flight: null, lane: { target: "commit" } as never }, "strip")).toBe(true);
    expect(code("components/grid/Pane.tsx")).toContain("routeStripShown(inst, size) ? <PaneRouteStrip");
  });

  it("alone on screen: the full line replaces the folded route, under the sentence", () => {
    const html = renderToStaticMarkup(
      createElement(PaneStatus, {
        status: st({ needsYou: true, sentence: "Which framework?" }),
        focused: true,
        route: (size) => createElement("i", { className: "route-here" }, size),
        line: createElement("div", { className: "full-line-here" }),
      }),
    );
    expect(html).not.toContain("route-here");
    expect(html.indexOf("full-line-here")).toBeGreaterThan(html.indexOf("Which framework?"));
  });
});

describe("the special bodies (ui/Empty)", () => {
  it("Asleep (the status line above says Wakes on your next message, once)", () => {
    const html = renderToStaticMarkup(createElement(PaneStatusBody, { title: "api-docs", status: st({ body: "asleep", icon: "st-waiting" }) }));
    expect(html).toContain('class="ui-empty"');
    expect(html).toContain(">Asleep</h3>");
    expect(html).not.toContain("ui-empty-line");
  });

  it("Moving…: dimmed, no buttons", () => {
    const html = renderToStaticMarkup(
      createElement(PaneStatusBody, { title: "x", status: st({ body: "moving", icon: "st-waiting", sentence: "Moving here from mac-mini…" }) }),
    );
    expect(html).toContain("tile-body-moving");
    expect(html).toContain(">Moving here from mac-mini…</h3>");
    expect(html).not.toContain("<button");
  });
});

// --- The tile, rendered ------------------------------------------------------------

const rowOf = (over: Record<string, unknown> = {}) =>
  ({
    title: "api-auth",
    status: "running",
    activity: "working",
    stage: "agent",
    provider: "claude",
    program: "claude",
    branch: "feat/password-reset",
    purpose: "Writing tests for the reset token",
    parent: "",
    flight: null,
    autopilot: null,
    diff_stat: { files: 3, additions: 40, deletions: 2 },
    ...over,
  }) as never;

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["flights"], []);
  c.setQueryData(["config"], { caps: { git: true, tailscale: false, ticketing: false, github: false } });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}
const drag = { dragTitle: null, start() {}, hover() {}, commit() {}, end() {} };

describe("the tile: status line under the head, a hairline frame, no tint", () => {
  it("the line follows the head; no chip, no band, no coloured border class", () => {
    const html = render(createElement(Pane, { inst: rowOf(), drag, dragging: false }));
    const head = html.indexOf('<div class="pane-head tile-head');
    const line = html.indexOf('<div class="tile-status-block"');
    expect(head).toBeGreaterThan(0);
    expect(line).toBeGreaterThan(head);
    expect(html).toContain(">Writing tests for the reset token</span>");
    expect(html).toContain('data-icon="st-working"');
    expect(html).not.toContain("pane-purpose");
    expect(html).not.toContain("stagechip");
    expect(html).not.toMatch(/class="pane [^"]*tile-(attention|failed)/);
    expect(html).toMatch(/<section class="pane [^"]*tile-framed"/);
  });

  it("a session that asks you: the amber icon and what it wants, not tinted", () => {
    const html = render(
      createElement(Pane, {
        inst: rowOf({
          title: "billing-export",
          activity: "clarify",
          asking: { kind: "dialog", text: null, ts: 1, dialog_id: "d", parsed: true, source: null, dialog: { question: "Bash command", command: "uv add redis", options: [] } },
        }),
        drag,
        dragging: false,
      }),
    );
    expect(html).toContain('data-icon="st-asks"');
    expect(html).toContain(">Wants to run: uv add redis</span>");
    expect(html).not.toContain("tone-attention");
  });

  it("asleep: the ui/Empty body in place of the agent terminal", () => {
    const html = render(createElement(Pane, { inst: rowOf({ title: "api-docs", activity: "offline", sleeping: { since: 1, reason: "idle" } }), drag, dragging: false }));
    expect(html).toContain("tile-body-asleep");
    expect(html).toContain(">Asleep</h3>");
    expect(html).not.toContain('class="pane-term agent-term"');
  });

  it("alone on screen and on a route: the full progress line, no bird", () => {
    // Pane passes it only when alone (useUi gridRows; zustand reads its
    // initial state under SSR, so the full line is rendered here directly).
    const flight = { id: "f1", plan_name: "Ship it", cursor: 1, total: 3, state: "running", step: { id: "b", kind: "tests", title: "Run the tests", state: "running", actor: "agent" } };
    const html = render(createElement(PaneStatus, { status: st(), focused: true, line: createElement(PaneFullLine, { inst: { flight } as never }) }));
    expect(html).toContain('<div class="tile-full-line">');
    expect(html).toContain("pl pl-full");
    expect(html).not.toContain("fl-bird");
    expect(render(createElement(PaneFullLine, { inst: { flight: null } as never }))).toBe("");
  });

  it("Pane mounts the line, the full line when alone, and the bodies; never a tint", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain(
      "<PaneStatus\n        status={status}\n        focused={focused}\n        route={(size) => (routeStripShown(inst, size) ? <PaneRouteStrip inst={inst} size={size} /> : null)}\n        line={fullLine ? <PaneFullLine inst={inst} chip={<PaneRouteChip inst={inst} />} /> : null}\n        after={!theirs && (status.sentence.startsWith(SENT_PREFIX) || sentEntry(title)) ? <MoveSent title={title} /> : null}\n        hint={tileLine && !theirs ? <TileLine title={title} /> : null}\n      />"
    );
    expect(pane).toContain('<PaneStatusBody key="rest" title={title} status={status} hidden={tab !== "agent"} />');
    expect(pane).not.toContain('" tile-" + tile.tone');
    expect(pane).toContain("const fullLine = alone && !!inst.flight && routeShown(inst.flight);");
  });
});
