import { describe, it, expect } from "vitest";
// The Follow-ups extension ships as plain ES modules under the Python
// package's static dir (no build step), so its pure model is imported by
// relative path from outside the TS root, as todoExtension.test.ts does. tsc
// has no declaration for a .js file without allowJs, hence the ignore — the
// casts below type it.
// @ts-ignore -- untyped ES module outside src/
import * as model from "../../../backend/web/static/extensions/followup/model.js";

interface Check {
  n?: number;
  at?: number;
  by?: string;
  via?: string;
  session?: string;
  verdict?: string;
  summary?: string;
  evidence?: string;
  next_at?: number | null;
}
interface Followup {
  id: string;
  title?: string;
  question?: string;
  status?: string;
  mode?: string;
  priority?: string;
  session?: string;
  needs_you_reason?: string;
  checking?: { since?: number; via?: string; session?: string } | null;
  checks?: Check[];
  schedule?: { next_at?: number | null; queue?: number[]; every_min?: number | null; max_checks?: number | null; until?: number | null };
  outcome?: string | null;
  outcome_note?: string;
  created_at?: number;
  created_by?: string;
  updated_at?: number;
  closed_at?: number | null;
}
interface Counts {
  needs_you: number;
  checking: number;
  watching: number;
  next_at: number | null;
}
interface Info {
  label: string;
  tone: string;
  icon: string;
}
type Row = { kind: string; at: number | null; [k: string]: unknown };

const buildSections = model.buildSections as (f: Followup[]) => { needsYou: Followup[]; checking: Followup[]; watching: Followup[] };
const closedList = model.closedList as (f: Followup[]) => Followup[];
const headerCounts = model.headerCounts as (f: Followup[], server?: Record<string, number> | null) => Counts;
const headerLine = model.headerLine as (c: Partial<Counts>, now: Date) => string;
const paneTitle = model.paneTitle as (n: number) => string;
const verdictInfo = model.verdictInfo as (v: string) => Info & { words: string };
const verdictTone = model.verdictTone as (v: string) => string;
const outcomeInfo = model.outcomeInfo as (o: string) => Info;
const modeInfo = model.modeInfo as (m: string) => { id: string; label: string; icon: string };
const span = model.span as (s: number, coarse?: boolean) => string;
const clock12 = model.clock12 as (d: Date) => string;
const absTime = model.absTime as (e: number, now: Date) => string;
const relTime = model.relTime as (e: number, now: Date) => string;
const ago = model.ago as (e: number, now: Date) => string;
const whenLabel = model.whenLabel as (e: number | null, now: Date) => { text: string; rel: string; abs: string; overdue: boolean };
const everyLabel = model.everyLabel as (m: number | null) => string;
const repeatInfo = model.repeatInfo as (f: Followup, now?: Date) => string;
const checkingInfo = model.checkingInfo as (f: Followup, now: Date) => { who: string; since: string; session: string };
const byLine = model.byLine as (c: Check) => string;
const timeline = model.timeline as (f: Followup) => Row[];
const focusTarget = model.focusTarget as (f: Followup) => string;
const needsReason = model.needsReason as (f: Followup) => string;
const previewLine = model.previewLine as (r: unknown, now: Date) => { ok: boolean; text: string; more: string };
const errorField = model.errorField as (msg: string) => string;
const parseLinks = model.parseLinks as (t: string) => string[];
const buildCreateBody = model.buildCreateBody as (v: Record<string, unknown>) => Record<string, unknown>;
const applyLocal = model.applyLocal as (f: Followup[], id: string, change: Record<string, unknown>) => Followup[];
const QUICK_WHEN = model.QUICK_WHEN as { label: string; when: string }[];

// Local times, so the expectations hold in any time zone. Tue Dec 8 2026.
const NOW = new Date(2026, 11, 8, 14, 0);
const at = (d: Date) => d.getTime() / 1000;
const nowS = at(NOW);
const H = 3600;
const fu = (id: string, extra: Partial<Followup> = {}): Followup => ({ id, title: id, question: "q", status: "watching", ...extra });
const ids = (list: Followup[]) => list.map((f) => f.id);

