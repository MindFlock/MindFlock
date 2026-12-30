/** After an answer (w152): the answered card says what it set in motion,
 * step by step (the server's `after` on Your answers: done, now, next), on
 * its struck row in the list and in Your answers; an answer given by mistake
 * can be taken back from its row while that is still true (the deck can
 * undo it and nothing it set in motion is done yet). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { ServerAnswer, ServerCard } from "../lib/oneList";
import { code } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { AfterSteps, answerFor, takeBackable, parseAfter } = await import("../components/decisions/AfterSteps");
const { GroupedList } = await import("../components/decisions/GroupedList");

const ans = (over: Partial<ServerAnswer> = {}): ServerAnswer =>
  ({ id: "a1", at: 1000, card: "c-review", ref: "session:pdf-layout", kind: "review", session: "pdf-layout", subject: "pdf-layout", asked: "Merge the PDF export?", said: "Yes", outcome: "", note: "", op: "yes", source: "web", undone: false, ...over }) as ServerAnswer;

const STEPS = [
  { text: "Merged into main", state: "done" as const, at: 1010 },
  { text: "Checking it live", state: "now" as const },
  { text: "Point 5 is true", state: "next" as const },
];

const text = (h: string) => h.replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ").trim();

describe("the server's after, read safely", () => {
  it("keeps steps with words and a known state; drops the rest", () => {
    expect(parseAfter([...STEPS, { text: "", state: "done" }, { text: "Odd", state: "maybe" }, null, "x"])).toEqual(STEPS);
    expect(parseAfter(undefined)).toEqual([]);
  });
});

describe("the steps, as one short list", () => {
  it("each step says whether it is done, happening now or next, in order", () => {
    const h = renderToStaticMarkup(createElement(AfterSteps, { steps: STEPS, now: 1_020_000 }));
    expect(h).toContain('class="after-steps"');
    expect([...h.matchAll(/data-state="(\w+)"/g)].map((m) => m[1])).toEqual(["done", "now", "next"]);
    expect(text(h)).toMatch(/Done: Merged into main .*Now: Checking it live .*Next: Point 5 is true/);
  });
  it("draws nothing without steps", () => {
    expect(renderToStaticMarkup(createElement(AfterSteps, { steps: [], now: 0 }))).toBe("");
  });
});

describe("which answer a struck row is", () => {
  it("its card's own answer first, the newest that was not taken back", () => {
    const rows = [ans({ id: "new", card: "c-other", ref: "session:other", session: "other" }), ans({ id: "undone", undone: true }), ans({ id: "mine" })];
    expect(answerFor({ card: { id: "c-review", ref: "session:pdf-layout" } as ServerCard }, rows)?.id).toBe("mine");
  });
  it("else the newest answer to its session since it asked", () => {
    const rows = [ans({ id: "s", card: "k-web", ref: "" })];
    expect(answerFor({ title: "pdf-layout", since: 900 }, rows)?.id).toBe("s");
    expect(answerFor({ title: "pdf-layout", since: 2000 }, rows)).toBeNull();
    expect(answerFor({ title: "other", since: 0 }, rows)).toBeNull();
  });
});

describe("taking an answer back from its row", () => {
  it("while the deck can undo it and nothing it set in motion is done", () => {
    expect(takeBackable(true, [])).toBe(true);
    expect(takeBackable(true, STEPS.slice(1))).toBe(true);
    expect(takeBackable(true, STEPS)).toBe(false);
    expect(takeBackable(false, [])).toBe(false);
  });
});

const card = (over: Record<string, unknown> = {}) =>
  ({ id: "c-review", kind: "review", band: "to_check", ref: "session:pdf-layout", session: { title: "pdf-layout" }, subject: "pdf-layout", since: 900, headline: "Merge the PDF export?", short: "Merge it?", ...over }) as unknown as ServerCard;

const list = (answers: ServerAnswer[], can: boolean) => {
  const qc = new QueryClient();
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: qc },
      createElement(GroupedList, {
        list: { cards: [card()] } as never,
        count: { count: 0, groups: [{ id: "check", count: 0, heading: "" }] } as never,
        current: [],
        decided: [{ key: "k-review", title: "pdf-layout", words: "Yes", family: "review", group: "check", since: 900 }] as never,
        answered: new Set(["session:pdf-layout"]),
        now: 1_020_000,
        onPick: () => {},
        answers,
        takeBack: { can: (k: string) => can && k === "k-review", go: () => {} },
      })
    )
  );
};

describe("the struck row says what came of it", () => {
  it("the steps under the row, and Take it back while it can be", () => {
    const h = list([ans({ after: STEPS.slice(1) })], true);
    expect(h).toContain('class="after-steps"');
    expect(text(h)).toContain("Now: Checking it live");
    expect(h).toMatch(/<button[^>]*class="[^"]*dc-q-takeback[^"]*"[^>]*>Take it back<\/button>/);
  });
  it("no Take it back once a step is done, or when the deck cannot undo it", () => {
    expect(list([ans({ after: STEPS })], true)).not.toContain("Take it back");
    expect(list([ans({ after: [] })], false)).not.toContain("Take it back");
  });
});

describe("the wiring", () => {
  it("Your answers draws each answer's steps", () => {
    expect(code("components/decisions/History.tsx")).toMatch(/<AfterSteps steps=\{parseAfter\(a\.after\)\}/);
  });
  it("the deck gives the list the record and takes back by the row's key", () => {
    const src = code("components/decisions/DecisionsView.tsx");
    expect(src).toMatch(/answers=\{serverAnswers\}/);
    expect(src).toMatch(/takeBack=\{takeBack\}/);
  });
});
