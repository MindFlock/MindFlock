/** Moving a session to another of your computers (SPEC §13.1.1, OD-66):
 * the session menu's **Move to ›**, the tile chip's menu, the selection's
 * Move to ▾ and a computer group's "Move idle sessions to ›" all list the
 * same computers, from here. No dialog and no toast: the row's line 2 says
 * what is happening ("To mac-mini at its next pause · Cancel", then
 * "Moving to mac-mini…"), and when it is done the row sits under mac-mini
 * and the pane says "Moved to mac-mini with …".
 *
 *   Move to ›   Its dev server on :5173 stops here. Start it again there.
 *               mac-mini            9.8 GB free · always on
 *                 acme-api isn't there yet · it is copied over first
 *               work-pc             Codex isn't signed in there   (greyed)
 *               ─────────
 *               Add a computer…
 *
 * What the server does (backend core/move_wait, T-188): the move is KEPT
 * there — session, target, who asked, when — and started at the session's
 * next pause (never during a turn, over an open question, while its account
 * is switched, or while someone types into it). It survives a closed window
 * and a restart, and every window and the phone read the same line from the
 * row (`move.wait`). Cancel drops it before it starts; while it runs, Cancel
 * is offered only as long as the session here can still be kept, and the
 * line says when it is too late. The move itself is the server's safe
 * handoff (branch and uncommitted files travel, the tree is checked, a
 * failure rolls back and the session stays), and Bring back is the server's
 * undo of that move.
 *
 * Never move this one: a toggle at the foot of the submenu, a pin saved
 * with the session; a pinned one's submenu says "Stays on this computer".
 *
 * The conversation: this server sends a brief of where the session stands,
 * not the conversation. A server with T-103 marks a finished move with
 * `conversation: "continued" | "summary"`; the receipt reads that field and
 * says "and the conversation" only when it says so. */

import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";
import { api, ApiError } from "../../api/client";
import type { DevicesResponse, Instance } from "../../api/types";
import type { MenuEntry, MenuItem } from "../ui/Menu";
import { comeBackLine, nameThereLine, placementApi, uncheckedAsk, type PlacementDecision, type PlacementDevices } from "../../lib/placement";
import { deriveSessionState } from "../../lib/sessionState";
import { isRemote } from "../../lib/playbooks";
import { agentName } from "../../lib/agentNames";
import { errMsg } from "../../lib/format";
import { say } from "../../lib/toastLook";
import { openDevicesFor } from "../../lib/deviceActions";
import { openAddComputer } from "./AddComputer";
import { queryClient, refreshInstances, useDevices } from "../../state/queries";
import { displayName } from "../../state/store";
import { otherComputers, type OtherComputer, type Targets } from "../bars/items/memory/thisComputerModel";
import { selfName } from "../bars/items/devices/devicesItemModel";
import { actionWord, stateWord } from "../../words";
import { noteRefusal, type ComputerMark } from "../../lib/moveRefusals";
import "./MoveToMenu.css";
import { summaryMove } from "../../lib/capabilities";

/** "Bring back" (the words table's action word). */
export const BRING_BACK = actionWord("bring-back");
/** "Move to" — the action word without its "›" (a menu draws its own). */
export const MOVE_TO = actionWord("move").replace(/\s*›$/, "");

// ---- the computers ----------------------------------------------------------

/** One computer a session could move to, as every Move to list draws it. */
export interface MoveTarget {
  key: string;
  name: string;
  /** "9.8 GB free · always on" (the row's detail), "" when not known. */
  room: string;
  /** Why it cannot take this session ("" = it can): the greyed row's reason. */
  why: string;
  /** What is set up there first, on the row's second line ("" = nothing). */
  note: string;
}

/** A finished (or failed) move, as GET /api/placement/moves lists it. */
export interface MoveRecord {
  id?: string;
  title?: string;
  device?: string;
  state?: string;
  auto?: boolean;
  reason?: string;
  started?: number;
  finished?: number;
  remote_title?: string;
  namespaced?: string;
  changed?: string[];
  code?: string;
  error?: string;
  /** T-103 (not on every server): did the conversation itself travel? */
  conversation?: "continued" | "summary" | string;
  conversation_reason?: string;
}

/** Placement's hard rule for a candidate, said as a Move to row says it:
 * `why` greys the row; `note` is allowed and says what happens there first.
 * A hand move is not held to the rules of an automatic one ("takes no
 * automatic placements"), and a computer without the project gets it
 * copied over (the handoff's bundle path), so neither greys the row. */
export function hardReason(excluded: string | null | undefined): { why: string; note: string } {
  const e = String(excluded || "").trim();
  if (!e) return { why: "", note: "" };
  let m = /^has no checkout of (.+)$/.exec(e);
  if (m) return { why: "", note: `${m[1]} isn't there yet · it is copied over first` };
  if (/^takes no automatic placements$/.test(e)) return { why: "", note: "" };
  if (/^is offline or not answering$/.test(e)) return { why: "not connected", note: "" };
  m = /^(\S+) is not signed in there$/.exec(e);
  if (m) return { why: `${agentName(m[1])} isn't signed in there`, note: "" };
  m = /^(\S+) is not installed there$/.exec(e);
  if (m) return { why: `${agentName(m[1])} isn't installed there`, note: "" };
  if (/^runs an older MindFlock/.test(e)) return { why: "runs an older MindFlock", note: "" };
  if (/^is not one of your linked (devices|computers)$/.test(e)) return { why: "not one of your computers", note: "" };
  m = /^can't take it: (.+)$/.exec(e);
  if (m) return { why: m[1], note: "" };
  return { why: e.replace(/^is /, ""), note: "" };
}

