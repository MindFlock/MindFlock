import { describe, it, expect } from "vitest";
import {
  dropId,
  ideasRefreshOn,
  moveId,
  pasteSplitCount,
  splitPaste,
  splitQuestion,
  statusChip,
  AUTO_KEPT_LINE,
  AUTO_LABEL,
  WAIT_LINE,
  WAIT_TAIL,
  addedWords,
  autoLine,
  defaultWhen,
  holdLine,
  metaWords,
  movedLine,
  onceOf,
  openCount,
  placeWords,
  routeRows,
  routeWords,
  runningRow,
  scheduleBody,
  scheduleName,
  startEntries,
  whenProblem,
  type Idea,
  type IdeasListing,
} from "../components/ideas/ideaWords";
import type { MenuItem } from "../components/ui/Menu";
import { landedViewHash, parseHash, parseViewHash, YOUR_LIST_HASH } from "../lib/surfaceHash";
import TOPBAR from "../components/TopBar.tsx?raw";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import APP from "../App.tsx?raw";
import DIALOG from "../components/ideas/IdeasDialog.tsx?raw";
import TAB from "../components/work/IdeasTab.tsx?raw";
import DECISIONS from "../components/decisions/DecisionsView.tsx?raw";
import RUNNING from "../components/routes/RunningList.tsx?raw";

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

describe("the bus", () => {
  it("refreshes on the bus's ideas.changed only", () => {
    expect(ideasRefreshOn("ideas.changed")).toBe(true);
    expect(ideasRefreshOn("addon.todo.changed")).toBe(false);
    expect(ideasRefreshOn(undefined)).toBe(false);
  });
});

