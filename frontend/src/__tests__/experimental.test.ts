/** Settings › Experimental and Appearance › Layout's optional items (SPEC
 * §9.7, §12.0, OD-79, OD-80; T-162).
 *
 * Pinned here:
 *  - a new install: every experiment off, every Layout item off;
 *  - an updating user who used queue loops finds them on, under
 *    Experimental, marked "On: you used it before";
 *  - each experiment's switch is read where its feature lives;
 *  - the four bar items are optional and start hidden, and the Layout card
 *    writes the same tick as the bar's right-click menu. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const store: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (k in store ? store[k] : null),
  setItem: (k: string, v: string) => {
    store[k] = String(v);
  },
  removeItem: (k: string) => {
    delete store[k];
  },
});
const api = vi.fn(async (..._a: unknown[]) => ({}));
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => api(...a), instApi: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const X = await import("../lib/experiments");
const Sync = await import("../lib/experimentsSync");
const { Experimental, EXPERIMENTS, KEPT_CHIP } = await import("../components/settings/screens/Experimental");
const { OptionalItemsCard, OPTIONAL_ITEMS } = await import("../components/settings/screens/AppearanceLayout");
const Opt = await import("../components/bars/items/optional/OptionalBarItems");
const { barItem } = await import("../components/bars/registry");
const { isItemShown, EMPTY_BARS_PREF } = await import("../state/bars");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const MODEL = { settings: {}, reload: async () => {}, saveField: async () => true, saveGroup: async () => true, saveGroups: async () => true, get: () => undefined };

function render(el: unknown, props: object = { gotoScreen: () => {} }): string {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: new QueryClient() },
      createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(el as never, props as never)),
    ),
  );
}

function rowOn(html: string, id: string): boolean | null {
  const at = html.indexOf('id="' + id + '"');
  if (at < 0) return null;
  const rest = html.slice(at);
  const own = rest.indexOf('data-ui-row=""');
  const end = rest.indexOf('data-ui-row=""', own + 1);
  const row = end > 0 ? rest.slice(0, end) : rest;
  const m = row.match(/role="switch" aria-checked="(true|false)"/);
  return m ? m[1] === "true" : null;
}

beforeEach(() => {
  for (const k of Object.keys(store)) delete store[k];
  X._resetFlagsForTests();
  api.mockClear();
});

describe("the ids", () => {
  it("every experiment has exactly one row, and every row a label and help", () => {
    const html = render(Experimental);
    for (const id of X.EXPERIMENT_IDS) expect(html.split('id="experimental-' + id + '"').length - 1, id).toBe(1);
    expect(Object.keys(EXPERIMENTS).sort()).toEqual([...X.EXPERIMENT_IDS].sort());
    // The cards (6 rows at most each is settingsKit.test's, for every screen).
    expect(html.match(/class="ui-card-title">[^<]*/g)?.map((t) => t.split(">")[1])).toEqual([
      "Extending MindFlock",
      "Sessions and routes",
      "Windows and panes",
      "Working with people",
    ]);
  });

  it("labels are at most 6 words and help at most 80 characters (SPEC §9.1)", () => {
    for (const [id, x] of Object.entries(EXPERIMENTS)) {
      expect(x.label.split(/\s+/).length, id).toBeLessThanOrEqual(6);
      expect(x.help.length, id).toBeLessThanOrEqual(80);
    }
    for (const it of OPTIONAL_ITEMS) {
      expect(it.label.split(/\s+/).length, it.id).toBeLessThanOrEqual(6);
      expect(it.help.length, it.id).toBeLessThanOrEqual(80);
    }
  });

  it("says what working with a linked person is, in plain words (newcomer judge 3, line 19)", () => {
    expect(EXPERIMENTS.joint.label).toBe("Tasks shared with a linked person");
    expect(JSON.stringify(EXPERIMENTS)).not.toContain("contracts and Mirror");
  });

  it("never holds the things with homes of their own", () => {
    const words = JSON.stringify(EXPERIMENTS) + render(Experimental);
    for (const w of ["Database", "Usage Optimizer", "Reports", "Sent back", "Couldn't do"]) expect(words).not.toContain(w);
  });
});

describe("a new install", () => {
  it("shows every experiment off", () => {
    X._adoptForTests({ ui: { experimental: { items: {} } } });
    const html = render(Experimental);
    for (const id of X.EXPERIMENT_IDS) expect(rowOn(html, "experimental-" + id), id).toBe(false);
    expect(html).not.toContain(KEPT_CHIP);
    // Engine tuning's own card waits for its switch.
    expect(html).not.toContain('id="general.heavy_slots"');
  });

  it("shows none of the Layout items until switched on", () => {
    X._adoptForTests({ ui: {} });
    const html = render(OptionalItemsCard, {});
    for (const it of OPTIONAL_ITEMS) expect(rowOn(html, "appearance-layout-" + it.id.replace(/\./g, "-")), it.id).toBe(false);
    // …and the bars agree: each of the four bar items starts hidden.
    for (const id of [Opt.VERSION_ITEM_ID, Opt.SCHEDULED_ITEM_ID, Opt.IDEAS_ITEM_ID, Opt.MEMCPU_ITEM_ID]) {
      const spec = barItem(id)!;
      expect(spec.optional, id).toBe(true);
      expect(isItemShown(spec, EMPTY_BARS_PREF), id).toBe(false);
    }
  });
});

