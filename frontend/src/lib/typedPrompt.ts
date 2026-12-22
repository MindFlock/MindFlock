/** A prompt typed straight into the agent's terminal: the row says "Working"
 * at the Enter.
 *
 * The terminal itself shows the agent starting within a frame or two, but the
 * sidebar row and the pane's chip waited for the server to notice (3.2 s at
 * the median, measured from the Enter with 10 prompts). The composer's Send
 * already holds the row "working" at the click (queries.holdWorking); this
 * does the same for a line the person typed themselves.
 *
 * The page does not see the agent's input box, only the keys. So it keeps
 * the least it needs per session: whether the line since the last Enter has
 * text, and whether it starts with "/" (a command of the CLI's own, which is
 * not a turn). An Enter on an empty line, a menu's Enter, Ctrl+C, Ctrl+U and
 * Escape say nothing. `holdWorking` itself only acts on an idle, running row
 * and lets go after a few seconds if the server never agrees. */
import { holdWorking } from "../state/queries";

export interface TypedLine {
  /** Printable text typed since the last Enter or clear. */
  text: boolean;
  /** The line's first printable character was "/". */
  slash: boolean;
}

export const EMPTY_LINE: TypedLine = { text: false, slash: false };

/** One chunk of keys from the terminal: the line state after it, and whether
 * it sent a prompt (an Enter ending a line with text that is not a command). */
export function typedStep(line: TypedLine, data: string): { line: TypedLine; sent: boolean } {
  let { text, slash } = line;
  let sent = false;
  // An escape sequence (arrows, a bracketed paste's markers, a bare Escape)
  // is not text. A bare Escape clears the agent's box.
  if (data === "\x1b") return { line: EMPTY_LINE, sent: false };
  const plain = data.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bO.|\x1b./g, "");
  for (const ch of plain) {
    if (ch === "\r" || ch === "\n") {
      // A pasted block's newlines stay in the box; only a typed Enter (the
      // chunk is that one key) sends.
      if (plain.length === 1) {
        if (text && !slash) sent = true;
        text = false;
        slash = false;
      }
    } else if (ch === "\x03" || ch === "\x15") {
      text = false;
      slash = false;
    } else if (ch >= " " && ch !== "\x7f") {
      if (!text) slash = ch === "/";
      text = true;
    }
  }
  return { line: { text, slash }, sent };
}

const lines = new Map<string, TypedLine>();

/** Keys the person typed into `title`'s agent terminal. */
export function noteTyped(title: string, data: string): void {
  const r = typedStep(lines.get(title) || EMPTY_LINE, data);
  if (r.line.text) lines.set(title, r.line);
  else lines.delete(title);
  if (r.sent) holdWorking(title);
}
