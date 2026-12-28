/** The cards, finished: several stopped agents share one card, the queue's
 * groups and their words, what a Looks good really ships, the card of a
 * session that is gone, the Left over tab's failed cleanups, and the word
 * set's Settings control. Pure. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
  setItem: (k: string, v: string) => void store.set(k, String(v)),
  removeItem: (k: string) => void store.delete(k),
  clear: () => store.clear(),
});

const { agentsStoppedCard, BAND_WORDS, bandOf, cardName, cardSubject, decisionCards, namesLine, reviewEffect, shipsOf, stackTally, STOPPED_TOGETHER } = await import("../lib/decisions");
const { cardFace, cardWordSet, DECK_KEYS_HELP, setCardWordSet, subscribeCardWords, WORD_SET_LABELS, WORD_SETS } = await import("../lib/cardFace");
const { pairWords } = await import("../components/AnswerStrip");
const { leftoverCount, teardownHead, teardownLeft } = await import("../components/tidy/tidyModel");
const { teardownFailedText, teardownFailedTitle } = await import("../state/queries");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const down = (title: string, since = NOW - 60) => inst(title, { activity: "offline", activity_since: since });
const review = (session: string): ReviewCard =>
  ({ id: "c-" + session, session, title: "Fix the login form", branch: "feature/" + session, finished_at: NOW - 120, claims: [], steps: [], diff: { files: 1, added: 2, removed: 1 }, verdict: null }) as unknown as ReviewCard;
const same = (t: string) => t;

describe("several stopped agents share one card", () => {
  it("one stopped agent keeps its own card", () => {
    expect(STOPPED_TOGETHER).toBe(2);
    const cards = decisionCards({ instances: [down("api"), inst("ok")] });
    expect(cards).toHaveLength(1);
    expect(cards[0]).toMatchObject({ kind: "agent_stopped", title: "api", approve: { label: "Restart it", op: { op: "restart" } } });
    expect(cards[0].group).toBeUndefined();
  });

  it("two or more: one card, Restart all, with every title", () => {
    const five = ["a", "b", "c", "d", "e"].map((t) => down(t));
    const cards = decisionCards({ instances: [...five, inst("ok")] });
    expect(cards).toHaveLength(1);
    const c = cards[0];
    expect(c.kind).toBe("agent_stopped");
    expect(c.key).toBe("stopped-all:a|b|c|d|e");
    expect(c.title).toBe("");
    expect(c.group).toEqual({ titles: ["a", "b", "c", "d", "e"] });
    expect(c.want).toBe("5 agents stopped. Nothing runs in them until they are restarted");
    expect(c.reason).toBe("a, b, c and 2 more");
    expect(c.approve).toMatchObject({ label: "Restart all", op: { op: "restart_all", titles: ["a", "b", "c", "d", "e"] }, why: "Starts each agent again, two at a time, with its conversation" });
    expect(c.reject).toMatchObject({ label: "Dismiss", op: { op: "dismiss" }, why: "Takes it off this list. The agents stay stopped" });
    expect(c.steer.op).toBeNull();
    expect(c.hasDiff).toBe(false);
    // Counted once, among the stopped or failing.
    expect(stackTally(cards)).toEqual({ needs: 0, check: 0, trouble: 1 });
  });

  it("its face: Restart all / Leave it, the names once, nothing to open", () => {
    const f = cardFace(decisionCards({ instances: [down("a"), down("b")] })[0]);
    expect(f.headline).toBe("2 agents stopped. Nothing runs in them until they are restarted");
    expect(f.yes).toMatchObject({ label: "Restart all", key: "Y", run: { do: "approve" } });
    expect(f.no).toMatchObject({ label: "Leave it", effect: "Takes it off this list. The agents stay stopped", key: "N", run: { do: "reject" } });
    expect(f.no?.note).toBeUndefined();
    // The names are the card's reason line, not a second "Look at".
    expect(f.lookAt).toBeNull();
    expect(f.extras).toEqual([]);
    expect(f.tone).toBe("failed");
  });

  it("the key is the same whatever order they stopped in, and changes when one more stops", () => {
    const ab = decisionCards({ instances: [down("b"), down("a")] })[0];
    expect(ab.key).toBe("stopped-all:a|b");
    expect(ab.group?.titles).toEqual(["b", "a"]);
    expect(decisionCards({ instances: [down("b"), down("a"), down("c")] })[0].key).toBe("stopped-all:a|b|c");
  });

  it("the card is as old as the first of them; a session with its own card is not in it", () => {
    const c = decisionCards({ instances: [down("a", NOW - 30), down("b", NOW - 900)] })[0];
    expect(c.since).toBe(NOW - 900);
    const flight = { id: "f1", plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"];
    const cards = decisionCards({ instances: [inst("own", { activity: "offline", flight }), down("a"), down("b")] });
    expect(cards.map((x) => x.kind)).toEqual(["halted", "agent_stopped"]);
    const all = cards.find((x) => x.group);
    expect(all?.group?.titles).toEqual(["a", "b"]);
  });

  it("agentsStoppedCard on its own", () => {
    const own = decisionCards({ instances: [down("x")] });
    const c = agentsStoppedCard([own[0], { ...own[0], title: "y", since: 0 }]);
    expect(c.want).toMatch(/^2 agents stopped\./);
    expect(c.approve.op).toEqual({ op: "restart_all", titles: ["x", "y"] });
  });
});

describe("namesLine", () => {
  it("says the names, then how many more", () => {
    expect(namesLine([])).toBe("");
    expect(namesLine(["a"])).toBe("a");
    expect(namesLine(["a", "b"])).toBe("a and b");
    expect(namesLine(["a", "b", "c"])).toBe("a, b and c");
    expect(namesLine(["a", "b", "c", "d"])).toBe("a, b, c and 1 more");
    expect(namesLine(["a", "b", "c", "d"], 2)).toBe("a, b and 2 more");
  });
});

describe("the queue's groups", () => {
  it("three bands, in the stack's order, each with its words", () => {
    expect(bandOf({ kind: "permission" })).toBe("needs");
    expect(bandOf({ kind: "question" })).toBe("needs");
    expect(bandOf({ kind: "halted" })).toBe("needs");
    for (const k of ["agent_stopped", "usage_limit", "checks_failed", "verify"] as const) expect(bandOf({ kind: k })).toBe("trouble");
    expect(bandOf({ kind: "ready_to_check" })).toBe("check");
    expect(bandOf({ kind: "ready_for_pr" })).toBe("check");
    expect(BAND_WORDS).toEqual({ needs: "Needs you", trouble: "Stopped or failing", check: "To check" });
  });

  it("the bands count what stackTally counts", () => {
    const asks = inst("asks", { asking: { kind: "question", text: "Should I push?", ts: NOW, dialog_id: null, parsed: false, source: null } } as Partial<Instance>);
    const cards = decisionCards({ instances: [asks, down("a"), inst("web")], reviews: [review("web")] });
    const t = stackTally(cards);
    expect(cards.filter((c) => bandOf(c) === "needs")).toHaveLength(t.needs);
    expect(cards.filter((c) => bandOf(c) === "trouble")).toHaveLength(t.trouble);
    expect(cards.filter((c) => bandOf(c) === "check")).toHaveLength(t.check);
    expect(cards.map(bandOf)).toEqual(["needs", "trouble", "check"]);
  });

  it("cardName: the session, the shared card's count, else the run", () => {
    expect(cardName({ title: "api", kind: "permission" }, (t) => "[" + t + "]")).toBe("[api]");
    expect(cardName({ title: "", kind: "agent_stopped", group: { titles: ["a", "b", "c"] } }, same)).toBe("3 agents");
    expect(cardName({ title: "", kind: "unattended" }, same)).toBe("Automatic run");
    expect(cardName({ title: "", kind: "team" }, same)).toBe("Team run");
    // A toast names the shared card the same way.
    expect(cardSubject({ title: "", kind: "agent_stopped", group: { titles: ["a", "b"] } }, same)).toBe("2 agents");
  });

  it("the keys are in the help, as one line", () => {
    expect(DECK_KEYS_HELP).toBe(
      "Keys: Y yes · ⇧Y yes when it sends work out of this computer · N no, with your why · 1–9 pick an answer on a question · S tell it something, without deciding · J not now · K back · E details · O open the session · D open the diff · R run a failed stop again · Z take back Not now, Leave it, or a Looks good that shipped nothing. An answer an agent already has can't be taken back: tell it something (S). A Yes that sends work out of this computer (a push, a pull request) needs Shift+Y, so a stray Y never sends it. When the button says “no key”, click it."
    );
  });
});

describe("what a Looks good ships", () => {
  it("shipsOf reads the session's Fast-track rung, and only a rung", () => {
    expect(shipsOf(undefined)).toBe("");
    expect(shipsOf(inst("a"))).toBe("");
    for (const d of ["commit", "push", "pr", "merge"]) expect(shipsOf(inst("a", { autopilot: { depth: d } } as Partial<Instance>))).toBe(d);
    expect(shipsOf(inst("a", { autopilot: { depth: "agent" } } as Partial<Instance>))).toBe("");
  });

  it("reviewEffect is one plain sentence per rung", () => {
    expect(reviewEffect("")).toBe("Marks it reviewed — nothing ships");
    expect(reviewEffect("commit")).toBe("Commits the work");
    expect(reviewEffect("push")).toBe("Commits and pushes it to origin");
    expect(reviewEffect("pr")).toBe("Commits, pushes and opens a PR into its base branch");
    expect(reviewEffect("merge")).toBe("Commits, pushes, opens a PR into its base branch and merges it when checks pass");
    expect(reviewEffect("nonsense")).toBe(reviewEffect(""));
  });

  it("nothing ships: Looks great: mark it reviewed, and the line says nothing is committed (OD-52)", () => {
    const [c] = decisionCards({ instances: [inst("web")], reviews: [review("web")] });
    expect(c.ships).toBe("");
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Looks great: mark it reviewed", effect: "Marks it reviewed — nothing ships", key: "Y" });
    expect(f.no).toMatchObject({ label: "Not quite…", effect: "You say why and the agent fixes it" });
    expect(cardFace(c, "plain").yes?.label).toBe("Looks good: mark it reviewed");
    expect(cardFace(c, "casual").yes?.label).toBe("Nice: mark it reviewed");
  });

  it("it ships: the button says so in every set, and the line says how far", () => {
    const [c] = decisionCards({ instances: [inst("web", { autopilot: { depth: "pr" } } as Partial<Instance>)], reviews: [review("web")] });
    expect(c.ships).toBe("pr");
    expect(c.approve.why).toBe("Commits, pushes and opens a PR into its base branch");
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Looks great: commit, push, open PR", key: "", outward: true, effect: "Commits, pushes and opens a PR into its base branch" });
    expect(f.no?.label).toBe("Not quite…");
    expect(cardFace(c, "plain").yes?.label).toBe("Looks good: commit, push, open PR");
    expect(cardFace(c, "plain").no?.label).toBe("Send back…");
    expect(cardFace(c, "casual").yes?.label).toBe("Ship it: commit, push, open PR");
    // No sub-line talks about Fast-track or "a route set to carry on".
    for (const set of WORD_SETS) expect(cardFace(c, set).yes?.effect).not.toMatch(/Fast-track|route|if on/i);
  });
});

describe("a card whose session is gone", () => {
  const closed = [{ title: "web", folder: "/w/web", branch: "feature/web", exists: false, repo: "/src/acme-web", program: "codex" }];
  it("a prompt's card: start a new session, or leave it — nothing to open", () => {
    const w = { key: "a", title: "web", kind: "approve", step: "commit", actions: ["ship"] };
    const [c] = decisionCards({ instances: [], waiting: [w as never], closed });
    expect(c.presence).toBe("gone");
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Start a new one with this", effect: "Starts one in acme-web with what this one was doing", key: "Y", run: { do: "approve" } });
    expect(f.no).toMatchObject({ label: "Leave it", effect: "Takes it off this list. Nothing else changes", key: "N", run: { do: "reject" } });
    expect(f.no?.note).toBeUndefined();
    expect(f.extras.map((b) => b.label)).toEqual(["Start a new session with a note…"]);
    expect(f.extras[0].note).toEqual({ ask: "What should the new session do?", send: "Start it" });
    // Nothing that needs the session: no diff, no terminal.
    expect(f.extras.some((b) => b.run.do === "open" || b.run.do === "diff")).toBe(false);
    for (const b of [f.yes, f.no, ...f.extras]) expect((b?.label || "") + (b?.effect || "")).not.toMatch(/gone/i);
  });

  it("finished work: it can still be marked checked", () => {
    const [c] = decisionCards({ instances: [], reviews: [review("web")], closed });
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Looks good", run: { do: "approve" } });
    expect(f.yes?.effect).toBe("Marks it reviewed — nothing ships");
    expect(f.no).toMatchObject({ label: "Leave it", run: { do: "reject" } });
    expect(f.extras.map((b) => b.label)).toEqual(["Start a new session with a note…"]);
  });

  it("with no repo known it says a General session", () => {
    const w = { key: "a", title: "lost", kind: "approve", step: "commit", actions: ["ship"] };
    const [c] = decisionCards({ instances: [], waiting: [w as never] });
    expect(cardFace(c).yes?.effect).toBe("Starts one as a General session with what this one was doing");
  });
});

describe("Left over: cleanups that failed", () => {
  const t = { id: "t1", title: "api", folder: "/wt/api", wipe: true, step: "agent", error: "could not remove /wt/api: busy", at: 1 };
  it("are counted with the finished sessions", () => {
    expect(leftoverCount(null)).toBe(0);
    expect(leftoverCount(undefined)).toBe(0);
    expect(leftoverCount({ count: 3 })).toBe(3);
    expect(leftoverCount({ count: 3, teardowns: [t, { ...t, id: "t2" }] })).toBe(5);
    expect(leftoverCount({ count: 0, teardowns: [t] })).toBe(1);
  });

  it("the head says what the person did and that it is not finished", () => {
    expect(teardownHead(t)).toBe("“api” was deleted, but not everything was removed");
    expect(teardownHead({ ...t, wipe: false })).toBe("“api” was closed, but not everything was stopped");
    expect(teardownHead(t, "Billing API")).toBe("“Billing API” was deleted, but not everything was removed");
  });

  it("the line says what is still there, then why", () => {
    expect(teardownLeft(t)).toBe("Its folder is still on disk: /wt/api. Reason: could not remove /wt/api: busy");
    expect(teardownLeft({ step: "agent", error: "tmux refused", folder: "/wt/api" })).toBe("Its agent could not be stopped. Reason: tmux refused");
    expect(teardownLeft({ step: "shell", error: "", folder: "" })).toBe("Its terminal could not be stopped.");
    expect(teardownLeft({ step: "state", error: "disk full", folder: "" })).toBe("Some of its saved state could not be cleared. Reason: disk full");
  });

  it("the event's card says the same words", () => {
    expect(teardownFailedTitle("api", true)).toBe(teardownHead(t));
    expect(teardownFailedTitle("api", false)).toBe(teardownHead({ ...t, wipe: false }));
    expect(teardownFailedText(t.step, t.error, t.folder)).toBe(teardownLeft(t));
  });
});

describe("the word set and its Settings control", () => {
  it("has a label per set, with its review buttons as the example", () => {
    expect([...WORD_SETS]).toEqual(["plain", "friendly", "casual"]);
    expect(WORD_SET_LABELS).toEqual({
      plain: "Plain (Looks good / Send back…)",
      friendly: "Friendly (Looks great / Not quite…)",
      casual: "Casual (Ship it / Nah, fix it…)",
    });
  });

  it("setCardWordSet keeps the choice and tells whoever listens, until they stop", () => {
    store.clear();
    expect(cardWordSet()).toBe("friendly");
    let told = 0;
    const off = subscribeCardWords(() => told++);
    setCardWordSet("casual");
    expect(told).toBe(1);
    expect(cardWordSet()).toBe("casual");
    expect(store.get("mf-card-words")).toBe("casual");
    setCardWordSet("plain");
    expect(told).toBe(2);
    off();
    setCardWordSet("friendly");
    expect(told).toBe(2);
    expect(cardWordSet()).toBe("friendly");
    // An unknown value reads as the default.
    store.set("mf-card-words", "shouty");
    expect(cardWordSet()).toBe("friendly");
  });

  it("the compact card and the pop-up say the set's words; the line under each stays plain", () => {
    expect(pairWords({ command: "uv add redis" }, "plain")).toEqual({ yes: "Allow once", yesDoes: "Runs this one command", no: "Don't allow…", noDoes: "Answers No and tells it why" });
    expect(pairWords({ command: "uv add redis" }, "friendly")).toMatchObject({ yes: "Sure, just this once", no: "No thanks…" });
    expect(pairWords({ command: "uv add redis" }, "casual")).toMatchObject({ yes: "Sure, once", no: "Nah…" });
    for (const set of WORD_SETS) {
      const w = pairWords({ command: null } as never, set);
      expect(w.yesDoes).toBe("Answers Yes, this once");
      expect(w.noDoes).toBe("Answers No and tells it why");
    }
  });
});
