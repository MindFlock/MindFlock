/** Select ▾ in the sidebar head, and the head while something is selected
 * (SPEC §5.2.1, OD-86).
 *
 *   Select ▾   Clean up
 *              All finished              3
 *              All merged                2
 *              All crashed or offline    1
 *              Idle for more than a day  4
 *              Every session            12
 *              ─────────  By state
 *              All that need you        10
 *              All sleeping              0   (greyed)
 *              All working               4
 *              All idle or waiting their turn   2
 *              ─────────  By project
 *              acme-api                  7
 *              ─────────
 *              Or Ctrl/⌘+click rows, Shift+click for a run
 *
 * The useful sets for a clean-up come first. The six state groups
 * (finished, crashed or offline, and the four under By state) split the
 * sessions with nothing left over and nothing counted twice; merged and
 * idle-for-a-day cut across them. "All that need you" says THE count (the
 * server's one list, lib/oneList: the number the Needs you tab, Home, the
 * corner card and the phone say) and selects every session with a card on
 * that list, whatever its group; a card with no session behind it (Home's
 * own question, "Can mac-mini take sessions…") is counted, not selected.
 * A pick selects exactly that set (what was selected before is let go); the
 * selection bar (./SelectionBar) then acts on it.
 *
 * While select mode is on, the head IS the selection bar: "4 selected ▾ ·
 * Close · Delete… · ⋯ · ✕" instead of "Sessions 12 · sort · filter", the
 * same row at the same height, so nothing under it moves. "4 selected ▾"
 * opens this menu. Esc (or the ✕) clears the selection; Delete (Backspace
 * on a Mac) with the keyboard in the rail asks the one Delete question. */

import { useEffect, useMemo, useRef, useState } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { isEditingTarget } from "../../lib/keymap";
import { BAND_ORDER, useOneCount, useOneList, type Band } from "../../lib/oneList";
import { deriveSessionState } from "../../lib/sessionState";
import { useUi } from "../../state/store";
import type { StateId } from "../../words";
import { btnClass } from "../ui/Button";
import { Menu, type MenuEntry } from "../ui/Menu";
import { Tooltip } from "../ui/Tooltip";
import { rowStatus } from "./rowStatus";
import { RailSelectionBar, useSelectionPanel } from "./SelectionBar";

export type StateGroupId = "waiting" | "stopped" | "finished" | "sleeping" | "working" | "idle";

/** The groups in the menu's order, with their words. */
export const STATE_GROUPS: ReadonlyArray<{ id: StateGroupId; label: string }> = [
  { id: "waiting", label: "All that need you" },
  { id: "stopped", label: "All crashed or offline" },
  { id: "finished", label: "All finished" },
  { id: "sleeping", label: "All sleeping" },
  { id: "working", label: "All working" },
  { id: "idle", label: "All idle or waiting their turn" },
];

/** The clean-up sets first, then the rest by state. */
const CLEANUP_FIRST: readonly StateGroupId[] = ["finished", "stopped"];
const BY_STATE: readonly StateGroupId[] = ["waiting", "sleeping", "working", "idle"];

/** A day, in seconds (Instance.since is epoch seconds). */
const DAY_S = 24 * 3600;

export const EVERY_SESSION = "Every session";

/** The group of one session: from its status icon's state (the row's own,
 * ./rowStatus) and the band of its most pressing card on the server's one
 * list. With the list loaded, "waiting" is exactly its Waiting on you group;
 * without it (an older server) the row's own asks / paused say it. Every
 * session lands in exactly one group. Pure.
 *
 * "Finished" is only work that is finished: landed, merged, or said done
 * by the person (`done`). Work that waits for a check — uncommitted,
 * unmerged — is not, so the clean-up pick never takes it for a bulk close
 * (day-two audit, j); its agent stopped, so it is with the idle ones. */
