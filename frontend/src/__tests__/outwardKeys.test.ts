/** The same key never means "mark it checked" on one card and "commit and
 * push" on the next (lib/cardFace `outward`).
 *
 * A tester pressed Y down a run of finished cards — "Marks it checked.
 * Nothing is committed or pushed" — and one of them, in the same place,
 * colour and key, committed and pushed. Pinned here: a button that
 * commits, pushes, opens a pull request, merges, publishes or deletes
 * carries no key and says exactly what it does; Y on its card does nothing;
 * and "are you sure?" is not answered by Y either. */

import { describe, expect, it, vi } from "vitest";
import type { DecisionCard } from "../lib/decisions";
import { code } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { cardFace, isOutward, outwardWords, outwardKeyLine, keyHints, faceKey } = await import("../lib/cardFace");
const { reviewYes } = await import("../lib/buttonWords");

const off = (label: string) => ({ label, op: null, why: "" });
function card(over: Partial<DecisionCard>): DecisionCard {
  return {
    key: "k",
    kind: "ready_to_check",
    title: "search-index",
    device: "",
    chip: { label: "Ready", tone: "done" },
    want: "Finished — does it look right?",
    reason: "",
    prep: {},
    approve: { label: "Looks good", op: { op: "verdict", verdict: "looks_good" }, why: "" },
    reject: off("Reject"),
    steer: { label: "Steer", op: { op: "send" }, why: "", placeholder: "" },
    hasDiff: false,
    since: 0,
    ...over,
  } as DecisionCard;
}

describe("a finished card", () => {
  it("that ships nothing: Y marks it checked", () => {
    const f = cardFace(card({}));
    expect(f.yes).toMatchObject({ label: "Looks great: mark it reviewed", key: "Y", effect: "Marks it checked. Nothing is committed or pushed" });
    expect(f.yes?.outward).toBeFalsy();
    expect(faceKey(f, "y")).toBe(f.yes);
  });
  it.each([
    ["commit", "Looks great: commit"],
    ["push", "Looks great: commit, push"],
    ["pr", "Looks great: commit, push, open PR"],
    ["merge", "Looks great: commit, push, open PR, merge when green"],
  ])("that ships as far as %s: the button says so and has no key", (ships, label) => {
    const f = cardFace(card({ ships }));
    expect(f.yes).toMatchObject({ label, key: "", outward: true });
    expect(faceKey(f, "y")).toBeNull();
    expect(keyHints(f).some((h) => h.key === "Y")).toBe(false);
  });
  it("the label is the set's review word, a colon and how far it goes (SPEC §6.2)", () => {
    expect(reviewYes("plain", "push")).toBe("Looks good: commit, push");
    // Nothing ships: no shipping word (OD-52).
    expect(reviewYes("casual", "")).toBe("Nice: mark it reviewed");
    expect(cardFace(card({ ships: "push" }), "casual").yes?.label).toBe("Ship it: commit, push");
  });
});

describe("other cards that send work out", () => {
  it.each(["Commit", "Push", "Open PR", "Merge PR", "Open the PR and merge", "Publish", "Delete the branch"])("“%s” takes a click", (label) => {
    const f = cardFace(card({ kind: "ship", approve: { label, op: { op: "ship" } as never, why: "" } }));
    expect(f.yes).toMatchObject({ label, key: "", outward: true });
  });
  it("a route paused before a stop that pushes: Carry on names the stop and has no key", () => {
    const paused = card({
      kind: "route_paused",
      approve: { label: "Carry on", op: { op: "flight", verb: "resume" }, why: "Run “Push”" },
      flight: { id: "f1", step_id: "s3", stepKind: "ship", stepTitle: "Push" },
    });
    expect(cardFace(paused).yes).toMatchObject({ label: "Carry on: run “Push”", key: "", outward: true });
    const plain = card({ ...paused, flight: { id: "f1", step_id: "s2", stepKind: "agent", stepTitle: "Write the tests" } });
    expect(cardFace(plain).yes).toMatchObject({ label: "Carry on", key: "Y" });
    expect(cardFace(plain).yes?.outward).toBeFalsy();
  });
  it("a button that only opens a form or a note is not one", () => {
    expect(isOutward({ label: "Open a PR…", effect: "", key: "Y", run: { do: "approve" } })).toBe(false);
    expect(isOutward({ label: "Open the session", effect: "", key: "O", run: { do: "open" } })).toBe(false);
    const pr = cardFace(card({ kind: "ready_for_pr", approve: { label: "Open PR", op: { op: "pr" } as never, why: "" } }));
    expect(pr.yes).toMatchObject({ label: "Open a PR…", key: "Y" });
  });
  it("words that do not send anything out keep their key", () => {
    for (const w of ["Looks great", "Carry on", "Retry", "Done", "Sure, just this once", "Try again"]) expect(outwardWords(w)).toBe(false);
    for (const w of ["Commit", "commit and push", "Merge", "Open the PR", "Publish it", "Delete"]) expect(outwardWords(w)).toBe(true);
  });
});

describe("the deck's Y", () => {
  const view = code("components/decisions/DecisionsView.tsx");
  it("does nothing on an outward card but say so", () => {
    expect(view).toContain("if (face?.yes?.outward && !face.yes.off) {");
    expect(view).toContain("return void toast(outwardKeyLine(face.yes));");
    expect(outwardKeyLine({ label: "Looks great, commit and push" })).toBe("“Looks great, commit and push” sends work out. Click the button to do it — no key does.");
  });
  it("never answers “are you sure?”", () => {
    expect(view).toContain("if (confirming) return void setShake((n) => n + 1);");
    expect(view).not.toContain("if (confirming) return press(confirming, true);");
    expect(view).not.toMatch(/confirm\?\.go\}\s*<kbd>Y<\/kbd>/);
  });
});
