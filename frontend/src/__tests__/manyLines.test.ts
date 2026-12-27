/** New: several lines are several sessions (T-175, SPEC §8.4.1, decision
 * 86).
 *
 * What is pinned: what a task is (the Dispatch engine's own rule, run on
 * the same table of cases as tests/unit/test_line_blocks.py runs through
 * prompt_router._blocks), which side the switch preselects (typed lines →
 * several; a paste with a blank line, indentation or a code fence → one),
 * the words (the switch's two sides, the title "3 new sessions", "Start 3
 * sessions ↵", the line when this computer has room for fewer, the toast
 * with the names), the block's markup (one row per task with its number,
 * branch and task; none for one line) and the wiring (one POST
 * /api/instances/batch with the start path's body and a request id the
 * same tasks keep, so a second press starts nothing). The vitest
 * environment is node: components render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  MANY_MAX,
  ManyLines,
  effectiveChoice,
  lineBlocks,
  lineCount,
  lineTasks,
  manyOption,
  manyStartLabel,
  manyTitle,
  oneOption,
  overMaxWords,
  pastedAsOne,
  startNowCount,
  startedWords,
  waitWords,
  type ManyLinesState,
} from "../components/work/ManyLines";
import { NewWorkWindow, type NewWorkWindowProps } from "../components/work/NewWorkWindow";
import { NEW_TITLE } from "../components/dialogs/newSession/startWords";
import CASES_RAW from "./fixtures/line_blocks.json?raw";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import SUBMIT from "../lib/newSessionSubmit.ts?raw";

type Case = { name: string; text: string; groups: string[][] };
const CASES = JSON.parse(CASES_RAW) as Case[];

const THREE = "add a /health endpoint that returns the build version\nrate-limit the password reset endpoint\nshow the plan name on the billing page";
const PROMPT12 = CASES.find((c) => c.name === "a 12-line prompt with a code block")!.text;

describe("what a task is: the Dispatch engine's rule", () => {
  it.each(CASES.map((c) => [c.name, c] as const))("%s", (_name, c) => {
    expect(lineBlocks(c.text)).toEqual(c.groups);
  });

  it("three typed lines are three tasks; code and lists stay with their line", () => {
    expect(lineTasks(THREE)).toHaveLength(3);
    expect(lineTasks("Clean up the settings page:\n- remove the old toggle\n- rename Save to Keep")).toHaveLength(1);
    expect(lineTasks("fix the flaky login test")).toHaveLength(1);
    const fenced = lineTasks(CASES.find((c) => c.name === "a fenced block stays with its line")!.text);
    expect(fenced).toHaveLength(2);
    expect(fenced[0]).toContain("```python");
    expect(fenced[0]).toContain("return sum(");
  });

  it("counts the box's lines for 'One session with all N lines'", () => {
    expect(lineCount(THREE)).toBe(3);
    expect(lineCount("a\n\n  \nb")).toBe(2);
  });
});

describe("which side the switch preselects", () => {
  it("a paste with a blank line, indentation or a code fence reads as one prompt", () => {
    expect(pastedAsOne(PROMPT12)).toBe(true);
    expect(pastedAsOne("fix the login bug\n\nthen update the README")).toBe(true);
    expect(pastedAsOne("refactor the parser\n  so it handles quotes")).toBe(true);
    // Plain lines pasted in one go are still one task each.
    expect(pastedAsOne(THREE)).toBe(false);
    expect(pastedAsOne("one line")).toBe(false);
    expect(pastedAsOne("one line\n\n")).toBe(false);
  });

  it("typed lines → several; a pasted prompt → one; a click wins", () => {
    expect(effectiveChoice(null, false)).toBe("many");
    expect(effectiveChoice(null, true)).toBe("one");
    expect(effectiveChoice("many", true)).toBe("many");
    expect(effectiveChoice("one", false)).toBe("one");
  });
});

describe("the words", () => {
  it("names both sides, the title and the button", () => {
    expect(manyOption(3)).toBe("3 sessions, one per line");
    expect(oneOption(3)).toBe("One session with all 3 lines");
    expect(manyTitle(3)).toBe("3 new sessions");
    expect(manyStartLabel(3)).toBe("Start 3 sessions");
  });

  it("says how many start now and that the rest wait their turn", () => {
    expect(startNowCount(3, null)).toBe(3);
    expect(startNowCount(3, 8)).toBe(3);
    expect(startNowCount(12, 8)).toBe(8);
    // The first always starts: the person asked for it.
    expect(startNowCount(3, 0)).toBe(1);
    expect(waitWords(3, 8)).toBe("");
    expect(waitWords(3, null)).toBe("");
    expect(waitWords(12, 8)).toBe("8 at a time is the limit on this computer now; the other 4 wait their turn and start by themselves.");
    expect(waitWords(3, 2)).toBe("2 at a time is the limit on this computer now; the other one waits its turn and starts by itself.");
  });

  it("refuses more than one Start makes, in words", () => {
    expect(overMaxWords(MANY_MAX)).toBe("");
    expect(overMaxWords(MANY_MAX + 1)).toContain(MANY_MAX + " sessions at once is the most");
  });

  it("the toast lists the names", () => {
    expect(startedWords(["a", "b", "c"], 0)).toBe("Started 3 sessions: a, b, c");
    expect(startedWords(["a", "b", "c"], 2)).toBe("Started 3 sessions (2 wait their turn): a, b, c");
    expect(startedWords(["a", "b"], 1)).toBe("Started 2 sessions (1 waits its turn): a, b");
  });
});

const state = (text: string, choice: "many" | "one" = "many"): ManyLinesState => {
  const tasks = lineTasks(text);
  return { tasks, lines: lineCount(text), shown: tasks.length >= 2, choice, many: tasks.length >= 2 && choice === "many", choose: () => {}, onPaste: () => {}, keepOne: () => {} };
};

describe("the block under the box", () => {
  it("shows the switch and one row per task: number, branch, task", () => {
    const html = renderToStaticMarkup(h(ManyLines, { state: state(THREE), names: ["mindflock/add-health", "mindflock/rate-limit", "mindflock/show-plan"], room: null }));
    expect(html).toContain('id="new-many"');
    expect(html).toContain("3 sessions, one per line");
    expect(html).toContain("One session with all 3 lines");
    expect(html.match(/class="ml-row"/g)).toHaveLength(3);
    expect(html).toContain("mindflock/rate-limit");
    expect(html).toContain("show the plan name on the billing page");
    expect(html).not.toContain("new-many-wait");
  });

  it("with one session chosen: no rows, one line that says so", () => {
    const html = renderToStaticMarkup(h(ManyLines, { state: state(THREE, "one"), names: [], room: null }));
    expect(html).not.toContain('class="ml-row"');
    expect(html).toContain("one branch; the agent gets every line");
  });

  it("over this computer's room, says the rest wait their turn", () => {
    const html = renderToStaticMarkup(h(ManyLines, { state: state(THREE), names: [], room: 2 }));
    expect(html).toContain('id="new-many-wait"');
    expect(html).toContain("the other one waits its turn");
  });

  it("draws nothing for one task", () => {
    expect(renderToStaticMarkup(h(ManyLines, { state: state("one task"), names: [], room: null }))).toBe("");
  });
});

const base = (over: Partial<NewWorkWindowProps> = {}): NewWorkWindowProps => ({
  text: THREE,
  setText: () => {},
  onStart: () => {},
  sendTo: null,
  hint: null,
  onSendInstead: () => {},
  agent: { program: "claude", label: "Claude Code", entries: [] },
  account: null,
  folder: { general: false, label: "acme-api", entries: [] },
  computer: null,
  route: "none",
  onRoute: () => {},
  plans: [],
  routeWhose: "",
  startNote: "",
  recent: [],
  onRecent: () => {},
  onMore: () => {},
  onCancel: () => {},
  onIdea: () => {},
  onSchedule: () => {},
  onClose: () => {},
  ...over,
});

describe("New's screen with several lines", () => {
  it("is '3 new sessions' with 'Start 3 sessions ↵'", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ many: state(THREE), manyNames: ["a", "b", "c"] })));
    expect(html).toContain("3 new sessions");
    expect(html).toContain("Start 3 sessions");
    expect(html).toContain('id="new-many"');
  });

  it("with 'One session with all 3 lines': New session and Start", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ many: state(THREE, "one") })));
    expect(html).toContain(NEW_TITLE);
    expect(html).not.toContain("Start 3 sessions");
    expect(html).toMatch(/id="new-describe-start"[^>]*>Start </);
  });

  it("one line behaves as before: New session, Start, no block", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text: "fix the flaky login test", many: state("fix the flaky login test") })));
    expect(html).toContain(NEW_TITLE);
    expect(html).toMatch(/id="new-describe-start"[^>]*>Start </);
    expect(html).not.toContain('id="new-many"');
  });

  it("a send (@name) never shows the switch", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text: "@api-auth a\nb", sendTo: "api-auth" })));
    expect(html).not.toContain('id="new-many"');
  });

  it("past the most one Start makes, Start is off", () => {
    const text = Array.from({ length: MANY_MAX + 1 }, (_, i) => "task number " + i).join("\n");
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ text, many: state(text) })));
    expect(html).toMatch(/<button[^>]*id="new-describe-start"[^>]*disabled/);
  });
});

describe("the wiring", () => {
  it("starts them with one POST /api/instances/batch carrying the start path's body", () => {
    expect(SUBMIT).toContain('"/api/instances/batch"');
    expect(SUBMIT).toMatch(/tasks: many\.tasks, request_id: many\.requestId/);
    // The same route, the same `from`, the same Auto placement as one start.
    const post = SUBMIT.slice(SUBMIT.indexOf("const postMany"), SUBMIT.indexOf("const submit = async"));
    expect(post).toContain('body.plan = route || "none"');
    expect(post).toContain('body.from = "new"');
    expect(post).toContain('body.place = "auto"');
    expect(post).toContain("withMemoryConfirm(");
    expect(post).toContain("startedWords(");
  });

  it("the same tasks keep one request id, so a second press starts nothing", () => {
    // The tasks with each line's own project (lib/linePlaces): a changed
    // pick is a new start, the same ones the same.
    expect(DIALOG).toContain("const tasks = batchTasks(many.tasks, linePicks);\n      const key = JSON.stringify([device, tasks]);");
    expect(DIALOG).toMatch(/if \(manyRequest\.current\.key !== key\)/);
    expect(DIALOG).toContain("setKeeping(true);\n      void submitMany(");
  });
});
