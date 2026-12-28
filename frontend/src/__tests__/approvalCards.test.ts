/** Code MindFlock holds back and asks about (backend core/setup_trust →
 * core/decision_kinds `trust_card`), on the web: the server's one card, its
 * exact text under "What would run", every answer naming the hash of that
 * text, no key until it was read, never Enter or Y from the corner card, a
 * changed text redrawn as "read it again", and "Waits for your approval" as
 * the one word on the row, the tile and the session's state. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const calls: Array<{ path: string; json?: unknown }> = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    api: vi.fn(async (path: string, opts?: { json?: unknown }) => (calls.push({ path, json: opts?.json }), { ok: true, effect: "Nothing of it runs. A new session of acme/api asks again" })),
  };
});

const { servedCard, reconcileDeck } = await import("../components/decisions/kinds/served");
const { runExtraOp } = await import("../components/decisions/kinds/extraRun");
const { cardFace } = await import("../lib/cardFace");
const { cardKeyAct } = await import("../components/decisions/DecisionCard");
const { cornerKey } = await import("../components/decisions/CornerCard");
const { forgetRead, markRead, READ_FIRST_LINE } = await import("../lib/approvalRead");
const { sameAsk, CHANGED_EXACT } = await import("../lib/deckHold");
const { deriveSessionState, APPROVAL_LABEL } = await import("../lib/sessionState");
const { tileStatus } = await import("../lib/tileState");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { decisionCards } = await import("../lib/decisions");

const H = "a".repeat(64);

function served(o: Partial<ServerCard> = {}): ServerCard {
  return {
    id: "c1",
    kind: "setup",
    glyph: "k-permission",
    band: "blocked",
    session: { title: "api" },
    subject: "api",
    since: 1,
    headline: "acme/api wants to run its setup commands",
    short: "wants to run its setup commands",
    ref: "session:api",
    yes: { label: "Approve and run", effect: "Runs it now", op: "yes", outward: false, careful: true },
    no: { label: "Don't run", effect: "Nothing of it runs. A new session of acme/api asks again", op: "no", note_required: false },
    look_at: { text: "From the project's .mindflock.toml. Nothing of it has run." },
    extras: [{ label: "Open session", op: "open" }],
    trust: { id: "r1", hash: H, kind: "setup", changed_line: "This changed while you looked: read it again" },
    folds: [{ id: "text", title: "What would run", body: "npm ci\\x1b[2K", exact: true }],
    ...o,
  };
}

beforeEach(() => {
  calls.length = 0;
  forgetRead();
});

describe("the server's one card", () => {
  it("is drawn from its served copy, with its text fold and its trust", () => {
    const c = servedCard(served());
    expect(c.served?.trust?.hash).toBe(H);
    expect(c.served?.folds?.[0]).toMatchObject({ title: "What would run", exact: true });
    const deck = reconcileDeck([], [served()]);
    expect(deck.map((d) => d.key)).toEqual(["card:c1"]);
  });

  it("every answer names the hash of the text it showed; open does not", async () => {
    const c = servedCard(served());
    await runExtraOp(c, c.approve.op as never, "");
    await runExtraOp(c, c.reject.op as never, "");
    expect(calls).toEqual([
      { path: "/api/decisions/c1/yes", json: { hash: H } },
      { path: "/api/decisions/c1/no", json: { hash: H } },
    ]);
    expect((c.extras || []).find((x) => x.label === "Open session")?.op).toEqual({ op: "extra", act: "card", id: "c1", answer: "open" });
  });

  it("says what happens now after the answer (the server's effect)", async () => {
    const c = servedCard(served());
    const lines: string[] = [];
    await runExtraOp(c, c.reject.op as never, "", (d) => d.line && lines.push(d.line));
    expect(lines).toEqual(["Nothing of it runs. A new session of acme/api asks again"]);
  });

  it("a request with no text to approve has no Approve and says why", () => {
    const why = "MindFlock couldn't read the code in this folder, so there is no exact text to approve. Skip this stop, or stop the route.";
    const c = servedCard(served({ yes: null, look_at: { text: why }, trust: { id: "", hash: "", kind: "command", no_approve: why } }));
    const f = cardFace(c);
    expect(f.yes).toBeNull();
    expect(f.lookAt?.text).toBe(why);
  });

  it("the web builds no card of its own for a row that waits on approval", () => {
    const approval = { id: "r1", repo: "acme/api", kind: "setup" as const, hash: H, text: "npm ci", sessions: ["api"], summary: "" };
    const row = { title: "api", program: "claude", status: "running", started: true, activity: "idle", activity_since: 1, setup: { state: "approval", approval } } as unknown as Instance;
    expect(decisionCards({ instances: [row] }).filter((c) => c.kind === "setup")).toEqual([]);
  });
});

describe("no key answers it until it was read", () => {
  it("its Yes is careful: no key, a click", () => {
    const f = cardFace(servedCard(served()));
    expect(f.yes?.careful).toBe(true);
    expect(f.yes?.key).toBe("");
    expect(f.no?.readFirst).toBe(true);
  });

  it("N, Y and Enter-as-Y say read it first, until the text was opened or the card clicked", () => {
    const c = servedCard(served());
    const f = cardFace(c);
    expect(cardKeyAct({ key: "n" }, c, f)).toEqual({ act: "say", line: READ_FIRST_LINE });
    expect(cardKeyAct({ key: "y" }, c, f)).toEqual({ act: "say", line: READ_FIRST_LINE });
    markRead(c.key);
    expect(cardKeyAct({ key: "n" }, c, f)).toMatchObject({ act: "press", button: { label: "Don't run" } });
    // Read, its Yes still takes no key.
    expect(cardKeyAct({ key: "y" }, c, f)?.act).toBe("say");
  });

  it("the corner card's Y opens the card to read; Enter is no key there", () => {
    const card = served();
    expect(cornerKey({ key: "y" }, card, true, true)).toEqual({ act: "read" });
    expect(cornerKey({ key: "Enter" }, card, true, true)).toBeNull();
    // Not gone to on purpose: no key at all.
    expect(cornerKey({ key: "n" }, card, false, true)).toBeNull();
  });
});

describe("a text that changed while it was shown", () => {
  it("is another question, whatever its words, and says read it again", () => {
    const was = { key: "card:c1", title: "api", kind: "ask", want: "acme/api wants to run its setup commands", exact: true };
    const now = { ...was, key: "card:c2" };
    expect(sameAsk(was, now, { was: "c1", now: "c2" })).toBe(false);
    expect(CHANGED_EXACT).toBe("This changed while you looked: read it again");
  });
});

describe("Waits for your approval, one word everywhere", () => {
  const row = (o: Partial<Instance> = {}) =>
    ({ title: "api", program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: 1, branch: "x", approval: { id: "r1", kind: "install" }, ...o }) as Instance;

  it("the session's state", () => {
    const ss = deriveSessionState(row());
    expect(ss.state).toBe("needs_you");
    expect(ss.label).toBe(APPROVAL_LABEL);
    expect(APPROVAL_LABEL).toBe("Waits for your approval");
  });

  it("the row and the tile", () => {
    const inst = row();
    const ss = deriveSessionState(inst);
    expect(rowStatus(inst, ss).word).toBe("Waits for your approval");
    const t = tileStatus(inst, ss);
    expect(t.word).toBe("Waits for your approval");
    expect(t.sentence).toBe("Waits for your approval to install its dependencies");
    expect(t.needsYou).toBe(true);
  });

  it("an older server's setup status that reads approval says it too", () => {
    const inst = row({ approval: null, setup: { state: "approval", approval: { id: "r1", kind: "setup" } } as never });
    expect(deriveSessionState(inst).label).toBe("Waits for your approval");
  });
});
