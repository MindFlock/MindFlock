/** The top box's Dispatch side, pure (SPEC §5.6, §8.3): split what was
 * written into thoughts and say where each one will go before it goes.
 *
 * Until the dispatch engine lands (T-139: one model call, `POST
 * /api/dispatch`), the split is its deterministic fallback, done here:
 *
 *   1. a sentence or a line is one thought;
 *   2. a session named in it ("tell api-auth to …", "api-auth: …") takes it;
 *   3. "eventually / someday / maybe" makes it an idea, "every Friday
 *      morning" or "tonight" a schedule (checked before any word overlap);
 *   4. the rest goes to the router (`POST /api/router/route`: names, the
 *      small model, then the task's words): a sure session takes it, nothing
 *      running fits → a new session, an unsure pick is HELD with its two best
 *      places as buttons.
 *
 * Nothing here fetches; `placeFromPick` turns the router's answer into a
 * place. */

import { bareTitle } from "./placeChoice";
import { namesLine, whyLine, type RoutePick } from "./placer";
import { scheduleBody, scheduleFromText, scheduleWords, type ScheduleBody, type ScheduleFields } from "../work/quickSchedule";

// --------------------------------------------------------------------------- //
// Splitting
// --------------------------------------------------------------------------- //

/** The thoughts in `text`: one per sentence or line, a leading "and" or
 * "also" taken off. Empty pieces are dropped. */
export function splitThoughts(text: string): string[] {
  return String(text || "")
    .split(/(?<=[.!?])\s+|\n+/)
    .map((t) => t.trim().replace(/^(?:and|also|plus)\s+/i, ""))
    .map((t) => t.trim())
    .filter((t) => /[A-Za-z0-9]/.test(t));
}

