/** One click copies a whole blockquote out of a Claude Code pane.
 *
 * Claude Code draws a markdown blockquote as rows with a bar in front ("▎ "),
 * wrapped at the pane's width, so getting it out as prose meant dragging over
 * every row exactly. The pane makes each row's bar a link instead (see
 * terminals.ts): clicking it finds the whole block here and copies it through
 * {@link cleanClaudeSelection}, which drops the bars and rejoins the wraps.
 *
 * Pure: the caller hands over a way to read buffer rows, so this is tested
 * without an xterm. */

import { cleanClaudeSelection, quoteBarCol } from "./claudeCopy";

export interface QuoteBlock {
  /** First and last buffer row of the block (inclusive). */
  start: number;
  end: number;
  /** The block's rows, as drawn. */
  rows: string[];
  /** The block touches the first or last row handed in (the pane: its
   * screen's edge): more of it may lie past there, out of reach. */
  cut: boolean;
}

/**
 * The quote block that buffer row ``y`` belongs to, or null when ``y`` is not
 * a quote row. A block is the contiguous run of quote rows with the bar in the
 * same column; a single empty row between two of them (a paragraph break drawn
 * without a bar) stays inside it.
 *
 * @param getLine  buffer row ``i`` as text (undefined past the end)
 * @param length   how many rows the buffer holds
 */
export function findQuoteBlock(
  getLine: (i: number) => string | undefined,
  length: number,
  y: number
): QuoteBlock | null {
  const text = (i: number) => (i >= 0 && i < length ? getLine(i) ?? "" : "");
  const bar = quoteBarCol(text(y));
  if (bar < 0) return null;
  const inside = (i: number) => i >= 0 && i < length && quoteBarCol(text(i)) === bar;
  const step = (from: number, dir: 1 | -1) => {
    let at = from;
    for (;;) {
      if (inside(at + dir)) at += dir;
      else if (!text(at + dir).trim() && inside(at + 2 * dir)) at += 2 * dir;
      else return at;
    }
  };
  const start = step(y, -1);
  const end = step(y, 1);
  const rows: string[] = [];
  for (let i = start; i <= end; i++) rows.push(text(i));
  return { start, end, rows, cut: start === 0 || end === length - 1 };
}

/** The block as clean prose: no bars, one line per paragraph or list item,
 * paragraphs separated by an empty line. ``cols``: the pane's width. */
export function quoteBlockText(block: QuoteBlock, cols: number): string {
  return cleanClaudeSelection(block.rows.join("\n"), cols)
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** Text compared loosely: Claude Code draws **bold**, `code` and _emphasis_
 * without their marks, and the source may wrap where the screen doesn't. */
function loose(s: string): string {
  return s.replace(/[*_`]/g, "").replace(/\s+/g, " ").trim();
}

/** A markdown blockquote's lines (">" already dropped) as prose: soft-wrapped
 * lines joined, a list item on its own line, paragraphs apart. */
function quoteProse(lines: string[]): string {
  const out: string[] = [];
  let para = "";
  const flush = () => {
    if (para) out.push(para);
    para = "";
  };
  for (const raw of lines) {
    const line = raw.replace(/\*\*|__|`/g, "").replace(/\s+$/, "");
    if (!line.trim()) {
      flush();
      if (out.length && out[out.length - 1] !== "") out.push("");
      continue;
    }
    if (/^\s*(?:[-*+•]|\d{1,3}[.)])\s+/.test(line)) {
      flush();
      para = line.trimStart();
    } else para = para ? para + " " + line.trim() : line.trim();
  }
  flush();
  return out.join("\n").trim();
}

/**
 * The whole quote a partly visible block belongs to, read from the session's
 * markdown transcript (what GET /api/instances/{title}/history serves for
 * Claude Code): the latest blockquote whose text contains what the pane
 * still shows. Null when none does (no transcript, or the text differs).
 *
 * The pane only holds the screen — Claude Code runs on tmux's alternate
 * screen, so a quote scrolled off it is gone from the terminal — but the
 * transcript has every word of it.
 */
export function quoteFromTranscript(transcript: string, visible: string): string | null {
  const want = loose(visible);
  if (!want) return null;
  const quotes: string[][] = [];
  let cur: string[] | null = null;
  for (const line of transcript.replace(/\r/g, "").split("\n")) {
    const m = /^\s{0,3}>\s?(.*)$/.exec(line);
    if (m) (cur ||= []).push(m[1]);
    else if (cur) {
      quotes.push(cur);
      cur = null;
    }
  }
  if (cur) quotes.push(cur);
  for (let i = quotes.length - 1; i >= 0; i--) {
    if (loose(quotes[i].join(" ")).includes(want)) return quoteProse(quotes[i]);
  }
  return null;
}
