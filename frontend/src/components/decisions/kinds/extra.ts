/** The asks 0.24 put somewhere other than a card, as Needs you cards (T-165,
 * SPEC §12.2). The server builds the same cards for the phone and the API
 * (backend/web/core/decision_kinds.py); the web UI builds its own from the
 * session rows, like every other card (lib/decisions `decisionCards`):
 *
 *   setup         Wants to run this project's setup   Approve and run · Don't run…
 *                 (the row's setup or check status reads "approval")
 *   budget        Reached its budget                  Raise for 1 hour ▾ · Leave it stopped
 *                 (the row's budget.locked; ▾: 4 hours, 24 hours, for good)
 *   scope         Wants to edit outside its zone      Allow this file · No…
 *                 (the row's redzone.scope_requests, newest first)
 *   branch_moved  The branch moved                    Rebase and push · Don't rebase…
 *                 (the row's behind: someone pushed to the branch)
 *   pr_checks     The PR's checks failed              Please fix it · Leave it
 *                 (the row's merge_state.checks)
 *   overlap       Two sessions change one file        csv-export goes first · Leave both
 *                 (T-178: the server's own card, one per project, drawn from
 *                 its copy in GET /api/decisions; `overlapCards`. Its
 *                 answers go through POST /api/decisions/{id}/{op}, and
 *                 "Or: billing-export goes first" is one line under the
 *                 two buttons: the face's `alt`)
 *
 * Each answer goes through the endpoint the 0.24 button used. "Rebase and
 * push" sends work out: no key presses it (lib/cardFace `outward`).
 *
 * Also here, the card extras of T-165: the helper memory card's other
 * answers (Allow it, Keep restarting it, Change the allowance…), suggested
 * replies as one-tap fills in the note form, the ship card's editable
 * message, and "Show on the canvas" on a route's card.
 *
 * Types only from lib/decisions and lib/cardFace: both import this file. Pure
 * (no network): the answers are carried out by ./extraRun. */

import type { Instance, OutboxWaiting } from "../../../api/types";
import type { DecisionAction, DecisionCard, DecisionExtra, DecisionFamily, DecisionKind, DecisionOp, DecisionSteer } from "../../../lib/decisions";
import type { CardFace, FaceButton, FaceTone } from "../../../lib/cardFace";
import type { StateTone } from "../../../lib/stateWords";
import { deviceOfTitle } from "../../../lib/needsYou";
import type { OneList, ServerCard } from "../../../lib/oneList";
import { BUTTON_WORDS, EXTRA_WORDS } from "../../../lib/buttonWords";
import type { ProductionAnswer, ProductionKind } from "../../../lib/workOpen";
import type { Served } from "./served";

// --- The kinds --------------------------------------------------------------------

export type ExtraKind = "setup" | "budget" | "scope" | "branch_moved" | "pr_checks" | "overlap" | "ask";
/** `ask`: a card the server built that the web draws no card of its own for
 * (MindFlock's own questions, a follow-up, a kind added later), drawn from
 * the served copy (./served `servedCard`). */
export const EXTRA_KINDS: readonly ExtraKind[] = ["setup", "budget", "scope", "branch_moved", "pr_checks", "overlap", "ask"];
/** The ones that are news about a session (Stopped or failing); the others
 * are what it waits on you for (Waiting on you). */
export const EXTRA_TROUBLE: readonly ExtraKind[] = ["branch_moved", "pr_checks"];

export function isExtraKind(kind: string): kind is ExtraKind {
  return (EXTRA_KINDS as readonly string[]).includes(kind);
}

/** Each kind's look and words, for lib/decisions' and lib/cardFace's
 * per-kind tables. */
