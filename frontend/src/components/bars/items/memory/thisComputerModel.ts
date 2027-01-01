/** The This computer popover (SPEC §13.1 "What you see"), as pure functions.
 * MemoryPopover.tsx draws it; the bottom bar's memory item and the Devices
 * popover's "This computer ›" row open it.
 *
 *   head        This computer · studio-laptop
 *   meters      Memory 22.4 of 25.4 GB · CPU 34% (only the short one amber)
 *               under Memory: Sessions 9.6 GB · MindFlock 0.8 GB · everything else 12.0 GB
 *   lead        ONE sentence: "All fine. Nothing to do." when calm;
 *               "Memory is tight. MindFlock put 2 idle sessions to sleep.
 *               Next, docs-refresh can move to mac-mini." + Don't move it
 *   steps       What MindFlock does, gentlest first (only while short)
 *   biggest     Biggest sessions here, each with its one action (only while short)
 *   others      Your other computers (only while calm)
 *
 * Where each fact comes from (the popover's queries, read only while open):
 * GET /api/system/memory (levels, the launch gate's queue, long commands'
 * CPU), GET /api/memory (each session's memory), GET /api/self/memory
 * (MindFlock's own), GET /api/memory/capacity → shield.episode (what this
 * episode put to sleep), GET /api/placement/devices (the other computers,
 * which take sessions, the move mode), GET /api/placement/proposals and
 * /moves (the move that comes next), GET /api/placement/stays (why one
 * stays). Nothing here fetches. */

import type { DevicesResponse, MemoryReading } from "../../../../api/types";
import { deviceLabel } from "../../../../lib/devices";
import { PRESSURE } from "../../../../words";
import type { CapabilityReport, MoveProposal, PlacementDevices } from "../../../../lib/placement";
import type { MemoryDetail } from "../../../usage/memoryModel";
import { machineFromDetail, machineFromReading } from "../../../usage/memoryModel";
import { linkedDevices } from "../devices/devicesItemModel";
import { shortNow, type ShortWhat } from "./memoryItemModel";

export const CALM_LEAD = "All fine. Nothing to do.";
/** The footer row (Settings › Your computers › When this computer runs short). */
export const FOOTER_THIS = "When this computer runs short…";
export const FOOTER_OTHER = "Your computers in Settings";
/** How many sessions "Biggest sessions here" lists. */
export const BIGGEST_MAX = 4;
/** The server's "stays" words for a pause that is only a matter of time: the
 * ladder still moves it at its next pause (placement_handoff STAYS_WORDS
 * "not_at_turn_boundary"), so the row offers Move to. */
const PASSING = new Set(["it is mid-turn"]);

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** "22.4" — GB with one decimal, from MB. */
export function gb1(mb: number): string {
  return (Math.max(0, mb) / 1024).toFixed(1);
}

function plural(n: number, one: string, many: string): string {
  return n + " " + (n === 1 ? one : many);
}

// ---- inputs -------------------------------------------------------------------

/** One session on this computer, as the popover needs it. */
export interface HereSession {
  title: string;
  agent: string;
  /** The resolved agent (Instance.provider), for what it can do. */
  provider?: string;
  /** working · idle · asleep · other (asks, failed, starting…). */
  state: "working" | "idle" | "asleep" | "other";
  /** Asleep because memory was low (SleepInfo.reason "memory"). */
  sleptForMemory?: boolean;
}

/** A move under way from this computer (GET /api/placement/moves). */
export interface MoveRec {
  id?: string;
  title?: string;
  device?: string;
  state?: string;
  auto?: boolean;
}

/** GET /api/memory/capacity → shield.episode (core.memory_episode.status). */
export interface EpisodeStatus {
  open?: { slept?: string[]; moved?: Array<{ title?: string }>; held?: string[] } | null;
  recent?: Array<{ ended?: number; moved?: Array<{ title?: string }> }>;
}

export interface ThisComputerInput {
  reading: MemoryReading | null | undefined;
  detail?: MemoryDetail | null;
  /** MindFlock's own memory, MB (GET /api/self/memory own_mb). */
  selfMb?: number | null;
  episode?: EpisodeStatus | null;
  placement?: PlacementDevices | null;
  targets?: Targets | null;
  /** GET /api/devices: which of your computers are linked and connected. */
  devices?: DevicesResponse | null;
  proposals?: MoveProposal[] | null;
  moves?: MoveRec[] | null;
  sessions: HereSession[];
  /** title → why it stays ("" = it may move by itself); absent = not known yet. */
  stays?: Record<string, string> | null;
}

