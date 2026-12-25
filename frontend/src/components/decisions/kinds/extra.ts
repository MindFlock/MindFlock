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
 *   branch_moved  The branch moved                    Rebase and push · Not now…
 *                 (the row's behind: someone pushed to the branch)
 *   pr_checks     The PR's checks failed              Please fix it · Leave it
 *                 (the row's merge_state.checks)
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
import type { DecisionAction, DecisionCard, DecisionExtra, DecisionFamily, DecisionKind, DecisionSteer } from "../../../lib/decisions";
import type { CardFace, FaceButton, FaceTone } from "../../../lib/cardFace";
import type { StateTone } from "../../../lib/stateWords";
import { deviceOfTitle } from "../../../lib/needsYou";
import { BUTTON_WORDS } from "../../../lib/buttonWords";

// --- The kinds --------------------------------------------------------------------

export type ExtraKind = "setup" | "budget" | "scope" | "branch_moved" | "pr_checks";
export const EXTRA_KINDS: readonly ExtraKind[] = ["setup", "budget", "scope", "branch_moved", "pr_checks"];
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
};
export const EXTRA_TYPE_WORDS: Readonly<Record<ExtraKind, string>> = {
  setup: "Project setup",
  budget: "Budget",
  scope: "Outside its zone",
  branch_moved: "Branch moved",
  pr_checks: "PR checks",
};
export const EXTRA_KIND_WORDS: Readonly<Record<ExtraKind, string>> = {
  setup: "A project's commands waiting for your approval",
  budget: "A session stopped at its budget",
  scope: "An edit outside its zone the guard stopped",
  branch_moved: "A branch someone else pushed to",
  pr_checks: "A pull request whose checks failed",
};
export const EXTRA_TONE: Readonly<Record<ExtraKind, FaceTone>> = {
  setup: "attention",
  budget: "attention",
  scope: "attention",
  branch_moved: "attention",
  pr_checks: "failed",
};

// --- What the answers do ------------------------------------------------------------

/** An answer of one of these cards (lib/decisions `DecisionOp`). */
export type ExtraOp =
  | { op: "extra"; act: "setup_approve"; id: string; hash: string }
  | { op: "extra"; act: "setup_decline"; id: string; what: string }
  | { op: "extra"; act: "raise"; limit: number; hours: number }
  | { op: "extra"; act: "allow_file"; path: string }
  | { op: "extra"; act: "rebase_push" }
  | { op: "extra"; act: "fix_pr_checks" }
  | { op: "extra"; act: "helper_budget"; id: string; label: string };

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

const SETUP_WANTS: Readonly<Record<string, string>> = {
  setup: "Wants to run this project's setup",
  check: "Wants to run this project's checks",
  script: "Wants to run this project's pre-commit script",
};
const SETUP_WHAT: Readonly<Record<string, string>> = { setup: "its setup", check: "its checks", script: "its pre-commit script" };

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

/** A project's commands waiting for approval. */
export function setupCard(inst: Instance): DecisionCard | null {
  const st = inst.setup?.state === "approval" && inst.setup.approval ? inst.setup : inst.check?.state === "approval" ? (inst.check as typeof inst.setup) : null;
  const req = st?.approval;
  if (!req || !req.id) return null;
  const kind = req.kind || "setup";
  const what = SETUP_WHAT[kind] || "its commands";
  const lines = String(req.text || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  return {
    ...base(inst, "setup", "setup:" + req.id + "@" + req.hash, { label: "Setup", tone: "attention" }, SETUP_WANTS[kind] || SETUP_WANTS.setup, req.first_seen || 0),
    reason: req.repo ? "From " + req.repo + "’s own settings. Nothing of it has run." : "Nothing of it has run.",
    prep: { command: lines.join("\n") || undefined },
    approve: { label: "Approve and run", op: { op: "extra", act: "setup_approve", id: req.id, hash: req.hash }, why: "Runs " + what + " now; this exact text never asks again in " + (req.repo || "this project") },
    reject: { label: "Don't run", op: { op: "extra", act: "setup_decline", id: req.id, what }, why: "Nothing of it runs; the session goes on without " + what },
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
    reject: { label: "Not now…", op: { op: "dismiss" }, why: "Nothing changes; it asks again when the branch moves" },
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

const BUILDERS: Array<(inst: Instance, dismissed?: ReadonlySet<string> | null) => DecisionCard | null> = [setupCard, budgetCard, scopeCard, branchMovedCard, prChecksCard];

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
  if (card.reason && card.kind !== "setup") face.lookAt = null;
  switch (card.kind) {
    case "setup":
      if (card.prep.command) face.lookAt = { text: card.prep.command, code: true };
      face.yes = yes();
      face.no = { ...leave("Don't run…"), note: { ask: "Why not? " + name + " reads this and goes on without it.", send: "Don't run" } };
      break;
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
      face.no = { ...leave(), note: { ask: "What should " + name + " know? Nothing is rebased or pushed.", send: "Not now", prefix: "Not now: " } };
      break;
    case "pr_checks":
      if (card.reason) face.lookAt = { text: card.reason, code: false };
      face.yes = yes();
      face.no = leave();
      break;
  }
  face.extras.push(...more);
  return face;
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
