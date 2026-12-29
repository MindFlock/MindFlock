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

const { cardFace, isOutward, outwardWords, outwardKeyLine, keyHints, faceKey, shiftYes } = await import("../lib/cardFace");
const { CAREFUL_LINE, OUTWARD_LINE, SERVER_KINDS, keysOf, serverKeysFor } = await import("../lib/outwardKeys");
const { cardKeyAct } = await import("../components/decisions/DecisionCard");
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
    expect(f.yes).toMatchObject({ label: "Looks great: mark it reviewed", key: "Y", effect: "Marks it reviewed — nothing ships" });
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
  it("plain Y does nothing on an outward card but say why, on the card (SPEC §6.3)", () => {
    expect(view).toContain("if (face?.yes && !face.yes.off && (face.yes.careful || (face.yes.outward && !(c.shift && shiftYes(face))))) {");
    expect(view).toContain("return void setKeyLine(outwardKeyLine(face.yes));");
    expect(view).toContain("line={keyLine}");
    expect(outwardKeyLine({ label: "Looks great, commit and push" })).toBe(OUTWARD_LINE);
    expect(OUTWARD_LINE).toBe("Plain Y is off on this card because its Yes sends work out of this computer. Press Shift+Y, or click the button.");
    expect(outwardKeyLine({ careful: true })).toBe(CAREFUL_LINE);
  });
  it("Enter and → are plain Y: they never press an outward Yes", () => {
    expect(view).toContain('return run({ cmd: isAnyway(face?.yes) ? "reject" : "approve" });');
    expect(view).toContain('return run({ cmd: more === "right" ? "approve" : "reject" });');
  });
  it("never answers “are you sure?”", () => {
    expect(view).toContain("if (confirming) return void setShake((n) => n + 1);");
    expect(view).not.toContain("if (confirming) return press(confirming, true);");
    expect(view).not.toMatch(/confirm\?\.go\}\s*<kbd>Y<\/kbd>/);
  });
});

// --- T-179: the server says it (yes.outward / yes.careful) -------------------------

const served = (over: Record<string, unknown>) =>
  ({ id: "c1", kind: "review", glyph: "", band: "to_check", session: { title: "search-index" }, subject: "", since: 0, headline: "", short: "", ref: "session:search-index", yes: { label: "", effect: "", op: "yes", outward: false, careful: false }, ...over }) as never;
const keys = (outward: boolean, careful = false, outwardOps: string[] = []) => ({ outward, careful, outwardOps });
const Y = { key: "y" };
const SHIFT_Y = { key: "Y", shiftKey: true };