/** The computers a session can be moved to (every linked one but the one
 * it is on), each with its room and, when it cannot take the session, why:
 * not connected, placement's reason for this session (the agent isn't
 * signed in there…), on battery, no room. Pure: the vitest pins it. */
export function moveTargets(o: {
  computers: OtherComputer[];
  decision?: PlacementDecision | null;
  /** The computer the session is on now (a remote row's device): left out. */
  on?: string;
}): MoveTarget[] {
  const cands = new Map((o.decision?.candidates || []).map((c) => [c.device, c]));
  return o.computers
    .filter((c) => c.key !== o.on)
    .map((c) => {
      const cand = cands.get(c.key);
      const rule = hardReason(cand?.excluded);
      const power = c.report?.power;
      const why = !c.connected
        ? "not connected"
        : rule.why
          ? rule.why
          : power?.on_battery
            ? "on battery"
            : c.report?.headroom?.room_for === 0
              ? noRoom(c.report.headroom.room_words)
              : "";
      const always = c.alwaysOn || !!cand?.always_on;
      return {
        key: c.key,
        name: c.name,
        room: c.connected ? [c.free, always ? "always on" : ""].filter(Boolean).join(" · ") : "",
        why,
        note: why ? "" : [rule.note, c.moveNote || ""].filter(Boolean).join(" · "),
      };
    });
}

/** "no room", and why when the computer says (u10: the menu said only "no
 * room" while the reason sat in GET /api/launch-gate): "no room: one more
 * agent needs about 2 GB; 6 GB is free, but 5 GB is held back: …". */
export function noRoom(words?: string): string {
  const w = (words || "").trim();
  return w ? "no room: " + w : "no room";
}

/** What does not travel, said before the click: the first port the session
 * serves ("Its dev server on :5173 stops here. Start it again there."), or
 * "" when it serves none. */
export function staysHereNote(inst: Partial<Instance> | undefined): string {
  const ports = (inst?.listening || []).map((p) => p.port).filter((p) => Number.isFinite(p));
  if (!ports.length) return "";
  const shown = ports.slice(0, 2).map((p) => ":" + p).join(" and ");
  return `Its dev server on ${shown} stops here. Start it again there.`;
}

// ---- the move in flight (kept by the server) --------------------------------

export type MoveStage = "waiting" | "moving" | "failed";

/** One session's move as its row shows it. */
export interface MoveLine {
  title: string;
  device: string;
  label: string;
  stage: MoveStage;
  /** Bring back: the move is this session coming home. */
  back?: boolean;
  /** Cancelled here (for OFF_MS): the server's line for that move is not
   * shown, though a re-read or a live update can still carry it for a few
   * seconds (the server republishes the row off its loop; a request still
   * on its way publishes its move before it answers). */
  off?: boolean;
  /** off: the cancelled move's server time (ms); unset when it was cancelled
   * before the server had it, so any line of it is hidden. A newer move
   * shows. */
  offAt?: number;
  /** failed: the reason, in the server's words. */
  error?: string;
  /** failed: the server asks before moving what it couldn't check. */
  ask?: string;
  /** When the move was asked for (ms). */
  at: number;
  /** failed (Bring back): the session's activity then; the line goes at
   * the next change. */
  seen?: string;
  /** The device the session was on (Bring back's "Still on mac-mini"). */
  from?: string;
  /** The server keeps this move (the row's `move.wait`). */
  server?: boolean;
  /** Cancel is offered now (the server says, while it moves: only while
   * the session here can still be kept). */
  cancel?: boolean;
  /** Why Cancel is not offered any more ("too late to cancel"). */
  cancelWhy?: string;
  /** Why it still waits ("it is mid-turn"). */
  held?: string;
}

/** Lines this window keeps itself: a Bring back under way (the other
 * computer runs it), a move just asked for until the row carries it, and a
 * request the server refused. Every other line is the server's, read from
 * the row (`move.wait`), so every window and the phone show the same. */
interface MoveState {
  lines: Record<string, MoveLine>;
  put(line: MoveLine): void;
  drop(title: string): void;
}

export const useMoves = create<MoveState>((set) => ({
  lines: {},
  put: (line) => set((s) => ({ lines: { ...s.lines, [line.title]: line } })),
  drop: (title) =>
    set((s) => {
      if (!s.lines[title]) return s;
      const lines = { ...s.lines };
      delete lines[title];
      return { lines };
    }),
}));

/** A move just asked for shows this long before the row has to carry it. */
const PENDING_MS = 15_000;
/** A cancel hides the cancelled move's line this long, whatever a stale
 * row still says (see MoveLine.off). */
const OFF_MS = 15_000;

/** The server's line for a row (its `move.wait`), or null. */
export function serverLine(inst: Partial<Instance> | undefined | null): MoveLine | null {
  const w = inst?.move?.wait;
  if (!w || !inst?.title) return null;
  return {
    title: inst.title,
    device: w.device,
    label: w.label || w.device,
    stage: w.stage,
    at: (w.at || 0) * 1000,
    error: w.error || undefined,
    ask: w.ask || undefined,
    server: true,
    cancel: w.cancel !== false,
    cancelWhy: w.cancel_why || undefined,
    held: w.held || undefined,
  };
}