export const EXTRA_FAMILY: Readonly<Record<ExtraKind, DecisionFamily>> = {
  setup: "permission",
  budget: "halted",
  scope: "permission",
  branch_moved: "ship",
  pr_checks: "halted",
  overlap: "check",
  ask: "question",
};
export const EXTRA_TYPE_WORDS: Readonly<Record<ExtraKind, string>> = {
  setup: "Project setup",
  budget: "Budget",
  scope: "Outside its zone",
  branch_moved: "Branch moved",
  pr_checks: "PR checks",
  overlap: "Same file",
  ask: "MindFlock asks",
};
export const EXTRA_KIND_WORDS: Readonly<Record<ExtraKind, string>> = {
  setup: "A project's commands waiting for your approval",
  budget: "A session stopped at its budget",
  scope: "An edit outside its zone the guard stopped",
  branch_moved: "A branch someone else pushed to",
  pr_checks: "A pull request whose checks failed",
  overlap: "Two sessions that change the same file",
  ask: "A question MindFlock itself asks you",
};
export const EXTRA_TONE: Readonly<Record<ExtraKind, FaceTone>> = {
  setup: "attention",
  budget: "attention",
  scope: "attention",
  branch_moved: "attention",
  pr_checks: "failed",
  overlap: "attention",
  ask: "attention",
};

// --- What the answers do ------------------------------------------------------------

/** An answer of one of these cards (lib/decisions `DecisionOp`). */
export type ExtraOp =
  | { op: "extra"; act: "raise"; limit: number; hours: number }
  | { op: "extra"; act: "allow_file"; path: string }
  | { op: "extra"; act: "rebase_push" }
  | { op: "extra"; act: "fix_pr_checks" }
  | { op: "extra"; act: "helper_budget"; id: string; label: string }
  /** An answer of a card the server built (POST /api/decisions/{id}/{answer},
   * with the note's words when its No asks why). */
  | { op: "extra"; act: "card"; id: string; answer: string; hash?: string }
  /** A card to check: an agent checks every claim on a clean copy of the
   * branch (POST /api/todo/review/{id}/check). The card stays. */
  | { op: "extra"; act: "agent_check"; id: string }
  /** A team run paused at its budget: resume it with a new one (POST
   * /api/runs/{id}/resume {budget_usd}; 0 = resume as it is). */
  | { op: "extra"; act: "raise_run"; id: string; name: string; usd: number }
  /** A session that waits for its agent's sign-in (the server's `sign_in`
   * card): what the sidebar's "Sign in" does — open the session (its
   * terminal shows the sign-in), or the sign-in window when the agent quit,
   * then start each named session again. */
  | { op: "extra"; act: "sign_in"; title: string; agent: string; sessions: string[]; exited: boolean }
  /** Copy words to the clipboard, here: the card stays (a failed queued
   * start's request, backend core.decisions_start). */
  | { op: "extra"; act: "copy"; text: string }
  /** Open a page here (a hash such as "#projects/p-inv/finish-line"): it
   * answers nothing and the card stays (the finish_line card's "Let's
   * change it…"). */
  | { op: "extra"; act: "go"; hash: string }
  /** "Where does <project> run once it's merged?" (wave 1.28): the answer
   * goes to PUT /api/projects/production (lib/workOpen saveProduction).
   * "runs" without an `answer` opens the card's own form first. */
  | { op: "extra"; act: "production"; id: string; slug: string; kind: ProductionKind; answer?: ProductionAnswer };

/** "2 GB", "1500", "1.5gb", "800 MB" → megabytes (0: not a size). */
export function allowanceMb(text: string): number {
  const m = String(text || "")
    .trim()
    .toLowerCase()
    .match(/^(\d+(?:\.\d+)?)\s*(gb|g|mb|m)?$/);
  if (!m) return 0;
  const n = parseFloat(m[1]) * (m[2] === "gb" || m[2] === "g" ? 1024 : 1);
  return n >= 64 && Number.isFinite(n) ? Math.round(n) : 0;
}

// --- The cards ----------------------------------------------------------------------

/** "Leave it": the one card word table's (lib/buttonWords), the same No a
 * failed scheduled run has. */
const LEAVE_IT = BUTTON_WORDS.scheduled_failure.friendly[1];
const LEAVE_OFF: DecisionAction = { label: LEAVE_IT, op: { op: "dismiss" }, why: "Takes it off this list. Nothing else changes" };
const usd = (x: number) => "$" + (Number(x) || 0).toFixed(2);

/** The 0.24 budget lock's raise: the next half dollar past the spend plus
 * one, and at least a dollar past the old limit (the server's
 * decision_kinds.budget_suggestion). */
export function budgetSuggestion(cost: number, limit: number): number {
  return Math.max(Math.ceil(((Number(cost) || 0) + 1) * 2) / 2, Math.ceil((Number(limit) || 0) + 1));
}

