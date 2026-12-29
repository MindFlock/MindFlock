/** The rail's tick boxes, the one Delete question's split, and where the
 * rail goes after several rows leave (sidebar/rowPick, lib/deleteCheck,
 * sidebar/railPlace, sidebar/Selection isDeleteKey). */
import { beforeEach, describe, expect, it } from "vitest";
import { useUi } from "../state/store";
import { pickLabelOf, pickStateOf, pressGroup, pressPick, toggledGroup } from "../components/sidebar/rowPick";
import { deleteAskButtons, deleteLoses, splitForDelete } from "../lib/deleteCheck";
import { nextAfter } from "../components/sidebar/railPlace";
import { isDeleteKey } from "../components/sidebar/Selection";

const keys = { ctrlKey: false, metaKey: false, shiftKey: false, altKey: false };

describe("tick boxes", () => {
  beforeEach(() => useUi.setState({ bulkSelected: new Set(), bulkAnchor: null, bulkMode: false, railOrder: ["a", "lead", "w1", "w2", "b"] }));

  it("say all, some or none of a group", () => {
    expect(pickStateOf(new Set(), ["a"])).toBe("off");
    expect(pickStateOf(new Set(["lead"]), ["lead", "w1"])).toBe("some");
    expect(pickStateOf(new Set(["lead", "w1"]), ["lead", "w1"])).toBe("on");
    expect(pickStateOf(new Set(["x"]), [])).toBe("off");
  });

  it("a press ticks the whole group, or lets it all go when all were ticked", () => {
    expect([...toggledGroup(new Set(["lead"]), ["lead", "w1"])].sort()).toEqual(["lead", "w1"]);
    expect([...toggledGroup(new Set(["lead", "w1", "a"]), ["lead", "w1"])]).toEqual(["a"]);
  });

  it("a row's box ticks it (a lead's with its workers) and turns select mode on", () => {
    pressPick("a", ["a"]);
    expect([...useUi.getState().bulkSelected]).toEqual(["a"]);
    expect(useUi.getState().bulkMode).toBe(true);
    pressPick("lead", ["lead", "w1", "w2"]);
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "lead", "w1", "w2"]);
    pressPick("a", ["a"]);
    expect(useUi.getState().bulkSelected.has("a")).toBe(false);
  });

  it("Shift ticks the run from the last tick", () => {
    pressPick("a", ["a"]);
    pressPick("w2", ["w2"], true);
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "lead", "w1", "w2"]);
  });

  it("a header's box ticks every session of that computer, then lets them go", () => {
    pressGroup(["a", "b"]);
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "b"]);
    pressGroup(["a", "b"]);
    expect(useUi.getState().bulkSelected.size).toBe(0);
  });

  it("names what it ticks", () => {
    expect(pickLabelOf("api-auth", 0, "off")).toBe("Select api-auth");
    expect(pickLabelOf("lead", 3, "some")).toBe("Select lead and its 3 workers");
    expect(pickLabelOf("lead", 1, "on")).toBe("Unselect lead and its 1 worker");
  });
});

describe("the one Delete question", () => {
  const row = (title: string, extra: object = {}) => ({ title, ...extra });

  it("names what each would lose, the checks of a single Delete", () => {
    expect(deleteLoses(row("a"), { state: "idle" })).toEqual([]);
    expect(deleteLoses(row("a"), { state: "working" })).toEqual(["its agent is mid-turn"]);
    expect(deleteLoses(row("a"), { state: "asks" })).toEqual(["its agent is asking you something"]);
    expect(deleteLoses(row("a", { diff_stat: { uncommitted: { files: 3 } } }), { state: "idle" })).toEqual(["3 files nobody committed"]);
    expect(deleteLoses(row("a", { stage: "committed" }), { state: "idle" })).toEqual(["commits never pushed"]);
    expect(deleteLoses(row("a", { stage: "pr", pr_merged: false }), { state: "idle" })).toEqual(["pushed work not merged yet"]);
    expect(deleteLoses(row("a", { stage: "pr", pr_merged: true }), { state: "idle" })).toEqual([]);
    expect(deleteLoses(row("a"), { state: "idle", risk: { title: "a", branch: "b", commits: 2 } })).toEqual(["2 commits are nowhere else"]);
    // Another computer that could not check its branch: named.
    expect(deleteLoses(row("m::a"), { state: "idle", unchecked: true })).toEqual(["its computer can't check its branch"]);
    // In place: its folder and branch stay, only its agent can lose.
    expect(deleteLoses(row("a", { in_place: true, diff_stat: { uncommitted: { files: 3 } } }), { state: "idle" })).toEqual([]);
    expect(deleteLoses(row("a", { in_place: true }), { state: "working" })).toEqual(["its agent is mid-turn"]);
  });

  it("splits the safe from the ones that would lose something", () => {
    const rows = [row("a"), row("b", { diff_stat: { uncommitted: { files: 1 } } }), row("c"), row("m::d")];
    const st = (t: string) => (t === "c" ? "working" : "idle");
    const s = splitForDelete(rows, st, [], ["m::d"]);
    expect(s.safe).toEqual(["a"]);
    expect(s.risky.map((r) => r.title)).toEqual(["b", "c", "m::d"]);
  });

  it("offers the safe ones, all, or keep", () => {
    expect(deleteAskButtons(12, 10)).toEqual({ verb: "Delete the 10 safe ones", all: "Delete all 12", keep: "Keep them", safeOnly: true });
    expect(deleteAskButtons(12, 12)).toEqual({ verb: "Delete all 12", all: null, keep: "Keep them", safeOnly: false });
    expect(deleteAskButtons(3, 0)).toEqual({ verb: "Delete all 3", all: null, keep: "Keep them", safeOnly: false });
    expect(deleteAskButtons(2, 1).verb).toBe("Delete the 1 safe one");
    expect(deleteAskButtons(1, 0)).toEqual({ verb: "Delete it", all: null, keep: "Keep it", safeOnly: false });
  });
});

describe("after several rows go", () => {
  it("the keyboard goes to the next row that stays, else the one before", () => {
    const order = ["a", "b", "c", "d", "e"];
    expect(nextAfter(order, new Set(["b", "c"]))).toBe("d");
    expect(nextAfter(order, new Set(["b", "e"]))).toBe("c");
    expect(nextAfter(order, new Set(["d", "e"]))).toBe("c");
    expect(nextAfter(order, new Set(order))).toBeNull();
    expect(nextAfter(order, new Set())).toBeNull();
  });

  it("Delete, or Backspace on a Mac, asks; never with a modifier", () => {
    expect(isDeleteKey({ ...keys, key: "Delete" }, false)).toBe(true);
    expect(isDeleteKey({ ...keys, key: "Backspace" }, false)).toBe(false);
    expect(isDeleteKey({ ...keys, key: "Backspace" }, true)).toBe(true);
    expect(isDeleteKey({ ...keys, key: "Delete", ctrlKey: true }, false)).toBe(false);
    expect(isDeleteKey({ ...keys, key: "Delete", shiftKey: true }, false)).toBe(false);
  });
});
