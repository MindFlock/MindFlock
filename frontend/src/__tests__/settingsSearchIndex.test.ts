/** Settings search that lands on the exact row (T-062, SPEC §9.2).
 *
 * Pinned here:
 *  - "yolo" finds "Ask before it acts" first; Enter lands on it with the row
 *    tinted for 3 s;
 *  - "ntfy topic" opens Notifications › Your phone (its drill-in) with the
 *    topic field focused;
 *  - ranking: section > label > help > aliases; one hit per place;
 *  - a setting is found by its old 0.24 name and its settings.json key;
 *    a secret never by its value, and no hit carries a value;
 *  - the index covers Incoming's sources, New's defaults, Layout and
 *    Keyboard (every registry row), and feeds the top box;
 *  - results carry where the value lives ("All computers"). */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SettingDef, SettingsSchema } from "../lib/settingsSchema";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));

const S = await import("../lib/settingsSearch");
const { liveSections } = await import("../components/settings/SettingsDialog");
const { LANDED_MS } = await import("../components/ui/Card");
const { useUi } = await import("../state/store");

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const DOC = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));

function schema(patch: Record<string, Partial<SettingDef>> = {}): SettingsSchema {
  return {
    version: DOC.version,
    groups: DOC.groups,
    sections: DOC.sections,
    settings: DOC.settings.map((d: SettingDef) => ({ ...d, value: d.default, changed: false, set_by_env: false, ...(patch[d.id] || {}) })),
    changed: 0,
  };
}
const SCHEMA = schema();
const SECTIONS = liveSections();
const search = (q: string, s: SettingsSchema = SCHEMA) => S.searchIndex(q, s, { sections: SECTIONS }).hits;

describe("the two lines of the ticket", () => {
  it("'yolo' finds 'Ask before it acts' first, on its row", () => {
    const [top] = search("yolo");
    expect(top).toMatchObject({ title: "Ask before it acts", open: "coding", row: "agents-ask-before-acting" });
  });

  it("'ntfy topic' is Notifications › Your phone's topic row, in the phone drill-in", () => {
    const [top] = search("ntfy topic");
    expect(top).toMatchObject({ kind: "setting", row: "notifications.ntfy_topic", open: "notifications", card: "Your phone" });
    expect(S.drillOf(top.open, top.card)).toBe("phone");
    const notif = code("components/settings/screens/Notifications.tsx");
    // The row carries its key, and its first control is the topic field.
    expect(notif).toMatch(/<Row id="ntfy-topic-row" setting="notifications\.ntfy_topic"[^>]*>\s*<Field\s+id="ntfy-topic"/);
    // The drill-in opens on search's event.
    expect(notif).toMatch(/document\.addEventListener\(DRILL_EVENT, onDrill\)/);
    expect(notif).toContain('const target = to === "phone" ? to : rule ?');
    // A rule's row opens the group that holds it.
    expect(notif).toContain("groupsRef.current?.find((g) => g.rules.some((r) => r.id === rule))?.id");
  });
});

describe("ranking", () => {
  it("section > label > help > aliases, best first", () => {
    const hits = search("notifications");
    expect(hits[0]).toMatchObject({ kind: "section", open: "notifications" });
    for (let i = 1; i < hits.length; i++) expect(hits[i].score).toBeGreaterThanOrEqual(hits[i - 1].score);
    const tiers = (q: string) => search(q).map((h) => Math.floor(h.score / 10));
    const t = tiers("theme");
    expect(t).toEqual([...t].sort((a, b) => a - b));
  });

  it("a label beats help, help beats an alias", () => {
    const s = schema();
    const mk = (id: string, label: string, help: string, aliases: string[]) => ({ ...s.settings[0], id, label, help, aliases, section: "general", card: "x" });
    const tiny: SettingsSchema = { ...s, settings: [mk("a.alias", "One", "Nothing here", ["zebrafish"]), mk("b.help", "Two", "About zebrafish", []), mk("c.label", "Zebrafish", "", [])] };
    expect(S.searchIndex("zebrafish", tiny, { sections: [] }).hits.map((h) => h.row)).toEqual(["c.label", "b.help", "a.alias"]);
  });

  it("one hit per place: a curated entry that lands on a registry row is that row", () => {
    const hits = search("copy the repo");
    expect(hits.filter((h) => h.key === "setting:engine.mode")).toHaveLength(1);
  });

  it("the match is marked in the title", () => {
    const h = search("topic").find((x) => x.row === "notifications.ntfy_topic")!;
    expect(h.title.slice(...h.mark!)).toBe("Topic");
  });
});

describe("what it finds by", () => {
  it("an old 0.24 name and the settings.json key", () => {
    expect(search("ticket sessions in mindflock")[0].row).toBe("engine.enabled");
    expect(search("ntfy_topic")[0].row).toBe("notifications.ntfy_topic");
    expect(search("notifications.ntfy_topic")[0].row).toBe("notifications.ntfy_topic");
  });

  it("never a secret's value, and no hit holds a value", () => {
    const s = schema({ "notifications.ntfy_token": { value: "hunter2-zz9", changed: true } });
    expect(search("hunter2-zz9", s)).toEqual([]);
    expect(search("ntfy token", s)[0].row).toBe("notifications.ntfy_token");
    expect(JSON.stringify(search("ntfy", s))).not.toContain("hunter2");
  });

  it("every registry row, Incoming's sources, New's defaults, Layout and Keyboard included", () => {
    const surfaces = new Set<string>();
    for (const d of SCHEMA.settings) {
      const hits = S.searchIndex(d.label, SCHEMA, { sections: SECTIONS, limit: 500 }).hits;
      expect(hits.some((h) => h.key === "setting:" + d.id), d.id).toBe(true);
      surfaces.add(d.editor_surface);
    }
    expect([...surfaces]).toEqual(expect.arrayContaining(["incoming", "layout", "keyboard", "project"]));
  });

  it("before the registry is read, the sections and curated entries still match", () => {
    expect(S.searchIndex("yolo", null, { sections: SECTIONS }).hits[0].title).toBe("Ask before it acts");
  });
});

