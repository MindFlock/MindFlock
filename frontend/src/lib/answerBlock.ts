/** The one answer block's model (backend core/answer_block.py): a prompt an
 * agent waits on, as everything a person needs to answer it without going
 * to the session. The server builds it; every reader draws it — the web's
 * AnswerBlock (Needs you, the tile, the corner card, the bell, Home) and
 * the phone's cards. This file holds its type, a checked reading of what
 * the server sent, and the pure rules the block runs on. */

export type AnswerShape = "permission" | "edit" | "question" | "plan" | "trust" | "text" | "unread";

export interface AnswerRow {
  /** The number the terminal shows ("1"). */
  n: string;
  key: string;
  keys: string[];
  /** The terminal's own words, whole. */
  label: string;
  /** What it does or allows, plainly ("" a choice with no description). */
  says: string;
  kind: "yes" | "always" | "no" | "choice" | "text" | "chat" | "submit" | "cancel" | string;
  /** "why": a No that takes words, its box right there; "text": "Type
   * something else", a field in place. */
  field: "why" | "text" | null;
  /** A box to tick (a question with several answers), else null. */
  checked: boolean | null;
  /** The agent's own pick (it marked it "Recommended"): the card says so. */
  pick?: boolean;
}

export interface AnswerModel {
  shape: AnswerShape;
  title: string;
  what: { command?: string; tool?: string; detail?: string; file?: string; created?: boolean; folder?: string; plan?: string; plan_title?: string };
  why: string;
  where: string;
  risk: string;
  /** How its Yes may be pressed by key (answer_block.key_rule): "" a plain
   * key, "outward" Shift with the key, "careful" no key at all. */
  care: "" | "outward" | "careful";
  steps: { at: number; of: number; labels: string[]; review: boolean } | null;
  multi: boolean;
  button: string | null;
  review: Array<{ question: string; answer: string }>;
  reply: boolean;
  answers: AnswerRow[];
  /** Other sessions asking the very same command (their cards' ids). */
  also: Array<{ title: string; id: string }>;
}

const SHAPES: ReadonlySet<string> = new Set(["permission", "edit", "question", "plan", "trust", "text", "unread"]);
const str = (v: unknown) => (typeof v === "string" ? v : v == null ? "" : String(v));
const obj = (v: unknown): Record<string, unknown> => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {});

/** The server's model, checked: null when it is not one. */
export function normAnswer(v: unknown): AnswerModel | null {
  const o = obj(v);
  const shape = str(o.shape);
  if (!SHAPES.has(shape)) return null;
  const w = obj(o.what);
  const what: AnswerModel["what"] = {};
  for (const k of ["command", "tool", "detail", "file", "folder", "plan", "plan_title"] as const) if (str(w[k])) what[k] = str(w[k]);
  if (typeof w.created === "boolean") what.created = w.created;
  const st = obj(o.steps);
  const steps =
    typeof st.at === "number" && typeof st.of === "number"
      ? { at: st.at, of: st.of, labels: Array.isArray(st.labels) ? st.labels.map(str) : [], review: st.review === true }
      : null;
  const answers: AnswerRow[] = (Array.isArray(o.answers) ? o.answers : []).map((raw) => {
    const a = obj(raw);
    const field = a.field === "why" || a.field === "text" ? a.field : null;
    return {
      n: str(a.n),
      key: str(a.key),
      keys: Array.isArray(a.keys) && a.keys.length ? a.keys.map(str) : [str(a.key)],
      label: str(a.label),
      says: str(a.says),
      kind: str(a.kind),
      field,
      checked: typeof a.checked === "boolean" ? a.checked : null,
      pick: a.pick === true,
    };
  });
  return {
    shape: shape as AnswerShape,
    title: str(o.title),
    what,
    why: str(o.why),
    where: str(o.where),
    risk: str(o.risk),
    care: o.care === "outward" || o.care === "careful" ? o.care : "",
    steps,
    multi: o.multi === true,
    button: str(o.button) || null,
    review: (Array.isArray(o.review) ? o.review : []).map((r) => ({ question: str(obj(r).question), answer: str(obj(r).answer) })),
    reply: o.reply === true,
    answers: answers.filter((a) => a.key),
    also: (Array.isArray(o.also) ? o.also : []).map((a) => ({ title: str(obj(a).title), id: str(obj(a).id) })).filter((a) => a.title && a.id),
  };
}

