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
import { code } from "./sourceText";
import { setClock12, type ScheduleFields } from "../components/work/quickSchedule";
import {
  WorkBoxView,
  destGridRows,
  clockWords,
  cycleDest,
  destRows,
  folderName,
  limitQuestion,
  scheduleRefusal,
  preselectIndex,
  keepTyping,
  scheduleFieldKey,
  SCHEDULE_BUTTON,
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

// One clock for the whole file (the app asks the browser): 24-hour here.
setClock12(false);
const WEEKDAYS_9: ScheduleFields = { days: "weekdays", at: "09:00" };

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
    // the button beside it says "Pick one" (judge 9, finding 6)
    expect(rows[0].detail).toBe("No session matches these words");
  });

  it("offer Add as 3 ideas? for three lines", () => {
    expect(destRows(DATA, { text: "dark mode\n\nexport to CSV\n refund emails " })[2].label).toBe("Add as 3 ideas?");
    expect(taskLines("dark mode\n\nexport to CSV\n refund emails ")).toEqual(["dark mode", "export to CSV", "refund emails"]);
  });

  it("say the schedule in words", () => {
    expect(destRows(DATA, { schedule: WEEKDAYS_9 })[3].detail).toBe("Every weekday at 09:00");
    expect(scheduleWords({ days: "daily", at: "21:30" })).toBe("Every day at 21:30");
    expect(scheduleWords(WEEKDAYS_9)).toBe("Every weekday at 09:00");
    // With nothing picked, the row says the default: Once, tonight or the next hour.
    expect(destRows(DATA)[3].detail).toMatch(/^Once (tonight|today|tomorrow) at \d\d:00$/);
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
    schedule: WEEKDAYS_9,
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

  it("says Pick one beside a line where nothing matched, Wrong one? beside a match (judge 9, finding 6)", () => {
    const none = renderToStaticMarkup(h(WorkBoxView, props({ rows: destRows({ ...DATA, match: null, preselect: "new" }) })));
    expect(none).toContain("No session matches these words");
    expect(none).toContain(">Pick one<");
    expect(none).not.toContain("Wrong one?");
  });

  it("a hidden destination is left out, the others keep their places (the top box's one start line)", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ hide: "new" })));
    expect(html.match(/role="option"/g)).toHaveLength(3);
    expect(html).not.toContain("Start a new session");
    expect(html).toContain("Save as an idea");
    expect(destGridRows(4, 0, false, 1).rows).toEqual([1, 0, 2, 3]);
  });

  it("opens the new session's chips and the route picker under Start", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ selected: 1 })));
    expect(html).toContain("this computer");
    expect(html).toContain("Just the agent");
    expect(html).toContain("Ship it");
  });

  it("opens the schedule fields under Schedule it…", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ selected: 3 })));
    // Once, Every weekday, Every day: the same three wherever a task is typed.
    expect(html).toMatch(/>Once<[\s\S]*>Every weekday<[\s\S]*>Every day</);
    expect(html).toContain('type="time"');
    expect(html).toContain('value="09:00"');
    // A day to pick only for Once.
    expect(html).not.toContain('type="date"');
    const once = renderToStaticMarkup(h(WorkBoxView, props({ selected: 3, schedule: { days: "once", at: "21:00", date: "2026-12-26" } })));
    expect(once).toContain('type="date"');
    expect(once).toContain('value="2026-12-26"');
    // "every Friday" in the task adds its own choice.
    const fri = renderToStaticMarkup(h(WorkBoxView, props({ selected: 3, schedule: { days: "weekly", at: "09:00", weekday: 5 } })));
    expect(fri).toContain(">Every Friday<");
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


// --------------------------------------------------------------------------- //
// Schedule it… (newcomer judge N3): the folder, the click, the old error
// --------------------------------------------------------------------------- //

/** Every element of a rendered tree whose props match `test` (WorkBoxView
 * has no hooks of its own, so calling it gives its element tree). */
type El = { type: unknown; props: Record<string, unknown> & { children?: unknown } };
function findAll(node: unknown, test: (p: El["props"]) => boolean, out: El[] = []): El[] {
  if (Array.isArray(node)) node.forEach((n) => findAll(n, test, out));
  else if (node && typeof node === "object" && "props" in (node as El)) {
    const el = node as El;
    if (test(el.props)) out.push(el);
    findAll(el.props.children, test, out);
  }
  return out;
}