/** The line a row shows: a Bring back under way, else the server's, else a
 * move just asked for (for a moment) or a refused request. Pure. */
export function lineFor(inst: Partial<Instance> | undefined | null, local: MoveLine | null | undefined, now = Date.now()): MoveLine | null {
  const srv = serverLine(inst);
  if (local?.off && now - local.at < OFF_MS) return srv && local.offAt && srv.at > local.offAt ? srv : null;
  if (local?.back) return local;
  if (srv) return srv;
  if (!local) return null;
  if (local.stage === "failed" || now - local.at < PENDING_MS) return local;
  return null;
}

/** Whether a row is pinned to its computer ("Never move this one"). */
export function isPinned(inst: Partial<Instance> | undefined | null): boolean {
  return !!inst?.move?.pinned;
}

/** The words of a row's line 2 while it moves, or null. `cancel`: the line
 * ends in Cancel (before the move starts, and while it runs only as long as
 * the session here can still be kept); `anyway`: it ends in Move anyway
 * (the server asked). */
export function moveLineWords(line: MoveLine | undefined | null, provider?: string | null): {
  text: string;
  title: string;
  cancel: boolean;
  anyway: boolean;
} | null {
  if (!line) return null;
  const to = line.label || line.device;
  if (line.stage === "waiting")
    return {
      text: `To ${to} at its next pause`,
      title:
        `Moves to ${to} at its next pause. It finishes its turn first` +
        // An agent whose conversation goes as a summary (lib/capabilities):
        // said so, never "nothing is lost".
        (summaryMove(provider) ? ". " + summaryMove(provider) : " so nothing is lost.") +
        (line.held ? ` Waiting now: ${line.held}.` : ""),
      cancel: line.cancel !== false,
      anyway: false,
    };
  if (line.stage === "moving")
    return {
      text: `${stateWord("moving")} to ${to}…`,
      title:
        `${stateWord("moving")} to ${to}. Its branch and uncommitted files go first and are checked there; if anything fails it stays where it was.` +
        (line.cancelWhy ? " " + line.cancelWhy : ""),
      cancel: !!line.server && !line.back && line.cancel === true,
      anyway: false,
    };
  if (line.ask) return { text: line.ask, title: line.ask, cancel: true, anyway: true };
  // Words only (an older computer's reason can still carry "(HTTP 501)"),
  // and the computer named once: "mac-mini refused the transfer" → "it …".
  const why = moveWhy(line.error || "", line.title || "", line.back ? line.from || "" : to);
  const text = line.back
    ? `Couldn't bring it back: ${why}. Still on ${line.from || "the other computer"}.`
    : `Couldn't move to ${to}: ${why}. Still here.`;
  return { text, title: text, cancel: false, anyway: false };
}

const BUSY = new Set(["working", "needs_you", "starting"]);

/** Whether the session is at a pause now (its turn is over): idle, asleep,
 * finished. A working one, one that asks you, one starting are not. */
export function atPause(inst: Partial<Instance> | undefined): boolean {
  if (!inst) return false;
  return !BUSY.has(deriveSessionState(inst).state);
}

function rows(): Instance[] {
  return queryClient.getQueryData<Instance[]>(["instances"]) || [];
}

function refreshMoves() {
  void queryClient.invalidateQueries({ queryKey: ["placement-moves"] });
}

/** Put the server's answer (`{move}`) on the row at once, then read the
 * rows again: every surface draws the new line without waiting a poll. */
function patchRow(title: string, move: Instance["move"] | undefined, reread = true): void {
  if (move !== undefined)
    queryClient.setQueryData<Instance[]>(["instances"], (old) =>
      old ? old.map((r) => (r.title === title ? { ...r, move } : r)) : old
    );
  if (reread) void refreshInstances();
}

function enc(title: string): string {
  return encodeURIComponent(title);
}

/** Move `title` to `device` at its next pause (at once when it is at one).
 * The server keeps the move, so it goes even if this window closes, and
 * every window and the phone show the same line. No dialog; it answers at
 * the click (judge 2, D5: five seconds of nothing): the row's line at once,
 * and a toast with Cancel, which a refusal replaces in place. */
export function requestMove(title: string, device: string, label: string): void {
  if (isRemote({ title })) return;
  const line: MoveLine = { title, device, label, stage: "waiting", at: Date.now() };
  useMoves.getState().put(line);
  const ask = { at: line.at, cancelled: false };
  asking.set(title, ask);
  say(moveAskedToast(title, label || device), {
    id: MOVE_TOAST + title,
    message: "At its next pause, with its branch and changes.",
    action: { label: "Cancel", onClick: () => cancelMove(title) },
  });
  const settle = () => {
    if (asking.get(title) === ask) asking.delete(title);
    return ask.cancelled;
  };
  void api<{ move?: Instance["move"] }>(`/api/instances/${enc(title)}/move-to`, { json: { device, label } }).then(
    (r) => {
      // Cancelled while this was on its way: the cancel goes now, after it,
      // and this answer draws nothing.
      if (settle()) return void sendCancel(title, undefined, true);
      // The answer is the truth for the row. Reading the list again now
      // would bring back the row without the move (the server republishes
      // it off its loop, seconds later under load), and the line went for
      // seconds (judge 2, D5): this window's own line stays until the row
      // carries the move.
      patchRow(title, r?.move, false);
      dropWhenCarried(title, line.at);
    },
    (e) => {
      if (settle()) return;
      if (useMoves.getState().lines[title]?.at !== line.at) return;
      const b = e instanceof ApiError ? ((e.body || {}) as { error?: string }) : {};
      const error = shortError(b.error || errMsg(e), title, label || device);
      useMoves.getState().put({ ...line, stage: "failed", error });
      sayMoveFailed({ title, device, label, error });
    }
  );
}

