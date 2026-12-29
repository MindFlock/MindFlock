/** MindFlock MCP, the human's side of a session family: the routes the rail,
 * the bell and the Thread tab call when YOU act on an agent's workers.
 *
 * Two kinds of action, and they never mix (docs: the MCP UX contract):
 *  - DIRECT — `/answer` presses a key in a dialog the agent is stuck on, as
 *    you (`by: "user"` counts as you being present, like /send does);
 *  - PASTE — a named prompt is rendered server-side and typed into the
 *    agent's input box with `/send {submit: false, dialog_safe: true}` (both
 *    re-check the agent live, so nothing lands in a dialog). Nothing runs
 *    until the user presses Enter, so the agent's own MCP tools (with their report-back,
 *    safe-delete and scope rules) do the actual merging and deleting.
 *
 * Normalizers never throw: a half-built response renders as "less", not a
 * crash — the same rule codemapApi.ts follows. */

import { normAnswer } from "./answerBlock";
import { instApi } from "../api/client";
import type { Dialog, DialogOption, DialogPlan, DialogPlanChoice } from "../api/types";
import { useUi } from "../state/store";
import { instances, selectSession } from "./sessionActions";
import { leadsTeamRun } from "./thread";
import { pastePlaybook } from "./playbooks";

type Obj = Record<string, unknown>;
const obj = (v: unknown): Obj => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : {});
const str = (v: unknown, d = ""): string => (typeof v === "string" ? v : v == null ? d : String(v));

function normOption(v: unknown): DialogOption | null {
  const o = obj(v);
  const key = str(o.key).trim();
  // A key is what /answer sends; an option without one can't be pressed.
  if (!/^[1-9]$/.test(key)) return null;
  const keys = Array.isArray(o.keys) ? o.keys.map((k) => str(k).trim()).filter(Boolean) : [];
  const opt: DialogOption = { key, label: str(o.label).trim() || key, kind: str(o.kind, "other") };
  if (keys.length) opt.keys = keys;
  const desc = typeof o.desc === "string" ? o.desc.trim() : "";
  if (desc) opt.desc = desc;
  if (typeof o.checked === "boolean") opt.checked = o.checked;
  return opt;
}

const keyList = (v: unknown): string[] => (Array.isArray(v) ? v.map((k) => str(k).trim()).filter(Boolean) : []);

/** The select-only fields (Claude's AskUserQuestion), onto `d`. */
function normSelect(d: Dialog, o: Obj): void {
  d.multi = o.multi === true;
  d.steps = (Array.isArray(o.steps) ? o.steps : []).map((v) => {
    const s = obj(v);
    return s.submit === true ? { label: str(s.label).trim(), done: s.done === true, submit: true } : { label: str(s.label).trim(), done: s.done === true };
  });
  const step = Math.trunc(Number(o.step));
  d.step = Number.isFinite(step) && step >= 0 && step < d.steps.length ? step : 0;
  if (Array.isArray(o.review))
    d.review = o.review.map((v) => ({ question: str(obj(v).question).trim(), answer: str(obj(v).answer).trim() }));
  // Claude Code's own keys when a server leaves them out.
  const nav = obj(o.nav);
  const or = (keys: string[], dflt: string) => (keys.length ? keys : [dflt]);
  d.nav = { next: or(keyList(nav.next), "Right"), prev: or(keyList(nav.prev), "Left"), submit: or(keyList(nav.submit), "Enter") };
  const cursor = str(o.cursor).trim();
  d.cursor = /^[1-9]$/.test(cursor) ? cursor : null;
  const button = str(o.button).trim();
  d.button = button || null;
}

/** Normalize a /dialog body. An unparsed dialog keeps its question but never
 * offers options, whatever the server sent: there is nothing safe to click. */
