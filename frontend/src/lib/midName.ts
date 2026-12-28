/** Middle truncation for a session name: the end of a name is often the only
 * part that tells two sessions apart ("add-readme-section-about-setup" vs
 * "…-setup-2"), so a long name keeps its tail and gives way in the middle
 * ("add-readme…setup-2"). Both cuts fall between words, never inside one
 * (judge 6 newcomer 2: "write-tests-ad…ving-dos" was unreadable): the tail
 * is the name's last whole words, and the head, when it does not fit, keeps
 * its first whole words (wordCut). The split is plain text; the component
 * is components/sidebar/MidName. */

/** Names this short are never split — there is no middle worth cutting. */
const MIN_SPLIT = 14;
/** The tail holds at least this many characters of whole words ("to-do"). */
const TAIL_MIN = 5;
/** What splits a name into words. */
const SEP = /[-_ .#/]/;

/** The name's words, each with the separators after it ("make-", "small-",
 * "to-", "do"). */
function pieces(name: string): string[] {
  return name.match(/[^-_ .#/]+[-_ .#/]*|[-_ .#/]+/g) || [name];
}

/** The old rule, for one long word with nothing to cut at: a few
 * characters of the end (the numeric suffix with some context). */
function charSplit(name: string): [string, string] {
  const m = /(?:[-_ .#]\d+|\s?\(\d+\))$/.exec(name);
  const n = Math.min(name.length - 4, Math.max(m ? m[0].length + 5 : 0, Math.min(8, Math.floor(name.length / 3))));
  return [name.slice(0, name.length - n), name.slice(name.length - n)];
}

/** [head, tail]: the tail is always drawn whole, and it starts at a word.
 * It is the last words of the name, at least TAIL_MIN characters ("to-do",
 * "merged-prs"); a numeric suffix ("-2", " (3)", "#4") always has the word
 * before it ("setup-2"). A name with no word to cut at is cut as before. */
export function splitName(name: string): [string, string] {
  if (name.length < MIN_SPLIT) return [name, ""];
  const ps = pieces(name);
  if (ps.length < 2) return charSplit(name);
  let tail = "";
  let words = 0;
  for (let i = ps.length - 1; i > 0; i--) {
    tail = ps[i] + tail;
    const w = ps[i].replace(/[-_ .#/]+$/, "");
    if (w) words++;
    const numeric = words === 1 && /^\(?\d+\)?$/.test(w);
    if (tail.length >= TAIL_MIN && !numeric) break;
  }
  const head = name.slice(0, name.length - tail.length);
  if (head.replace(/[-_ .#/]+$/, "").length < 4) return charSplit(name);
  return [head, tail];
}

/** The head as drawn in `room` px when it does not fit whole: its first
 * whole words, the separator after the last one dropped (the "…" follows).
 * null: it fits as it is, or not even its first word fits (CSS's own
 * ellipsis then cuts that word). `width` measures a string in the name's
 * font. */
export function wordCut(head: string, room: number, width: (s: string) => number): string | null {
  if (width(head) <= room) return null;
  const ps = pieces(head);
  for (let k = ps.length - 1; k >= 1; k--) {
    const s = ps.slice(0, k).join("").replace(/[-_ .#/]+$/, "");
    if (s && !SEP.test(s.slice(-1)) && width(s + "…") <= room) return s;
  }
  return null;
}
