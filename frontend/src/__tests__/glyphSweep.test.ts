/** No Unicode or emoji symbol used as an icon (SPEC §4.5, ticket T-026): the
 * key screens are server-rendered and their markup holds none of the retired
 * glyphs; every icon is an `<Icon>` of the set. The two exceptions SPEC §4.5
 * names stay allowed: arrow keys inside a `<kbd>` and the terminal's own ❯.
 *
 * A second check reads the component sources, so a glyph cannot come back in
 * a screen this file does not render: outside comments, no component writes
 * one (the code map's legend describes what its canvas draws, so it may). */

/// <reference types="vite/client" />
import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Caps, Instance } from "../api/types";
import type { FlightPlan, FlightStep, StepKindDef } from "../lib/flights";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } =
  await import("@tanstack/react-query");
const { useUi } = await import("../state/store");
const { Pane } = await import("../components/grid/Pane");
const { SkyLine } = await import("../components/flights/SkyLine");
const { SessionMenu } = await import("../components/sidebar/SessionMenu");
const { HubPanel } = await import("../components/hub/HubPanel");
const { OverflowMenu, overflowEntries } = await import("../components/OverflowMenu");
const { MenuRowContent } = await import("../components/ui/Menu");
const { StopIcon } = await import("../components/flights/Bird");
const { TileIcon } = await import("../components/flights/StopIcons");
const { sessionMenu } = await import("../lib/sessionMenu");
const { actionCtx } = await import("../lib/sessionActionTable");
const { ICON_FAMILIES, findUnlabelledIconOnly } = await import("../icons");

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in.
(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

/** The glyphs T-026 retires as icons (the ticket's list). */
export const BANNED = [
  "⋯",
  "⋮",
  "✓",
  "✕",
  "✗",
  "▶",
  "⏩",
  "●",
  "○",
  "↗",
  "▸",
  "▾",
  "⚠",
  "★",
  "⏸",
  "↻",
  "⧉",
  "⚙",
  "📁",
  "⏰",
  "🌙",
  "☀",
  "☁",
  "☾",
  "⇅",
  "⑂",
  "⏻",
  "⏳",
  "↳",
  "⇄",
  "⠿",
];

/** The banned glyphs left in some markup, once the allowed places — the text
 * of a `<kbd>` — are taken out. */
function bannedIn(html: string): string[] {
  const text = html.replace(/<kbd\b[^>]*>[\s\S]*?<\/kbd>/g, "");
  return BANNED.filter((g) => text.includes(g));
}

const step = (
  id: string,
  kind: string,
  title: string,
  config: Record<string, unknown> = {},
): FlightStep => ({ id, kind, title, config, on_fail: "halt" });
const STEPS = [
  step("s1", "agent", "Fix the login redirect", {
    prompt: "Fix the login redirect",
  }),
  step("s2", "ship", "Push", { lane: "push" }),
  step("s3", "you", "Approve the merge", { text: "Look at the PR first" }),
];
const KINDS: StepKindDef[] = [
  {
    kind: "agent",
    label: "Agent",
    actor: "robot",
    summary: "The agent works",
    fields: [],
    default_title: "Agent works",
  },
  {
    kind: "ship",
    label: "Ship",
    actor: "robot",
    summary: "Ship",
    fields: [],
    default_title: "Ship",
  },
  {
    kind: "you",
    label: "Wait for me",
    actor: "you",
    summary: "Waits for you",
    fields: [],
    default_title: "Check it",
  },
];
const PLAN: FlightPlan = {
  id: "builtin:ticket",
  name: "Ticket to merge",
  description: "",
  builtin: true,
  trigger: { kind: "ticket", schedule: null, paused: false },
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps: STEPS,
  updated: 0,
};
const CAPS: Caps = {
  git: true,
  tailscale: true,
  ticketing: true,
  github: true,
};

const rowOf = (title: string, over: Record<string, unknown> = {}) =>
  ({
    title,
    status: "running",
    activity: "idle",
    stage: "agent",
    task_headline: "Do " + title,
    last_prompt: "Make the login page stop looping",
    parent: "",
    branch: title,
    flight: null,
    autopilot: null,
    ...over,
  }) as unknown as Instance;

function withClient(el: ReactElement) {
  const c = new QueryClient({
    defaultOptions: { queries: { retry: false, enabled: false } },
  });
  c.setQueryData(["flights"], []);
  c.setQueryData(["flight-kinds"], KINDS);
  c.setQueryData(["config"], {
    caps: { git: true, tailscale: false, ticketing: false, github: false },
  });
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client: c }, el),
  );
}

afterEach(() => {
  Object.assign(useUi.getInitialState(), useUi.getState());
});

describe("Terminals: a session's pane", () => {
  const html = withClient(
    createElement(Pane, {
      inst: rowOf("fix-login", {
        stage: "committed",
        pr_url: "https://github.com/o/r/pull/7",
      }),
      drag: { dragTitle: null, start() {}, hover() {}, commit() {}, end() {} },
      dragging: false,
    }),
  );

  it("holds no retired glyph: its tabs, Goes as far as and More are icons of the set", () => {
    expect(bannedIn(html)).toEqual([]);
    // The tile head has no grip (SPEC §5.4: the whole head drags), and its
    // agent tab carries the agent's own mark (SPEC §4.6), not a glyph.
    expect(html).not.toContain('data-icon="grip"');
    expect(html).toContain('data-icon="more"');
    expect(html).toContain('class="mf-agent-logo');
    expect(html).toContain('data-icon="terminal"');
  });

  it("names every icon-only button and gives it a tooltip", () => {
    expect(findUnlabelledIconOnly(html)).toEqual([]);
  });
});

