/** The Decisions card of a stop whose result could not be read.
 *
 * The deck showed it as any stop waiting for you: "All good — Marks this
 * stop done", so one press counted an unread review as passed, and the
 * card never said what was wrong. It now asks the ask (lib/stopAsks
 * `unread`): the stop's sentence, what it said, Run it again as the one
 * filled button, Stop the route as the No, and Count it as passed and Send
 * it to the agent as quiet answers. */
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(async () => ({})),
  instApi: vi.fn(async () => ({})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { decisionCards } = await import("../lib/decisions");
const { cardFace, WORD_SETS } = await import("../lib/cardFace");

const SAID = "The token is logged in plain text in auth.py; hash it first.";
const NOTE = "Security review finished but its result could not be read";

function inst(title: string, step: Record<string, unknown>): Instance {
  return {
    title,
    branch: "b/" + title,
    repo: "/r",
    folder: "/r",
    status: "running",
    activity: "idle",
    flight: { id: "f1", plan_name: "Ticket to merge", cursor: 0, total: 2, state: "waiting_you", step: { id: "s1", kind: "review", title: "Security review", state: "waiting_you", actor: "robot", ...step } },
  } as unknown as Instance;
}
const unread = (title = "lead", said = SAID) => inst(title, { note: NOTE, ask: "unread", said });

describe("the card", () => {
  it("says the stop's own sentence and offers Run it again, never Done", () => {
    const [c] = decisionCards({ instances: [unread()] });
    expect(c.kind).toBe("route_step");
    expect(c.want).toBe(NOTE);
    expect(c.approve).toMatchObject({ label: "Run it again", op: { op: "flight", verb: "retry" } });
    expect(c.flight).toEqual({ id: "f1", step_id: "s1", unread: true, said: SAID });
  });

  it("an ordinary stop waiting for you is as it was", () => {
    const [c] = decisionCards({ instances: [inst("lead", { kind: "you", actor: "you" })] });
    expect(c.approve).toMatchObject({ label: "All good", op: { op: "flight", verb: "done" } });
    expect(c.flight?.unread).toBeUndefined();
  });
});

describe("its face", () => {
  const face = (i: Instance = unread(), set: (typeof WORD_SETS)[number] = "friendly") => cardFace(decisionCards({ instances: [i] })[0], set);

  it("shows what it said, one filled button, and the other answers by name", () => {
    const f = face();
    expect(f.headline).toBe(NOTE);
    expect(f.lookAt).toEqual({ text: SAID, code: false });
    expect(f.yes).toMatchObject({ label: "Run it again", key: "Y", run: { do: "approve" } });
    expect(f.no).toMatchObject({ label: "Stop the route…", key: "N", run: { do: "end_route" } });
    expect(f.no!.note).toMatchObject({ send: "Stop the route", then: "end_route" });
    expect(f.quiet.map((b) => [b.label, b.run])).toEqual([
      ["Count it as passed", { do: "route", verb: "done" }],
      ["Send it to the agent", { do: "route", verb: "fix" }],
    ]);
    for (const b of [f.yes!, f.no!, ...f.quiet]) expect(b.effect).not.toBe("");
  });

  it("reads the same in every set of words: these are not a Yes and a No", () => {
    for (const set of WORD_SETS) {
      const f = face(unread(), set);
      expect([f.yes!.label, f.no!.label, ...f.quiet.map((b) => b.label)]).toEqual(["Run it again", "Stop the route…", "Count it as passed", "Send it to the agent"]);
    }
  });

  it("with nothing said there is nothing to send", () => {
    const f = face(unread("lead", ""));
    expect(f.lookAt).toBeNull();
    expect(f.quiet.map((b) => b.label)).toEqual(["Count it as passed"]);
  });

  it("a route on another device keeps to what can be done from here", () => {
    const f = face(unread("mini::lead"));
    expect(f.yes!.label).toBe("Run it again");
    expect(f.no).toBeNull();
    expect(f.quiet.map((b) => b.label)).toEqual(["Count it as passed"]);
  });
});

describe("the presses", () => {
  it("go to the step's done and fix, and never across devices for fix", () => {
    expect(code("components/decisions/DecisionsView.tsx")).toContain('return decide(card, "approve", text, "right", { op: "flight", verb: r.verb }, word);');
    const run = code("lib/decisionsRun.ts");
    expect(run).toContain('if (op.verb === "fix" || op.verb === "retry" || op.verb === "skip") return await stopOp(ctx, f, op.verb);');
    expect(run).toContain('if (card.device) return op.verb === "cancel" || op.verb === "fix" ? false : await remoteRouteAct(card, op.verb);');
  });
});
