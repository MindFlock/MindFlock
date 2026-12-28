/** The plan card's pure half (the server's twin: backend/web/core/plan_card.py).
 *
 * An agent that wrote a plan and asks "Would you like to proceed?" is not
 * asking a permission. Its card (kind `plan_prompt`) says "Wants to start on
 * this plan", shows the plan (components/decisions/PlanCard), and its buttons
 * say what they send:
 *
 *   Yes   the careful choice the prompt offers — it starts and asks before
 *         each edit (OD-10 keeps "Ask before it acts" on) — named for what it
 *         does, its effect line quoting the prompt's own words it presses.
 *         A prompt that offers only standing modes (edit without asking,
 *         never ask) gets no Yes: each way to start is a row of its own.
 *   No    "Keep planning…": the prompt's own No, then the person's note.
 *   ⋯     every other way to start, by what it does, and Open session.
 *
 * The plan's choices and their roles are the server's (`Dialog.plan`), read
 * from the prompt's words for every agent and version; nothing here guesses
 * a key. */

import type { Dialog, DialogPlan, DialogPlanChoice } from "../api/types";
import type { DecisionCard } from "./decisions";
import type { CardFace, FaceButton } from "./cardFace";

/** What each role's button says, and what it does: plain in every word set
 * (the server's `_ROLE_WORDS`; tests keep the two equal). */
export const PLAN_ROLE_WORDS: Readonly<Record<DialogPlanChoice["role"], readonly [string, string]>> = {
  manual: ["Start, and ask before each edit", "It starts on this plan and asks you before it changes each file"],
  start: ["Start on this plan", "It starts on this plan"],
  auto: ["Start, and edit without asking", "It starts on this plan and changes files without asking you"],
  bypass: ["Start, and never ask", "It starts on this plan and runs commands and changes files without asking you"],
  keep: ["Keep planning…", "It keeps planning and reads your note"],
  tell: ["Tell it what to change…", "It keeps planning with what you type"],
  typed: ["Answer in your own words…", "Opens the session, where you type your answer"],
};

/** Said on the card when the plan could not be read / was cut / came off
 * the screen (the server's MISSING, CUT, FROM_SCREEN). */
export const PLAN_MISSING = "MindFlock could not read the plan. Open the session to read it before you answer.";
export const PLAN_CUT = "This is the start of the plan. Open the session to read all of it.";
export const PLAN_FROM_SCREEN = "MindFlock copied this plan from the agent's terminal.";

/** The headline: "Wants to start on this plan", with the plan's own title. */
export function planHeadline(plan: Pick<DialogPlan, "title"> | null | undefined): string {
  const t = (plan?.title || "").trim();
  return "Wants to start on this plan" + (t ? ": " + t : "");
}

/** What the card says about where the plan came from ("" = nothing to say). */
export function planNote(plan: DialogPlan | null | undefined): string {
  if (!plan || !plan.found) return PLAN_MISSING;
  if (plan.cut) return PLAN_CUT;
  return plan.source === "screen" ? PLAN_FROM_SCREEN : "";
}

/** `(button, effect)` for one choice: what it does, then the prompt's own
 * words it presses ("Answers “2. Yes, and manually approve edits”"). */
export function planChoiceWords(c: DialogPlanChoice): [string, string] {
  let [label, effect] = PLAN_ROLE_WORDS[c.role] || PLAN_ROLE_WORDS.start;
  if (c.fresh && c.role !== "keep" && c.role !== "tell" && c.role !== "typed") {
    label = label.replace("Start", "Start fresh");
    effect += ". It forgets the planning talk and keeps only the plan";
  }
  const sent = (c.key + ". " + c.label).replace(/^[.\s]+|[.\s]+$/g, "");
  return [label, effect + ". Answers “" + sent + "”"];
}

/** The choice Yes presses: `manual`, else a plain `start` — never a
 * standing mode, and the one that keeps the planning talk when there are
 * two. null: the prompt offers only standing modes. */
