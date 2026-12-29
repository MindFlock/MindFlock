/** Wave 1.20, cards-hold-still: what the second pair of judges found on the
 * cards (docs/qa/1.0-judge2-daily.md D4, D8, D9; 1.0-judge2-newcomer.md N6,
 * N7).
 *
 * - D4: the card being read never turns into another question under the
 *   hand, not even for the same session: it stays, marked "This changed",
 *   and takes no answer (lib/deckHold `changedUnder`); a prompt that was only
 *   read is no change (`sameAsk`), for the hold and for the guard
 *   (`nextShowing`).
 * - D8: MindFlock's own questions name what they are about ("mac-mini") in
 *   the toast, the struck row and Your answers.
 * - N6: the pop-up's "No thanks…" asks why first, with Cancel.
 * - N7: Your answers lists every answer (a choice and a question answered
 *   in the pop-up too) and no to-do box sits under it.
 * - D9: a failed stop's Open shows that stop's output; its card has "Edit the
 *   stop…"; after Save its dialog says "Saved. Run it again?". */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
const posted: Array<{ path: string; json: unknown }> = [];
vi.mock("../api/client", () => ({
  api: vi.fn(async (path: string, o?: { json?: unknown }) => {
    posted.push({ path, json: o?.json });
    return {};
  }),
  instApi: vi.fn(async () => ({})),
  ApiError: class extends Error {},
}));

const { sameAsk, changedUnder, heldKey, nextShowing, NOTHING_SHOWN, CHANGED_HEAD, SEE_NEW } = await import("../lib/deckHold");
const { cardSubject, decisionCards } = await import("../lib/decisions");
const { servedCard } = await import("../components/decisions/kinds/served");
const { serverKept, logAnswer } = await import("../lib/answerLog");
const { cardFace, EDIT_STOP } = await import("../lib/cardFace");
const { stopAskFor, STOP_ASK_MS } = await import("../lib/stopOpen");
const { selectSaid, noAsksWhy } = await import("../components/dialogs/AskDialog");
const { stopOutput } = await import("../components/decisions/DecisionCard");

const VIEW = squash(code("components/decisions/DecisionsView.tsx"));
const ASK = squash(code("components/dialogs/AskDialog.tsx"));
const STOP = squash(code("components/flights/StopDialog.tsx"));
const LINE = squash(code("components/flights/useSessionLine.tsx"));

const card = (key: string, title: string, kind: string, want = "", loading = false) => ({ key, title, kind, want, loading });

describe("D4: the card shown never turns into another question", () => {
  it("a prompt only read is the same ask; a new question of the same session is not", () => {
    // Its text came in: a permission not read yet, read as a choice or a plan.
    expect(sameAsk(card("ask:api@100", "api", "permission", "Wants your permission", true), card("ask:api@d1", "api", "choice", "Which database?"))).toBe(true);
    expect(sameAsk(card("ask:api#3", "api", "permission", "", true), card("card:plan_prompt-9", "api", "ask", "A plan"))).toBe(true);
    // An older server's prompt redrawn under another dialog id.
    expect(sameAsk(card("ask:api@d1", "api", "permission", "npm test"), card("ask:api@d2", "api", "permission", "npm test"))).toBe(true);
    // The same card on the server (its id lives as long as the ask).
    expect(sameAsk(card("stopped:api@1", "api", "agent_closed", "Agent closed"), card("card:agent_closed-1", "api", "ask", "Its agent stayed closed"), { was: "agent_closed-1", now: "agent_closed-1" })).toBe(true);
    // The judge's case: a review became "'Push' failed".
    expect(sameAsk(card("checks:search-index@1:review", "search-index", "ready_to_check", "Finished… does it look right?"), card("halt:f1:push", "search-index", "halted", "“Push” failed"))).toBe(false);
    // One stop's ask, then the next stop's: same kind, other words.
    expect(sameAsk(card("step:f1:a", "docs", "route_step", "Waiting for you at “Read it”"), card("step:f1:b", "docs", "route_step", "Waiting for you at “Publish”"))).toBe(false);
    // A read prompt (not loading) that became another kind is another ask.
    expect(sameAsk(card("ask:api#3", "api", "permission", "uv add redis"), card("ask:api#4", "api", "choice", "Which database?"))).toBe(false);
  });

  it("changedUnder: only when the shown card left by itself and its session asks something else", () => {
    const shown = card("checks:si@1", "si", "ready_to_check", "Does it look right?");
    const pushFailed = card("halt:f1:push", "si", "halted", "“Push” failed");
    const other = card("ask:web#1", "web", "permission", "npm test");
    const none = () => false;
    expect(changedUnder(shown, [pushFailed, other], none)?.key).toBe("halt:f1:push");
    // Still there: nothing changed.
    expect(changedUnder(shown, [shown, pushFailed], none)).toBeNull();
    // Answered (or put off) here: the next card is the person's doing.
    expect(changedUnder(shown, [pushFailed], (k) => k === shown.key)).toBeNull();
    // Its session has nothing else: it simply left.
    expect(changedUnder(shown, [other], none)).toBeNull();
    // Only read: follows quietly.
    expect(changedUnder(card("ask:si@1", "si", "permission", "", true), [card("ask:si@d1", "si", "choice", "Which?")], none)).toBeNull();
  });

  it("the hold follows the same ask only, never another of the same kind", () => {
    const held = { key: "step:f1:a", title: "docs", kind: "route_step", want: "Waiting for you at “Read it”" };
    expect(heldKey([card("step:f1:b", "docs", "route_step", "Waiting for you at “Publish”")], held)).toBe("");
    expect(heldKey([card("step:f1:a2", "docs", "route_step", "Waiting for you at “Read it”")], held)).toBe("step:f1:a2");
  });

  it("the guard's clock follows the ask: a prompt only read keeps it, another question starts it again", () => {
    const loading = nextShowing(NOTHING_SHOWN, card("ask:api@100", "api", "permission", "", true), { now: 1000 });
    expect(nextShowing(loading, card("ask:api#3", "api", "choice", "Which database?"), { now: 1300 }).at).toBe(1000);
    expect(nextShowing(loading, card("ask:web#1", "web", "permission", "npm test"), { now: 1300 })).toMatchObject({ at: 1300, changed: true });
  });

  it("the deck keeps the changed card, says so, and lets only J and See the new one through", () => {
    expect(CHANGED_HEAD).toBe("This changed: see the new one");
    expect(VIEW).toContain("if (!staleNow && shownTop.current && changedUnder(shownTop.current.card, natural, acted, sidOf, shownTop.current.sid)) staleNow = shownTop.current.card;");
    expect(VIEW).toContain("if (staleNow) return c.cmd === \"later\" ? seeNew() : flagChanged();");
    expect(VIEW).toContain("if (staleNow) return flagChanged();");
    expect(VIEW).toContain('id="dc-changed" role="status" aria-live="polite"');
    expect(VIEW).toContain('id="dc-see-new" onClick={seeNew}');
    expect(SEE_NEW).toBe("See the new one");
    // A link to a session's card still opens it at once: the start card is
    // followed as before (test_a_link_opens_its_card_at_once).
    expect(VIEW).toContain("followStartKey(cards, s, (k) => doneSet.has(k) || later.includes(k) || decided.some((d) => d.key === k))");
  });
});