describe("the doors (T-054: Ideas are a section of Your list)", () => {
  it("the upper bar has no Ideas button since 1.0 (SPEC §5.1 \"Gone from the 0.24 top bar\")", () => {
    expect(TOPBAR).not.toContain('id="ideas-btn"');
    expect(TOPBAR).not.toContain('openDialogFor("ideas")');
  });
  it("the palette's Ideas… still opens the \"ideas\" dialog, which lands on Your list scrolled to Ideas", () => {
    expect(PALETTE).toContain('label: "Ideas…"');
    expect(PALETTE).toContain('ui.openDialogFor("ideas")');
    expect(APP).toContain("<IdeasDialog />");
    expect(DIALOG).toContain("closeDialog()");
    expect(DIALOG).toContain("openIdeas()");
    expect(DIALOG).not.toContain("<Modal");
    expect(TAB).toContain('openDecisions({ tab: "todo" })');
    expect(TAB).toContain('getElementById("ideas-section")');
  });
  it("Your list mounts Ideas on its own page", () => {
    expect(DECISIONS).toContain('{tab === "todo" && <IdeasSection />}');
  });
  it("Enter adds, Shift+Enter is a new line, a multi-line paste asks inline (no window.confirm)", () => {
    expect(TAB).toContain('e.key === "Enter" && !e.shiftKey');
    expect(TAB).toContain("splitQuestion(split.n)");
    expect(TAB).not.toMatch(/window\.(confirm|prompt|alert)\(|[^.\w]confirm\(/);
  });
  it("an idea's start goes through /api/ideas/{id}/start, with a route only when one was picked for this start", () => {
    expect(TAB).toContain('ideaPath(idea.id) + "/start", "POST", route === undefined ? undefined : { route }');
  });
  it("Running by itself lists Ideas while the switch is on, and its Stop turns the switch off", () => {
    expect(RUNNING).toContain("<IdeasRunningRow />");
    expect(TAB).toContain('id="ideas-running-stop"');
    expect(TAB).toContain("putSettings({ auto: false })");
  });
  it("Schedule it… makes a one-off in Incoming › Scheduled and takes the idea out of Ideas", () => {
    expect(TAB).toContain('api("/api/templates", { json: scheduleBody(idea, folder, once, laneOfRoute(idea.route)) })');
    expect(TAB).toContain('await call(ideaPath(idea.id), "DELETE")');
    expect(TAB).toContain('openIncoming("scheduled")');
  });
  it("an automatic start makes no toast: only a person's own Start does", () => {
    // The bell's "Started from Ideas" row is lib/quietNews's (auto starts).
    expect(TAB.match(/toast\(/g)?.length).toBe(3); // Start, Schedule it…, Stop
  });
});

describe("the switch, off by default (SPEC §8.4.3)", () => {
  const base = { ideas: [], status_line: "", ready: false, rule: "", running: 0 } as unknown as IdeasListing;
  const off = { ...base, settings: { auto: false, session_limit: 50, weekly_limit: 80, max_running: 1 }, usage: { five_hour: 10, weekly: 5 } };
  const on = { ...off, settings: { ...off.settings, auto: true }, usage: { five_hour: 42, weekly: 20 } };
  it("off: nothing says an idea will start by itself", () => {
    expect(WAIT_LINE).toBe("Ideas wait here until you start one.");
    expect(WAIT_TAIL).toBe("Parking a thought costs nothing and makes no branch.");
    expect(holdLine({ ...off, status_line: "Off: ideas start only when you press Start now." })).toBe("");
    expect(placeWords(0, off)).toBe("");
    expect(runningRow(off)).toBeNull();
    expect(movedLine({ ...off, auto_kept: true })).toBe("");
  });
  it("on: the head line names the rule and the usage now", () => {
    expect(autoLine(on)).toBe("Ideas start by themselves, one at a time, while Claude is under 50% of its 5-hour window. Now 42%.");
    expect(autoLine({ ...on, settings: { ...on.settings, max_running: 2 }, usage: { five_hour: null, weekly: null } })).toBe(
      "Ideas start by themselves, up to 2 at a time, while Claude is under 50% of its 5-hour window."
    );
    expect(AUTO_LABEL).toBe("Start ideas by themselves when usage is low");
  });
  it("on: a held picker says why, unless it is only the window the line names", () => {
    expect(holdLine({ ...on, status_line: "Waiting: 1 idea is already running (max 1)." })).toMatch(/already running/);
    expect(holdLine({ ...on, ready: true, status_line: "Ready: the next idea starts within a minute." })).toBe("");
  });
  it("on: each row says its place in line", () => {
    expect(placeWords(0, { ...on, ready: true })).toBe("starts next");
    expect(placeWords(0, on)).toBe("1 in line");
    expect(placeWords(2, on)).toBe("3 in line");
  });
  it("on: Running by itself gets a row for Ideas", () => {
    const l = { ...on, ideas: [{ status: "waiting" }, { status: "waiting" }, { status: "done" }] as Idea[] };
    expect(runningRow(l)).toEqual({ name: "Ideas", what: "Starts one at a time while Claude is under 50% · 2 waiting" });
  });
  it("an updating person whose ideas still start by themselves is told once", () => {
    expect(movedLine({ ...on, auto_kept: true })).toBe(AUTO_KEPT_LINE);
    expect(AUTO_KEPT_LINE).toBe("Your ideas still start by themselves. Turn that off in Your list.");
    expect(movedLine({ ...on, auto_kept: false })).toBe("");
  });
});

describe("a row's words", () => {
  const now = 1_800_000_000;
  it("says when it was added and where", () => {
    expect(addedWords(now - 10, now)).toBe("added just now");
    expect(addedWords(now - 3 * 3600, now)).toBe("added 3 h ago");
    expect(addedWords(now - 86400 - 5, now)).toBe("added yesterday");
    expect(addedWords(now - 2 * 86400, now)).toBe("added 2 days ago");
    expect(metaWords({ created: now - 2 * 86400, repo: "/Users/me/acme-api" }, now)).toBe("added 2 days ago · acme-api");
    expect(metaWords({ created: now - 2 * 86400, repo: "" }, now)).toBe("added 2 days ago");
  });
  it("names its route", () => {
    const plans = [{ id: "p1", name: "Ship it" }];
    expect(routeWords("", plans)).toBe("Just the agent");
    expect(routeWords("none", plans)).toBe("Just the agent");
    expect(routeWords("p1", plans)).toBe("Ship it");
    expect(routeWords("builtin:lane-pr", [])).toBe("Open a PR");
    expect(routeWords("gone", plans)).toBe("gone");
  });
  it("counts what is still to do", () => {
    expect(openCount([{ status: "waiting" }, { status: "started" }, { status: "done" }, { status: "dropped" }])).toBe(2);
  });
});

describe("Start ▾", () => {
  const items = {
    chips: [
      { id: "none", label: "Just the agent" },
      { id: "p1", label: "Ship it" },
    ],
    more: [{ id: "p2", label: "Docs review" }],
  };
  it("another route (this start only) · Schedule it… · Delete", () => {
    const calls: string[] = [];
    const entries = startEntries({
      items,
      route: "p1",
      routeName: "Ship it",
      start: (id) => calls.push("start:" + id),
      schedule: () => calls.push("schedule"),
      remove: () => calls.push("delete"),
    });
    const rows = entries.filter((e): e is MenuItem => e.kind !== "group");
    expect(rows.map((r) => r.label)).toEqual(["Just the agent", "Ship it", "More routes", "Schedule it…", "Delete"]);
    expect(rows.find((r) => r.label === "Ship it")?.checked).toBe(true);
    expect(rows.find((r) => r.label === "Delete")?.danger).toBe(true);
    rows[0].onSelect?.();
    rows[2].submenu?.filter((e): e is MenuItem => e.kind !== "group")[0].onSelect?.();
    rows[3].onSelect?.();
    rows[4].onSelect?.();
    expect(calls).toEqual(["start:none", "start:p2", "schedule", "delete"]);
    expect(entries[0]).toEqual({ kind: "group", label: "Start on another route. It keeps Ship it for next time." });
  });
  it("an idea with no route checks Just the agent", () => {
    const rows = routeRows(items, "", () => {}).filter((e): e is MenuItem => e.kind !== "group");
    expect(rows[0].checked).toBe(true);
  });
});

describe("Schedule it…", () => {
  it("starts at tomorrow 9:00 and refuses a time gone by", () => {
    expect(defaultWhen(new Date(2026, 11, 31, 15, 0))).toEqual({ date: "2027-01-01", time: "09:00" });
    expect(onceOf("2027-01-01", "09:00")).toBe("2027-01-01T09:00");
    expect(onceOf("tomorrow", "09:00")).toBe("");
    expect(whenProblem("", new Date())).toBe("Pick a date and a time");
    expect(whenProblem("2020-01-01T09:00", new Date(2026, 0, 1))).toBe("That time has already passed");
    expect(whenProblem("2027-01-01T09:00", new Date(2026, 0, 1))).toBe("");
  });
  it("is a one-off template that keeps a lane route as its autopilot", () => {
    expect(scheduleBody({ text: "Cache the pricing table\nmore words" }, "/r", "2027-01-01T09:00")).toEqual({
      name: "Cache the pricing table",
      prompt: "Cache the pricing table\nmore words",
      repo_path: "/r",
      schedule: { once: "2027-01-01T09:00" },
    });
    expect(scheduleBody({ text: "x" }, "/r", "2027-01-01T09:00", "pr").autopilot).toBe("pr");
    expect(scheduleBody({ text: "x" }, "/r", "2027-01-01T09:00", "merge").autopilot).toBeUndefined();
    expect(scheduleName("a".repeat(80)).length).toBe(58);
  });
});

describe("Your list's address", () => {
  it("#your-list lands on Needs you › Your list and keeps saying so", () => {
    const v = parseViewHash("#your-list");
    expect(v).toEqual({ view: "decisions", focus: "", page: "your-list" });
    expect(landedViewHash(v!, "#needs-you")).toBe(YOUR_LIST_HASH);
  });
  it("#new/ideas (New's Ideas before 1.0) redirects to #your-list, not New", () => {
    expect(parseHash("#new/ideas")).toBeNull();
    const v = parseViewHash("#new/ideas");
    expect(v).toEqual({ view: "decisions", focus: "", page: "your-list" });
    expect(landedViewHash(v!, "#needs-you")).toBe("#your-list");
    // The other doors are as they were.
    expect(parseHash("#new")).toEqual({ name: "new-session", target: null });
    expect(parseViewHash("#needs-you")).toEqual({ view: "decisions", focus: "" });
  });
});
