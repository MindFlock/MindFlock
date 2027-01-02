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

  it("shows All · Numbers in the middle on Numbers only: under Projects a lone All went (the judge)", async () => {
    const pages = barItems("lower").find((i) => i.id === "lower.projects.pages")!;
    expect(pages.zone).toBe("middle");
    expect(pages.view).toEqual(["reports"]);
    const { src: read } = await import("./sourceText");
    expect(read("components/projects/ProjectsList.tsx")).toContain("onClick={() => openReports()}");
  });
});

describe("a project's page: where it stands on arrival (w200, THE MEASURE)", () => {
  const row = {
    id: "p-0123456789",
    name: "Invoices",
    hash: "#projects/p-0123456789",
    kept: true,
    sessions: 2,
    status: "1 working, nothing merged yet",
    steps: [
      { key: "built", label: "built", state: "now" },
      { key: "checked", label: "checked", state: "todo" },
      { key: "merged", label: "merged", state: "todo" },
      { key: "shipped", label: "shipped", state: "todo" },
    ],
    step: "built",
    needs_you: 1,
    needs_you_hash: "#needs-you/csv",
    cards: [{ id: "c1", hash: "#needs-you/csv", kind: "question", text: "Which branch should the export go on, main or release?", title: "csv", since: 1, age_words: "2 min ago" }],
    reports_to: ["Dana"],
    touched_at: 1,
    touched_words: "2 min ago",
    group: "you",
    done_at: 0,
    folded: false,
    live: true,
    now: { kind: "moving", text: "csv is on step 2 of 3: Run the tests", moving: "" },
    since: {
      since_at: 1,
      since_words: "3 h ago",
      text: "Since you last looked, 2 things finished: pdf merged, csv built and checked",
      count: 2,
      items: [
        { text: "pdf: merged", session: "pdf", at: 2, age_words: "1 h ago", link: "https://example.test/pull/4" },
        { text: "csv: built and checked", session: "csv", at: 1, age_words: "2 h ago", link: "" },
      ],
    },
  };
  it("says what it is doing now and what finished since you last looked, in two lines", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { Arrival } = await import("../components/projects/ProjectView");
    const calm = { ...row, cards: [], needs_you: 0 };
    const html = renderToStaticMarkup(createElement(Arrival, { row: calm as never }));
    expect(html).toContain('class="pj-now is-moving"');
    expect(html).toContain("csv is on step 2 of 3: Run the tests");
    expect(html).toContain("Since you last looked, 2 things finished: pdf merged, csv built and checked");
    expect(html).toContain('aria-label="Now: built"');
  });
  it("with cards, says their count once (the first card right under it says what it is), what moves beside it, and names its one button", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { Arrival } = await import("../components/projects/ProjectView");
    const busy = { ...row, now: { kind: "waiting", text: "csv asks: Which branch?", moving: "docs is working: Build the search index" } };
    const html = renderToStaticMarkup(createElement(Arrival, { row: busy as never, go: { lineage_id: "l1", title: "csv" } }));
    expect(html).toContain("1 thing needs you");
    expect(html).not.toContain("Which branch");
    expect(html).toContain('<p class="pj-moving">docs is working: Build the search index</p>');
    expect(html).toMatch(/id="pj-go"[^>]*>Open csv/);
  });
  it("answers a question in place with the one answer block, the rest named for what each is; nothing that asks first", async () => {
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/ProjectView.tsx");
    expect(src).toContain('id="pj-go"');
    expect(src).not.toContain("Go to it");
    expect(src).not.toContain("Waiting on you");
    expect(src).toContain('<h2 id="pj-wait-h">Needs you</h2>');
    const place = read("components/projects/CardInPlace.tsx");
    // The one answer block Needs you, Home and the corner card use.
    expect(place).toContain("<AnswerBlock title={title} model={model} cardKey={card.id}");
    expect(place).toContain("normAnswer(served.answer)");
    const { cardAct } = await import("../components/projects/CardInPlace");
    expect([cardAct("review"), cardAct("failed_stop"), cardAct("question")]).toEqual(["Look it over", "See what failed", "Answer"]);
    // Rename, reports to, merge, split and "not a project" live in menus.
    for (const w of ['"Rename"', "Reports to…", '"Merge into…"', "Make it a project of its own", '"Not a project"']) expect(src).toContain(w);
    // Since you last looked counts from when the person leaves the page.
    expect(src).toContain("useEffect(() => () => markLooked(page.id), [page.id]);");
  });
  it("a session row goes to its session in one press, with the sessions list's marks and the computer only when it is another", async () => {
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/ProjectView.tsx");
    expect(src).toContain("STATES[STATE_OF[r.state_icon]");
    expect(src).toContain('"on " + r.device');
    expect(read("components/projects/projects.css")).toMatch(/\.pj-work-open::after \{\s*content: "";\s*position: absolute;\s*inset: 0;/);
  });
  it("the rail is names only, with the needs-you number", async () => {
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/ProjectsPage.tsx");
    expect(src).toContain('<span className="pj-rail-name">{r.name}</span>');
    expect(src).toContain('{n > 0 && <span className="pj-rail-n">{n}</span>}');
    expect(src).not.toContain("pj-rail-words");
  });
  it("an older server's page (no row) still draws from the few words it had", async () => {
    const { rowOf } = await import("../components/projects/ProjectView");
    const r = rowOf({ id: "p-1", name: "Old", work: [], people: [{ name: "Lee" }], state: { label: "On track" }, now: { text: "x" }, touched_at: 0 } as never);
    expect(r.status).toBe("On track");
    expect(r.reports_to).toEqual(["Lee"]);
    expect(r.cards).toEqual([]);
  });
  it("a session named on the page opens its tile on the grid, not behind Projects", async () => {
    const { src: read } = await import("./sourceText");
    const src = read("components/projects/openFact.ts");
    expect(src.indexOf('useUi.getState().setView("grid");')).toBeGreaterThan(-1);
    expect(src.indexOf('useUi.getState().setView("grid");')).toBeLessThan(src.indexOf("openSession(t);"));
  });
});

