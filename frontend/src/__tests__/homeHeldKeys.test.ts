// A letter typed between pressing + New and Home's field taking the keyboard
// was lost ("quick heron" arrived as "uick heron": the laptop's check w).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HOLD_MS, dropHeldKeys, holdKeysForHome, takeHeldKeys, writes } from "../components/home/heldKeys";
import FIELD from "../components/home/HomeField.tsx?raw";
import OPEN from "../components/home/homeOpen.ts?raw";

// A page small enough for this: what has the keyboard, and the window's
// capture listeners.
const el = (tag: string, cls = "") => ({
  tagName: tag,
  isContentEditable: false,
  classList: { contains: (c: string) => c === cls },
});
const NEW = el("BUTTON");
const FIELD_EL = el("TEXTAREA", "home-input");
const OTHER = el("INPUT");
let active: unknown = NEW;
let listeners: Array<(e: unknown) => void> = [];
const focus = (e: unknown) => void (active = e);
const key = (k: string, o: Record<string, boolean> = {}) => {
  const e = {
    key: k,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    isComposing: false,
    ...o,
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
    stopPropagation() {},
  };
  for (const f of [...listeners]) f(e);
  return e;
};

beforeEach(() => {
  active = NEW;
  listeners = [];
  vi.stubGlobal("document", {
    get activeElement() {
      return active;
    },
  });
  vi.stubGlobal("window", {
    addEventListener: (_: string, f: (e: unknown) => void) =>
      void listeners.push(f),
    removeEventListener: (_: string, f: (e: unknown) => void) =>
      void (listeners = listeners.filter((x) => x !== f)),
  });
});
afterEach(() => {
  takeHeldKeys();
  vi.unstubAllGlobals();
});

describe("letters typed before Home's field has the keyboard", () => {
  it("are kept from the press and handed to the field once, in order", () => {
    holdKeysForHome();
    const q = key("q");
    key("u");
    expect(q.defaultPrevented).toBe(true);
    expect(takeHeldKeys()).toBe("qu");
    expect(takeHeldKeys()).toBe("");
    // The field has them: the next key is the field's own.
    focus(FIELD_EL);
    expect(key("i").defaultPrevented).toBe(false);
  });

  it("leaves shortcuts, Enter and another text field's typing alone", () => {
    holdKeysForHome();
    expect(key("k", { metaKey: true }).defaultPrevented).toBe(false);
    expect(key("Enter").defaultPrevented).toBe(false);
    focus(OTHER);
    expect(key("x").defaultPrevented).toBe(false);
    expect(takeHeldKeys()).toBe("");
  });

  it("holds nothing once the field has the keyboard, or after the wait is over", () => {
    focus(FIELD_EL);
    holdKeysForHome();
    expect(key("a").defaultPrevented).toBe(false);
    focus(NEW);
    const t0 = Date.now();
    holdKeysForHome(t0);
    key("b");
    expect(takeHeldKeys(t0 + HOLD_MS + 1)).toBe("");
  });

  it("waits for a slow first opening, and stops when Home is closed first", () => {
    // More than 1.5 s on a busy machine: everything typed meanwhile was lost.
    expect(HOLD_MS).toBeGreaterThanOrEqual(5000);
    const t0 = Date.now();
    holdKeysForHome(t0);
    key("q");
    expect(takeHeldKeys(t0 + 3000)).toBe("q");
    holdKeysForHome();
    key("x");
    dropHeldKeys();
    expect(key("y").defaultPrevented).toBe(false);
    expect(takeHeldKeys()).toBe("");
  });

  it("writes: one plain character, no Ctrl, ⌘ or Alt, not while composing", () => {
    const k = {
      ctrlKey: false,
      metaKey: false,
      altKey: false,
      isComposing: false,
    };
    expect(writes({ ...k, key: "q" })).toBe(true);
    expect(writes({ ...k, key: " " })).toBe(true);
    expect(writes({ ...k, key: "Tab" })).toBe(false);
    expect(writes({ ...k, key: "q", ctrlKey: true })).toBe(false);
    expect(writes({ ...k, key: "q", isComposing: true })).toBe(false);
  });

  it("opening Home starts the hold and the field takes it when it gets the keyboard", () => {
    expect(OPEN).toMatch(
      /function showHome\(push: boolean\): void \{\n[^\n]*\n\s*holdKeysForHome\(\);/,
    );
    expect(OPEN).toContain("export function openHome(): void {\n  showHome(true);\n}");
    expect(FIELD).toContain("const k = takeHeldKeys();");
    // The caret goes after them in the same moment, never a frame later.
    // (writeWords: the textarea holds the words; the pictures' codes stay.)
    expect(FIELD).toMatch(/el\.value = t;\s+el\.setSelectionRange\(t\.length, t\.length\);\s+writeWords\(t\);/);
    expect(FIELD).not.toMatch(/requestAnimationFrame\(\(\) => el\.setSelectionRange/);
  });
});