// ---- the other computers -----------------------------------------------------

/** A Move to row's second line for a computer on an older MindFlock (GET
 * /api/devices `move_note`): what does not travel, before the click. */
export const OLDER_MOVE_NOTE = "older MindFlock · the conversation goes as a summary";

export interface OtherComputer {
  key: string;
  name: string;
  connected: boolean;
  /** fine · memory tight · CPU busy · not connected · not reporting */
  word: string;
  /** "9.8 GB free", or "" when not known. */
  free: string;
  takes: boolean;
  alwaysOn: boolean;
  report: CapabilityReport | null;
  /** What a move there can't carry, said before the move ("" = all of it):
   * an older MindFlock takes the conversation only as a summary. */
  moveNote?: string;
}

function reportWord(r: CapabilityReport | null): string {
  if (!r) return "not reporting";
  const mem = r.headroom?.memory?.level;
  if (mem === "low" || mem === "critical") return PRESSURE.memory.short;
  const cpu = r.headroom?.cpu?.level;
  if (cpu === "busy" || cpu === "overloaded") return PRESSURE.cpu.short;
  return "fine";
}

/** The person's switches per computer (GET /api/placement/takes
 * `targets`: "Devices that can take sessions", "Always on"). */
export type Targets = Record<string, { takes?: boolean; always_on?: boolean } | undefined>;

/** Your other computers: the linked ones (GET /api/devices, as the Devices
 * popover lists them), each with the numbers of placement's last pull of
 * its report; connected first, then by name. A stale or failed pull is
 * "not connected" or "not reporting", never old numbers shown as now's.
 * Whether one takes sessions is the person's switch (`targets`); without it
 * (an older server), the report's own seat. Without the devices list, the
 * peers placement knows. */
export function otherComputers(
  placement: PlacementDevices | null | undefined,
  targets?: Targets | null,
  devices?: DevicesResponse | null,
): OtherComputer[] {
  const peers = new Map((placement?.peers || []).map((p) => [p.device, p]));
  const linked = devices ? linkedDevices(devices) : null;
  const keys = linked ? linked.map((d) => d.device) : [...peers.keys()];
  const out = keys.map((key): OtherComputer => {
    const p = peers.get(key);
    const d = linked?.find((x) => x.device === key);
    const fresh = p && p.ok && !p.stale && p.report ? p.report : null;
    const avail = num(fresh?.headroom?.memory?.available_mb);
    const connected = d ? !!d.connected : !!p && p.ok && !p.stale && !p.offline_since;
    const name =
      String(fresh?.label || p?.report?.label || "").trim() ||
      (d && linked ? deviceLabel(d, linked, devices?.self?.host || "") : "") ||
      String(p?.host || key);
    return {
      key,
      name,
      connected,
      word: !connected ? "not connected" : reportWord(fresh),
      free: avail != null ? gb1(avail) + " GB free" : "",
      takes: targets ? !!targets[key]?.takes : !!fresh?.seat?.here,
      alwaysOn: !!targets?.[key]?.always_on,
      report: fresh,
      moveNote: d?.move_note ? OLDER_MOVE_NOTE : "",
    };
  });
  out.sort((a, b) => Number(b.connected) - Number(a.connected) || a.name.localeCompare(b.name));
  return out;
}

/** "fine · 9.8 GB free · takes sessions" */
export function otherLine(c: OtherComputer): string {
  return [c.word, c.connected ? c.free : "", c.connected && c.takes ? "takes sessions" : ""].filter(Boolean).join(" · ");
}

/** The computers a session can move to now: connected, reading fine, taking
 * sessions. The first is the one Move to names. */
export function takers(
  placement: PlacementDevices | null | undefined,
  targets?: Targets | null,
  devices?: DevicesResponse | null,
): OtherComputer[] {
  const all = otherComputers(placement, targets, devices).filter((c) => c.connected && c.takes && c.word === "fine");
  // "Always on" first (SPEC §13.1 "Where it goes").
  return [...all.filter((c) => c.alwaysOn), ...all.filter((c) => !c.alwaysOn)];
}


