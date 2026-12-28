/** The tile's decision card (components/grid/PaneDecision.tsx, T-038):
 *
 * - the status line's `decision` slot shows the stack's own card for the
 *   session: compact on a tile among others, the full card (a failed stop's
 *   four actions) on a tile alone, above the route line;
 * - one filled Yes: the focused tile's; the others draw an outline;
 * - its buttons go the stack's way (lib/decisionsRun), a No that sends work
 *   back only with its note, and the answer is written down (lib/answerLog)
 *   so the stack and the tile agree at once;
 * - the old tile strips retire: the route strip's Done / Skip, the verify
 *   row, the rail's answer strip. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
const run = vi.fn(async (..._a: unknown[]) => true);
vi.mock("../lib/decisionsRun", async (orig) => ({ ...((await orig()) as object), runDecision: (...a: unknown[]) => run(...a) }));

const { decisionCards } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { answerLog } = await import("../lib/answerLog");
const { tileCard, recentlyAnswered, pressOnTile, PaneDecisionCard, ANSWERED_HIDE_MS } = await import("../components/grid/PaneDecision");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const asks = inst("billing-export", { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } as unknown as Instance["asking"] });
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
const halted = inst("flaky-ci", {
  flight: { id: "f1", plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"],
});
const cards = () => decisionCards({ instances: [asks, halted, inst("quiet")], dialogs: { "billing-export": dialog } });
const permission = () => tileCard(cards(), "billing-export", new Set())!;
const failedStop = () => tileCard(cards(), "flaky-ci", new Set())!;
const draw = (card: ReturnType<typeof permission>, focused: boolean, alone = false) =>
  renderToStaticMarkup(createElement(PaneDecisionCard, { card, focused, alone, returned: "", onPress: () => {} }));
const ctx = () => ({ dialog, loadedAt: Date.now(), hide: vi.fn(), returned: vi.fn() });
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  run.mockClear();
  run.mockImplementation(async () => true);
  toast.mockClear();
  storage.clear();
});

describe("which card a tile shows", () => {
  it("its own session's card, none for a session with nothing, none once answered or on its way", () => {
    const all = cards();
    expect(tileCard(all, "billing-export", new Set())?.kind).toBe("permission");
    expect(tileCard(all, "flaky-ci", new Set())?.kind).toBe("halted");
    expect(tileCard(all, "quiet", new Set())).toBeNull();
    const key = tileCard(all, "billing-export", new Set())!.key;
    expect(tileCard(all, "billing-export", new Set([key]))).toBeNull();
    expect(tileCard(all, "billing-export", new Set(), key)).toBeNull();
  });

  it("while its prompt is still being read, the tile keeps its sentence (no card with greyed buttons)", () => {
    const unread = decisionCards({ instances: [asks], dialogs: {} });
    expect(unread.find((c) => c.title === "billing-export")?.loading).toBe(true);
    expect(tileCard(unread, "billing-export", new Set())).toBeNull();
  });

  it("an answer given anywhere hides its card for a while; one taken back does not", () => {
    const now = 1_000_000;
    const a = { at: now - 1000, title: "t", want: "", answer: "Yes", key: "k1", from: "deck" as const };
    expect([...recentlyAnswered([a], now)]).toEqual(["k1"]);
    expect(recentlyAnswered([{ ...a, undone: true }], now).size).toBe(0);
    expect(recentlyAnswered([{ ...a, at: now - ANSWERED_HIDE_MS - 1 }], now).size).toBe(0);
  });
});

describe("the compact card on a tile", () => {
  it("billing-export: the command to look at, No thanks… / Sure, just this once (Friendly), Allow always in ⋯ only", () => {
    const card = permission();
    const h = draw(card, true);
    expect(h).toMatch(/^<div class="pane-decision" data-size="compact" data-focused="true"><div class="dcc-box" data-size="compact">/);
    expect(h).toContain("It wants to run: uv add redis");
    expect(h).toContain(">No thanks…");
    expect(h).toContain(">Sure, just this once</button>");
    // Not a third button (OD-11): the two answers are the only buttons in
    // the row; Allow always is one of ⋯'s items.
    const acts = h.slice(h.indexOf('<span class="dcc-acts">'));
    expect(acts.match(/<button /g)?.length).toBe(2);
    expect(acts).not.toContain("Allow always");
    const face = cardFace(card);
    expect(face.extras.map((b) => b.label)).toContain("Allow always");
    expect(face.yes?.label).toBe("Sure, just this once");
  });

  it("one filled Yes: the focused tile's; every other tile's Yes is an outline, and its effect line is hidden", () => {
    expect(draw(permission(), true)).toMatch(/class="btn btn-primary btn-sm dcc-yes"/);
    const other = draw(permission(), false);
    expect(other).not.toContain("btn-primary");
    expect(other).toContain("dc-yes-outline");
    expect(other).toContain('data-focused="false"');
    // Unlayered, like DecisionCard.css, so it beats that sheet's container
    // query (a rule in the components layer would not).
    expect(code("components/grid/PaneDecision.tsx")).toContain('import "./PaneDecision.css";');
    expect(code("styles/index.css")).not.toContain("PaneDecision.css");
    expect(code("components/grid/PaneDecision.css")).toMatch(/\.pane-decision\[data-focused="false"\] \.dcc-eff \{\s*display: none;/);
  });

  it("a failed stop keeps two buttons; Run it again and Skip this stop wait in ⋯", () => {
    const h = draw(failedStop(), true);
    expect(h).toContain(">Please fix it</button>");
    expect(h).toContain(">Stop here…");
    expect(h).not.toContain(">Run it again</button>");
    expect(cardFace(failedStop()).quiet.map((b) => b.label)).toEqual(["Run it again", "Skip this stop", "Edit the stop…"]);
  });
});

describe("a Ready to review tile (SPEC §6.7, judge 7 daily 3)", async () => {
  const { tileStatus } = await import("../lib/tileState");
  const { deriveSessionState } = await import("../lib/sessionState");
  const ready = inst("release-notes", { ready_to_check: { card: "c-release-notes", since: NOW - 60 }, autopilot: { depth: "pr" } } as unknown as Partial<Instance>);
  const review = { id: "c-release-notes", session: "release-notes", title: "Draft the 1.4 release notes", branch: "feature/release-notes", finished_at: NOW - 60, claims: [], steps: [], diff: { files: 1, added: 2, removed: 0 }, verdict: null };
  const card = () => tileCard(decisionCards({ instances: [ready], reviews: [review as never] }), "release-notes", new Set())!;

  it("needs you, so its compact card takes the line", () => {
    expect(tileStatus(ready, deriveSessionState(ready)).needsYou).toBe(true);
    expect(card().kind).toBe("ready_to_check");
  });

  it("carries its two answers in the big card's words; the outward Yes is click-only", () => {
    const html = draw(card(), true);
    expect(html).toContain("Not quite…");
    expect(html).toContain("Looks great: commit, push, open PR");
    expect(html).toContain('data-outward="true"');
    expect(html).not.toMatch(/dcc-yes"[^>]*data-key="Y"/);
    // The same words as the big card.
    expect(cardFace(card()).yes?.label).toBe("Looks great: commit, push, open PR");
  });
});

describe("the full card on a tile alone", () => {
  it("a failed stop shows all four actions on the card: Please fix it · Stop here… and the quiet Run it again · Skip this stop", () => {
    const h = draw(failedStop(), true, true);
    expect(h).toMatch(/^<div class="pane-decision" data-size="full" data-focused="true">/);
    expect(h).not.toContain("dcc-box");
    for (const w of [">Please fix it", ">Stop here…", ">Run it again", ">Skip this stop"]) expect(h).toContain(w);
  });

  it("the card sits above the route line in the status block, never under the steps", () => {
    const src = code("components/grid/PaneStatus.tsx");
    expect(src.indexOf('<div className="tile-decision">')).toBeLessThan(src.indexOf('<div className="tile-full-line">'));
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("decision={decision}");
    // The old strip no longer mounts on a tile at all: the route strip is the
    // status line's route slot (T-041), under the card.
    expect(pane).not.toContain("<PaneFlightStrip");
    expect(pane).toContain("route={(size) => <PaneRouteStrip inst={inst} size={size} />}");
    expect(pane).toMatch(/const decision = usePaneDecision\(inst, \{[\s\S]*?alone,\s*\}\);\s*\n\s*if \(missing\)/);
  });
});

describe("answering on the tile", () => {
  it("Yes goes the stack's way at once, is written down from the tile, and the card leaves", async () => {
    const card = permission();
    const x = ctx();
    pressOnTile(card, cardFace(card).yes!, undefined, x);
    expect(run).toHaveBeenCalledTimes(1);
    expect(run.mock.calls[0][1]).toEqual(card.approve.op);
    expect(x.hide).toHaveBeenCalledWith(card.key);
    await flush();
    expect(answerLog()[0]).toMatchObject({ key: card.key, title: "billing-export", answer: "Sure, just this once", from: "tile" });
  });

  it("a No that sends work back goes only with its note, and then with the words", () => {
    const card = permission();
    const no = cardFace(card).no!;
    expect(no.note).toBeTruthy();
    pressOnTile(card, no, undefined, ctx());
    pressOnTile(card, no, "   ", ctx());
    expect(run).not.toHaveBeenCalled();
    pressOnTile(card, no, "use the cache we have", ctx());
    expect(run).toHaveBeenCalledTimes(1);
    expect((run.mock.calls[0][2] as { text: string }).text).toBe("use the cache we have");
  });

  it("Stop here… on a failed stop ends the route with the why; Run it again from ⋯ runs the stop as it is", () => {
    const card = failedStop();
    const face = cardFace(card);
    pressOnTile(card, face.no!, "the tests are flaky, I'll look", ctx());
    expect(run.mock.calls[0][1]).toEqual({ op: "flight", verb: "cancel" });
    expect((run.mock.calls[0][2] as { text: string }).text).toBe("the tests are flaky, I'll look");
    pressOnTile(card, face.quiet[0], undefined, ctx());
    expect(run.mock.calls[1][1]).toEqual({ op: "flight", verb: "retry" });
  });

  it("a refusal brings the card back with why; nothing is written down", async () => {
    run.mockImplementation(async (...a: unknown[]) => {
      (a[2] as { onFail(w: string): void }).onFail("The prompt changed");
      return false;
    });
    const card = permission();
    const x = ctx();
    const before = answerLog().length;
    pressOnTile(card, cardFace(card).yes!, undefined, x);
    await flush();
    expect(x.hide).toHaveBeenLastCalledWith("");
    expect(x.returned).toHaveBeenLastCalledWith(card.key, "The prompt changed");
    expect(answerLog().length).toBe(before);
  });

  it("a press right after the card changed is ignored (it was aimed at the one before)", () => {
    const card = permission();
    const face = { key: card.key, title: card.title || "", kind: card.kind };
    pressOnTile(card, cardFace(card).yes!, undefined, ctx(), { face, at: Date.now(), changed: true });
    expect(run).not.toHaveBeenCalled();
  });
});

describe("what retires from the tile", () => {
  it("the route strip on a tile holds no buttons: YouStepActions is not in PaneFlightStrip", () => {
    const src = code("components/flights/FlightStrip.tsx");
    const strip = src.slice(src.indexOf("export function PaneFlightStrip"));
    expect(strip).not.toContain("<YouStepActions");
  });

  it("the rail's answer strip draws, fetches and presses nothing", () => {
    const src = code("components/AnswerStrip.tsx");
    expect(src).toContain('export const RETIRED_VARIANT: AnswerVariant = "rail";');
    expect(src).toMatch(/const waiting = !retired && activity === "clarify";/);
    expect(src).toMatch(/const keyPick = \(key: string\) => \{\s*if \(retired\) return false;/);
  });
});
