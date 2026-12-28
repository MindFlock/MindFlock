/** Changed from default, scope chips and Copy key (T-063, SPEC §9.1).
 *
 * Pinned here:
 *  - three changed settings: "Changed from default · 3", and the page lists
 *    exactly those three, each with its default; the nav's count is the
 *    same list; the groups add up;
 *  - the chips: a synced row on a synced section carries none, "All computers"
 *    in a list that mixes sections; "changed" off that list; Set by
 *    environment; Project: X instead of changed;
 *  - Reset writes exactly the default through the entry's own store and
 *    offers Undo, which writes back the value it had; Reset all, one Undo;
 *  - a secret is listed as set, never reset, its value never on the page;
 *  - ⋯ Copy key copies the key and nothing else, on every row the registry
 *    knows (ui/Row through RowExtrasContext). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SettingDef, SettingsSchema } from "../lib/settingsSchema";
import { code } from "./sourceText";

const calls: Array<[string, unknown]> = [];
vi.mock("../api/client", () => ({
  api: vi.fn((path: string, opts?: { json?: unknown }) => {
    calls.push([path, opts?.json]);
    return Promise.resolve({});
  }),
  ApiError: class extends Error {},
}));
const toasts: Array<[string, { action?: { label: string; onClick(): void } } | undefined]> = [];
vi.mock("../lib/toast", () => ({ toast: vi.fn((m: string, o?: never) => toasts.push([m, o])) }));
const copied: string[] = [];
vi.mock("../lib/clipboard", () => ({ copyText: vi.fn(async (t: string) => (copied.push(t), true)) }));

const { rowChips, rowExtras, copyKey, ENV_CHIP, CHANGED_CHIP } = await import("../components/settings/kit/ScopeChip");
const { ChangedScreen, changedGroups, changedTitle, nowLine, resetWithUndo, voiceName } = await import("../components/settings/screens/Changed");
const { writeSetting, writeBrowser, canReset } = await import("../lib/settingsWrite");
const { changedSettings } = await import("../lib/settingsSchema");
const { Row, RowExtrasContext } = await import("../components/ui/Row");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const DOC = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));

function schema(patch: Record<string, Partial<SettingDef>> = {}): SettingsSchema {
  return {
    version: DOC.version,
    groups: DOC.groups,
    sections: DOC.sections,
    settings: DOC.settings.map((d: SettingDef) => ({
      ...d,
      value: d.default,
      changed: false,
      set_by_env: false,
      ...(patch[d.id] || {}),
    })),
    changed: 0,
  };
}
const def = (s: SettingsSchema, id: string) => s.settings.find((d) => d.id === id)!;

const THREE = schema({
  "ui.terminal_font_size": { value: 16, changed: true },
  "notifications.ntfy_topic": { value: "my-topic", changed: true },
  "flights.schedule_usage_skip": { value: 60, changed: true },
});

function render(el: unknown) {
  const client = new QueryClient();
  const model = { settings: {}, status: "ready", reload: async () => {}, saveField: async () => true, get: () => undefined };
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement(SettingsCtx.Provider, { value: model as never }, el as never)),
  );
}

beforeEach(() => {
  calls.length = 0;
  toasts.length = 0;
  copied.length = 0;
});

describe("Changed from default", () => {
  it("three changed settings: the title says 3, the page lists exactly those three with their defaults", () => {
    expect(changedTitle(changedSettings(THREE).length)).toBe("Changed from default · 3");
    const html = render(createElement(ChangedScreen, { schema: THREE, sections: DOC.sections }));
    const rows = [...html.matchAll(/id="changed-([^"]+)"/g)].map((m) => m[1]).filter((id) => !id.startsWith("section-"));
    expect(rows.sort()).toEqual(["flights.schedule_usage_skip", "notifications.ntfy_topic", "ui.terminal_font_size"]);
    expect(html).toContain("Now: 60 % · Default: 80 %");
    expect(html).toContain("Now: my-topic · Default: Not set");
  });

  it("says a blank choice as Automatic and an empty map as None", () => {
    const s = schema({ "prefs.theme": { value: "dark", changed: true }, "repository.repo_routes": { value: { "acme/api": "p1" }, changed: true } });
    expect(nowLine(def(s, "prefs.theme"))).toBe("Now: Dark · Default: Automatic");
    expect(nowLine(def(s, "repository.repo_routes"))).toBe("Now: 1 set · Default: None");
  });

  it("names what a person saw, never a raw id: the voice, the agent, one shortcut (judge 7 daily 7)", () => {
    const s = schema({
      "voice.assistant_voice": { value: "af_bella", changed: true },
      "prefs.keymap": { value: { keys: { "go-decisions": [{ key: "d", alt: true }] }, chords: {} }, changed: true },
      "coding_cli.default_provider": { value: "codex", changed: true },
    });
    // The picker's own words when its list has come, else the id's rule.
    expect(nowLine(def(s, "voice.assistant_voice"))).toBe("Now: Bella (US, female) · Default: Heart (US, female)");
    expect(nowLine(def(s, "voice.assistant_voice"), { voices: { af_bella: "Bella (US, female)", af_heart: "Heart (US, female)" } })).toBe(
      "Now: Bella (US, female) · Default: Heart (US, female)",
    );
    expect(nowLine({ ...def(s, "voice.assistant_voice"), value: "af_nicole" }, { voices: { af_nicole: "Nicole (US, female, soft)" } })).toContain("Now: Nicole (US, female, soft)");
    expect(voiceName("bm_george")).toBe("George (UK, male)");
    expect(voiceName("my-own-voice")).toBeNull();
    expect(nowLine({ ...def(s, "voice.assistant_voice"), value: "my-own-voice" })).toContain("Now: my-own-voice");
    // The Keyboard page says "1 changed"; this page says the same number.
    expect(nowLine(def(s, "prefs.keymap"))).toBe("Now: 1 shortcut · Default: None");
    expect(nowLine({ ...def(s, "prefs.keymap"), value: { keys: { a: [], b: [] }, chords: { c: "x" } } })).toBe("Now: 3 shortcuts · Default: None");
    expect(nowLine(def(s, "coding_cli.default_provider"))).toBe("Now: Codex · Default: Automatic");
    const html = render(createElement(ChangedScreen, { schema: s, sections: DOC.sections }));
    expect(html).not.toMatch(/af_bella|af_heart|2 set/);
  });

  it("the groups add up to the nav's count, by section in the nav's order", () => {
    const g = changedGroups(THREE);
    expect(g.reduce((n, x) => n + x.rows.length, 0)).toBe(changedSettings(THREE).length);
    const order = DOC.sections.map((s: { id: string }) => s.id);
    const at = g.map((x) => order.indexOf(x.section));
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    const nav = code("components/settings/SettingsNav.tsx");
    expect(nav).toContain("changedSettings(schema).length");
  });

  it("each row has Open, Reset and ⋯; a section of two or more has Reset all", () => {
    const two = schema({ "ui.terminal_font_size": { value: 16, changed: true }, "ui.scroll_speed": { value: 9, changed: true } });
    const html = render(createElement(ChangedScreen, { schema: two, sections: DOC.sections }));
    expect(html).toContain('data-changed-open="ui.terminal_font_size"');
    expect(html).toContain('data-changed-reset="ui.terminal_font_size"');
    expect(html).toContain('data-key-menu="ui.terminal_font_size"');
    expect(html).toMatch(/data-changed-reset-all="appearance"[^>]*>Reset all</);
  });

  it("a secret is listed as set, with no Reset, and its value never on the page", () => {
    const s = schema({ "notifications.ntfy_token": { value: "•••set", changed: true } });
    const d = def(s, "notifications.ntfy_token");
    expect(nowLine(d)).toBe("Set · Default: not set");
    expect(canReset(d)).toBe(false);
    const html = render(createElement(ChangedScreen, { schema: s, sections: DOC.sections }));
    expect(html).toContain('id="changed-notifications.ntfy_token"');
    expect(html).not.toContain('data-changed-reset="notifications.ntfy_token"');
    expect(html).not.toContain("•••");
  });

  it("a value an environment variable sets is listed, locked, with its chip", () => {
    const s = schema({ "engine.max_sessions": { value: 7, changed: true, set_by_env: true } });
    const html = render(createElement(ChangedScreen, { schema: s, sections: DOC.sections }));
    expect(html).toMatch(/id="changed-engine.max_sessions"[\s\S]*?Locked/);
    expect(html).not.toContain('data-changed-reset="engine.max_sessions"');
  });
});

describe("the chips", () => {
  const s = schema({ "ui.terminal_font_size": { changed: true } });

  it("a synced row on a synced section carries none; 'All computers' in a list", () => {
    const d = { ...def(s, "ui.terminal_font_size"), changed: false };
    expect(rowChips(s, d)).toEqual([]);
    expect(rowChips(s, d, { list: true })).toEqual(["All computers"]);
  });

  it("a row off its section's norm says where it lives", () => {
    expect(rowChips(s, def(s, "notifications.ntfy_click_url"))).toEqual(["This computer"]);
  });

  it("changed off the list, Project: X instead, environment last", () => {
    const d = def(s, "ui.terminal_font_size");
    expect(rowChips(s, d)).toEqual([CHANGED_CHIP]);
    expect(rowChips(s, d, { list: true })).toEqual(["All computers"]);
    expect(rowChips(s, d, { project: "acme-api" })).toEqual(["Project: acme-api"]);
    expect(rowChips(s, { ...d, set_by_env: true })).toEqual([ENV_CHIP]);
  });

  it("every ui/Row with a registry key gets them, and a ⋯ with Copy key", () => {
    const html = render(
      createElement(
        RowExtrasContext.Provider,
        { value: rowExtras(s) },
        createElement(Row, { id: "ui.terminal_font_size", label: "Font size" }, "x"),
        createElement(Row, { id: "project-pr-base", setting: "notifications.ntfy_click_url", label: "Click" }, "x"),
        createElement(Row, { id: "not-a-key", label: "Plain" }, "x"),
      ),
    );
    expect(html).toMatch(/id="ui.terminal_font_size"[\s\S]*?>changed<[\s\S]*?data-key-menu="ui.terminal_font_size"/);
    expect(html).toMatch(/id="project-pr-base"[\s\S]*?>This computer<[\s\S]*?data-key-menu="notifications.ntfy_click_url"/);
    const plain = html.slice(html.indexOf('id="not-a-key"'));
    expect(plain).not.toContain("data-key-menu");
  });

  it("a row's own chip is not drawn twice", () => {
    const html = render(
      createElement(
        RowExtrasContext.Provider,
        { value: rowExtras(s) },
        createElement(Row, { id: "notifications.ntfy_click_url", label: "Click", chips: ["This computer"] }, "x"),
      ),
    );
    expect(html.match(/This computer/g)).toHaveLength(1);
  });
});

describe("a kit row with an id of its own", () => {
  it("still carries its registry key, so it gets its chips, its ⋯ and search lands on it", async () => {
    const { SettingSwitchRow } = await import("../components/settings/rows");
    const s = schema({ "general.keep_awake": { changed: true } });
    const html = render(
      createElement(
        RowExtrasContext.Provider,
        { value: rowExtras(s) },
        createElement(SettingSwitchRow, { id: "health-keep-awake", group: "general", field: "keep_awake", label: "Keep awake" }),
      ),
    );
    expect(html).toContain('id="health-keep-awake"');
    expect(html).toContain('data-setting="general.keep_awake"');
    expect(html).toContain('data-key-menu="general.keep_awake"');
    expect(html).toContain(">changed<");
  });
});

describe("Copy key", () => {
  it("copies the key and nothing else, a secret's too", async () => {
    await copyKey("notifications.ntfy_token");
    expect(copied).toEqual(["notifications.ntfy_token"]);
    expect(toasts[0][0]).toBe("Copied notifications.ntfy_token");
  });
});

describe("Reset and Undo", () => {
  it("a settings.json entry: null (the default) and back", async () => {
    const d = def(THREE, "flights.schedule_usage_skip");
    await resetWithUndo([d], d.label, () => {});
    expect(calls).toEqual([["/api/settings", { flights: { schedule_usage_skip: null } }]]);
    const [msg, opts] = toasts[0];
    expect(msg).toBe("Skip when usage is over is back to its default");
    expect(opts?.action?.label).toBe("Undo");
    calls.length = 0;
    opts!.action!.onClick();
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toEqual([["/api/settings", { flights: { schedule_usage_skip: 60 } }]]);
  });

  it("Reset all: every row of the section, one Undo", async () => {
    const two = schema({ "ui.terminal_font_size": { value: 16, changed: true }, "ui.scroll_speed": { value: 9, changed: true } });
    const rows = changedGroups(two)[0].rows;
    await resetWithUndo(rows, "2 settings in Appearance", () => {});
    expect(rows.map((r) => r.id).sort()).toEqual(["ui.scroll_speed", "ui.terminal_font_size"]);
    expect(calls.map((c) => JSON.stringify(c)).sort()).toEqual([
      JSON.stringify(["/api/settings", { ui: { scroll_speed: null } }]),
      JSON.stringify(["/api/settings", { ui: { terminal_font_size: null } }]),
    ]);
    expect(toasts).toHaveLength(1);
    expect(toasts[0][0]).toBe("2 settings in Appearance are back to their defaults");
  });

  it("each store through its own writer, the default exactly", async () => {
    const s = schema({
      "ideas.weekly_limit": { value: 60, changed: true },
      "work.send_ask_first": { value: true, changed: true },
      "notifications.rule.needs_input": { value: false, changed: true },
    });
    await writeSetting(def(s, "ideas.weekly_limit"), null);
    await writeSetting(def(s, "work.send_ask_first"), null);
    await writeSetting(def(s, "notifications.rule.needs_input"), null);
    expect(calls).toEqual([
      ["/api/ideas/settings", { weekly_limit: 80 }],
      ["/api/router/settings", { ask_first: false }],
      ["/api/notify/rules/needs_input", { enabled: def(s, "notifications.rule.needs_input").default === true }],
    ]);
  });

  it("a browser entry: its key removed, or its field of a shared key", () => {
    const store: Record<string, string> = { "mindflock.notify.enabled": "1", cs_voice_desktop: JSON.stringify({ ptt: "hold", other: 1 }) };
    const kv = {
      getItem: (k: string) => store[k] ?? null,
      setItem: (k: string, v: string) => void (store[k] = v),
      removeItem: (k: string) => void delete store[k],
    };
    const s = schema();
    writeBrowser(def(s, "browser.desktop_alerts"), undefined, kv);
    expect(store["mindflock.notify.enabled"]).toBeUndefined();
    writeBrowser(def(s, "browser.mic_push_to_talk"), undefined, kv);
    expect(JSON.parse(store.cs_voice_desktop)).toEqual({ other: 1 });
    writeBrowser(def(s, "browser.desktop_alerts"), true, kv);
    expect(store["mindflock.notify.enabled"]).toBe("1");
  });

  it("never writes a secret or a value the environment sets", async () => {
    const s = schema();
    await expect(writeSetting(def(s, "notifications.ntfy_token"), null)).rejects.toThrow();
    await expect(writeSetting({ ...def(s, "engine.max_sessions"), set_by_env: true }, null)).rejects.toThrow();
    expect(calls).toEqual([]);
  });
});
