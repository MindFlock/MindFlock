/** The live inputs of ./memoryActs: the sessions here (idle and awake ones
 * can sleep; one on this computer, not pinned and awake can move) and the
 * first of your computers with room. */

import { useEffect, useMemo } from "react";
import { applyRefusals, heldRefusals, useRefusals } from "../../lib/moveRefusals";
import { useInstances, useMemory } from "../../state/queries";
import { parkedTitles } from "../../lib/terminals";
import { isRemote } from "../../lib/playbooks";
import { memoryReading } from "../../lib/sessionMemory";
import { sleepableHere } from "../sidebar/DeviceGroups";
import { cachedComputers, computerMark, isPinned, moveTargets, useMoveData } from "../devices/MoveToMenu";
import { nothingToSleepWhy, pressTitles, roomyComputer, type ActSession, type RoomyComputer } from "./memoryActs";
import { pressSleepAndSay } from "./sleepPress";
import { sleepSession } from "../../lib/wake";
import type { Instance } from "../../api/types";
import { displayName } from "../../state/store";

export function useActSessions(): ActSession[] {
  const insts = useInstances().data;
  // The server's own answer while memory is short (core/sleep.offer): a row
  // offers Sleep only where it would work (one on screen stays awake).
  const now = useMemory().data?.sleep_now;
  return useMemo(() => {
    const rows = insts || [];
    const sleepable = new Set(now ? pressTitles(now, parkedTitles()).titles : sleepableHere(rows));
    return rows.map((i) => ({
      title: i.title,
      sleepable: sleepable.has(i.title),
      movable: !isRemote(i) && !isPinned(i) && !i.sleeping,
      mb: memoryReading(i.memory)?.mb || 0,
    }));
  }, [insts, now]);
}

/** The first of your computers that can take a session now (`on`: read the
 * computers while the view is open). */
export function useRoomyComputer(on: boolean): RoomyComputer | null {
  useMoveData(on);
  // A computer that refused or failed a move is left out until it changes
  // (lib/moveRefusals, judge 5 daily 3): the next one with room is offered.
  const by = useRefusals((s) => s.by);
  const held = on ? heldRefusals(by, computerMark) : null;
  const changes = held?.changes.length ? held.changes : null;
  useEffect(() => {
    if (changes) applyRefusals(changes);
  }, [changes]);
  if (!on || !held) return null;
  return roomyComputer(moveTargets({ computers: cachedComputers() }), held.keys);
}

/** The sidebar's Sleep idle sessions (this computer's ⋯): who a press puts
 * to sleep — the server's answer (`sleep_now`, asked for at every level), so
 * the count is the press's own, else (an older server) the idle, awake
 * sessions here — the press itself (the memory notice's), and why none can
 * sleep when an idle one stays awake ("flaky-ci is on screen"). */
export function useSleepMenu(rows: Instance[]): { titles: string[]; press: () => void; why: string } {
  const now = useMemory().data?.sleep_now;
  return useMemo(() => {
    if (!now) {
      const titles = sleepableHere(rows);
      return { titles, press: () => titles.forEach((t) => void sleepSession(t)), why: "" };
    }
    const parked = parkedTitles();
    const { titles, release } = pressTitles(now, parked);
    return { titles, press: () => void pressSleepAndSay(release), why: nothingToSleepWhy(now, parked, displayName) };
  }, [rows, now]);
}