/** Drop the line this window keeps for a move just asked for (`at`) when
 * it would show no more (PENDING_MS). Until then the row's own line wins
 * whenever the row carries one (lineFor), and a re-read that does not carry
 * it yet (the server republishes the row off its loop, seconds later under
 * load) leaves this one showing instead of nothing. */
function dropWhenCarried(title: string, at: number): void {
  setTimeout(() => {
    if (useMoves.getState().lines[title]?.at === at) useMoves.getState().drop(title);
  }, PENDING_MS);
}

/** One toast per session's move: asked, refused, called off (`say` replaces
 * it in place by this id). */
const MOVE_TOAST = "move-failed:";

/** Moves asked for whose answer has not come yet. A Cancel meanwhile only
 * marks it: the cancel is sent once the request is answered, so the two
 * reach the server in order and the late answer cannot draw the line back. */
const asking = new Map<string, { at: number; cancelled: boolean }>();

/** "flaky-ci moves to mac-mini" — the toast's bold line at the click (its
 * muted line: "At its next pause, with its branch and changes."). */
export function moveAskedToast(title: string, to: string): string {
  return displayName(title) + " moves to " + to;
}

/** A failed move's toast, in words (judge 1.0, first time: the only sign was
 * the row's grey line, cut off): what went wrong and that the session is
 * still here, Try again, and the computer in Settings. Pure, so the test
 * pins the words. */
export function moveFailedToast(d: { title: string; device: string; label?: string; error?: string }): {
  title: string;
  message: string;
  link: string;
} {
  const to = d.label || d.device || "the other computer";
  // The computer keeps its name here (the title is short, so it is never
  // cut): "mac-mini refused the transfer", not "it refused…".
  const why = moveWhy(d.error || "", d.title, "");
  const said = why.startsWith(to) ? why : why.charAt(0).toUpperCase() + why.slice(1);
  return {
    title: "Couldn't move " + displayName(d.title),
    message: said + ". It's still here, untouched.",
    link: to + " in Settings",
  };
}

/** Say a failed move (one toast per failure: its id is the session's). */
export function sayMoveFailed(d: { title: string; device: string; label?: string; error?: string }): void {
  if (!d.title || !d.device) return;
  // Not suggested again until it changes (lib/moveRefusals).
  noteRefusal(d.device, computerMark(d.device));
  const w = moveFailedToast(d);
  say(w.title, {
    id: "move-failed:" + d.title,
    message: w.message,
    error: true,
    duration: 15000,
    action: { label: "Try again", onClick: () => requestMove(d.title, d.device, d.label || d.device) },
    link: { label: w.link, onClick: () => openDevicesFor({ device: d.device }) },
  });
}

/** The reason in words: no status numbers, the computer named once ("mac-mini
 * refused the transfer" → "it refused the transfer"). */
function moveWhy(error: string, title: string, where: string): string {
  const plain = error.replace(/\s*\(?HTTP \d{3}\)?/g, "").replace(/\.$/, "").trim();
  return plain ? shortError(plain, title, where) : "it could not be reached";
}

/** Cancel a move: dropped before it starts (nothing was sent); stopped while
 * it runs only as long as the session here can still be kept (the server
 * then rolls the copy back). Too late, the row's line already says so. */
export function cancelMove(title: string): void {
  const local = useMoves.getState().lines[title];
  if (local?.back) return;
  // Answer at once (judge 2, D5: Cancel took 2 to 5 seconds and showed
  // nothing): the line goes now and stays gone, whatever a stale row says
  // for a few seconds (MoveLine.off); a cancel the server refuses puts it
  // back and says why.
  const inst = rows().find((r) => r.title === title);
  const before = inst?.move;
  const srv = serverLine(inst);
  useMoves.getState().put({
    title,
    device: srv?.device || local?.device || "",
    label: srv?.label || local?.label || "",
    stage: "waiting",
    at: Date.now(),
    off: true,
    offAt: srv?.at,
  });
  if (before?.wait) patchRow(title, { ...before, wait: null }, false);
  say(displayName(title) + " stays here", { id: MOVE_TOAST + title, message: "The move is off." });
  const ask = asking.get(title);
  if (ask) {
    ask.cancelled = true; // requestMove sends the cancel once it is answered
    return;
  }
  void sendCancel(title, before);
}

/** The cancel itself: the server's answer sets the row right; a cancel it
 * refuses puts back what was there (`before`) and says why. `quiet`: sent
 * after a request that was cancelled on its way, nothing to say if refused. */
