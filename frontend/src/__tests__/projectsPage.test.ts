/**
 * Projects (update 3): the words the list and the page build from the
 * server's fields (never a status of their own), the `#projects…` address,
 * Tell's draft, and the lower bar: Projects in Reports' place, Reports as its
 * Numbers tab, every old `#reports` link still Reports.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { useUi } from "../state/store";
import { parseViewHash, viewHash } from "../lib/surfaceHash";
import { barItems } from "../components/bars/registry";
import { closeTell, openProjects, openTell, parseProjectsHash, projectsHash, projectsViewHash, useProjectsAt } from "../components/projects/address";
import {
  ageWords,
  countWords,
  forWords,
  ifNoAnswerWords,
  kindsForNew,
  pillWords,
  proofNeeded,
  stateLabel,
  summaryParts,
  touchedWords,
} from "../components/projects/projectWords";
import { draftFrom } from "../components/projects/TellDialog";
import { proofText } from "../components/projects/projectsApi";
import { parseReportsHash } from "../components/reports/address";
import { code } from "./sourceText";
import "../components/projects/ProjectsDoor";
import "../components/reports/ReportsDoor";

beforeEach(() => {
  storage.clear();
  useProjectsAt.setState({ id: "", point: "", tell: null });
});

describe("the words come from the server", () => {
  it("counts a finish line, proposed or agreed, and says when there is none", () => {
    expect(countWords({ true: 4, of: 6, proposed: false })).toBe("4 of 6 true");
    expect(countWords({ true: 0, of: 4, proposed: true })).toBe("0 of 4 proposed points");
    expect(countWords({ true: 0, of: 0, proposed: false })).toBe("No finish line yet");
    expect(countWords(undefined)).toBe("No finish line yet");
  });

  it("uses the server's age words, and only an age it measured when there are none", () => {
    expect(touchedWords({ touched_words: "2 h ago", touched_age_s: 1, touched_at: 1 })).toBe("2 h ago");
    expect(touchedWords({ touched_age_s: 7200, touched_at: 1 })).toBe("2 h ago");
    expect(touchedWords({ touched_age_s: 7200, touched_at: 0 })).toBe("");
    expect([ageWords(10), ageWords(720), ageWords(3 * 86400)]).toEqual(["just now", "12 min ago", "3 d ago"]);
  });

  it("says the state with the server's label, and a plain word only when it has none", () => {
    expect(stateLabel({ word: "you", label: "Waiting on you · 2 d" } as never)).toBe("Waiting on you · 2 d");
    expect(stateLabel({ word: "other" } as never)).toBe("Waits on someone else");
    expect(stateLabel({ word: "no_finish" } as never)).toBe("No finish line yet");
  });

  it("sums up only what is there: no zeros, no 'waits on someone else' when the server sends none", () => {
    const parts = summaryParts({ stuck: 1, you: 3, no_finish: 0, track: 1, done_week: 1 } as never);
    expect(parts.map((p) => p.n + " " + p.words)).toEqual(["1 stuck", "3 wait on you", "1 on track", "1 done this week"]);
    expect(summaryParts({ you: 1, other: 1 } as never).map((p) => p.words)).toEqual(["waits on you", "waits on someone else"]);
  });

  it("names who waits, what proof is missing and the pill", () => {
    expect(forWords(["Sam", "Priya"])).toBe("For Sam and Priya.");
    expect(forWords([])).toBe("");
    expect(proofNeeded(["deployed", "checked_live"])).toBe("Proof needed: deployed and checked live");
    expect(pillWords(7, 3)).toBe("7 projects · 3 wait on you");
    expect(pillWords(1, 0)).toBe("1 project");
    expect(kindsForNew([])).toEqual(["you_said"]);
  });

  it("says what happens with no answer in the server's sentence", () => {
    expect(ifNoAnswerWords({ text: "Nothing happens, it waits. Point 5 waits with it, and so does Sam." })).toBe(
      "If you don’t answer: nothing happens, it waits. Point 5 waits with it, and so does Sam."
    );
    expect(ifNoAnswerWords("it waits")).toBe("If you don’t answer: it waits.");
    expect(ifNoAnswerWords(undefined)).toBe("If you don’t answer: nothing happens, it waits.");
  });
});

describe("the address", () => {
  it("round-trips the list, a project, a point and Tell", () => {
    for (const a of [{ id: "" }, { id: "p-3" }, { id: "p-3", point: "s-1" }, { id: "p-3", tell: "Sam" }, { id: "p 3", tell: "" }]) {
      expect(parseProjectsHash(projectsHash(a))).toEqual(a);
    }
    // The card's link to the finish line, with no point: the project.
    expect(parseProjectsHash("#projects/p-3/finish-line")).toEqual({ id: "p-3" });
    expect(parseProjectsHash("#reports")).toBeNull();
  });

  it("is the view's hash, and Tell opens and closes on the page", () => {
    openProjects({ id: "p-3" });
    expect(useUi.getState().view).toBe("projects");
    expect(projectsViewHash()).toBe("#projects/p-3");
    openTell("Sam");
    expect(projectsViewHash()).toBe("#projects/p-3/tell/Sam");
    closeTell();
    expect(projectsViewHash()).toBe("#projects/p-3");
    expect(viewHash({ view: "projects", skyMode: "flock" as never, focused: null })).toBe("#projects/p-3");
    expect(parseViewHash("#projects/p-3")).toMatchObject({ view: "projects" });
  });

  it("keeps every old Reports link: #reports is still Reports, now Projects' Numbers tab", () => {
    expect(parseReportsHash("#reports/usage")).toEqual({ tab: "usage" });
    expect(parseViewHash("#reports/usage")).toMatchObject({ view: "reports" });
  });
});

describe("Tell", () => {
  it("drafts from the ticked items, with each one's proof", () => {
    const items = [
      { text: "Big exports are live", proof: { id: "f", kind: "fact", text: "Timed live: 38 s", at: 0, age_s: 0, device: null }, new: true, on: true },
      { text: "Support can resend an invoice email.", proof: "You said it works", new: false, on: false },
      { text: "Next: the PDF", new: true, on: true },
    ];
    expect(draftFrom("Sam", "Invoice export", items, [true, false, true])).toBe(
      "Hi Sam, a short update on Invoice export.\n\nBig exports are live (Timed live: 38 s).\nNext: the PDF."
    );
    expect(draftFrom("Sam", "Invoice export", items, [false, false, false])).toBe("");
    expect(proofText(null)).toBe("");
  });

  it("never sends anything: Copy marks told, with Undo", () => {
    const src = code("components/projects/TellDialog.tsx");
    expect(src).toContain("MindFlock never sends this");
    expect(src).toMatch(/markTold\(/);
    expect(src).toMatch(/undoTold\(/);
    expect(src).not.toMatch(/mailto:|fetch\(/);
  });
});

describe("the lower bar", () => {
  it("has Projects in Reports' place, and Reports' own tab is gone", () => {
    const ids = barItems("lower").map((i) => i.id);
    expect(ids).toContain("lower.projects");
    expect(ids).toContain("lower.projects.pages");
    expect(ids).not.toContain("lower.reports");
  });

  it("shows All · Numbers in the middle on Projects and on Numbers", () => {
    const pages = barItems("lower").find((i) => i.id === "lower.projects.pages")!;
    expect(pages.zone).toBe("middle");
    expect(pages.view).toEqual(["projects", "reports"]);
  });
});

describe("In the way: the server's action", () => {
  const way = (extra: object) =>
    ({ text: "The deploy never came. Nobody's move.", whose_move: { who: null }, ...extra }) as never;
  it("is a button only when the server sends words and a place", async () => {
    const { wayAct } = await import("../components/projects/ProjectView");
    expect(wayAct(way({}))).toBeNull();
    expect(wayAct(way({ act: null }))).toBeNull();
    expect(wayAct(way({ act: { label: " ", hash: "#x" } }))).toBeNull();
    expect(wayAct(way({ act: { label: "Ask it", hash: "https://x" } }))).toBeNull();
    expect(wayAct(way({ act: { label: " Ask partner-keys to deploy PR #312 ", hash: "#projects/p-1" } }))).toEqual({
      label: "Ask partner-keys to deploy PR #312",
      hash: "#projects/p-1",
    });
  });
  it("takes the two the server sends for a Stuck project (core.projects._stuck_act)", async () => {
    const { wayAct } = await import("../components/projects/ProjectView");
    expect(wayAct(way({ act: { label: "Open the merged session", hash: "#needs-you/partner-keys" } }))).toEqual({
      label: "Open the merged session",
      hash: "#needs-you/partner-keys",
    });
    expect(wayAct(way({ act: { label: "Start a new session", hash: "#new" } }))).toEqual({ label: "Start a new session", hash: "#new" });
  });
  it("work waiting to ship keeps its session: the button opens its diff (core.projects._ship_act)", async () => {
    const { wayAct } = await import("../components/projects/ProjectView");
    const act = { label: "Open footer-links to ship it", hash: "#needs-you/footer-links", ship: "footer-links" };
    expect(wayAct(way({ act }))).toEqual(act);
    expect(wayAct(way({ act: { ...act, ship: " " } }))).toEqual({ label: act.label, hash: act.hash });
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/ProjectView.tsx");
    expect(src).toContain('useUi.getState().setView("grid");');
    expect(src).toContain("useUi.getState().openDiff(act.ship)");
    expect(src).toContain('onClick={() => doAct(act)}');
  });
  it("a session named on the page opens its tile on the grid, not behind Projects", async () => {
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/openFact.ts");
    expect(src.indexOf('useUi.getState().setView("grid");')).toBeGreaterThan(-1);
    expect(src.indexOf('useUi.getState().setView("grid");')).toBeLessThan(src.indexOf("openSession(t);"));
  });
  it("draws it as the box's primary, and nothing when it is absent", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { InTheWay } = await import("../components/projects/ProjectView");
    const page = (w: object) => ({ in_the_way: way(w) }) as never;
    const with_ = renderToStaticMarkup(createElement(InTheWay, { page: page({ act: { label: "Ask partner-keys to deploy PR #312", hash: "#projects/p-1" } }) }));
    expect(with_).toMatch(/<button[^>]*class="btn btn-primary btn-sm"[^>]*id="pj-way-act"[^>]*>Ask partner-keys to deploy PR #312<\/button>/);
    const without = renderToStaticMarkup(createElement(InTheWay, { page: page({}) }));
    expect(without).not.toContain("<button");
  });
});
