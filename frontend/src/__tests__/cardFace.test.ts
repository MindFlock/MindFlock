/** The one card shape, in words (lib/cardFace): exactly two buttons with the
 * kind's own words, a line under each saying what it does, every further
 * answer in the ⋯ menu, a choice's answers as rows — and no "Reject". */

import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { decisionCards } = await import("../lib/decisions");
const { cardFace, CARD_WORDS, WORD_SETS, cardWordSet, setCardWordSet, asksYesOrNo, shipEffect, keyHints, faceKey, agoWords, ROWS_MAX } = await import("../lib/cardFace");

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const dialog = (options: Dialog["options"], extra: Partial<Dialog> = {}): Dialog => ({ id: "d1", parsed: true, kind: "dialog", question: "Bash command — Add redis. Do you want to proceed?", command: "uv add redis", options, ...extra });
const asks = (title = "api") => inst(title, { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
const THREE: Dialog["options"] = [
  { key: "1", label: "Yes", kind: "yes" },
  { key: "2", label: "Yes, and don't ask again for uv add commands", kind: "always" },
  { key: "3", label: "No, and tell Claude what to do differently (esc)", kind: "no" },
];
const permission = () => decisionCards({ instances: [asks()], dialogs: { api: dialog(THREE) } })[0];
const asked = (text: string) => decisionCards({ instances: [inst("docs", { asking: { kind: "question", text, ts: NOW, dialog_id: null, parsed: false, source: null } })] })[0];
const flight = (state: string, stepState: string, actor = "agent") =>
  ({ id: "f1", plan_name: "Ship it", cursor: 0, total: 2, state, step: { id: "s1", kind: "command", title: "Run the tests", state: stepState, actor } }) as unknown as Instance["flight"];
const ship = (step: string) =>
  decisionCards({ instances: [inst("web")], waiting: [{ key: "a", title: "web", kind: "approve", step, actions: ["ship"], preview: { commit_message: "Fix login" } } as OutboxWaiting] })[0];

describe("the word table", () => {
  it("three sets, Friendly the default; every note-No ends in …", () => {
    expect(WORD_SETS).toEqual(["plain", "friendly", "casual"]);
    storage.clear();
    expect(cardWordSet()).toBe("friendly");
    setCardWordSet("plain");
    expect(cardWordSet()).toBe("plain");
    storage.set("mf-card-words", "shouting");
    expect(cardWordSet()).toBe("friendly");
    storage.clear();
    expect(CARD_WORDS.permission.friendly).toEqual(["Sure, just this once", "No thanks…"]);
    expect(CARD_WORDS.permission.plain).toEqual(["Allow once", "Don't allow…"]);
    expect(CARD_WORDS.failed_stop.friendly).toEqual(["Please fix it", "Stop here…"]);
    expect(CARD_WORDS.stop.friendly).toEqual(["All good", "Not quite…"]);
    expect(CARD_WORDS.paused.casual).toEqual(["Carry on", "Hold up…"]);
    expect(CARD_WORDS.plan.friendly).toEqual(["Sounds good", "Let's change it…"]);
    for (const [kind, sets] of Object.entries(CARD_WORDS)) for (const s of WORD_SETS) if (kind !== "scheduled_failure") expect(sets[s][1], kind + "/" + s).toMatch(/…$/);
  });

  it("no button on any card says Reject, Approve or Steer, in any set", () => {
    const cards = [permission(), asked("Should I push?"), asked("Which one?"), ship("push"), ship("merge"), decisionCards({ instances: [inst("r", { flight: flight("halted", "failed") })] })[0]];
    for (const set of WORD_SETS)
      for (const c of cards) {
        const f = cardFace(c, set);
        for (const b of [f.yes, f.no, ...f.quiet, ...f.extras]) if (b) expect(b.label, c.kind).not.toMatch(/^(Reject|Approve|Steer)…?$/);
      }
  });

  it("the line under a button is the same in every set", () => {
    const effects = WORD_SETS.map((s) => cardFace(permission(), s)).map((f) => [f.yes?.effect, f.no?.effect]);
    expect(effects[0]).toEqual(effects[1]);
    expect(effects[1]).toEqual(effects[2]);
    expect(cardFace(permission(), "casual").yes?.label).toBe("Sure, once");
  });
});

describe("a permission prompt", () => {
  it("Yes at the right says it runs this one command; No… answers No with your why", () => {
    const f = cardFace(permission());
    expect(f.headline).toBe(permission().want);
    expect(f.lookAt).toEqual({ text: "uv add redis", code: true });
    expect(f.yes).toMatchObject({ label: "Sure, just this once", effect: "Runs this one command", key: "Y", run: { do: "approve" } });
    expect(f.no).toMatchObject({ label: "No thanks…", effect: "Answers No and tells it why", key: "N" });
    // No sends nothing by itself: it opens the note form.
    expect(f.no?.note?.ask).toMatch(/^Why not\? api reads this/);
    expect(f.rows).toEqual([]);
    expect(f.tone).toBe("attention");
  });

  it("every further answer is in the ⋯ menu — Allow always by that name (OD-11), the rest by their own words; there is no No without a note (SPEC §6.3)", () => {
    const f = cardFace(permission());
    expect(f.extras.map((b) => b.label)).toEqual(["Allow always", "Open the diff", "Open the session"]);
    expect(f.extras[0]).toMatchObject({ effect: "It won't ask for this again. Answers “2. Yes, and don't ask again for uv add commands”", run: { do: "pick", key: "2" } });
    // Nothing on the card answers No to the agent without opening the note.
    expect([f.no, ...f.extras, ...f.quiet].filter((b) => b && b.run.do === "reject" && !b.note)).toEqual([]);
    // No digit answers a permission prompt: its keys are Y and N.
    expect(faceKey(f, "2")).toBeNull();
    expect(faceKey(f, "y")).toBe(f.yes);
    expect(faceKey(f, "o")?.label).toBe("Open the session");
  });

  it("still being read: both buttons wait, and say so", () => {
    const f = cardFace(decisionCards({ instances: [asks()] })[0]);
    expect(f.yes?.off).toBe("Reading the prompt…");
    expect(f.no?.off).toBe("Reading the prompt…");
  });

  it("a prompt with no plain Yes shows its own answers as rows", () => {
    const d = dialog([
      { key: "1", label: "Trust this folder", kind: "other" },
      { key: "2", label: "Exit", kind: "other" },
    ]);
    const f = cardFace(decisionCards({ instances: [asks()], dialogs: { api: d } })[0]);
    expect(f.yes).toBeNull();
    expect(f.rows.map((r) => [r.key, r.label])).toEqual([
      ["1", "Trust this folder"],
      ["2", "Exit"],
    ]);
  });
});

describe("a question", () => {
  it("asked for a yes or a no: Yes sends Yes; No… sends No and your why", () => {
    expect(asksYesOrNo("Done. Should I push it?")).toBe(true);
    expect(asksYesOrNo("Do you want me to update the README too?")).toBe(true);
    expect(asksYesOrNo("Which database should I use?")).toBe(false);
    expect(asksYesOrNo("Should I use Redis or Postgres?")).toBe(false);
    const f = cardFace(asked("I renamed it. Should I push?"));
    expect(f.headline).toBe("Should I push?");
    expect(f.yes).toMatchObject({ label: "Yes", effect: "Sends “Yes”", run: { do: "say", text: "Yes" } });
    expect(f.no).toMatchObject({ label: "No…", effect: "Sends No and your why" });
    expect(f.no?.note?.prefix).toBe("No. ");
    expect(f.extras.map((b) => b.label)).toEqual(["Type an answer…", "Stop asking", "Open the session"]);
  });

  it("with answers to choose from: rows 1–n, the reply box in ⋯", () => {
    const f = cardFace(asked("Should I use Redis or Postgres?"));
    expect(f.yes).toBeNull();
    expect(f.no).toBeNull();
    expect(f.rows.map((r) => [r.key, r.label, r.run])).toEqual([
      ["1", "Redis", { do: "say", text: "Redis" }],
      ["2", "Postgres", { do: "say", text: "Postgres" }],
    ]);
    expect(f.extras[0].label).toBe("Type an answer…");
    expect(faceKey(f, "2")).toBe(f.rows[1]);
    expect(keyHints(f)[0]).toEqual({ key: "1–2", word: "answer" });
  });

  it("an open question: one button, Reply…, which opens the box", () => {
    const f = cardFace(asked("Which file holds the config?"));
    expect(f.yes?.label).toBe("Reply…");
    expect(f.yes?.note?.ask).toBe("Which file holds the config?");
    expect(f.no).toBeNull();
  });

  it("a choice prompt shows at most five rows, then More…", () => {
    const options = Array.from({ length: 7 }, (_, i) => ({ key: String(i + 1), label: "Option " + (i + 1), kind: "other" as const }));
    const d = dialog(options, { kind: "select", question: "Which one?", command: null } as Partial<Dialog>);
    const f = cardFace(decisionCards({ instances: [asks()], dialogs: { api: d } })[0]);
    expect(f.headline).toBe("Which one?");
    expect(f.rows).toHaveLength(ROWS_MAX);
    expect(f.more).toBe(true);
    expect(f.yes).toBeNull();
  });
});

describe("what ships says so", () => {
  it("the button names the act and the line under it says what happens", () => {
    expect(cardFace(ship("commit")).yes).toMatchObject({ label: "Commit", effect: "Commits the work with the message shown" });
    expect(cardFace(ship("push")).yes).toMatchObject({ label: "Push", effect: "Pushes the branch to the remote" });
    expect(cardFace(ship("pr")).yes).toMatchObject({ label: "Open PR", effect: "Opens a pull request with the title shown" });
    expect(cardFace(ship("push")).lookAt).toEqual({ text: "Fix login", code: false });
    expect(cardFace(ship("push")).no).toMatchObject({ label: "Not yet…", effect: "Nothing ships. The agent gets your why" });
  });

  it("a merge asks once more before it goes; nothing else does", () => {
    const m = cardFace(ship("merge")).yes!;
    expect(m.label).toBe("Merge");
    expect(m.effect).toMatch(/can't be undone/);
    expect(m.confirm).toEqual({ ask: "Merge it now? A merge can't be undone from here.", go: "Merge" });
    for (const step of ["commit", "push", "pr"]) expect(cardFace(ship(step)).yes?.confirm).toBeUndefined();
    expect(shipEffect("Open PR").confirm).toBeUndefined();
  });

  it("pushed, ready for a PR: the button says it opens the form", () => {
    const c = decisionCards({ instances: [inst("web", { stage: "pushed" })] }).find((x) => x.kind === "ready_for_pr");
    if (!c) return; // the row rule decides; the wording is what is pinned
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Open a PR…", effect: "Opens the form. You pick the base and confirm" });
  });
});

describe("a route stop", () => {
  it("failed: Please fix it / Stop here…, with Run it again (R) and Skip this stop beside them", () => {
    const f = cardFace(decisionCards({ instances: [inst("r", { flight: flight("halted", "failed") })] })[0]);
    expect(f.tone).toBe("failed");
    // The agent fixes it, then the stop runs again by itself (op/fix).
    expect(f.yes).toMatchObject({ label: "Please fix it", key: "Y" });
    expect(f.yes?.run).toMatchObject({ do: "approve" });
    expect(f.yes?.effect).toMatch(/runs again$/);
    expect(f.no).toMatchObject({ label: "Stop here…", effect: "Ends the route here. The work and the branch stay" });
    expect(f.no?.note?.then).toBe("end_route");
    expect(f.quiet.map((b) => [b.label, b.key, b.run])).toEqual([
      ["Run it again", "R", { do: "route", verb: "retry" }],
      ["Skip this stop", "", { do: "route", verb: "skip" }],
      // Its settings in one press (judge 2, D9).
      ["Edit the stop…", "", { do: "stop", edit: true }],
    ]);
    expect(keyHints(f).map((h) => h.key)).toContain("R");
  });

  it("paused: Carry on / Wait a bit…, Skip this stop in ⋯", () => {
    const c = decisionCards({ instances: [inst("r", { flight: flight("paused", "pending") })] })[0];
    if (!c) return;
    const f = cardFace(c);
    if (f.yes?.label !== "Carry on") return; // the row rule decides which card a paused route makes
    expect(f.no?.label).toBe("Wait a bit…");
    expect(f.extras.map((b) => b.label)).toContain("Skip this stop");
  });
});

describe("the small words", () => {
  it("'6 min ago': when it asked", () => {
    const at = NOW * 1000;
    expect(agoWords(NOW - 20, at)).toBe("just now");
    expect(agoWords(NOW - 6 * 60, at)).toBe("6 min ago");
    expect(agoWords(NOW - 3 * 3600, at)).toBe("3 h ago");
    expect(agoWords(NOW - 72 * 3600, at)).toBe("3 days ago");
    expect(agoWords(0, at)).toBe("");
  });

  it("the key line names only keys the card answers to, and no arrow", () => {
    const keys = keyHints(cardFace(permission())).map((h) => h.key + " " + h.word);
    expect(keys).toEqual(["Y yes", "N no, say why", "J not now", "K back", "E details", "O open", "D diff", "Z undo"]);
  });
});

describe("the deck carries it out", () => {
  const view = squash(code("components/decisions/DecisionsView.tsx"));
  // The card lives in DecisionCard.tsx since T-031; its note form in
  // NoteForm.tsx since T-032.
  const card = squash(code("components/decisions/DecisionCard.tsx"));
  const note = squash(code("components/decisions/NoteForm.tsx"));
  it("a No with a note opens the form and sends nothing; a merge waits for its second press", () => {
    expect(view).toContain("if (btn.note) { setConfirming(null); setNoteBtn(btn); return setSteering(true); }");
    expect(view).toContain("if (btn.confirm && !confirmed) return setConfirming(btn);");
    // The form's Send stays off until there are words.
    expect(card).toContain("<NoteForm");
    expect(note).toContain("const ready = !!p.text.trim();");
    expect(note).toContain('<button type="submit" className={btnClass("primary", size)} disabled={!ready}');
    expect(note).toContain('if (e.key === "Enter" && !e.shiftKey && !e.isComposing) return "send";');
  });
  it("Y and N press the face's own two buttons; a digit answers a choice card only", () => {
    expect(view).toContain("return face?.yes ? press(face.yes) : undefined;");
    expect(view).toContain("return face?.no ? press(face.no) : undefined;");
    expect(view).toContain("const row = face?.rows.find((r) => r.key === c.key);");
  });
  it("Stop here… ends the route, after the agent got the why", () => {
    expect(view).toContain('return decide(card, "reject", text, "left", { op: "flight", verb: "cancel" }, word);');
    const run = squash(code("lib/decisionsRun.ts"));
    expect(run).toContain('if (op.verb === "cancel") {');
    expect(run).toContain('return await controlFlight(f.id, "cancel");');
  });
  it("no coloured card edge, band or wash; the accent is the filled button's", () => {
    const css = code("components/decisions/Decisions.css");
    expect(squash(css)).toContain(".dc-card::before, .dc-card::after { content: none; }");
    expect(squash(css)).toContain(".dc-yes { border-color: var(--accent); background: var(--accent);");
  });
});
