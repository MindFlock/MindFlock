/** Review notes on the Diff tab — the pure half (no DOM, no fetch): the note
 * shape the server stores (backend/web/core/review_notes.py), the per-file
 * line index a note's quote is read from, where a note sits, and the words
 * the tab shows. The tab itself is components/diff/ReviewNotes.tsx. */

/** `new` = the file as the session has it; `old` = a removed line, numbered
 * as in the base; `""` = the whole file. */
export type NoteSide = "new" | "old" | "";
/** From the server: is the quoted code still on the note's lines? */
export type NoteStatus = "current" | "outdated" | "unknown";

export interface ReviewNote {
  id: string;
  file: string;
  side: NoteSide;
  start: number | null;
  end: number | null;
  quote: string[];
  text: string;
  image: string;
  base: "fork" | "head";
  created: number;
  updated: number;
  sent: number | null;
  sent_via: "send" | "pulled" | "";
  status?: NoteStatus;
}

/** Where a note is being written: a line, a range, or a whole file. */
export interface NoteTarget {
  file: string;
  side: NoteSide;
  start: number | null;
  end: number | null;
}

/** Same as the server's caps (core/review_notes.py). */
export const MAX_NOTE_TEXT = 4000;
export const MAX_NOTE_RANGE = 200;

/** One file's lines as the diff shows them, by side and line number. */
export interface LineIndex {
  new: Map<number, string>;
  old: Map<number, string>;
}

/** Index a unified diff's lines (one file's, or several: only the hunks
 * count) by side and line number. `\ No newline at end of file` and lines
 * outside a hunk are not lines of the file. */
export function indexDiffLines(content: string): LineIndex {
  const idx: LineIndex = { new: new Map(), old: new Map() };
  let oldNo = 0;
  let newNo = 0;
  let inHunk = false;
  for (const line of content.split("\n")) {
    if (line.startsWith("diff --git")) {
      inHunk = false;
      continue;
    }
    const m = line.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (m) {
      oldNo = parseInt(m[1], 10);
      newNo = parseInt(m[2], 10);
      inHunk = true;
      continue;
    }
    if (!inHunk) continue;
    const c = line[0];
    if (c === "+") idx.new.set(newNo++, line.slice(1));
    else if (c === "-") idx.old.set(oldNo++, line.slice(1));
    else if (c === " ") {
      idx.old.set(oldNo++, line.slice(1));
      idx.new.set(newNo++, line.slice(1));
    }
    // "\ No newline…", a blank trailing line: not a line of the file.
  }
  return idx;
}

/** The code on `start..end` of `side`, or an error when a line in between is
 * not in the diff (a range must stay inside one hunk). */
export function quoteFrom(
  idx: LineIndex | undefined,
  side: NoteSide,
  start: number | null,
  end: number | null
): { quote: string[] } | { error: string } {
  if (!side) return { quote: [] };
  if (!idx || start == null) return { error: "That line isn't in the diff any more — reload it." };
  const last = end ?? start;
  if (last - start + 1 > MAX_NOTE_RANGE) return { error: `A note covers at most ${MAX_NOTE_RANGE} lines.` };
  const lines = idx[side];
  const quote: string[] = [];
  for (let n = start; n <= last; n++) {
    const t = lines.get(n);
    if (t === undefined) return { error: "Pick lines inside one hunk: some of those lines aren't in the diff." };
    quote.push(t);
  }
  return { quote };
}

/** A shift-click / Shift+Enter on another line of the same file and side:
 * the range grows to take it in (either direction). Another file or side
 * starts over on that line. */
export function extendTarget(t: NoteTarget | null, file: string, side: NoteSide, line: number): NoteTarget {
  if (!t || !t.side || t.file !== file || t.side !== side || t.start == null)
    return { file, side, start: line, end: line };
  const end = t.end ?? t.start;
  return { file, side, start: Math.min(t.start, line), end: Math.max(end, line) };
}