describe("verdicts", () => {
  it("maps every verdict to its tone", () => {
    expect(verdictTone("worked")).toBe("good");
    expect(verdictTone("didnt_work")).toBe("bad");
    expect(verdictTone("inconclusive")).toBe("neutral");
    expect(verdictTone("not_yet")).toBe("neutral");
    expect(verdictTone("stalled")).toBe("warning");
    expect(verdictTone("due")).toBe("due");
  });

  it("labels them in plain words", () => {
    expect(verdictInfo("worked").label).toBe("Worked");
    expect(verdictInfo("didnt_work").label).toBe("Didn't work");
    expect(verdictInfo("due").label).toBe("Time to look");
    expect(verdictInfo("due").words).toBe("time to look");
  });

  it("never throws on an unknown verdict", () => {
    expect(verdictInfo("weird_one")).toMatchObject({ label: "Weird one", tone: "neutral" });
    expect(verdictInfo("").label).toBe("No verdict");
  });

  it("labels outcomes and modes", () => {
    expect(outcomeInfo("worked").tone).toBe("good");
    expect(outcomeInfo("didnt_work").tone).toBe("bad");
    expect(outcomeInfo("dropped")).toMatchObject({ label: "Dropped", tone: "neutral" });
    expect(modeInfo("you").icon).toBe("bell");
    expect(modeInfo("command").icon).toBe("terminal");
    expect(modeInfo("nonsense").id).toBe("agent");
  });
});

describe("buildSections", () => {
  const list: Followup[] = [
    fu("w-late", { schedule: { next_at: nowS + 9 * H } }),
    fu("n-new", { status: "needs_you", checks: [{ at: nowS - H, verdict: "worked" }] }),
    fu("c-new", { status: "checking", checking: { since: nowS - 60 } }),
    fu("w-soon", { schedule: { next_at: nowS + H } }),
    fu("closed", { status: "closed", outcome: "worked" }),
    fu("n-old", { status: "needs_you", checks: [{ at: nowS - 5 * H, verdict: "didnt_work" }] }),
    fu("w-none", { schedule: { next_at: null } }),
    fu("n-high", { status: "needs_you", priority: "high", checks: [{ at: nowS - 60, verdict: "stalled" }] }),
    fu("c-old", { status: "checking", checking: { since: nowS - 600 } }),
  ];

  it("orders needs-you by priority, then the longest wait", () => {
    expect(ids(buildSections(list).needsYou)).toEqual(["n-high", "n-old", "n-new"]);
  });

  it("orders checking by the longest-running check", () => {
    expect(ids(buildSections(list).checking)).toEqual(["c-old", "c-new"]);
  });

  it("orders watching by next check, unscheduled last", () => {
    expect(ids(buildSections(list).watching)).toEqual(["w-soon", "w-late", "w-none"]);
  });

  it("leaves closed records and junk out", () => {
    const s = buildSections([...list, null as unknown as Followup, { title: "no id" } as Followup]);
    const all = [...s.needsYou, ...s.checking, ...s.watching];
    expect(all).toHaveLength(8);
    expect(ids(all)).not.toContain("closed");
  });

  it("keeps ties in incoming order and does not mutate its input", () => {
    const tie = [fu("b", { schedule: { next_at: 5 } }), fu("a", { schedule: { next_at: 5 } })];
    expect(ids(buildSections(tie).watching)).toEqual(["b", "a"]);
    expect(ids(tie)).toEqual(["b", "a"]);
  });

  it("lists closed ones newest first", () => {
    const closed = [
      fu("old", { status: "closed", closed_at: 100 }),
      fu("open"),
      fu("new", { status: "closed", closed_at: 300 }),
      fu("mid", { status: "closed", closed_at: 200 }),
    ];
    expect(ids(closedList(closed))).toEqual(["new", "mid", "old"]);
  });
});

describe("header", () => {
  const list = [
    fu("a", { status: "needs_you" }),
    fu("b", { status: "needs_you" }),
    fu("c", { status: "checking" }),
    fu("d", { schedule: { next_at: nowS + 3 * H + 120 } }),
    fu("e", { schedule: { next_at: nowS + 30 * H } }),
  ];

  it("counts locally, or takes the server's counts", () => {
    expect(headerCounts(list)).toEqual({ needs_you: 2, checking: 1, watching: 2, next_at: nowS + 3 * H + 120 });
    expect(headerCounts(list, { needs_you: 7, checking: 0, watching: 3 })).toMatchObject({ needs_you: 7, checking: 0, watching: 3 });
  });

  it("says the state in words", () => {
    expect(headerLine(headerCounts(list), NOW)).toBe("2 need you · 1 checking · 2 watching, next check in 3h");
    expect(headerLine({ needs_you: 1, checking: 0, watching: 0, next_at: null }, NOW)).toBe("1 needs you");
    expect(headerLine({ needs_you: 0, checking: 0, watching: 5, next_at: nowS + 2 * 86400 + 3 * H }, NOW)).toBe("5 watching, next check in 2d");
    expect(headerLine({ needs_you: 0, checking: 0, watching: 1, next_at: nowS - 600 }, NOW)).toBe("1 watching, next check due now");
    expect(headerLine({ needs_you: 0, checking: 0, watching: 0, next_at: null }, NOW)).toBe("Nothing open");
  });

  it("titles the pane", () => {
    expect(paneTitle(0)).toBe("Follow-ups");
    expect(paneTitle(1)).toBe("Follow-ups · 1 needs you");
    expect(paneTitle(3)).toBe("Follow-ups · 3 need you");
  });
});