function sendCancel(title: string, before: Instance["move"] | undefined, quiet = false): Promise<void> {
  return api<{ move?: Instance["move"] }>(`/api/instances/${enc(title)}/move-to/cancel`, { method: "POST" }).then(
    // The answer is the truth for the row; reading the list again now would
    // bring back the row the server has not republished yet.
    (r) => patchRow(title, r?.move, false),
    (e) => {
      const off = useMoves.getState().lines[title];
      if (off?.off) useMoves.getState().drop(title);
      patchRow(title, before);
      if (!quiet) say("Couldn't stop the move of " + displayName(title), { id: MOVE_TOAST + title, message: errMsg(e), error: true });
    }
  );
}

/** Move anyway: the server couldn't check something (a fence, its prompt
 * box) and asked; the person said go. */
export function moveAnyway(title: string): void {
  const local = useMoves.getState().lines[title];
  if (local?.back && local.ask) {
    const inst = rows().find((r) => r.title === title);
    if (inst) void bringBack(inst, true);
    return;
  }
  void api<{ move?: Instance["move"] }>(`/api/instances/${enc(title)}/move-to/anyway`, { method: "POST" }).then(
    (r) => patchRow(title, r?.move),
    () => patchRow(title, undefined)
  );
}

/** Never move this one (a pin saved with the session), or unpin it. A
 * pinned session is never moved by the ladder, by any automatic placement,
 * nor by Move to; pinning drops a move that waits for it. */
export function setNeverMove(title: string, on: boolean): void {
  if (isRemote({ title })) return;
  void api<{ move?: Instance["move"] }>(`/api/instances/${enc(title)}/never-move`, { json: { pinned: on } }).then(
    (r) => patchRow(title, r?.move),
    () => patchRow(title, undefined)
  );
}

/** The server's reason without the session's own name in front
 * ("api-auth can't move now: …" → "…"). */
