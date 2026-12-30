/** What you answered is written down (lib/answerLog).
 *
 * Answers are sent at the click. A tester: "nothing records what I
 * answered" — History said "No history yet" after ten answers, and the
 * deck's Done group was gone after a reload or a change of tab. Now every
 * answer is in a record kept in the browser; Done is read from it, History
 * lists it, and the answers the server can take back have a real Undo. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
});

const log = await import("../lib/answerLog");
const { verdictUndoable, verdictToast, verdictWord } = await import("../components/todo/review/model");
const { UNDO_MS, undoKind } = await import("../lib/deckSend");

const NOW = new Date(2026, 5, 3, 15, 0).getTime();
const a = (over: Partial<import("../lib/answerLog").Answered> = {}) => ({ at: NOW, title: "api-auth", want: "uv add redis", answer: "Sure, just this once", key: "perm:api-auth:d1", from: "deck" as const, ...over });

describe("the record", () => {
  it("keeps what was asked, what you said, to whom and when — newest first", () => {
    const one = log.withAnswer([], a({ at: NOW - 5000 }));
    const two = log.withAnswer(one, a({ title: "docs", want: "Finished: the docs page", answer: "Looks great", key: "review:c1" }));
    expect(two.map((x) => [x.title, x.want, x.answer])).toEqual([
      ["docs", "Finished: the docs page", "Looks great"],
      ["api-auth", "uv add redis", "Sure, just this once"],
    ]);
  });
  it("drops what is too old and keeps at most LOG_MAX", () => {
    const old = a({ at: NOW - log.LOG_KEEP_MS - 1, key: "old" });
    expect(log.withAnswer([old], a()).map((x) => x.key)).toEqual(["perm:api-auth:d1"]);
    let many: import("../lib/answerLog").Answered[] = [];
    for (let i = 0; i < log.LOG_MAX + 20; i++) many = log.withAnswer(many, a({ key: "k" + i }));
    expect(many).toHaveLength(log.LOG_MAX);
  });
  it("survives a reload: it is stored, and bad stored values read as empty", () => {
    log.logAnswer(a());
    expect(log.parseLog(storage.get("mf-answer-log"))).toHaveLength(1);
    expect(log.answerLog()[0]).toMatchObject({ title: "api-auth", answer: "Sure, just this once" });
    expect(log.parseLog("not json")).toEqual([]);
    expect(log.parseLog('[{"at":"x"}, 3, null]')).toEqual([]);
  });
  it("says when", () => {
    expect(log.answeredWhen(NOW - 3600_000, NOW)).toBe("14:00");
    expect(log.answeredWhen(NOW - 2 * 24 * 3600_000, NOW)).toMatch(/^(Sun|Mon|Tue|Wed|Thu|Fri|Sat) 15:00$/);
    expect(log.answeredWhen(NOW - 30 * 24 * 3600_000, NOW)).toBe("2026-05-04 15:00");
  });
});

describe("Every answer in the stack is written down", () => {
  it("is read from the record: this half-day's answers, not the undone ones, one per card", () => {
    const list = [
      a({ key: "c", at: NOW - 60_000 }),
      a({ key: "b", at: NOW - 120_000, undone: true }),
      a({ key: "a", at: NOW - 180_000 }),
      a({ key: "a", at: NOW - 240_000 }),
      a({ key: "z", at: NOW - log.DONE_KEEP_MS - 1 }),
    ];
    expect(log.doneFromLog(list, NOW).map((x) => x.key)).toEqual(["a", "c"]);
  });
  it("the stack writes each answer down; its struck-through rows last the visit (SPEC §6.4)", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    // "Answered cards stay struck through with ✓ until you leave the view":
    // the queue's decided rows start empty each visit; the log keeps every
    // answer for Your answers.
    expect(view).toContain("const [decided, setDecided] = useState<Decided[]>([]);");
    expect(view).not.toContain("doneFromLog(");
    // A served card's own op (POST /api/decisions/{id}/{op}) is written
    // down by the server: not sent a second time (judge 11, finding 8: one
    // Skip, two rows in Your answers).
    expect(view).toContain('logAnswer({ title: card.title || "", subject: card.title ? undefined : cardSubject(card, windowName), want: card.want || "", answer: word, key: card.key, from: "deck", kept: op.op === "extra" && op.act === "card", goesOn: stepGoesOn(d?.d, op) });');
    expect(view).toContain("markUndone(last.key);");
  });
});

describe("History lists what you answered", () => {
  it("is the first thing on the History tab", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    // Your answers is the server's record (T-173); this browser's own log is
    // what a server too old to keep one shows instead.
    expect(view).toContain('{tab === "history" && <YourAnswers nameOf={windowName} onOpen={(t) => openSession(t)} />}');
    const page = code("components/decisions/History.tsx");
    expect(page).toContain("if (!rows) return <AnswerHistory nameOf={nameOf} onOpen={onOpen} />;");
    for (const cls of ["ans-when", "ans-who", "ans-want", "ans-said"]) expect(page).toContain('className="' + cls + '"');
    const hist = code("components/decisions/AnswerHistory.tsx");
    expect(hist).toContain('export const ANSWERS_HEAD = "What you answered";');
    for (const cls of ["ans-when", "ans-who", "ans-want", "ans-said"]) expect(hist).toContain('className="' + cls + '"');
  });
  it("answers in the block and on a row are written down too", () => {
    const strip = code("components/AnswerStrip.tsx");
    expect(strip).toContain('logAnswer({ title, want: d.command || d.question || "A prompt", answer: opt.label || key, key: "ask:" + title + ":" + d.id, from, goesOn: stepGoesOn(d, { op: "answer", key }) });');
    // The answer block (w138: the pop-up is gone) writes its answers down.
    expect(code("components/decisions/AnswerBlock.tsx")).toContain("logAnswer(");
  });
});

describe("Undo, where the answer can be taken back", () => {
  it("a Looks good that shipped nothing and a dismissal can; a Send back and a ship cannot", () => {
    expect(verdictUndoable("looks_good", {})).toBe(true);
    expect(verdictUndoable("looks_good", { shipping: "push" })).toBe(false);
    expect(verdictUndoable("dismiss")).toBe(true);
    expect(verdictUndoable("send_back")).toBe(false);
    expect(undoKind({ review: "c1" }, { op: "verdict", verdict: "looks_good" } as never)).toBe("server");
    // A permission Yes is with the agent: no Undo is offered for it.
    expect(undoKind({ review: undefined }, { op: "answer", key: "1" } as never)).toBe("none");
  });
  it("stays the SPEC's 4 s, and the List has it as the cards do", () => {
    // SPEC §6.3: "<the Yes words> — csv-export · Undo" for 4 s (8 s before 1.0).
    expect(UNDO_MS).toBe(4000);
    const detail = code("components/todo/review/CheckCardDetail.tsx");
    expect(detail).toContain("const back = verdictUndoable(v, r)");
    expect(detail).toContain('void postVerdict(card.id, "reopen").then(');
    expect(detail).toContain("toast(verdictToast(v, card, r), back);");
    expect(verdictWord("looks_good")).toBe("Looks good");
  });
  it("Looks good does not say it is on its way when nothing shipped", () => {
    expect(verdictToast("looks_good", { title: "csv-export", session: "csv-export" })).toBe("Marked reviewed — nothing ships");
    expect(verdictToast("looks_good", { title: "x", session: "x" }, { message: "Pushing x" })).toBe("Pushing x");
  });
});
