/** A card never says "pushes it" where the work can't leave this computer
 * (judge 7 daily 2, backend core.remote_gap; lib/cardFace `withGap`).
 *
 * The server's card says what can be done when the repository has no remote
 * or nobody is signed in to push: Skip this stop, Run it again once signed
 * in, Commit only. The desktop's face (the deck, the corner card, the tile)
 * says the same words, presses the server's own Yes, and never offers
 * "Please fix it" for it: no agent can add your remote or sign you in. */

import { describe, expect, it, vi } from "vitest";
import type { DecisionCard } from "../lib/decisions";
import type { ServerCard } from "../lib/oneList";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { cardFace } = await import("../lib/cardFace");
const { serverKeysFor } = await import("../lib/outwardKeys");

const NO_REMOTE = {
  kind: "no_remote",
  name: "acme-api",
  why: "acme-api has no remote",
  says: "acme-api has no remote, so it stops at commit",
  how: "To push, add a remote in acme-api (git remote add origin <its address>), then run it again",
};
const NO_SIGN_IN = {
  kind: "no_sign_in",
  name: "acme-api",
  why: "acme-api can't push: nobody is signed in for it",
  says: "acme-api can't push until you sign in, so it stops at commit",
  how: "Sign in for acme-api (Settings › Connections › GitHub, or your git credentials), then run it again",
};

function card(over: Partial<DecisionCard>): DecisionCard {
  return {
    key: "k",
    kind: "route_paused",
    title: "search-index",
    device: "",
    chip: { label: "Paused", tone: "attention" },
    want: "Paused before “Push” — carry on?",
    reason: "",
    prep: {},
    approve: { label: "Carry on", op: { op: "flight", verb: "resume" }, why: "Run “Push”" },
    reject: { label: "Wait a bit…", op: { op: "send" }, why: "" },
    steer: { label: "Steer", op: { op: "send" }, why: "", placeholder: "" },
    hasDiff: false,
    since: 0,
    flight: { id: "f1", step_id: "s3", stepKind: "ship", stepTitle: "Push" },
    ...over,
  } as DecisionCard;
}

function served(kind: string, over: Partial<ServerCard>): ServerCard {
  return {
    id: "c1",
    kind,
    glyph: "k-route",
    band: "blocked",
    session: { title: "search-index" },
    subject: "search-index",
    since: 0,
    headline: "Paused before “Push”: you asked it to stop there",
    short: "",
    ref: "session:search-index",
    ...over,
  } as ServerCard;
}

const face = (c: DecisionCard, sc: ServerCard) => cardFace(c, "friendly", serverKeysFor(c, [sc]));
const labels = (f: ReturnType<typeof cardFace>) => [f.yes, f.no, ...f.quiet, ...f.extras].filter(Boolean).map((b) => b!.label);