describe("time", () => {
  it("formats a span compactly", () => {
    expect(span(10)).toBe("<1 min");
    expect(span(45 * 60)).toBe("45 min");
    expect(span(3 * H)).toBe("3h");
    expect(span(3 * H + 20 * 60)).toBe("3h 20m");
    expect(span(2 * 86400 + 3 * H)).toBe("2d 3h");
    expect(span(2 * 86400)).toBe("2d");
    expect(span(3 * H + 20 * 60, true)).toBe("3h");
    expect(span(2 * 86400 + 3 * H, true)).toBe("2d");
    expect(span(-50)).toBe("<1 min");
  });

  it("formats a 12-hour clock", () => {
    expect(clock12(new Date(2026, 11, 8, 9, 0))).toBe("9:00 AM");
    expect(clock12(new Date(2026, 11, 8, 0, 5))).toBe("12:05 AM");
    expect(clock12(new Date(2026, 11, 8, 12, 30))).toBe("12:30 PM");
    expect(clock12(new Date(2026, 11, 8, 21, 0))).toBe("9:00 PM");
  });

  it("formats absolute times as near as useful", () => {
    expect(absTime(at(new Date(2026, 11, 8, 21, 0)), NOW)).toBe("today 9:00 PM");
    expect(absTime(at(new Date(2026, 11, 9, 9, 0)), NOW)).toBe("tomorrow 9:00 AM");
    expect(absTime(at(new Date(2026, 11, 7, 15, 10)), NOW)).toBe("yesterday 3:10 PM");
    expect(absTime(at(new Date(2026, 11, 11, 16, 0)), NOW)).toBe("Fri 4:00 PM");
    expect(absTime(at(new Date(2026, 11, 20, 9, 0)), NOW)).toBe("Dec 20 9:00 AM");
    expect(absTime(at(new Date(2027, 0, 20, 9, 0)), NOW)).toBe("Jan 20, 2027 9:00 AM");
  });

  it("formats relative times, overdue included", () => {
    const tue = new Date(2026, 11, 10, 17, 0); // Thu, 2d 3h ahead
    expect(relTime(at(tue), NOW)).toBe("in 2d 3h");
    expect(relTime(nowS - 20 * 60, NOW)).toBe("overdue 20 min");
    expect(relTime(nowS + 10, NOW)).toBe("due now");
    expect(ago(nowS - 3 * H, NOW)).toBe("3h ago");
    expect(ago(nowS - 5, NOW)).toBe("just now");
  });

  it("says a scheduled check both ways", () => {
    const w = whenLabel(at(new Date(2026, 11, 10, 17, 0)), NOW);
    expect(w.text).toBe("in 2d 3h · Thu 5:00 PM");
    expect(w.overdue).toBe(false);
    const late = whenLabel(nowS - 20 * 60, NOW);
    expect(late.text).toBe("overdue 20 min · today 1:40 PM");
    expect(late.overdue).toBe(true);
    expect(whenLabel(null, NOW)).toMatchObject({ text: "not scheduled", overdue: false });
  });
});

