/** Words in the top box that are a command or a setting MindFlock has
 * (judge 4 daily 7): "switch to light", "move billing-export to mac-mini",
 * "go to routes". Those are the Enter row ("Best match"); sending the words
 * to an agent stays one row down, so nothing is lost.
 *
 * Strict on purpose, so an ordinary task is never taken: the WHOLE text has
 * to be the phrase (a polite "please" / "can you" in front and "please" at
 * the end are all it allows), and a move needs a session's name AND one of
 * your computers' names exactly. "Switch the invoice pdf to dark mode" or
 * "move the auth code to a new module" are tasks, and still go. The list of
 * task sentences that must still be sent is in __tests__/boxCommands.test.ts. */

/** What the Enter row does. */
export type BoxCommand =
  | { kind: "theme"; light: boolean }
  | { kind: "move"; title: string; name: string; device: string; computer: string }
  | { kind: "action"; label: string };

const POLITE = String.raw`(?:(?:please|pls|can you|could you|would you|ok(?:ay)?|now)[,\s]+)*`;
const END = String.raw`(?:[,\s]+please)?\s*[.!]?`;

/** "switch to light", "change the theme to dark", "light mode", "go dark". */
const THEME_RE = new RegExp(
  "^" +
    POLITE +
    String.raw`(?:(?:switch|change|set|turn|flip|put)(?:\s+(?:the\s+)?(?:app|theme|appearance|screen|mindflock|colou?rs?|ui))?\s+(?:to|into)\s+(?:the\s+)?|go\s+)?` +
    String.raw`(light|dark)(\s+(?:mode|theme|colou?rs?))?` +
    END +
    "$",
  "i"
);

/** "move billing-export to mac-mini", "move @api-auth over to the work-pc". */
const MOVE_RE = new RegExp("^" + POLITE + String.raw`move\s+@?(\S+)\s+(?:over\s+)?to\s+(?:the\s+)?(.+?)(?:\s+(?:computer|machine))?` + END + "$", "i");

const norm = (s: string) =>
  String(s || "")
    .trim()
    .toLowerCase()
    .replace(/[.!…]+$/, "")
    .replace(/\s+/g, " ");

/** A computer's names as people say them: its key, and its host without
 * ".local" ("ethans-mac-mini.local" → "ethans-mac-mini"). */
function computerNames(c: { device: string; host?: string }): string[] {
  return [c.device, c.host || "", (c.host || "").replace(/\.local$/i, "")].map(norm).filter(Boolean);
}

export interface CommandCtx {
  /** The sessions (their name as the list shows it, and their title). */
  sessions: readonly { name: string; title: string }[];
  /** Your other computers (GET /api/devices). */
  computers: readonly { device: string; host?: string }[];
  /** The commands the top box lists (their label), outward ones left out. */
  actions?: readonly { label: string; outward?: boolean }[];
}

/** The command the whole text is, or null (then it is sent as before). */
export function commandFor(text: string, ctx: CommandCtx): BoxCommand | null {
  const t = String(text || "").trim();
  if (!t || t.includes("\n") || t.length > 80) return null;
  const theme = THEME_RE.exec(t);
  // A bare "light" or "dark" is a search; a verb or "mode" makes it a switch.
  if (theme && (theme[2] || !/^(light|dark)$/i.test(t.replace(/[.!]$/, "")))) return { kind: "theme", light: theme[1].toLowerCase() === "light" };
  const move = MOVE_RE.exec(t);
  if (move) {
    const who = norm(move[1]);
    const where = norm(move[2]);
    const s = ctx.sessions.find((r) => norm(r.name) === who || norm(r.title) === who);
    const c = ctx.computers.find((d) => computerNames(d).includes(where));
    if (s && c) return { kind: "move", title: s.title, name: s.name, device: c.device, computer: c.device };
  }
  const said = norm(t.replace(new RegExp("^" + POLITE, "i"), ""));
  const a = (ctx.actions || []).find((x) => !x.outward && norm(x.label) === said);
  if (a) return { kind: "action", label: a.label };
  return null;
}

/** The Enter row's words. */
export function commandWords(c: BoxCommand, lightNow: boolean): { label: string; sub: string } {
  if (c.kind === "theme") {
    const word = c.light ? "light" : "dark";
    return { label: "Switch to " + word, sub: (c.light === lightNow ? "It is " + word + " already · " : "") + "Settings › Appearance" };
  }
  if (c.kind === "move") return { label: "Move " + c.name + " to " + c.computer, sub: "At its next pause, with its branch and changes" };
  return { label: c.label, sub: "A command" };
}
