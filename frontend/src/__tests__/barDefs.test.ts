import { describe, it, expect } from "vitest";
import {
  SIDEBAR_BARS,
  DEFAULT_VISIBLE_BARS,
  DEFAULT_SECTION_ORDER,
  EXT_BAR_PREFIX,
  SESSIONS_KEY,
  defaultHiddenBars,
  orderedSections,
  orderedBars,
  setExtBarDefaults,
} from "../components/sidebar/barDefs";

describe("defaultHiddenBars", () => {
  it("hides every bar that is not one of the essentials", () => {
    const hidden = defaultHiddenBars();
    // SPEC §5.2 / OD-22: the Tools bars start off for a new install; the
    // rail's To-do bar too (pass-1 M16): the top bar's To-do is the one way in.
    expect(hidden).toEqual(["ingestion", "pr-review", "issue-handling", "assistant", "hub", "prompts", "ext:todo"]);
    // The essentials are never hidden.
    for (const key of DEFAULT_VISIBLE_BARS) expect(hidden).not.toContain(key);
    // Every built-in bar is accounted for as either visible or hidden.
    const builtIn = hidden.filter((k) => !k.startsWith("ext:"));
    expect(builtIn.length + DEFAULT_VISIBLE_BARS.length).toBe(SIDEBAR_BARS.length);
  });

  it("starts every installed extension bar off too", () => {
    expect(setExtBarDefaults(["ext:dbclient", "ext:workflow"])).toBe(true);
    expect(setExtBarDefaults(["ext:workflow", "ext:dbclient"])).toBe(false); // same set
    expect(defaultHiddenBars()).toEqual(expect.arrayContaining(["ext:dbclient", "ext:workflow", "ext:todo"]));
    setExtBarDefaults([]);
    expect(defaultHiddenBars()).not.toContain("ext:dbclient");
  });
});

describe("SIDEBAR_BARS labels", () => {
  it("names each automation bar after the Intake tab it opens", () => {
    const label = (key: string) => SIDEBAR_BARS.find((b) => b.key === key)?.label;
    expect(label("ingestion")).toBe("Tickets");
    expect(label("pr-review")).toBe("GitHub PRs");
    expect(label("issue-handling")).toBe("GitHub issues");
    // The rest keep their names.
    expect(label("usage")).toBe("Usage");
    // Verify is a stop on the route now, not a bar.
    expect(label("verify")).toBeUndefined();
    expect(label("assistant")).toBe("Assistant");
    expect(label("hub")).toBe("Shared files");
    expect(label("prompts")).toBe("Prompts");
  });

  it("keeps the 1.0 out-of-the-box set: Usage and Memory (the Tools bars start off, OD-22)", () => {
    expect(DEFAULT_VISIBLE_BARS).toEqual(["usage", "memory"]);
  });
});

describe("orderedSections", () => {
  it("returns the full default order for an empty saved order", () => {
    expect(orderedSections([])).toEqual(DEFAULT_SECTION_ORDER);
  });
  it("honors the saved order, then appends the sections it omitted", () => {
    expect(orderedSections([SESSIONS_KEY, "usage"])).toEqual([
      // A late bar (Prompts) the save never saw lands just above the sessions.
      "prompts",
      "sessions",
      "usage",
      "memory",
      "ingestion",
      "pr-review",
      "issue-handling",
      "assistant",
      // Shared files follows the Assistant (FOLLOWS) when the save never named it.
      "hub",
    ]);
  });
  it("drops the retired Verify bar from a saved order", () => {
    expect(orderedSections(["verify", "assistant"])).not.toContain("verify");
    expect(orderedBars(["verify", SESSIONS_KEY]).map((b) => b.key)).not.toContain("verify");
  });
  it("drops unknown keys from the saved order", () => {
    expect(orderedSections(["bogus", "assistant"])).toEqual([
      "assistant",
      "hub",
      "usage",
      "memory",
      "ingestion",
      "pr-review",
      "issue-handling",
      "prompts",
      "sessions",
    ]);
  });
  it("puts a late bar the saved order never mentioned right above the sessions", () => {
    // A save from before Prompts existed: bars, sessions, nothing below.
    const save = ["usage", "ingestion", "assistant", SESSIONS_KEY];
    const out = orderedSections(save);
    expect(out.indexOf("prompts")).toBe(out.indexOf(SESSIONS_KEY) - 1);
    // Once the order mentions it, its saved place wins.
    expect(orderedSections([SESSIONS_KEY, "prompts", "usage"]).slice(0, 2)).toEqual([SESSIONS_KEY, "prompts"]);
  });
  it("puts Memory right after Usage in a saved order that never mentioned it", () => {
    // A save from before Memory existed, Usage dragged under the sessions.
    const out = orderedSections(["ingestion", SESSIONS_KEY, "usage", "assistant"]);
    expect(out.indexOf("memory")).toBe(out.indexOf("usage") + 1);
    // Once the order mentions it, its saved place wins.
    const saved = orderedSections(["memory", "ingestion", SESSIONS_KEY, "usage"]);
    expect(saved[0]).toBe("memory");
    expect(saved.filter((k) => k === "memory")).toHaveLength(1);
  });
  it("puts Shared files right under the To-do bar, else under the Assistant", () => {
    const TODO = EXT_BAR_PREFIX + "todo";
    const DB = EXT_BAR_PREFIX + "dbclient";
    // A fresh user with the To-do extension: Assistant, To-do, Shared files.
    const fresh = orderedSections([], [TODO, DB]);
    expect(fresh.indexOf("hub")).toBe(fresh.indexOf(TODO) + 1);
    // A saved order from before Shared files was a row, To-do dragged to the top.
    const saved = orderedSections([TODO, "usage", "assistant", SESSIONS_KEY], [TODO]);
    expect(saved.slice(0, 2)).toEqual([TODO, "hub"]);
    // To-do switched off: under the Assistant, wherever it was dragged.
    const noTodo = orderedSections([SESSIONS_KEY, "assistant", "usage"]);
    expect(noTodo.indexOf("hub")).toBe(noTodo.indexOf("assistant") + 1);
    // Once the order names it, its saved place wins.
    const placed = orderedSections(["hub", TODO, SESSIONS_KEY], [TODO]);
    expect(placed[0]).toBe("hub");
    expect(placed.filter((k) => k === "hub")).toHaveLength(1);
  });
  it("dedupes repeated keys, keeping the first occurrence", () => {
    expect(orderedSections(["usage", "usage"])).toEqual(DEFAULT_SECTION_ORDER);
  });
  it("always includes the sessions anchor even for an order that predates it", () => {
    const legacy = SIDEBAR_BARS.map((b) => b.key); // bars only, no sessions
    const out = orderedSections(legacy);
    expect(out).toContain(SESSIONS_KEY);
    // The anchor lands after the known bars it did not mention.
    expect(out[out.length - 1]).toBe(SESSIONS_KEY);
  });
});