export function normDialog(v: unknown): Dialog {
  const o = obj(v);
  const parsed = o.parsed === true;
  const command = o.command == null ? null : str(o.command).trim() || null;
  const options = parsed && Array.isArray(o.options) ? o.options.map(normOption).filter((x): x is DialogOption => !!x) : [];
  const d: Dialog = { id: str(o.id), parsed: parsed && options.length > 0, question: str(o.question).trim(), command, options };
  if (typeof o.seq === "number" && Number.isFinite(o.seq)) d.seq = o.seq;
  // A prose question (lib/ask.ts) rides the same route: no options, ever.
  if (o.kind === "question" || o.kind === "dialog" || o.kind === "select") d.kind = o.kind;
  if (d.kind === "question") {
    d.parsed = false;
    d.options = [];
  }
  if (d.kind === "select") normSelect(d, o);
  const heading = str(o.heading).trim();
  if (heading) d.heading = heading;
  const source = str(o.source).trim();
  if (source) d.source = source;
  // A plan waiting for a go (core/plan_card.py): the plan and each answer's
  // reading, for the plan card. Only for a prompt whose answers it names.
  const plan = d.parsed && d.kind !== "select" ? normPlan(o.plan, d.options) : null;
  if (plan) d.plan = plan;
  const answer = normAnswer(o.answer);
  if (answer) d.answer = answer;
  return d;
}

const PLAN_ROLES: ReadonlySet<string> = new Set(["manual", "start", "auto", "bypass", "keep", "tell", "typed"]);

/** The server's plan on a dialog, checked: null unless every answer it reads
 * is one of the prompt's own options. */
function normPlan(v: unknown, options: DialogOption[]): DialogPlan | null {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const o = obj(v);
  if (!Array.isArray(o.choices)) return null;
  const keys = new Set(options.map((x) => x.key));
  const choices: DialogPlanChoice[] = [];
  for (const raw of o.choices) {
    const c = obj(raw);
    const key = str(c.key);
    const role = str(c.role);
    if (!keys.has(key) || !PLAN_ROLES.has(role)) return null;
    choices.push({ key, label: str(c.label), role: role as DialogPlanChoice["role"], fresh: c.fresh === true });
  }
  if (!choices.length) return null;
  const text = str(o.text);
  const plan: DialogPlan = {
    text,
    title: str(o.title),
    source: o.source === "agent" || o.source === "screen" ? o.source : null,
    found: o.found === true && !!text.trim(),
    cut: o.cut === true,
    choices,
  };
  if (typeof o.note === "string") plan.note = o.note;
  return plan;
}

/** The dialog `title`'s agent is waiting on, or null when it isn't on one.
 * Asked with `?quiet=1`: "not waiting" (the session left clarify between the
 * poll and this fetch — routine right after an answer) is a 204 with no
 * body, not a 409 every browser logs as a failed request. A 409 from an
 * older server still reads as no dialog. */
export async function fetchDialog(title: string, signal?: AbortSignal): Promise<Dialog | null> {
  try {
    const body = await instApi<unknown>(title, "/dialog?quiet=1", { signal });
    return body == null ? null : normDialog(body);
  } catch (err) {
    if ((err as { status?: number }).status === 409) return null;
    throw err;
  }
}

/** How long an UNPINNED read (a dialog body with no id, from an older
 * server) is trusted for a click as it is. A read that carries an id is
 * never read again before the click: the id is the pin, and the server
 * refuses the keys when another prompt is up. */
export const DIALOG_FRESH_MS = 3000;
/** How much of an option label two reads of one dialog must share — the
 * server's dialog id keeps the same prefix (dialogs.ID_PREFIX_CHARS), since
 * the CLI cuts a long label ("…in ~/.mindflock/work…") to the pane's width. */
const LABEL_PREFIX = 24;

const squash = (s: string | null | undefined) => (s ?? "").replace(/\s+/g, "");
const labelKey = (label: string) => squash(label.split("…")[0]).slice(0, LABEL_PREFIX);

/** Are `a` and `b` two reads of the SAME prompt, drawn differently (another
 * width, a redraw)? Same option keys, each pair of labels agreeing on their
 * width-safe prefix (one a prefix of the other: a redraw can leave stray
 * characters behind a short label), and the same command, whitespace aside
 * (re-wrapping moves only line breaks). A different command with the same
 * buttons is a different prompt. */