function labelOf(placement: PlacementDevices | null | undefined, key: string, fallback = ""): string {
  const c = otherComputers(placement).find((x) => x.key === key);
  return c?.name || fallback || key || "another computer";
}

// ---- the meters ----------------------------------------------------------------

export interface Meter {
  label: "Memory" | "CPU";
  /** 0–100, or null when not measured. */
  pct: number | null;
  text: string;
  hot: boolean;
}

export function meters(reading: MemoryReading | null | undefined, detail?: MemoryDetail | null): Meter[] {
  const short = shortNow(reading);
  const m = detail?.system ? machineFromDetail(detail.system) : machineFromReading(reading);
  const memPct = m.totalMb && m.usedMb != null ? Math.round((m.usedMb / m.totalMb) * 100) : null;
  const util = num(reading?.cpu?.util);
  return [
    {
      label: "Memory",
      pct: memPct,
      text: m.totalMb && m.usedMb != null ? gb1(m.usedMb) + " of " + gb1(m.totalMb) + " GB" : "not measured",
      hot: short === "memory",
    },
    {
      label: "CPU",
      pct: util != null ? Math.round(Math.max(0, Math.min(100, util))) : null,
      text: util != null ? Math.round(Math.max(0, Math.min(100, util))) + "%" : cpuFallback(reading),
      hot: short === "cpu",
    },
  ];
}

function cpuFallback(r: MemoryReading | null | undefined): string {
  const lvl = r?.cpu?.level;
  return lvl === "busy" || lvl === "overloaded" ? "busy" : lvl === "ok" ? "fine" : "not measured";
}

/** Under the Memory meter, what the memory is: "Sessions 9.6 GB · MindFlock
 * 0.8 GB · everything else 12.0 GB". "" without a per-session reading. */
export function memoryParts(reading: MemoryReading | null | undefined, detail?: MemoryDetail | null, selfMb?: number | null): string {
  if (!detail?.sessions) return "";
  const m = detail.system ? machineFromDetail(detail.system) : machineFromReading(reading);
  if (m.usedMb == null) return "";
  const sessions = detail.sessions.reduce((s, r) => s + (num(r.mb) || 0), 0);
  const own = num(selfMb) ?? (detail.others || []).filter((o) => o.server).reduce((s, o) => s + (num(o.mb) || 0), 0);
  const rest = Math.max(0, m.usedMb - sessions - own);
  return "Sessions " + gb1(sessions) + " GB · MindFlock " + gb1(own) + " GB · everything else " + gb1(rest) + " GB";
}

// ---- the lead ------------------------------------------------------------------

/** The move that comes next from this computer, and how to say no to it. */
export interface NextMove {
  title: string;
  to: string;
  /** "proposal": the ladder offers it (Ask me); Don't move it dismisses it.
   * "moving": it is already on its way (it goes at its next pause). */
  kind: "proposal" | "moving";
  /** The proposal's id (Don't move it), or the move's. */
  id: string;
}

export function nextMove(input: Pick<ThisComputerInput, "proposals" | "moves" | "sessions" | "placement">): NextMove | null {
  const here = new Set(input.sessions.map((s) => s.title));
  const moving = (input.moves || []).find((m) => m.state === "running" && m.title && here.has(m.title));
  if (moving)
    return { kind: "moving", title: moving.title!, to: labelOf(input.placement, moving.device || ""), id: String(moving.id || "") };
  const prop = [...(input.proposals || [])].sort((a, b) => (b.at || 0) - (a.at || 0)).find((p) => p.title && here.has(p.title));
  if (prop) return { kind: "proposal", title: prop.title, to: prop.label || labelOf(input.placement, prop.device), id: prop.id };
  return null;
}

/** The sessions asleep for memory now (this episode's, and any still asleep
 * for memory). */
export function sleptForMemory(input: Pick<ThisComputerInput, "episode" | "sessions">): string[] {
  const out = new Set<string>();
  for (const t of input.episode?.open?.slept || []) if (t) out.add(t);
  for (const s of input.sessions) if (s.state === "asleep" && s.sleptForMemory) out.add(s.title);
  return [...out];
}

