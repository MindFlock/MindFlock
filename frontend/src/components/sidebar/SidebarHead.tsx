/** The sidebar's head (SPEC §5.2): "Sessions 13" · sort · filter, and the
 * finder's magnifier while Customize → Find a session is on ("/" opens it
 * either way); Select ▾ picks sessions by state (./SelectByState, T-174).
 * While select mode is on the row reads "3 selected · Select ▾ · ✕"
 * instead: the same row, so nothing under it moves.
 *
 * The filter narrows the list by state, agent, computer and route; each
 * dimension with nothing ticked lets every session through. It is kept for
 * the visit, not across reloads: the list always starts whole. */

import { useRef, useState } from "react";
import { create } from "zustand";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { agentName } from "../../lib/agentNames";
import { deriveSessionState } from "../../lib/sessionState";
import { btnClass } from "../ui/Button";
import { Menu, type MenuEntry } from "../ui/Menu";
import { Tooltip } from "../ui/Tooltip";
import { RailFindButton, RailSortToggle } from "./RailFind";
import { useUi } from "../../state/store";
import { rowStatus } from "./rowStatus";
import { SelectByState, SelectionHead } from "./SelectByState";

export type FilterState = "needs" | "failing" | "working" | "resting";
export type RailFilterDim = "state" | "agent" | "computer" | "route";

export interface RailFilter {
  state: readonly FilterState[];
  agent: readonly string[];
  /** "" is this computer. */
  computer: readonly string[];
  route: readonly ("on" | "off")[];
}

export const NO_FILTER: RailFilter = { state: [], agent: [], computer: [], route: [] };

export const FILTER_STATE_WORDS: Readonly<Record<FilterState, string>> = {
  needs: "Waiting on you",
  failing: "Stopped or failing",
  working: "Working",
  resting: "Idle, waiting or finished",
};

/** Which of the filter's states a session is in (from its status icon). */
export function filterStateOf(inst: Instance): FilterState {
  const s = rowStatus(inst, deriveSessionState(inst));
  if (s.icon === "st-failed" || s.icon === "st-offline") return "failing";
  if (s.needsYou) return "needs";
  if (s.icon === "st-working") return "working";
  return "resting";
}

const agentOf = (inst: Pick<Instance, "provider" | "program">) => String(inst.provider || inst.program || "");
const onRoute = (inst: Pick<Instance, "flight">) => !!(inst.flight && inst.flight.id);

/** Whether a session passes the filter. */
export function railFilterPass(inst: Instance, f: RailFilter): boolean {
  if (f.state.length && !f.state.includes(filterStateOf(inst))) return false;
  if (f.agent.length && !f.agent.includes(agentOf(inst))) return false;
  if (f.computer.length && !f.computer.includes(String(inst.device || ""))) return false;
  if (f.route.length && !f.route.includes(onRoute(inst) ? "on" : "off")) return false;
  return true;
}

export function filterActive(f: RailFilter): boolean {
  return !!(f.state.length || f.agent.length || f.computer.length || f.route.length);
}

/** Ticks one choice of one dimension on or off. */
export function toggleFilter(f: RailFilter, dim: RailFilterDim, value: string): RailFilter {
  const cur = f[dim] as readonly string[];
  const next = cur.includes(value) ? cur.filter((v) => v !== value) : [...cur, value];
  return { ...f, [dim]: next } as RailFilter;
}

export const useRailFilter = create<{ filter: RailFilter; set(f: RailFilter): void }>((set) => ({
  filter: NO_FILTER,
  set: (filter) => set({ filter }),
}));

/** The filter's menu: one group per dimension, a check per choice. */
export function filterEntries(f: RailFilter, sessions: readonly Instance[], onPick: (dim: RailFilterDim, value: string) => void, onClear: () => void): MenuEntry[] {
  const agents = [...new Set(sessions.map(agentOf).filter(Boolean))].sort();
  const computers = [...new Set(sessions.map((i) => String(i.device || "")))].sort((a, b) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b)));
  const item = (dim: RailFilterDim, value: string, label: string): MenuEntry => ({
    id: dim + ":" + value,
    label,
    checked: (f[dim] as readonly string[]).includes(value),
    keepOpen: true,
    onSelect: () => onPick(dim, value),
  });
  const out: MenuEntry[] = [{ kind: "group", label: "State" }];
  for (const k of Object.keys(FILTER_STATE_WORDS) as FilterState[]) out.push(item("state", k, FILTER_STATE_WORDS[k]));
  if (agents.length > 1) {
    out.push({ kind: "group", label: "Agent" });
    for (const a of agents) out.push(item("agent", a, agentName(a)));
  }
  if (computers.length > 1) {
    out.push({ kind: "group", label: "Computer" });
    for (const c of computers) out.push(item("computer", c, c || "This computer"));
  }
  out.push({ kind: "group", label: "Route" });
  out.push(item("route", "on", "On a route"));
  out.push(item("route", "off", "Not on a route"));
  if (filterActive(f)) {
    out.push({ kind: "group" });
    out.push({ id: "clear", label: "Show every session", onSelect: onClear });
  }
  return out;
}

/** "Sessions 13", or "Sessions 4 of 13" while the filter hides some. */
export function headCount(shown: number, total: number): string {
  return shown === total ? String(total) : shown + " of " + total;
}

export function SidebarHead({ sessions, shown }: { sessions: readonly Instance[]; shown: number }) {
  const filter = useRailFilter((s) => s.filter);
  const setFilter = useRailFilter((s) => s.set);
  const [open, setOpen] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const on = filterActive(filter);
  const showFind = useUi((s) => s.showFilter);
  const picking = useUi((s) => s.bulkMode);
  if (picking)
    return (
      <div id="sidebar-head" className="sb-head is-picking">
        <SelectionHead sessions={sessions} />
      </div>
    );
  return (
    <div id="sidebar-head" className="sb-head">
      <span className="sb-head-title">
        Sessions <span className="sb-head-count">{headCount(shown, sessions.length)}</span>
      </span>
      <span className="sb-head-acts">
        {showFind && <RailFindButton className={btnClass("ghost", "sm") + " sb-head-btn"} />}
        <SelectByState sessions={sessions} />
        <RailSortToggle />
        <Tooltip label={on ? "Filter: some sessions are hidden" : "Filter by state, agent, computer or route"}>
          <button
            ref={btn}
            type="button"
            id="rail-filter"
            className={btnClass("ghost", "sm") + " sb-head-btn" + (on ? " on" : "")}
            aria-label="Filter the sessions"
            aria-pressed={on}
            aria-haspopup="menu"
            aria-expanded={open}
            onClick={() => setOpen((o) => !o)}
          >
            <Icon name="filter" size={14} />
          </button>
        </Tooltip>
      </span>
      {open && (
        <Menu
          label="Filter the sessions"
          anchor={{ ref: btn }}
          align="end"
          entries={filterEntries(
            filter,
            sessions,
            (dim, value) => setFilter(toggleFilter(useRailFilter.getState().filter, dim, value)),
            () => setFilter(NO_FILTER),
          )}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  );
}