describe("chips", () => {
  it("a synced row says All computers in the results", () => {
    expect(search("terminal font size").find((h) => h.row === "ui.terminal_font_size")?.chips).toEqual(["All computers"]);
  });
});

describe("the top box", () => {
  it("reads the same index, each row landing on its place", () => {
    // Its old words ("ntfy topic", its label before 1.0) still find it first.
    const rows = S.settingsIndexActions("ntfy topic", SCHEMA);
    expect(rows[0].label).toBe("Settings → Notifications → Topic");
    // Its label's own word is a strong hit.
    const byLabel = S.settingsIndexActions("topic", SCHEMA);
    expect(byLabel[0].label).toBe("Settings → Notifications → Topic");
    expect(byLabel[0].strong).toBe(true);
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain("settingsIndexActions(q, settingsSchema).slice(0, SETTINGS_MAX)");
    expect(box).toContain("useSettingsIndexSchema(open && text.trim().length >= 2)");
  });
});

describe("Settings' box", () => {
  it("searches the index, preselects the first hit and lands on a pick", () => {
    const box = code("components/settings/SettingsSearch.tsx");
    expect(box).toContain("searchIndex(query, schema, { limit: SEARCH_LIMIT, sections })");
    expect(box).toContain("const [cursor, setCursor] = useState(0);");
    expect(box).toContain("aria-selected={i === cursor}");
    expect(box).toMatch(/onPick\(openTarget\(h\.open\)\);\s*landOnHit\(h\);/);
    expect(code("components/settings/SettingsNav.tsx")).toContain("<SettingsSearch onPick={onSearchPick} schema={schema} />");
  });
});

/** A DOM stand-in: rows by id or data-setting, each with one control. */
function fakeDom(rows: Record<string, { setting?: string }>) {
  const drawn = new Set<string>();
  const events: string[] = [];
  const els = new Map<string, { classes: Set<string>; focused: boolean }>();
  const make = (id: string) => {
    const st = { classes: new Set<string>(), focused: false };
    els.set(id, st);
    return {
      id,
      dataset: {} as Record<string, string>,
      classList: { add: (c: string) => st.classes.add(c), remove: (c: string) => st.classes.delete(c) },
      scrollIntoView: () => {},
      querySelector: () => ({ focus: () => (st.focused = true) }),
    };
  };
  const nodes = new Map(Object.keys(rows).map((id) => [id, make(id)]));
  const g = globalThis as Record<string, unknown>;
  g.document = {
    getElementById: (id: string) => (drawn.has(id) ? nodes.get(id) : null) ?? null,
    querySelector: (sel: string) => {
      const m = /data-setting="([^"]+)"/.exec(sel);
      const id = m && Object.keys(rows).find((r) => rows[r].setting === m[1]);
      return id && drawn.has(id) ? nodes.get(id) : null;
    },
    dispatchEvent: (e: { type: string; detail?: { drill?: string } }) => {
      events.push(e.type + (e.detail?.drill ? ":" + e.detail.drill : ""));
      return true;
    },
  };
  g.CustomEvent = class {
    constructor(
      public type: string,
      init?: { detail?: unknown },
    ) {
      Object.assign(this, init);
    }
  };
  return { draw: (id: string) => drawn.add(id), events, els };
}

describe("landing", () => {
  const saved = { document: (globalThis as Record<string, unknown>).document, CustomEvent: (globalThis as Record<string, unknown>).CustomEvent };
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    Object.assign(globalThis, saved);
    useUi.setState({ openDialog: null, dialogTarget: null } as never);
  });

  it("'ntfy topic': Notifications, the phone drill-in, the topic field focused, tinted 3 s", async () => {
    const dom = fakeDom({ "ntfy-topic-row": { setting: "notifications.ntfy_topic" } });
    S.landOnHit(search("ntfy topic")[0]);
    expect(useUi.getState()).toMatchObject({ openDialog: "settings", dialogTarget: "notifications" });
    await vi.advanceTimersByTimeAsync(100);
    expect(dom.events).toContain("mf-settings-drill:phone");
    dom.draw("ntfy-topic-row"); // the drill-in opened and drew it
    await vi.advanceTimersByTimeAsync(100);
    const row = dom.els.get("ntfy-topic-row")!;
    expect(row.classes.has("is-landed")).toBe(true);
    expect(row.focused).toBe(true);
    await vi.advanceTimersByTimeAsync(LANDED_MS);
    expect(row.classes.has("is-landed")).toBe(false);
    expect(LANDED_MS).toBe(3000);
  });

  it("'yolo': Agents, on Ask before it acts, tinted", async () => {
    const dom = fakeDom({ "agents-ask-before-acting": {} });
    dom.draw("agents-ask-before-acting");
    S.landOnHit(search("yolo")[0]);
    expect(useUi.getState().dialogTarget).toBe("coding");
    await vi.advanceTimersByTimeAsync(50);
    expect(dom.els.get("agents-ask-before-acting")!.classes.has("is-landed")).toBe(true);
  });
});
