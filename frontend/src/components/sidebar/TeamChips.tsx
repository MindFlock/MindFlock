/** A lead's team chips (SPEC §5.2.2, OD-91, T-180): on the lead's row, its
 * workers as small chips by state, worst first.
 *
 *   orchestrator  ⊘ 1  ✕ 1  ◔ 1  ◌ 1  ◷ 1  ✓ 2  ▾
 *
 * Every worker is in exactly ONE chip: its state is the table's (the same
 * `rowStatus` the worker's own row paints its icon from), so the counts
 * always add up to the workers and a chip can never disagree with the row it
 * opens. A chip's tooltip names its sessions; a click opens the first of
 * them, each chip its own button, never clipped (a chip does not shrink: the
 * name gives way first). Asleep and Moving share the Waits chip (they share
 * its icon); the rest of the table's states each have their own.
 *
 * The fold arrow after the chips is the row's own (SidebarRow's flock
 * button, lib/familyFold): a folded team still shows its chips, so a stopped
 * worker is never hidden. */

import type { MouseEvent } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { deriveSessionState } from "../../lib/sessionState";
import { STATES, stateWord, type StateId } from "../../words";
import { Chip } from "../ui/Chip";
import { rowStatus } from "./rowStatus";

/** Worst first (SPEC §5.2.2): stopped, failed, asks you, then to check,
 * paused, working, waits, idle, landed. */
export const CHIP_ORDER: readonly StateId[] = ["offline", "failed", "asks", "review", "paused", "working", "waiting", "idle", "landed"];

/** The chip a worker in `state` is counted in. Asleep and Moving wear the
 * Waits icon, so they are counted with it. */
export function chipStateOf(state: StateId): StateId {
  return state === "asleep" || state === "moving" ? "waiting" : state;
}

export interface TeamChip {
  state: StateId;
  /** The workers in it, in team order. */
  titles: string[];
}

/** A worker's state, the way its own row reads it. */
export function workerState(w: Instance): StateId {
  return rowStatus(w, deriveSessionState(w)).state;
}

/** The chips for these workers: one per state that has any, worst first.
 * Every worker is in exactly one chip, so the counts add up to
 * `workers.length`. Pure. */
export function teamChips<W extends { title: string }>(workers: readonly W[], stateOf: (w: W) => StateId): TeamChip[] {
  const by = new Map<StateId, string[]>();
  for (const w of workers) {
    const s = chipStateOf(stateOf(w));
    by.set(s, [...(by.get(s) || []), w.title]);
  }
  const known = CHIP_ORDER.filter((s) => by.has(s)).map((s) => ({ state: s, titles: by.get(s)! }));
  // A state the order does not name yet still counts: last, never dropped.
  const rest = [...by.keys()].filter((s) => !CHIP_ORDER.includes(s)).map((s) => ({ state: s, titles: by.get(s)! }));
  return [...known, ...rest];
}

/** A chip's tooltip: "Agent closed · worker-api, worker-ui" and what a click
 * does. */
export function chipTip(c: TeamChip, nameOf: (t: string) => string): string {
  return stateWord(c.state) + " · " + c.titles.map(nameOf).join(", ") + "\nClick to open " + nameOf(c.titles[0]);
}

/** A worker card's head names its lead: "in orchestrator's team". */
export function inTeamWords(leadName: string): string {
  return leadName ? "in " + leadName + "\u2019s team" : "";
}

export function TeamChips({
  workers,
  nameOf,
  onOpen,
  stateOf = workerState,
}: {
  workers: readonly Instance[];
  nameOf: (t: string) => string;
  /** A chip's click: open this worker (the row's selectSession). */
  onOpen: (title: string, e: MouseEvent) => void;
  stateOf?: (w: Instance) => StateId;
}) {
  const chips = teamChips(workers, stateOf);
  if (!chips.length) return null;
  return (
    <span
      className="team-chips"
      role="group"
      aria-label={"Its " + workers.length + (workers.length === 1 ? " worker" : " workers") + " by state"}
      // A press on a chip is the chip's: never the row's select, drag or
      // rename, and a double-click never opens the IDE.
      onMouseDown={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chips.map((c) => (
        <Chip
          key={c.state}
          className="team-chip"
          lead={<Icon name={STATES[c.state].icon} size={12} label={stateWord(c.state)} />}
          title={chipTip(c, nameOf)}
          onClick={(e) => onOpen(c.titles[0], e)}
        >
          {c.titles.length}
        </Chip>
      ))}
    </span>
  );
}
