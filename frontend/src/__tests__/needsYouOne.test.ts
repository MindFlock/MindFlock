/** One rule for "what needs the person" (lib/needsYou, lib/decisions).
 *
 * Testers saw "Nothing needs you" / "All caught up" while a publish to
 * production waited for their Approve in Your list; a session with two
 * contradicting cards (paused AND finished), so the deck held 11 where the
 * badge said 4; and a List view that left out the cards' "Stopped or
 * failing" group. Pinned here: a to-do that waits on the person is a
 * waiting row and counts everywhere; one session gives at most one card,
 * the most urgent; the List gets the trouble group. */

import { describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import { code } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { needsYouRows, needsYouCount } = await import("../lib/needsYou");
const { decisionCards, troubleCards, bandOf, cardSubject, typeWords, cardName } = await import("../lib/decisions");
const { waitingList } = await import("../lib/waiting");
const { attentionRows } = await import("../lib/needsYou");
const { waitingActions, needsAttention } = await import("../components/outbox/outbox");
const { cardFace } = await import("../lib/cardFace");

function inst(title: string, over: Partial<Instance> = {}): Instance {
  return { title, status: "running", activity: "idle", activity_since: 100, workspace_missing: false, stage: "idle", diff_stat: null, ...over } as Instance;
}
const todoRow: OutboxWaiting = {
  key: "todo::w4",
  title: "",
  run: null,
  kind: "todo",
  reason: "Waits for your approval: publish the pricing rules",
  since: 1000,
  text: "Publish the pricing rules to production",
  preview: null,
  actions: ["open_list"],
  todo: { id: "w4", why: "approval", what: "publish the pricing rules" },
} as unknown as OutboxWaiting;

describe("a to-do that waits on you needs you", () => {
  const src = { instances: [inst("api")], waiting: [todoRow] };
  it("is counted — the badge, the tab and the bell read this one list", () => {
    const rows = needsYouRows(src);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ kind: "approval", title: "" });
    expect(needsYouCount(rows)).toBe(1);
    expect(needsAttention([], [todoRow])).toHaveLength(1); // the bell is not "All caught up"
    expect(waitingList(attentionRows(src)).count).toBe(1);
  });
  it("has a card in the deck that says what waits and opens Your list", () => {
    const [c] = decisionCards(src);
    expect(c).toMatchObject({ kind: "team", want: "On your list: Publish the pricing rules to production", reason: "Waits for your approval: publish the pricing rules", todo: { id: "w4" } });
    expect(bandOf(c)).toBe("needs");
    expect(cardSubject(c, (t) => t)).toBe("Your list");
    expect(cardFace(c).yes).toMatchObject({ label: "Open Your list", run: { do: "approve" } });
    expect(code("components/decisions/DecisionsView.tsx")).toContain('if (card.todo) return useUi.getState().openDecisions({ tab: "todo" });');
  });
  it("is named for what it is, and the bell does not say All caught up over it", () => {
    const [c] = decisionCards(src);
    expect(typeWords(c, "team")).toBe("Your list");
    expect(cardName(c, (t) => t)).toBe("Your list");
    expect(code("components/NotificationsBell.tsx")).toContain('{attn.length > 0 ? "No other news. " : "All caught up. "}');
  });
  it("its one button, in the bell too", () => {
    expect(waitingActions(todoRow, { row: false, run: false, task: false })).toEqual([{ key: "open_list", label: "Open Your list", primary: true, title: "Its answers are on the to-do, in Your list" }]);
    expect(code("components/outbox/WaitingRow.tsx")).toContain('case "open_list":');
  });
});

describe("one session, one card", () => {
  const review = (session: string) => ({ id: "r-" + session, session, branch: "b", state: "open", summary: "Done", steps: [], checks: [] }) as never;
  it("a session asking keeps its prompt card; its finished card waits", () => {
    const asking = inst("search-index", { activity: "clarify", asking: { kind: "dialog", text: "Proceed?", ts: 5, dialog_id: "d1", parsed: true } } as Partial<Instance>);
    const quiet = inst("docs");
    const cards = decisionCards({ instances: [asking, quiet], reviews: [review("search-index"), review("docs")] });
    expect(cards.filter((c) => c.title === "search-index").map((c) => c.kind)).toEqual(["permission"]);
    expect(cards.filter((c) => c.title === "docs").map((c) => c.kind)).toEqual(["ready_to_check"]);
  });
  it("no session has two cards", () => {
    const crashed = inst("invoice-cleanup", { activity: "offline", exit: { code: 1 } } as Partial<Instance>);
    const cards = decisionCards({ instances: [crashed], reviews: [review("invoice-cleanup")] });
    const mine = cards.filter((c) => c.title === "invoice-cleanup");
    expect(mine.map((c) => c.kind)).toEqual(["agent_stopped"]);
    // Up again: its finished card is back.
    const up = decisionCards({ instances: [inst("invoice-cleanup")], reviews: [review("invoice-cleanup")] });
    expect(up.map((c) => c.kind)).toEqual(["ready_to_check"]);
  });
});

describe("the List shows the Stopped or failing group too", () => {
  it("troubleCards is the deck's middle band", () => {
    const src = { instances: [inst("flaky", { checks: { state: "failing" } } as Partial<Instance>)], reviews: [] };
    const all = decisionCards(src);
    expect(troubleCards(src)).toEqual(all.filter((c) => bandOf(c) === "trouble"));
  });
  it("Decisions' List draws it between Needs you and Ready to check", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("middleCount={trouble.length}");
    expect(view).toContain('<section className="todo-group todo-trouble" id="todo-group-trouble"');
    const board = code("components/todo/TodoDialog.tsx");
    expect(board).toContain("{parts.needs && middle}");
    expect(board).toContain("const empty = rows.length === 0 && cards.length === 0 && middleCount === 0;");
  });
});
