/** Needs you, pushed: an answer drops the row's ask at once, a new ask
 * arrives with its prompt (the card's first paint), and the tab and the
 * stack count the same cards. */

import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { answersRow, rowsAnswered, rowsAsking, pushedDialog } = await import("../lib/askPush");
const { decisionCards, stackTally, tallyWords } = await import("../lib/decisions");
const { normAsking } = await import("../lib/ask");
const { waitingList } = await import("../lib/waiting");
const { attentionRows } = await import("../lib/needsYou");

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const body = (id = "d1", seq = 7) => ({
  id,
  seq,
  kind: "dialog",
  parsed: true,
  question: "Bash command — Run the tests. Do you want to proceed?",
  command: "npm test",
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "Yes, and don't ask again for npm test", kind: "always" },
    { key: "3", label: "No, and tell it what to do differently (esc)", kind: "no" },
  ],
});
const askingRow = (id = "d1", seq = 7, dialog: unknown = body(id, seq)) => ({ kind: "dialog" as const, text: "Run the tests?", ts: NOW, dialog_id: id, parsed: true, source: null, seq, ...(dialog ? { dialog } : {}) });
const asks = (title: string, id = "d1", seq = 7) => inst(title, { activity: "clarify", asking: askingRow(id, seq) });

describe("session.answered: the row stops asking at once", () => {
  it("the answered prompt's row reads working with no ask; the others are untouched", () => {
    const rows = [asks("api"), asks("web", "d2", 3)];
    const out = rowsAnswered(rows, "api", { dialog_id: "d1", seq: 7 });
    expect(out[0].asking).toBeNull();
    expect(out[0].activity).toBe("working");
    expect(out[1]).toBe(rows[1]);
    // So the card and the count drop with it.
    expect(decisionCards({ instances: out }).map((c) => c.title)).toEqual(["web"]);
  });

  it("an answer to another ask (the row already moved on) changes nothing", () => {
    const rows = [asks("api", "d1", 8)];
    expect(rowsAnswered(rows, "api", { dialog_id: "d1", seq: 7 })).toBe(rows);
    expect(rowsAnswered([asks("api", "d2")], "api", { dialog_id: "d1" })[0].asking).not.toBeNull();
    expect(rowsAnswered(rows, "gone", { seq: 8 })).toBe(rows);
  });

  it("an answer that named no prompt (typed into the terminal) answers the one that is up", () => {
    expect(answersRow(asks("api"), { dialog_id: null, seq: null })).toBe(true);
    expect(answersRow(inst("api"), {})).toBe(false);
    expect(answersRow(inst("api", { asking: { kind: "question", text: "Merge?", ts: 1, dialog_id: null, parsed: false, source: null } }), {})).toBe(false);
  });
});