/** The raises the budget card offers: its Yes, then its ▾. */
export const BUDGET_RAISES: ReadonlyArray<{ hours: number; label: string }> = [
  { hours: 1, label: "Raise for 1 hour" },
  { hours: 4, label: "Raise for 4 hours" },
  { hours: 24, label: "Raise for 24 hours" },
  { hours: 0, label: "Raise for good" },
];

function words(title: string, placeholder: string): DecisionSteer {
  return { label: "Tell it something", op: { op: "send" }, why: "Type a line — it goes to the agent as guidance", placeholder };
}

function base(inst: Instance, kind: ExtraKind, key: string, chip: { label: string; tone: StateTone }, want: string, since: number) {
  return {
    key,
    kind: kind as DecisionKind,
    title: inst.title,
    device: deviceOfTitle(inst.title) || "",
    chip,
    want,
    reason: "",
    hasDiff: false,
    since: since || inst.activity_since || 0,
    steer: words(inst.title, "Tell it what to do…"),
  };
}

/** A session at its budget: typing is paused. */
export function budgetCard(inst: Instance): DecisionCard | null {
  const b = inst.budget;
  if (!b || !b.locked) return null;
  const to = budgetSuggestion(b.cost, b.limit);
  const raise = (hours: number): ExtraOp => ({ op: "extra", act: "raise", limit: to, hours });
  return {
    ...base(inst, "budget", "budget:" + inst.title + "@" + b.limit, { label: "Budget", tone: "attention" }, "Reached its budget: " + usd(b.cost) + " of " + usd(b.limit), 0),
    reason: "Typing is paused until you raise it.",
    prep: {},
    approve: { label: BUDGET_RAISES[0].label, op: raise(1), why: "Its budget goes to " + usd(to) + " for an hour; typing works again" },
    reject: { label: "Leave it stopped", op: { op: "dismiss" }, why: "The budget stays " + usd(b.limit) + "; typing stays paused" },
    extras: BUDGET_RAISES.slice(1).map(
      (r): DecisionExtra => ({ label: r.label, op: raise(r.hours), why: r.hours ? "Its budget goes to " + usd(to) + " for " + r.hours + " hours" : "Its budget is " + usd(to) + " from now on" })
    ),
  };
}

/** An edit the green zone stopped: the newest one still outside. */
export function scopeCard(inst: Instance, dismissed?: ReadonlySet<string> | null): DecisionCard | null {
  const reqs = (inst.redzone?.scope_requests || []).filter((r) => r && r.path);
  // The oldest ask first (the server's order); one left with No… is passed
  // over, so the next file's card comes up in its place.
  const keyOf = (r: { path: string; ts: number }) => "scope:" + inst.title + "@" + r.path + ":" + r.ts;
  const req = [...reqs].reverse().find((r) => !dismissed?.has(keyOf(r)));
  if (!req) return null;
  const more = reqs.length - 1;
  return {
    ...base(inst, "scope", keyOf(req), { label: "Outside its zone", tone: "attention" }, "Wants to edit outside its zone", req.ts),
    reason: more > 0 ? "It also asked for " + more + (more === 1 ? " more file." : " more files.") : "",
    prep: { command: req.path },
    approve: { label: "Allow this file", op: { op: "extra", act: "allow_file", path: req.path }, why: "Adds " + req.path + " to its zone and tells it so" },
    reject: { label: "No…", op: { op: "dismiss" }, why: "It stays outside; the agent gets your why" },
  };
}

/** The remote branch has commits this one lacks. */
export function branchMovedCard(inst: Instance): DecisionCard | null {
  const n = Number(inst.behind) || 0;
  if (n <= 0 || !inst.branch) return null;
  const commits = n + (n === 1 ? " new commit" : " new commits");
  return {
    ...base(inst, "branch_moved", "moved:" + inst.title + "@" + inst.branch + ":" + n, { label: "Branch moved", tone: "attention" }, "The branch moved: " + commits + " on origin/" + inst.branch, 0),
    reason: inst.shared_branch ? "Someone else works on this branch too." : "Pushing waits until it has them.",
    prep: {},
    approve: { label: "Rebase and push", op: { op: "extra", act: "rebase_push" }, why: "Puts its commits on top of origin/" + inst.branch + ", then pushes. Never a force-push" },
    reject: { label: "Don't rebase…", op: { op: "dismiss" }, why: "Nothing changes; it asks again when the branch moves" },
  };
}

