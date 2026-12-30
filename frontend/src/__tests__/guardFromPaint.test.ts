// The answer block's half-second guard (the lead's two gaps, update 2):
// 1. its clock starts when the question is on the screen, as the other four
//    places do (lib/fromPaint), not when React began to draw it;
// 2. it starts again when a question moves to its next step, so a double
//    press of "1" on step 1 cannot answer step 2 before anybody read it.
import { describe, expect, it, vi } from "vitest";
import BLOCK from "../components/decisions/AnswerBlock.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));

const { PaintClock } = await import("../lib/fromPaint");
const { guarded, ANSWER_GUARD_MS } = await import("../lib/askGuard");
const { SelectFlows } = await import("../lib/askSelect");
const { normDialog } = await import("../lib/flockActions");

const opt = (key: string, label: string) => ({ key, label, desc: null, kind: "other", checked: null, keys: [key] });
const steps = [
  { label: "Tone", done: false },
  { label: "Length", done: false },
  { label: "Submit", done: false, submit: true },
];
const nav = { next: ["Right"], prev: ["Left"], submit: ["Enter"] };
const step = (n: number) =>
  normDialog({
    id: "q" + n,
    kind: "select",
    parsed: true,
    heading: steps[n - 1].label,
    question: n === 1 ? "Which tone?" : "How long?",
    multi: false,
    steps,
    step: n - 1,
    options: n === 1 ? [opt("1", "Plain"), opt("2", "Warm")] : [opt("1", "Short"), opt("2", "Long")],
    nav,
  });

describe("the clock starts when the question is drawn and painted", () => {
  it("a key 450 ms after the card came up is not taken when it took React 300 ms to draw it", () => {
    const c = new PaintClock(0); // React began to draw at 0
    c.drawn("q1", 300); // the layout effect, on a busy machine
    c.painted("q1", 320); // the frame that shows it
    expect(c.at).toBe(320);
    expect(guarded(c.at, 450)).toBe(true);
    expect(guarded(c.at, 320 + ANSWER_GUARD_MS)).toBe(false);
  });

  it("the same question drawn again keeps its clock; a frame for an older draw does not restart it", () => {
    const c = new PaintClock(0);
    c.drawn("q1", 10);
    c.painted("q1", 20);
    c.drawn("q1", 900);
    expect(c.at).toBe(20);
    c.drawn("q2", 1000);
    c.painted("q1", 1010); // a frame queued for the old question
    expect(c.at).toBe(1000);
  });
});

describe("a double press of 1 does not answer step 2", () => {
  it("press 1, step 2 arrives 100 ms later, press 1 again at 150 ms: step 2 stays unanswered", async () => {
    const flows = new SelectFlows();
    const answer = vi.fn(async () => ({ ok: true }));
    let t = 1000;
    flows.offer("release-notes", step(1), 0);
    const clock = new PaintClock(0);
    const keyOf = () => {
      const f = flows.get("release-notes");
      return (f?.dialog.id || "") + ":" + String(f?.dialog.step ?? 0);
    };
    clock.drawn(keyOf(), 0);
    clock.painted(keyOf(), 16);
    const deps = {
      answer,
      send: async () => ({}),
      fetch: async () => {
        t += 100; // step 2 is on the agent's screen 100 ms after the press
        return step(2);
      },
      sleep: async () => {},
    };
    const press = async () => {
      if (guarded(clock.at, t)) return "not yet";
      const f = flows.get("release-notes");
      if (!f || f.busy) return "busy";
      await flows.act("release-notes", { type: "pick", key: "1" }, deps as never, () => t);
      return "sent";
    };

    expect(await press()).toBe("sent"); // step 1, long read
    expect(flows.get("release-notes")?.dialog.id).toBe("q2");
    expect(flows.get("release-notes")?.busy).toBe(false); // busy does not cover it
    clock.drawn(keyOf(), t); // the block draws step 2 at 1100
    t += 50; // the second press of the double press, at 1150
    expect(await press()).toBe("not yet");
    expect(answer).toHaveBeenCalledTimes(1);
    expect(flows.get("release-notes")?.dialog.id).toBe("q2");
  });
});

describe("the answer block uses it, keyed by what is shown", () => {
  it("neither component starts its clock when React begins to draw", () => {
    expect(BLOCK).not.toMatch(/shownAt = useRef\(Date\.now\(\)\)/);
  });

  it("the permission block's clock is keyed by its model; the question's by its prompt and step", () => {
    expect(BLOCK).toMatch(/const shownAt = usePaintClock\(JSON\.stringify\(model\)\);/);
    expect(BLOCK).toMatch(/const shownAt = usePaintClock\(\(flow\?\.dialog\.id \|\| ""\) \+ ":" \+ stepKey\);/);
  });
});
