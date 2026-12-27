/** Select ▾ in the sidebar head, and the head while something is selected
 * (SPEC §5.2.1, OD-86).
 *
 *   Select ▾   All waiting on you        2
 *              All stopped or failing    1
 *              All finished              3
 *              All sleeping              0   (greyed)
 *              All working               4
 *              All idle or waiting their turn   2
 *              ─────────
 *              Every session            12
 *              Or Ctrl+click rows, Shift+click for a run
 *
 * The six state groups split the sessions with nothing left over and
 * nothing counted twice, so they add up to Every session. "All waiting on
 * you" is the sessions in Needs you's Waiting on you group (the server's
 * one list, lib/oneList, band `blocked`): the same number the page shows.
 * A pick selects exactly that group (what was selected before is let go);
 * the selection bar (./SelectionBar) then acts on it.
 *
 * While select mode is on, the head reads "3 selected · Select ▾ · ✕"
 * instead of "Sessions 12 · sort · filter": the same row, the same height,
 * so nothing under it moves. Esc (or the ✕) clears the selection. */

import { useEffect, useMemo, useRef, useState } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { isEditingTarget } from "../../lib/keymap";
import { BAND_ORDER, useOneList, type Band } from "../../lib/oneList";
import { deriveSessionState } from "../../lib/sessionState";
import { useUi } from "../../state/store";
import type { StateId } from "../../words";
import { btnClass } from "../ui/Button";
import { Menu, type MenuEntry } from "../ui/Menu";
import { Tooltip } from "../ui/Tooltip";
import { rowStatus } from "./rowStatus";
import { useSelectionPanel } from "./SelectionBar";

export type StateGroupId = "waiting" | "stopped" | "finished" | "sleeping" | "working" | "idle";

/** The groups in the menu's order, with their words. */
export const STATE_GROUPS: ReadonlyArray<{ id: StateGroupId; label: string }> = [
  { id: "waiting", label: "All waiting on you" },
  { id: "stopped", label: "All stopped or failing" },
  { id: "finished", label: "All finished" },
  { id: "sleeping", label: "All sleeping" },
  { id: "working", label: "All working" },
  { id: "idle", label: "All idle or waiting their turn" },
];

export const EVERY_SESSION = "Every session";

/** The group of one session: from its status icon's state (the row's own,
 * ./rowStatus) and the band of its most pressing card on the server's one
 * list. With the list loaded, "waiting" is exactly its Waiting on you group;
 * without it (an older server) the row's own asks / paused say it. Every
 * session lands in exactly one group. Pure. */
export function stateGroupOf(state: StateId, band: Band | null, haveList: boolean): StateGroupId {
  if (band === "blocked") return "waiting";
  if (!haveList && (state === "asks" || state === "paused")) return "waiting";
  if (band === "trouble" || state === "failed" || state === "offline") return "stopped";
  // Its icon says asleep: it is with the sleeping ones, even with work to
  // check (Sleep and Wake are what a pick of this group is for).
  if (state === "asleep") return "sleeping";
  if (band === "to_check" || state === "review" || state === "landed") return "finished";
  if (state === "working") return "working";
  return "idle";
}

/** The most pressing band each session has a card in. Pure. */
export function bandsBySession(cards: ReadonlyArray<{ band: Band; session: { title: string } | null }>): Map<string, Band> {
  const out = new Map<string, Band>();
  for (const c of cards) {
    const t = c.session?.title;
    if (!t) continue;
    const had = out.get(t);
    if (!had || BAND_ORDER.indexOf(c.band) < BAND_ORDER.indexOf(had)) out.set(t, c.band);
  }
  return out;
}

export type StateGroups = Record<StateGroupId, string[]> & { all: string[] };

/** The sessions of every group, in the order given. A row still being
 * made is in none (nothing can act on it yet). Pure but for the state
 * reader, which a test may hand in. */
export function groupSessions(
  sessions: readonly Instance[],
  bands: ReadonlyMap<string, Band>,
  haveList: boolean,
  stateOf: (inst: Instance) => StateId = (inst) => rowStatus(inst, deriveSessionState(inst)).state,
): StateGroups {
  const out: StateGroups = { waiting: [], stopped: [], finished: [], sleeping: [], working: [], idle: [], all: [] };
  for (const inst of sessions) {
    if (inst.pending) continue;
    out.all.push(inst.title);
    out[stateGroupOf(stateOf(inst), bands.get(inst.title) ?? null, haveList)].push(inst.title);
  }
  return out;
}

