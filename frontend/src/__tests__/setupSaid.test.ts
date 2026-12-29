/**
 * After Approve and run on a setup card the toast says what happened, with
 * the project's name ("acme-api setup is running": the server's `said`),
 * not the button's small print ("Runs it now; this exact text never asks
 * again for acme-api") a second time.
 */
import { describe, expect, it } from "vitest";
import { saidNow } from "../components/decisions/kinds/extraRun";

const EFFECT = "Runs it now; this exact text never asks again for acme-api";

function line(hash: string | undefined, out: unknown): string | undefined {
  let got: string | undefined;
  saidNow(hash, out, (d) => { got = d.line; });
  return got;
}

describe("the line after a setup card's answer", () => {
  it("is the server's said when it gives one", () => {
    expect(line("h".repeat(64), { ok: true, effect: EFFECT, said: "acme-api setup is running" })).toBe("acme-api setup is running");
  });
  it("is the effect only when the server said nothing more", () => {
    expect(line("h".repeat(64), { ok: true, effect: EFFECT })).toBe(EFFECT);
    expect(line(undefined, { ok: true, effect: EFFECT })).toBeUndefined();
  });
});
