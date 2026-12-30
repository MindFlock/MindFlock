/** F5 (the live run): "4. No" on a permission sent claude's No at once,
 * though its line says "Say what to do instead, or leave the box empty".
 * Its number now opens its box first; the same number again in the empty
 * box, or Enter, sends the No (with the words, if any). */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { whyKey, boxKeySends } = await import("../components/decisions/AnswerBlock");

const NO = { n: "4", key: "4", keys: ["4"], label: "No", says: "It does not run it. Say what to do instead, or leave the box empty.", kind: "no", field: "why", checked: null, pick: false } as never;
const YES = { n: "1", key: "1", keys: ["1"], label: "Yes", says: "Runs this one command.", kind: "yes", field: null, checked: null, pick: false } as never;

describe("a number key on an answer with a box for words", () => {
  it("opens the box first when it is drawn and empty", () => {
    expect(whyKey(NO, "", true)).toBe("box");
  });
  it("sends when words are typed, or when there is no box to open", () => {
    expect(whyKey(NO, "use a temp folder", true)).toBe("send");
    expect(whyKey(NO, "", false)).toBe("send");
  });
  it("an answer with no box sends at once", () => {
    expect(whyKey(YES, "", true)).toBe("send");
  });
});

describe("in the open box", () => {
  it("the same number again, with nothing typed, sends the No", () => {
    expect(boxKeySends(NO, "", "4")).toBe(true);
    expect(boxKeySends(NO, "  ", "4")).toBe(true);
  });
  it("once words are typed the number is just a character", () => {
    expect(boxKeySends(NO, "keep", "4")).toBe(false);
    expect(boxKeySends(NO, "", "3")).toBe(false);
  });
});

describe("the wiring", () => {
  const src = code("components/decisions/AnswerBlock.tsx");
  it("the key handler focuses the box instead of pressing", () => {
    expect(src).toMatch(/whyKey\(row, note \|\| "", !!field\.current\) === "box"\) \{\s*field\.current!\.focus\(\);\s*return true;/);
    expect(src).not.toMatch(/Its box first[^]*?void press\(row, ""\);\s*return true;/);
  });
  it("the box sends on its own number", () => {
    expect(src).toMatch(/boxKeySends\(row, note \|\| "", e\.key\)/);
  });
});
