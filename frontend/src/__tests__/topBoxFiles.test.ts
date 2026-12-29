/** Pictures in the top box and the Dispatch panel (omnibox/topBoxFiles,
 * hub/HubAttach useHubComposer): a chip at once, Enter waits for the
 * upload and never sends without it, pictures alone are asked about, ✕
 * takes a file back unless something else uses it. */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { SOURCES } from "./sourceText";

const toasts: string[] = [];
const retracted: string[] = [];
vi.mock("../lib/toast", () => ({
  toast: (m: string) => toasts.push(m),
  retractToast: (m: string) => retracted.push(m),
}));

// The hook's refs as plain objects: it runs outside React here.
vi.mock("react", async (orig) => {
  const R = (await orig()) as typeof import("react");
  return { ...R, useRef: (v: unknown) => ({ current: v }) };
});

let fake: { busy: boolean; ready: () => Promise<string> };
vi.mock("../components/hub/HubAttach", async (orig) => {
  const real = (await orig()) as typeof import("../components/hub/HubAttach");
  return { ...real, useHubComposer: () => fake };
});

import { ALONE_WORDS, WAIT_WORDS, codesOnly, useTopBoxFiles, wordsOnly } from "../components/omnibox/topBoxFiles";

const SRC = (p: string): string => {
  const text = SOURCES[p];
  if (text === undefined) throw new Error("no source " + p);
  return text;
};

beforeEach(() => {
  toasts.length = 0;
  retracted.length = 0;
});

describe("words and codes", () => {
  it("the words without their codes", () => {
    expect(wordsOnly("fix the header file:k7m2 please").replace(/\s+/g, " ")).toBe("fix the header please");
    expect(wordsOnly("file:k7m2 file@mac-mini:abcd")).toBe("");
    expect(wordsOnly("open file:line 3")).toBe("open file:line 3"); // not a code
  });
  it("only codes is a picture alone", () => {
    expect(codesOnly("file:k7m2")).toBe(true);
    expect(codesOnly("  file:k7m2\nfile:abcd ")).toBe(true);
    expect(codesOnly("look file:k7m2")).toBe(false);
    expect(codesOnly("just words")).toBe(false);
  });
});

describe("a send waits for its pictures", () => {
  it("nothing on its way: the send goes now", () => {
    fake = { busy: false, ready: async () => "" };
    const f = useTopBoxFiles({ current: null }, "", () => {});
    const again = vi.fn();
    expect(f.waitThen(again)).toBe(false);
    expect(again).not.toHaveBeenCalled();
  });

  it("a picture on its way: says so, waits, then sends once", async () => {
    let done!: (v: string) => void;
    fake = { busy: true, ready: () => new Promise<string>((r) => (done = r)) };
    const f = useTopBoxFiles({ current: null }, "", () => {});
    const again = vi.fn();
    expect(f.waitThen(again)).toBe(true);
    expect(f.waitThen(again)).toBe(true); // Enter twice: one send
    expect(toasts).toEqual([WAIT_WORDS]);
    await new Promise((r) => setTimeout(r, 5));
    expect(again).not.toHaveBeenCalled(); // never without it
    done("fix it file:k7m2");
    await new Promise((r) => setTimeout(r, 5));
    expect(again).toHaveBeenCalledTimes(1);
    expect(retracted).toEqual([WAIT_WORDS]);
  });
});

describe("wired into both boxes", () => {
  const top = SRC("components/omnibox/TopBox.tsx");
  const dsp = SRC("components/dispatch/Dispatch.tsx");
  it("the top box: paste, drop, chips, paperclip; Enter and a row click wait; alone is asked", () => {
    expect(top).toContain("const files = useTopBoxFiles(fieldRef, text, write);");
    for (const w of ["onPaste={files.composer.onPaste}", "onDrop={files.composer.onDrop}", "{files.composer.chips}", "{files.composer.attach}", "files.composer.onInput(e.target);"])
      expect(top).toContain(w);
    const enter = top.slice(top.indexOf('if (e.key === "Enter" && !e.shiftKey && !e.altKey) {'));
    expect(enter.indexOf("files.waitThen(")).toBeLessThan(enter.indexOf("void send(text)"));
    expect(enter).toContain("codesOnly(text)");
    expect(top).toContain("toast(ALONE_WORDS);");
    expect(top).toMatch(/onClick=\{\(\) => \{\s*if \(files\.waitThen\(/);
    expect(ALONE_WORDS.length).toBeLessThanOrEqual(80);
  });
  it("the Dispatch panel: the same, and its line says it is sending the picture", () => {
    expect(dsp).toContain("const files = useTopBoxFiles(fieldRef, text, setText);");
    expect(dsp).toContain("if (files.waitThen(() => pressEnter(fieldRef.current))) return;");
    expect(dsp).toContain("files.composer.busy ? WAIT_WORDS");
    expect(dsp).toContain("{files.composer.chips}");
  });
});

describe("the composer's chips", () => {
  const hub = SRC("components/hub/HubAttach.tsx");
  it("a chip shows at once, with the file's own picture, before the upload is done", () => {
    expect(hub).toContain('className="hub-att-chip is-pending"');
    expect(hub).toContain("URL.createObjectURL(f)");
    // The code goes in only once it is in Shared files; ✕ meanwhile: never.
    expect(hub).toMatch(/if \(gone\) void takeBackItem\(a\.id\);/);
  });
  it("ready waits for every file on its way and answers with the words then", () => {
    expect(hub).toContain("while (inflight.current.size) await Promise.all(Array.from(inflight.current));");
    expect(hub).toContain("valueRef.current = next; // ready() answers with it");
  });
  it("✕ and an edit take the box's own upload back, unless something else uses it", () => {
    expect(hub).toContain('"?unless_used=1"');
    expect(hub).toContain("if (id && mine.current.delete(id)) void takeBackItem(id);");
    expect(hub).toContain("if (tookBack.current.delete(id)) void restoreItem(id);");
  });
  it("files from the computer can be dropped too", () => {
    expect(hub).toContain('includes("Files")');
  });
});