/** "L12", "L12–14" (removed lines say so), or "whole file". */
export function noteWhere(n: { side: NoteSide; start: number | null; end: number | null }): string {
  if (!n.side || n.start == null) return "whole file";
  const end = n.end ?? n.start;
  const span = end === n.start ? `L${n.start}` : `L${n.start}–${end}`;
  return n.side === "old" ? span + " (removed)" : span;
}

/** The key a line is found by: its note slot and its jump target. */
export function lineKey(file: string, side: NoteSide, line: number | null | undefined): string {
  return file + "\u0000" + side + "\u0000" + (line ?? "");
}

/** Whether a note is drawn at its line in the diff being shown: an outdated
 * one never is (its line holds other code now — it stays in the list with its
 * quote), and an old-side note only on the base it was left on (the base's
 * line numbers differ between All changes and Uncommitted). */
export function showsInline(n: ReviewNote, base: "fork" | "head"): boolean {
  if (!n.side || n.start == null) return false;
  if (n.status === "outdated") return false;
  return n.side === "new" || n.base === base;
}

/** Notes drawn under each line, by `lineKey(file, side, end)`. */
export function inlineSlots(notes: ReviewNote[], base: "fork" | "head"): Map<string, ReviewNote[]> {
  const out = new Map<string, ReviewNote[]>();
  for (const n of notes) {
    if (!showsInline(n, base)) continue;
    const k = lineKey(n.file, n.side, n.end ?? n.start);
    const list = out.get(k);
    if (list) list.push(n);
    else out.set(k, [n]);
  }
  return out;
}

export function unsentCount(notes: ReviewNote[] | undefined): number {
  return (notes || []).filter((n) => !n.sent).length;
}

/** "Send 3 notes" / "Send 1 note". */
export function sendLabel(n: number): string {
  return `Send ${n} note${n === 1 ? "" : "s"}`;
}

/** The toast after a send: typed now, or waiting for the agent's turn to
 * end (the prompt queue), plus what stayed behind for the next press. */
export function sentToast(r: { told?: string; sent?: number; left?: number }): string {
  const n = r.sent || 0;
  const what = `${n} note${n === 1 ? "" : "s"}`;
  const head =
    r.told === "queued" ? `Queued ${what} — they reach the agent when its turn ends` : `Sent ${what} to the agent`;
  return head + (r.left ? ` · ${r.left} more didn't fit — send again for them` : "");
}

/** A note's state in words: unsent, outdated, sent / taken by the agent. */
export function noteState(n: ReviewNote, now: number = Date.now() / 1000): string {
  const bits: string[] = [];
  if (n.status === "outdated") bits.push("outdated");
  if (n.sent) bits.push((n.sent_via === "pulled" ? "taken by the agent " : "sent ") + ago(now - n.sent));
  return bits.join(" · ");
}

function ago(s: number): string {
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

/** Line numbers for the unified view's lines (what `unifiedBody` returns):
 * an added line has its new number, a removed one its old number, a context
 * line both; hunk headers, file headers and "\ No newline…" have none. */
export function numberUnified(lines: Array<{ kind: string; text: string }>): Array<{ old: number | null; new: number | null }> {
  let oldNo = 0;
  let newNo = 0;
  let inHunk = false;
  return lines.map((l) => {
    if (l.kind === "hunk") {
      const m = l.text.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
      if (m) {
        oldNo = parseInt(m[1], 10);
        newNo = parseInt(m[2], 10);
        inHunk = true;
      }
      return { old: null, new: null };
    }
    if (l.text.startsWith("diff --git")) inHunk = false;
    if (!inHunk) return { old: null, new: null };
    if (l.kind === "add") return { old: null, new: newNo++ };
    if (l.kind === "del") return { old: oldNo++, new: null };
    if (l.kind === "ctx" && l.text.startsWith(" ")) return { old: oldNo++, new: newNo++ };
    return { old: null, new: null };
  });
}
