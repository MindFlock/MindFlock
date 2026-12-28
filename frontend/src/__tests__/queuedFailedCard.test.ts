/** A queued start that failed (judge 8 open issue b): its server card's
 * "Copy the request" copies the words here and the card stays; Try again
 * and Dismiss are answered through the server. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { servedExtraOp } = await import("../components/decisions/kinds/served");
const { copyOf } = await import("../components/decisions/DecisionCard");

const WORDS = "Fix the flaky test in tests/test_api.py";

describe("Copy the request", () => {
  it("is a local copy of the card's words, never an answer", () => {
    const op = servedExtraOp("c1", { op: "copy", text: WORDS });
    expect(op).toEqual({ op: "extra", act: "copy", text: WORDS });
    expect(copyOf({ label: "Copy the request", effect: "", key: "", run: { do: "op", op } })).toBe(WORDS);
  });

  it("any other extra is still answered through the server", () => {
    const op = servedExtraOp("c1", { op: "open" });
    expect(op).toEqual({ op: "extra", act: "card", id: "c1", answer: "open" });
    expect(copyOf({ label: "Open session", effect: "", key: "", run: { do: "op", op } })).toBeNull();
    expect(copyOf({ label: "Yes", effect: "", key: "Y", run: { do: "approve" } })).toBeNull();
  });

  it("the card's press copies before anything is sent, and the phone does the same", async () => {
    expect(code("components/decisions/DecisionCard.tsx")).toContain("const copy = copyOf(b);");
    const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, e: string): string };
    const stack = fs.readFileSync(new URL("../../../backend/web/static/mobile-stack.js", import.meta.url).pathname, "utf8");
    expect(stack).toContain('if (x.op === "copy") { if (str(x.text)) extras.push(x); return; }');
    expect(stack).toContain('if (x.op === "copy") { closeSheet(); copyWords(str(x.text)); return; }');
  });

  it("the phone's row is in Needs you as Couldn't start, never Starting", async () => {
    const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, e: string): string };
    const m = fs.readFileSync(new URL("../../../backend/web/static/mobile.js", import.meta.url).pathname, "utf8");
    const failed = m.indexOf("if (inst.pending && inst.start_failed && inst.start_failed.error)");
    expect(failed).toBeGreaterThan(0);
    expect(m.slice(failed, failed + 200)).toContain('st("needs_you", { label: "Couldn\'t start", inBell: true');
    // Before every "starting" branch of a pending row.
    expect(failed).toBeLessThan(m.indexOf("if (inst.waiting_for_memory) {"));
    expect(failed).toBeLessThan(m.indexOf('if (inst.pending || inst.status === "loading")'));
  });
});

describe("its row in the sidebar", async () => {
  const { rowStatus } = await import("../components/sidebar/rowStatus");
  const { deriveSessionState } = await import("../lib/sessionState");
  const NOW = 1_800_000_000;
  const inst = {
    title: "docs-sweep",
    pending: true,
    status: "loading",
    activity: "offline",
    start_failed: { error: "No folder at /tmp/gone", at: NOW - 60, prompt_preview: WORDS, kind: "spawn" },
  } as never;
  const ss = deriveSessionState(inst, { activity: "offline", focused: null, now: NOW * 1000 });

  it("says Couldn't start on line 2 and opens its card", () => {
    const r = rowStatus(inst, ss, null, { state: "failed", word: "Couldn't start" });
    expect(r.state).toBe("failed");
    expect(r.line).toBe("Couldn't start");
    expect(r.needsYou).toBe(true);
  });

  it("without a card still says it, never a blank line", () => {
    const r = rowStatus(inst, ss, null, null);
    expect(r.state).toBe("failed");
    expect(r.line).toBe("Couldn't start");
    expect(r.needsYou).toBe(false);
  });
});
