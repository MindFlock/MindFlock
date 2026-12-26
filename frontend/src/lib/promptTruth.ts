/** Button words that say what a prompt's answer really does (the server's
 * twin: backend/web/core/prompt_truth.py; tests/unit/test_card_words_match.py
 * holds every recorded prompt to them).
 *
 *  - A folder-trust gate: its Yes lasts ("Trust this folder", not "just this
 *    once"), and a No that quits the agent is "Quit", with no note (nobody
 *    would read it).
 *  - A standing approval that lasts only the session is "Allow for this
 *    session", not "Allow always".
 *
 * Each effect line ends by quoting the prompt's own option. */

import type { DialogOption } from "../api/types";

const TRUST = /\btrust\b/i;
const QUITS = /\b(exit|quit|close|leave)\b/i;
const SESSION = /\b(?:this|the current) (?:session|conversation)\b/i;

/** "Answers “2. Yes, and don't ask again”". */
export function quoteOption(o: Pick<DialogOption, "key" | "label"> | null | undefined): string {
  if (!o) return "";
  const label = String(o.label || "").replace(/\s+/g, " ").trim();
  return "Answers “" + (/^\d+$/.test(o.key) ? o.key + ". " + label : label) + "”";
}

/** A folder-trust gate: its question or its Yes speaks of trust. */
export function isTrustPrompt(question: string, yes: Pick<DialogOption, "label"> | null | undefined): boolean {
  return TRUST.test(question || "") || TRUST.test(yes?.label || "");
}

/** The trust gate's two buttons: `quits` when its No ends the agent. */
export function trustWords(yes: DialogOption, no: DialogOption): { yes: [string, string]; no: [string, string]; quits: boolean } {
  const y: [string, string] = ["Trust this folder", "It works in this folder and won't ask about it again. " + quoteOption(yes)];
  if (QUITS.test(no.label || "")) return { yes: y, no: ["Quit", "The agent quits. The session and its work stay. " + quoteOption(no)], quits: true };
  return { yes: y, no: ["Don't trust it…", "It does not work here and reads your note. " + quoteOption(no)], quits: false };
}

/** A No that ends the agent ("No, exit", "Quit"). */
export function noQuits(o: Pick<DialogOption, "label"> | null | undefined): boolean {
  return QUITS.test(o?.label || "");
}

/** A standing approval that lasts only this session ("allow all edits
 * during this session", "always allow in this conversation"). */
export function isSessionGrant(o: Pick<DialogOption, "label"> | null | undefined): boolean {
  return SESSION.test(o?.label || "");
}

/** A standing approval's button: how long it lasts, in its own words. */
export function alwaysWords(o: DialogOption): [string, string] {
  return SESSION.test(o.label || "")
    ? ["Allow for this session", "It won't ask for this again this session. " + quoteOption(o)]
    : ["Allow always", "It won't ask for this again. " + quoteOption(o)];
}