/** Its pull request's checks failed on GitHub. */
export function prChecksCard(inst: Instance): DecisionCard | null {
  const ms = inst.merge_state;
  if (!ms || ms.checks !== "failed" || inst.pr_merged) return null;
  const pr = ms.number ? "PR #" + ms.number : "Its PR";
  return {
    // Keyed on the commit the checks ran on: Leave it holds until a new push.
    ...base(inst, "pr_checks", "prchecks:" + inst.title + "#" + (ms.number || "") + "@" + (ms.head || ""), { label: "PR checks failed", tone: "failed" }, pr + "'s checks failed", 0),
    reason: ms.url || "",
    prep: {},
    approve: { label: "Please fix it", op: { op: "extra", act: "fix_pr_checks" }, why: "The agent gets the failed checks and their logs, fixes them and pushes" },
    reject: { ...LEAVE_OFF, why: "Off the list; the PR stays as it is" },
  };
}

// --- Two sessions, one file (T-178) -------------------------------------------------

/** A server card's button, as GET /api/decisions serves it. */
interface ServerButton {
  label: string;
  effect: string;
  op: string;
}
/** The overlap card as the server serves it (backend core/overlap). */
export type OverlapServerCard = ServerCard & {
  yes?: ServerButton | null;
  no?: ServerButton | null;
  alt?: ServerButton | null;
  look_at?: { text: string; kind?: "command" | "file" } | null;
  overlap?: { path: string; paths: string[]; sessions: string[] };
};

const cardOp = (id: string, answer: string): ExtraOp => ({ op: "extra", act: "card", id, answer });

/** The server's "two sessions change one file" cards as cards of the web's
 * own (one per project; about no one session: the head names the project).
 * Keyed "card:<id>", the server card's ref, so the list column, the deck
 * and the counts are one. */
export function overlapCards(server: readonly ServerCard[] | null | undefined, dismissed?: ReadonlySet<string> | null): DecisionCard[] {
  const out: DecisionCard[] = [];
  for (const raw of server || []) {
    const c = raw as OverlapServerCard;
    if (c.kind !== "overlap" || !c.id || !c.yes || !c.no) continue;
    const key = "card:" + c.id;
    if (dismissed?.has(key)) continue;
    const alt = c.alt ? [{ label: c.alt.label, op: cardOp(c.id, c.alt.op), why: c.alt.effect }] : [];
    out.push({
      key,
      kind: "overlap",
      title: "",
      device: "",
      chip: { label: EXTRA_TYPE_WORDS.overlap, tone: "attention" },
      want: c.headline,
      reason: c.look_at?.text || "",
      prep: {},
      approve: { label: c.yes.label, op: cardOp(c.id, c.yes.op), why: c.yes.effect },
      reject: { label: c.no.label, op: cardOp(c.id, c.no.op), why: c.no.effect },
      extras: alt,
      steer: { label: "", op: null, placeholder: "" },
      hasDiff: false,
      since: Number(c.since) || 0,
      where: { repo: c.subject || "", repoPath: "", branch: "", provider: "" },
    });
  }
  return out;
}

/** The sessions that change a file another live session of their project
 * changes: title → the others. From the list's `overlaps` (every live
 * overlap, also one left with "Leave both" or given an order), else, from
 * an older server, its overlap cards. */
export function overlapsOf(list: Pick<OneList, "cards" | "overlaps"> | null | undefined): Map<string, string[]> {
  const out = new Map<string, string[]>();
  const groups = list?.overlaps
    ? list.overlaps.map((o) => o.sessions)
    : (list?.cards || []).map((raw) => ((raw as OverlapServerCard).kind === "overlap" ? (raw as OverlapServerCard).overlap?.sessions || [] : []));
  for (const ts of groups) {
    for (const t of ts) {
      const have = out.get(t) || [];
      out.set(t, [...have, ...ts.filter((x) => x !== t && !have.includes(x))]);
    }
  }
  return out;
}

