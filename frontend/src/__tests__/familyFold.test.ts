/** Workers fold under their parent on the rail by default (lib/familyFold).
 *
 * Pinned: the fold rule (folded unless opened), which rows a fold hides, the
 * parent's mark ("N workers", and how many of the hidden workers need you —
 * from the SAME Needs you list the bell and To-do read), the planted case (a
 * folded parent over one asking worker shows "1 needs you" and the worker is
 * still on the bell's list) and its control (no worker asking → no mark), and
 * that the rail and the row really use them. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import sidebarSrc from "../components/sidebar/Sidebar.tsx?raw";
import rowSrc from "../components/sidebar/SidebarRow.tsx?raw";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { familyMarks, hideFoldedFamilies, isFamilyFolded, needsText, workersText } = await import("../lib/familyFold");
type FoldEntry = import("../lib/familyFold").FoldEntry;
const { needsYouRows } = await import("../lib/needsYou");

const e = (title: string, parent = "", device = ""): FoldEntry => ({
  key: title,
  inst: { title, parent, device: device || undefined },
});
// orch → a, b;  a → a1 (a grand-child);  solo stands alone;  w is a window row.
const RAIL: FoldEntry[] = [e("orch"), e("a", "orch"), e("a1", "a"), e("b", "orch"), e("solo"), { key: "w" }];
const keys = (l: FoldEntry[]) => l.map((x) => x.key);
const NONE: ReadonlySet<string> = new Set();
const folded = (opened: ReadonlySet<string>) => (p: string) => isFamilyFolded(p, opened);

describe("the fold rule: workers are folded unless opened", () => {
  it("folds every parent by default", () => {
    expect(isFamilyFolded("orch", NONE)).toBe(true);
    expect(keys(hideFoldedFamilies(RAIL, folded(NONE)))).toEqual(["orch", "solo", "w"]);
  });

  it("an opened parent shows its workers; a worker it opened stays folded", () => {
    expect(isFamilyFolded("orch", new Set(["orch"]))).toBe(false);
    expect(keys(hideFoldedFamilies(RAIL, folded(new Set(["orch"]))))).toEqual(["orch", "a", "b", "solo", "w"]);
    expect(keys(hideFoldedFamilies(RAIL, folded(new Set(["orch", "a"]))))).toEqual(RAIL.map((x) => x.key));
  });

  it("is the same list when nothing is folded", () => {
    expect(hideFoldedFamilies(RAIL, new Set())).toBe(RAIL);
    expect(hideFoldedFamilies(RAIL, folded(new Set(["orch", "a"])))).toBe(RAIL);
  });

  it("never hides the focused session", () => {
    expect(keys(hideFoldedFamilies(RAIL, folded(NONE), "a1"))).toEqual(["orch", "a1", "solo", "w"]);
  });

  it("ignores a parent that is not on this rail, and another device's rows", () => {
    const rail = [e("x", "gone"), e("r", "orch", "laptop"), e("orch")];
    expect(keys(hideFoldedFamilies(rail, folded(NONE)))).toEqual(["x", "r", "orch"]);
  });

  it("survives a parent cycle", () => {
    const rail = [e("p", "q"), e("q", "p")];
    expect(keys(hideFoldedFamilies(rail, new Set(["z"])))).toEqual(["p", "q"]);
    expect(() => familyMarks(rail, NONE, NONE)).not.toThrow();
  });
});

describe("the parent's mark", () => {
  it("counts direct workers and hides every descendant", () => {
    const m = familyMarks(RAIL, NONE, NONE);
    expect(m.get("orch")).toEqual({ workers: 2, hidden: ["a", "a1", "b"], needs: [], folded: true });
    expect(m.get("a")).toEqual({ workers: 1, hidden: ["a1"], needs: [], folded: true });
    expect(m.has("solo")).toBe(false);
    expect(familyMarks(RAIL, new Set(["orch"]), NONE).get("orch")?.folded).toBe(false);
  });

  it("counts a grand-worker that needs you on every folded ancestor", () => {
    const m = familyMarks(RAIL, NONE, new Set(["a1"]));
    expect(m.get("orch")?.needs).toEqual(["a1"]);
    expect(m.get("a")?.needs).toEqual(["a1"]);
  });

  it("says it in words", () => {
    expect(workersText(1)).toBe("1 worker");
    expect(workersText(3)).toBe("3 workers");
    expect(needsText(1)).toBe("1 needs you");
    expect(needsText(2)).toBe("2 need you");
  });
});

// The bell's / To-do's own list, built from real rows: the fold must never be
// what decides whether a request reaches you.
const NOW = Date.now() / 1000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, status: "running", activity: "idle", stage: "agent", branch: "", activity_since: NOW - 60, ...extra }) as Instance;
const asking = { asking: { kind: "question", text: "Redis or in-memory?", ts: NOW } as Instance["asking"] };

function railOf(instances: Instance[]) {
  const list = instances.map((i) => ({ key: i.title, inst: i }));
  const needs = new Set(needsYouRows({ instances }).map((r) => r.title));
  return { list, needs };
}

describe("planted: a folded parent over one worker that asks", () => {
  const instances = [
    inst("orch", { activity: "working" }),
    inst("w-api", { parent: "orch", activity: "working" }),
    inst("w-ui", { parent: "orch", ...asking }),
    inst("solo"),
  ];
  const { list, needs } = railOf(instances);

  it("the worker is on the bell's / To-do's Needs you list", () => {
    expect(needs.has("w-ui")).toBe(true);
  });

  it("the fold hides the worker's row…", () => {
    expect(keys(hideFoldedFamilies(list, folded(NONE)))).toEqual(["orch", "solo"]);
  });

  it("…and the parent's row shows needs-you count 1, naming it", () => {
    const m = familyMarks(list, NONE, needs).get("orch")!;
    expect(m.folded).toBe(true);
    expect(m.workers).toBe(2);
    expect(m.needs).toEqual(["w-ui"]);
    expect(needsText(m.needs.length)).toBe("1 needs you");
  });

  it("opening the family (or focusing the worker) draws the worker again", () => {
    expect(keys(hideFoldedFamilies(list, folded(new Set(["orch"]))))).toContain("w-ui");
    expect(keys(hideFoldedFamilies(list, folded(NONE), "w-ui"))).toContain("w-ui");
  });
});

describe("control: a folded parent whose workers ask nothing", () => {
  const instances = [
    inst("orch", { activity: "working" }),
    inst("w-api", { parent: "orch", activity: "working" }),
    inst("w-ui", { parent: "orch" }),
  ];
  const { list, needs } = railOf(instances);

  it("no worker is on the Needs you list, and the parent carries no mark", () => {
    expect(needs.has("w-api") || needs.has("w-ui")).toBe(false);
    const m = familyMarks(list, NONE, needs).get("orch")!;
    expect(m.folded).toBe(true);
    expect(m.needs).toEqual([]);
  });
});

describe("the rail and the row use it", () => {
  it("folds before the rail is numbered, with the focused session kept", () => {
    const src = sidebarSrc as string;
    // Every device's section folds the same way (components/sidebar/railPin
    // wraps this module so a remote family folds too), before numbering.
    const at = src.indexOf("const folded = foldFamilies(full, opened, ui.focused, needsSet, foldedTeams);");
    expect(at).toBeGreaterThan(-1);
    expect(at).toBeLessThan(src.indexOf("const localSplit = splitRail(local.rest"));
    // The marks are computed over the UNFOLDED rows, from the bell's list.
    expect(src).toMatch(/familyMarksOf\(allRows\.map\(.*\), opened, needsSet, foldedTeams\)/);
  });

  it("the row's toggle is a chevron with the worker count, and the mark opens the first worker", () => {
    const row = rowSrc as string;
    expect(row).toContain('className="fold-kids"');
    expect(row).toContain('<Icon name={folded ? "chev-r" : "chev-d"} size={12} />');
    expect(row).toContain("{workersText(kids.length)}");
    // With the team's size: four or fewer start open (SPEC §5.2.2).
    expect(row).toContain("useFamilyOpen.getState().toggle(title, kids.length)");
    // An attention StateChip (components/ui/StateChip), a button.
    expect(row).toContain('className={"fold-needs " + stateChipClass("attention", "sm")}');
    expect(row).toContain("selectSession(foldNeeds[0])");
    expect(row).toContain("{needsText(foldNeeds.length)}");
  });
});
