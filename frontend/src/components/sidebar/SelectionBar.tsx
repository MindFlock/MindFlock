/** The selection bar (SPEC §5.2.1, OD-86, OD-94): whatever you do to one
 * session from its row, to several at once.
 *
 * It sits WITH the list: the rail's head turns into it while anything is
 * selected (RailSelectionBar, drawn by ./SelectByState SelectionHead):
 *
 *   4 selected ▾ · Close · Delete… · ⋯ · ✕
 *
 * "4 selected ▾" is Select ▾ (more sets to add); Close and Delete… are on
 * the bar, never in a menu; ⋯ holds the rest: Message…, Sleep, Wake, Pause,
 * Move to ›, Put on a route ›, Hide and Delete missing…. Nothing is in two
 * places: the lower bar's middle draws the same verbs in a row
 * (SelectionBarView) only while the rail is hidden (a narrow window, or the
 * rail put away), and is not in the DOM otherwise.
 *
 *   3 selected · Message… · Sleep · Wake · Pause · Move to ▾ · Put on a route ▾ · Close · Delete… · ⋯ · Esc clears
 *
 * While the lower bar's is up it has the middle to itself: a view's own
 * tabs there (Routes' Saved · Running by itself · Canvas, Incoming's, Needs
 * you's) fold into the ▾ beside it. Rows are picked in the sidebar
 * (./rowPick: a lead with its workers, a computer's sessions; ./Selection:
 * Ctrl/⌘-click, Shift-click, Space, Shift+↑/↓, Ctrl+A; ./SelectByState:
 * Select ▾).
 *
 * Every button says, in its tooltip, how many of the selection it applies
 * to ("Puts 1 of them to sleep"), and is greyed with the reason when it
 * applies to none. Pressed, it acts on those and skips the rest, saying
 * which and why ("api-auth and docs-refresh are working").
 *
 *   Message…          one line in a panel that hangs from the bar over the
 *                     panes (it pushes nothing); Enter types the same words
 *                     into every selected session. The receipt counts: "3 of
 *                     3 sessions got it", naming any that could not take it.
 *   Sleep / Wake      the ones that are not working go to sleep; the
 *                     sleeping ones wake.
 *   Pause             each working one stops at the end of its turn (held
 *                     here until its turn ends, then paused: nothing lost).
 *   Move to ▾         the computers list of one session's Move to
 *                     (devices/MoveToMenu via ./DeviceGroups MoveManyButton).
 *   Put on a route ▾  Just the agent and the starred routes; each session
 *                     starts that route at once (`POST /api/flights/switch`),
 *                     or waits ready for Run while Experimental "Picked
 *                     routes wait for Run" is on (the toast says which, from
 *                     the answers), with one Undo for 10 s that puts every
 *                     one back.
 *   Close             the rows go at the click, one request closes them all
 *                     (`POST /api/instances/end`; a session on another
 *                     computer through that computer's own /close, which a
 *                     0.24.2 one has too), one Undo brings all back. The
 *                     list keeps its scroll place and the keyboard goes to
 *                     the next row (./railPlace).
 *                     It asks first, once, when closing would lose something
 *                     a single Close asks about: an agent mid-turn or asking
 *                     you, changes nobody committed, words typed in its box
 *                     and not sent, a lead whose workers
 *                     are not selected (they keep running unless ticked).
 *   Delete…           the ONE question (./DeleteConfirm DeleteAsk), also
 *                     the Delete key (Backspace on a Mac) with the keyboard
 *                     in the rail: what goes, by name only the ones that
 *                     would lose something (uncommitted or unmerged work, a
 *                     branch whose commits are nowhere else, an agent
 *                     mid-turn), then "Delete the N safe ones" / "Delete all
 *                     N" / "Keep them". The rows go at the click; one on a
 *                     computer that can't be reached comes back, named, with
 *                     why. A Delete has no Undo: the question says so.
 *   ⋯                 the rest, in the shared menu: Hide (their panes leave
 *                     Terminals; Undo), then behind a hairline Delete
 *                     missing… (only when a picked session's folder is
 *                     gone). On the rail's bar it also holds Message…,
 *                     Sleep, Wake, Pause, Move to › and Put on a route ›.
 *                     Nothing in the menu has a key of its own.
 *
 * Not here, on purpose: Rename, Open in its own window, History, Account and
 * Git act on one session and stay in its menu; Push, pull request and Merge
 * for several are never one press (each goes through its own check card).
 * No plain key sends work out of the machine from here.
 *
 * Esc closes the message line or the question first, then clears the
 * selection (./SelectByState SelectionHead). */

import { useEffect, useRef, useState, type Ref, type RefObject } from "react";
import { api, instApi } from "../../api/client";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { errMsg, firstLine } from "../../lib/format";
import { errorPop } from "../../lib/errorPop";
import { useExperiment } from "../../lib/experiments";
import { refreshFlights } from "../../lib/flightsApi";
import type { Flight } from "../../lib/flights";
import { isRemote } from "../../lib/playbooks";
import { actionCtx, sessionAction } from "../../lib/sessionActionTable";
import {
  beginEnd,
  endMany,
  endRefused,
  folderInUseText,
  forgetClosed,
  keptRunningText,
  pauseSession,
  rememberClosed,
  reopenClosed,
  sessionsWord,
  type EndManyResult,
} from "../../lib/sessionActions";
import { deriveSessionState, forceActivity } from "../../lib/sessionState";
import { retractToast, toast } from "../../lib/toast";
import { putBackWaiting } from "../../lib/launchGate";
import { noteSent } from "../../lib/tileState";
import { sleepSession, sleepWhy } from "../../lib/wake";
import { endSettled, holdWorking, patchInstance, queryClient, refreshInstances, releaseWorking, useFlightPlans, useInstances } from "../../state/queries";
import { displayName, useUi } from "../../state/store";
import { actionWord, type StateId } from "../../words";
import { FOLD, registerBarItem, type BarItemProps } from "../bars/registry";
import { JUST_THE_AGENT, JUST_THE_AGENT_LABEL, starredRoutes } from "../routes/RoutePicker";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { keptBranchText, type BranchRisk } from "../../lib/deleteCheck";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Popover } from "../ui/Popover";
import { Tooltip } from "../ui/Tooltip";
import { MoveManyButton } from "./DeviceGroups";
import { rowStatus } from "./rowStatus";
import { holdRailPlace, restoreSoon } from "./railPlace";
import { DeleteAsk } from "./DeleteConfirm";
import { pressDeleteMany, useSelectionPanel } from "./selectionPanel";
import { moveManyEntries } from "../devices/MoveToMenu";
import "./SelectionBar.css";

// ---- what is open on the bar --------------------------------------------------

export { pressDeleteMany, useSelectionPanel, type CloseAsk, type SelectionPanel } from "./selectionPanel";

// ---- who an action applies to ---------------------------------------------------

