/** Judge 8, finding 1: a session whose agent isn't signed in was described
 * four ways at once ("Not signed in · Sign in" on the rail, red "Failed: Not
 * signed in" on the pane, "Idle" on its Canvas card) and was missing from
 * Needs you, which said "Nothing needs you".
 *
 * Now the server reads it once (the row's `agent_block`, backend
 * core/agent_block) and every surface reads that one state through
 * `deriveSessionState`: "Waits for sign-in". Needs you holds its card
 * ("Sign in to Codex", backend core/decisions_start), so the deck is never
 * empty while a session waits for sign-in. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.stubGlobal("window", Object.assign(new EventTarget(), { location: { search: "" } }));

const selected: Array<{ title: string | null; opts?: unknown }> = [];
vi.mock("../lib/sessionActions", async (orig) => {
  const real = await orig<typeof import("../lib/sessionActions")>();
  return { ...real, selectSession: vi.fn((title: string | null, opts?: unknown) => void selected.push({ title, opts })) };
});

const { agentBlocked, deriveSessionState, rowBlock, SIGN_IN_LABEL } = await import("../lib/sessionState");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { tileStatus } = await import("../lib/tileState");
const { reconcileDeck, servedCard } = await import("../components/decisions/kinds/served");
const { cardFace } = await import("../lib/cardFace");
const { parseList, countOf } = await import("../lib/oneList");
const { askSignIn, takeSignInAsk } = await import("../components/setup/AgentBlocked");
const { agentPickNote, NEEDS_SIGN_IN } = await import("../components/dialogs/newSession");
import type { ServerCard } from "../lib/oneList";

const block = { name: "codex", why: "signed_out" as const, exited: false };
const row = (over: Partial<Instance> = {}): Partial<Instance> => ({
  title: "write-tests-list",
  provider: "codex",
  program: "codex",
  status: "running" as Instance["status"],
  activity: "idle",
  agent_block: block,
  ...over,
});

describe("one name and one state everywhere: Waits for sign-in", () => {
  it("the one session state says it, never Idle or a Question over its sign-in screen", () => {
    expect(SIGN_IN_LABEL).toBe("Waits for sign-in");
    for (const activity of ["idle", "clarify", "offline"]) {
      const ss = deriveSessionState(row({ activity, agent_block: { ...block, exited: activity === "offline" } }), { activity });
      expect(ss.label, activity).toBe("Waits for sign-in");
      expect(ss.state).toBe("needs_you");
      expect(ss.block?.why).toBe("signed_out");
    }
  });

  it("the rail: the waits icon, line 2 says it, and the icon opens Needs you", () => {
    const inst = row();
    const s = rowStatus(inst, deriveSessionState(inst));
    expect(s.state).toBe("waiting");
    expect(s.word).toBe("Waits for sign-in");
    expect(s.line).toBe("Waits for sign-in");
    expect(s.needsYou).toBe(true);
  });

  it("the pane: waits for sign-in to Codex, never red Failed", () => {
    const inst = row();
    const t = tileStatus(inst, deriveSessionState(inst));
    expect(t.sentence).toBe("Waits for sign-in to Codex");
    expect(t.word).toBe("Waits for sign-in");
    expect(t.icon).toBe("st-asks");
    expect(t.sentence + t.word).not.toMatch(/Failed|Not signed in/);
    expect(t.needsYou).toBe(true);
  });

  it("the row's reading wins over the browser's own: null means nothing blocks", () => {
    const logins = [{ name: "codex", installed: true, logged_in: false }];
    expect(agentBlocked(row({ agent_block: null }), logins, "idle")).toBeNull();
    expect(agentBlocked(row(), [], "idle")).toEqual(block);
    // A row from an older server (no field): the Setup logins, as before.
    const old = row();
    delete (old as { agent_block?: unknown }).agent_block;
    expect(agentBlocked(old, logins, "idle")?.why).toBe("signed_out");
    // Another computer's row never.
    expect(rowBlock(row({ device: "rig" }))).toBeNull();
  });

  it("once it is signed in and runs, it reads as itself again", () => {
    const ss = deriveSessionState(row({ agent_block: null, activity: "working" }), { activity: "working" });
    expect(ss.state).toBe("working");
    expect(ss.block).toBeUndefined();
  });
});

const signIn: ServerCard = {
  id: "sign_in-abc",
  kind: "sign_in",
  glyph: "k-account",
  band: "trouble",
  session: { title: "write-tests-list", agent: "codex", device: "" },
  subject: "write-tests-list",
  since: 1798300000,
  age_text: "2 min ago",
  headline: "Sign in to Codex",
  look_at: { text: "write-tests-list waits for it" },
  folds: [],
  yes: { label: "Sign in", effect: "Opens write-tests-list: Codex asks you to sign in in its terminal", op: "yes", outward: false, careful: false },
  no: { label: "Close the session", effect: "Closes write-tests-list", op: "no", note_required: false },
  extras: [],
  short: "Waits for sign-in",
  ref: "session:write-tests-list",
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  ...({ sessions: ["write-tests-list", "api-tests"], exited: true, agent: "codex" } as any),
} as ServerCard;

describe("Needs you holds its card", () => {
  it("Nothing needs you never shows while a session waits for sign-in", () => {
    // The judge's case: the web draws no card of its own for it (or one of
    // another kind over its sign-in screen); the server's card is the one.
    const deck = reconcileDeck([], [signIn]);
    expect(deck.length).toBe(1);
    const list = parseList({ count: 1, counts: { blocked: 0, trouble: 1, to_check: 0, yours: 0 }, groups: [], cards: [signIn] })!;
    expect(countOf(list, new Set()).count).toBe(1);
    const face = cardFace(deck[0]);
    expect(face.headline).toBe("Sign in to Codex");
    expect(face.yes?.label).toBe("Sign in");
    expect(face.no?.label).toBe("Close the session");
  });

  it("its Sign in is the sidebar's: the session, and the sign-in window when its agent quit", () => {
    const c = servedCard(signIn);
    expect(c.approve.op).toEqual({ op: "extra", act: "sign_in", title: "write-tests-list", agent: "codex", sessions: ["write-tests-list", "api-tests"], exited: true });
    // Close goes to the server like any other answer.
    expect(c.reject.op).toEqual({ op: "extra", act: "card", id: "sign_in-abc", answer: "no" });
  });

  it("Sign in opens the session (never back to its card), and asks its pane for the sign-in once", () => {
    selected.length = 0;
    askSignIn("write-tests-list", ["write-tests-list", "api-tests"], true);
    expect(selected).toEqual([{ title: "write-tests-list", opts: { open: true } }]);
    expect(takeSignInAsk("other")).toBeNull();
    expect(takeSignInAsk("write-tests-list")).toEqual(["write-tests-list", "api-tests"]);
    expect(takeSignInAsk("write-tests-list")).toBeNull();
    // A live agent's terminal already shows its sign-in: no window.
    askSignIn("write-tests-list", ["write-tests-list"], false);
    expect(takeSignInAsk("write-tests-list")).toBeNull();
  });
});

describe("New's agent picker says needs sign-in", () => {
  it("beside an agent the setup check knows isn't signed in; still pickable", () => {
    expect(NEEDS_SIGN_IN).toBe("needs sign-in");
    expect(agentPickNote("codex", { codex: true }, { codex: true })).toBe("needs sign-in");
    expect(agentPickNote("codex", { codex: false }, { codex: true })).toBe("not installed");
    expect(agentPickNote("claude", { claude: true }, { codex: true })).toBe("");
    expect(agentPickNote("codex", null, null)).toBe("");
  });
});