export function sameDialogShape(a: Dialog, b: Dialog): boolean {
  if (!a.parsed || !b.parsed || a.options.length !== b.options.length) return false;
  // Two asks in a row can look the same (the same command again): the
  // server's count of them tells the one the person read from the next.
  if (a.seq !== undefined && b.seq !== undefined && a.seq !== b.seq) return false;
  if (squash(a.command) !== squash(b.command)) return false;
  return a.options.every((o, i) => {
    const p = b.options[i];
    if (o.key !== p.key) return false;
    const x = labelKey(o.label);
    const y = labelKey(p.label);
    return !!x && !!y && (x.startsWith(y) || y.startsWith(x));
  });
}

/** Nothing was pressed: the end of every "what changed" line. */
const NOTHING_PRESSED = " Nothing was pressed.";
const short = (text: string, max = 60) => {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length > max ? t.slice(0, max - 1).trimEnd() + "…" : t;
};

/** A stale answer, in one line that says WHAT changed between the prompt
 * the person answered (`was`) and the one on screen now (`now`; null = no
 * prompt is up). "The prompt changed" alone left people guessing. */
export function whatChanged(was: Dialog, now: Dialog | null): string {
  if (!now) return "That prompt is no longer on screen: it was answered somewhere else, or the agent moved on." + NOTHING_PRESSED;
  const wasCmd = squash(was.command);
  const nowCmd = squash(now.command);
  if (nowCmd && nowCmd !== wasCmd)
    return "It now asks about another command: " + short(now.command || "") + (wasCmd ? " (you answered " + short(was.command || "", 40) + ")." : ".") + NOTHING_PRESSED;
  if (squash(now.question) !== squash(was.question) && now.question)
    return "It now asks something else: “" + short(now.question) + "”" + NOTHING_PRESSED;
  if (sameDialogShape({ ...was, seq: undefined }, { ...now, seq: undefined }))
    return "It asked the same thing again before your answer arrived." + NOTHING_PRESSED;
  return "Its answers changed before yours arrived." + NOTHING_PRESSED;
}

/** The answer of `now` that means what option `key` of `was` meant — the
 * same kind of answer (yes / no / always) to the same kind of prompt, or
 * the same numbered answer with the same words — else null. It is what
 * "send it anyway" would press; never guessed across kinds. */
export function sameKindOption(was: Dialog, key: string, now: Dialog | null): DialogOption | null {
  const picked = was.options.find((o) => o.key === key);
  if (!picked || !now || !now.parsed || (was.kind || "dialog") !== (now.kind || "dialog")) return null;
  if (picked.kind === "yes" || picked.kind === "no" || picked.kind === "always") return now.options.find((o) => o.kind === picked.kind) || null;
  const same = now.options.find((o) => o.key === picked.key);
  return same && labelKey(same.label) === labelKey(picked.label) ? same : null;
}

/** What became of one click on a strip's option (see `answerFresh`). */
export type AnswerOutcome =
  /** The key went out, into `dialog` (the one shown, or a fresh read of it). */
  | { kind: "answered"; dialog: Dialog }
  /** Someone else answered that very prompt first (409 dialog_answered). */
  | { kind: "already" }
  /** The prompt on screen is another one (`dialog`), or none: nothing typed. */
  | { kind: "changed"; dialog: Dialog | null }
  | { kind: "failed"; error: unknown };

/** Press `key` in `shown` — the dialog the user clicked on, fetched at
 * `fetchedAt` (ms) — as the user, without ever typing into a prompt nobody
 * has seen:
 *  - a read that carries its id goes out at once, pinned to that id: no
 *    GET /dialog first (it cost a probe and a capture per click). The
 *    server compares the id under its lock and types nothing on a mismatch;
 *  - a 409 dialog_changed whose fresh read is the same prompt is retried
 *    ONCE with the fresh id (the pane was resized or redrawn between the
 *    read and the click) instead of showing "the prompt changed";
 *  - only a read with NO id (an older server's) that is older than
 *    DIALOG_FRESH_MS is refreshed first, to get a pin. */
