import { describe, it, expect } from "vitest";
import {
  dropId,
  headLine,
  ideasRefreshOn,
  moveId,
  pasteSplitCount,
  splitPaste,
  splitQuestion,
  statusChip,
  tally,
} from "../components/ideas/ideaWords";
import TOPBAR from "../components/TopBar.tsx?raw";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import APP from "../App.tsx?raw";
import DIALOG from "../components/ideas/IdeasDialog.tsx?raw";

describe("pasting several lines", () => {
  it("splits one idea a line, list markers and blank lines dropped", () => {
    const text = "- Dark mode\n\n* Faster tests  \n1. Docs pass\n2) Retry button\n• Sound\n[ ] Export\n- [x] Import";
    expect(splitPaste(text)).toEqual(["Dark mode", "Faster tests", "Docs pass", "Retry button", "Sound", "Export", "Import"]);
  });

  it("asks only for two lines or more", () => {
    expect(pasteSplitCount("one idea")).toBe(0);
    expect(pasteSplitCount("one idea\n\n")).toBe(0);
    expect(pasteSplitCount("a\r\nb\r\nc")).toBe(3);
    expect(splitQuestion(3)).toBe("Add as 3 ideas?");
  });

  it("keeps words that only look like markers mid-line", () => {
    expect(splitPaste("Fix the - in titles\n3D view")).toEqual(["Fix the - in titles", "3D view"]);
  });
});

describe("the status chip", () => {
  it("says Waiting / Running in <session> / Done", () => {
    expect(statusChip({ status: "waiting", session: "" })).toEqual({ label: "Waiting", kind: "waiting" });
    expect(statusChip({ status: "started", session: "dark-mode" }, (t) => t.toUpperCase())).toEqual({
      label: "Running in DARK-MODE",
      kind: "running",
    });
    expect(statusChip({ status: "started", session: "" }).kind).toBe("starting");
    expect(statusChip({ status: "done", session: "x" }).label).toBe("Done");
    expect(statusChip({ status: "dropped", session: "" }).label).toBe("Dropped");
  });
});

describe("reordering", () => {
  const ids = ["a", "b", "c", "d"];
  it("moves up and down, clamped at the ends", () => {
    expect(moveId(ids, "c", -1)).toEqual(["a", "c", "b", "d"]);
    expect(moveId(ids, "a", -1)).toBe(ids);
    expect(moveId(ids, "d", 1)).toBe(ids);
    expect(moveId(ids, "zz", 1)).toBe(ids);
  });
  it("drops onto another row's place", () => {
    expect(dropId(ids, "d", "a")).toEqual(["d", "a", "b", "c"]);
    expect(dropId(ids, "a", "c")).toEqual(["b", "c", "a", "d"]);
    expect(dropId(ids, "a", "a")).toBe(ids);
  });
});

describe("the head line", () => {
  const rule = "Picks up the next idea when the 5-hour window is under 60%, the week under 80%, and there's room.";
  it("shows the live reason while waiting or off, the rule when ready or empty", () => {
    expect(headLine({ status_line: "Waiting: the 5-hour window is 72% used (limit 60%).", rule, ready: false })).toContain("72%");
    expect(headLine({ status_line: "Off: ideas start only when you press Start now.", rule, ready: false })).toMatch(/^Off/);
    expect(headLine({ status_line: "Ready: the next idea starts within a minute.", rule, ready: true })).toBe(rule);
    expect(headLine({ status_line: "Nothing waiting. Add an idea.", rule, ready: false })).toBe(rule);
    expect(headLine(null)).toBe("");
  });
  it("tallies the list", () => {
    expect(tally([])).toBe("No ideas yet");
    expect(tally([{ status: "waiting" }, { status: "waiting" }, { status: "started" }, { status: "done" }, { status: "dropped" }])).toBe(
      "2 waiting · 1 running · 1 done"
    );
  });
  it("refreshes on the bus's ideas.changed only", () => {
    expect(ideasRefreshOn("ideas.changed")).toBe(true);
    expect(ideasRefreshOn("addon.todo.changed")).toBe(false);
    expect(ideasRefreshOn(undefined)).toBe(false);
  });
});

describe("the doors", () => {
  it("the top bar's Ideas sits between Schedule and Settings, folds into ⋯, opens the dialog", () => {
    const sc = TOPBAR.indexOf('id="schedule-btn"');
    const id = TOPBAR.indexOf('id="ideas-btn"');
    const se = TOPBAR.indexOf('id="settings-btn"');
    expect(sc > 0 && sc < id && id < se).toBe(true);
    expect(TOPBAR).toContain('data-fold="ideas"');
    expect(TOPBAR).toContain('{ key: "ideas", label: "Ideas"');
    expect(TOPBAR).toContain('ui.openDialogFor("ideas")');
  });
  it("the palette has Ideas… and the app mounts the dialog", () => {
    expect(PALETTE).toContain('label: "Ideas…"');
    expect(PALETTE).toContain('ui.openDialogFor("ideas")');
    expect(APP).toContain("<IdeasDialog />");
  });
  it("Enter adds, Shift+Enter is a new line, a multi-line paste asks inline (no window.confirm)", () => {
    expect(DIALOG).toContain('e.key === "Enter" && !e.shiftKey');
    expect(DIALOG).toContain("splitQuestion(split.n)");
    expect(DIALOG).not.toMatch(/window\.(confirm|prompt|alert)\(|[^.\w]confirm\(/);
  });
});