describe("repeat and checking", () => {
  it("labels intervals", () => {
    expect(everyLabel(30)).toBe("30 min");
    expect(everyLabel(360)).toBe("6h");
    expect(everyLabel(1440)).toBe("1d");
    expect(everyLabel(10080)).toBe("1w");
    expect(everyLabel(90)).toBe("90 min");
    expect(everyLabel(null)).toBe("");
  });

  it("says how a check repeats", () => {
    const checks = [{ verdict: "not_yet" }, { verdict: "not_yet" }];
    expect(repeatInfo(fu("a", { checks, schedule: { every_min: 360, max_checks: 5 } }))).toBe("every 6h, 2 of 5 checks");
    expect(repeatInfo(fu("a", { schedule: { every_min: 1440 } }))).toBe("every 1d");
    expect(repeatInfo(fu("a", { schedule: { queue: [1, 2] } }))).toBe("+2 checkpoints");
    expect(repeatInfo(fu("a", { schedule: { next_at: 5 } }))).toBe("");
    expect(repeatInfo(fu("a"))).toBe("");
    expect(repeatInfo(fu("a", { schedule: { every_min: 60, until: at(new Date(2026, 11, 11, 9, 0)) } }), NOW)).toBe("every 1h, until Fri 9:00 AM");
  });

  it("says who is checking and since when", () => {
    expect(checkingInfo(fu("a", { checking: { via: "origin", session: "api", since: nowS - 12 * 60 } }), NOW)).toEqual({
      who: "Asked the session where it was made",
      since: "12 min",
      session: "api",
    });
    expect(checkingInfo(fu("a", { checking: { via: "new", session: "check-a" } }), NOW).who).toBe("A new read-only check agent");
    expect(checkingInfo(fu("a", { checking: { via: "command", since: nowS } }), NOW)).toMatchObject({ who: "Running the command", session: "" });
  });

  it("says who made a check", () => {
    expect(byLine({ by: "agent", via: "new", session: "check-x" })).toBe("agent in check-x");
    expect(byLine({ by: "agent", via: "origin", session: "api" })).toBe("agent in api (origin)");
    expect(byLine({ via: "command" })).toBe("command");
    expect(byLine({ by: "you" })).toBe("you");
  });

  it("jumps to the check session first, else the origin", () => {
    expect(focusTarget(fu("a", { session: "api", checks: [{ session: "check-a" }] }))).toBe("check-a");
    expect(focusTarget(fu("a", { session: "api", checks: [{ verdict: "due" }] }))).toBe("api");
    expect(focusTarget(fu("a", { session: "api", checking: { session: "check-b" } }))).toBe("check-b");
    expect(focusTarget(fu("a"))).toBe("");
  });

  it("says why it needs you", () => {
    expect(needsReason(fu("a", { needs_you_reason: "out of checks" }))).toBe("out of checks");
    expect(needsReason(fu("a", { checks: [{ verdict: "stalled" }] }))).toBe("the check never reported");
    expect(needsReason(fu("a"))).toBe("waiting for your call");
  });
});

describe("timeline", () => {
  it("lists creation, every check, a running check and the close, oldest first", () => {
    const f = fu("a", {
      created_at: 100,
      status: "closed",
      outcome: "worked",
      outcome_note: "errors flat",
      closed_at: 400,
      checks: [
        { n: 1, at: 200, by: "agent", via: "new", session: "check-a", verdict: "not_yet", summary: "6 h of data", next_at: 300 },
        { n: 2, at: 300, by: "agent", via: "new", session: "check-a", verdict: "worked", summary: "flat", evidence: "log" },
      ],
    });
    const rows = timeline(f);
    expect(rows.map((r) => r.kind)).toEqual(["created", "check", "check", "closed"]);
    expect(rows[1]).toMatchObject({ n: 1, tone: "neutral", label: "Not yet", by: "agent in check-a", next_at: 300 });
    expect(rows[2]).toMatchObject({ n: 2, tone: "good", evidence: "log" });
    expect(rows[3]).toMatchObject({ label: "Worked", tone: "good", text: "errors flat", at: 400 });
    expect(rows[0].text).toBe("Added");
  });

  it("shows a check in progress and numbers checks without n", () => {
    const rows = timeline(fu("a", { created_by: "agent", status: "checking", checking: { via: "command", since: 50 }, checks: [{ verdict: "inconclusive" }] }));
    expect(rows.map((r) => r.kind)).toEqual(["check", "checking"]);
    expect(rows[0].n).toBe(1);
    expect(rows[1]).toMatchObject({ text: "Running the command", at: 50 });
  });
});