/** Why one session is skipped: "is working" / "are working". */
export interface Skip {
  title: string;
  /** Said of one ("is working") … */
  one: string;
  /** … and of several ("are working"). */
  many: string;
}

export interface Applies {
  apply: string[];
  skip: Skip[];
}

const why = (title: string, one: string, many: string): Skip => ({ title, one, many });
const WORKING = ["is working", "are working"] as const;
const ASKING = ["is asking you", "are asking you"] as const;
const ASLEEP = ["is already asleep", "are already asleep"] as const;
const AWAKE = ["is not asleep", "are not asleep"] as const;
const PAUSED = ["is paused", "are paused"] as const;
const ELSEWHERE = ["is on another computer", "are on other computers"] as const;
const ON_SCREEN = ["is on screen here", "are on screen here"] as const;
const NOT_WORKING = ["is not working", "are not working"] as const;
const NOT_RUNNING = ["is not running", "are not running"] as const;

/** What a judge needs to know of one selected session. */
export interface Judged {
  title: string;
  /** The status icon's state (./rowStatus). */
  state: StateId;
  /** This computer's own session (not another computer's row). */
  local: boolean;
  /** Its status ("running", "paused", …). */
  status: string;
  /** The row menu's Sleep / Wake / Pause are on for it. */
  canSleep: boolean;
  canWake: boolean;
  canPause: boolean;
  /** Why the row menu's Sleep is greyed ("" = it is not). */
  sleepWhy: string;
}

/** The facts of one session, from the same sources its row menu reads. */
export function judge(inst: Instance): Judged {
  const ctx = actionCtx(inst.title, { inst });
  return {
    title: inst.title,
    state: rowStatus(inst, deriveSessionState(inst)).state,
    local: !isRemote(inst) && !inst.title.includes("::"),
    status: String(inst.status || ""),
    canSleep: !!sessionAction("sleep").enabled(ctx),
    canWake: !!sessionAction("wake").enabled(ctx),
    canPause: !!sessionAction("pause").enabled(ctx),
    sleepWhy: sleepWhy(inst.title),
  };
}

function split(rows: readonly Judged[], skipOf: (r: Judged) => Skip | null): Applies {
  const out: Applies = { apply: [], skip: [] };
  for (const r of rows) {
    const s = skipOf(r);
    if (s) out.skip.push(s);
    else out.apply.push(r.title);
  }
  return out;
}

/** Sleep: the ones that are not working (nor asking you, nor asleep). Pure. */
export function sleepApplies(rows: readonly Judged[]): Applies {
  return split(rows, (r) => {
    if (r.state === "asleep") return why(r.title, ...ASLEEP);
    if (r.state === "working") return why(r.title, ...WORKING);
    if (r.state === "asks") return why(r.title, ...ASKING);
    if (!r.local) return why(r.title, ...ELSEWHERE);
    if (r.status === "paused") return why(r.title, ...PAUSED);
    if (r.sleepWhy) return why(r.title, ...ON_SCREEN);
    if (!r.canSleep) return why(r.title, ...NOT_RUNNING);
    return null;
  });
}

/** Wake: the sleeping ones. Pure. */
export function wakeApplies(rows: readonly Judged[]): Applies {
  return split(rows, (r) => {
    if (r.state !== "asleep") return why(r.title, ...AWAKE);
    if (!r.local) return why(r.title, ...ELSEWHERE);
    if (!r.canWake) return why(r.title, ...PAUSED);
    return null;
  });
}

/** Pause: the working ones (each stops at the end of its turn). Pure. */
export function pauseApplies(rows: readonly Judged[]): Applies {
  return split(rows, (r) => {
    if (r.state !== "working") return why(r.title, ...NOT_WORKING);
    if (!r.canPause) return why(r.title, ...PAUSED);
    return null;
  });
}

/** Put on a route: this computer's own sessions. Pure. */
export function routeApplies(rows: readonly Judged[]): Applies {
  return split(rows, (r) => (r.local ? null : why(r.title, ...ELSEWHERE)));
}

// ---- the words ------------------------------------------------------------------

/** "api-auth and docs-refresh are working, flaky-ci is asleep": the skipped
 * ones, by reason, in the order met. Pure. */
export function skippedLine(skip: readonly Skip[], name: (t: string) => string = displayName): string {
  const by = new Map<string, Skip[]>();
  for (const s of skip) by.set(s.one, [...(by.get(s.one) || []), s]);
  const parts: string[] = [];
  for (const group of by.values()) {
    const names = group.map((s) => name(s.title));
    const list = names.length === 1 ? names[0] : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
    parts.push(list + " " + (group.length === 1 ? group[0].one : group[0].many));
  }
  return parts.join(", ");
}

/** Why a button applies to none: "None of them can sleep now: 2 are
 * working, 1 is asleep". Pure. */
export function noneLine(lead: string, skip: readonly Skip[]): string {
  const by = new Map<string, Skip[]>();
  for (const s of skip) by.set(s.one, [...(by.get(s.one) || []), s]);
  const parts = [...by.values()].map((g) => g.length + " " + (g.length === 1 ? g[0].one : g[0].many));
  return parts.length ? lead + ": " + parts.join(", ") : lead;
}

/** "of them" counted: "1 of them", "all 3". Pure. */
export function ofThem(k: number, n: number): string {
  return k === n ? (n === 1 ? "it" : "all " + n) : k + " of them";
}

/** The tooltips, one per button. Pure. */
export function barTips(n: number, a: { sleep: Applies; wake: Applies; pause: Applies; route: Applies }, waitRun = false) {
  const k = (x: Applies) => x.apply.length;
  return {
    message: n === 1 ? "Write once; it gets it" : "Write once; all " + n + " get it",
    sleep: k(a.sleep)
      ? "Puts " + ofThem(k(a.sleep), n) + " to sleep (the ones that are not working). Each wakes on your next message"
      : noneLine(n === 1 ? "It can't sleep now" : "None of them can sleep now", a.sleep.skip),
    wake: k(a.wake) ? "Wakes " + ofThem(k(a.wake), n) : noneLine(n === 1 ? "It is not asleep" : "None of them is asleep", a.wake.skip),
    pause: k(a.pause)
      ? "Pauses " + ofThem(k(a.pause), n) + " at the end of " + (k(a.pause) === 1 ? "its" : "their") + " turn. Nothing is lost"
      : noneLine(n === 1 ? "It is not working" : "None of them is working", a.pause.skip),
    route: k(a.route)
      ? (waitRun ? "Each waits at that route's first stop for you to press Run" : "Each starts that route at its first stop, at once") +
        (k(a.route) < n ? " (" + ofThem(k(a.route), n) + ")" : "")
      : noneLine("They run on other computers: put them on a route there", a.route.skip),
    close: n === 1 ? "Closes this session. Its branch stays" : "Closes these " + n + " sessions. Their branches stay",
  };
}