describe("the ask arrives with its prompt", () => {
  it("clarify with data.asking: the row asks at once, prompt included", () => {
    const rows = [inst("api", { activity: "working" })];
    const out = rowsAsking(rows, "api", askingRow(), NOW + 5);
    expect(out[0].activity).toBe("clarify");
    expect(out[0].asking?.seq).toBe(7);
    // The same event twice (or the poll already said it): the same array.
    expect(rowsAsking(out, "api", askingRow(), NOW + 6)).toBe(out);
    expect(rowsAsking(rows, "api", null, NOW)).toBe(rows);
    expect(rowsAsking(rows, "api", { kind: "question" }, NOW)).toBe(rows);
  });

  it("the card's first paint has the question and live buttons: no 'Reading the prompt…'", () => {
    const pushed = pushedDialog(normAsking(askingRow()));
    expect(pushed?.id).toBe("d1");
    expect(pushed?.seq).toBe(7);
    const rows = [asks("api")];
    // The deck draws from the row's own prompt while no read has come back.
    const card = decisionCards({ instances: rows, dialogs: { api: pushed as Dialog } })[0];
    expect(card.loading).toBeFalsy();
    expect(card.approve.op).toEqual({ op: "answer", key: "1" });
    expect(card.key).toBe("ask:api#7");
    // Without the push it is the waiting card, under the SAME key.
    const waitCard = decisionCards({ instances: [inst("api", { activity: "clarify", asking: askingRow("d1", 7, null) })] })[0];
    expect(waitCard.loading).toBe(true);
    expect(waitCard.key).toBe(card.key);
  });

  it("only a parsed permission or choice prompt is painted from the push", () => {
    expect(pushedDialog(null)).toBeUndefined();
    expect(pushedDialog({})).toBeUndefined();
    expect(pushedDialog({ dialog: { ...body(), parsed: false } })).toBeUndefined();
    expect(pushedDialog({ dialog: { ...body(), id: "" } })).toBeUndefined();
    // The question tool's keys come from the coloured read: never from here.
    expect(pushedDialog({ dialog: { ...body(), kind: "select" } })).toBeUndefined();
  });

  it("the deck, the rail strip and the events are wired to it", () => {
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    expect(view).toContain("const pushed = pushedDialog(askingOf(byTitle.get(t) || {}));");
    expect(squash(code("components/AnswerStrip.tsx"))).toContain('if (pushed) dispatch({ type: "loaded", dialog: pushed });');
    const q = squash(code("state/queries.ts"));
    expect(q).toContain('ev.subscribe("session.answered", (env) => {');
    expect(q).toContain("rowsAnswered(before, title, env.data || {})");
    expect(q).toContain("rowsAsking(before, title, env.data.asking, env.ts)");
  });
});

describe("one count: the tab and the stack read the same cards", () => {
  const review = (id: string) => ({ id, state: "open", session: "s-" + id, title: "Work " + id, claims: [], created: NOW, updated: NOW }) as never;

  it("the stack says each number for what it counts", () => {
    expect(tallyWords({ needs: 5, check: 6 })).toBe("5 need you · 6 to check");
    expect(tallyWords({ needs: 1, check: 0 })).toBe("1 needs you");
    expect(tallyWords({ needs: 0, check: 2 })).toBe("2 to check");
    expect(tallyWords({ needs: 0, check: 0 })).toBe("");
  });

  it("the stack's 'need you' is the list's count, the number every badge shows", () => {
    const instances = [asks("api"), asks("web", "d2", 3), inst("docs")];
    const reviews = [review("a"), review("b"), review("c")];
    const cards = decisionCards({ instances, reviews });
    const list = waitingList(attentionRows({ instances }), reviews);
    const t = stackTally(cards);
    expect(t.needs).toBe(list.count);
    expect(t.needs).toBe(2);
    expect(t.needs + t.check).toBe(cards.length);
    // A card decided here leaves the number at once.
    expect(stackTally(cards.slice(1)).needs).toBe(1);
  });

  it("the lower bar's tab shows the stack's own number while the stack is up (T-034)", () => {
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    // The head and the published count come from the same cards.
    expect(view).toContain("const tally = useMemo(() => stackTally(deck), [deck]); const pill = stackPill(tally);");
    expect(view).toContain("setStackPill(allPill);");
    expect(view).toContain("useEffect(() => () => setStackPill(undefined), []);");
    // The head prints the server's one count when there is one (T-173).
    expect(view).toContain("const headPill = onePill !== undefined ? onePill : pill;");
    expect(view).toContain("{ pill: headPill, parts, face: top ? face || cardFace(top, wordSet) : null }");
    expect(view).not.toContain("progressWords(");
    const bar = squash(code("components/LowerBar.tsx"));
    // The server's one count (lib/oneList, T-173) rules when there is one.
    expect(bar).toContain("const live = useStackPill(); const shown = live === undefined || oneCount ? pill : live;");
    expect(bar).toContain("needs: shown ? shown.n : 0, needsWords: shown?.label,");
  });
});