/** "billing-export changed the same file": the start of a session's look-at
 * line on its card in a pane, and the sidebar mark's tooltip. */
export function overlapWords(others: readonly string[]): string {
  return others.length ? others.join(", ") + " changed the same file" : "";
}

/** The cards a session's work is shipped from: where its overlap is said. */
const SHIPPABLE: readonly DecisionKind[] = ["ready_to_check", "ready_for_pr", "ship"];

/** ``face`` with its look-at line starting "billing-export changed the same
 * file" when the card ships work another live session also changed (SPEC
 * §6.1.1: its card in a pane). A new face; the same one when nothing to say. */
export function withOverlap(card: Pick<DecisionCard, "kind">, face: CardFace, others: readonly string[]): CardFace {
  const lead = SHIPPABLE.includes(card.kind) ? overlapWords(others) : "";
  if (!lead || face.lookAt?.code) return face;
  return { ...face, lookAt: { text: lead + (face.lookAt?.text ? " · " + face.lookAt.text : ""), code: false } };
}

const BUILDERS: Array<(inst: Instance, dismissed?: ReadonlySet<string> | null) => DecisionCard | null> = [budgetCard, scopeCard, branchMovedCard, prChecksCard];

/** The one card of these kinds a session raises (the first of setup,
 * budget, scope, the branch moved, the PR's checks), or null. A session on
 * another device, or whose folder is gone, raises none here. */
export function extraKindCard(inst: Instance, dismissed?: ReadonlySet<string> | null): DecisionCard | null {
  if (inst.device || inst.workspace_missing || inst.title.includes("::")) return null;
  for (const b of BUILDERS) {
    const c = b(inst, dismissed);
    if (c) return c;
  }
  return null;
}

// --- The faces ----------------------------------------------------------------------

/** The face of one of these cards (lib/cardFace `cardFace`), or null for any
 * other kind. Their answers do not need the agent up, so the face is the
 * same whether it is or not (a gone session's card is lib/cardFace's).
 * `more`: the ⋯ items every card has (Tell it something…, Open the diff,
 * Open the session), after the kind's own. */