/** The receipt of one message to several: "3 of 3 sessions got it", then
 * the ones that will get it later (queued: a question or the account limit
 * is on their screen) and each that could not take it, with why. Pure. */
export function receiptText(
  got: number,
  total: number,
  failed: ReadonlyArray<{ name: string; why: string }>,
  later: readonly string[] = [],
): string {
  const parts = [got + " of " + total + (total === 1 ? " session" : " sessions") + " got it"];
  if (later.length)
    parts.push(
      (later.length === 1 ? later[0] : later.slice(0, -1).join(", ") + " and " + later[later.length - 1]) +
        (later.length === 1 ? " gets it when it can take it" : " get it when they can take it"),
    );
  if (failed.length) parts.push(failed.map((f) => f.name + ": " + shortWhy(f.why)).join("; "));
  return parts.join(" · ");
}

/** A reason short enough for a toast line. */
export function shortWhy(msg: string, max = 80): string {
  const line = firstLine(msg) || "no reason given";
  return line.length > max ? line.slice(0, max - 1).trimEnd() + "…" : line;
}

/** What one done-and-skipped action says: "Put 1 of 3 to sleep · api-auth
 * and docs-refresh are working". Pure. */
export function doneLine(head: string, skip: readonly Skip[], name?: (t: string) => string): string {
  return skip.length ? head + " · " + skippedLine(skip, name) : head;
}

/** The bulk end toast's words: "Closed 4 sessions", or "Closed 3 of 4
 * sessions" when some stayed, plus the workers that stayed up. Pure. */
export function bulkEndText(verb: string, done: number, total: number, keptText: string | null): string {
  const n = done === total ? String(total) : `${done} of ${total}`;
  return `${verb} ${n} ${total === 1 ? "session" : "sessions"}` + (keptText ? " · " + keptText : "");
}

/** A failure card's body: each session with why ("a — reason; b — reason"). */
export function bulkFailText(failed: Array<{ name: string; why: string }>): string {
  return failed.map((f) => f.name + " — " + shortWhy(f.why)).join("; ");
}

// ---- what Close would lose ----------------------------------------------------------

/** What a Close of these would lose, one line per session, empty when
 * nothing: the cases a single Close asks about. Pure. */
export function closeRisks(rows: readonly Instance[], stateOf: (i: Instance) => StateId = (i) => rowStatus(i, deriveSessionState(i)).state): string[] {
  const out: string[] = [];
  for (const i of rows) {
    const st = stateOf(i);
    const un = (i.diff_stat as { uncommitted?: { files?: number } | null } | null | undefined)?.uncommitted;
    const files = Number(un?.files) || 0;
    const parts: string[] = [];
    if (st === "working") parts.push("is working: its turn stops");
    else if (st === "asks") parts.push("is asking you something: the question goes unanswered");
    if (files > 0) parts.push((parts.length ? "and has " : "has ") + files + (files === 1 ? " file" : " files") + " nobody committed (kept in its folder)");
    // Words typed into its box and not sent (backend core/draft.py): the
    // agent's process ends with the session, and they with it (walk F20).
    if (i.draft && Number(i.draft.at) > 0)
      parts.push((files > 0 ? "and " : parts.length ? "and has " : "has ") + "words typed in its box and not sent (they go with it)");
    if (parts.length) out.push(displayName(i.title) + " " + parts.join(" "));
  }
  return out;
}

/** Workers of the selected leads that are not selected themselves. Pure. */
export function unpickedWorkers(picked: readonly string[], all: readonly Pick<Instance, "title" | "parent" | "pending">[]): string[] {
  const set = new Set(picked);
  return all.filter((i) => !i.pending && i.parent && set.has(i.parent) && !set.has(i.title)).map((i) => i.title);
}

// ---- the ⋯ menu: Hide, Delete missing…, Delete… ------------------------------------

const HIDDEN = ["is already hidden", "are already hidden"] as const;
const HAS_FOLDER = ["still has its folder", "still have their folders"] as const;

/** Hide (its pane leaves Terminals; it keeps running): every picked session
 * not hidden already. Pure. */
export function hideApplies(rows: readonly Pick<Instance, "title">[], hidden: ReadonlySet<string>): Applies {
  const apply: string[] = [];
  const skip: Skip[] = [];
  for (const r of rows) {
    if (hidden.has(r.title)) skip.push(why(r.title, ...HIDDEN));
    else apply.push(r.title);
  }
  return { apply, skip };
}

/** Delete missing…: the picked sessions whose folder is gone. Pure. */
export function missingApplies(rows: readonly Pick<Instance, "title" | "workspace_missing">[]): Applies {
  const apply: string[] = [];
  const skip: Skip[] = [];
  for (const r of rows) {
    if (r.workspace_missing) apply.push(r.title);
    else skip.push(why(r.title, ...HAS_FOLDER));
  }
  return { apply, skip };
}

/** What a Delete of these loses that Close would keep, one line per
 * session: changes nobody committed and commits that are not merged. A
 * session working in place keeps its folder and branch, so it loses
 * neither. Pure. */
export function deleteRisks(rows: readonly Pick<Instance, "title" | "in_place" | "diff_stat" | "stage" | "pr_merged">[]): string[] {
  const out: string[] = [];
  for (const i of rows) {
    if (i.in_place) continue;
    const files = Number(i.diff_stat?.uncommitted?.files) || 0;
    const parts: string[] = [];
    if (files > 0) parts.push("has " + files + (files === 1 ? " file" : " files") + " nobody committed");
    if (i.stage === "committed") parts.push((parts.length ? "and " : "has ") + "commits that were never pushed: they go with its branch");
    else if ((i.stage === "pushed" || i.stage === "pr") && !i.pr_merged)
      parts.push((parts.length ? "and " : "has ") + "work that is not merged yet (the pushed copy stays)");
    if (parts.length) out.push(displayName(i.title) + " " + parts.join(" "));
  }
  return out;
}

/** The ⋯ menu's words, one per entry, by the bar's tooltip rule. Pure. */
export function moreTips(n: number, a: { hide: Applies; missing: Applies }) {
  const k = (x: Applies) => x.apply.length;
  return {
    hide: k(a.hide)
      ? doneLine("Hides " + (k(a.hide) === 1 ? "its pane" : "the panes of " + ofThem(k(a.hide), n)) + " from Terminals; " + (k(a.hide) === 1 ? "it keeps" : "they keep") + " running · Undo", a.hide.skip)
      : noneLine(n === 1 ? "It is hidden already" : "All of them are hidden already", a.hide.skip),
    missing: k(a.missing)
      ? doneLine("Removes " + ofThem(k(a.missing), n) + " from the list: " + (k(a.missing) === 1 ? "its folder is" : "their folders are") + " gone (asks first)", a.missing.skip)
      : "",
    delete:
      (n === 1 ? "Deletes it: its folder and branch go" : "Deletes all " + n + ": their folders and branches go") +
      ", uncommitted changes included (asks first)",
  };
}