describe("an updating user", () => {
  it("who used queue loops finds them still on, listed under Experimental", () => {
    X._adoptForTests({ ui: { experimental: { items: { loops: true }, kept: ["loops"] } } });
    const html = render(Experimental);
    expect(rowOn(html, "experimental-loops")).toBe(true);
    expect(rowOn(html, "experimental-trust")).toBe(false);
    const loopsRow = html.slice(html.indexOf('id="experimental-loops"'));
    expect(loopsRow.slice(0, loopsRow.indexOf('role="switch"'))).toContain(KEPT_CHIP);
    expect(X.experimentOn("loops")).toBe(true);
  });

  it("a switch the person moves is theirs: no longer marked as kept", async () => {
    X._adoptForTests({ ui: { experimental: { items: { loops: true }, kept: ["loops", "trust"] } } });
    api.mockResolvedValueOnce({});
    await Sync.setExperiment("loops", false);
    const body = (api.mock.calls.at(-1)?.[1] as { json: { ui: { experimental: unknown } } }).json.ui.experimental;
    expect(body).toEqual({ items: { loops: false }, kept: ["trust"] });
    expect(X.experimentOn("loops")).toBe(false);
  });

  it("Engine tuning shows its card while on", () => {
    X._adoptForTests({ ui: { experimental: { items: { engine: true } } } });
    const html = render(Experimental);
    expect(html).toContain('id="general.heavy_slots"');
    expect(html).toContain('id="general.agent_memory"');
  });
});

describe("the flags", () => {
  it("are cleaned as the server cleans them", () => {
    expect(X.normalizeFlags(null)).toEqual({ set: false, items: {}, kept: [] });
    expect(X.normalizeFlags({ items: { loops: true, x: "yes" }, kept: ["loops", 3] })).toEqual({ set: true, items: { loops: true }, kept: ["loops"] });
  });

  it("a view window brought back at start-up turns Views in their own window on, once", () => {
    const seen = X.normalizeFlags({ items: {} });
    expect(Sync.seedOwnWindow(seen, 0)).toBe(false);
    expect(Sync.seedOwnWindow(X.normalizeFlags({ items: { "own-window": false } }), 1)).toBe(false); // the person said no
    expect(Sync.seedOwnWindow(X.normalizeFlags(null), 1)).toBe(false); // not seeded by the server yet
    expect(Sync.seedOwnWindow(seen, 1)).toBe(true);
  });

  it("the readers import nothing of the app (lib/popout reads them)", () => {
    const imports = code("lib/experiments.ts").match(/^import .*$/gm) || [];
    expect(imports).toEqual(['import { useSyncExternalStore } from "react";']);
  });

  it("Memory and CPU when calm says both numbers", () => {
    const GiB = 1024 ** 3;
    expect(Opt.calmNumbers({ level: "ok", cpu: { util: 17.6 }, total: 16 * GiB, available: 7 * GiB } as never)).toBe("Memory 9 of 16 GB · CPU 18%");
    expect(Opt.calmNumbers(null)).toBe("");
  });
});

describe("each switch is read where its feature lives", () => {
  it("queue loops: the Queue tab's Loop and every N min, kept while a queue loops", () => {
    const q = code("components/grid/QueueTab.tsx");
    // The hook is read before the Loading… return (queueTabHooks.test.ts).
    expect(q).toContain('const loopsExperiment = useExperiment("loops");');
    expect(q).toContain("const loopsOn = loopsExperiment || loop;");
    expect(q).toMatch(/\{loopsOn && \(\s*<>\s*<label title="Re-queue each sent prompt/);
  });

  it("views in their own window: lib/popout's one gate", () => {
    expect(code("lib/popout.ts")).toContain('if (!popoutSupported() || !experimentOn("own-window")) return false;');
  });

  it("placement details: New's fit scores and Your computers' reports", () => {
    expect(code("components/dialogs/NewSessionDialog.tsx")).toContain('const placementDetails = useExperiment("placement");');
    // The whole card is Placement details (T-110 put the rest in "When this computer runs short").
    expect(code("components/settings/screens/DevicesPlacement.tsx")).toContain("if (!placementDetails || !devs || !cfg) return null;");
  });

  it("logs as a pane, joint tasks, people blocks, other ways to trust", () => {
    expect(code("components/settings/screens/SystemLogs.tsx")).toMatch(/\{asPane && \(\s*<button\s+type="button"\s+id="logs-open-pane"/);
    const peer = code("components/settings/screens/peer/PeerLinkCard.tsx");
    expect(peer).toContain("{(jointOn || !!link.joint) && <JointSection");
    expect(code("lib/skyObjects.ts")).toContain('!experimentOn("people-canvas") ? []');
    expect(code("components/settings/screens/DevicesAdvanced.tsx")).toContain("if (!trustOn && !legacy) return null;");
  });

  it("the sidebar row draws the state word and running time only when Layout turns them on", () => {
    const row = code("components/sidebar/SidebarRow.tsx");
    expect(row).toContain('const showWord = useRowItem("state-word");');
    expect(row).toContain('const showTime = useRowItem("running-time");');
    expect(row).toContain('{showWord && !editing && status.word && <span className="row-word">{status.word}</span>}');
  });

  it("the upper bar places Version, Scheduled and Ideas only when shown", () => {
    const bar = code("components/TopBar.tsx");
    expect(bar).toContain("{showVersion && <VersionItem />}");
    expect(bar).toContain("{showScheduled && <ScheduledItem />}");
    expect(bar).toContain("{showIdeas && <IdeasItem />}");
  });
});
