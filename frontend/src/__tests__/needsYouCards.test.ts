/** Needs you, reworked (w152): every card in one order — the project line,
 * the headline (the decision itself), one paragraph to decide on, the
 * answers with the agent's own pick marked, and "If you don't answer" in one
 * quiet line. Files, commands and checks stay in a fold. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const offerCalls: string[] = [];
vi.mock("../components/projects/projectsApi", async (orig) => {
  const real = await orig<typeof import("../components/projects/projectsApi")>();
  return {
    ...real,
    makeFromOffer: vi.fn(async (id: string) => (offerCalls.push("make " + id), {})),
    notOne: vi.fn(async (id: string) => void offerCalls.push("not-one " + id)),
  };
});

const { headWords, normAnswer } = await import("../lib/answerBlock");
const { AnswerBlock } = await import("../components/decisions/AnswerBlock");
const { reconcileDeck } = await import("../components/decisions/kinds/served");
const { cardFace, projectWords, ifNoWords } = await import("../lib/cardFace");
const { DecisionCard, goOf, answerOffer } = await import("../components/decisions/DecisionCard");

const LINE = {
  id: "p-inv",
  name: "Invoice export",
  proposed: false,
  statement: { id: "s5", n: 5, of: 6, text: "Each invoice can be downloaded as a PDF" },
  behind: "The last thing before the PDF goes live. Sam's sign-off waits behind it.",
};

const CHOICE = {
  shape: "question",
  title: "A4 or US Letter for the invoice PDF?",
  what: {},
  why: "",
  where: "acme-api",
  risk: "",
  steps: null,
  multi: false,
  button: null,
  review: [],
  reply: false,
  answers: [
    { n: "1", key: "1", keys: ["1"], label: "A4", says: "Finishes the 6 tests on A4.", kind: "choice", field: null, checked: null, pick: true },
    { n: "2", key: "2", keys: ["2"], label: "US Letter", says: "The same, on US Letter.", kind: "choice", field: null, checked: null, pick: false },
  ],
};

const served = (over: Record<string, unknown> = {}) =>
  ({
    id: "c-choice",
    kind: "choice",
    glyph: "k-choice",
    band: "blocked",
    ref: "session:pdf-layout",
    session: { title: "pdf-layout", agent: "claude" },
    subject: "pdf-layout",
    since: 100,
    headline: "A4 or US Letter for the invoice PDF?",
    short: "Asks you something",
    story: "The PDF invoice is laid out and 14 of 20 tests pass. The other 6 depend on the page size.",
    folds: [],
    extras: [],
    answer: CHOICE,
    choice: { options: [{ key: "1", label: "A4" }, { key: "2", label: "US Letter" }] },
    project: LINE,
    if_no_answer: { text: "Nothing happens, it waits. Point 5 waits with it, and so does Sam." },
    ...over,
  }) as unknown as ServerCard;

const faceOf = (sc: ServerCard) => {
  const [card] = reconcileDeck([], [sc]);
  return { card, face: cardFace(card, "friendly", null) };
};
const html = (sc: ServerCard) => {
  const { card, face } = faceOf(sc);
  return renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "full", onPress: () => {} }));
};
const text = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");

describe("the project line", () => {
  it("says the project, which point and what waits behind it", () => {
    expect(projectWords(LINE)).toEqual({
      name: "Invoice export",
      point: "point 5 of 6: “Each invoice can be downloaded as a PDF”",
      behind: "The last thing before the PDF goes live. Sam's sign-off waits behind it.",
    });
  });
  it("a finish line not agreed yet says its point is proposed", () => {
    expect(projectWords({ ...LINE, proposed: true }).point).toBe("proposed point 5 of 6: “Each invoice can be downloaded as a PDF”");
  });
  it("a project with no finish line yet: its name, no point", () => {
    expect(projectWords({ ...LINE, statement: null, behind: "" })).toEqual({ name: "Invoice export", point: "", behind: "" });
  });
  it("the face carries the project, what happens if you don't answer and the offer", () => {
    const { face } = faceOf(served({ project_offer: { offer_id: "o1", name: "Invoice export" } }));
    expect(face.project?.name).toBe("Invoice export");
    expect(face.ifNoAnswer).toBe("Nothing happens, it waits. Point 5 waits with it, and so does Sam.");
    expect(face.offer).toEqual({ offer_id: "o1", name: "Invoice export" });
  });
  it("an older computer's card has none of them, and the card draws none", () => {
    const sc = served({ project: undefined, if_no_answer: undefined });
    const { face } = faceOf(sc);
    expect(face.project).toBeNull();
    expect(face.ifNoAnswer).toBe("");
    const h = html(sc);
    expect(h).not.toContain("dc-project");
    expect(h).not.toContain("dc-if-no");
  });
  it("opens the project", () => {
    expect(html(served())).toMatch(/<a [^>]*class="dc-project"[^>]*href="#projects\/p-inv"/);
  });
});

describe("one order, top to bottom", () => {
  it("project line, headline, the one paragraph, the answers, then If you don't answer", () => {
    const h = html(served());
    const at = (s: string) => h.indexOf(s);
    expect(at("dc-project")).toBeGreaterThan(-1);
    expect(at("dc-project")).toBeLessThan(at("dc-want"));
    expect(at("dc-want")).toBeLessThan(at("dc-story"));
    expect(at("dc-story")).toBeLessThan(at("ab-rows"));
    expect(at("ab-rows")).toBeLessThan(at("dc-if-no"));
    expect(text(h)).toContain("If you don't answer: Nothing happens, it waits. Point 5 waits with it, and so does Sam.");
  });
});

describe("the choice", () => {
  it("its headline is the question itself, said once on the card", () => {
    const m = normAnswer(CHOICE)!;
    expect(headWords("A4 or US Letter for the invoice PDF?", m)).toBe("A4 or US Letter for the invoice PDF?");
    expect(text(html(served())).split("A4 or US Letter for the invoice PDF?").length - 1).toBe(1);
  });
  it("a question in steps says how many it asks; the block shows the step's question", () => {
    const m = normAnswer({ ...CHOICE, steps: { at: 1, of: 3, labels: ["Size", "Font", "Logo"], review: false } })!;
    expect(headWords("A4 or US Letter for the invoice PDF?", m)).toBe("Has 3 questions for you");
  });
  it("the agent's own pick is marked on its answer, and only there", () => {
    const m = normAnswer(CHOICE)!;
    expect(m.answers.map((a) => a.pick)).toEqual([true, false]);
    const h = renderToStaticMarkup(createElement(AnswerBlock, { title: "pdf-layout", model: m }));
    expect(text(h).split("the agent's pick").length - 1).toBe(1);
    expect(h).toMatch(/A4<span class="ab-pick">the agent&#x27;s pick<\/span><\/span>/);
  });
});

describe("the choice's folds (w152)", () => {
  it("no Details fold under a question: kind, session and repo help nobody decide", () => {
    // As the web draws a choice itself (kind "choice"), where Details is pushed.
    const [copy] = reconcileDeck([], [served()]);
    const card = { ...copy, kind: "choice" as const, prep: { question: "A4 or US Letter for the invoice PDF?" } };
    const face = cardFace(card, "friendly", null);
    const h = renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "full", onPress: () => {} }));
    expect(h).toContain("ab-rows");
    expect(text(h)).not.toContain("Details");
  });
});

describe("the project line as one quiet line (w152, the lead's second look)", () => {
  it("names the project and the point on one line, with no box and no second sentence", () => {
    const h = html(served());
    expect(h).toMatch(/<a [^>]*class="dc-project"/);
    expect(h).not.toContain("dc-project-behind");
    expect(text(h)).toContain("Invoice export · point 5 of 6: “Each invoice can be downloaded as a PDF”");
  });
  it("what waits behind it joins If you don't answer when the server's line names nothing waiting", () => {
    expect(ifNoWords("Nothing happens, it waits.", LINE)).toBe("Nothing happens, it waits. The last thing before the PDF goes live. Sam's sign-off waits behind it.");
    expect(ifNoWords("Nothing happens, it waits. Point 5 waits with it, and so does Sam.", LINE)).toBe("Nothing happens, it waits. Point 5 waits with it, and so does Sam.");
    expect(ifNoWords("", LINE)).toBe("");
    expect(ifNoWords("Nothing happens, it waits.", null)).toBe("Nothing happens, it waits.");
  });
});

describe("the failed check (w152)", () => {
  const RAW = "exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed";
  const halted = (story: string) =>
    ({
      key: "k", kind: "halted", title: "flaky-ci", device: "", chip: { label: "Failed", tone: "bad" },
      want: "“Run the tests” failed", reason: RAW, prep: {}, story,
      approve: { label: "Please fix it", op: { op: "flight", verb: "fix" }, why: "" },
      reject: { label: "Stop here…", op: null, why: "" },
      steer: { label: "Steer", op: { op: "send" }, why: "", placeholder: "" },
      flight: { id: "f1", step_id: "s3", stepTitle: "Run the tests" }, hasDiff: false, since: 0,
    }) as never;
  const draw = (story: string) => {
    const c = halted(story);
    return renderToStaticMarkup(createElement(DecisionCard, { card: c, face: cardFace(c), size: "full", onPress: () => {} }));
  };
  it("once the paragraph says the cause, the raw line is in a fold, not a box", () => {
    const h = draw("It was asked to find out why the dashboard test is flaky. “Run the tests”, stop 3 of 4 of “Fix flaky CI”, failed: 2 of 43 tests fail, in src/App.test.tsx.");
    expect(h).not.toContain("dc-look");
    expect(text(h)).toContain("What it said");
  });
  it("an older computer's card, whose paragraph says no cause, keeps the box", () => {
    expect(draw("It was asked to find out why the dashboard test is flaky.")).toContain("dc-look");
  });
});

describe("the finish_line card (w152)", () => {
  const FL = {
    id: "fl1", kind: "finish_line", glyph: "k-plan", band: "to_check", session: null, subject: "Invoice export", since: 0,
    headline: "Is this the finish line?", short: "Is this the finish line?", ref: "card:fl1",
    finish_line: {
      project_id: "p-inv", name: "Invoice export", hash: "#projects/p-inv/finish-line",
      statements: [
        { id: "s1", n: 1, text: "Finance can download a month of invoices as one CSV", proof_kinds: ["merged", "checked_live"] },
        { id: "s2", n: 2, text: "Each invoice can be downloaded as a PDF", proof_kinds: ["you_said"] },
      ],
    },
    project: { id: "p-inv", name: "Invoice export", proposed: true, statement: null, behind: "" },
    if_no_answer: { text: "Nothing happens, it waits. The finish line stays proposed." },
    yes: { label: "Sounds good", effect: "Agrees to these points as the finish line", op: "yes" },
    no: { label: "Let's change it…", effect: "Opens the finish line to change it; nothing is agreed", op: "no", note_required: false },
  } as unknown as ServerCard;
  const drawn = () => {
    const [card] = reconcileDeck([], [FL]);
    return { card, h: renderToStaticMarkup(createElement(DecisionCard, { card, face: cardFace(card, "friendly", null), size: "full", onPress: () => {} })) };
  };
  it("lists the points to agree to, each with what proves it", () => {
    const t = text(drawn().h);
    expect(t).toContain("Finance can download a month of invoices as one CSV");
    expect(t).toContain("Proof: merged, checked live");
    expect(t).toContain("Proof: you say it works");
    expect(drawn().h.indexOf("dc-finish")).toBeLessThan(drawn().h.indexOf("dc-actions"));
  });
  it("the project line that only says the name in the header is not drawn", () => {
    expect(drawn().h).not.toContain('class="dc-project"');
  });
  it("Let's change it… opens the finish line and answers nothing; Sounds good is the card's yes", () => {
    const { card } = drawn();
    expect(card.reject.op).toEqual({ op: "extra", act: "go", hash: "#projects/p-inv/finish-line" });
    expect(card.approve.op).toMatchObject({ op: "extra", act: "card", id: "fl1", answer: "yes" });
    expect(goOf({ run: { do: "op", op: card.reject.op } } as never)).toBe("#projects/p-inv/finish-line");
  });
});

describe("the list on the left says the decision (w152)", () => {
  it("the decision on top; the project and the session under it", async () => {
    const { queueRowWords } = await import("../components/decisions/Queue");
    const [card] = reconcileDeck([], [served()]);
    const w = queueRowWords(card, (t: string) => t);
    expect(w.head).toBe("A4 or US Letter for the invoice PDF?");
    expect(w.sub).toBe("Invoice export · pdf-layout");
    // No project: the session alone.
    const [plain] = reconcileDeck([], [served({ project: null })]);
    expect(queueRowWords(plain, (t: string) => t).sub).toBe("pdf-layout");
  });
  it("keeps what the server's headline adds to the card's (the command)", async () => {
    const { queueRowWords } = await import("../components/decisions/Queue");
    const card = { ...reconcileDeck([], [served()])[0], want: "Wants to run a command: uv add redis" };
    const w = queueRowWords(card, (t: string) => t, { headline: "Wants to run a command" } as never);
    expect(w.head).toBe("Wants to run a command: uv add redis");
  });
});

describe("the grouped list on the left says the decision (w152)", () => {
  it("the decision on top, the project and session under it; a failed stop without the runner's raw line", async () => {
    const { rowHead, rowSub } = await import("../components/decisions/GroupedList");
    expect(rowHead(served())).toBe("A4 or US Letter for the invoice PDF?");
    expect(rowSub(served())).toBe("Invoice export · pdf-layout");
    expect(rowSub(served({ project: null }))).toBe("pdf-layout");
    expect(rowSub(served(), (t) => t, new Set(["session:pdf-layout"]))).toBe("Closed · Invoice export · pdf-layout");
    expect(rowHead(served({ kind: "failed_stop", headline: "“Run the tests” failed: exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed" }))).toBe("“Run the tests” failed");
  });
});

describe("the page grouped by project (w152)", () => {
  const P = (id: string, name: string, extra: Record<string, unknown> = {}) => ({ id, name, proposed: false, statement: null, behind: "", ...extra });
  const card = (id: string, band: string, project: unknown) => served({ id, ref: "session:" + id, band, session: { title: id }, project });
  it("a group per project, by its name; the one with most waiting first; the rest as today", async () => {
    const { listGroups, byProject } = await import("../components/decisions/GroupedList");
    const cards = [
      card("a", "blocked", P("p1", "Dashboard stats")),
      card("b", "blocked", null),
      card("c", "trouble", P("p2", "Invoice export", { proposed: true })),
      card("d", "to_check", P("p2", "Invoice export", { proposed: true })),
    ] as never[];
    const count = { groups: [{ id: "waiting", count: 2, heading: "" }, { id: "stopped", count: 1, heading: "" }, { id: "check", count: 1, heading: "" }] } as never;
    const g = byProject(listGroups({ cards } as never, count, []));
    expect(g.map((x) => [x.heading, x.count, x.rows.map((r) => (r.live ? r.card.id : ""))])).toEqual([
      // A proposed finish line is said on the card's point, not as a state.
      ["Invoice export", 2, ["c", "d"]],
      ["Dashboard stats", 1, ["a"]],
      [expect.any(String), 1, ["b"]],
    ]);
  });
  it("the server's state, its word and rank: the heading says the Projects page's state", async () => {
    const { listGroups, byProject } = await import("../components/decisions/GroupedList");
    const cards = [
      card("c", "blocked", P("p2", "Invoice export", { state: "On track", state_word: "on_track", rank: 1, proposed: 2 })),
      card("a", "blocked", P("p1", "Dashboard stats", { state: "Stuck", state_word: "stuck", rank: 0 })),
      card("d", "blocked", P("p2", "Invoice export", { state: "On track", state_word: "on_track", rank: 1, proposed: 2 })),
    ] as never[];
    const count = { groups: [{ id: "waiting", count: 3, heading: "" }] } as never;
    expect(byProject(listGroups({ cards } as never, count, [])).map((x) => [x.heading, x.stateWord])).toEqual([
      ["Dashboard stats · Stuck", "stuck"],
      ["Invoice export · On track", "on_track"],
    ]);
  });
  it("the heading carries its state word for the page to colour", () => {
    const src = code("components/decisions/GroupedList.tsx");
    expect(src).toMatch(/className="dc-q-band" data-band=\{id\} data-state=\{stateWord \|\| undefined\}/);
  });
  it("with no project anywhere, the groups are today's", async () => {
    const { listGroups, byProject } = await import("../components/decisions/GroupedList");
    const cards = [card("b", "blocked", null)] as never[];
    const count = { groups: [{ id: "waiting", count: 1, heading: "" }] } as never;
    const g = listGroups({ cards } as never, count, []);
    expect(byProject(g)).toEqual(g);
  });
});

describe("the project offer on a session's first card (w152)", () => {
  const OFFER = { offer_id: "o1", name: "Invoice export" };
  const offered = () => served({ project: undefined, project_offer: OFFER });
  it("one line above the headline: New project: <name>? · Make it · No", () => {
    const h = html(offered());
    expect(h).toContain('class="dc-offer"');
    expect(text(h)).toMatch(/New project: Invoice export ?\? Make it No/);
    expect(h.indexOf("dc-offer")).toBeLessThan(h.indexOf("dc-want"));
  });
  it("a card that already has its project shows the project, not the offer", () => {
    const h = html(served({ project_offer: OFFER }));
    expect(h).toContain('class="dc-project"');
    expect(h).not.toContain("dc-offer");
  });
  it("Make it keeps the group as a project; No is never offered again", async () => {
    offerCalls.length = 0;
    await answerOffer(OFFER, true);
    await answerOffer(OFFER, false);
    expect(offerCalls).toEqual(["make o1", "not-one o1"]);
  });
});
