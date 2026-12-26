/** Settings on one row grammar (SPEC §9.1–9.3, T-061).
 *
 * Pinned here:
 *  - no card shows more than 6 rows before its More options fold: on the
 *    screens built by hand (rendered, rows counted) and on the sections drawn
 *    from the registry (SectionRows' sectionCards);
 *  - the registry's own `fold` rows always go to More options;
 *  - Appearance is the only place a theme is picked, and a fresh install
 *    shows Dark and Swallow with the brand violet accent;
 *  - a project's page finds its override however the repo is spelled;
 *  - Settings search says how many settings match. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { SettingDef, SettingsSchema } from "../lib/settingsSchema";
import { SRC, code } from "./sourceText";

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
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { CARD_ROWS, sectionCards } = await import("../components/settings/SectionRows");
const { projectEntry } = await import("../components/settings/screens/Project");
const { matchLine, matchCount } = await import("../components/settings/SettingsSearch");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const SCREENS = {
  General: (await import("../components/settings/screens/General")).General,
  Appearance: (await import("../components/settings/screens/Appearance")).Appearance,
  Workspace: (await import("../components/settings/screens/Workspace")).Workspace,
  Advanced: (await import("../components/settings/screens/Advanced")).Advanced,
  Security: (await import("../components/settings/screens/Security")).Security,
  Extensions: (await import("../components/settings/screens/Extensions")).Extensions,
  Spending: (await import("../components/settings/screens/Spending")).Spending,
  ThisComputer: (await import("../components/settings/screens/ThisComputer")).ThisComputer,
  Cleanup: (await import("../components/settings/screens/Cleanup")).Cleanup,
  Experimental: (await import("../components/settings/screens/Experimental")).Experimental,
  // T-069: Voice and its drill-ins, Your phone and People, rendered before
  // anything loads (what each opens on). Your computers and its drill-ins
  // draw nothing until the fleet answers: settingsComputers.test.ts pins them.
  Voice: (await import("../components/settings/screens/Voice")).VoiceSection,
  VoiceWords: (await import("../components/settings/screens/VoiceWords")).VoiceWordsScreen,
  Pronounce: (await import("../components/settings/screens/Pronounce")).PronounceScreen,
  Mobile: (await import("../components/settings/screens/Mobile")).Mobile,
  People: (await import("../components/settings/screens/PeerLinks")).PeerLinks,
};

const MODEL = {
  settings: {},
  reload: async () => {},
  saveField: async () => true,
  saveGroup: async () => true,
  saveGroups: async () => true,
  get: () => undefined,
};

function render(el: (p: never) => unknown): string {
  const client = new QueryClient();
  // A server render: the screens that read the page (the theme attribute,
  // the desktop shell's bridge) get a bare page with nothing set.
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(el as never, { gotoScreen: () => {} } as never))
    )
  );
}

/** Rows each card shows before its More options fold, by card title. */
function rowsPerCard(html: string): Array<[string, number]> {
  return html
    // Every card, with an id or without (ui/Card puts the id first).
    .split(/<section (?:id="[^"]*" )?class="ui-card-wrap/)
    .slice(1)
    .map((chunk) => {
      const title = chunk.match(/class="ui-card-title">([^<]*)</)?.[1] ?? "?";
      const open = chunk.split('class="ui-card-more"', 1)[0];
      return [title, (open.match(/class="ui-row[ "]/g) || []).length];
    });
}

