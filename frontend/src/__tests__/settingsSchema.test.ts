import { describe, expect, it } from "vitest";
import {
  changedSettings,
  defaultNote,
  readBrowserValue,
  SCOPE_WORDS,
  scopeChip,
  searchSchema,
  SEARCH_LIMIT,
  whereLine,
  withBrowserValues,
  type SettingDef,
  type SettingsSchema,
} from "../lib/settingsSchema";
import { TIPS_ON_KEY } from "../lib/featureTips";
import { VOICE_PREFS_KEY } from "../lib/voiceDesktop";

type FS = { readFileSync(p: string, enc: string): string };
async function read(rel: string): Promise<string> {
  const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
  return fs.readFileSync(new URL(rel, import.meta.url).pathname, "utf8");
}

/** The committed registry (scripts/gen_schemas.py) as the route serves it on
 * an empty store: every value unset, nothing changed. */
async function schema(): Promise<SettingsSchema> {
  const doc = JSON.parse(await read("../../../docs/schemas/settings.registry.json"));
  return {
    version: doc.version,
    groups: doc.groups,
    sections: doc.sections,
    settings: doc.settings.map((d: SettingDef) => ({
      ...d,
      value: d.storage === "localStorage" ? null : d.default,
      changed: d.storage === "localStorage" ? null : false,
      set_by_env: false,
    })),
    changed: 0,
  };
}

function kv(items: Record<string, string>) {
  return { getItem: (k: string) => (k in items ? items[k] : null) };
}

function def(s: SettingsSchema, id: string): SettingDef {
  const d = s.settings.find((x) => x.id === id);
  if (!d) throw new Error("no " + id);
  return d;
}

describe("settings registry, as the browser reads it", () => {
  it("has the twenty-one 1.0 sections plus projects, each with settings", async () => {
    const s = await schema();
    // Twenty, and Connections on its own page since newcomer judge 5.
    expect(s.sections.filter((x) => x.id !== "projects")).toHaveLength(21);
    for (const sec of s.sections) expect(s.settings.some((d) => d.section === sec.id)).toBe(true);
  });

  it("names browser keys the app really uses", async () => {
    const s = await schema();
    const keys = new Set(s.settings.filter((d) => d.storage === "localStorage").map((d) => d.storage_key));
    expect(keys.has(TIPS_ON_KEY)).toBe(true);
    expect(keys.has(VOICE_PREFS_KEY)).toBe(true);
    // Keys that are not exported: the literal must still be in its module.
    expect(await read("../lib/buttonWords.ts")).toContain('"mf-card-words"');
    expect(keys.has("mf-card-words")).toBe(true);
    expect(await read("../components/settings/screens/Notifications.tsx")).toContain('"mindflock.notify.enabled"');
    expect(keys.has("mindflock.notify.enabled")).toBe(true);
  });
});

describe("browser values", () => {
  it("reads text, flag and JSON-field storage, falling back to the default", async () => {
    const s = await schema();
    const words = def(s, "browser.card_words");
    const alerts = def(s, "browser.desktop_alerts");
    const ptt = def(s, "browser.mic_push_to_talk");
    expect(readBrowserValue(words, kv({}))).toBe("friendly");
    expect(readBrowserValue(words, kv({ "mf-card-words": "plain" }))).toBe("plain");
    expect(readBrowserValue(alerts, kv({ "mindflock.notify.enabled": "1" }))).toBe(true);
    expect(readBrowserValue(alerts, kv({ "mindflock.notify.enabled": "0" }))).toBe(false);
    expect(readBrowserValue(ptt, kv({ [VOICE_PREFS_KEY]: '{"ptt":"hold"}' }))).toBe("hold");
    expect(readBrowserValue(ptt, kv({ [VOICE_PREFS_KEY]: "not json" }))).toBe("toggle");
    expect(readBrowserValue(ptt, null)).toBe("toggle");
  });

  it("fills browser entries in and counts them as changed", async () => {
    const s = await schema();
    const filled = withBrowserValues(s, kv({ "mf-card-words": "casual", [TIPS_ON_KEY]: "true" }));
    expect(def(filled, "browser.card_words")).toMatchObject({ value: "casual", changed: true });
    // Saved, but equal to the default: not changed.
    expect(def(filled, "browser.feature_tips")).toMatchObject({ value: true, changed: false });
    expect(filled.changed).toBe(1);
    expect(changedSettings(filled).map((d) => d.id)).toEqual(["browser.card_words"]);
    // The input is left as it was.
    expect(def(s, "browser.card_words").value).toBeNull();
  });
});

describe("chips and lines", () => {
  it("puts a scope chip only where a row differs from its section", async () => {
    const s = await schema();
    const general = s.sections.find((x) => x.id === "general")!;
    const words = def(s, "browser.card_words");
    expect(general.norm).not.toBe("browser");
    expect(scopeChip(s, words)).toBe(SCOPE_WORDS.browser);
    const local = s.settings.find((d) => d.section === "general" && d.scope === general.norm)!;
    expect(scopeChip(s, local)).toBeNull();
    expect(scopeChip(s, local, true)).toBe(SCOPE_WORDS[general.norm]);
  });

  it("says Section · Card · More options", async () => {
    const s = await schema();
    const folded = s.settings.find((d) => d.fold)!;
    expect(whereLine(s, folded).endsWith(" · More options")).toBe(true);
    expect(whereLine(s, def(s, "general.session_search"))).toBe("General · Sessions");
  });

  it("adds a default note to a number only when the help lacks one", async () => {
    const s = await schema();
    expect(defaultNote(def(s, "general.long_command_minutes"))).toBe("");
    expect(defaultNote(def(s, "browser.card_words"))).toBe("");
  });
});

describe("search", () => {
  it("finds rows by alias, including ones edited elsewhere", async () => {
    const s = await schema();
    const ids = (q: string) => searchSchema(s, q).hits.map((h) => h.def.id);
    expect(ids("yolo")).toContain("engine.skip_permissions");
    expect(ids("ntfy")).toContain("notifications.ntfy_topic");
    expect(ids("worktree")).toContain("engine.mode");
    expect(ids("IDE")).toContain("platform.ide_command");
    expect(ids("budget")).toContain("general.session_budget_usd");
    // Incoming's ticket sources and the keyboard editor are searchable too.
    expect(ids("jira")).toContain("ticketing.sources");
    expect(ids("rebind")).toContain("prefs.keymap");
  });

  it("ranks a label prefix first and marks the label match", async () => {
    const s = await schema();
    const { hits } = searchSchema(s, "  KEEP ");
    expect(hits[0].def.label.toLowerCase().startsWith("keep")).toBe(true);
    expect(hits[0].labelMatch).toEqual([0, 4]);
  });

  it("caps the list and still counts every match", async () => {
    const s = await schema();
    const all = searchSchema(s, "a", 1000);
    expect(all.total).toBeGreaterThan(SEARCH_LIMIT);
    const capped = searchSchema(s, "a");
    expect(capped.hits).toHaveLength(SEARCH_LIMIT);
    expect(capped.total).toBe(all.total);
    expect(searchSchema(s, "   ").total).toBe(0);
  });
});