/** How many starts wait in the launch gate. */
export function queuedStarts(reading: MemoryReading | null | undefined): number {
  return (reading?.gate?.queued || []).length;
}

export interface Lead {
  text: string;
  /** The one thing you can change: Don't move it (this once). */
  keep: NextMove | null;
}

export function leadOf(input: ThisComputerInput): Lead {
  const short = shortNow(input.reading);
  if (!short) return { text: CALM_LEAD, keep: null };
  let what: string;
  if (short === "memory") {
    const n = sleptForMemory(input).length;
    what = "Memory is tight." + (n ? " MindFlock put " + plural(n, "idle session", "idle sessions") + " to sleep." : "");
  } else {
    const q = queuedStarts(input.reading);
    what = "CPU is busy." + (q ? " New starts wait (" + q + " queued)." : "");
  }
  const next = nextMove(input);
  if (!next) return { text: what, keep: null };
  if (next.kind === "moving") return { text: what + " Next, " + next.title + " moves to " + next.to + " at its next pause.", keep: null };
  return { text: what + " Next, " + next.title + " can move to " + next.to + ".", keep: next };
}

// ---- the steps -------------------------------------------------------------------

export interface Step {
  n: number;
  text: string;
  done: boolean;
  /** The step MindFlock is on now. */
  now: boolean;
  note: string;
  /** Does not apply (sleep, while only the CPU is busy). */
  na: boolean;
}

export function stepsOf(input: ThisComputerInput): Step[] {
  const short = shortNow(input.reading);
  if (!short) return [];
  const q = queuedStarts(input.reading);
  const slept = sleptForMemory(input).length;
  const next = nextMove(input);
  const moved = (input.episode?.open?.moved || []).length;
  const to = takers(input.placement, input.targets, input.devices)[0];
  const steps: Step[] = [
    { n: 1, text: "New starts wait", done: true, now: false, note: q ? q + " queued" : "", na: false },
    {
      n: 2,
      text: "Idle sessions sleep",
      done: short === "memory" && slept > 0,
      now: false,
      note: short === "cpu" ? "frees memory, not CPU" : slept ? slept + " asleep" : "",
      na: short === "cpu",
    },
    {
      n: 3,
      text: to ? "Sessions move to " + to.name : "Sessions move to another computer",
      done: moved > 0 && !next,
      now: false,
      note: next ? next.title + " next" : moved ? plural(moved, "session", "sessions") + " moved" : "",
      na: false,
    },
    { n: 4, text: "New turns pause", done: false, now: false, note: "", na: false },
  ];
  const cur = next ? steps[2] : steps.find((s) => !s.done && !s.na);
  if (cur) cur.now = true;
  return steps;
}

// ---- Biggest sessions here ---------------------------------------------------------

export type BigAction =
  | { kind: "wake" }
  | { kind: "sleep" }
  | { kind: "move"; device: string; label: string }
  | { kind: "moving"; label: string }
  | { kind: "stays"; why: string }
  | { kind: "none" };

export interface BigRow {
  title: string;
  agent: string;
  provider?: string;
  /** "3.1 GB", "42% CPU", "asleep", or "". */
  amount: string;
  action: BigAction;
}

/** CPU each session's long commands use now, % of one core (summed). */
function cpuByTitle(reading: MemoryReading | null | undefined): Map<string, number> {
  const out = new Map<string, number>();
  for (const c of reading?.long_commands || []) {
    if (!c?.title) continue;
    out.set(c.title, (out.get(c.title) || 0) + (num(c.cpu_pct) || 0));
  }
  return out;
}

/** The top sessions by memory (or CPU, while only the CPU is busy), each
 * with its own action. Short of memory: the biggest awake ones, then the
 * ones asleep (Wake). Short of CPU: by CPU, and never Sleep (it frees
 * memory, not CPU). */