/** The ⋯ menu: Hide, then a hairline, then Delete missing… (only when a
 * picked session's folder is gone) and Delete…. No entry has a key of its
 * own, and the first focus is Hide, never a Delete. Pure. */
export function moreEntries(
  n: number,
  a: { hide: Applies; missing: Applies },
  run: { hide(): void; missing(): void; delete(): void },
): MenuEntry[] {
  const tips = moreTips(n, a);
  const out: MenuEntry[] = [
    { id: "more.hide", label: "Hide", sub: tips.hide, disabled: a.hide.apply.length ? undefined : "hidden already", onSelect: run.hide },
    { kind: "group" },
  ];
  if (a.missing.apply.length)
    out.push({ id: "more.cleanmissing", label: "Delete missing…", icon: "trash", sub: tips.missing, danger: true, onSelect: run.missing });
  out.push({ id: "more.delete", label: "Delete…", icon: "trash", sub: tips.delete, danger: true, onSelect: run.delete });
  return out;
}

// ---- doing it -----------------------------------------------------------------------

const UNDO_MS = 10_000;
/** Closing several: long enough to read whose sessions went and decide to
 * bring them back (walk F21: gone in ~10 s while you looked). */
const CLOSE_UNDO_MS = 30_000;

/** Sessions waiting for their turn to end, to be paused then. */
const pauseAtTurnEnd = new Set<string>();
let pauseWatch: (() => void) | null = null;

const working = (i: Instance) => rowStatus(i, deriveSessionState(i)).state === "working";

/** Pause each of `titles` at the end of its turn: now, if it is not working
 * any more; else held here and paused the moment its row stops working. */
export function pauseWhenTurnEnds(titles: readonly string[]): void {
  for (const t of titles) pauseAtTurnEnd.add(t);
  const sweep = () => {
    const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
    for (const t of [...pauseAtTurnEnd]) {
      const r = rows.find((i) => i.title === t);
      if (!r) pauseAtTurnEnd.delete(t);
      else if (!working(r)) {
        pauseAtTurnEnd.delete(t);
        void pauseSession(t);
      }
    }
    if (!pauseAtTurnEnd.size && pauseWatch) {
      pauseWatch();
      pauseWatch = null;
    }
  };
  if (!pauseWatch) pauseWatch = queryClient.getQueryCache().subscribe((ev) => {
    if (ev?.query?.queryKey?.[0] === "instances") sweep();
  });
  sweep();
}

/** Whether a pause waits for this session's turn to end. */
export function pauseWaiting(title: string): boolean {
  return pauseAtTurnEnd.has(title);
}

/** One send: "" when it was typed in, "queued" when the server holds it
 * for later (a question or the account limit on screen), else why not. */
async function sendOne(title: string, text: string): Promise<string> {
  holdWorking(title);
  try {
    const r = await instApi<{ queued?: boolean } | null>(title, "/send", { json: { text, dialog_safe: true } });
    if (r?.queued) {
      releaseWorking(title);
      return QUEUED;
    }
    noteSent(title, text);
    return "";
  } catch (err) {
    releaseWorking(title);
    return errMsg(err);
  }
}

const QUEUED = "\u0000queued";

/** Type `text` into every one of `titles`; one receipt for all. */
export async function messageMany(
  titles: readonly string[],
  text: string,
): Promise<{ got: string[]; later: string[]; failed: { title: string; why: string }[] }> {
  const t = text.trim();
  const got: string[] = [];
  const later: string[] = [];
  const failed: { title: string; why: string }[] = [];
  if (!t || !titles.length) return { got, later, failed };
  const answers = await Promise.all(titles.map((x) => sendOne(x, t).then((w) => ({ x, w }))));
  for (const a of answers) {
    if (!a.w) got.push(a.x);
    else if (a.w === QUEUED) later.push(a.x);
    else failed.push({ title: a.x, why: a.w });
  }
  toast(
    receiptText(
      got.length,
      titles.length,
      failed.map((f) => ({ name: displayName(f.title), why: f.why })),
      later.map(displayName),
    ),
    {
      title: got.length ? "Got it: " + got.map(displayName).join(", ") : undefined,
      error: !got.length && !later.length,
      duration: failed.length || later.length ? 8000 : undefined,
    },
  );
  return { got, later, failed };
}

async function sleepMany(a: Applies, n: number) {
  const done = await Promise.all(a.apply.map((t) => sleepSession(t)));
  const k = done.filter(Boolean).length;
  if (k || a.skip.length) toast(doneLine("Put " + ofThem(k, n) + " to sleep", a.skip));
}

async function wakeMany(a: Applies, n: number) {
  const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
  const failed: { name: string; why: string }[] = [];
  let k = 0;
  await Promise.all(
    a.apply.map(async (t) => {
      const before = rows.find((r) => r.title === t)?.sleeping ?? null;
      patchInstance(t, { sleeping: null });
      try {
        await instApi(t, "/wake", { method: "POST" });
        forceActivity(t, "idle");
        k += 1;
      } catch (err) {
        if (before) patchInstance(t, { sleeping: before });
        failed.push({ name: displayName(t), why: errMsg(err) });
      }
    }),
  );
  void refreshInstances();
  const head = doneLine("Waking " + ofThem(k, n) + "…", a.skip);
  toast(failed.length ? head + " · couldn't wake " + bulkFailText(failed) : head, { duration: failed.length ? 8000 : undefined, error: failed.length > 0 });
}

function pauseMany(a: Applies, n: number) {
  pauseWhenTurnEnds(a.apply);
  const k = a.apply.length;
  toast(doneLine((k === n && n > 1 ? "All " + n : String(k)) + " will pause at the end of " + (k === 1 ? "its" : "their") + " turn", a.skip));
}

/** What putting several on a route did, said as it happened: `started`
 * ran at once, `waiting` wait ready for Run (Settings › Experimental
 * "Picked routes wait for Run" is on where they run), of `n` selected.
 * "Started Ship it on all 3" · "Put all 3 on Ship it. Each waits for you to
 * press Run" · "Started Ship it on 2 of them · 1 waits for you to press
 * Run". Pure. */
export function routeManyHead(name: string, started: number, waiting: number, n: number): string {
  if (!waiting) return "Started " + name + " on " + ofThem(started, n);
  const k = started + waiting;
  if (!started) return "Put " + ofThem(k, n) + " on " + name + ". " + (k === 1 ? "It waits" : "Each waits") + " for you to press Run";
  return "Started " + name + " on " + ofThem(started, n) + " · " + waiting + (waiting === 1 ? " waits" : " wait") + " for you to press Run";
}

type SwitchUndo = { title: string; back_to: string; lane: string };
type SwitchAnswer = { flight: Flight | null; from: string; route: string; undo: SwitchUndo | null };

