/** T-030: one string table for the card buttons (lib/buttonWords), every
 * kind with exactly one Yes and one No plus extras that are not decisions
 * (lib/decisions), and a failed stop whose Yes has the agent fix it and the
 * stop run again by itself (lib/decisionsRun → op/fix). SPEC §6.2. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const calls: Array<{ path: string; json: unknown }> = [];
let refuse: Error | null = null;
vi.mock("../api/client", () => {
  const api = vi.fn(async (path: string, opts?: { json?: unknown }) => {
    calls.push({ path, json: opts?.json });
    if (refuse) throw refuse;
    return {};
  });
  return {
    api,
    instApi: (title: string, suffix: string, opts?: { json?: unknown }) => api("/api/instances/" + encodeURIComponent(title) + suffix, opts),
    ApiError: class extends Error {},
  };
});
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

const W = await import("../lib/buttonWords");
const { decisionCards } = await import("../lib/decisions");
const { cardFace, CARD_WORDS } = await import("../lib/cardFace");
const { runDecision, stopOpLine } = await import("../lib/decisionsRun");
const { errorPop } = (await import("../lib/errorPop")) as unknown as { errorPop: ReturnType<typeof vi.fn> };

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const flight = (state: string, stepState: string, extra: Record<string, unknown> = {}) =>
  ({ id: "f1", plan_name: "Ship it", cursor: 0, total: 2, state, step: { id: "s1", kind: "command", title: "Run the tests", state: stepState, actor: "agent" }, ...extra }) as unknown as Instance["flight"];
const review = (session: string): ReviewCard =>
  ({ id: "c-" + session, session, title: "Draft 1.4 release notes", branch: "feature/" + session, finished_at: NOW - 120, claims: [], steps: [], diff: { files: 1, added: 2, removed: 1 }, verdict: null }) as unknown as ReviewCard;

/** One card of each kind in the set table — needs-you-7's seven. */
function sevenCards() {
  const asks = inst("billing-export", { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
  const dialog = {
    id: "d1",
    parsed: true,
    kind: "dialog" as const,
    question: "Bash command — Add redis. Do you want to proceed?",
    command: "uv add redis",
    options: [
      { key: "1", label: "Yes", kind: "yes" as const },
      { key: "2", label: "Yes, and don't ask again for uv add commands", kind: "always" as const },
      { key: "3", label: "No, and tell Claude what to do differently (esc)", kind: "no" as const },
    ],
  };
  const sched: OutboxWaiting = {
    key: "unattended::missed:plan:p1",
    title: "",
    kind: "unattended",
    reason: "Didn't start at Mon 09:00",
    since: NOW,
    text: "Scheduled run of “Nightly” didn't start",
    actions: ["run_now", "dismiss"],
    unattended: { key: "missed:plan:p1", name: "Nightly", by: "schedule", device: "", reason: { code: "device_offline", text: "Didn't start", fix: "", step: "" }, action: { kind: "run_plan", plan_id: "p1" } },
  } as unknown as OutboxWaiting;
  const cards = decisionCards({
    instances: [
      inst("release-notes"),
      asks,
      inst("flaky-ci", { flight: flight("halted", "failed") }),
      inst("search-index", { flight: flight("paused", "pending", { reason: "halt point" }) }),
      inst("docs-refresh", { flight: flight("waiting_you", "waiting_you") }),
      inst("rate-limit-plan", { redzone: { plan_pending: 6 } as Instance["redzone"] }),
    ],
    dialogs: { "billing-export": dialog },
    reviews: [review("release-notes")],
    waiting: [sched],
  });
  const by = (kind: string) => {
    const c = cards.find((x) => x.kind === kind);
    if (!c) throw new Error("no " + kind + " card among " + cards.map((x) => x.kind).join(", "));
    return c;
  };
  return {
    review: by("ready_to_check"),
    permission: by("permission"),
    failed_stop: by("halted"),
    paused: by("route_paused"),
    stop: by("route_step"),
    plan: by("plan"),
    scheduled_failure: by("unattended"),
  };
}

beforeEach(() => {
  storage.clear();
  calls.length = 0;
  refuse = null;
  errorPop.mockClear();
});

describe("the one string table", () => {
  it("is SPEC §6.2's table, Plain · Friendly · Casual", () => {
    const row = (k: keyof typeof W.BUTTON_WORDS) => W.WORD_SETS.map((s) => W.BUTTON_WORDS[k][s].join(" / "));
    expect(row("review")).toEqual(["Looks good / Send back…", "Looks great / Not quite…", "Ship it / Nah, fix it…"]);
    expect(row("permission")).toEqual(["Allow once / Don't allow…", "Sure, just this once / No thanks…", "Sure, once / Nah…"]);
    expect(row("failed_stop")).toEqual(["Let the agent fix it / Stop the route…", "Please fix it / Stop here…", "Intern, please fix / Stop, I'll look…"]);
    expect(row("paused")).toEqual(["Carry on / Hold it…", "Carry on / Wait a bit…", "Carry on / Hold up…"]);
    expect(row("stop")).toEqual(["Done / Not right…", "All good / Not quite…", "Nice / Nah, redo it…"]);
    expect(row("plan")).toEqual(["Go / Change the plan…", "Sounds good / Let's change it…", "Go for it / Nah, re-plan…"]);
    expect(row("scheduled_failure")).toEqual(["Run it again / Leave it", "Try again / Leave it", "Run it again / Leave it"]);
  });

  it("Friendly is the default, and the face reads this table (not a copy)", () => {
    expect(W.DEFAULT_WORD_SET).toBe("friendly");
    expect(W.cardWordSet()).toBe("friendly");
    expect(CARD_WORDS).toBe(W.BUTTON_WORDS);
    expect(W.buttonWords("plan")).toEqual(["Sounds good", "Let's change it…"]);
    expect(W.buttonWords("plan", "nonsense" as never)).toEqual(["Sounds good", "Let's change it…"]);
  });

  it("every No that opens the note form ends in … in every set; Leave it does not", () => {
    for (const [kind, sets] of Object.entries(W.BUTTON_WORDS))
      for (const s of W.WORD_SETS) {
        if (kind === "scheduled_failure") expect(sets[s][1]).toBe("Leave it");
        else expect(sets[s][1], kind + "/" + s).toMatch(/…$/);
      }
  });

  it("the review Yes: the word, a colon, how far; no shipping word when nothing ships (OD-52)", () => {
    expect(W.reviewYes("friendly", "pr")).toBe("Looks great: commit, push, open PR");
    expect(W.reviewYes("casual", "push")).toBe("Ship it: commit, push");
    expect(W.reviewYes("friendly", "")).toBe("Looks great: mark it reviewed");
    expect(W.reviewYes("casual", "")).toBe("Nice: mark it reviewed");
    expect(W.reviewYes("plain", "elsewhere")).toBe("Looks good: mark it reviewed");
    expect(W.reviewYes("friendly", "merge", true)).toBe("Do it anyway: commit, push, open PR, merge when green");
    // A failed check with nothing shipping has nothing to do "anyway".
    expect(W.reviewYes("friendly", "", true)).toBe("Looks great: mark it reviewed");
  });
});

describe("needs-you-7: every card has exactly two buttons in the chosen set", () => {
  const friendly: Record<string, [string, string]> = {
    review: ["Looks great: mark it reviewed", "Not quite…"],
    permission: ["Sure, just this once", "No thanks…"],
    failed_stop: ["Please fix it", "Stop here…"],
    paused: ["Carry on", "Wait a bit…"],
    stop: ["All good", "Not quite…"],
    // The plan's Go is on its Map: the Yes opens it there, so it ends in "…".
    plan: ["Sounds good…", "Let's change it…"],
    scheduled_failure: ["Try again", "Leave it"],
  };

  it("Friendly: the words of SPEC §6.2's Friendly column", () => {
    const cards = sevenCards();
    for (const [kind, card] of Object.entries(cards)) {
      const f = cardFace(card, "friendly");
      expect([f.yes?.label, f.no?.label], kind).toEqual(friendly[kind]);
      expect(f.rows, kind).toEqual([]);
    }
  });

  it("switching the set changes every card's button words and none of its effect lines", () => {
    const cards = sevenCards();
    for (const [kind, card] of Object.entries(cards)) {
      const faces = W.WORD_SETS.map((s) => cardFace(card, s));
      const effects = faces.map((f) => [f.yes?.effect, f.no?.effect, ...f.quiet.map((b) => b.effect), ...f.extras.map((b) => b.effect)]);
      expect(effects[0], kind).toEqual(effects[1]);
      expect(effects[1], kind).toEqual(effects[2]);
      for (const f of faces) expect(f.yes && f.no, kind).toBeTruthy();
      const [p, fr, c] = faces.map((f) => f.yes!.label + " / " + f.no!.label);
      // Each set's words are its own (the paused Yes is Carry on in all
      // three, its No differs; the scheduled No is Leave it in all three).
      expect(new Set([p, fr, c]).size, kind).toBeGreaterThan(1);
    }
  });
});

describe("Steer and Later are not decisions", () => {
  it("no card's two buttons say Steer, Later, Approve or Reject, in any set", () => {
    for (const card of Object.values(sevenCards()))
      for (const s of W.WORD_SETS) {
        const f = cardFace(card, s);
        for (const b of [f.yes, f.no, ...f.quiet, ...f.extras]) if (b) expect(b.label).not.toMatch(/^(Steer|Later|Approve|Reject)\b/);
        expect(card.steer.label).not.toBe("Steer");
      }
  });

  it("no card's reason for a missing button points at Later or Steer", () => {
    const cards = decisionCards({
      instances: [inst("pr", { stage: "pushed" }), inst("web"), inst("docs", { asking: { kind: "question", text: "Which database?", ts: NOW, dialog_id: null, parsed: false, source: null } })],
      waiting: [{ key: "approve:web", title: "web", kind: "approve", step: "push", actions: ["ship"] } as OutboxWaiting],
    });
    expect(cards.length).toBeGreaterThan(2);
    for (const c of cards) for (const a of [c.approve, c.reject, c.steer]) expect(a.why || "", c.kind).not.toMatch(/Later|Steer/);
  });
});

describe("a failed stop (OD-6, OD-51)", () => {
  const halted = () => sevenCards().failed_stop;

  it("Yes is op/fix, No ends the route; Run it again and Skip this stop are extras the full card shows", () => {
    const c = halted();
    expect(c.approve.op).toEqual({ op: "flight", verb: "fix" });
    expect(c.reject.op).toEqual({ op: "flight", verb: "cancel" });
    expect(c.extras?.map((x) => [x.label, x.key || "", !!x.show_on_full])).toEqual([
      ["Run it again", "R", true],
      ["Skip this stop", "", true],
    ]);
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Please fix it", effect: "The agent fixes it, then “Run the tests” runs again", run: { do: "approve" } });
    expect(f.quiet.map((b) => b.label)).toEqual(["Run it again", "Skip this stop", "Edit the stop…"]);
    expect(cardFace(c, "plain").yes?.label).toBe("Let the agent fix it");
    expect(cardFace(c, "casual").no?.label).toBe("Stop, I'll look…");
  });

  it("Please fix it: the agent fixes it and the stop runs again by itself — one press, no second visit", async () => {
    const c = halted();
    let said = "";
    expect(await runDecision(c, c.approve.op!, { onDone: (d) => (said = d.line || "") })).toBe(true);
    expect(calls).toEqual([{ path: "/api/flights/f1/steps/s1/op/fix", json: {} }]);
    expect(said).toBe("The agent is fixing it. “Run the tests” runs again by itself after");
  });

  it("Run it again re-runs it as is; Skip this stop moves on", async () => {
    const c = halted();
    const lines: string[] = [];
    for (const x of c.extras || []) expect(await runDecision(c, x.op!, { onDone: (d) => lines.push(d.line || "") })).toBe(true);
    expect(calls.map((x) => x.path)).toEqual(["/api/flights/f1/steps/s1/retry", "/api/flights/f1/steps/s1/skip"]);
    expect(lines).toEqual(["Running “Run the tests” again, as it is", "Skipped “Run the tests”. The route goes on"]);
  });

  it("a refusal comes back onto the card with the server's reason, not a pop-up", async () => {
    const c = halted();
    refuse = new Error("this route has no session whose agent could fix it");
    let why = "";
    expect(await runDecision(c, c.approve.op!, { onFail: (w) => (why = w) })).toBe(false);
    expect(why).toContain("no session whose agent could fix it");
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("the lines read right without a stop name", () => {
    expect(stopOpLine("fix")).toBe("The agent is fixing it. The stop runs again by itself after");
    expect(stopOpLine("retry")).toBe("Running the stop again, as it is");
    expect(stopOpLine("skip")).toBe("Skipped the stop. The route goes on");
  });
});