export function biggestOf(input: ThisComputerInput): BigRow[] {
  const short = shortNow(input.reading);
  if (!short) return [];
  const byCpu = short === "cpu";
  const mb = new Map((input.detail?.sessions || []).map((r) => [r.title, num(r.mb) || 0]));
  const cpu = cpuByTitle(input.reading);
  const awake = input.sessions.filter((s) => s.state !== "asleep");
  let rows: HereSession[];
  if (byCpu) {
    rows = [...awake]
      .filter((s) => cpu.has(s.title) || s.state === "working")
      .sort((a, b) => (cpu.get(b.title) || 0) - (cpu.get(a.title) || 0) || Number(b.state === "working") - Number(a.state === "working"))
      .slice(0, BIGGEST_MAX);
  } else {
    const big = [...awake].filter((s) => (mb.get(s.title) || 0) > 0).sort((a, b) => (mb.get(b.title) || 0) - (mb.get(a.title) || 0));
    rows = big.slice(0, BIGGEST_MAX).concat(input.sessions.filter((s) => s.state === "asleep"));
  }
  const target = takers(input.placement, input.targets, input.devices)[0];
  const moving = new Map((input.moves || []).filter((m) => m.state === "running" && m.title).map((m) => [m.title!, m]));
  return rows.map((s): BigRow => {
    const asleep = s.state === "asleep";
    const amount = byCpu
      ? cpu.has(s.title)
        ? Math.round(cpu.get(s.title)!) + "% CPU"
        : ""
      : asleep
        ? "asleep"
        : gb1(mb.get(s.title) || 0) + " GB";
    const mv = moving.get(s.title);
    let action: BigAction;
    if (mv) action = { kind: "moving", label: labelOf(input.placement, mv.device || "") };
    else if (asleep && !byCpu) action = { kind: "wake" };
    else if (s.state === "idle" && !byCpu) action = { kind: "sleep" };
    else {
      const why = input.stays ? input.stays[s.title] : undefined;
      if (why === undefined) action = { kind: "none" };
      else if (why && !PASSING.has(why)) action = { kind: "stays", why };
      else if (target) action = { kind: "move", device: target.key, label: target.name };
      else action = { kind: "stays", why: "no computer can take it" };
    }
    return { title: s.title, agent: s.agent, ...(s.provider ? { provider: s.provider } : {}), amount, action };
  });
}

/** "Sleep idle sessions" at the head of the list: while memory is tight and
 * an idle session is awake. */
export function idleAwake(input: Pick<ThisComputerInput, "reading" | "sessions">): string[] {
  if (shortNow(input.reading) !== "memory") return [];
  return input.sessions.filter((s) => s.state === "idle").map((s) => s.title);
}

/** The titles whose "stays" words the list needs (the ones that may get a
 * Move to). */
export function staysWanted(input: Omit<ThisComputerInput, "stays">): string[] {
  return biggestOf({ ...input, stays: null })
    .filter((r) => r.action.kind === "none")
    .map((r) => r.title);
}

// ---- another computer's popover ---------------------------------------------------

/** The head's muted words for another computer: "always on · takes sessions". */
export function otherStatus(c: OtherComputer): string {
  return [c.alwaysOn ? "always on" : "", c.takes ? "takes sessions" : ""].filter(Boolean).join(" · ");
}

/** Another computer's meters, from its last report. */
export function reportMeters(c: OtherComputer): Meter[] {
  const r = c.report;
  const ram = num(r?.ram_mb);
  const avail = num(r?.headroom?.memory?.available_mb);
  const used = ram && avail != null ? Math.max(0, ram - Math.min(avail, ram)) : null;
  const util = num(r?.headroom?.cpu?.util_pct);
  return [
    {
      label: "Memory",
      pct: ram && used != null ? Math.round((used / ram) * 100) : null,
      text: ram && used != null ? gb1(used) + " of " + gb1(ram) + " GB" : "not measured",
      hot: c.word === "memory tight",
    },
    {
      label: "CPU",
      pct: util != null ? Math.round(Math.max(0, Math.min(100, util))) : null,
      text: util != null ? Math.round(Math.max(0, Math.min(100, util))) + "%" : "not measured",
      hot: c.word === "CPU busy",
    },
  ];
}

/** Another computer's one sentence. */
export function otherLead(c: OtherComputer): string {
  if (c.word === "not connected") return "Not connected. Its last numbers are not shown.";
  if (c.word === "not reporting") return "Connected, but it hasn't reported its memory and CPU.";
  if (c.word === "memory tight") return "Memory is tight there. Its own MindFlock eases it.";
  if (c.word === "CPU busy") return "CPU is busy there. Its own MindFlock eases it.";
  return CALM_LEAD;
}

export type { ShortWhat };
