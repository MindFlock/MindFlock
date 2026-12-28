/** New never changes the project you had without saying so (judge 4
 * daily, finding 1, a blocker): typing "Add rate limiting to the public
 * API" as a second line moved EVERY line to acme-api, silently, and it
 * stuck for the next New.
 *
 * What is pinned: a guess from the box's words never moves the folder chip
 * (page 1 asks no guess for the chip; the form's guess, which its Where row
 * says, goes back at the next opening); each line is guessed by itself and
 * says another project on that line ("Looks like acme-api · Use
 * acme-api"); a picked line reads "in acme-api · Undo" and goes to the batch
 * start as {task, repo_path}, the others as they were, so three tasks in two
 * repositories are one Start. The vitest environment is node: components
 * render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ManyLines, lineCount, lineTasks, type ManyLinesState } from "../components/work/ManyLines";
import { NewWorkWindow, type NewWorkWindowProps } from "../components/work/NewWorkWindow";
import { batchTasks, inPlace, looksLike, otherPlace, placeWords } from "../lib/linePlaces";
import { code } from "./sourceText";

const WEB = "/work/acme-web";
const API = "/work/acme-api";
const apiGuess = { kind: "repo" as const, path: API, name: "acme-api", why: "“API” is named" };

describe("a line's other project", () => {
  it("is a repository that is not the chip's", () => {
    expect(otherPlace(apiGuess, WEB, false)).toEqual({ path: API, name: "acme-api" });
    expect(otherPlace(apiGuess, API, false)).toBeNull();
    expect(otherPlace(apiGuess, API + "/", false)).toBeNull();
    // The chip says General: any repository is another project.
    expect(otherPlace(apiGuess, API, true)).toEqual({ path: API, name: "acme-api" });
  });

  it("is never General, and nothing without a guess", () => {
    expect(otherPlace({ kind: "general", path: "", name: "", why: "", confident: true }, WEB, false)).toBeNull();
    expect(otherPlace(null, WEB, false)).toBeNull();
    expect(otherPlace({ ...apiGuess, path: "" }, WEB, false)).toBeNull();
  });

  it("speaks the top box's words for a place", () => {
    expect(looksLike("acme-api")).toBe("Looks like acme-api");
    expect(placeWords("acme-api")).toBe("Use acme-api");
    expect(inPlace("acme-api")).toBe("in acme-api");
  });
});

describe("one Start for tasks in two repositories", () => {
  const T = ["Fix the footer links on the pricing page", "Add rate limiting to the public API", "Show the plan name on billing"];
  it("sends a picked line with its folder and every other line as it was", () => {
    expect(batchTasks(T, { [T[1]]: { path: API, name: "acme-api" } })).toEqual([T[0], { task: T[1], repo_path: API }, T[2]]);
    expect(batchTasks(T, {})).toEqual(T);
  });
});

const TWO = "Fix the footer links on the pricing page\nAdd rate limiting to the public API";
const state = (text: string): ManyLinesState => {
  const tasks = lineTasks(text);
  return { tasks, lines: lineCount(text), shown: tasks.length >= 2, choice: "many", many: tasks.length >= 2, choose: () => {}, onPaste: () => {}, keepOne: () => {} };
};

describe("the rows say a line's project on that line", () => {
  it("only the line whose words point elsewhere says it, with its choice", () => {
    const html = renderToStaticMarkup(
      h(ManyLines, {
        state: state(TWO),
        names: ["a", "b"],
        room: null,
        places: [
          { other: null, picked: null },
          { other: { path: API, name: "acme-api" }, picked: null },
        ],
        onPlace: () => {},
      })
    );
    const rows = html.split('class="ml-row"').slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0]).not.toContain("ml-place");
    expect(rows[1]).toContain("Looks like acme-api");
    expect(rows[1]).toMatch(/<button[^>]*ml-place-pick[^>]*>Use acme-api</);
  });

  it("a picked line reads where it starts, with Undo", () => {
    const html = renderToStaticMarkup(
      h(ManyLines, {
        state: state(TWO),
        names: ["a", "b"],
        room: null,
        places: [
          { other: null, picked: null },
          { other: { path: API, name: "acme-api" }, picked: { path: API, name: "acme-api" } },
        ],
        onPlace: () => {},
      })
    );
    const row = html.split('class="ml-row"')[2];
    expect(row).toContain("<b>in acme-api</b>");
    expect(row).toMatch(/<button[^>]*ml-place-undo[^>]*>Undo</);
    expect(row).not.toContain("Looks like");
  });
});

const base = (over: Partial<NewWorkWindowProps> = {}): NewWorkWindowProps => ({
  text: "Add rate limiting to the public API",
  setText: () => {},
  onStart: () => {},
  sendTo: null,
  hint: null,
  onSendInstead: () => {},
  agent: { program: "claude", label: "Claude Code", entries: [] },
  account: null,
  folder: { general: false, label: "acme-web", entries: [] },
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

describe("one line", () => {
  it("says its other project under the box and keeps the chip where it was", () => {
    const html = renderToStaticMarkup(h(NewWorkWindow, base({ many: state("Add rate limiting to the public API"), onePlace: { name: "acme-api", onPick: () => {} } })));
    expect(html).toContain('id="new-line-place"');
    expect(html).toContain("Looks like acme-api");
    expect(html).toMatch(/id="new-line-place-pick"[^>]*>Use acme-api</);
    expect(html).toContain("acme-web");
  });
});

describe("the dialog's wiring", () => {
  const src = code("components/dialogs/NewSessionDialog.tsx");
  const guessEffect = src.slice(src.indexOf('"/api/repo-guess"') - 600, src.indexOf('"/api/repo-guess"') + 900);

  it("asks no guess for the chip on page 1", () => {
    expect(guessEffect).toMatch(/if \(!open \|\| runMode \|\| batch \|\| page === 1\) return;/);
    expect(guessEffect).not.toMatch(/page === 1 \? describe/);
  });

  it("puts back at the next opening a folder only the form's guess moved", () => {
    expect(src).toMatch(/const moved = guessMoved\.current;\s*guessMoved\.current = null;\s*if \(moved && !placePicked\.current && !folderTouched\.current\)/);
    expect(src).toMatch(/if \(!guessMoved\.current\) guessMoved\.current = \{ \.\.\.folderNow\.current \}/);
  });

  it("starts every line in one batch, a picked line with its own folder", () => {
    expect(src).toMatch(/const tasks = batchTasks\(many\.tasks, linePicks\);/);
    expect(src).toMatch(/submitMany\(\{ tasks, requestId/);
  });

  it("guesses each line by itself, never from the whole box", () => {
    expect(src).toMatch(/useLineGuesses\(boxLines,/);
    expect(src).toMatch(/otherPlace\(lineGuesses\[t\], folderPath, general\)/);
  });
});

describe("Use acme-api only moves the line (judge 7 newcomer 9)", () => {
  it("never says Start: it starts nothing, and Enter starts it there", async () => {
    const { code } = await import("./sourceText");
    const lp = code("lib/linePlaces.ts");
    expect(lp).not.toMatch(/"Start it in "/);
    const nsd = code("components/dialogs/NewSessionDialog.tsx");
    expect(nsd).toMatch(/pickPlace\(\{ kind: "repo", path: o\.path, label: o\.name, why: "", guessed: false \}\);\n\s*describeRef\.current\?\.focus\(\);/);
  });
});
