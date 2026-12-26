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
 * What the server does (backend core/placement_handoff): a hand move goes
 * only at a turn boundary (a working session is refused, 409
 * `not_at_turn_boundary`), so "at its next pause" is held HERE: the move
 * waits in this window until the session's turn ends, then asks. Cancel
 * before then drops it; nothing was sent. Once it runs it is the server's
 * safe handoff (branch and uncommitted files travel, the tree is checked,
 * a failure rolls back and the session stays), and Bring back is the
 * server's undo of that move.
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
import { placementApi, uncheckedAsk, type PlacementDecision, type PlacementDevices } from "../../lib/placement";
import { deriveSessionState } from "../../lib/sessionState";
import { isRemote } from "../../lib/playbooks";
import { agentName } from "../../lib/agentNames";
import { errMsg } from "../../lib/format";
import { openSettings } from "../../lib/openSettings";
import { queryClient, refreshInstances, useDevices } from "../../state/queries";
import { displayName } from "../../state/store";
import { otherComputers, type OtherComputer, type Targets } from "../bars/items/memory/thisComputerModel";
import { selfName } from "../bars/items/devices/devicesItemModel";
import { actionWord, stateWord } from "../../words";
import "./MoveToMenu.css";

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
              ? "no room"
              : "";
      const always = c.alwaysOn || !!cand?.always_on;
      return {
        key: c.key,
        name: c.name,
        room: c.connected ? [c.free, always ? "always on" : ""].filter(Boolean).join(" · ") : "",
        why,
        note: why ? "" : rule.note,
      };
    });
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

// ---- the move in flight (this window) ---------------------------------------

export type MoveStage = "waiting" | "moving" | "failed";

/** One session's move as its row shows it. */
export interface MoveLine {
  title: string;
  device: string;
  label: string;
  stage: MoveStage;
  /** Bring back: the move is this session coming home. */
  back?: boolean;
  /** failed: the reason, in the server's words. */
  error?: string;
  /** failed: the server asks before moving what it couldn't check. */
  ask?: string;
  /** When the move was asked for (ms). */
  at: number;
  /** failed: the session's activity then; the line goes at the next change. */
  seen?: string;
  /** The device the session was on (Bring back's "Still on mac-mini"). */
  from?: string;
}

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

/** The words of a row's line 2 while it moves, or null. `cancel`: the line
 * ends in Cancel (only before the move starts: nothing was sent yet);
 * `anyway`: it ends in Move anyway (the server asked). */
export function moveLineWords(line: MoveLine | undefined | null): {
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
      title: `Moves to ${to} at its next pause. It finishes its turn first so nothing is lost.`,
      cancel: true,
      anyway: false,
    };
  if (line.stage === "moving")
    return {
      text: `${stateWord("moving")} to ${to}…`,
      title: `${stateWord("moving")} to ${to}. Its branch and uncommitted files go first and are checked there; if anything fails it stays where it was.`,
      cancel: false,
      anyway: false,
    };
  if (line.ask) return { text: line.ask, title: line.ask, cancel: true, anyway: true };
  const why = (line.error || "it could not be reached").replace(/\.$/, "");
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

const RETRY_MS = 5000;
const tried = new Map<string, number>();

/** Move `title` to `device`: at once when it is at a pause, else at its
 * next pause (the line says so, with Cancel). No dialog, no toast. */
export function requestMove(title: string, device: string, label: string): void {
  if (isRemote({ title })) return;
  tried.delete(title);
  useMoves.getState().put({ title, device, label, stage: "waiting", at: Date.now() });
  watch();
  void fire(title);
}

/** Cancel a move that has not started: nothing was sent, nothing changes. */
export function cancelMove(title: string): void {
  const line = useMoves.getState().lines[title];
  if (!line || line.stage === "moving") return;
  tried.delete(title);
  useMoves.getState().drop(title);
}

/** Move anyway: the server couldn't check something (a fence, its prompt
 * box) and asked; the person said go. */
export function moveAnyway(title: string): void {
  const line = useMoves.getState().lines[title];
  if (!line || !line.ask) return;
  if (line.back) {
    const inst = rows().find((r) => r.title === title);
    if (inst) void bringBack(inst, true);
    return;
  }
  useMoves.getState().put({ ...line, stage: "moving", ask: undefined, error: undefined });
  void run(line, true);
}

