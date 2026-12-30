/** Options' other ways to keep the words, under + New's cards: Schedule it
 * instead…, Save this setup…, File it as a ticket…. What New's window did
 * from its first page, now from the cards: each card's project, agent,
 * computer and route are what is kept. Pure, so what is saved is pinned by
 * tests (homeKeep.test.ts); PlanKeep.tsx draws the panels. */

import { laneOfRoute } from "../../lib/autopilot";
import { templateFromForm } from "../dialogs/newSession";
import { scheduleBody, scheduleFromText, type ScheduleFields } from "../work/quickSchedule";
import { scheduleName } from "../work/WorkBox";
import type { PlanItem } from "./newPlan";

/** Which panel is open under the cards. */
export type PlanKeepKind = "schedule" | "setup" | "ticket";

/** The computer a card names, as the device api reaches it ("" = this one).
 * The plan's chip carries the link layer's key beside its name. */
export function keepDevice(item: Pick<PlanItem, "computer">): string {
  const c = item.computer as PlanItem["computer"] & { key?: string };
  return c.this_computer ? "" : String(c.key || c.name || "");
}

/** The fields templateFromForm reads, from one card. */
function formOf(item: PlanItem, name: string, prompt: string) {
  return {
    name,
    program: item.agent || "",
    repoPath: item.repo?.path || "",
    prompt,
    inPlace: false,
    provision: false,
    strategy: "worktree",
    initRepo: false,
    lane: laneOfRoute(item.route?.id) || "",
    askFirst: false,
  };
}

export interface KeepBody {
  /** Where it is saved ("" = this computer). */
  device: string;
  name: string;
  body: Record<string, unknown>;
}

/** Schedule it instead…: one timer a card, each under its own name (the
 * server keeps templates by name, so two the same would be one). The words
 * that said when ("tonight", "every Friday") set the schedule and go from
 * the task. */
export function scheduleBodies(items: readonly PlanItem[], sched: ScheduleFields, existing: Array<{ name: string; schedule?: unknown }>): KeepBody[] {
  const used = new Set<string>();
  return items.map((it) => {
    const task = scheduleFromText(it.line)?.prompt || it.line;
    let name = scheduleName(task);
    for (let k = 2; used.has(name.toLowerCase()); k++) name = scheduleName(task) + " " + k;
    used.add(name.toLowerCase());
    return { device: keepDevice(it), name, body: { ...templateFromForm(formOf(it, name, task), existing), schedule: scheduleBody(sched) } };
  });
}

/** Save this setup…: the first card's agent, project and route, with the
 * words as its task, under the name the person gave. */
export function setupBody(item: PlanItem, words: string, name: string, existing: Array<{ name: string; schedule?: unknown }>): KeepBody {
  return { device: keepDevice(item), name: name.trim(), body: templateFromForm(formOf(item, name, words.trim()), existing) };
}

/** The schedule a panel opens on: what the words said ("every Friday at 9"),
 * else `fallback` (New's default: the next round hour). */
export function scheduleFirst(words: string, fallback: ScheduleFields): ScheduleFields {
  return scheduleFromText(words)?.fields || fallback;
}

/** Options' three rows' words, the same as New's (one name per thing). */
export const KEEP_LABELS: Record<PlanKeepKind, string> = {
  schedule: "Schedule it instead…",
  setup: "Save this setup…",
  ticket: "File it as a ticket…",
};