/** Put every one of `a.apply` on route `planId` at once (the route switch:
 * it starts at its first stop after the agent's own); one toast, one Undo
 * for 10 s that puts each back where it was. */
export async function routeMany(a: Applies, n: number, planId: string, name: string) {
  const undos: SwitchUndo[] = [];
  const failed: { name: string; why: string }[] = [];
  // The server decides whether a picked route starts now or waits ready for
  // Run (backend flights.picked_start_on): count what each answer says.
  let waiting = 0;
  await Promise.all(
    a.apply.map(async (t) => {
      try {
        const d = await api<SwitchAnswer>("/api/flights/switch", { json: { title: t, plan_id: planId } });
        if (d?.undo) undos.push(d.undo);
        if (d?.flight?.state === "ready") waiting += 1;
      } catch (err) {
        failed.push({ name: displayName(t), why: errMsg(err) });
      }
    }),
  );
  void refreshFlights();
  void refreshInstances();
  const k = a.apply.length - failed.length;
  const head = planId === JUST_THE_AGENT ? ofThem(k, n).replace(/^./, (c) => c.toUpperCase()) + " on " + JUST_THE_AGENT_LABEL : routeManyHead(name, k - waiting, waiting, n);
  let text = doneLine(head, a.skip);
  if (failed.length) text += " · couldn't start on " + bulkFailText(failed);
  toast(text, {
    duration: UNDO_MS,
    error: !k,
    action: undos.length
      ? {
          label: "Undo",
          ariaLabel: "Undo: put " + sessionsWord(undos.length) + " back on the route " + (undos.length === 1 ? "it was" : "they were") + " on",
          onClick: () =>
            void Promise.all(undos.map((u) => api("/api/flights/switch", { json: u }).catch(() => null))).then(() => {
              void refreshFlights();
              void refreshInstances();
            }),
        }
      : undefined,
  });
}

/** Close every one of `titles`: the rows go at the click, one request, one
 * toast whose Undo brings all of them back (each is on the Ctrl+Shift+T
 * stack too). The answer then says how many really closed; the ones the
 * server refused come back. `send` is the request (default the bulk end;
 * closing a team sends `POST …/team/close`, grid/TeamTab closeTeam). */
export async function closeMany(
  titles: readonly string[],
  send: (list: string[]) => Promise<EndManyResult> = (list) => endMany("close", list),
) {
  const list = titles.slice();
  if (!list.length) return;
  const place = holdRailPlace(list);
  const before = beginEnd(list);
  const request = send(list);
  let closed = list.slice();
  let waited = new Set<string>();
  const closedToast = (text: string) =>
    toast(text, {
      action: {
        label: "Undo",
        // Chained on the request: an Undo pressed before the answer waits
        // for it, then reopens what really closed.
        onClick: () =>
          void request.then(() => {
            // One that was waiting for a slot goes back in the queue.
            reopenClosed(closed.filter((t) => !waited.has(t)));
            for (const t of closed) if (waited.has(t)) void putBackWaiting(t);
          }),
        ariaLabel: "Undo closing " + sessionsWord(closed.length),
      },
      title: "Reopen them — click to Undo (Ctrl+Shift+T reopens one at a time)",
      duration: CLOSE_UNDO_MS,
    });
  const said = bulkEndText("Closed", list.length, list.length, null);
  for (const t of list) rememberClosed(t);
  closedToast(said);
  useUi.getState().setBulk(list, false);
  restoreSoon(place);
  const res = await request;
  const done = new Set(res.done);
  waited = new Set(res.waited || []);
  for (const t of waited) forgetClosed(t);
  // Everything the server closed comes back with the Undo.
  closed = [...list.filter((t) => done.has(t)), ...res.done.filter((t) => !list.includes(t))];
  const refused = before.filter((b) => !done.has(b.title));
  for (const b of refused) forgetClosed(b.title);
  const keptText = keptRunningText({ children: new Array(res.kept).fill("") });
  if (refused.length || keptText) {
    // The words said at the click were not the whole story: say it again.
    retractToast(said);
    const text = bulkEndText("Closed", res.done.length, list.length, keptText);
    if (res.done.length) closedToast(text);
    else toast(text, { duration: keptText ? 5000 : undefined });
  }
  if (res.failed.length)
    errorPop("Close failed for " + sessionsWord(res.failed.length), bulkFailText(res.failed.map((f) => ({ name: displayName(f.title), why: f.why }))));
  await Promise.all([endRefused(refused), endSettled(res.done)]);
}

/** Hide the panes of every one it applies to from Terminals (the sessions
 * keep running, their rows stay); one toast whose Undo shows them all
 * again. */
export function hideMany(a: Applies, n: number) {
  const hid = a.apply.slice();
  if (!hid.length) return;
  const s = useUi.getState();
  for (const t of hid) {
    s.setHidden(t, true);
    if (s.focused === t) s.setFocused(null);
  }
  s.setBulk(hid, false);
  toast("Hid " + sessionsWord(hid.length), {
    action: {
      label: "Undo",
      onClick: () => {
        const st = useUi.getState();
        for (const t of hid) st.setHidden(t, false);
      },
      ariaLabel: "Undo hiding " + sessionsWord(hid.length),
    },
    title: hid.length < n ? doneLine("Hid " + ofThem(hid.length, n), a.skip) : undefined,
    duration: UNDO_MS,
  });
}

/** Delete (or, for `cleanmissing`, drop the ones whose folder is gone):
 * the rows go at the click and one request ends them all. No Undo: the
 * question said so. A folder another session holds keeps its row and is
 * named on a card. */
export async function deleteMany(kind: "delete" | "cleanmissing", titles: readonly string[], deleteBranch = false, risks: BranchRisk[] = []) {
  const list = titles.slice();
  if (!list.length) return;
  const place = holdRailPlace(list);
  const before = beginEnd(list);
  const request = endMany(kind, list, deleteBranch);
  // A branch whose commits are nowhere else stays without the tick: said.
  const stays = keptBranchText(risks, deleteBranch);
  const said = bulkEndText("Deleted", list.length, list.length, null) + (stays ? " · " + stays.charAt(0).toUpperCase() + stays.slice(1) : "");
  toast(said);
  useUi.getState().setBulk(list, false);
  restoreSoon(place);
  const res = await request;
  const done = new Set(res.done);
  const refused = before.filter((b) => !done.has(b.title));
  const keptText = keptRunningText({ children: new Array(res.kept).fill("") });
  if (refused.length || keptText) {
    retractToast(said);
    toast(bulkEndText("Deleted", res.done.length, list.length, keptText), { duration: keptText ? 5000 : undefined });
  }
  if (res.inUse.length) errorPop("Some folders are in use", folderInUseText(res.inUse));
  const failed = res.failed.filter((f) => !/^Folder in use by /.test(f.why));
  if (failed.length)
    errorPop("Delete failed for " + sessionsWord(failed.length), bulkFailText(failed.map((f) => ({ name: displayName(f.title), why: f.why }))));
  await Promise.all([endRefused(refused), endSettled(res.done)]);
}