describe("the server decides, not the label (T-179)", () => {
  it("a review that only commits stays on this computer: Y presses it", () => {
    const f = cardFace(card({ ships: "commit" }), "friendly", keys(false));
    expect(f.yes).toMatchObject({ label: "Looks great: commit", key: "Y" });
    expect(f.yes?.outward).toBe(false);
    // Without the server's word the label is read as before: no key.
    expect(cardFace(card({ ships: "commit" })).yes).toMatchObject({ key: "", outward: true });
  });
  it("a Yes the server marks outward has no plain Y even when its words say nothing", () => {
    const f = cardFace(card({}), "friendly", keys(true));
    expect(f.yes).toMatchObject({ key: "", outward: true });
    expect(cardKeyAct(Y, card({}), f)).toEqual({ act: "say", line: OUTWARD_LINE });
  });
  it("a clean outward Yes: ⇧Y, and Shift+Y presses it (OD-99)", () => {
    const c = card({ ships: "push" });
    const f = cardFace(c, "friendly", keys(true));
    expect(shiftYes(f)).toBe(f.yes);
    expect(keyHints(f)).toContainEqual({ key: "⇧Y", word: "yes" });
    expect(cardKeyAct(SHIFT_Y, c, f)).toEqual({ act: "press", button: f.yes });
    expect(cardKeyAct(Y, c, f)).toEqual({ act: "say", line: OUTWARD_LINE });
  });
  it("a careful Yes has no key at all: Shift+Y does nothing either", () => {
    const c = card({ ships: "push" });
    const f = cardFace(c, "friendly", keys(true, true));
    expect(f.yes).toMatchObject({ key: "", careful: true });
    expect(shiftYes(f)).toBeNull();
    expect(keyHints(f).some((h) => h.key === "⇧Y" || h.key === "Y")).toBe(false);
    expect(cardKeyAct(SHIFT_Y, c, f)).toEqual({ act: "say", line: CAREFUL_LINE });
  });
  it("an outward Yes whose own check failed has no key, even when the server did not say careful", () => {
    const c = card({ ships: "push", prep: { checks: [{ text: "Tests pass", result: "fail" }] } as never });
    const f = cardFace(c, "friendly", keys(true));
    expect(f.yes).toMatchObject({ key: "", careful: true });
    expect(cardKeyAct(SHIFT_Y, c, f)).toEqual({ act: "say", line: CAREFUL_LINE });
    // And without a server card, the same.
    expect(cardFace(c).yes).toMatchObject({ key: "", careful: true });
  });
  it("a Yes that only opens where the act is confirmed keeps its key", () => {
    const opens = card({ kind: "plan", approve: { label: "Go", op: null, opens: true, why: "" } as never });
    expect(cardFace(opens, "friendly", keys(true, true)).yes?.careful).toBeFalsy();
  });
  it("R never runs a failed stop again that sends work out", () => {
    const halted = card({
      kind: "halted",
      approve: { label: "Please fix it", op: { op: "flight", verb: "fix" }, why: "" } as never,
      extras: [{ label: "Run it again", op: { op: "flight", verb: "retry" }, why: "", key: "R", show_on_full: true }] as never,
      flight: { id: "f1", step_id: "s3" } as never,
    });
    const again = (k: ReturnType<typeof keys> | null) => cardFace(halted, "friendly", k).quiet.find((b) => b.label === "Run it again");
    expect(again(keys(false))?.key).toBe("R");
    expect(again(keys(false, false, ["run_again"]))).toMatchObject({ key: "", outward: true });
  });
});

describe("finding the server's card for a card of the web's own", () => {
  it("the same session and a kind it can be", () => {
    const c = card({ kind: "ready_to_check" });
    const sc = served({ kind: "review", yes: { label: "", effect: "", op: "yes", outward: true } });
    // The served card itself rides along: a card to check takes its words
    // and how far its Yes goes from it (T-177).
    expect(serverKeysFor(c, [sc])).toEqual({ ...keys(true), served: sc });
  });
  it("never another kind's card for the same session", () => {
    const c = card({ kind: "ready_to_check" });
    expect(serverKeysFor(c, [served({ kind: "permission" })])).toBeNull();
    expect(serverKeysFor(c, [served({ ref: "session:other" })])).toBeNull();
    expect(serverKeysFor(c, null)).toBeNull();
  });
  it("a card with no Yes gives nothing; an outward extra is named", () => {
    expect(keysOf({ yes: null })).toBeNull();
    expect(keysOf({ yes: { label: "", effect: "", op: "yes" }, extras: [{ label: "Run it again", op: "run_again", outward: true }] })).toEqual(keys(false, false, ["run_again"]));
  });
  it("every server kind is reachable from a web kind (the server's YES_KEYS kinds)", () => {
    const reach = new Set(Object.values(SERVER_KINDS).flat());
    for (const k of ["permission", "choice", "question", "review", "stop", "verify_stop", "paused", "failed_stop", "plan", "ship", "ready_for_pr", "team_step", "scheduled_failure", "agent_closed", "approval", "verify", "checks", "memory", "budget", "scope", "branch_moved", "pr_checks"]) {
      expect(reach.has(k), k).toBe(true);
    }
    // Held-back code is the server's card alone, drawn from its copy: no web
    // card stands in for it (core/decision_kinds trust_card).
    expect(reach.has("setup")).toBe(false);
  });
});