/** "the csv export…" → "The csv export…": a thought as a row quotes it. */
export function tidyThought(t: string): string {
  const s = t.trim();
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

// --------------------------------------------------------------------------- //
// Places
// --------------------------------------------------------------------------- //

export type ScheduleSpec = ScheduleBody;

/** `wire`: the place exactly as the server gave it (POST
 * /api/dispatch/preview): sent back as it is, so Enter sends what the line
 * showed. */
export type Place =
  /** `also`: the other sessions named with it ("@a @b pull main"): each
   * gets the same words. `answer`: it answers the session's question
   * (`choice`: the menu option it picks); `deny`: it answers No to its
   * permission, with the words as the why; `wait`: it waits behind its
   * turn or question. */
  | { kind: "session"; title: string; how: string; why: string; confidence: string; also?: string[]; answer?: boolean; choice?: string; deny?: boolean; wait?: string; computer?: string; whenBack?: boolean; wire?: Record<string, unknown> }
  /** `computer`: where it runs when that needs saying ("ML-Rig-2023",
   * "this computer"); `whenBack`: kept until that computer answers. */
  | { kind: "new"; repoPath?: string; repoName?: string; computer?: string; whenBack?: boolean; why: string; wire?: Record<string, unknown> }
  | { kind: "idea"; why: string; wire?: Record<string, unknown> }
  | { kind: "schedule"; when: string; schedule: ScheduleSpec; prompt: string; why: string; repoPath?: string; repoName?: string; wire?: Record<string, unknown> }
  /** "remind me …": the person's own list, with its date (`when`, "" for none). */
  | { kind: "remind"; when: string; why: string; wire?: Record<string, unknown> };

/** One thought and where it goes. `to` null = held until you pick a place
 * (`choices` holds the two best). `text` is what is sent (the addressing
 * words taken off). */
export type Piece = {
  /** The thought as written. */
  quote: string;
  /** What reaches its place. */
  text: string;
  to: Place | null;
  /** Why it is held (when `to` is null). */
  why: string;
  choices: Place[];
  /** The server's kind for a held piece (brief w130): a command for
   * MindFlock, a question about MindFlock (Ask how something works leads),
   * or about a session (`look`: open it). */
  ask?: "command" | "help" | "status" | "needs_you";
  look?: string;
  /** Where in `look` it opens: "what did X change" and "ship X" its Diff,
   * "yes to X" the question it waits on. */
  lookTab?: "diff" | "question" | "ship";
  /** A command's verb and session, as the server read them. */
  command?: { verb: string; title?: string; to?: string; all?: boolean; back?: boolean };
  /** A command said with a time ("pause X at 6pm"): Enter never does it now. */
  timed?: boolean;
  /** A held question: Ask how something works is offered too. */
  offerHelp?: boolean;
  /** Which computer it goes to, when the words said one or the place
   * picker did (the server's `where`). */
  where?: { key: string; label: string; here: boolean };
  /** Held, and Enter takes its first place, a new session (the server's
   * `enter_first`: a task of its own a moment after a send started a
   * session). The top box says both places before Enter. */
  enterFirst?: boolean;
};

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The session a thought names as a whole word, and the thought with the
 * addressing ("tell api-auth to", "api-auth:", "@api-auth") taken off. */
export function namedSession(thought: string, names: readonly string[]): { title: string; text: string } | null {
  const t = thought.trim();
  // Longest names first, so "api-auth-v2" wins over "api-auth".
  for (const name of [...names].filter(Boolean).sort((a, b) => b.length - a.length)) {
    const n = esc(name);
    const word = new RegExp("(^|[^A-Za-z0-9_-])@?" + n + "(?![A-Za-z0-9_-])", "i");
    if (!word.test(t)) continue;
    const lead = new RegExp("^(?:(?:please\\s+)?(?:tell|ask|have)\\s+@?" + n + "\\s+(?:to\\s+)?|@?" + n + "\\s*[:,]\\s*)", "i");
    const body = t.replace(lead, "").trim();
    return { title: name, text: body ? tidyThought(body) : t };
  }
  return null;
}

/** The sessions named at the very front, "@a @b pull main" → [a, b] and
 * "Pull main"; null unless two or more names lead and every one matches. */
export function leadingNames(thought: string, names: readonly string[]): { titles: string[]; text: string } | null {
  const lower = new Map(names.filter(Boolean).map((n) => [n.toLowerCase(), n]));
  const titles: string[] = [];
  let rest = thought.trim();
  for (let m = /^@([A-Za-z0-9_.-]+)[\s,]*/.exec(rest); m; m = /^@([A-Za-z0-9_.-]+)[\s,]*/.exec(rest)) {
    const hit = lower.get(m[1].toLowerCase());
    if (!hit) return null;
    if (!titles.includes(hit)) titles.push(hit);
    rest = rest.slice(m[0].length);
  }
  if (titles.length < 2 || !rest.trim()) return null;
  return { titles, text: tidyThought(rest) };
}

/** A thought that starts by naming a session with "@": "@zebra fix the
 * header" → zebra and "Fix the header" (the server's `_AT_RE`). */
export function atName(thought: string): { name: string; body: string } | null {
  const m = /^@([^\s:,]+)[\s:,]+(\S[\s\S]*)$/.exec(String(thought || "").trim());
  return m ? { name: m[1], body: tidyThought(m[2]) } : null;
}

/** The "@name" a thought starts with when no session has that name: not a
 * name of `names` (case ignored, nor a name the thought holds) and not one
 * the server matched as a near miss (`matchedBy` "name", "@dark-mood" for
 * dark-mode). null: no "@name", or it is a session (newcomer judge 4,
 * finding 4). */
export function unknownAtName(thought: string, names: readonly string[], matchedBy: string | null | undefined): { name: string; body: string } | null {
  const at = atName(thought);
  if (!at) return null;
  if (matchedBy === "name") return null;
  const lower = at.name.toLowerCase();
  if (names.some((n) => n.toLowerCase() === lower)) return null;
  if (leadingNames(thought, names) || namedSession(thought, names)) return null;
  return at;
}

/** A thought whose "@name" is no session, held as the server holds it:
 * "No session called zebra", a session (the router's first choice) and a
 * new session as its two places. */
export function heldForName(thought: string, at: { name: string; body: string }, session?: string | null): Piece {
  const choices: Place[] = [
    ...(session ? [{ kind: "session", title: session, how: "picked", why: "You picked it", confidence: "" } as Place] : []),
    { kind: "new", why: "You picked it" },
  ];
  return { quote: tidyThought(thought), text: at.body, to: null, why: noSessionCalled(at.name), choices };
}

/** What the top box says over the sessions to pick from. */
export function noSessionCalled(name: string): string {
  return "No session called " + name;
}

/** A reply to a session that asks ("yes", "no, don't add redis", "nope"):
 * the server's `prompt_router._REPLY_RE`. */
export function isReply(text: string): boolean {
  return /^\s*(?:yes|yeah|yep|yup|no|nope|nah|don['\u2019]?t|do not)\b/i.test(String(text || ""));
}

/** "eventually", "someday", "one day", "maybe": an idea for later. */
export function isIdeaCue(thought: string): boolean {
  // "later: …", "for later: …", "later, …", "save it for later": the
  // server's prompt_router._IDEA_RE (judge 10 daily 3).
  return (
    /\b(eventually|someday|some day|one day|maybe|at some point)\b/i.test(thought) ||
    /^\s*(?:idea|(?:for\s+)?later)\s*[:,\u2013\u2014-]/i.test(thought) ||
    /\bsave (?:it |this |that )?for later\b/i.test(thought)
  );
}

/** A schedule in the thought ("every Friday morning", "every weekday at 8",
 * "every night", "tonight", "tomorrow morning"), with its words and the task
 * without the cue; null when it names none. A time alone ("at 9") sets the
 * quick schedule's time but never sends a task to a schedule. One parser
 * with the work box and New (work/quickSchedule), and the server's
 * `prompt_router.schedule_cue` reads the same words. */
export function scheduleCue(thought: string, now: Date = new Date()): { when: string; schedule: ScheduleSpec; prompt: string; fields: ScheduleFields } | null {
  const cue = scheduleFromText(thought, now);
  if (!cue || cue.kind === "time") return null;
  return { when: scheduleWords(cue.fields, { now }), schedule: scheduleBody(cue.fields), prompt: cue.prompt, fields: cue.fields };
}

/** The place a thought takes before the router is asked: a named session,
 * an idea, a schedule; null = ask the router. Names first (T-139's order). */
export function placeByCue(thought: string, names: readonly string[]): Piece | null {
  const quote = tidyThought(thought);
  const several = leadingNames(thought, names);
  if (several) {
    const [title, ...also] = several.titles;
    return { quote, text: several.text, to: { kind: "session", title, also, how: "name", why: "You named them", confidence: "high" }, why: "", choices: [] };
  }
  const named = namedSession(thought, names);
  if (named) return { quote, text: named.text, to: { kind: "session", title: named.title, how: "name", why: "You named it", confidence: "high" }, why: "", choices: [] };
  const sched = scheduleCue(thought);
  if (sched) return { quote, text: sched.prompt, to: { kind: "schedule", when: sched.when, schedule: sched.schedule, prompt: sched.prompt, why: "It says when" }, why: "", choices: [] };
  if (isIdeaCue(thought)) return { quote, text: quote, to: { kind: "idea", why: "It reads like an idea for later" }, why: "", choices: [] };
  return null;
}

/** The router's answer as a place. A sure session takes it; nothing running
 * that fits starts a new session; an unsure pick is held with its two best
 * places (the likeliest session, then the next one or a new session). */
export function placeFromPick(thought: string, pick: RoutePick): Piece {
  const quote = tidyThought(thought);
  const text = pick.text && pick.text !== thought ? tidyThought(pick.text) : quote;
  const newPlace: Place = { kind: "new", repoPath: pick.repo?.path || undefined, repoName: pick.repo?.name || undefined, why: "No session is on this" };
  const why = whyLine({ how: pick.how, reason: pick.reason }) || pick.reason;
  const target = pick.target || (pick.targets.length ? pick.targets[0] : null);
  if (target && pick.confidence === "high") {
    const also = pick.targets.filter((t) => t !== target);
    return { quote, text, to: { kind: "session", title: target, ...(also.length ? { also } : {}), how: pick.how, why, confidence: "high" }, why: "", choices: [] };
  }
  if (!target && pick.new) return { quote, text, to: newPlace, why: "", choices: [] };
  // Shared words with a session that waits on you or is mid-turn (judge 5
  // daily 2): a new session, that session offered as the other place.
  if (target && pick.new)
    return { quote, text, to: { ...newPlace, why: pick.reason || newPlace.why }, why: "", choices: [{ kind: "session", title: target, how: "picked", why: "You picked it", confidence: "" }] };
  const sessions = [...(target ? [target] : []), ...pick.choices].filter((t, i, a) => t && a.indexOf(t) === i);
  const choices: Place[] = sessions
    .slice(0, 2)
    .map((t): Place => ({ kind: "session", title: t, how: "picked", why: "You picked it", confidence: "" }));
  if (choices.length < 2) choices.push(newPlace);
  if (choices.length < 2) choices.push({ kind: "idea", why: "You picked it" });
  return { quote, text, to: null, why: pick.reason || "Not sure where this goes", choices };
}

/** A piece still without an answer when Enter is pressed: held, with a new
 * session and an idea as its two places. */
export function heldAsIs(p: Piece): Piece {
  if (p.to || p.choices.length) return p;
  return { ...p, why: "Not sure where this goes", choices: [{ kind: "new", why: "No session is on this" }, { kind: "idea", why: "You picked it" }] };
}

/** A piece the router has not answered yet: held, no buttons, until it does. */
export function waitingPiece(thought: string): Piece {
  const quote = tidyThought(thought);
  return { quote, text: quote, to: null, why: "Looking for its place…", choices: [] };
}

// --------------------------------------------------------------------------- //
// Words
// --------------------------------------------------------------------------- //

/** "csv-export", "New session · in acme-api", "Saved as an idea",
 * "Scheduled · Fridays at 9:00": where a place is, as a row says it. */
export function placeWords(p: Place): string {
  if (p.kind === "session") return namesLine([p.title, ...(p.also || [])].map(bareTitle)) + onWords(p);
  if (p.kind === "new") return "New session" + onWords(p) + (p.repoName ? " · in " + p.repoName : "");
  if (p.kind === "idea") return "Saved as an idea";
  if (p.kind === "remind") return "Your list · remind you " + (p.when ? p.when.replace(/^Once /, "") : "with no date");
  return "Scheduled · " + p.when + (p.repoName ? " · in " + p.repoName : "");
}

/** What a session place does there, after its name: "as its answer",
 * "answers No with your words", "after its turn"; "" for a plain send. */
export function sessionHow(p: Place): string {
  if (p.kind !== "session") return "";
  if (p.deny) return p.wire?.note ? "answers No, with your words" : "answers No";
  if (p.choice) return "as its answer: " + p.choice;
  if (p.answer) return "as its answer";
  if (p.wait === "question") return "after its question";
  if (p.wait === "turn") return "after its turn";
  return "";
}

/** A held piece's button: "Send to api-auth", "New session", "Save as an idea". */
export function choiceWords(p: Place): string {
  if (p.kind === "session" && p.whenBack) return "Send when " + p.computer + " is back";
  if (p.kind === "new" && p.whenBack) return "Start on " + p.computer + " when it is back";
  if (p.kind === "session") return "Send to " + bareTitle(p.title) + onWords(p);
  if (p.kind === "new") return "New session" + onWords(p) + (p.repoName && p.computer ? " · in " + p.repoName : "");
  if (p.kind === "idea") return "Save as an idea";
  if (p.kind === "remind") return "Add to your list" + (p.when ? " · " + p.when.replace(/^Once /, "") : "");
  return "Schedule it · " + p.when;
}

/** " on ML-Rig-2023", " on this computer", or "": where a place runs. */
function onWords(p: { computer?: string }): string {
  return p.computer ? " on " + p.computer : "";
}

/** "Send it" / "Send all 6 thoughts": the Dispatch row's words. */
export function sendAllWords(n: number): string {
  return n <= 1 ? "Send it" : `Send all ${n} thoughts`;
}