/** "Yes in all 3" and whom it runs in, for the same permission asked by
 * several sessions; null when only this one asks. Pure. */
export function alsoWords(m: Pick<AnswerModel, "also" | "shape">, title: string): { label: string; says: string } | null {
  if (m.shape !== "permission" || !m.also.length) return null;
  const names = [title, ...m.also.map((a) => a.title)];
  const list = names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  return { label: "Yes in all " + names.length, says: "Runs it once in each: " + list + "." };
}

/** A permission (it asks to do something) or a question (it asks you
 * something): told apart at a glance. */
export function isAsk(m: Pick<AnswerModel, "shape">): boolean {
  return m.shape === "permission" || m.shape === "edit" || m.shape === "trust" || m.shape === "plan";
}

/** The row a key presses: its number, else null. A row that opens a field
 * ("Type something else") is still that row. */
export function rowOfKey(m: Pick<AnswerModel, "answers">, key: string): AnswerRow | null {
  return m.answers.find((a) => a.n === key) || null;
}

/** "1 of 2" for a question's steps; "" one step, or the review. */
export function stepWords(m: Pick<AnswerModel, "steps">): string {
  const s = m.steps;
  if (!s || s.review || s.of < 2) return "";
  return s.at + " of " + s.of;
}

/** What the block says once an answer went out ("Sent: 2. Yes, and don't
 * ask again…"), at once, before the agent redraws. */
export function sentWords(row: Pick<AnswerRow, "n" | "label">, text = ""): string {
  const t = text.trim();
  return "Sent: " + row.n + ". " + row.label + (t ? " — “" + t + "”" : "");
}

/** The colour of one diff line: added, removed or kept. */
export function diffTone(line: string): "add" | "del" | "same" {
  return line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "same";
}

/** One hunk of a pending change (GET …/pending-change). */
export interface ChangeHunk {
  old_start: number;
  old_lines: number;
  new_start: number;
  new_lines: number;
  lines: string[];
}

export interface PendingChange {
  path: string;
  created: boolean;
  hunks: ChangeHunk[];
  more_lines: number;
}

/** The server's pending change, checked: null when it is not one. */
export function normChange(v: unknown): PendingChange | null {
  const o = obj(v);
  if (!Array.isArray(o.hunks)) return null;
  const hunks = o.hunks
    .map((h) => obj(h))
    .filter((h) => Array.isArray(h.lines))
    .map((h) => ({
      old_start: Number(h.old_start) || 0,
      old_lines: Number(h.old_lines) || 0,
      new_start: Number(h.new_start) || 0,
      new_lines: Number(h.new_lines) || 0,
      lines: (h.lines as unknown[]).map(str),
    }));
  return { path: str(o.path), created: o.created === true, hunks, more_lines: Number(o.more_lines) || 0 };
}

/** The block's where line: where a command runs, where an edit or a plan
 * works; nothing for a question or a folder to trust (its folder is shown). */
export function whereWords(m: Pick<AnswerModel, "shape" | "where">): string {
  if (!m.where) return "";
  if (m.shape === "permission") return "Runs in " + m.where;
  if (m.shape === "edit" || m.shape === "plan") return "In " + m.where;
  return "";
}

/** The block's title, or "" when the card's headline already says it (a
 * question's headline is the question): the words are said once. */
export function titleShown(m: Pick<AnswerModel, "title">, headline = ""): string {
  const norm = (s: string) => s.trim().replace(/[\s.?!…:]+$/, "").toLowerCase();
  return headline && norm(m.title) === norm(headline) ? "" : m.title;
}

/** A question card's headline when its block shows the question: one in
 * steps says how many it asks (each step's question is the block's title). */
export const QUESTION_HEAD = "Has a question for you";
export const stepsHead = (of: number) => (of > 1 ? "Has " + of + " questions for you" : QUESTION_HEAD);

/** The card's headline without the command its block shows ("Wants to run a
 * command: uv add redis" → "Wants to run a command"): the block's box shows
 * it whole, so the card says it once. A list row keeps the whole headline. */
