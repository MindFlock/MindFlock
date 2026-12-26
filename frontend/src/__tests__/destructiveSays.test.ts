/** The last pass of the button sweep (docs/qa/1.0-ux-sweep.md, "Destructive
 * presses"): each control that deletes, removes or closes asks first or
 * offers Undo, does what it says, and says that it did — or why not. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { refusedDelete } from "../lib/sessionActions";

describe("a refused Delete says why, from every menu", () => {
  it("the words: who holds the folder", () => {
    const r = refusedDelete("orchestrator", { inUse: ["worker-api"] });
    expect(r?.[0]).toBe("Can't delete orchestrator");
    expect(r?.[1]).toContain("worker-api");
    expect(refusedDelete("orchestrator", "done")).toBeNull();
    expect(refusedDelete("orchestrator", null)).toBeNull();
    expect(refusedDelete("orchestrator", { inUse: [] })).toBeNull();
  });

  it("the tile's ⋯ shows them after its Confirm (it used to drop the answer)", () => {
    const pane = code("components/grid/PaneMoreMenu.tsx");
    expect(pane).toMatch(/Promise\.resolve\(run\(\)\)\.then\(\(res\) => \{\s*const refused = refusedDelete\(name, res\);\s*if \(refused\) errorPop\(\.\.\.refused\);/);
  });
});

describe("Remove an account that sessions still use", () => {
  it("asks again in words, not the server's error text", async () => {
    const { accountInUseTitle } = await import("../components/settings/screens/accountWords");
    const msg =
      "still in use by 'usage-report' — swap it off it first (the pane's @account chip), or resend with force to run it on the CLI's own login";
    expect(accountInUseTitle("Personal", msg)).toBe("Personal is still used by usage-report");
    const many = "still in use by 'a', 'b' and 3 more — swap them off it first (the pane's @account chip), or resend with force";
    expect(accountInUseTitle("Work", many)).toBe("Work is still used by a, b and 3 more");
    expect(accountInUseTitle("Work", "something else")).toBe("Work is still used by some sessions");
  });

  it("the second ask uses them, and the removal says what went", () => {
    const src = code("components/settings/screens/Accounts.tsx");
    expect(src).toMatch(/force: accountInUseTitle\(gone\.label \|\| gone\.id, msg\)/);
    expect(src).toMatch(/title=\{removing\.force \? removing\.force \+ "\." :/);
    expect(src).toMatch(/"Removed " \+ \(r\.profile\.label \|\| r\.profile\.id\)/);
  });
});

describe("the route editor's Remove (a danger row) asks first", () => {
  it("opens a ui/Confirm that names the stop; Keep it leaves the route as it was", () => {
    const src = code("components/routes/RouteEditor.tsx");
    const menu = src.slice(src.indexOf("function StopRowMenu("), src.indexOf("/** The open row:"));
    // The row only asks; the Confirm's verb removes.
    expect(menu).toMatch(/id: "remove"[^\n]*onSelect: \(\) => setAsking\(true\)/);
    expect(menu).toMatch(/<Confirm[\s\S]*title=\{"Remove the stop “" \+ p\.step\.title \+ "”\?"\}[\s\S]*verb="Remove stop"[\s\S]*destructive[\s\S]*onConfirm=\{\(\) => \{\s*setAsking\(false\);\s*p\.onRemove\(\);/);
    expect(menu).not.toMatch(/onSelect: p\.onRemove/);
  });
});