describe("D8: MindFlock's own questions name what they are about", () => {
  const takes = servedCard({
    id: "device_takes-1",
    kind: "device_takes",
    glyph: "k-move",
    band: "blocked",
    ref: "device:mac-mini",
    session: null,
    subject: "mac-mini",
    since: 1,
    age_text: "now",
    headline: "Can mac-mini take sessions when this computer runs short?",
    short: "",
    look_at: null,
    folds: [],
    yes: { label: "Yes, it can", effect: "Sessions may move to mac-mini", op: "yes", outward: false },
    no: { label: "Not now", effect: "Nothing moves", op: "no", note_required: false },
    extras: [],
  } as never);

  it("the toast's name is the subject, never “the team run”", () => {
    expect(cardSubject(takes, (t) => t)).toBe("mac-mini");
    for (const [subject, want] of [
      ["search-index and api-docs", "search-index and api-docs"],
      ["“Check the deploy”", "“Check the deploy”"],
    ])
      expect(cardSubject({ ...takes, served: { ...takes.served!, subject } }, (t) => t)).toBe(want);
  });

  it("the struck row and Your answers carry the name; a server card's answer is written down once", () => {
    expect(VIEW).toContain("name: card.title ? undefined : cardSubject(card, windowName), words:");
    expect(squash(code("components/decisions/Queue.tsx"))).toContain('{r.done.title ? windowName(r.done.title) : r.done.name || "Done"}');
    expect(squash(code("components/decisions/GroupedList.tsx"))).toContain(': r.done.name || "Done";');
    expect(serverKept("card:device_takes-1")).toBe(true);
    expect(serverKept("ask:api#3")).toBe(false);
    posted.length = 0;
    // The record is told to the server only in a browser.
    (globalThis as { window?: unknown }).window = {};
    logAnswer({ title: "", subject: "mac-mini", want: "Can mac-mini take sessions?", answer: "Yes, it can", key: "card:device_takes-1", from: "deck" });
    // The server wrote it down when it carried the answer out.
    expect(posted.filter((p) => p.path === "/api/decisions/answers")).toEqual([]);
    // A served card's op the server carried out (`kept`): once, not twice
    // (judge 11, finding 8: one Skip listed twice).
    logAnswer({ title: "search-index", want: "Paused before Push", answer: "Skip this stop", key: "halted:search-index@1", from: "deck", kept: true });
    expect(posted.filter((p) => p.path === "/api/decisions/answers")).toEqual([]);
    logAnswer({ title: "", subject: "mac-mini", want: "Can mac-mini take sessions?", answer: "Yes, it can", key: "wait:x@1", from: "deck" });
    expect(posted.find((p) => p.path === "/api/decisions/answers")?.json).toMatchObject({ subject: "mac-mini", said: "Yes, it can" });
    delete (globalThis as { window?: unknown }).window;
  });
});