export function defaultPlanChoice(choices: readonly DialogPlanChoice[]): DialogPlanChoice | null {
  for (const role of ["manual", "start"] as const) {
    const same = choices.filter((c) => c.role === role);
    if (same.length) return same.find((c) => !c.fresh) || same[0];
  }
  return null;
}

/** The ways to start (every choice that is not a No or typed words). */
export function planStarts(choices: readonly DialogPlanChoice[]): DialogPlanChoice[] {
  return choices.filter((c) => c.role !== "keep" && c.role !== "tell" && c.role !== "typed");
}

/** Is this dialog a plan waiting for a go (the server read it as one)? */
export function isPlanDialog(d: Dialog | null | undefined): d is Dialog & { plan: DialogPlan } {
  return !!d && d.parsed && !!d.plan && Array.isArray(d.plan.choices);
}

// --- The plan's text, in blocks ---------------------------------------------------

export type PlanBlock =
  | { kind: "h"; level: number; text: string }
  | { kind: "li"; ordered: boolean; mark: string; depth: number; text: string }
  | { kind: "code"; lang: string; text: string }
  | { kind: "p"; text: string }
  | { kind: "gap" };

/** The plan's Markdown as blocks: headings, bullet and numbered items (with
 * their depth), code fences and paragraphs. Pure; anything else is text. */