describe("Schedule it… runs in a folder", () => {
  const props = (over: Partial<WorkBoxViewProps> = {}): WorkBoxViewProps => ({
    rows: destRows(DATA),
    selected: 3,
    onSelect: () => {},
    onDo: () => {},
    others: DATA.others,
    onPick: () => {},
    route: "none",
    onRoute: () => {},
    schedule: WEEKDAYS_9,
    onSchedule: () => {},
    ...over,
  });
  const FOLDERS = [
    { path: "/Users/me/acme-web", name: "acme-web" },
    { path: "/Users/me/acme-api", name: "acme-api" },
  ];

  it("says where it runs, in the row and under it", () => {
    const rows = destRows(DATA, { scheduleIn: "acme-web" });
    expect(rows[3].detail).toMatch(/^Once .* · in acme-web$/);
    const html = renderToStaticMarkup(h(WorkBoxView, props({ rows, scheduleFolder: FOLDERS[0], folders: FOLDERS })));
    expect(html).toContain("Runs in");
    expect(html).toContain('aria-pressed="true"');
    // The picked folder is pressed, never a second primary button: the
    // one primary button is Schedule.
    expect(html.match(/btn-primary/g)).toHaveLength(1);
    expect(html).toMatch(/btn-primary[^>]*>[\s\S]*?Schedule<\/button>/);
    expect(html).toContain('title="/Users/me/acme-web"');
    expect(html).toContain("Other folder…");
  });

  it("with no project clear, asks for the folder on the spot", () => {
    const html = renderToStaticMarkup(h(WorkBoxView, props({ scheduleFolder: null, folders: FOLDERS, askFolder: true })));
    expect(html).toContain("Which folder should it run in?");
    expect(html).toContain("wb-sched-in is-asking");
    expect(html).toContain("acme-web");
    expect(html).toContain("acme-api");
    // With no project at all, the one way on is choosing a folder.
    const none = renderToStaticMarkup(h(WorkBoxView, props({ scheduleFolder: null, folders: [] })));
    expect(none).toContain("Choose a folder…");
    expect(none).not.toContain("template");
  });

  it("picking a project hands it to the box", () => {
    const picked: string[] = [];
    const tree = WorkBoxView(props({ scheduleFolder: null, folders: FOLDERS, onFolder: (f) => picked.push(f.path) }));
    // The folder line is its own small component: draw it from its props.
    const line = findAll(tree, (p) => Array.isArray(p.folders) && typeof p.onFolder === "function")[0];
    expect(line).toBeDefined();
    const drawn = (line.type as (p: unknown) => unknown)(line.props);
    const api = findAll(drawn, (p) => p.title === "/Users/me/acme-api")[0];
    (api.props.onClick as () => void)();
    expect(picked).toEqual(["/Users/me/acme-api"]);
  });

  it("the server's refusal is said once, and never names a template", () => {
    expect(scheduleRefusal("can't schedule it: it has no folder to run in: pick one")).toBe("Couldn't schedule it: it has no folder to run in: pick one");
    expect(scheduleRefusal("that date and time have already passed")).toBe("Couldn't schedule it: that date and time have already passed");
    expect(folderName("/Users/me/acme-web/")).toBe("acme-web");
    expect(folderName("C:\\work\\site")).toBe("site");
  });
});

describe("clicking a row", () => {
  const props = (over: Partial<WorkBoxViewProps> = {}): WorkBoxViewProps => ({
    rows: destRows(DATA),
    selected: 3,
    onSelect: () => {},
    onDo: () => {},
    others: DATA.others,
    onPick: () => {},
    route: "none",
    onRoute: () => {},
    schedule: WEEKDAYS_9,
    onSchedule: () => {},
    ...over,
  });

  it("the selected row does what Enter does; another row is selected first", () => {
    const did: number[] = [];
    const sel: number[] = [];
    const tree = WorkBoxView(props({ onDo: (i) => did.push(i), onSelect: (i) => sel.push(i) }));
    const options = findAll(tree, (p) => p.role === "option");
    expect(options).toHaveLength(4);
    (options[3].props.onClick as () => void)();
    expect(did).toEqual([3]);
    expect(sel).toEqual([]);
    (options[1].props.onClick as () => void)();
    expect(sel).toEqual([1]);
    expect(did).toEqual([3]);
  });
});

