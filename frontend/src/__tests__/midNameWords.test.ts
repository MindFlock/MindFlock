// Judge 6 newcomer 2: a session name is cut between words, never inside one,
// and the cut still keeps the end that tells two names apart.
import { describe, expect, it } from "vitest";
import { splitName, wordCut } from "../lib/midName";
import { code, css } from "./sourceText";

/** One unit per character: a monospace stand-in for the browser's font. */
const mono = (s: string) => s.length;

describe("the tail is whole words", () => {
  it.each([
    ["make-small-web-page-keeps-to-do", "to-do"],
    ["write-tests-adding-removing", "removing"],
    ["fix-typo-readme", "readme"],
    ["write-1-5-changelog-merged-prs", "merged-prs"],
    ["add-readme-section-about-setup-2", "setup-2"],
    ["add-readme-section-about-setup-12", "setup-12"],
    ["fix the login flow (3)", "flow (3)"],
  ])("%s keeps %s", (name, tail) => {
    const [head, t] = splitName(name);
    expect(t).toBe(tail);
    expect(head + t).toBe(name);
  });

  it("short names are never split", () => {
    expect(splitName("api-docs")).toEqual(["api-docs", ""]);
    expect(splitName("short-2")).toEqual(["short-2", ""]);
  });

  it("one long word with nothing to cut at is cut as before", () => {
    const [head, tail] = splitName("supercalifragilisticexpialidocio");
    expect(head + tail).toBe("supercalifragilisticexpialidocio");
    expect(tail.length).toBeGreaterThan(0);
  });

  it("two names that differ only at the end still differ in the tail", () => {
    expect(splitName("add-readme-section-about-setup")[1]).not.toBe(splitName("add-readme-section-about-setup-2")[1]);
    expect(splitName("write-tests-adding-removing")[1]).not.toBe(splitName("write-tests-adding-renaming")[1]);
  });
});

describe("the head gives way at a word", () => {
  it("fits whole: drawn as it is", () => {
    expect(wordCut("make-small-", 20, mono)).toBeNull();
  });
  it("keeps the first whole words that fit with the …", () => {
    // "make-small-web-page-keeps-" (26) in 16: "make-small-web…" is 15.
    expect(wordCut("make-small-web-page-keeps-", 16, mono)).toBe("make-small-web");
    expect(wordCut("make-small-web-page-keeps-", 11, mono)).toBe("make-small");
    expect(wordCut("write-tests-adding-", 14, mono)).toBe("write-tests");
  });
  it("never ends inside a word", () => {
    for (let room = 6; room < 26; room++) {
      const s = wordCut("make-small-web-page-keeps-", room, mono);
      if (s === null) continue;
      expect(["make", "make-small", "make-small-web", "make-small-web-page", "make-small-web-page-keeps"]).toContain(s);
      expect(s.length + 1).toBeLessThanOrEqual(room);
    }
  });
  it("not even the first word fits: CSS's ellipsis cuts it", () => {
    expect(wordCut("internationalisation-", 8, mono)).toBeNull();
  });
});

describe("MidName draws the cut over the full name", () => {
  it("measures and draws first words, …, the tail; the full name stays for the layout and a screen reader", () => {
    const src = code("components/sidebar/MidName.tsx");
    expect(src).toContain("new ResizeObserver(fit)");
    expect(src).toContain("wordCut(head, el.clientWidth - 1, width)");
    expect(src).toContain('<span className="mid-drawn" aria-hidden="true">');
    const style = css("components/sidebar/MidName.css");
    expect(style).toContain(".mid-name.is-cut > .mid-tail");
    expect(style).toContain("color: transparent");
  });
});
