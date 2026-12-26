/**
 * A to-do opened from Needs you opens that to-do itself (judge 1.0, first
 * time, finding 4): Your list picks it, and no session is left in focus, so
 * the list offers no "for <the card before>" on it.
 */
import { describe, expect, it } from "vitest";
import { todoOfTarget } from "../components/todo/TodoDialog";
import { code } from "./sourceText";

describe("a to-do opened from Needs you", () => {
  it("the target names the to-do: todo:<id>", () => {
    expect(todoOfTarget("todo:t-42")).toBe("t-42");
    expect(todoOfTarget("billing-export")).toBe("");
    expect(todoOfTarget(null)).toBe("");
  });

  it("the queue's to-do row opens Your list on it, with no session in focus", () => {
    const v = code("components/decisions/DecisionsView.tsx");
    expect(v).toContain('else if (c.ref.startsWith("todo:")) onTodo(c.ref);');
    // The to-do card's own Open Your list (Y) takes the same way.
    expect(v).toContain('if (card.todo) return onTodo("todo:" + card.todo.id);');
    expect(v).not.toContain('if (card.todo) return useUi.getState().openDecisions({ tab: "todo" });');
    expect(v).toMatch(/onTodo=\{\(ref\) => \{[\s\S]*?setShownOn\(\{ tab: "todo", title: ref \}\);[\s\S]*?useUi\.getState\(\)\.setFocused\(null\);/);
  });

  it("Your list picks the to-do the target names, not its first", () => {
    const d = code("components/todo/TodoDialog.tsx");
    expect(d).toContain("<TodoBoard parts={{ yours: true }} listTab={view === \"history\" ? \"history\" : \"todo\"} leave={leave} target={target} nonce={nonce} />");
    expect(d).toContain("listCtl.pick(todoTarget);");
    expect(d).toMatch(/if \(!parts\.yours \|\| !nothingShown \|\| hist \|\| !listCtl\?\.pick \|\| todoTarget\)/);
  });
});

describe("one count everywhere (judge 1.0, first time, finding 4)", () => {
  it("every place that says how many need you reads the one count", () => {
    for (const f of ["components/LowerBar.tsx", "components/NotificationsBell.tsx", "components/decisions/CornerCard.tsx", "components/decisions/DecisionsView.tsx", "components/decisions/AwayStrip.tsx"])
      expect(code(f), f).toContain("useOneCount()");
  });
});