describe("no card shows more than 6 rows before More options", () => {
  for (const [name, el] of Object.entries(SCREENS)) {
    it(name, () => {
      const cards = rowsPerCard(render(el as never));
      expect(cards.length, name).toBeGreaterThan(0);
      for (const [title, n] of cards) expect(n, name + " › " + title).toBeLessThanOrEqual(CARD_ROWS);
    });
  }

  it("the cap is 6", () => expect(CARD_ROWS).toBe(6));

  const row = (id: string, card: string, fold = false): SettingDef =>
    ({ id, section: "s", card, label: id, help: "", aliases: [], control: "switch", default: false, scope: "computer", fold, editor_surface: "settings", env_override: null, options: null, min: null, max: null, unit: "", secret: false, file_only: false }) as unknown as SettingDef;
  const schema = (settings: SettingDef[]) => ({ version: 1, groups: [], sections: [], settings, changed: 0 }) as SettingsSchema;

  it("a registry card past its sixth row folds the rest, and a fold row always folds", () => {
    const rows = [...Array.from({ length: 8 }, (_, i) => row("a" + i, "A")), row("f", "A", true), row("b0", "B")];
    const cards = sectionCards(schema(rows), "s");
    expect(cards.map((c) => c.card)).toEqual(["A", "B"]);
    expect(cards[0].rows.map((r) => r.id)).toEqual(["a0", "a1", "a2", "a3", "a4", "a5"]);
    expect(cards[0].more.map((r) => r.id)).toEqual(["a6", "a7", "f"]);
    expect(cards[1]).toEqual({ card: "B", rows: [rows[9]], more: [] });
  });

  it("holds for every section the registry draws", async () => {
    type FS = { readFileSync(p: string, enc: string): string };
    const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
    const doc = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));
    const s = schema(doc.settings);
    for (const sec of doc.sections as Array<{ id: string }>)
      for (const c of sectionCards(s, sec.id)) {
        expect(c.rows.length, sec.id + " › " + c.card).toBeLessThanOrEqual(6);
        expect(c.rows.some((r) => r.fold), sec.id + " › " + c.card).toBe(false);
      }
  });
});

describe("Appearance", () => {
  it("is the only screen that picks a theme", () => {
    const pickers = Object.keys(SRC).filter((f) => /data-surface-choice|data-accent-choice/.test(code(f)));
    expect(pickers).toEqual(["components/settings/screens/Appearance.tsx"]);
  });

  it("a fresh install shows Dark, Swallow and the violet accent", () => {
    for (const k of Object.keys(store)) delete store[k];
    const g = globalThis as Record<string, unknown>;
    const saved = g.document;
    g.document = { documentElement: { getAttribute: () => null } };
    try {
      const html = render(SCREENS.Appearance as never);
      expect(html).toMatch(/role="radio" aria-checked="true"[^>]*>Dark</);
      expect(html).toMatch(/data-surface-choice=""[^>]*aria-checked="true"|aria-checked="true"[^>]*data-surface-choice=""/);
      expect(html).toMatch(/data-surface-choice=""[\s\S]*?Swallow/);
      expect(html).toMatch(/data-accent-choice=""[^>]*aria-checked="true"|aria-checked="true"[^>]*data-accent-choice=""/);
      expect(html).toContain('id="appearance-density"');
    } finally {
      g.document = saved;
    }
  });
});

describe("a project's page", () => {
  it("finds its override by the repo's exact key, else by the same repo spelled another way", () => {
    const map = { "acme/api": { min_age: 2 }, "git@github.com:acme/web.git": { min_age: 5 } };
    expect(projectEntry(map, "acme/api")).toEqual({ min_age: 2 });
    expect(projectEntry(map, "https://github.com/acme/web")).toEqual({ min_age: 5 });
    expect(projectEntry(map, "acme/other")).toBeUndefined();
    expect(projectEntry(null, "acme/api")).toBeUndefined();
    expect(projectEntry("nope", "acme/api")).toBeUndefined();
  });
});

describe("Settings search", () => {
  it("says how many settings match", () => {
    expect(matchLine(1, " budget ")).toBe("1 setting matches “budget”");
    expect(matchLine(12, "theme")).toBe("12 settings match “theme”");
    expect(matchCount("")).toBe(0);
    expect(matchCount("budget")).toBeGreaterThan(0);
  });
});
