/** A toast that says it failed, was refused or did nothing says so with its
 * kind, never with the success tick (judge 2: "shipping halted" and "No agent
 * was idle…" wore a green check). This walks every toast call in the app —
 * toast(…), say(…), and the hand-written addons' ctx.toast(…) — and fails,
 * naming the file and line, on one whose words say couldn't, can't, not
 * sent, not saved, blocked, nothing to, isn't taking or halted while it
 * passes no kind: `error: true` (the failed mark), or an `icon` (st-idle for
 * nothing happened, st-waiting for kept for later). A message that starts
 * with "Couldn't", "Can't" or "Error", or says "failed", needs none: the
 * toast reads it as an error by itself (lib/toast looksLikeError). */

import { describe, expect, it } from "vitest";
import { looksLikeError } from "../lib/toast";
import { SRC } from "./sourceText";
import { literalText, toastCalls } from "./toastCalls";

const ADDONS = import.meta.glob<string>("../../../backend/web/static/addons/*.js", {
  query: "?raw",
  import: "default",
  eager: true,
});

/** The words of a failure, a refusal or nothing done. */
const WORDS = /\b(couldn[’']t|could not|can[’']t|cannot|not sent|not saved|blocked|nothing to|isn[’']t taking|halted)\b/i;

/** Calls in a fenced folder of wave 1.20 that this worker could not change:
 * listed for the lead (file and the call's words). Each must still be there
 * — fixing one fails this list until its line goes, so it only shrinks. */
const FENCED: Array<[string, string]> = [
  ["components/decisions/CornerCard.tsx", "Not sent: "],
  ["components/decisions/DecisionsView.tsx", "Nothing to steer here"],
  ["components/settings/screens/DevicesPlacement.tsx", "Not saved: "],
  ["components/settings/screens/peer/MessageThread.tsx", "isn't taking messages"],
  ["components/sidebar/SelectionBar.tsx", " · couldn't wake "],
  ["backend/web/static/addons/notify.js", "Notifications are blocked by the browser"],
];

/** The string and template literals of `arg`, each with where it starts. */
function literals(arg: string): Array<{ text: string; at: number }> {
  const out: Array<{ text: string; at: number }> = [];
  const re = /"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(arg))) out.push({ text: m[1] ?? m[2] ?? m[3] ?? "", at: m.index });
  return out;
}

interface Finding {
  where: string;
  file: string;
  says: string;
}

/** The callees in `src` that are the toast: toast/say imported from the
 * toast modules (lib/toast, lib/toastLook; a file's own `say` that speaks a
 * line or posts a hub notice is not one), and an addon's ctx.toast. */
function toastNames(src: string, addon: boolean): Set<string> {
  const names = new Set<string>(addon ? ["ctx.toast"] : []);
  const re = /import\s*\{([^}]*)\}\s*from\s*["'][^"']*\/toast(?:Look)?["']/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(src)))
    for (const part of m[1].split(",")) {
      const name = part.trim();
      if (name === "toast" || name === "say") names.add(name);
    }
  return names;
}

function findings(files: Record<string, string>, addon = false): Finding[] {
  const out: Finding[] = [];
  for (const [file, src] of Object.entries(files)) {
    const names = toastNames(src, addon);
    if (!names.size) continue;
    for (const call of toastCalls(src)) {
      if (!names.has(call.callee)) continue;
      const [first = "", ...rest] = call.args;
      const says = literalText(first);
      if (!WORDS.test(says)) continue;
      // An options object anywhere after the message that names a kind.
      if (rest.some((a) => /(^|[{,\s])(error|icon)\s*[:,}]/.test(a))) continue;
      // Every literal with those words starts a message the toast reads as
      // an error by itself ("Couldn't copy the key", a branch of a ?:, the
      // first argument of failSentence): nothing joined in front of it.
      const own = literals(first).filter((l) => WORDS.test(l.text));
      if (own.every((l) => looksLikeError(l.text) && !/(\+|\$\{[^}]*\})\s*$/.test(first.slice(0, l.at)))) continue;
      out.push({ where: file + ":" + call.line, file, says: says.slice(0, 80) });
    }
  }
  return out;
}

const APP = SRC;
const HAND = Object.fromEntries(Object.entries(ADDONS).map(([p, t]) => [p.replace(/^(\.\.\/)+/, ""), t]));

describe("the reader of toast calls", () => {
  it("finds the calls, not prose, and splits their arguments", () => {
    const src = [
      "// toast(\"Couldn't go\") in a comment",
      'const s = "toast(\\"not sent\\")";',
      "const re = /[’']t/;",
      "toast(`${a}, not sent`, { error: true, action: { label: \"Undo\" } });",
      "  say(name + \" isn't taking messages\", {});",
      "ctx.toast(\"Notifications are blocked\");",
      "export function toast(msg: string, o = {}) {}",
    ].join("\n");
    const calls = toastCalls(src);
    expect(calls.map((c) => [c.line, c.callee, c.args.length])).toEqual([
      [4, "toast", 2],
      [5, "say", 2],
      [6, "ctx.toast", 1],
    ]);
    expect(literalText(calls[1].args[0])).toBe(" isn't taking messages");
  });

  it("flags a failure with no kind, and passes one with a kind or an error's own words", () => {
    const f = findings({
      "a.ts": [
        'import { toast } from "../lib/toast";',
        'toast("Not sent: " + why);',
        'toast("Not sent: " + why, { error: true });',
        'toast("Nothing to undo", { title: "x", icon: "st-idle" });',
        'toast("Couldn\'t save it: " + e);',
        'toast(ok ? "Saved" : head + " · couldn\'t wake " + n, { duration: 8000 });',
        'toast("Saved");',
      ].join("\n"),
    });
    expect(f.map((x) => x.where)).toEqual(["a.ts:2", "a.ts:6"]);
  });

  it("counts only the toast: a file's own say (a spoken line, a hub notice) is not one", () => {
    expect(findings({ "mic.ts": 'const say = (t: string) => speak(t);\nsay("Nothing to repeat yet");' })).toEqual([]);
    expect(findings({ "b.ts": 'import { say } from "../lib/toastLook";\nsay("Nothing to repeat yet");' }).map((x) => x.where)).toEqual(["b.ts:2"]);
  });
});

describe("every toast that says it failed or did nothing has its kind", () => {
  it("in the app", () => {
    const found = findings(APP).filter((f) => !FENCED.some(([file, words]) => f.file === file && f.says.includes(words)));
    expect(found.map((f) => `${f.where}  "${f.says}"`)).toEqual([]);
  });

  it("in the hand-written addons", () => {
    expect(Object.keys(HAND).length).toBeGreaterThan(0);
    const found = findings(HAND, true).filter((f) => !FENCED.some(([file, words]) => f.file === file && f.says.includes(words)));
    expect(found.map((f) => `${f.where}  "${f.says}"`)).toEqual([]);
  });

  it("the fenced list only shrinks: each entry is still a finding", () => {
    const all = [...findings(APP), ...findings(HAND, true)];
    for (const [file, words] of FENCED) expect(all.some((f) => f.file === file && f.says.includes(words)), file + " " + words).toBe(true);
  });
});
