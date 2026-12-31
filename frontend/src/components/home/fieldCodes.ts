/** A picture or file in Home's field shows as its chip only (the whole-day
 * judge, fault 15: the chip AND "file:886m" in the words was the same
 * picture said twice, once as a riddle). The field keeps its words and the
 * Shared files codes apart: the textarea shows the words; the codes ride at
 * the end of the field's value ("words file:k7m2 file:p9q3"), which the
 * chips, the send and the shared draft read as before (the server reads a
 * file from the text: routes/home.py, core.route_codes).
 *
 * Pure, for vitest. */
import { attachedRefs } from "../hub/HubAttach";

/** "file:k7m2" / "file@laptop:k7m2" in the server's alphabet (core.hub: no
 * i, l, o, 0, 1), as omnibox/topBoxFiles wordsOnly reads them: "file:line"
 * is words. */
function isCode(ref: string): boolean {
  const m = /^file(?:@([a-z0-9-]+))?:([a-z0-9]+)$/.exec(ref);
  return !!m && /^[a-hjkmnp-z2-9]{4,8}$/.test(m[2]);
}

/** The Shared files codes in a value, in order, once each. */
export function fieldCodes(value: string): string[] {
  return [...new Set(attachedRefs(String(value || "")).filter(isCode))];
}

/** What the textarea shows: the words, exactly as typed (a trailing space
 * stays), with the codes at the end taken off. */
export function fieldWords(value: string): string {
  const v = String(value || "");
  const codes = fieldCodes(v);
  if (!codes.length) return v;
  const tail = " " + codes.join(" ");
  if (v.endsWith(tail)) return v.slice(0, v.length - tail.length);
  // A code put in among the words (the picker's choice, a caret in the
  // middle, an older draft): out of the words, one space where it was.
  let out = v;
  for (const c of codes) {
    // "hub:k7m2" and capitals are the same code to attachedRefs.
    const rest = c.slice("file".length).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const re = new RegExp("(^|\\s)(?:file|hub)" + rest + "(?![A-Za-z0-9_])\\s?", "gi");
    out = out.replace(re, (_m, lead: string) => lead);
  }
  return out.replace(/[ \t]{2,}/g, " ").replace(/\s+$/, "");
}

/** The field's value from its words and its codes. */
export function joinField(words: string, codes: readonly string[]): string {
  return codes.length ? words + " " + codes.join(" ") : words;
}

/** Any value in the field's own shape: the codes moved to the end. */
export function fieldValue(value: string): string {
  return joinField(fieldWords(value), fieldCodes(value));
}
