import { describe, expect, it } from "vitest";
import {
  ageText,
  closeLabel,
  groupByParent,
  groupLabel,
  resultLine,
  selectAllSafe,
  tallyLine,
  tickable,
  toClose,
  toggle,
  type Leftover,
} from "../components/tidy/tidyModel";
import { viewForTarget } from "../components/todo/TodoDialog";

function lo(title: string, over: Partial<Leftover> = {}): Leftover {
  return {
    title,
    parent: "lead",
    parent_gone: false,
    kind: "finished",
    action: "close",
    safe: true,
    intake: false,
    reason: "Finished, nothing to lose.",
    branch: "mf/" + title,
    repo: "/repo",
    folder: "/wt/" + title,
    since: 1000,
    age_s: 7200,
    asleep: false,
    report: null,
    held_by: "",
    commits: 0,
    jobs: [],
    ...over,
  };
}

const ITEMS: Leftover[] = [
  lo("lab-odd", { kind: "unmerged", action: "close_keep_branch", safe: false, since: 500, commits: 3 }),
  lo("lab-judge", { kind: "dirty", action: "open", safe: false, since: 600 }),
  lo("lab-logo", { kind: "job", action: "open", safe: false, since: 700 }),
  lo("lab-ref", { since: 400 }),
  lo("sc-25847", { parent: "Mindflock", kind: "ticket_done", since: 900, intake: true }),
  lo("orph", { parent: "old-lead", parent_gone: true, since: 100 }),
];

describe("groupByParent", () => {
  it("groups by parent, oldest pile first, gone parents last, oldest row first", () => {
    const groups = groupByParent(ITEMS);
    expect(groups.map((g) => [g.parent, g.gone])).toEqual([
      ["lead", false],
      ["Mindflock", false],
      ["old-lead", true],
    ]);
    expect(groups[0].items.map((i) => i.title)).toEqual(["lab-ref", "lab-odd", "lab-judge", "lab-logo"]);
  });

  it("keeps a live and a gone parent of the same name apart", () => {
    const groups = groupByParent([lo("a"), lo("b", { parent_gone: true })]);
    expect(groups).toHaveLength(2);
    expect(groupLabel(groups[1])).toBe("lead (parent gone)");
    expect(groupLabel({ parent: "", gone: false })).toBe("No parent");
  });

  it("an empty list has no groups", () => {
    expect(groupByParent([])).toEqual([]);
  });
});

describe("selection", () => {
  it("select all safe ticks only the rows with nothing to lose", () => {
    expect([...selectAllSafe(ITEMS, false)].sort()).toEqual(["lab-ref", "orph", "sc-25847"]);
  });

  it("the keep-branch switch adds the unmerged rows, never a needs-a-look one", () => {
    const sel = selectAllSafe(ITEMS, true);
    expect(sel.has("lab-odd")).toBe(true);
    expect(sel.has("lab-judge")).toBe(false);
    expect(sel.has("lab-logo")).toBe(false);
  });

  it("an uncommitted-changes row can never be ticked", () => {
    const dirty = ITEMS[1];
    expect(tickable(dirty)).toBe(false);
    expect(toggle(new Set(), dirty).has("lab-judge")).toBe(false);
    // Even a stale selection that names it sends nothing for it.
    expect(toClose(ITEMS, new Set(["lab-judge", "lab-ref"]))).toEqual(["lab-ref"]);
  });

  it("toggle ticks and unticks a closable row", () => {
    const on = toggle(new Set(), ITEMS[0]);
    expect(on.has("lab-odd")).toBe(true);
    expect(toggle(on, ITEMS[0]).has("lab-odd")).toBe(false);
  });

  it("a ticked row that left the list is not sent", () => {
    expect(toClose(ITEMS, new Set(["gone-already", "orph"]))).toEqual(["orph"]);
  });
});

describe("words", () => {
  it("the one button counts what it closes", () => {
    expect(closeLabel(0)).toBe("Close finished sessions");
    expect(closeLabel(1)).toBe("Close 1 finished session");
    expect(closeLabel(4)).toBe("Close 4 finished sessions");
  });

  it("the tally says what can go and what needs a look", () => {
    expect(tallyLine(ITEMS)).toBe("3 can close safely · 1 holds unmerged work · 2 need a look");
    expect(tallyLine([])).toBe("");
  });

  it("ages read short", () => {
    expect(ageText(30)).toBe("30s");
    expect(ageText(45 * 60)).toBe("45m");
    expect(ageText(3 * 3600 + 5)).toBe("3h");
    expect(ageText(2 * 86400)).toBe("2d");
  });

  it("the result line names what was refused and why", () => {
    expect(
      resultLine({ closed: [{ title: "a", id: "1", kind: "finished" }], refused: { b: "Uncommitted changes" }, left: [] })
    ).toBe("Closed 1 — reopen any from Recently closed. Not closed: b (Uncommitted changes)");
    expect(resultLine({ closed: [], refused: {}, left: [] })).toBe("Nothing was closed.");
  });
});

describe("To-do dialog targets", () => {
  it("leftovers opens the Left over view; couldnt-do its own", () => {
    expect(viewForTarget("leftovers")).toBe("leftovers");
    expect(viewForTarget("couldnt-do")).toBe("couldnt");
    expect(viewForTarget("some-row-key")).toBeNull();
    expect(viewForTarget(null)).toBeNull();
  });
});