/** Select exactly `titles` (the rest let go) and turn select mode on. */
export function selectExactly(titles: readonly string[]): void {
  useUi.setState({
    bulkSelected: new Set(titles),
    bulkMode: titles.length > 0 || useUi.getState().bulkMode,
    bulkAnchor: titles.length ? titles[titles.length - 1] : null,
  });
}

/** The menu's rows. Pure. */
export function selectEntries(groups: StateGroups, pick: (titles: string[]) => void): MenuEntry[] {
  const out: MenuEntry[] = [{ kind: "group", label: "Select" }];
  for (const g of STATE_GROUPS) {
    const titles = groups[g.id];
    out.push({
      id: "select." + g.id,
      label: g.label,
      detail: String(titles.length),
      disabled: titles.length ? undefined : "None now",
      onSelect: () => pick(titles),
    });
  }
  out.push({ kind: "group" });
  out.push({
    id: "select.all",
    label: EVERY_SESSION,
    detail: String(groups.all.length),
    disabled: groups.all.length ? undefined : "None now",
    onSelect: () => pick(groups.all),
  });
  out.push({ kind: "group", label: "Or Ctrl+click rows, Shift+click for a run" });
  return out;
}

/** The groups for these sessions, live: the server's one list for the
 * bands. */
export function useStateGroups(sessions: readonly Instance[]): StateGroups {
  const list = useOneList();
  return useMemo(() => {
    const bands = bandsBySession(list?.cards || []);
    return groupSessions(sessions, bands, !!list);
  }, [sessions, list]);
}

/** Select ▾: the button and its menu. */
export function SelectByState({ sessions }: { sessions: readonly Instance[] }) {
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const groups = useStateGroups(sessions);
  return (
    <>
      <Tooltip label="Select sessions by state">
        <button
          ref={btn}
          type="button"
          id="rail-select"
          className={btnClass("ghost", "sm") + " sb-head-btn sb-head-select"}
          aria-label="Select sessions by state"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          {/* Narrow: the icon alone (SelectionBar.css's container query). */}
          <Icon name="check" size={14} className="sb-head-select-icon" />
          <span className="sb-head-select-label">Select</span>
          <Icon name="chev-d" size={12} />
        </button>
      </Tooltip>
      {open && (
        <Menu
          label="Select sessions by state"
          anchor={{ ref: btn }}
          align="end"
          width={260}
          entries={selectEntries(groups, selectExactly)}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

/** "3 selected", or "None selected" while select mode waits for a click. */
export function selectedWords(n: number): string {
  return n ? n + " selected" : "None selected";
}

/** The head's own words and ✕ while select mode is on, and Esc: it answers
 * an open message line or question first (./SelectionBar), then clears. */
export function SelectionHead({ sessions }: { sessions: readonly Instance[] }) {
  const picked = useUi((s) => s.bulkSelected);
  const live = useMemo(() => new Set(sessions.filter((i) => !i.pending).map((i) => i.title)), [sessions]);
  let n = 0;
  for (const t of picked) if (live.has(t)) n += 1;
  // The last pick let go (a Ctrl+click, or an action that closed them all):
  // select mode ends with it, so a plain click focuses again.
  const was = useRef(n);
  useEffect(() => {
    if (was.current > 0 && n === 0 && useUi.getState().bulkMode) useUi.getState().setBulkMode(false);
    was.current = n;
  }, [n]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || isEditingTarget(e.target as Element)) return;
      if (useUi.getState().openDialog) return;
      e.preventDefault();
      if (useSelectionPanel.getState().panel) useSelectionPanel.getState().set(null);
      else useUi.getState().setBulkMode(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      <span className="sb-head-title sb-head-picked" aria-live="polite">
        {selectedWords(n)}
      </span>
      <span className="sb-head-acts">
        <SelectByState sessions={sessions} />
        <Tooltip label="Clear the selection" kbd="Esc">
          <button
            type="button"
            id="rail-select-clear"
            className={btnClass("ghost", "sm") + " sb-head-btn"}
            aria-label="Clear the selection"
            onClick={() => useUi.getState().setBulkMode(false)}
          >
            <Icon name="x" size={14} />
          </button>
        </Tooltip>
      </span>
    </>
  );
}
