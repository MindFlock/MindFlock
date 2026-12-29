/** Settings search finds every row by its own words (judge 6 daily 4:
 * "take sessions", "runs short" and a computer's name found nothing). Two
 * walks: every registry row (docs/schemas/settings.registry.json) by its
 * label, and every row a screen draws itself (`<Row id="…" label="…">`) by
 * its label, landing on that row. */
import { describe, expect, it, vi } from "vitest";
import { SRC } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));

const { searchIndex } = await import("../lib/settingsSearch");
const { queryClient } = await import("../state/queries");
import type { SettingsSchema } from "../lib/settingsSchema";

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const registry = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));
const schema = { version: 1, groups: registry.groups, sections: registry.sections, settings: registry.settings, changed: 0 } as unknown as SettingsSchema;
const everySection = registry.sections.map((s: { id: string; label: string }) => ({ id: s.id, label: s.label }));
const find = (q: string) => searchIndex(q, schema, { sections: everySection, computers: [] }).hits;

/** The rows a settings screen draws itself, with a literal id and label. */
function drawnRows(): { file: string; id: string; label: string }[] {
  const out: { file: string; id: string; label: string }[] = [];
  for (const [file, src] of Object.entries(SRC)) {
    if (!file.startsWith("components/settings/") || !file.endsWith(".tsx")) continue;
    for (const m of src.matchAll(/<Row\b([^>]*?)(?:\/>|>)/gs)) {
      const attrs = m[1];
      const id = /\bid="([\w.-]+)"/.exec(attrs)?.[1];
      const label = /\blabel=(?:"([^"]+)"|\{<Step n=\{\d+\} label="([^"]+)")/.exec(attrs);
      if (id && label) out.push({ file: file.slice("components/settings/".length), id, label: label[1] || label[2] });
    }
  }
  return out;
}

/** Rows that are no setting to find: a status line, a sub-line of another
 * row, a hint, or a row on one project's own page (Projects › <repo>, found
 * by the project's name). Each with why. */
const NOT_A_SETTING: Readonly<Record<string, string>> = {
  "devices-restart-row": "a status line: Restart to apply, after a change",
  "devices-intro": "a status line: None yet, before a computer is added",
  "mobile-pairing-error": "an error line",
  "mobile-phones-none": "a status line: None yet",
  "phone-push-none": "a status line: No iPhone paired yet",
  "wr-interval-row": "the second half of Keep usage windows warm (Or every …), found with it",
  "coding-fair-share-pointer": "a pointer to Health › Make room for new work, which is found",
  "prov-toml-hint": "a hint under the custom agent form",
  "ntfy-row": "the head of Notifications › Your phone, found as Phone alerts",
  "ntfy-test-row": "a button inside Notifications › Your phone",
  "project-carry": "one project's own page",
  "project-base": "one project's own page",
  "repository.repo_branches": "one project's own page",
  "project-pr-base": "one project's own page",
  "project-incoming-defaults": "one project's own page",
  "project-worktree-deps": "one project's own page",
  "project-verify-on": "one project's own page",
  "project-production-answer": "one project's own page",
};

describe("settings search finds every row by its own words", () => {
  it("every registry row, by its label", () => {
    const missed = registry.settings
      .filter((d: { label: string }) => d.label.trim().length >= 2)
      .filter((d: { id: string; label: string }) => !find(d.label).some((h) => h.key === "setting:" + d.id))
      .map((d: { id: string; label: string }) => d.id + " “" + d.label + "”");
    expect(missed).toEqual([]);
  });

  it("every row a screen draws itself, by its label, landing on that row", () => {
    const rows = drawnRows();
    expect(rows.length).toBeGreaterThan(20);
    // Found: a hit lands on the row, or is called what the row says (a
    // registry row the screen draws with its own id).
    const found = (r: { id: string; label: string }) =>
      find(r.label).some((h) => h.row === r.id || h.anchor === "#" + r.id || h.title.toLowerCase() === r.label.toLowerCase());
    const missed = rows.filter((r) => !NOT_A_SETTING[r.id] && !found(r)).map((r) => r.file + " #" + r.id + " “" + r.label + "”");
    expect(missed).toEqual([]);
    // An exception that is found after all, or names no row, goes.
    const ids = new Set(rows.map((r) => r.id));
    expect(Object.keys(NOT_A_SETTING).filter((id) => !ids.has(id) || (rows.filter((r) => r.id === id).every(found)))).toEqual([]);
  });

  it("When this computer runs short: take sessions, move sessions, runs short", () => {
    const top = (q: string) => find(q).slice(0, 3).map((h) => h.path);
    expect(top("take sessions")).toContain("Your computers → Move them to");
    expect(top("Move sessions")).toContain("Your computers → Move sessions to another computer");
    expect(top("runs short")[0]).toBe("Your computers → When this computer runs short");
    expect(top("put idle sessions to sleep")).toContain("Your computers → Put idle sessions to sleep");
    expect(top("coming back")).toContain("Your computers → Coming back");
  });

  it("a computer's name finds the row that says whether it takes sessions", () => {
    queryClient.setQueryData(["devices"], {
      self: { device: "laptop", host: "laptop.local" },
      devices: [
        { device: "laptop", host: "laptop.local" },
        { device: "mac-mini", host: "ethans-mac-mini.local" },
      ],
    });
    const hits = searchIndex("mac-mini", schema, { sections: everySection }).hits;
    expect(hits[0]).toMatchObject({ path: "Your computers → Move them to", row: "memory-low-targets", open: "devices" });
    expect(hits[0].sub).toBe("mac-mini · Which of your computers take sessions when this one runs short");
    expect(searchIndex("laptop", schema, { sections: everySection }).hits.some((h) => h.path === "Your computers → Move them to")).toBe(false);
  });
});