export async function answerFresh(
  title: string,
  key: string,
  shown: Dialog,
  fetchedAt: number,
  now: number = Date.now()
): Promise<AnswerOutcome> {
  let target = shown;
  if (!shown.id && now - fetchedAt > DIALOG_FRESH_MS) {
    let fresh: Dialog | null | undefined;
    try {
      fresh = await fetchDialog(title);
    } catch {
      fresh = undefined; // unreadable: the server's own check still guards
    }
    if (fresh === null) return { kind: "changed", dialog: null };
    if (fresh) {
      if (!sameDialogShape(shown, fresh)) return { kind: "changed", dialog: fresh };
      target = fresh;
    }
  }
  for (let attempt = 0; ; attempt++) {
    try {
      await answerDialog(title, key, target.id, target.options.find((o) => o.key === key)?.keys, target.seq);
      return { kind: "answered", dialog: target };
    } catch (err) {
      if (isDialogAnswered(err)) return { kind: "already" };
      if (!isDialogChanged(err)) return { kind: "failed", error: err };
      const fresh = await fetchDialog(title).catch(() => null);
      if (attempt > 0 || !fresh || !sameDialogShape(shown, fresh)) return { kind: "changed", dialog: fresh };
      target = fresh;
    }
  }
}

/** Press `key` in the dialog `dialogId` names, as the user — or the
 * option's own `keys` when it carries them (an arrow-key picker). The server
 * answers 409 `{dialog_changed: true}` when the prompt on screen is no longer
 * that one — the caller refetches instead of answering a question nobody saw. */
export function answerDialog(title: string, key: string, dialogId: string, keys?: string[], seq?: number) {
  // keepalive: the request outlives the page, so an answer clicked as the
  // tab closes still reaches the agent. `seq` (when the read carried it)
  // names the ask itself: an identical prompt asked later is refused.
  const json: Record<string, unknown> = { keys: keys?.length ? keys : [key], dialog_id: dialogId, by: "user" };
  if (seq !== undefined) json.seq = seq;
  return instApi(title, "/answer", { json, keepalive: true });
}

/** Did an /answer fail because that very prompt was just answered (a second
 * strip, the orchestrator's answer_prompt)? The server holds one answer per
 * dialog for a few seconds — the CLI may not have redrawn yet. */
export function isDialogAnswered(err: unknown): boolean {
  const e = err as { status?: number; body?: unknown };
  return e?.status === 409 && obj(e.body).dialog_answered === true;
}

/** Did an /answer fail because the prompt changed under the click? */
export function isDialogChanged(err: unknown): boolean {
  const e = err as { status?: number; body?: unknown };
  return e?.status === 409 && obj(e.body).dialog_changed === true;
}

// --- UI entry points -------------------------------------------------------------

/** Wrap-ups in flight, per orchestrator: the chip is a one-click paste, and a
 * double-click must not type the prompt into the input box twice. */
const wrapping = new Set<string>();

/** The rail's "wrap up" chip: paste the Wrap up prompt into `title`'s input
 * and put the keyboard there, so the one thing left is Enter. */
export async function pasteWrapup(title: string): Promise<boolean> {
  if (!title || wrapping.has(title)) return false;
  wrapping.add(title);
  try {
    // The one paste path (lib/playbooks): render, type with submit:false, put
    // the keyboard in the terminal and say what's left (Enter).
    return await pastePlaybook(title, { id: "wrapup", label: "Wrap up workers" });
  } finally {
    wrapping.delete(title);
  }
}

/** Open the Team run tab of `lead` — the session that leads a team run: its
 * plan, its merge order, its workers — with the composer addressed to
 * `composeTo` when given. A session that leads nothing has no such tab (lib/
 * thread leadsTeamRun): the door opens the session itself instead — or
 * `composeTo`, the worker the thing is about — so it never dead-ends. */
export function openTeamRun(lead: string, composeTo?: string) {
  const row = instances().find((r) => r.title === lead);
  if (leadsTeamRun(row)) useUi.getState().threadOpen(lead, composeTo ? { composeTo } : undefined);
  else selectSession(composeTo || lead);
}