export function stateGroupOf(state: StateId, band: Band | null, haveList: boolean, done = false): StateGroupId {
  if (band === "blocked") return "waiting";
  if (!haveList && (state === "asks" || state === "paused")) return "waiting";
  if (band === "trouble" || state === "failed" || state === "offline") return "stopped";
  // Its icon says asleep: it is with the sleeping ones, even with work to
  // check (Sleep and Wake are what a pick of this group is for).
  if (state === "asleep") return "sleeping";
  if (state === "landed" || (done && state !== "working")) return "finished";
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

export type StateGroups = Record<StateGroupId, string[]> & {
  all: string[];
  /** Every session with a card on the server's one list (any group): what
   * "All that need you" selects. Without the list: the waiting ones. */
  need?: string[];
  /** Its pull request merged, or landed. */
  merged: string[];
  /** Not working nor asking, and in that state for more than a day. */
  stale: string[];
  /** By project (the repo's name), A to Z. */
  projects: Array<{ name: string; titles: string[] }>;
};

/** The sessions of every group, in the order given. A row still being
 * made is in none (nothing can act on it yet). Pure but for the state
 * reader, which a test may hand in. */
export function groupSessions(
  sessions: readonly Instance[],
  bands: ReadonlyMap<string, Band>,
  haveList: boolean,
  stateOf: (inst: Instance) => StateId = (inst) => rowStatus(inst, deriveSessionState(inst)).state,
  now: number = Date.now(),
): StateGroups {
  const out: StateGroups = { waiting: [], stopped: [], finished: [], sleeping: [], working: [], idle: [], all: [], need: [], merged: [], stale: [], projects: [] };
  const byRepo = new Map<string, string[]>();
  const nowS = now / 1000;
  for (const inst of sessions) {
    if (inst.pending) continue;
    out.all.push(inst.title);
    const st = stateOf(inst);
    const done = !!inst.pr_merged || inst.work?.stage === "done";
    const g = stateGroupOf(st, bands.get(inst.title) ?? null, haveList, done);
    out[g].push(inst.title);
    if (g === "waiting" || (haveList && bands.has(inst.title))) out.need!.push(inst.title);
    if (inst.pr_merged || st === "landed") out.merged.push(inst.title);
    const since = Number(inst.since || 0);
    if (g !== "working" && g !== "waiting" && since > 0 && nowS - since > DAY_S) out.stale.push(inst.title);
    const repo = repoOf(inst);
    if (repo) byRepo.set(repo, [...(byRepo.get(repo) || []), inst.title]);
  }
  if (byRepo.size > 1)
    out.projects = [...byRepo.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([name, titles]) => ({ name, titles }));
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

/** A session's project: its repo's folder name. */
function repoOf(inst: Instance): string {
  const r = String((inst as { repo?: string | null }).repo || "").replace(/[\\/]+$/, "");
  return r ? r.split(/[\\/]/).pop() || "" : "";
}

/** The menu's rows: the clean-up sets first. `need`: THE count (lib/oneList
 * `useOneCount`), said on "All that need you"; without it, how many it
 * selects. Pure. */
export function selectEntries(groups: StateGroups, pick: (titles: string[]) => void, need?: number | null): MenuEntry[] {
  const item = (id: string, label: string, titles: string[], n: number = titles.length): MenuEntry => ({
    id: "select." + id,
    label,
    detail: String(n),
    disabled: titles.length ? undefined : n ? "No session among them" : "None now",
    onSelect: () => pick(titles),
  });
  const label = (id: StateGroupId) => STATE_GROUPS.find((g) => g.id === id)!.label;
  const out: MenuEntry[] = [{ kind: "group", label: "Clean up" }];
  for (const id of CLEANUP_FIRST.slice(0, 1)) out.push(item(id, label(id), groups[id]));
  out.push(item("merged", "All merged", groups.merged));
  for (const id of CLEANUP_FIRST.slice(1)) out.push(item(id, label(id), groups[id]));
  out.push(item("stale", "Idle for more than a day", groups.stale));
  out.push(item("all", EVERY_SESSION, groups.all));
  out.push({ kind: "group", label: "By state" });
  for (const id of BY_STATE) {
    if (id === "waiting") {
      const titles = groups.need || groups.waiting;
      out.push(item(id, label(id), titles, typeof need === "number" ? need : titles.length));
    } else out.push(item(id, label(id), groups[id]));
  }
  if (groups.projects.length) {
    out.push({ kind: "group", label: "By project" });
    for (const p of groups.projects) out.push(item("project:" + p.name, p.name, p.titles));
  }
  out.push({ kind: "group", label: "Or Ctrl/⌘+click rows, Shift+click for a run" });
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
  const need = useOneCount()?.count ?? null;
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
          entries={selectEntries(groups, selectExactly, need)}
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

/** The head while select mode is on: the selection bar. "4 selected ▾"
 * (Select ▾), Close · Delete… · ⋯ (./SelectionBar RailSelectionBar) and ✕.
 * Esc answers an open message line or question first, then clears. */
export function SelectionHead({ sessions }: { sessions: readonly Instance[] }) {
  const picked = useUi((s) => s.bulkSelected);
  const live = useMemo(() => new Set(sessions.filter((i) => !i.pending).map((i) => i.title)), [sessions]);
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const groups = useStateGroups(sessions);
  const need = useOneCount()?.count ?? null;
  let n = 0;
  for (const t of picked) if (live.has(t)) n += 1;
  // The last pick let go (a box unticked, or an action that closed them
  // all): select mode ends with it, so a plain click focuses again.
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
      <Tooltip label="Select more: finished, merged, crashed, idle for a day, a project">
        <button
          ref={btn}
          type="button"
          id="rail-select"
          className={btnClass("ghost", "sm") + " sb-head-btn sb-head-picked"}
          aria-label={selectedWords(n) + ". Select sessions by state"}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-live="polite"
          onClick={() => setOpen((o) => !o)}
        >
          <span className="sb-head-picked-n">{n}</span>
          <span className="sb-head-picked-word">{n ? " selected" : " none"}</span>
          <Icon name="chev-d" size={12} />
        </button>
      </Tooltip>
      {open && (
        <Menu
          label="Select sessions by state"
          anchor={{ ref: btn }}
          align="start"
          width={260}
          entries={selectEntries(groups, selectExactly, need)}
          onClose={() => setOpen(false)}
        />
      )}
      <span className="sb-head-acts mf-railsel" role="toolbar" aria-label={"Act on the " + selectedWords(n)}>
        <RailSelectionBar />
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