/** Extension bars ("ext:" + id) are extra keys the resolvers accept alongside
 * the built-ins. The rule that matters: one the saved order has never seen is
 * inserted immediately BEFORE the sessions anchor, never tail-appended like a
 * missing built-in — a user with a years-old saved order must find a freshly
 * installed extension's bar just above the session list, not below it. */
describe("orderedSections with extension bars", () => {
  const DB = EXT_BAR_PREFIX + "dbclient";
  const OTHER = EXT_BAR_PREFIX + "other";

  it("leaves the built-in resolution untouched when no extras are given", () => {
    expect(orderedSections([])).toEqual(orderedSections([], []));
  });
  it("inserts a never-seen extension bar right before the sessions anchor", () => {
    const out = orderedSections([], [DB]);
    expect(out).toEqual([...SIDEBAR_BARS.map((b) => b.key), DB, SESSIONS_KEY]);
  });
  it("inserts before the anchor even when the saved order moved sessions to the top", () => {
    const out = orderedSections([SESSIONS_KEY, "usage"], [DB]);
    // Missing built-ins still tail-append (existing behaviour); the extra lands
    // just above the anchor, which here is the first slot.
    expect(out).toEqual([
      "prompts",
      DB,
      "sessions",
      "usage",
      "memory",
      "ingestion",
      "pr-review",
      "issue-handling",
      "assistant",
      "hub",
    ]);
  });
  it("keeps the saved place of an extension bar the order already mentions", () => {
    const out = orderedSections([DB, "usage", "prompts", SESSIONS_KEY], [DB]);
    expect(out.slice(0, 5)).toEqual([DB, "usage", "memory", "prompts", SESSIONS_KEY]);
    // It is not inserted a second time.
    expect(out.filter((k) => k === DB)).toHaveLength(1);
  });
  it("inserts several missing extras together, in the given order", () => {
    const out = orderedSections(["usage", SESSIONS_KEY, "assistant"], [DB, OTHER]);
    expect(out.indexOf(DB)).toBe(out.indexOf(SESSIONS_KEY) - 2);
    expect(out.indexOf(OTHER)).toBe(out.indexOf(SESSIONS_KEY) - 1);
  });
  it("drops an extension bar the saved order mentions once its extension is gone", () => {
    // Uninstalled (or disabled) extension: its key is no longer an extra, so it
    // is unknown and dropped like any other stale key.
    expect(orderedSections([DB, "usage"])).not.toContain(DB);
    expect(orderedSections([DB, "usage"], [OTHER])).not.toContain(DB);
  });
  it("dedupes a repeated extra key", () => {
    const out = orderedSections([], [DB, DB]);
    expect(out.filter((k) => k === DB)).toHaveLength(1);
  });
});

describe("orderedBars", () => {
  it("returns the bar defs in section order, without the sessions anchor", () => {
    const bars = orderedBars([]);
    expect(bars.map((b) => b.key)).toEqual(SIDEBAR_BARS.map((b) => b.key));
    expect(bars.every((b) => b.key !== SESSIONS_KEY)).toBe(true);
  });
  it("mirrors a reordered section list, still dropping sessions", () => {
    const bars = orderedBars([SESSIONS_KEY, "assistant", "usage"]);
    expect(bars.map((b) => b.key)).toEqual([
      "prompts",
      "assistant",
      "hub",
      "usage",
      "memory",
      "ingestion",
      "pr-review",
      "issue-handling",
    ]);
  });
  it("carries extension bar defs (key + label) through, in resolved order", () => {
    const db = { key: EXT_BAR_PREFIX + "dbclient", label: "Database" };
    const bars = orderedBars([], [db]);
    // Fresh order: built-ins, then the extra (which sat just above sessions).
    expect(bars[bars.length - 1]).toEqual(db);
    expect(bars.every((b) => b.key !== SESSIONS_KEY)).toBe(true);
    // A saved order that already places the extension bar is honoured.
    const saved = orderedBars([db.key, "usage", SESSIONS_KEY], [db]);
    expect(saved.slice(0, 2)).toEqual([db, { key: "usage", label: "Usage" }]);
  });
  it("drops a saved extension key that has no def any more", () => {
    const bars = orderedBars([EXT_BAR_PREFIX + "gone", "usage"], []);
    expect(bars.map((b) => b.key)).toEqual(SIDEBAR_BARS.map((b) => b.key));
  });
});