describe("the hook's rules, in its source", () => {
  it("an error goes when the text changes, and nothing is sent without a folder", async () => {
    const wb = code("components/work/WorkBox.tsx");
    expect(wb).toContain("useEffect(() => {\n    setError(\"\");\n    setAskFolder(false);\n  }, [trimmed]);");
    expect(wb).toContain("if (!folderNow) {\n      setAskFolder(true);\n      return;\n    }");
    expect(wb).toContain("repo_path: folderNow.path");
    expect(wb).toContain("...(here ? { here } : {})");
  });
});

describe("two tasks stay two schedules", () => {
  it("the toast names the schedule the server kept, numbered or not", () => {
    const box = code("components/work/WorkBox.tsx");
    expect(box).toContain("const name = d?.template?.name || asked;");
    expect(box).toContain('toast(scheduledLine(schedule), { message: name + " · in " + folderNow.name, ...scheduledActions([name], api, true) });');
  });
  it("an edit says so, so the server replaces that one", () => {
    const lib = code("lib/templates.ts");
    expect(lib).toContain('api<{ templates?: Template[] }>("/api/templates", { json: { ...t, replace: true } })');
  });
});

// --------------------------------------------------------------------------- //
// Schedule it… by mouse (newcomer judge 4, finding 3): the keyboard stays in
// the box, Enter schedules, and the fields end in a Schedule button
// --------------------------------------------------------------------------- //

describe("Schedule it… by mouse", () => {
  const props = (over: Partial<WorkBoxViewProps> = {}): WorkBoxViewProps => ({
    rows: destRows(DATA),
    selected: 3,
    onSelect: () => {},
    onDo: () => {},
    others: DATA.others,
    onPick: () => {},
    route: "none",
    onRoute: () => {},
    schedule: WEEKDAYS_9,
    onSchedule: () => {},
    scheduleFolder: { path: "/Users/me/acme-web", name: "acme-web" },
    ...over,
  });
  /** Did a press on an element with this tag keep the focus where it was? */
  const press = (tag: string) => {
    let stopped = false;
    const target = { tagName: tag, closest: (sel: string) => (sel.split(",").some((s) => s.trim() === tag.toLowerCase()) ? {} : null) };
    keepTyping({ target: target as unknown as EventTarget, preventDefault: () => (stopped = true) });
    return stopped;
  };

  it("a click on a row or a button keeps the focus in the box; a field still takes it", () => {
    // The rows' grid holds the press, so the box being typed in keeps focus.
    const tree = WorkBoxView(props());
    const grid = findAll(tree, (p) => p.className === "wb-grid")[0];
    expect(grid.props.onMouseDown).toBe(keepTyping);
    expect(press("DIV")).toBe(true);
    expect(press("BUTTON")).toBe(true);
    expect(press("SPAN")).toBe(true);
    expect(press("INPUT")).toBe(false);
  });

  it("the fields end in a Schedule button that schedules", () => {
    const done: number[] = [];
    const tree = WorkBoxView(props({ onDo: (i) => done.push(i) }));
    const btn = findAll(tree, (p) => p.children === SCHEDULE_BUTTON)[0];
    expect(btn).toBeDefined();
    expect(btn.props.variant).toBe("primary");
    (btn.props.onClick as () => void)();
    expect(done).toEqual([3]);
    // Only under Schedule it…: Start's chips have no Schedule button.
    expect(findAll(WorkBoxView(props({ selected: 1 })), (p) => p.children === SCHEDULE_BUTTON)).toHaveLength(0);
  });

  it("Enter in the time or date field schedules; Enter on a button is the button's own", () => {
    const done: number[] = [];
    const tree = WorkBoxView(props({ onDo: (i) => done.push(i) }));
    const fields = findAll(tree, (p) => typeof p.className === "string" && p.className.includes("wb-sched") && typeof p.onKeyDown === "function")[0];
    const key = (tagName: string, k = "Enter", shiftKey = false) => {
      let stopped = false;
      (fields.props.onKeyDown as (e: unknown) => void)({ key: k, shiftKey, target: { tagName }, preventDefault: () => (stopped = true) });
      return stopped;
    };
    expect(key("INPUT")).toBe(true);
    expect(done).toEqual([3]);
    expect(key("BUTTON")).toBe(false);
    expect(key("INPUT", "Enter", true)).toBe(false);
    expect(key("INPUT", "a")).toBe(false);
    expect(done).toEqual([3]);
    let n = 0;
    scheduleFieldKey({ key: "Enter", target: { tagName: "INPUT" } as unknown as EventTarget, preventDefault: () => {} }, () => n++);
    expect(n).toBe(1);
  });
});
