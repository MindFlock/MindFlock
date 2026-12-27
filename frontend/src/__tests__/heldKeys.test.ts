/** Click a session and type at once: the letters typed before its terminal
 * is connected wait for it (lib/heldKeys). They used to be lost. */
import { describe, expect, it } from "vitest";
import { HOLD_CHARS, HOLD_MS, heldKeys } from "../lib/heldKeys";
import { code } from "./sourceText";

describe("letters typed before the first connection", () => {
  it("arrive once, in order", () => {
    const h = heldKeys(() => 0);
    expect(h.hold("f")).toBe(true);
    expect(h.hold("ix")).toBe(true);
    expect(h.take()).toBe("fix");
    expect(h.take()).toBe("");
  });
  it("never a key that acts on a screen nobody has seen", () => {
    const h = heldKeys(() => 0);
    for (const k of ["\r", "\u001b", "\u001b[A", "\u0003", "\u007f", "yes\r"]) expect(h.hold(k)).toBe(false);
    expect(h.take()).toBe("");
  });
  it("not for long, and not without end", () => {
    let t = 0;
    const h = heldKeys(() => t);
    h.hold("a");
    t = HOLD_MS + 1;
    expect(h.hold("b")).toBe(false);
    expect(h.take()).toBe("");
    expect(h.hold("x".repeat(HOLD_CHARS + 1))).toBe(false);
  });
  it("says whether something was lost", () => {
    const h = heldKeys(() => 0);
    expect(h.drop()).toBe(false);
    h.hold("a");
    expect(h.drop()).toBe(true);
  });
});

describe("the terminal", () => {
  const src = code("lib/terminals.ts");
  it("holds only until its first attach, and sends what waited at it", () => {
    expect(src).toMatch(/const markAttached = \(\) => \{\s*if \(attached\) return;\s*attached = true;[\s\S]{0,200}firstAttach = false;/);
    expect(src).toMatch(/if \(firstAttach && held\.hold\(data\)\) return;/);
  });
  it("Enter never overtakes the letters that wait", () => {
    const h = heldKeys(() => 0);
    expect(h.waiting()).toBe(false);
    h.hold("yes");
    expect(h.waiting()).toBe(true);
    expect(src).toMatch(/if \(firstAttach && held\.waiting\(\)\) return sayNotSent\(\);/);
  });
  it("a first connection that fails says the letters were not sent", () => {
    expect(src).toMatch(/firstAttach = false;\s*if \(held\.drop\(\)\) sayNotSent\(\);/);
  });
});