export function planBlocks(md: string): PlanBlock[] {
  const lines = String(md || "").replace(/\r\n?/g, "\n").split("\n");
  const out: PlanBlock[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) out.push({ kind: "p", text: para.join(" ") });
    para = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = /^\s*(`{3,}|~{3,})\s*([\w+-]*)/.exec(line);
    if (fence) {
      flush();
      const body: string[] = [];
      for (i++; i < lines.length && !new RegExp("^\\s*" + fence[1][0] + "{3,}\\s*$").test(lines[i]); i++) body.push(lines[i]);
      out.push({ kind: "code", lang: fence[2] || "", text: body.join("\n") });
      continue;
    }
    const h = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
    if (h) {
      flush();
      out.push({ kind: "h", level: h[1].length, text: h[2] });
      continue;
    }
    const li = /^(\s*)([-*+•]|\d+[.)])\s+(.*)$/.exec(line);
    if (li) {
      flush();
      const ordered = /\d/.test(li[2]);
      out.push({ kind: "li", ordered, mark: ordered ? li[2] : "•", depth: Math.min(4, Math.floor(li[1].replace(/\t/g, "  ").length / 2)), text: li[3] });
      continue;
    }
    if (!line.trim()) {
      flush();
      if (out.length && out[out.length - 1].kind !== "gap") out.push({ kind: "gap" });
      continue;
    }
    // A wrapped list item's next line stays with its item.
    const last = out[out.length - 1];
    if (!para.length && last && last.kind === "li" && /^\s+\S/.test(line)) {
      last.text += " " + line.trim();
      continue;
    }
    para.push(line.trim());
  }
  flush();
  while (out.length && out[out.length - 1].kind === "gap") out.pop();
  return out;
}

/** Inline pieces of one line: `code`, **bold** and plain text. */
export type PlanSpan = { kind: "code" | "b" | "t"; text: string };
export function planSpans(text: string): PlanSpan[] {
  const out: PlanSpan[] = [];
  const re = /`([^`]+)`|\*\*([^*]+)\*\*/g;
  let at = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > at) out.push({ kind: "t", text: text.slice(at, m.index) });
    out.push(m[1] !== undefined ? { kind: "code", text: m[1] } : { kind: "b", text: m[2] });
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push({ kind: "t", text: text.slice(at) });
  return out;
}

/** How many lines the plan has (the "Show all" button's count). */
export function planLineCount(text: string): number {
  return String(text || "").split("\n").length;
}

/** The plan's first line in words (the compact card's Look at line). */
export function planFirstLine(plan: DialogPlan | null | undefined): string {
  if (!plan?.found) return "";
  if (plan.title) return plan.title;
  const first = planBlocks(plan.text).find((b) => b.kind !== "gap");
  return first && "text" in first ? first.text.replace(/[`*]/g, "").slice(0, 160) : "";
}

// --- The card ---------------------------------------------------------------------

/** What lib/decisions `dialogCard` already knows of the session. */
export interface PlanCardBase {
  key: string;
  title: string;
  device: string;
  reason: string;
  hasDiff: boolean;
  since: number;
  diff?: { files: number; add: number; del: number };
  /** The words channel's label where there is no way to keep planning. */
  steerOff: string;
}

/** The desktop's card for a plan prompt (kind `plan_prompt`). Pure. */
export function planPromptCard(base: PlanCardBase, d: Dialog & { plan: DialogPlan }): DecisionCard {
  const plan = d.plan;
  const first = defaultPlanChoice(plan.choices);
  const keep = plan.choices.find((c) => c.role === "keep") || null;
  const starts = planStarts(plan.choices).filter((c) => !first || c.key !== first.key);
  const [yesLabel, yesWhy] = first ? planChoiceWords(first) : ["Start on this plan", "Pick how it starts: each way is a button of its own"];
  const [noLabel, noWhy] = keep ? planChoiceWords(keep) : PLAN_ROLE_WORDS.keep;
  const { diff, steerOff, ...rest } = base;
  return {
    ...rest,
    kind: "plan_prompt",
    chip: { label: "Plan", tone: "attention" },
    want: planHeadline(plan),
    prep: { question: d.question, options: d.options, agentPlan: plan, diff },
    approve: { label: yesLabel, op: first ? { op: "answer", key: first.key } : null, why: yesWhy },
    reject: keep ? { label: noLabel, op: { op: "answer_then_send", key: keep.key }, why: noWhy } : { label: noLabel, op: null, why: "This prompt has no way to keep planning from here. Open the session" },
    extras: starts.map((c) => {
      const [label, why] = planChoiceWords(c);
      return { label, op: { op: "answer", key: c.key }, why };
    }),
    steer: keep
      ? { label: noLabel, op: { op: "answer_then_send", key: keep.key }, why: noWhy + ", then your note", placeholder: "What should change in the plan?" }
      : { label: steerOff, op: null, why: "This prompt has no way to keep planning from here. Open the session", placeholder: "" },
  };
}

/** The face of a plan card (lib/cardFace calls it for kind `plan_prompt`):
 * the headline, Yes (the careful choice), "Keep planning…" with its note,
 * and the other ways to start in ⋯ — or, with no careful choice, as rows. */
export function planFace(card: DecisionCard, face: CardFace, more: { noteNo: (label: string, effect: string, ask: string) => FaceButton | null; after: FaceButton[]; open: FaceButton | null }): CardFace {
  const plan = card.prep.agentPlan;
  const choices = plan?.choices || [];
  face.headline = planHeadline(plan);
  const first = defaultPlanChoice(choices);
  const keep = choices.find((c) => c.role === "keep");
  if (first) {
    const [label, effect] = planChoiceWords(first);
    face.yes = { label, effect, key: "Y", run: { do: "approve" } };
  }
  if (keep) {
    const [label, effect] = planChoiceWords(keep);
    face.no = more.noteNo(label, effect + ", then your note", "What should change? " + (card.title || "the agent") + " reads this and plans again.");
  }
  const starts = planStarts(choices).filter((c) => !first || c.key !== first.key);
  const buttons: FaceButton[] = starts.map((c) => {
    const [label, effect] = planChoiceWords(c);
    return { label, effect, key: "", run: { do: "pick", key: c.key } };
  });
  if (first) face.extras.push(...buttons);
  else {
    // No careful choice to put under Yes: every way to start is a row, and
    // none is picked for the person.
    face.rows = buttons.map((b, i) => ({ key: String(i + 1), label: b.label, desc: b.effect, run: b.run }));
    if (face.no) face.extras.push(face.no);
  }
  if (choices.some((c) => c.role === "typed" || (c.role === "tell" && !keep)) && more.open) {
    const [label, effect] = PLAN_ROLE_WORDS.typed;
    face.extras.push({ ...more.open, label, effect });
  }
  face.extras.push(...more.after);
  return face;
}
