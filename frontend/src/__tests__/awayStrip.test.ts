/** While you were away (T-183, SPEC §6.4.1): the four numbers are the rows
 * each lists, the address of each filter, the words, the line on
 * Terminals' lower bar, and that only the person's own input counts. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), apiText: vi.fn(), instApi: vi.fn() }));

import {
  AWAY_FILTERS,
  AWAY_HASH,
  awayCount,
  awayHash,
  awayRows,
  awayViewHash,
  awayWhen,
  filterWords,
  isPersonInput,
  HERE_EVERY_MS,
  listLead,
  parseAway,
  parseAwayHash,
  setAwayFilter,
  sinceClock,
  spanWords,
} from "../components/decisions/AwayStrip";
import { landedViewHash, parseViewHash, viewHash } from "../lib/surfaceHash";
import { barItems, itemInContext } from "../components/bars/registry";

const T0 = 1_800_000_000;
const H = 3600;
const row = (card: string, session: string, at = T0 + H) => ({ card, session, subject: session, short: "Ready to review", glyph: "k-review", at });
const BODY = {
  away: true,
  id: String(T0),
  start: T0,
  end: T0 + 18 * H + 20 * 60,
  back: true,
  finished: { count: 2, rows: [row("c5", "done-a"), row("", "merged-1")] },
  stopped: { count: 1, rows: [row("c4", "broke-away")] },
  need: { count: 12, oldest: T0 - 9 * H },
  running: { count: 3, rows: [row("", "busy-1", 0), row("", "busy-2", 0), row("", "busy-3", 0)] },
};

describe("the numbers", () => {
  it("are read from the server and each is the length of the rows it lists", () => {
    const a = parseAway(BODY)!;
    expect(a.id).toBe(String(T0));
    for (const f of ["finished", "stopped", "running"] as const) expect(awayCount(a, f)).toBe(awayRows(a, f).length);
    expect([awayCount(a, "finished"), awayCount(a, "stopped"), awayCount(a, "need"), awayCount(a, "running")]).toEqual([2, 1, 12, 3]);
    // Need you is THE one count: the page's own when it has it.
    expect(awayCount(a, "need", 11)).toBe(11);
    expect(awayRows(a, "need")).toEqual([]);
  });

  it("a count the server says that its rows do not hold is never shown", () => {
    const a = parseAway({ ...BODY, stopped: { count: 5, rows: [row("c4", "x")] } })!;
    expect(awayCount(a, "stopped")).toBe(1);
  });

  it("no absence, or nothing changed, is no strip", () => {
    expect(parseAway({ away: false })).toBeNull();
    expect(parseAway(null)).toBeNull();
    expect(parseAway({ away: true })).toBeNull();
  });

  it("are in the strip's order", () => {
    expect(AWAY_FILTERS).toEqual(["finished", "stopped", "need", "running"]);
  });
});

describe("the words", () => {
  it("say how long and since when", () => {
    expect(spanWords(18 * H + 20 * 60)).toBe("18 h 20 min");
    expect(spanWords(45 * 60)).toBe("45 min");
    expect(spanWords(2 * H)).toBe("2 h");
    expect(spanWords(51 * H)).toBe("2 d 3 h");
    const now = new Date(2026, 11, 25, 12, 30).getTime() / 1000;
    expect(sinceClock(new Date(2026, 11, 24, 18, 10).getTime() / 1000, now)).toBe("6:10 pm yesterday");
    expect(sinceClock(new Date(2026, 11, 25, 9, 5).getTime() / 1000, now)).toBe("9:05 am");
    expect(awayWhen({ start: now - 18 * H - 20 * 60, end: now }, now)).toMatch(/^18 h 20 min, since \d+:\d\d [ap]m/);
  });

  it("name each button the way the spec does", () => {
    const a = parseAway(BODY)!;
    const now = (T0 + 18 * H) * 1000;
    expect(filterWords("finished", a, now)).toBe("finished");
    expect(filterWords("stopped", a, now)).toBe("stopped or failed");
    expect(filterWords("need", a, now)).toBe("need you · oldest 1 d");
    expect(filterWords("need", { ...a, need: { count: 3, oldest: T0 + 9 * H } }, now)).toBe("need you · oldest 9 h");
    expect(filterWords("running", a, now)).toBe("still running");
    expect(listLead("running", 3)).toBe("These 3 are still working. Nothing to answer.");
  });
});

describe("the address", () => {
  it("is #needs-you/away/<filter>, need you the bare one", () => {
    expect(awayHash("need")).toBe(AWAY_HASH);
    expect(awayHash("stopped")).toBe("#needs-you/away/stopped");
    expect(parseAwayHash("#needs-you/away")).toBe("need");
    expect(parseAwayHash("#needs-you/away/finished")).toBe("finished");
    expect(parseAwayHash("#needs-you/away/failed")).toBe("stopped");
    expect(parseAwayHash("#needs-you/away/nope")).toBe("need");
    expect(parseAwayHash("#needs-you/my-session")).toBeNull();
  });

  it("lands Needs you on that filter, and says it while it shows", () => {
    const v = parseViewHash("#needs-you/away/running");
    expect(v).toEqual({ view: "decisions", focus: "", away: "running" });
    expect(landedViewHash(v!, "#needs-you")).toBe("#needs-you/away/running");
    // A session's own card address is untouched.
    expect(parseViewHash("#needs-you/api-auth")).toEqual({ view: "decisions", focus: "api-auth" });
    const s = { view: "decisions" as const, skyMode: "all" as never, focused: null };
    setAwayFilter("finished");
    expect(awayViewHash()).toBe("#needs-you/away/finished");
    expect(viewHash(s)).toBe("#needs-you/away/finished");
    setAwayFilter(null);
    expect(viewHash(s)).toBe("#needs-you");
  });
});

describe("the line on Terminals", () => {
  it("sits in the lower bar's middle on Terminals only, and folds to short words, never away or into a menu", () => {
    const it_ = barItems("lower").find((i) => i.id === "lower.terminals.away")!;
    expect(it_).toBeTruthy();
    expect(it_).toMatchObject({ bar: "lower", zone: "middle", view: "terminals", foldAs: { to: "short" } });
    expect(itemInContext(it_, { view: "terminals", session: null })).toBe(true);
    expect(itemInContext(it_, { view: "needs-you", session: null })).toBe(false);
    expect(itemInContext(it_, { view: "routes", session: null })).toBe(false);
  });

  it("gives way to the selection bar, and opens nothing by itself", () => {
    const src = code("components/decisions/AwayStrip.tsx");
    expect(src).toContain("if (!a || selecting) return null;");
    // Only a click opens Needs you: openAway is called from onClick alone.
    const calls = src.split("\n").filter((l) => l.includes("openAway(") && !l.includes("export function openAway"));
    expect(calls.length).toBeGreaterThan(0);
    for (const l of calls) expect(l).toMatch(/onClick/);
  });
});

describe("only the person's own input counts", () => {
  it("a trusted event counts, at most once a minute; a synthetic one never", () => {
    expect(isPersonInput({ isTrusted: true }, 10 * HERE_EVERY_MS, 0)).toBe(true);
    expect(isPersonInput({ isTrusted: true }, 10 * HERE_EVERY_MS, 10 * HERE_EVERY_MS - 1000)).toBe(false);
    expect(isPersonInput({ isTrusted: false }, 10 * HERE_EVERY_MS, 0)).toBe(false);
  });

  it("listens for keys, clicks, taps and scrolls, never pointer moves or timers", () => {
    const src = code("components/decisions/AwayStrip.tsx");
    expect(src).toContain('["keydown", "pointerdown", "wheel", "touchstart"]');
    expect(src).not.toMatch(/setInterval\([^)]*away\/here/);
  });
});