/** The Delete question's "Keep it": its first focus, so an Enter after the
 * menu's never deletes (the same as a row's Delete, ./SessionMenu). */
const KEEP_FOCUS = {
  get current() {
    if (typeof document === "undefined") return null;
    const all = document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel");
    return all[all.length - 1] ?? null;
  },
} as RefObject<HTMLElement | null>;

// ---- the bar --------------------------------------------------------------------

function BarVerb({ label, tip, off, onPress, id, more, btnRef, ...rest }: {
  label: string;
  tip: string;
  off?: boolean;
  onPress: () => void;
  id: string;
  more?: boolean;
  btnRef?: Ref<HTMLButtonElement>;
  "aria-haspopup"?: "menu" | "dialog";
  "aria-expanded"?: boolean;
}) {
  // aria-disabled, not disabled: a greyed button still shows its tooltip,
  // and the tooltip is where it says why.
  return (
    <Tooltip label={tip}>
      <button
        ref={btnRef}
        type="button"
        id={id}
        className={"mf-bar-btn mf-selbar-btn" + (off ? " is-off" : "")}
        aria-disabled={off || undefined}
        aria-description={off ? tip : undefined}
        onClick={() => {
          if (!off) onPress();
        }}
        {...rest}
      >
        <span className="mf-bar-label">{label}</span>
        {more && <Icon name="chev-d" size={12} />}
      </button>
    </Tooltip>
  );
}

function MessageLine({ titles, anchor, onClose }: { titles: string[]; anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const t = setTimeout(() => input.current?.focus(), 0);
    return () => clearTimeout(t);
  }, []);
  const n = titles.length;
  const send = async () => {
    if (!text.trim() || busy) return;
    setBusy(true);
    await messageMany(titles, text);
    setBusy(false);
    onClose();
  };
  return (
    <Popover title={"Message " + sessionsWord(n)} anchor={{ ref: anchor }} onClose={onClose} width={520} className="mf-selbar-msg">
      <div className="mf-selbar-msg-row">
        <Field
          value={text}
          onChange={setText}
          inputRef={input}
          label={"Message for the " + sessionsWord(n)}
          placeholder={"One message for " + titles.map(displayName).join(", ")}
          className="mf-selbar-msg-field"
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <Button variant="primary" size="sm" disabled={!text.trim() || busy} onClick={() => void send()} kbd="↵">
          {"Send to " + n}
        </Button>
      </div>
    </Popover>
  );
}

