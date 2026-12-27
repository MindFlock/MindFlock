/** The live inputs of ./memoryActs: the sessions here (idle and awake ones
 * can sleep; one on this computer, not pinned and awake can move) and the
 * first of your computers with room. */

import { useMemo } from "react";
import { useInstances, useMemory } from "../../state/queries";
import { parkedTitles } from "../../lib/terminals";
import { isRemote } from "../../lib/playbooks";
import { memoryReading } from "../../lib/sessionMemory";
import { sleepableHere } from "../sidebar/DeviceGroups";
import { cachedComputers, isPinned, moveTargets, useMoveData } from "../devices/MoveToMenu";
import { pressTitles, roomyComputer, type ActSession, type RoomyComputer } from "./memoryActs";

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
  if (!on) return null;
  return roomyComputer(moveTargets({ computers: cachedComputers() }));
}