export function headWords(headline: string, m: Pick<AnswerModel, "what" | "shape" | "title" | "steps"> | null): string {
  // A question in steps: each step's question is the block's title (its
  // step beside it); the card's headline says how many it asks. A question
  // alone is the headline itself, the decision in its own words, and the
  // block leaves it out (titleShown).
  if (m?.shape === "question" && m.steps) return stepsHead(m.steps.of);
  const cmd = m?.what.command || "";
  const i = headline.indexOf(": ");
  if (!cmd || i < 0) return headline;
  const tail = headline.slice(i + 2).replace(/…$/, "");
  return tail && cmd.startsWith(tail) ? headline.slice(0, i) : headline;
}

// Words that carry no fact of their own: "Add redis as a dependency" says
// what "It wants to install redis" says.
const STOP = new Set("a an and as at by for from in into it its of on or the to with this that add adds use run runs make install installs dependency dependencies package packages command file files project new need needs so can".split(" "));
const stems = (s: string) =>
  new Set(
    s
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .split(" ")
      .filter((w) => w && !STOP.has(w))
      .map((w) => w.slice(0, 4))
  );

/** The block's why and risk, each only when the card's paragraph does not
 * already say it (two thirds of the why's words, the risk's sentence). */
export function metaShown(m: Pick<AnswerModel, "why" | "risk">, said = ""): { why: string; risk: string } {
  const flat = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();
  const risk = m.risk && said && flat(said).includes(flat(m.risk)) ? "" : m.risk;
  let why = m.why;
  if (why && said) {
    const mine = stems(why);
    const theirs = stems(said);
    const shared = [...mine].filter((w) => theirs.has(w)).length;
    if (mine.size && shared * 3 >= mine.size * 2) why = "";
  }
  return { why, risk };
}

/** A question with steps: its step's question is the block's title, always
 * (the card's headline is the first step's); else as `titleShown`. */
export function stepTitle(m: Pick<AnswerModel, "title" | "steps">, headline = ""): string {
  return m.steps ? m.title : titleShown(m, headline);
}

/** How many of a slim bar's answers fit on its one line (`widths`: each
 * row's width with its gap, `room`: the line's width, `more`: the More
 * button's): all when all fit, else as many as fit beside More, at least
 * one. The rest go under More: an answer's words are never cut. */
export function slimFit(widths: readonly number[], room: number, more: number): number {
  const all = widths.reduce((a, b) => a + b, 0);
  if (all <= room) return widths.length;
  let used = more;
  let n = 0;
  for (const w of widths) {
    if (used + w > room) break;
    used += w;
    n++;
  }
  return Math.max(1, n);
}

/** What a key on a Yes row says when the key may not press it: the rule of
 * the card's Y (lib/outwardKeys), for the block's numbers. */
export const KEY_OUTWARD_LINE = "A plain number is off here: this sends work out of this computer. Hold Shift with the number, or click it.";
export const KEY_CAREFUL_LINE = "No key answers this: it can't be undone, or it changes things beyond this computer. Click it.";

/** The digit a key press names, Shift or not ("Shift+1" is "!" on the
 * key, "Digit1" in its code). */
export function digitOf(e: Pick<KeyboardEvent, "key" | "code" | "shiftKey">): string {
  if (/^\d$/.test(e.key)) return e.key;
  const m = /^(?:Digit|Numpad)(\d)$/.exec(e.code || "");
  return m ? m[1] : e.key;
}

/** Whether a key may press `row`: "press", or the line to say instead. A
 * Yes (once or for good) follows the command's rule like the card's Y: an
 * outward one takes Shift, a careful one no key; No and the rest are never
 * held. Pure. */
export function keyVerdict(m: Pick<AnswerModel, "care">, row: Pick<AnswerRow, "kind">, shift: boolean): "press" | { line: string } {
  if (row.kind !== "yes" && row.kind !== "always") return "press";
  if (m.care === "careful") return { line: KEY_CAREFUL_LINE };
  if (m.care === "outward" && !shift) return { line: KEY_OUTWARD_LINE };
  return "press";
}
