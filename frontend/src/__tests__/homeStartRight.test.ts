/** Start right in Home's thread (core/start_right.py, StartRight.tsx): a
 * small start looks exactly as before; a feature's leg says why under its
 * line with Just start; the interview is a question with picks, a free line
 * and Skip the rest; the notes wait for one Yes; a started leg links the
 * page that shows it working; Plan it first sits in Move it…, not on the
 * line. Every press goes to POST /api/home/leg. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const { api } = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock("../api/client", () => ({ api, ApiError: class extends Error {} }));

const Acts = await import("../components/home/homeActs");
const { LegView, legWell } = await import("../components/home/HomeThread");
const SR = await import("../components/home/StartRight");

type HomeLeg = import("../components/home/homeApi").HomeLeg;
type HomeEntry = import("../components/home/homeApi").HomeEntry;
type LegStart = import("../components/home/homeApi").LegStart;

const NOW = 1798572500;
const WHY = "This looks like a feature: a screen and a setting";

function leg(over: Partial<HomeLeg> = {}): HomeLeg {
  return {
    id: "l1",
    text: "",
    kind: "new",
    session: null,
    computer: "laptop",
    this_computer: true,
    state: "waiting",
    batch: "b1",
    piece: "p1",
    goes_at: NOW + 5,
    why: "",
    undo: { can: true, words: "Takes it back before it goes." },
    ...over,
  } as HomeLeg;
}
function start(over: Partial<LegStart> = {}): LegStart {
  return { size: "feature", why: WHY, way: "auto", step: "offer", questions: 4, ...over };
}
function entry(l: HomeLeg): HomeEntry {
  return { id: "h1", at: NOW, from: { computer: "laptop", this_computer: true, via: "home" }, text: "x", mode: "auto", legs: [l], state: "working" };
}
const draw = (el: unknown, props: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, createElement(el as never, props as never)));
function drawLeg(l: HomeLeg): string {
  const acts = draw(Acts.LegActs, { entry: entry(l), leg: l });
  return draw(LegView, { leg: l, acts: createElement("span", { dangerouslySetInnerHTML: { __html: acts } }) });
}

beforeEach(() => {
  api.mockReset();
  vi.useFakeTimers();
  vi.setSystemTime(NOW * 1000);
});

describe("a small start", () => {
  it("draws exactly as before: no reason line, no Just start, no questions", () => {
    const html = drawLeg(leg());
    expect(html).toContain("goes in 5 s");
    expect(html).toContain(">Send now<");
    expect(html).not.toContain("home-start");
    expect(html).not.toContain("Just start");
    expect(html).not.toContain("Plan it first");
  });
  it("may be told Plan it first, from Move it…", () => {
    expect(Acts.canPlanFirst(leg())).toBe(true);
    expect(Acts.canPlanFirst(leg({ kind: "session" }))).toBe(false);
    expect(Acts.canPlanFirst(leg({ state: "sent" }))).toBe(false);
    expect(Acts.canPlanFirst(leg({ start: start() }))).toBe(false);
  });
});

describe("a feature's offer", () => {
  it("says why under its line and offers Just start in place of Send now", () => {
    const html = drawLeg(leg({ start: start() }));
    expect(html).toContain(WHY + " · I&#x27;ll ask 4 short questions first");
    expect(html).toContain(">Just start<");
    expect(html).toContain(">Undo<");
    expect(html).not.toContain(">Send now<");
  });
  it("Just start is one press through Home's server", async () => {
    api.mockResolvedValueOnce({ entry: entry(leg({ state: "sent" })) });
    await Acts.legAct("h1", "l1", { act: "just" });
    expect(api).toHaveBeenCalledWith("/api/home/leg", { method: "POST", json: { entry: "h1", leg: "l1", act: "just" } });
  });
});

describe("the interview", () => {
  const q = { id: "look", ask: "How should it look?", picks: ["Like the rest of the app", "A new screen of its own"], n: 2, of: 4 };
  it("is one question with picks, a free line, Skip the rest and its own wait", () => {
    const html = drawLeg(leg({ goes_at: NOW + 540, start: start({ step: "asking", starts_in: 540, question: q }) }));
    expect(html).toContain("2 of 4");
    expect(html).toContain("How should it look?");
    expect(html).toContain("Like the rest of the app");
    expect(html).toContain('placeholder="Or in your own words…"');
    expect(html).toContain(">Skip the rest<");
    expect(html).toContain("starts by itself in 9 min");
    expect(html).not.toContain("goes in");
    expect(html).toContain('class="home-leg-acts"');
  });
  it("an answer carries its question", async () => {
    api.mockResolvedValueOnce({ entry: entry(leg()) });
    await Acts.legAct("h1", "l1", { act: "answer", q: "look", text: "A new screen of its own" });
    expect(api).toHaveBeenCalledWith("/api/home/leg", {
      method: "POST",
      json: { entry: "h1", leg: "l1", act: "answer", q: "look", text: "A new screen of its own" },
    });
  });
  it("a digit picks", () => {
    expect(SR.pickKey({ key: "2" }, 3)).toBe(1);
    expect(SR.pickKey({ key: "4" }, 3)).toBe(-1);
    expect(SR.pickKey({ key: "1", ctrlKey: true }, 3)).toBe(-1);
  });
});

describe("the notes", () => {
  it("are three, then one Yes", () => {
    const notes = [
      { key: "for", title: "What it is for", text: "Choosing channels. For: My team." },
      { key: "look", title: "How it looks", text: "Like the rest of the app." },
      { key: "safe", title: "What must stay safe", text: "People's data and settings." },
    ];
    const html = drawLeg(leg({ start: start({ step: "notes", starts_in: 600, notes }) }));
    for (const n of notes) expect(html).toContain(n.title);
    expect(html).toContain(">Yes, start<");
    expect(html.match(/<dt>/g)).toHaveLength(3);
  });
});

describe("started", () => {
  it("names its route, and links the page once it is written", () => {
    const l = leg({ state: "sent", session: "notify-settings", start: start({ step: "started", route: "Start right", session: "notify-settings" }) });
    expect(draw(LegView, { leg: l })).toContain("On Start right: checks first");
    expect(draw(LegView, { leg: l })).not.toContain("See it working");
    const done = { ...l, start: { ...l.start!, proof: "/api/start-right/proof/notify-settings" } };
    const html = draw(LegView, { leg: done });
    expect(html).toContain('href="/api/start-right/proof/notify-settings"');
    expect(html).toContain('rel="noopener noreferrer"');
    const one = draw(LegView, { leg: done, compact: true });
    expect(one).toContain("· on Start right");
    expect(one).toContain("See it working");
  });
  it("started by itself with questions left: says so, keeps the question, no countdown, drawn whole", () => {
    const q = { id: "look", ask: "How should it look?", picks: ["Like the rest of the app", "A new screen of its own"], n: 2, of: 4 };
    const words = "Started without the notes: answer any time and the agent is told";
    const l = leg({ state: "sent", session: "notify-settings", why: "New work: no session has it yet.", start: start({ step: "started", route: "Start right", session: "notify-settings", late: true, words, question: q }) });
    expect(SR.startLate(l)).toBe(true);
    expect(legWell(l)).toBe(false); // not folded to one line: its question shows
    const html = drawLeg(l);
    expect(html).toContain(words);
    expect(html).toContain("How should it look?");
    expect(html).toContain(">Skip the rest<");
    expect(html).not.toContain("starts by itself");
    expect(html).not.toContain("no session has it yet"); // the stale routing reason
    const answered = { ...l, start: { ...l.start!, late: undefined, question: null } };
    expect(SR.startLate(answered)).toBe(false);
    expect(legWell(answered)).toBe(true);
  });
  it("a route whose agent never began says so on its line, drawn whole with what to do", () => {
    const stalled = "notify-settings has not started: its agent has not begun the first stop in 20 min";
    const how = "Open it and look at its window: the agent may be waiting at a question, a sign-in or a trust prompt. Answer it there and the route carries on.";
    const l = leg({ state: "sent", session: "notify-settings", start: start({ step: "started", route: "Start right", session: "notify-settings", stalled, stalled_how: how }) });
    expect(legWell(l)).toBe(false);
    expect(SR.startRouteWords(l.start!)).toBe("has not started");
    const html = draw(LegView, { leg: l });
    expect(html).toContain(stalled);
    expect(html).toContain("Open it and look at its window");
    expect(html).not.toContain("On Start right: checks first");
    expect(draw(LegView, { leg: l, compact: true })).toContain("· has not started");
    expect(draw(LegView, { leg: l, compact: true })).not.toContain("on Start right");
  });
  it("words its wait", () => {
    expect(SR.startsInWords(540)).toBe("starts by itself in 9 min");
    expect(SR.startsInWords(40)).toBe("starts by itself in 40 s");
    // The interview's own wait (start_right.INTERVIEW_WAIT_S, 120 s): the
    // journey runs on a shorter one, so the words for it are held here.
    expect(SR.startsInWords(120)).toBe("starts by itself in 2 min");
    expect(SR.startsInWords(0)).toBe("starting now");
  });
});