export function extraFace(card: DecisionCard, face: CardFace, more: readonly FaceButton[] = []): CardFace | null {
  if (!isExtraKind(card.kind)) return null;
  const name = card.title || "the agent";
  const yes = (effect = card.approve.why || ""): FaceButton => ({ label: card.approve.label, effect, key: "Y", run: { do: "approve" } });
  const leave = (label = card.reject.label): FaceButton => ({ label, effect: card.reject.why || "", key: "N", run: { do: "reject" } });
  face.tone = EXTRA_TONE[card.kind];
  if (card.reason) face.lookAt = null;
  switch (card.kind) {
    case "budget":
      face.yes = yes();
      face.no = leave();
      // The Yes's ▾: the other raises (the 0.24 lock's four buttons).
      face.extras.push(...(card.extras || []).map((x): FaceButton => ({ label: x.label, effect: x.why || "", key: "", run: { do: "op", op: x.op! } })));
      break;
    case "scope": {
      const path = card.prep.command || "";
      // A file, not a command: no "$" in front of it.
      face.lookAt = path ? { text: path, code: false } : null;
      face.yes = yes();
      face.no = { ...leave(), note: { ask: "Why not? " + name + " reads this. The file stays outside its zone.", send: "Send", prefix: "Leave " + path + " alone: it stays outside your zone. " } };
      break;
    }
    case "branch_moved":
      face.yes = { ...yes(), outward: true };
      face.no = { ...leave(), note: { ask: "What should " + name + " know? Nothing is rebased or pushed.", send: "Send", prefix: "Not now: " } };
      break;
    case "pr_checks":
      if (card.reason) face.lookAt = { text: card.reason, code: false };
      face.yes = yes();
      face.no = leave();
      break;
    case "overlap": {
      // MindFlock's own question: two one-click answers, no note. The other
      // order is one line under the two buttons (SPEC §6.1.1).
      if (card.reason) face.lookAt = { text: card.reason, code: false };
      face.yes = yes();
      face.no = leave();
      const alt = (card.extras || [])[0];
      if (alt && alt.op) face.alt = { label: alt.label, effect: alt.why || "", key: "", run: { do: "op", op: alt.op } };
      break;
    }
    case "ask": {
      // A served card the web draws no card of its own for: the server's
      // words, its look-at line, and its key rule (never read from a label).
      const s = card.served;
      face.lookAt = card.reason ? { text: card.reason, code: false } : null;
      face.tone = s?.band === "trouble" ? "failed" : s?.band === "to_check" ? "done" : "attention";
      face.yes = card.approve.op ? { ...yes(), outward: !!s?.outward, careful: !!s?.careful } : null;
      if (face.yes && (face.yes.outward || face.yes.careful)) face.yes.key = "";
      // A Yes that may carry a note (a failed live check's Send it back):
      // one press sends it as it is; the note is a second way, never asked.
      const withNote: FaceButton[] =
        face.yes && s?.noteOptional
          ? [{ label: face.yes.label.replace(/(…|\.\.\.)$/, "") + " with a note...", effect: face.yes.effect, key: "", run: face.yes.run, note: { ask: "Your note goes to " + name + (s.liveCheck ? " with what the check saw." : "."), send: face.yes.label.replace(/(…|\.\.\.)$/, "") } }]
          : [];
      face.no = card.reject.op
        ? s?.noteRequired
          ? { ...leave(), note: { ask: "Why? " + (card.title ? name + " reads this." : "Say it in a few words."), send: card.reject.label.replace(/…$/, "") || "Send" } }
          : leave()
        : null;
      // Code MindFlock held back (backend core/setup_trust): no key answers
      // it until it was read (lib/approvalRead); its Yes never has one.
      if (s?.trust && face.no) face.no = { ...face.no, readFirst: true };
      face.rows = (s?.rows || []).map((r, i) => ({ key: String(i + 1), label: r.label, desc: "", run: { do: "op", op: { op: "extra", act: "card", id: s!.id, answer: r.op } } }));
      face.extras.push(...withNote);
      for (const x of card.extras || []) {
        if (!x.op) continue;
        const b: FaceButton = { label: x.label, effect: x.why || "", key: "", run: { do: "op", op: x.op } };
        // Open work's "It works" (it overrides what went wrong): a quiet
        // answer in sight, never the No with its cross, nor hidden in ⋯
        // (judge 10, newcomer 9).
        if (quietWorks(s, x.op)) face.quiet.push(b);
        else face.extras.push(b);
      }
      // Its only door is its session, when it has one: no words to send here.
      face.extras.push(...more.filter((b) => b.run.do === "open"));
      return face;
    }
  }
  face.extras.push(...more);
  return face;
}

/** Is this served extra open work's "It works" (`live_check` card, answer
 * `works`)? Drawn quiet, in sight, without a glyph. Pure. */
export function quietWorks(s: Pick<Served, "kind"> | null | undefined, op: unknown): boolean {
  const o = op as { op?: string; act?: string; answer?: string } | null;
  return s?.kind === "live_check" && !!o && o.op === "extra" && o.act === "card" && o.answer === "works";
}

/** The budget card's Yes ▾: its other raises, from the face's ⋯ items. */
export function yesMenu(card: Pick<DecisionCard, "kind">, face: CardFace): FaceButton[] {
  return card.kind === "budget" ? face.extras.filter((b) => b.run.do === "op") : [];
}

// --- The helper memory card's other answers ---------------------------------------------

/** "Allow it", "Keep restarting it" and "Change the allowance…" on the
 * helper memory card (outbox `helper_memory`), beside Restart it / Leave it
 * alone: the 0.24 card's four answers [Q12]. `used`: the keys already the
 * card's Yes and No. */
export function helperExtras(w: Pick<OutboxWaiting, "kind" | "actions" | "helper">, used: readonly string[]): DecisionExtra[] {
  if (w.kind !== "helper_memory" || !w.helper) return [];
  const a = new Set(w.actions || []);
  const out: DecisionExtra[] = [];
  const allow = w.helper.allow_mb;
  if (a.has("allow_helper") && !used.includes("allow_helper"))
    out.push({ label: "Allow it", op: { op: "wait", key: "allow_helper" }, why: allow ? "Lets it hold up to " + allow + " MB; MindFlock stops asking" : "Lets it hold what it settles at" });
  if (a.has("keep_helper") && !used.includes("keep_helper"))
    out.push({ label: "Keep restarting it", op: { op: "wait", key: "keep_helper" }, why: "MindFlock restarts it whenever it holds too much with nothing running" });
  if (a.has("budget_helper"))
    out.push({ label: "Change the allowance…", op: { op: "extra", act: "helper_budget", id: String(w.helper.id || ""), label: String(w.helper.label || "it") }, why: "Sets how much it may hold" });
  return out;
}