async function fire(title: string): Promise<void> {
  const line = useMoves.getState().lines[title];
  if (!line || line.stage !== "waiting") return;
  const inst = rows().find((r) => r.title === title);
  if (!inst) return;
  if (!atPause(inst)) return;
  const last = tried.get(title) || 0;
  if (Date.now() - last < RETRY_MS) return;
  tried.set(title, Date.now());
  useMoves.getState().put({ ...line, stage: "moving" });
  await run(line, false);
}

async function run(line: MoveLine, uncheckedOk: boolean): Promise<void> {
  const { title, device } = line;
  const t0 = Date.now() / 1000 - 30;
  try {
    const r = await placementApi.handoff(title, device, uncheckedOk);
    const body = r as { state?: string; code?: string; error?: string };
    if (body.state === "refused") throw new Error(body.error || body.code || "it was refused");
    refreshMoves();
    await settle(line, t0);
  } catch (e) {
    if (useMoves.getState().lines[title] !== undefined && useMoves.getState().lines[title].at !== line.at) return;
    const b = e instanceof ApiError ? ((e.body || {}) as { code?: string; error?: string }) : {};
    if (b.code === "not_at_turn_boundary") {
      // Its turn had not ended after all: back to waiting for the pause.
      useMoves.getState().put({ ...line, stage: "waiting" });
      return;
    }
    const ask = uncheckedAsk(e);
    const inst = rows().find((x) => x.title === title);
    useMoves.getState().put({
      ...line,
      stage: "failed",
      ask: ask || undefined,
      error: ask ? undefined : shortError(b.error || errMsg(e), title, line.label || device),
      seen: inst ? String(inst.activity || "") : "",
    });
  }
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

const SETTLE_MS = 2000;
const SETTLE_MAX = 10 * 60 * 1000;

/** Follow a running move until the server says how it ended: done (the
 * line goes; the row is under the other computer now), or rolled back /
 * refused (the line says why; the session stayed). */
async function settle(line: MoveLine, since: number): Promise<void> {
  const end = Date.now() + SETTLE_MAX;
  while (Date.now() < end) {
    await new Promise((r) => setTimeout(r, SETTLE_MS));
    const cur = useMoves.getState().lines[line.title];
    if (!cur || cur.at !== line.at) return;
    let list: MoveRecord[] = [];
    try {
      list = (await api<{ moves: MoveRecord[] }>("/api/placement/moves")).moves || [];
    } catch {
      continue;
    }
    queryClient.setQueryData(["placement-moves"], { moves: list });
    const rec = list.find((m) => m.title === line.title && (m.started || 0) >= since);
    if (!rec || rec.state === "running") continue;
    if (rec.state === "done") {
      useMoves.getState().drop(line.title);
      void refreshInstances();
      return;
    }
    const inst = rows().find((x) => x.title === line.title);
    useMoves.getState().put({
      ...line,
      stage: "failed",
      error: shortError(rec.error || "", line.title, line.label || line.device),
      seen: inst ? String(inst.activity || "") : "",
    });
    return;
  }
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
 * on failure). The row says "Moving to ethan-laptop…" meanwhile. */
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
    return;
  }
  try {
    await placementApi.undo(rec.id, uncheckedOk);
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
  }
}

let unwatch: (() => void) | null = null;

/** While any move waits or failed: each instances update fires the ones
 * whose session reached its pause, drops the ones whose session is gone,
 * and clears a failure once the session changes. Off when none is left. */
function watch(): void {
  if (unwatch) return;
  const tick = () => {
    const lines = useMoves.getState().lines;
    const titles = Object.keys(lines);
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
      if (!inst) {
        if (line.stage !== "moving") useMoves.getState().drop(t);
        continue;
      }
      if (line.stage === "waiting") void fire(t);
      else if (line.stage === "failed" && !line.ask && line.seen !== undefined && String(inst.activity || "") !== line.seen)
        useMoves.getState().drop(t);
    }
  };
  const off = queryClient.getQueryCache().subscribe((ev) => {
    if (ev.type === "updated" && ev.query.queryKey[0] === "instances") tick();
  });
  const timer = setInterval(tick, RETRY_MS);
  unwatch = () => {
    off();
    clearInterval(timer);
  };
}