describe("N6: the pop-up's No asks why first", () => {
  it("a No ending in … opens the box; a folder-trust or plan No presses alone", () => {
    expect(noAsksWhy({ no: "No thanks…" })).toBe(true);
    expect(noAsksWhy({ no: "Nah…" })).toBe(true);
    expect(noAsksWhy({ no: "Keep planning" })).toBe(false);
    expect(noAsksWhy({ no: "Don't trust it" })).toBe(false);
    expect(noAsksWhy(null)).toBe(false);
  });

  it("the box: Why not?, Cancel and Send; N opens it too; Send answers No, then the words", () => {
    expect(ASK).toContain('onClick={() => (noFirst ? setWhyNot("") : strip.pick(pair.no.key))}');
    expect(ASK).toContain('if (key === noFirstRef.current) return setWhyNot("");');
    expect(ASK).toContain('ask={"Why not? " + name + " reads this and carries on without it."}');
    expect(ASK).toContain('runDecision({ title } as DecisionCard, { op: "answer_then_send", key: pair.no.key }, { text, dialog: d, onFail: (w) => (why = w) })');
    // NoteForm brings Cancel, and Esc in its box cancels the box only.
    expect(squash(code("components/decisions/NoteForm.tsx"))).toContain("Cancel");
  });
});

describe("N7: Your answers lists every answer, and only answers", () => {
  it("what a choice answered in the pop-up said", () => {
    const f = {
      dialog: { id: "d1", parsed: true, kind: "select", question: "Which database?", options: [{ key: "1", label: "Postgres", kind: "option" }, { key: "2", label: "SQLite (esc)", kind: "option" }] },
      checked: { "1": true, "2": true },
    } as never;
    expect(selectSaid(f, { type: "pick", key: "1" })).toBe("Postgres");
    expect(selectSaid(f, { type: "pick", key: "2" })).toBe("SQLite");
    expect(selectSaid(f, { type: "text", key: "4", text: " MySQL " })).toBe("MySQL");
    expect(selectSaid(f, { type: "next" })).toBe("Postgres, SQLite");
    expect(selectSaid(f, { type: "cancel" })).toBe("");
  });

  it("the pop-up writes down a choice and a question's answer", () => {
    expect(ASK).toContain('logAnswer({ title, want: questionText(before.dialog, "thread") || "A question", answer: said,');
    expect(ASK).toContain('logAnswer({ title, want: item.text || "A question", answer: text, key: item.key, from: "popup" });');
  });

  it("no to-do box under Your answers; your list's history is a tab of Your list", () => {
    expect(VIEW).toContain('{tab !== "history" && tab !== NOT_DONE_TAB && <ListView view={tab === LIST_HISTORY_TAB ? "history" : tab}');
    expect(VIEW).toContain('key: LIST_HISTORY_TAB, label: "Done or removed"');
  });
});

describe("D9: a failed stop's Open and Edit the stop…", () => {
  const NOW = 1_797_000_000;
  const inst = (extra: Partial<Instance> = {}) =>
    ({ title: "flaky-ci", program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: { files: 2, additions: 2, deletions: 0 }, workspace_missing: false, last_turn: null, ...extra }) as Instance;
  const flight = { id: "f1", plan_name: "Fix the flaky test", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"];
  const halted = () => decisionCards({ instances: [inst({ flight })] })[0];

  it("Open shows the stop's output, not the diff; Edit the stop… is on the card", () => {
    const c = halted();
    expect(c.kind).toBe("halted");
    expect(stopOutput(c)).toBe(true);
    // Another computer's route is opened there.
    expect(stopOutput({ ...c, device: "mac-mini" })).toBe(false);
    expect(cardFace(c).quiet).toContainEqual(EDIT_STOP);
    expect(EDIT_STOP.run).toEqual({ do: "stop", edit: true });
  });

  it("the request opens that stop's dialog on the Route tab, once and only while fresh", () => {
    const ask = { title: "flaky-ci", step: "s1", edit: true, at: 1000 };
    expect(stopAskFor(ask, "flaky-ci", 1000 + STOP_ASK_MS - 1)).toBe(ask);
    expect(stopAskFor(ask, "flaky-ci", 1000 + STOP_ASK_MS)).toBeNull();
    expect(stopAskFor(ask, "other", 1001)).toBeNull();
    expect(LINE).toContain("setDialog({ id: box.id, settings: ask.edit });");
    expect(LINE).toContain("openSettings={!!dialog?.settings}");
    // Its output shows while its settings can still change.
    expect(LINE).toContain('{(!editable || h.editNow === "retry") && stopLog(open, flight, rec, row)}');
  });

  it("after Save: “Saved. Run it again?” with that button leading, never “can't change now”", () => {
    expect(STOP).toContain('export const SAVED_RUN_AGAIN = "Saved. Run it again?";');
    expect(STOP).toContain('purpose={saved ? (runAgain ? SAVED_RUN_AGAIN : SAVED_ONLY) : editable ?');
    expect(STOP).toContain('const acts = remedies(runAgain ? { ...p, primary: "retry" } : p);');
    expect(STOP).toContain("open={dirty || !!refused || inForm || lost || p.openSettings || undefined}");
  });
});