function RouteMenu({ a, n, anchor, onClose }: { a: Applies; n: number; anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const { data: plans } = useFlightPlans(true);
  const waitRun = useExperiment("wait-run");
  const starred = starredRoutes(plans);
  const entries: MenuEntry[] = [
    { id: "route." + JUST_THE_AGENT, label: "No route: " + JUST_THE_AGENT_LABEL.toLowerCase(), icon: "stop-agent", shortcut: "0", onSelect: () => void routeMany(a, n, JUST_THE_AGENT, JUST_THE_AGENT_LABEL) },
    ...starred.map((p, i): MenuEntry => ({
      id: "route." + p.id,
      label: p.name,
      icon: "route",
      shortcut: i < 9 ? String(i + 1) : undefined,
      onSelect: () => void routeMany(a, n, p.id, p.name),
    })),
    { kind: "group", label: (waitRun ? "Each waits at the route's first stop for you to press Run" : "Each starts the route at its first stop now") + " · Undo for 10 s" },
  ];
  const head = "Put " + sessionsWord(a.apply.length) + " on a route";
  return <Menu label={head} head={{ icon: "route", title: head }} anchor={{ ref: anchor }} entries={entries} onClose={onClose} width={300} />;
}

/** The rail is on screen: its head is the selection bar, and the lower
 * bar draws none (the same verbs are never in two places). */
export function railShown(ui: { sidebarHidden: boolean; narrow: boolean } = useUi.getState()): boolean {
  return !ui.sidebarHidden && !ui.narrow;
}

export function SelectionBar({ folded }: BarItemProps) {
  const { data: instances = [] } = useInstances();
  const picked = useUi((s) => s.bulkSelected);
  const rail = useUi((s) => railShown(s));
  // Nothing selected: nothing drawn, and nothing left open.
  const rows = instances.filter((i) => !i.pending && picked.has(i.title));
  const n = rows.length;
  useEffect(() => {
    if (!n && useSelectionPanel.getState().panel) useSelectionPanel.getState().set(null);
  }, [n]);
  if (!n || rail) return null;
  return <SelectionBarView rows={rows} instances={instances} folded={folded} />;
}

/** The selected sessions that are drawn, live (pending rows left out). */
export function useSelectedRows(): { rows: Instance[]; instances: Instance[] } {
  const { data: instances = [] } = useInstances();
  const picked = useUi((s) => s.bulkSelected);
  return { rows: instances.filter((i) => !i.pending && picked.has(i.title)), instances };
}

/** Close for the selection: at once when it loses nothing, else the one
 * Close question (an agent mid-turn or asking, uncommitted files, a lead's
 * workers that are not selected). */
export function pressCloseMany(rows: readonly Instance[], instances: readonly Instance[]): void {
  const titles = rows.map((i) => i.title);
  if (!titles.length) return;
  const risks = closeRisks(rows);
  const workers = unpickedWorkers(titles, instances);
  if (!risks.length && !workers.length) {
    void closeMany(titles);
    return;
  }
  useSelectionPanel.getState().setAsk({ titles, risks, workers });
  useSelectionPanel.getState().set("close");
}

/** The status icon's state of a session, by title (the Delete question's
 * "mid-turn"). */
function stateByTitle(rows: readonly Instance[]): (title: string) => string {
  const by = new Map(rows.map((i) => [i.title, rowStatus(i, deriveSessionState(i)).state as string]));
  return (t) => by.get(t) || "";
}

/** The questions the selection asks (Close, Delete, Delete missing): drawn
 * by whichever bar is up, one at a time. */
export function SelectionDialogs({ rows }: { rows: Instance[] }) {
  const panel = useSelectionPanel((s) => s.panel);
  const setPanel = useSelectionPanel((s) => s.set);
  const ask = useSelectionPanel((s) => s.ask);
  const setAsk = useSelectionPanel((s) => s.setAsk);
  const [withWorkers, setWithWorkers] = useState(false);
  useEffect(() => {
    if (panel === "close") setWithWorkers(false);
  }, [panel]);
  const m = missingApplies(rows);
  const missingTitles = m.apply;
  return (
    <>
      {panel === "delete" && rows.length > 0 && (
        <DeleteAsk
          rows={rows}
          stateOf={stateByTitle(rows)}
          initialFocus={KEEP_FOCUS}
          onCancel={() => setPanel(null)}
          onConfirm={(go, deleteBranch, risks) => {
            setPanel(null);
            void deleteMany("delete", go, deleteBranch, risks);
          }}
        />
      )}
      {panel === "cleanmissing" && missingTitles.length > 0 && (
        <Confirm
          title={"Delete " + sessionsWord(missingTitles.length) + " whose folder is gone?"}
          body={
            (missingTitles.length === 1 ? displayName(missingTitles[0]) + " is" : missingTitles.map(displayName).join(", ") + " are") +
            " removed from the list." +
            (m.skip.length ? " " + skippedLine(m.skip) + (m.skip.length === 1 ? ", so it stays." : ", so they stay.") : "")
          }
          verb={"Delete " + sessionsWord(missingTitles.length)}
          destructive
          initialFocus={KEEP_FOCUS}
          onCancel={() => setPanel(null)}
          onConfirm={() => {
            setPanel(null);
            void deleteMany("cleanmissing", missingTitles);
          }}
        />
      )}
      {panel === "close" && ask && (
        <Confirm
          title={"Close " + sessionsWord(ask.titles.length) + "?"}
          body={
            <>
              {ask.risks.length > 0 && (
                <ul className="mf-selbar-risks">
                  {ask.risks.map((r) => (
                    <li key={r}>{r}.</li>
                  ))}
                </ul>
              )}
              {(ask.titles.length === 1 ? "Its branch stays" : "Their branches stay") + " on disk. One Undo brings " + (ask.titles.length === 1 ? "it" : "them all") + " back."}
            </>
          }
          verb={"Close " + sessionsWord(ask.titles.length + (withWorkers ? ask.workers.length : 0))}
          destructive
          onCancel={() => {
            setAsk(null);
            setPanel(null);
          }}
          onConfirm={() => {
            const go = withWorkers ? [...ask.titles, ...ask.workers] : ask.titles;
            setAsk(null);
            setPanel(null);
            void closeMany(go);
          }}
        >
          {ask.workers.length > 0 && (
            <label className="mf-selbar-workers">
              <input type="checkbox" checked={withWorkers} onChange={(e) => setWithWorkers(e.target.checked)} />
              {" Also close " + (ask.workers.length === 1 ? "the 1 worker" : "their " + ask.workers.length + " workers") + " (otherwise " + (ask.workers.length === 1 ? "it keeps" : "they keep") + " running as sessions of their own)"}
            </label>
          )}
        </Confirm>
      )}
    </>
  );
}

/** The rail bar's ⋯: what the bar does not show, each greyed with why when
 * it applies to none. Pure but for the actions it runs. */
export function railMoreEntries(
  rows: readonly Instance[],
  a: { sleep: Applies; wake: Applies; pause: Applies; route: Applies },
  m: { hide: Applies; missing: Applies },
  tips: ReturnType<typeof barTips>,
  run: { message(): void; routes: MenuEntry[]; hide(): void; missing(): void },
): MenuEntry[] {
  const n = rows.length;
  const titles = rows.map((i) => i.title);
  const off = (x: Applies, why: string) => (x.apply.length ? undefined : why);
  const out: MenuEntry[] = [
    { id: "more.message", label: actionWord("message"), icon: "send", sub: tips.message, onSelect: run.message },
    { id: "more.sleep", label: actionWord("sleep"), icon: "moon", sub: tips.sleep, disabled: off(a.sleep, "none can sleep now"), onSelect: () => void sleepMany(a.sleep, n) },
    { id: "more.wake", label: actionWord("wake"), sub: tips.wake, disabled: off(a.wake, "none is asleep"), onSelect: () => void wakeMany(a.wake, n) },
    { id: "more.pause", label: actionWord("pause"), sub: tips.pause, disabled: off(a.pause, "none is working"), onSelect: () => pauseMany(a.pause, n) },
    { id: "more.move", label: "Move to", icon: "k-move", submenu: moveManyEntries(titles, () => useUi.getState().setBulkMode(false)) },
    { id: "more.route", label: "Put on a route", icon: "route", sub: tips.route, disabled: off(a.route, "they run on other computers"), submenu: a.route.apply.length ? run.routes : undefined },
    { kind: "group" },
    ...moreEntries(n, m, { hide: run.hide, missing: run.missing, delete: () => pressDeleteMany() }).filter((e) => !("id" in e) || e.id !== "more.delete"),
  ];
  return out;
}

/** The route entries for the selection (Just the agent, then the starred
 * routes), as RouteMenu shows them. */
function useRouteEntries(a: Applies, n: number): MenuEntry[] {
  const { data: plans } = useFlightPlans(true);
  const starred = starredRoutes(plans);
  return [
    { id: "route." + JUST_THE_AGENT, label: "No route: " + JUST_THE_AGENT_LABEL.toLowerCase(), icon: "stop-agent", onSelect: () => void routeMany(a, n, JUST_THE_AGENT, JUST_THE_AGENT_LABEL) },
    ...starred.map((p): MenuEntry => ({ id: "route." + p.id, label: p.name, icon: "route", onSelect: () => void routeMany(a, n, p.id, p.name) })),
  ];
}

/** The rail's selection bar (in its head, ./SelectByState SelectionHead):
 * Close · Delete… · ⋯, after the head's "4 selected ▾" and before its ✕.
 * The Delete key opens the same question. */
export function RailSelectionBar() {
  const { rows, instances } = useSelectedRows();
  const panel = useSelectionPanel((s) => s.panel);
  const setPanel = useSelectionPanel((s) => s.set);
  const more = useMenuTrigger<HTMLButtonElement>();
  const hiddenSet = useUi((s) => s.hidden);
  const waitRun = useExperiment("wait-run");
  const n = rows.length;
  const judged = rows.map(judge);
  const a = { sleep: sleepApplies(judged), wake: wakeApplies(judged), pause: pauseApplies(judged), route: routeApplies(judged) };
  const tips = barTips(n, a, waitRun);
  const m = { hide: hideApplies(rows, hiddenSet), missing: missingApplies(rows) };
  const routes = useRouteEntries(a.route, n);
  useEffect(() => {
    if (!n && useSelectionPanel.getState().panel) useSelectionPanel.getState().set(null);
  }, [n]);
  const titles = rows.map((i) => i.title);
  const delTip =
    (n === 1 ? "Deletes it: its folder goes" : "Deletes all " + n + ": their folders go") +
    "; first it names any that would lose work, and offers to delete only the safe ones";
  return (
    <>
      <Tooltip label={tips.close}>
        <button
          type="button"
          id="rail-sel-close"
          className={"mf-railsel-btn" + (n ? "" : " is-off")}
          aria-disabled={!n || undefined}
          onClick={() => n && pressCloseMany(rows, instances)}
        >
          Close
        </button>
      </Tooltip>
      <Tooltip label={delTip} kbd="Del">
        <button
          type="button"
          id="rail-sel-delete"
          className={"mf-railsel-btn mf-railsel-delete" + (n ? "" : " is-off")}
          aria-disabled={!n || undefined}
          aria-haspopup="dialog"
          onClick={() => n && pressDeleteMany()}
        >
          Delete…
        </button>
      </Tooltip>
      <Tooltip label={"More for the " + sessionsWord(n) + ": Message, Sleep, Wake, Pause, Move, Route, Hide"}>
        <button
          ref={more.triggerProps.ref}
          type="button"
          id="rail-sel-more"
          className={"mf-railsel-btn mf-railsel-more" + (n ? "" : " is-off")}
          aria-label={"More for the " + sessionsWord(n)}
          aria-haspopup="menu"
          aria-expanded={more.open}
          aria-disabled={!n || undefined}
          onClick={() => n && more.triggerProps.onClick()}
        >
          <Icon name="more" size={16} />
        </button>
      </Tooltip>
      {more.open && n > 0 && (
        <Menu
          label={"More for the " + sessionsWord(n)}
          anchor={{ ref: more.triggerProps.ref }}
          align="end"
          entries={railMoreEntries(rows, a, m, tips, {
            message: () => setPanel("message"),
            routes,
            hide: () => hideMany(m.hide, n),
            missing: () => setPanel("cleanmissing"),
          })}
          onClose={more.close}
          width={320}
        />
      )}
      {panel === "message" && n > 0 && <MessageLine titles={titles} anchor={more.triggerProps.ref} onClose={() => setPanel(null)} />}
      <SelectionDialogs rows={rows} />
    </>
  );
}

/** The lower bar's selection bar for these selected `rows` (`instances`:
 * every session, for a lead's workers), while the rail is hidden. */
export function SelectionBarView({ rows, instances, folded }: { rows: Instance[]; instances: readonly Instance[]; folded: BarItemProps["folded"] }) {
  const panel = useSelectionPanel((s) => s.panel);
  const setPanel = useSelectionPanel((s) => s.set);
  const msgBtn = useRef<HTMLButtonElement>(null);
  const route = useMenuTrigger<HTMLButtonElement>();
  const more = useMenuTrigger<HTMLButtonElement>();
  const hiddenSet = useUi((s) => s.hidden);
  const n = rows.length;

  const waitRun = useExperiment("wait-run");
  const judged = rows.map(judge);
  const a = { sleep: sleepApplies(judged), wake: wakeApplies(judged), pause: pauseApplies(judged), route: routeApplies(judged) };
  const tips = barTips(n, a, waitRun);
  const m = { hide: hideApplies(rows, hiddenSet), missing: missingApplies(rows) };
  const titles = rows.map((i) => i.title);
  const short = folded === "short";

  return (
    <div className="mf-selbar" role="toolbar" aria-label={"Act on the " + sessionsWord(n) + " selected"}>
      <span className="mf-selbar-count">{n} selected</span>
      <BarVerb
        id="selbar-message"
        label={actionWord("message")}
        tip={tips.message}
        btnRef={msgBtn}
        aria-haspopup="dialog"
        aria-expanded={panel === "message"}
        onPress={() => setPanel(panel === "message" ? null : "message")}
      />
      <BarVerb id="selbar-sleep" label={actionWord("sleep")} tip={tips.sleep} off={!a.sleep.apply.length} onPress={() => void sleepMany(a.sleep, n)} />
      <BarVerb id="selbar-wake" label={actionWord("wake")} tip={tips.wake} off={!a.wake.apply.length} onPress={() => void wakeMany(a.wake, n)} />
      <BarVerb id="selbar-pause" label={actionWord("pause")} tip={tips.pause} off={!a.pause.apply.length} onPress={() => pauseMany(a.pause, n)} />
      {/* Move to ▾ (./DeviceGroups, devices/MoveToMenu): each moves at its own next pause. */}
      <span className="mf-selbar-move">
        <MoveManyButton titles={titles} onDone={() => useUi.getState().setBulkMode(false)} />
      </span>
      <BarVerb
        id="selbar-route"
        label={short ? "Route" : "Put on a route"}
        tip={tips.route}
        off={!a.route.apply.length}
        more
        btnRef={route.triggerProps.ref}
        aria-haspopup="menu"
        aria-expanded={route.open}
        onPress={route.triggerProps.onClick}
      />
      <BarVerb id="selbar-close" label="Close" tip={tips.close} onPress={() => pressCloseMany(rows, instances)} />
      <BarVerb id="selbar-delete" label="Delete…" tip={moreTips(n, m).delete} aria-haspopup="dialog" onPress={() => pressDeleteMany()} />
      {/* ⋯: Hide, Delete missing… (moreEntries); never a key of its own. */}
      <Tooltip label={"More for the " + sessionsWord(n) + ": Hide"}>
        <button
          ref={more.triggerProps.ref}
          type="button"
          id="selbar-more"
          className="mf-bar-btn mf-selbar-btn mf-selbar-more"
          aria-label={"More for the " + sessionsWord(n)}
          aria-haspopup="menu"
          aria-expanded={more.open}
          onClick={more.triggerProps.onClick}
        >
          <Icon name="more" size={16} />
        </button>
      </Tooltip>
      {!short && <span className="mf-selbar-hint">Esc clears</span>}
      {panel === "message" && <MessageLine titles={titles} anchor={msgBtn} onClose={() => setPanel(null)} />}
      {route.open && <RouteMenu a={a.route} n={n} anchor={route.triggerProps.ref} onClose={route.close} />}
      {more.open && (
        <Menu
          label={"More for the " + sessionsWord(n)}
          anchor={{ ref: more.triggerProps.ref }}
          entries={moreEntries(n, m, {
            hide: () => hideMany(m.hide, n),
            missing: () => setPanel("cleanmissing"),
            delete: () => pressDeleteMany(),
          }).filter((e) => !("id" in e) || e.id !== "more.delete")}
          onClose={more.close}
          width={320}
        />
      )}
      <SelectionDialogs rows={rows} />
    </div>
  );
}

/** Whether the selection bar is up: some session is selected. */
export function selectionUp(): boolean {
  const picked = useUi.getState().bulkSelected;
  if (!picked.size || railShown()) return false;
  const rows = queryClient.getQueryData<Instance[]>(["instances"]);
  return !rows || rows.some((i) => !i.pending && picked.has(i.title));
}

registerBarItem({
  id: "lower.selection",
  bar: "lower",
  zone: "middle",
  order: 5,
  label: "The selection bar",
  // Every view (judge 2 D6: on Routes a selection had no actions). While it
  // is up it has the middle to itself: the view's own tabs fold into the ▾
  // beside it, and come back when the selection ends.
  takesMiddle: { get: selectionUp, subscribe: (fn) => useUi.subscribe(fn) },
  render: SelectionBar,
  // Narrow: "Put on a route" says "Route" and "Esc clears" goes.
  foldAs: { step: FOLD.lowerMiddle, to: "short" },
});