/** A row's move line (null while it is not moving). */
export function useMoveLine(title: string): MoveLine | null {
  return useMoves((s) => s.lines[title] ?? null);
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

function cachedTargets(inst: Partial<Instance>): MoveTarget[] {
  const decision = queryClient.getQueryData<PlacementDecision>([DECIDE_KEY, inst.title || ""]) ?? null;
  return moveTargets({ computers: cachedComputers(), decision, on: inst.device || undefined });
}

// ---- the menus --------------------------------------------------------------

/** Add a computer…: Settings › Your computers, where it is done (T-145
 * gives it its own dialog). */
function addComputer(): MenuItem {
  return { id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: () => openSettings("devices") };
}

/** One computer's row. `pick` moves to it. */
function targetRow(t: MoveTarget, pick: (t: MoveTarget) => void, current?: boolean): MenuItem {
  return {
    id: "move-to:" + t.key,
    label: t.name,
    icon: "device",
    checked: current ? true : undefined,
    detail: current ? "at its next pause" : t.room || undefined,
    sub: t.note || undefined,
    disabled: t.why || undefined,
    onSelect: () => pick(t),
  };
}

/** The Move to submenu of one session: Cancel the move (while one waits),
 * Bring back to this computer (a session that was moved from here), what
 * stops here, the computers, Add a computer…. Pure over its inputs. */
export function moveToEntries(o: {
  inst: Partial<Instance>;
  targets: MoveTarget[];
  line?: MoveLine | null;
  /** This computer's name ("Bring back to ethan-laptop"). */
  here: string;
  /** A finished move from here put it where it is: Bring back can undo it. */
  canBringBack?: boolean;
  onMove(t: MoveTarget): void;
  onCancel(): void;
  onBringBack(): void;
}): MenuEntry[] {
  const out: MenuEntry[] = [];
  const remote = isRemote(o.inst);
  if (o.line && o.line.stage === "waiting") {
    out.push({ id: "move-cancel", label: "Cancel the move", icon: "x", onSelect: o.onCancel });
    out.push({ kind: "group" });
  }
  if (remote) {
    const where = o.inst.device_label || o.inst.device || "the other computer";
    out.push(
      o.canBringBack
        ? { id: "bring-back", label: BRING_BACK + " to " + o.here, icon: "undo", onSelect: o.onBringBack }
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
  const note = staysHereNote(o.inst);
  if (note) out.push({ kind: "group", label: note, wrap: true });
  if (!o.targets.length) out.push({ id: "move-none", label: "No other computer yet", icon: "device", disabled: "add one first" });
  for (const t of o.targets) out.push(targetRow(t, o.onMove, o.line?.stage === "waiting" && o.line.device === t.key));
  out.push({ kind: "group" });
  out.push(addComputer());
  return out;
}

/** The session menu's Move to › for one session, from the cached reads
 * (useMoveData keeps them fresh while the menu is open). */
export function moveToSubmenu(inst: Partial<Instance>): MenuEntry[] {
  const devices = queryClient.getQueryData<DevicesResponse>(["devices"]);
  const moves = (queryClient.getQueryData<{ moves: MoveRecord[] }>(["placement-moves"]) || {}).moves;
  const title = inst.title || "";
  const line = useMoves.getState().lines[title] ?? null;
  return moveToEntries({
    inst,
    targets: cachedTargets(inst),
    line,
    here: selfName(devices),
    canBringBack: !!moveOf(inst, moves),
    onMove: (t) => requestMove(title, t.key, t.name),
    onCancel: () => cancelMove(title),
    onBringBack: () => void bringBack(inst as Instance),
  });
}

/** Move several (the selection's Move to ▾, a computer's "Move idle
 * sessions to ›"): one row per computer; one that none of them can go to
 * says why. Each session still moves at its own next pause. */
export function moveManyEntries(titles: string[], onDone?: () => void): MenuEntry[] {
  const mine = titles.filter((t) => !isRemote({ title: t }));
  const targets = moveTargets({ computers: cachedComputers() });
  const out: MenuEntry[] = [];
  if (!mine.length) {
    out.push({ id: "move-none", label: "Nothing here to move", disabled: "they run on other computers" });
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
export function MoveRowLine({ line }: { line: MoveLine }) {
  const w = moveLineWords(line);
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
