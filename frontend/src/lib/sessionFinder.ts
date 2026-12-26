/** Find a session: the quick switcher that replaced the rail's filter box.
 *
 * "/" (outside a text field or terminal), the rail's "Find" button, or the
 * palette's "Find a session…" opens the command palette in its sessions-only
 * mode: type part of a session's name, branch, task (its summary or prompt)
 * or device, ↑/↓, Enter opens it, Esc closes. The rail itself never narrows:
 * 20–40 sessions on several devices read better whole, grouped and folded,
 * with a finder one key away.
 *
 * The matching is pure (`findSessions`), so it is tested without a DOM; the
 * palette (components/palette/CommandPalette) draws the rows. */

import { create } from "zustand";
import { useUi } from "../state/store";
import { searchTokens } from "./rowSearch";
import type { SessionState } from "./sessionState";
import { chipOf, type StateTone } from "./stateWords";

/** One live session, as the finder searches it. */
export interface FinderRow {
  /** The session's key (its title; `<device>::<title>` for another device's). */
  title: string;
  /** What its rail row is called (the rename, else the ticket/PR label). */
  name: string;
  branch?: string;
  /** Its description: the purpose summary when the server sent one, else the
   * task line the rail shows. */
  task?: string;
  /** The device it runs on — a host, a device key, or a peer's name; this
   * device's host for a session here (so "laptop" finds them too). */
  device?: string;
  /** It runs on this device: the row's second line leaves the device out. */
  here?: boolean;
}

/** How strongly one token matched one row: lower is better, -1 = no match.
 * The name first (a prefix beats a substring), then the branch, the task,
 * the device. */
function tokenScore(row: FinderRow, tok: string): number {
  const name = row.name.toLowerCase();
  if (name.startsWith(tok)) return 0;
  if (name.split(/[\s\-_/.:]+/).some((w) => w.startsWith(tok))) return 1;
  if (name.includes(tok) || row.title.toLowerCase().includes(tok)) return 2;
  if ((row.branch || "").toLowerCase().includes(tok)) return 3;
  if ((row.task || "").toLowerCase().includes(tok)) return 4;
  if ((row.device || "").toLowerCase().includes(tok)) return 5;
  return -1;
}

/** The rows matching `query`, best first. Every whitespace-separated token
 * must match somewhere in the row (name, title, branch, task or device), so
 * "laptop api" finds the api session on the laptop. Ties keep the input order
 * (the caller passes the rail's order). An empty query lists everything:
 * the sessions that need you first (in `needs`' order — the bell's), then
 * the rest in rail order. Pure. */
export function findSessions<R extends FinderRow>(rows: readonly R[], query: string, needs: readonly string[] = []): R[] {
  const toks = searchTokens(query);
  if (!toks.length) {
    const rank = new Map(needs.map((t, i) => [t, i]));
    return rows
      .map((r, i) => ({ r, i, n: rank.has(r.title) ? rank.get(r.title)! : Infinity }))
      .sort((a, b) => a.n - b.n || a.i - b.i)
      .map((x) => x.r);
  }
  const out: { r: R; s: number; i: number }[] = [];
  rows.forEach((r, i) => {
    let s = 0;
    for (const t of toks) {
      const one = tokenScore(r, t);
      if (one < 0) return;
      s += one;
    }
    out.push({ r, s, i });
  });
  return out.sort((a, b) => a.s - b.s || a.i - b.i).map((x) => x.r);
}

/** Whether the finder's rows come from more than one device: then every row
 * names its device, this one's included ("This device"). */
export function finderManyDevices(rows: readonly Pick<FinderRow, "here">[]): boolean {
  return rows.some((r) => !r.here);
}

/** The second line of a finder row: device · branch · task, whichever it
 * has. Its device is named whenever more than one is known (`many`, see
 * finderManyDevices) — "This device" for a session here — so two sessions
 * called "api" on two machines never read alike; with one device there is
 * nothing to tell apart and the device is left out. */
export function finderSub(row: FinderRow, many = false): string {
  const device = row.here ? (many ? "This computer" : "") : row.device;
  return [device, row.branch, row.task].filter(Boolean).join(" · ");
}

// --- A row's state chip ---------------------------------------------------------

/** The palette's class suffix for each of the table's four tones
 * (CommandPalette.css `.palette-state.tone-*`). */
const FINDER_TONE: Record<StateTone, string> = {
  attention: "attention",
  failed: "broken",
  working: "working",
  quiet: "neutral",
};

/** A finder row's chip: the SAME word and tone the rail, the grid and the
 * phone show (lib/stateWords `chipOf`) — "Paused", never "Paused before
 * Push"; "Your step", never "Your step: <stop>"; "Ready to check", not "Idle",
 * for finished work with an open check card; "Offline" for an agent that
 * died. A rarer state without a table word keeps its own label and its own
 * fine tone. `tone` is the palette's class suffix. */
export function finderState(
  ss: Pick<SessionState, "state" | "reason" | "label" | "tone" | "end">,
  inst?: { asking?: { kind?: unknown } | null } | null
): { label: string; tone: string } {
  const c = chipOf(ss, inst);
  return { label: c.label, tone: c.key ? FINDER_TONE[c.tone] : ss.tone };
}

// --- The palette's mode -------------------------------------------------------

export type PaletteScope = "all" | "sessions";

/** Which mode the command palette opens in: "sessions" only for the one
 * opening the finder asked for. The palette puts it back to "all" when it
 * closes, so Ctrl+P is always the full palette. */
export const usePaletteScope = create<{ scope: PaletteScope }>(() => ({ scope: "all" }));

export function resetPaletteScope() {
  if (usePaletteScope.getState().scope !== "all") usePaletteScope.setState({ scope: "all" });
}

/** "/" — open the palette as the session finder; again, close it. From the
 * full palette, switch it to the finder. */
export function openSessionFinder() {
  const ui = useUi.getState();
  const open = ui.openDialog === "palette";
  if (open && usePaletteScope.getState().scope === "sessions") {
    ui.closeDialog();
    return;
  }
  usePaletteScope.setState({ scope: "sessions" });
  if (!open) ui.openDialogFor("palette");
}