describe("work that can't leave this computer", () => {
  it("paused before Push in a repository with no remote: Skip this stop, the how, no Carry on", () => {
    const c = card({});
    const sc = served("paused", {
      gap: NO_REMOTE,
      yes: { label: "Skip this stop", effect: "acme-api has no remote: “Push” can't run. Skips it and carries on; nothing is pushed", op: "yes" },
      look_at: { text: NO_REMOTE.how },
      extras: [{ label: "Open session", op: "open" }],
    });
    const f = face(c, sc);
    expect(f.yes).toMatchObject({ label: "Skip this stop", key: "Y", run: { do: "op", op: { op: "extra", act: "card", id: "c1", answer: "yes" } } });
    expect(f.yes!.effect).toContain("acme-api has no remote");
    expect(f.lookAt?.text).toContain("git remote add origin");
    expect(labels(f).join(" | ")).not.toMatch(/Carry on|pushes it|Skip this stop.*Skip this stop/);
    // Without the gap the card is as it was.
    const plain = face(c, served("paused", { yes: { label: "Carry on", effect: "Commits and pushes it to origin", op: "yes", outward: true } }));
    expect(plain.yes?.label).toBe("Carry on: run “Push”");
  });

  it("a push that failed for no remote: never Please fix it", () => {
    const c = card({
      kind: "halted",
      want: "Stopped at “Push”",
      approve: { label: "Please fix it", op: { op: "flight", verb: "fix" }, why: "" },
      reject: { label: "Stop here…", op: { op: "flight", verb: "cancel" }, why: "" },
      extras: [
        { label: "Run it again", op: { op: "flight", verb: "retry" }, why: "", key: "R", show_on_full: true },
        { label: "Skip this stop", op: { op: "flight", verb: "skip" }, why: "", show_on_full: true },
      ],
    });
    const sc = served("failed_stop", {
      band: "trouble",
      gap: NO_REMOTE,
      yes: { label: "Skip this stop", effect: "acme-api has no remote: nothing to push to. Moves on; the stop is marked skipped", op: "yes" },
      look_at: { text: NO_REMOTE.why + ". " + NO_REMOTE.how },
      extras: [{ label: "Open session", op: "open" }],
    });
    const f = face(c, sc);
    expect(f.yes?.label).toBe("Skip this stop");
    expect(labels(f)).not.toContain("Please fix it");
    expect(labels(f).filter((l) => l === "Skip this stop")).toHaveLength(1);
    expect(labels(f)).not.toContain("Run it again");
  });

  it("a push that failed for want of a sign-in: Run it again, a click, with how to sign in", () => {
    const c = card({
      kind: "halted",
      want: "Stopped at “Push”",
      approve: { label: "Please fix it", op: { op: "flight", verb: "fix" }, why: "" },
      reject: { label: "Stop here…", op: { op: "flight", verb: "cancel" }, why: "" },
      extras: [
        { label: "Run it again", op: { op: "flight", verb: "retry" }, why: "", key: "R", show_on_full: true },
        { label: "Skip this stop", op: { op: "flight", verb: "skip" }, why: "", show_on_full: true },
      ],
    });
    const sc = served("failed_stop", {
      band: "trouble",
      gap: NO_SIGN_IN,
      yes: { label: "Run it again", effect: "Runs “Push” again. Sign in first, or it fails the same way", op: "yes", outward: true },
      look_at: { text: NO_SIGN_IN.why + ". " + NO_SIGN_IN.how },
      extras: [
        { label: "Skip this stop", op: "skip" },
        { label: "Open session", op: "open" },
      ],
    });
    const f = face(c, sc);
    expect(f.yes).toMatchObject({ label: "Run it again", key: "", outward: true });
    expect(f.lookAt?.text).toContain("Settings › Connections › GitHub");
    expect(labels(f)).not.toContain("Please fix it");
    expect(labels(f)).toContain("Skip this stop");
    expect(labels(f).filter((l) => l === "Run it again")).toHaveLength(1);
  });

  it("a ship you asked to see first, with no remote: Commit, and it says it stops at commit", () => {
    const c = card({ kind: "ship", approve: { label: "Open the PR", op: { op: "ship" } as never, why: "" } });
    const sc = served("ship", {
      gap: NO_REMOTE,
      yes: { label: "Commit", effect: "acme-api has no remote, so it stops at commit. Commits the work", op: "yes" },
    });
    const f = face(c, sc);
    expect(f.yes).toMatchObject({ label: "Commit", effect: "acme-api has no remote, so it stops at commit. Commits the work" });
  });
});

describe("the route's own rows (Running by itself, the strip, To do)", async () => {
  const { canFixStep, haltedRemedies, stepGap } = await import("../lib/flights");
  const { code } = await import("./sourceText");
  const flight = (gap?: object) =>
    ({
      id: "f1",
      session: "search-index",
      state: "halted",
      cursor: 0,
      steps: [{ id: "s3", kind: "ship", title: "Push", config: {} }],
      step_states: { s3: { state: "failed", note: "no origin remote", since: 0, detail: gap ? { gap } : {} } },
    }) as never;

  it("a push that failed for no remote: Skip leads, and the agent fix is never offered", () => {
    const f = flight({ kind: "no_remote", why: "acme-api has no remote", how: "add one" });
    expect(stepGap(f)?.kind).toBe("no_remote");
    expect(canFixStep(f)).toBe(false);
    expect(haltedRemedies({ kind: "ship", state: "halted", canFix: true, gone: false, retryWorks: true, gap: "no_remote" })).toEqual(["skip", "retry"]);
    expect(haltedRemedies({ kind: "ship", state: "halted", canFix: true, gone: false, retryWorks: true, gap: "no_sign_in" })).toEqual(["retry", "skip"]);
    // Without one, as before.
    expect(canFixStep(flight())).toBe(true);
    expect(haltedRemedies({ kind: "ship", state: "halted", canFix: true, gone: false, retryWorks: true })).toEqual(["retry", "fix", "skip"]);
  });

  it("every row that offers the fix passes the gap", () => {
    expect(code("components/outbox/WaitingRow.tsx")).toContain("const gap = stepGap(full) || row?.flight?.step?.gap || null;");
    expect(code("components/flights/FlightStrip.tsx")).toContain("gap: stepGap(flight)?.kind });");
    expect(code("components/todo/TodoRow.tsx")).toContain("gap: stepGap(full)?.kind,");
  });
});