export function shortError(msg: string, title: string, where = ""): string {
  let m = String(msg || "").trim();
  const name = displayName(title);
  for (const t of [title, name])
    if (t && m.startsWith(t + " ")) {
      m = m.slice(t.length + 1);
      break;
    }
  m = m.replace(/^can't move now: /, "").replace(/ — (try again|move it|it stays here).*$/, "");
  // "mac-mini refused the transfer" → "it refused the transfer" (the line
  // already names the computer).
  if (where && m.startsWith(where + " ")) m = "it " + m.slice(where.length + 1);
  return m || "it could not be reached";
}

/** Whether a row still offers its Bring back link next to its move line:
 * with no line, and after a Bring back that failed, so the person can try
 * again (judge 4, daily 3: the row lost its Bring back after one failed).
 * Not while a move is asked for, waits or runs, nor while it asks. */
export function offersBringBackAgain(line: MoveLine | null | undefined): boolean {
  return !line || (!!line.back && line.stage === "failed" && !line.ask);
}

/** The finished move that put a remote row where it is (newest first), so
 * Bring back has a move to undo; null when it was not moved from here. */
export function moveOf(inst: Partial<Instance> | undefined, moves: MoveRecord[] | null | undefined): MoveRecord | null {
  if (!inst || !isRemote(inst)) return null;
  const title = String(inst.title || "");
  const name = title.includes("::") ? title.slice(title.indexOf("::") + 2) : title;
  const dev = inst.device || (title.includes("::") ? title.slice(0, title.indexOf("::")) : "");
  return (
    (moves || []).find(
      (m) => m.state === "done" && (m.namespaced === title || (m.device === dev && m.remote_title === name))
    ) || null
  );
}

/** Bring back to this computer: the server's undo of the move that took it
 * there (it waits for the session's turn there, checks the tree, rolls back
 * on failure). The row says "Moving to studio-laptop…" meanwhile. */
export async function bringBack(inst: Instance, uncheckedOk = false): Promise<void> {
  const moves = (queryClient.getQueryData<{ moves: MoveRecord[] }>(["placement-moves"]) || {}).moves;
  let rec = moveOf(inst, moves);
  if (!rec) {
    try {
      const fresh = (await api<{ moves: MoveRecord[] }>("/api/placement/moves")).moves || [];
      queryClient.setQueryData(["placement-moves"], { moves: fresh });
      rec = moveOf(inst, fresh);
    } catch {
      rec = null;
    }
  }
  const devices = queryClient.getQueryData<DevicesResponse>(["devices"]);
  const here = selfName(devices);
  const from = inst.device_label || inst.device || "the other computer";
  const line: MoveLine = { title: inst.title, device: "", label: here, stage: "moving", back: true, at: Date.now(), from };
  useMoves.getState().put(line);
  if (!rec?.id) {
    useMoves.getState().put({ ...line, stage: "failed", error: "this computer has no record of moving it there" });
    watch();
    return;
  }
  try {
    const done = (await placementApi.undo(rec.id, uncheckedOk)) as { move?: { remote_title?: unknown } } | undefined;
    // A session here took its name meanwhile: it came back under a free
    // one, and that is said (names are unique on one computer).
    const name = inst.display_title || String(inst.title || "").split("::").pop() || "";
    const back = typeof done?.move?.remote_title === "string" ? done.move.remote_title : "";
    if (name && back && back !== name) say("Brought " + name + " back as " + back + ": this computer already has a session named " + name + ".");
    useMoves.getState().drop(inst.title);
    refreshMoves();
    void refreshInstances();
  } catch (e) {
    const ask = uncheckedAsk(e);
    const b = e instanceof ApiError ? ((e.body || {}) as { error?: string }) : {};
    useMoves.getState().put({
      ...line,
      stage: "failed",
      ask: ask || undefined,
      error: ask ? undefined : shortError(b.error || errMsg(e), inst.title),
      seen: String(inst.activity || ""),
    });
    watch();
  }
}

let unwatch: (() => void) | null = null;

/** While a Bring back failed here: clear its line once the session
 * changes, or once it is gone. Off when none is left. */
function watch(): void {
  if (unwatch) return;
  const tick = () => {
    const lines = useMoves.getState().lines;
    const titles = Object.keys(lines).filter((t) => lines[t].back && lines[t].stage === "failed");
    if (!titles.length) {
      unwatch?.();
      unwatch = null;
      return;
    }
    const all = rows();
    if (!all.length) return;
    for (const t of titles) {
      const line = lines[t];
      const inst = all.find((r) => r.title === t);
      if (!inst || (!line.ask && line.seen !== undefined && String(inst.activity || "") !== line.seen))
        useMoves.getState().drop(t);
    }
  };
  const off = queryClient.getQueryCache().subscribe((ev) => {
    if (ev.type === "updated" && ev.query.queryKey[0] === "instances") tick();
  });
  unwatch = off;
}

/** A row's move line (null while it is not moving): the server's, from the
 * row, or one this window keeps (a Bring back, a request just sent). */
export function useMoveLine(inst: Partial<Instance> | null | undefined): MoveLine | null {
  const local = useMoves((s) => (inst?.title ? (s.lines[inst.title] ?? null) : null));
  return lineFor(inst, local);
}

// ---- the receipt ------------------------------------------------------------

/** "Moved to mac-mini with feat/password-reset, 3 uncommitted files and the
 * conversation." — the pane's one line after a move. What it says about the
 * conversation is what the move record says: the conversation itself only
 * when the server marked it `continued` (T-103); a summary when it marked
 * `summary`; else the brief this server sends. */
export function movedLine(rec: MoveRecord | null | undefined, where: string, branch?: string): string {
  if (!rec) return "";
  const parts: string[] = [];
  if (branch) parts.push(branch);
  const n = (rec.changed || []).length;
  if (n) parts.push(n === 1 ? "1 uncommitted file" : `${n} uncommitted files`);
  const conv =
    rec.conversation === "continued"
      ? "the conversation"
      : rec.conversation === "summary"
        ? "a summary of the conversation"
        : "a brief of where it stood";
  const list = parts.length ? parts.join(", ") + " and " + conv : conv;
  const why = rec.auto ? " to free memory" : "";
  return `Moved to ${where}${why} with ${list}.`;
}

/** Whether a move carries the conversation itself (only a T-103 server says
 * so, on the finished move). */
export function carriesConversation(rec: MoveRecord | null | undefined): boolean {
  return rec?.conversation === "continued";
}

// ---- data ----------------------------------------------------------------------

const DECIDE_KEY = "placement-move-decide";

function decideBody(inst: Partial<Instance>): Record<string, unknown> {
  return { prompt: inst.task || "", repo_path: inst.path || "", program: inst.program || "", background: true };
}

/** The reads every Move to list needs, while it is open (`on`): the
 * computers' reports, the person's switches, the finished moves (Bring
 * back), and placement's answer for this session (the reasons). A row or
 * a chip calls it so it draws again when they land. */
export function useMoveData(on: boolean, inst?: Partial<Instance> | null): void {
  const title = inst?.title || "";
  useQuery({
    queryKey: ["placement-devices", "move-to"],
    queryFn: () => placementApi.devices(),
    enabled: on,
    staleTime: 15_000,
    retry: false,
  });
  useQuery({
    queryKey: ["placement-takes"],
    queryFn: () => api<{ targets?: Targets }>("/api/placement/takes"),
    enabled: on,
    staleTime: 30_000,
    retry: false,
  });
  useQuery({
    queryKey: ["placement-moves"],
    queryFn: () => api<{ moves: MoveRecord[] }>("/api/placement/moves"),
    enabled: on,
    staleTime: 10_000,
    retry: false,
  });
  useQuery({
    queryKey: [DECIDE_KEY, title],
    queryFn: () => placementApi.decide(decideBody(inst || {})),
    enabled: on && !!title && !isRemote(inst || {}),
    staleTime: 15_000,
    retry: false,
  });
  useDevices();
}

/** The finished moves as last read (Bring back, the receipt). */
export function useMoveRecords(on: boolean): MoveRecord[] {
  return (
    useQuery({
      queryKey: ["placement-moves"],
      queryFn: () => api<{ moves: MoveRecord[] }>("/api/placement/moves"),
      enabled: on,
      staleTime: 10_000,
      refetchInterval: on ? 30_000 : false,
      retry: false,
    }).data?.moves || []
  );
}

/** The computers as last read (no fetch: useMoveData fetches). */
export function cachedComputers(): OtherComputer[] {
  const placement = queryClient.getQueryData<PlacementDevices>(["placement-devices", "move-to"]) ?? null;
  const targets = queryClient.getQueryData<{ targets?: Targets }>(["placement-takes"])?.targets ?? null;
  const devices = queryClient.getQueryData<DevicesResponse>(["devices"]) ?? null;
  return otherComputers(placement, targets, devices);
}

/** A computer as it is now, for a refusal's "until it changes": its
 * MindFlock's version (GET /api/devices, "" unknown) and whether it is
 * connected. Undefined when nothing is known of it. */
export function computerMark(key: string): ComputerMark | undefined {
  const dev = (queryClient.getQueryData<DevicesResponse>(["devices"])?.devices || []).find((d) => d.device === key);
  const comp = cachedComputers().find((c) => c.key === key);
  if (!dev && !comp) return undefined;
  return { version: dev?.version || "", connected: comp ? comp.connected : !!dev?.connected };
}

function cachedTargets(inst: Partial<Instance>): MoveTarget[] {
  const decision = queryClient.getQueryData<PlacementDecision>([DECIDE_KEY, inst.title || ""]) ?? null;
  const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
  return withNameThere(moveTargets({ computers: cachedComputers(), decision, on: inst.device || undefined }), inst, rows);
}

/** Each computer's row says, before the move, when it already has a
 * session of this one's name: names are unique on one computer, so the
 * copy there takes a free one ("mac-mini already has a session named
 * acme-api: this one will be acme-api-2 there"). The server steps the
 * same way and the receipt says the name it took. */
export function withNameThere(targets: MoveTarget[], inst: Partial<Instance>, rows: readonly Instance[]): MoveTarget[] {
  const title = String(inst.title || "");
  const name = (inst as { display_title?: string }).display_title || title.split("::").pop() || "";
  if (!name) return targets;
  return targets.map((t) => {
    const taken = rows.filter((r) => r.device === t.key).map((r) => r.display_title || r.title.split("::").pop() || "");
    const line = nameThereLine(name, t.name, taken);
    return line && !t.why ? { ...t, note: [t.note, line].filter(Boolean).join(" · ") } : t;
  });
}

// ---- the menus --------------------------------------------------------------

/** Add a computer…: the one dialog with one code (./AddComputer, T-145). */
function addComputer(): MenuItem {
  return { id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: openAddComputer };
}

/** One computer's row. `pick` moves to it. `current`: the computer a move
 * waits for (or runs to); `pinned`: the session stays here. */
function targetRow(t: MoveTarget, pick: (t: MoveTarget) => void, current?: MoveStage | false, pinned?: boolean): MenuItem {
  return {
    id: "move-to:" + t.key,
    label: t.name,
    icon: "device",
    checked: current ? true : undefined,
    detail: current ? (current === "moving" ? stateWord("moving").toLowerCase() + " now" : "at its next pause") : t.room || undefined,
    sub: pinned ? undefined : t.note || undefined,
    disabled: pinned ? "unpin it first" : t.why || undefined,
    onSelect: () => pick(t),
  };
}

/** "Stays on this computer": the pinned session's note at the head of its
 * Move to ›. */
export const STAYS_HERE = "Stays on this computer · you pinned it";
/** The pin's toggle row (SPEC §13.1.1). */
export const NEVER_MOVE = "Never move this one";

/** The Move to submenu of one session: Cancel the move (while it can still
 * be cancelled), Bring back to this computer (a session that was moved from
 * here), what stops here, the computers, Never move this one, Add a
 * computer…. A pinned session leads with "Stays on this computer" and its
 * computers are greyed until it is unpinned. Pure over its inputs. */
export function moveToEntries(o: {
  inst: Partial<Instance>;
  targets: MoveTarget[];
  line?: MoveLine | null;
  /** This computer's name ("Bring back to studio-laptop"). */
  here: string;
  /** A finished move from here put it where it is: Bring back can undo it. */
  canBringBack?: boolean;
  /** This computer's session names: Bring back says, before it, when one
   * here has this session's name (it then comes back under a free one). */
  hereNames?: readonly string[];
  onMove(t: MoveTarget): void;
  onCancel(): void;
  onBringBack(): void;
  /** Never move this one: pin (true) or unpin (false). */
  onPin?(on: boolean): void;
}): MenuEntry[] {
  const out: MenuEntry[] = [];
  const remote = isRemote(o.inst);
  const pinned = isPinned(o.inst);
  const line = o.line && !o.line.back ? o.line : null;
  const live = line && (line.stage === "waiting" || line.stage === "moving") ? line : null;
  if (live) {
    const w = moveLineWords(live, o.inst?.provider);
    if (w?.cancel) out.push({ id: "move-cancel", label: "Cancel the move", icon: "x", onSelect: o.onCancel });
    else if (live.stage === "moving")
      out.push({ id: "move-cancel", label: "Cancel the move", icon: "x", disabled: live.cancelWhy ? "too late: it is closing here" : "it is under way" });
    out.push({ kind: "group" });
  }
  if (remote) {
    const where = o.inst.device_label || o.inst.device || "the other computer";
    out.push(
      o.canBringBack
        ? {
            id: "bring-back",
            label: BRING_BACK + " to " + o.here,
            icon: "undo",
            sub: comeBackLine(o.inst.display_title || String(o.inst.title || "").split("::").pop() || "", o.hereNames || []) || undefined,
            onSelect: o.onBringBack,
          }
        : {
            id: "bring-back",
            label: BRING_BACK + " to " + o.here,
            icon: "undo",
            disabled: "move it from " + where,
          }
    );
    out.push({ kind: "group" });
    out.push(addComputer());
    return out;
  }
  if (pinned) out.push({ kind: "group", label: STAYS_HERE, wrap: true });
  else {
    const note = staysHereNote(o.inst);
    if (note) out.push({ kind: "group", label: note, wrap: true });
  }
  if (!o.targets.length) out.push({ id: "move-none", label: "No other computer yet", icon: "device", disabled: "add one first" });
  for (const t of o.targets) out.push(targetRow(t, o.onMove, live && live.device === t.key ? live.stage : false, pinned));
  out.push({ kind: "group" });
  if (o.onPin) {
    const pin = o.onPin;
    out.push({ id: "never-move", label: NEVER_MOVE, icon: "pin", checked: pinned, onSelect: () => pin(!pinned) });
    out.push({ kind: "group" });
  }
  out.push(addComputer());
  return out;
}

/** The session menu's Move to › for one session, from the cached reads
 * (useMoveData keeps them fresh while the menu is open). */
export function moveToSubmenu(inst: Partial<Instance>): MenuEntry[] {
  const devices = queryClient.getQueryData<DevicesResponse>(["devices"]);
  const moves = (queryClient.getQueryData<{ moves: MoveRecord[] }>(["placement-moves"]) || {}).moves;
  const title = inst.title || "";
  const row = rows().find((r) => r.title === title) || inst;
  const line = lineFor(row, useMoves.getState().lines[title] ?? null);
  return moveToEntries({
    inst: row,
    targets: cachedTargets(row),
    line,
    here: selfName(devices),
    canBringBack: !!moveOf(row, moves),
    hereNames: rows()
      .filter((r) => !r.device)
      .map((r) => r.title),
    onMove: (t) => requestMove(title, t.key, t.name),
    onCancel: () => cancelMove(title),
    onBringBack: () => void bringBack(row as Instance),
    onPin: (on) => setNeverMove(title, on),
  });
}

/** Move several (the selection's Move to ▾, a computer's "Move idle
 * sessions to ›"): one row per computer; one that none of them can go to
 * says why. Each session still moves at its own next pause. */
export function moveManyEntries(titles: string[], onDone?: () => void): MenuEntry[] {
  const all = rows();
  const local = titles.filter((t) => !isRemote({ title: t }));
  // A pinned one stays (Never move this one): left out, said when it is all.
  // One in a folder shared with another person stays too: the server refuses
  // to move it out of there.
  const shared = local.filter((t) => all.find((r) => r.title === t)?.peer_share);
  const mine = local.filter((t) => !shared.includes(t) && !isPinned(all.find((r) => r.title === t)));
  const targets = moveTargets({ computers: cachedComputers() });
  const out: MenuEntry[] = [];
  if (!mine.length) {
    const one = local.length === 1;
    const whyNone = !shared.length
      ? one ? "you pinned it here" : "you pinned them here"
      : shared.length < local.length ? "pinned here, or in a shared folder" : one ? "it is in a shared folder" : "they are in shared folders";
    out.push(
      local.length
        ? { id: "move-none", label: "Nothing here to move", disabled: whyNone }
        : { id: "move-none", label: "Nothing here to move", disabled: "they run on other computers" }
    );
    return out;
  }
  if (!targets.length) out.push({ id: "move-none", label: "No other computer yet", icon: "device", disabled: "add one first" });
  for (const t of targets)
    out.push({
      ...targetRow(t, () => {
        for (const title of mine) requestMove(title, t.key, t.name);
        onDone?.();
      }),
      id: "move-many:" + t.key,
    });
  out.push({ kind: "group" });
  out.push(addComputer());
  return out;
}

/** "Move 3 sessions to" — the head of a Move to for several. */
export function moveManyHead(n: number): string {
  return n === 1 ? "Move 1 session to" : `Move ${n} sessions to`;
}

/** Keeps the computers' reads warm while `on` (no draw of its own). */
export function MoveDataWarm({ on, inst }: { on: boolean; inst?: Partial<Instance> | null }) {
  useMoveData(on, inst);
  return null;
}

// ---- the row's line 2 -----------------------------------------------------------

/** A row's line 2 while it moves: "To mac-mini at its next pause · Cancel"
 * (the tooltip has the whole sentence), "Moving to mac-mini…", or "Couldn't
 * move to mac-mini: it went offline. Still here." The row's own
 * `.lineage` line and its small link button (the "Keep" / "Cancel move"
 * of the lines beside it). */
export function MoveRowLine({ line, provider }: { line: MoveLine; provider?: string }) {
  const w = moveLineWords(line, provider);
  if (!w) return null;
  const stop = (e: { stopPropagation(): void }) => e.stopPropagation();
  return (
    <span
      className={"lineage closing-line move-line" + (line.stage === "failed" ? " is-failed" : "")}
      title={w.title}
      role="status"
    >
      <span className="move-line-text">{w.text}</span>
      {w.anyway && (
        <span className="move-line-act">
          {" · "}
          <button
            type="button"
            className="closing-keep linklike"
            title="Move it even so: what couldn't be checked is allowed"
            onMouseDown={stop}
            onDoubleClick={stop}
            onClick={(e) => {
              e.stopPropagation();
              moveAnyway(line.title);
            }}
          >
            Move anyway
          </button>
        </span>
      )}
      {w.cancel && (
        <span className="move-line-act">
          {" · "}
          <button
            type="button"
            className="closing-keep linklike"
            title={"Cancel the move. It stays " + (line.back ? "on " + (line.from || "the other computer") : "here")}
            onMouseDown={stop}
            onDoubleClick={stop}
            onClick={(e) => {
              e.stopPropagation();
              cancelMove(line.title);
            }}
          >
            Cancel
          </button>
        </span>
      )}
    </span>
  );
}