describe("when chips and preview", () => {
  it("offers the six quick picks the server can parse", () => {
    expect(QUICK_WHEN.map((q) => q.label)).toEqual(["In 1 hour", "Tonight", "Tomorrow 9am", "In 3 days", "In 1 week", "Next week"]);
    expect(QUICK_WHEN.map((q) => q.when)).toEqual(["in 1h", "tonight", "tomorrow 9am", "in 3d", "in 1w", "next week"]);
  });

  it("turns a /when reply into the preview line", () => {
    const t1 = at(new Date(2026, 11, 9, 9, 0));
    expect(previewLine({ ok: true, times: [t1] }, NOW)).toEqual({ ok: true, text: "in 19h · tomorrow 9:00 AM", more: "" });
    expect(previewLine({ ok: true, times: [t1, t1 + 86400], every_min: 360 }, NOW).more).toBe("+1 more check, then every 6h");
    expect(previewLine({ ok: true, times: [t1], every_min: 1440 }, NOW).more).toBe("then every 1d");
    expect(previewLine({ ok: false, error: "can't read 'tomorow'" }, NOW)).toEqual({ ok: false, text: "can't read 'tomorow'", more: "" });
    expect(previewLine({ ok: true, times: [] }, NOW).ok).toBe(false);
    expect(previewLine(null, NOW).ok).toBe(false);
  });
});

describe("the Add form", () => {
  it("finds the field a server error names", () => {
    expect(errorField("title is required")).toBe("title");
    expect(errorField("bad when: 'tomorow'")).toBe("when");
    expect(errorField("max_checks must be at least 1")).toBe("max_checks");
    expect(errorField("every must be at least 15 minutes")).toBe("every");
    expect(errorField("command mode needs a command")).toBe("command");
    expect(errorField("something else broke")).toBe("");
    // A field name inside another word does not count.
    expect(errorField("whenever")).toBe("");
  });

  it("cleans links", () => {
    expect(parseLinks("https://a\n https://b, https://a\n\n")).toEqual(["https://a", "https://b"]);
    expect(parseLinks(Array.from({ length: 30 }, (_, i) => "l" + i).join("\n"))).toHaveLength(20);
  });

  it("builds the create body, leaving blanks to the server", () => {
    expect(buildCreateBody({ title: " Halve rate ", question: " Errors flat? ", when: "", mode: "agent" })).toEqual({
      title: "Halve rate",
      question: "Errors flat?",
      created_by: "you",
      mode: "agent",
    });
  });

  it("sends repeat, command, sharper fields, PR and session", () => {
    const body = buildCreateBody({
      title: "t",
      question: "q",
      when: "tomorrow 9am",
      repeat: true,
      every: "6h",
      max_checks: "5",
      mode: "command",
      command: " pytest -q ",
      cwd: "",
      success: "green",
      baseline: "",
      how: "ci",
      links: "https://github.com/o/r/pull/12\nhttps://grafana/x",
      priority: "high",
      session: "api",
    });
    expect(body).toEqual({
      title: "t",
      question: "q",
      created_by: "you",
      when: "tomorrow 9am",
      every: "6h",
      max_checks: 5,
      mode: "command",
      command: "pytest -q",
      success: "green",
      how: "ci",
      pr_url: "https://github.com/o/r/pull/12",
      links: ["https://grafana/x"],
      priority: "high",
      session: "api",
    });
  });

  it("drops repeat fields when repeat is off, and command fields outside command mode", () => {
    const body = buildCreateBody({ title: "t", question: "q", repeat: false, every: "6h", max_checks: 5, mode: "you", command: "x", priority: "normal", prefer_origin: false });
    expect(body).toEqual({ title: "t", question: "q", created_by: "you", mode: "you" });
    expect(buildCreateBody({ title: "t", question: "q", mode: "agent", prefer_origin: false }).prefer_origin).toBe(false);
    expect(buildCreateBody({ title: "t", question: "q", mode: "bogus" }).mode).toBe("agent");
  });
});

describe("applyLocal", () => {
  const list = [fu("a", { status: "needs_you", schedule: { next_at: null, queue: [9] } }), fu("b")];

  it("closes, snoozes and starts a check without touching the others", () => {
    const closed = applyLocal(list, "a", { close: "dropped", note: "n", at: 5 });
    expect(closed[0]).toMatchObject({ status: "closed", outcome: "dropped", outcome_note: "n", closed_at: 5 });
    expect(closed[1]).toBe(list[1]);
    const snoozed = applyLocal(list, "a", { snooze: true, next_at: 77 });
    expect(snoozed[0].status).toBe("watching");
    expect(snoozed[0].schedule).toEqual({ next_at: 77, queue: [9] });
    expect(applyLocal(list, "b", { checkNow: true, at: 3 })[1]).toMatchObject({ status: "checking", checking: { since: 3 } });
    expect(list[0].status).toBe("needs_you");
  });
});