describe("the session menu", () => {
  const inst = rowOf("fix-login", {
    stage: "pr",
    pr_url: "https://github.com/o/r/pull/7",
    favorite: true,
    auto_close: { keep_open: true },
  });
  const model = sessionMenu(inst, actionCtx(inst.title, { inst, caps: CAPS }));
  const html = renderToStaticMarkup(createElement(SessionMenu, { model }));

  it("says its items in words; Close and a switch that is on draw icons, not ✕ and ✓", () => {
    expect(bannedIn(html)).toEqual([]);
    const labels = [...model.groups.flatMap((g) => g.items), ...model.more].map(
      (i) => i.label,
    );
    for (const l of labels) expect(bannedIn(l), l).toEqual([]);
    expect(html).toContain('data-icon="x"');
    expect(html).toContain('data-icon="check"');
  });
});

describe("Shared files", () => {
  it("draws its panel without a retired glyph", () => {
    const html = withClient(createElement(HubPanel));
    expect(bannedIn(html)).toEqual([]);
  });
});

describe("the Canvas", () => {
  it("a session's line — its frame, stops and menus — holds no retired glyph", () => {
    const flight = {
      id: "f1",
      plan_id: PLAN.id,
      plan_name: PLAN.name,
      state: "flying",
      cursor: 1,
      total: 3,
      step: { title: "Push", state: "running" },
    };
    const html = withClient(
      createElement(SkyLine, {
        title: "me",
        rows: [rowOf("me", { flight }), rowOf("w1", { parent: "me" })],
        plans: [PLAN],
        layout: { x: 0, y: 0, size: "wide", open: false },
        onLayout: () => {},
        focused: true,
        onFocus: () => {},
        zoom: 1,
      }),
    );
    expect(bannedIn(html)).toEqual([]);
  });

  it("every route stop and tile draws a glyph of the set", () => {
    const kinds = [
      ...ICON_FAMILIES["Route stops"].map((n) => n.slice(5)),
      "perch",
      "handoff",
      "behaviors",
      "group",
      "unknown-kind",
    ];
    for (const k of kinds) {
      const stop = renderToStaticMarkup(createElement(StopIcon, { kind: k }));
      const tile = renderToStaticMarkup(createElement(TileIcon, { kind: k }));
      for (const html of [stop, tile]) {
        expect(html, k).toMatch(/^<svg class="mf-icon fl-stop-icon/);
        expect(html, k).toContain('stroke-width="1.6"');
      }
    }
  });

  it("the More menu ticks a switch that is on with the check icon", () => {
    const items = [{ key: "a", label: "Show the Finished strip", checked: true, onSelect() {} }];
    // The ⋯ itself, closed: the more icon.
    const html = renderToStaticMarkup(createElement(OverflowMenu, { label: "More", items }));
    expect(bannedIn(html)).toEqual([]);
    expect(html).toContain('data-icon="more"');
    // Its row, as the open ui/Menu draws it: the check icon, never a ✓.
    const [entry] = overflowEntries(items);
    const row = renderToStaticMarkup(createElement(MenuRowContent, { item: entry as never }));
    expect(bannedIn(row)).toEqual([]);
    expect(row).toContain('data-icon="check"');
  });
});

describe("the component sources", () => {
  const sources = import.meta.glob("../components/**/*.tsx", {
    query: "?raw",
    import: "default",
    eager: true,
  }) as Record<string, string>;
  /** Lines that may name a glyph: the code map's legend says what its canvas
   * draws ("core ●4", "✕ = an edit was blocked"). */
  const ALLOWED = [/"core ●4"/, /✕ = an edit was blocked/];

  it("write no retired glyph outside comments", () => {
    const bad: string[] = [];
    for (const [path, text] of Object.entries(sources)) {
      let inBlock = false;
      text.split("\n").forEach((raw, i) => {
        const line = raw.trim();
        const opens = line.startsWith("/*") || line.startsWith("{/*");
        if (opens || inBlock) {
          inBlock = !line.includes("*/");
          return;
        }
        if (line.startsWith("//") || line.startsWith("*")) return;
        const code = line
          .replace(/\{\/\*[\s\S]*?\*\/\}/g, "")
          .replace(/\/\/.*$/, "");
        if (ALLOWED.some((a) => a.test(code))) return;
        const hit = bannedIn(code);
        if (hit.length)
          bad.push(
            path.replace("../", "") + ":" + (i + 1) + " " + hit.join(" "),
          );
      });
    }
    expect(bad).toEqual([]);
  });

  it("retire the old glyph files: ViewGlyphs and grid/TabIcon", () => {
    expect(
      Object.keys(sources).some((p) => p.endsWith("/ViewGlyphs.tsx")),
    ).toBe(false);
    expect(
      Object.keys(sources).some((p) => p.endsWith("/grid/TabIcon.tsx")),
    ).toBe(false);
  });
});
