/** The work box (T-050, SPEC §8.2): one box, the same four destinations in
 * the same order and words wherever a task is typed.
 *
 * What is pinned: the rows are Send to · Start a new session · Save as an
 * idea · Schedule it…, with the router's reason under Send ("Matched on its
 * task's words"), the live Ideas rule under the idea row ("Starts by itself
 * when Claude is under 50%"), "Add as 3 ideas?" for three lines, the
 * schedule's words; Send is pre-selected only for a sure match and never
 * while "Always ask before sending" is on; Tab cycles, Shift+Enter is a new
 * line, an empty box lets Tab go; a session stopped at its limit asks "flaky-ci
 * waits until 3:40 pm — send anyway? It runs then."; the server render is a
 * listbox with the agent's logo, Enter on the selected row and no glyph used
 * as an icon. The vitest environment is node: components render through
 * react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  DEFAULT_SCHEDULE,
  WorkBoxView,
  clockWords,
  cycleDest,
  destRows,
  limitQuestion,
  preselectIndex,
  scheduleName,
  scheduleWords,
  taskLines,
  workKey,
  type WorkBoxViewProps,
  type WorkDestinations,
} from "../components/work/WorkBox";
import { PLANS } from "../components/routes/routePickerFixtures";

const at340pm = new Date(2026, 11, 24, 15, 40).getTime();

const DATA: WorkDestinations = {
  text: "fix the flaky date picker test",
  lines: 1,
  match: { title: "flaky-ci", agent: "claude", activity: "limit", limited_until: at340pm / 1000, how: "words", why: "Matched on its task's words", confidence: "high" },
  others: [
    { title: "api-auth", agent: "codex", activity: "working", limited_until: 0 },
    { title: "docs", agent: "claude", activity: "idle", limited_until: 0 },
  ],
  preselect: "send",
  ask_first: false,
  idea: { auto: true, rule: "Starts by itself when Claude is under 50%" },
  agent: "claude",
  repo: null,
};

describe("the four rows", () => {
  it("are Send, Start, Save as an idea, Schedule it…, in that order", () => {
    const rows = destRows(DATA);
    expect(rows.map((r) => r.id)).toEqual(["send", "new", "idea", "schedule"]);
    expect(rows.map((r) => r.label)).toEqual(["Send to flaky-ci", "Start a new session", "Save as an idea", "Schedule it…"]);
  });

  it("say why the session matched, and the live Ideas rule", () => {
    const rows = destRows(DATA);
    expect(rows[0].detail).toBe("Matched on its task's words");
    expect(rows[2].detail).toBe("Starts by itself when Claude is under 50%");
    const off = destRows({ ...DATA, idea: { auto: false, rule: "Kept in Your list until you start it" } });
    expect(off[2].detail).toBe("Kept in Your list until you start it");
  });

  it("say the new session's agent, project, route and computer", () => {
    const rows = destRows({ ...DATA, repo: { name: "acme-api", path: "/r/acme-api" } }, { routeName: "Ship it" });
    expect(rows[1].detail).toBe("Claude Code in acme-api · Ship it · this computer");
    expect(destRows(DATA)[1].detail).toBe("Claude Code · Just the agent · this computer");
  });

  it("send to the session picked under Wrong one?, and say so", () => {
    const rows = destRows(DATA, { picked: DATA.others[0] });
    expect(rows[0].label).toBe("Send to api-auth");
    expect(rows[0].detail).toBe("You picked it");
  });

  it("say when no session matches", () => {
    const rows = destRows({ ...DATA, match: null, preselect: "new" });
    expect(rows[0].label).toBe("Send to a session");
    expect(rows[0].detail).toBe("No session matches these words · pick one");
  });

  it("offer Add as 3 ideas? for three lines", () => {
    expect(destRows(DATA, { text: "dark mode\n\nexport to CSV\n refund emails " })[2].label).toBe("Add as 3 ideas?");
    expect(taskLines("dark mode\n\nexport to CSV\n refund emails ")).toEqual(["dark mode", "export to CSV", "refund emails"]);
  });

  it("say the schedule in words", () => {
    expect(destRows(DATA)[3].detail).toBe("Every weekday at 9:00");
    expect(scheduleWords({ days: "daily", at: "21:30" })).toBe("Every day at 21:30");
    expect(scheduleWords(DEFAULT_SCHEDULE)).toBe("Every weekday at 9:00");
    expect(scheduleName("update the dependencies\nand the lockfile")).toBe("update the dependencies");
  });
});

describe("which row Enter does", () => {
  it("is Send for a sure match, else Start", () => {
    expect(preselectIndex(DATA)).toBe(0);
    expect(preselectIndex({ ...DATA, preselect: "new" })).toBe(1);
    expect(preselectIndex(null)).toBe(1);
  });

  it("is never Send while Always ask before sending is on", () => {
    expect(preselectIndex({ ...DATA, ask_first: true })).toBe(1);
  });

  it("Tab cycles, Shift+Tab goes back, both wrap", () => {
    expect(cycleDest(0, 1)).toBe(1);
    expect(cycleDest(3, 1)).toBe(0);
    expect(cycleDest(0, -1)).toBe(3);
  });

  it("Enter does, Shift+Enter is a new line, an empty box lets Tab leave", () => {
    expect(workKey({ key: "Tab", shiftKey: false }, true)).toBe("next");
    expect(workKey({ key: "Tab", shiftKey: true }, true)).toBe("prev");
    expect(workKey({ key: "Enter", shiftKey: false }, true)).toBe("do");
    expect(workKey({ key: "Enter", shiftKey: true }, true)).toBeNull();
    expect(workKey({ key: "Tab", shiftKey: false }, false)).toBeNull();
    expect(workKey({ key: "Enter", shiftKey: false, isComposing: true }, true)).toBeNull();
  });
});

describe("a session at its limit", () => {
  it("asks before sending, and says when it runs", () => {
    expect(clockWords(at340pm)).toBe("3:40 pm");
    expect(limitQuestion(DATA.match, at340pm - 60_000)).toBe("flaky-ci waits until 3:40 pm — send anyway? It runs then.");
  });

  it("asks without a time when the limit's end is not known", () => {
    expect(limitQuestion({ title: "flaky-ci", agent: "claude", activity: "limit", limited_until: 0 })).toBe(
      "flaky-ci is at its usage limit — send anyway? It runs when the limit resets."
    );
  });

  it("does not ask for a session that is not limited", () => {
    expect(limitQuestion(DATA.others[0])).toBeNull();
    expect(limitQuestion({ ...DATA.match!, activity: "idle" }, at340pm + 1000)).toBeNull(); // its limit has ended
  });
});

describe("the view", () => {
  const props = (over: Partial<WorkBoxViewProps> = {}): WorkBoxViewProps => ({
    rows: destRows(DATA),
    selected: 0,
    onSelect: () => {},
    onDo: () => {},
    others: DATA.others,
    onPick: () => {},
    agent: "claude",
    route: "none",
    onRoute: () => {},
    plans: PLANS,
    schedule: DEFAULT_SCHEDULE,
    onSchedule: () => {},
    ...over,
  });

  it("is a listbox of the four rows with Enter on the selected one", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props()));
    expect(html).toContain('role="listbox"');
    expect(html.match(/role="option"/g)).toHaveLength(4);
    expect(html).toContain('aria-selected="true"');
    expect(html).toContain("Send to flaky-ci");
    expect(html).toContain("Matched on its task&#x27;s words");
    expect(html).toContain("Wrong one?");
    expect(html).toContain('data-agent="claude"');
    expect(html.match(/<kbd/g)).toHaveLength(1);
  });

  it("opens the new session's chips and the route picker under Start", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ selected: 1 })));
    expect(html).toContain("this computer");
    expect(html).toContain("Just the agent");
    expect(html).toContain("Ship it");
  });

  it("opens the schedule fields under Schedule it…", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ selected: 3 })));
    expect(html).toContain("Every weekday");
    expect(html).toContain('type="time"');
    expect(html).toContain('value="09:00"');
  });

  it("asks the limit question with Send anyway", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ confirm: { text: limitQuestion(DATA.match, at340pm - 1)!, yes: "Send anyway" } })));
    expect(html).toContain("flaky-ci waits until 3:40 pm — send anyway? It runs then.");
    expect(html).toContain("Send anyway");
  });

  it("uses no glyph as an icon (glyphSweep.test.ts scans the source too)", () => {
    const BANNED = ["▾", "⑂", "●", "✓", "✕", "⋯", "⏰"];
    for (const selected of [0, 1, 2, 3]) {
      const html = renderToStaticMarkup(h(WorkBoxView, props({ selected })));
      for (const g of BANNED) expect(html, g).not.toContain(g);
    }
  });
});