describe("the counts agree with the nav (the judge)", () => {
  it("ends the list with what needs you outside every project", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { ProjectsList } = await import("../components/projects/ProjectsList");
    const data = { projects: [{ id: "o-1", name: "acme", needs_you: 3, status: "1 working", group: "you", folded: false }], summary: {}, done_earlier: 0, not_in_project: 2, devices_quiet: [], oldest_fact_age_s: 0 };
    const html = renderToStaticMarkup(createElement(ProjectsList, { data: data as never }));
    expect(html).toContain("Not in a project");
    expect(html).toContain("needs you: 2");
    const none = renderToStaticMarkup(createElement(ProjectsList, { data: { ...data, not_in_project: 0 } as never }));
    expect(none).not.toContain("Not in a project");
    // The list the page reads keeps the number (projectsApi asList).
    const { asList } = await import("../components/projects/projectsApi");
    expect(asList(data).not_in_project).toBe(2);
  });
});

describe("projects from a ticket or an epic (w200)", () => {
  it("the merged step counts a project's tickets", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { Steps } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(
      createElement(Steps, {
        steps: [
          { key: "built", label: "built", state: "done" },
          { key: "checked", label: "checked", state: "done" },
          { key: "merged", label: "merged", state: "now", note: "3 of 7 tickets" },
          { key: "shipped", label: "shipped", state: "todo" },
        ],
      })
    );
    expect(html).toContain('<span class="pj-step-note">(3 of 7 tickets)</span>');
  });
  it("offers epics first, then tickets, each with where it comes from", async () => {
    const { ticketItems } = await import("../components/projects/TicketStart");
    const items = ticketItems(
      [{ source: "linear", source_label: "Linear", id: "ENG-7", slug: "eng-7", name: "Usage report" }],
      [{ source: "shortcut", source_label: "Shortcut", id: "12", name: "Payments revamp", stories_total: 5 }]
    );
    expect(items.map((i) => [i.group, i.label, i.detail])).toEqual([
      ["Epics", "Payments revamp", "Shortcut · 5 tickets"],
      ["Tickets", "Usage report", "ENG-7 · Linear"],
    ]);
    expect(items[0].id).toBe("e:shortcut:12");
  });
  it("the page links its tickets by id and name; a done one is checked", async () => {
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { TiedTo } = await import("../components/projects/ProjectView");
    const page = {
      tied_to: {
        prs: [],
        tickets: [
          { id: "sc-12", name: "Refunds", url: "https://app.example.test/story/12", done: false },
          { id: "sc-11", name: "Card form", url: "", done: true },
        ],
      },
    };
    const html = renderToStaticMarkup(createElement(TiedTo, { page: page as never }));
    expect(html).toContain('href="https://app.example.test/story/12"');
    expect(html).toContain("SC-12 Refunds");
    expect(html).toContain('class="pj-link is-done"');
    expect(html).toContain("SC-11 Card form");
  });
  it("the list starts a project from a ticket; the menu adds one and copies the resume command", async () => {
    const { src: read } = await import("./sourceText");
    expect(read("components/projects/ProjectsList.tsx")).toContain("<TicketStart />");
    expect(read("components/projects/TicketStart.tsx")).toContain("New project from a ticket or an epic");
    const view = read("components/projects/ProjectView.tsx");
    expect(view).toContain('label: "Add a ticket…"');
    // Only when the server sent one (this computer's own browser).
    expect(view).toContain("...(page.go?.resume");
    expect(view).toContain('label: "Copy resume command"');
  });
});