/** One of a card's extras whose op is not a route stop's, as a ⋯ item
 * (lib/cardFace `extraButton`), or null. */
export function extraOpButton(x: DecisionExtra): FaceButton | null {
  if (!x.op || (x.op.op !== "wait" && x.op.op !== "extra")) return null;
  const b: FaceButton = { label: x.label, effect: x.why || "", key: x.key || "", run: { do: "op", op: x.op } };
  if (x.op.op === "extra" && x.op.act === "helper_budget") b.note = { ask: "How much may " + x.op.label + " hold? (e.g. 800 MB or 2 GB)", send: "Set" };
  return b;
}

/** Does this op leave its card in the list (an agent check: the card waits
 * for that agent's verdict, at the back of the deck)? */
export function keepsCard(op: DecisionOp | null | undefined): boolean {
  return !!op && op.op === "extra" && op.act === "agent_check";
}

/** "Have an agent review it" on a card to check (SPEC §6.2's ⋯ extras;
 * 0.24's "Have an agent check all"). */
export function agentCheckButton(id: string): FaceButton {
  return {
    label: EXTRA_WORDS.agentReview,
    effect: "An agent checks every claim on a clean copy of the branch; the card stays until it reports",
    key: "",
    run: { do: "op", op: { op: "extra", act: "agent_check", id } },
  };
}

// --- Show on the canvas -------------------------------------------------------------------

/** "Show on the canvas" (R8): a route's card in ⋯ opens Routes › Canvas at
 * its session, the jump the canvas's old "What needs you" drawer had. */
export const CANVAS_BUTTON: FaceButton = { label: "Show on the canvas", effect: "Opens Routes › Canvas at this session", key: "", run: { do: "canvas" } };

export function canvasFits(card: Pick<DecisionCard, "title" | "device" | "flight" | "presence">): boolean {
  return !!card.title && !card.device && !!card.flight && card.presence !== "gone";
}

// --- Suggested replies in the note form ------------------------------------------------------

/** One-tap fills for a No's note (Q6): a few plain reasons per kind. A
 * question card's own answers come first (lib/decisions `questionChips`). */
export const NOTE_FILLS: Readonly<Partial<Record<DecisionKind, readonly string[]>>> = {
  permission: ["Not that command", "Ask me before you run it", "Do it another way"],
  question: ["Not yet", "Let's do it differently"],
  ready_to_check: ["Run the tests first", "Too big: split it up", "Not what I asked for"],
  route_step: ["Not done yet", "Try again"],
  route_paused: ["Wait for my review", "Not today"],
  ship: ["Run the tests first", "Change the message first"],
  ready_for_pr: ["Run the tests first", "Not ready for review"],
  plan: ["Smaller, please", "Keep to the files named"],
  setup: ["I'll run it myself", "Not on this computer"],
  scope: ["That file is off limits", "Find another way"],
  branch_moved: ["I'll rebase it myself", "Wait for their change to land"],
};

export function noteFills(kind: DecisionKind, chips: readonly string[] = []): string[] {
  const out = [...chips, ...(NOTE_FILLS[kind] || [])];
  return out.filter((x, i) => x && out.indexOf(x) === i).slice(0, 4);
}

// --- The ship card's message ------------------------------------------------------------------

/** The commit message typed over a ship card's (Q11), per card, until it
 * ships. The ship goes with it (lib/decisionsRun `ship_now`). */
const shipMessages = new Map<string, string>();
export const shipMessage = {
  get: (key: string): string | undefined => shipMessages.get(key),
  set: (key: string, text: string, original = ""): void => {
    const t = text.trim();
    if (t && t !== original.trim()) shipMessages.set(key, t);
    else shipMessages.delete(key);
  },
  clear: (key: string): void => void shipMessages.delete(key),
};
