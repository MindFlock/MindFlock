/** Wake a sleeping agent: `POST /api/instances/{title}/wake` (backend
 * core/sleep.py) — the Sleeping chip's Wake action. It relaunches the agent,
 * resuming its conversation. Opening the session's terminal or sending it
 * anything wakes it too, so this is only the explicit button. */

import { instApi } from "../api/client";
import { ApiError } from "../api/client";
import { holdWake, patchInstance, queryClient, refreshInstances, releaseWake, wakeAnswered } from "../state/queries";
import type { Instance, SleepInfo } from "../api/types";
import { parkedTitles, peekTerm, releaseTerms } from "./terminals";
import { errMsg } from "./format";
import { toast } from "./toast";
import { displayName } from "../state/store";
import { forceActivity } from "./sessionState";
import { isMemoryCancel, sleptLine, withMemoryConfirm } from "./memoryConfirm";

export async function wakeSession(title: string): Promise<boolean> {
  const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
  const row = rows.find((r) => r.title === title);
  const before = row?.sleeping ?? null;
  try {
    await withMemoryConfirm(
      displayName(title),
      (anyway) => {
        // At the click (and again once a memory warning was answered "start
        // anyway"): the row says Starting, and keeps saying it over every
        // read until the agent is up. A wake that fails puts it back.
        if (before) holdWake(title, Number(before.since) || 0);
        return instApi<{ title: string; woke: boolean }>(title, "/wake", anyway ? { json: { start_anyway: true } } : { method: "POST" });
      },
      (a) => toast(sleptLine(a))
    );
  } catch (e) {
    releaseWake(title);
    if (before) patchInstance(title, { sleeping: before, status: row?.status || "running", waking: false });
    if (isMemoryCancel(e)) return false;
    toast("Couldn't wake " + displayName(title) + " — " + errMsg(e));
    return false;
  }
  wakeAnswered(title);
  // Back at its prompt until the next poll says otherwise.
  forceActivity(title, "idle");
  toast("Waking " + displayName(title) + "…");
  void refreshInstances();
  return true;
}

/** Why `title` can't be put to sleep from here, "" when it can. A session
 * whose terminal is on screen in this window is being looked at: the server
 * refuses to sleep it ("open in a terminal"), and showing it wakes it. One
 * that was only switched away from (parked, lib/terminals) is let go first. */
export function sleepWhy(title: string): string {
  if (peekTerm(title, "agent") && !parkedTitles().includes(title)) return SLEEP_ON_SCREEN;
  return "";
}
export const SLEEP_ON_SCREEN = "Not while it is on screen. Sleep is for a session you are not looking at";

/** The server's reason for refusing a sleep (its `veto`), in plain words. */
export function sleepRefusedText(name: string, veto: string): string {
  const said: Record<string, string> = {
    "open in a terminal": "it is open in a terminal",
    "not idle": "it is still working",
    "turn not ended": "it is still working",
    "dialog on screen": "it is asking something",
    "prompts queued": "prompts are queued for it",
    "agent not running": "its agent is not running",
  };
  return "Couldn't put " + name + " to sleep: " + (said[veto] || veto || "the server refused");
}

/** Put a session's agent to sleep: `POST /api/instances/{title}/sleep`. The
 * row says Sleeping at the click; a sleep the server refuses takes that back
 * and says why. Its memory comes back; your next message wakes it
 * (opening it to read does not). → whether it sleeps. */
export async function sleepSession(title: string): Promise<boolean> {
  if (!title) return false;
  const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
  const before = rows.find((r) => r.title === title)?.sleeping ?? null;
  // A terminal kept attached off screen would have the server refuse.
  const hadTerm = !!peekTerm(title, "agent");
  if (hadTerm && parkedTitles().includes(title)) releaseTerms(title, true);
  patchInstance(title, { sleeping: { since: Math.floor(Date.now() / 1000), reason: "manual", freed_mb: 0 } as SleepInfo });
  const post = () => instApi<{ title: string; sleeping: SleepInfo | null }>(title, "/sleep", { method: "POST" });
  try {
    let r: { sleeping: SleepInfo | null };
    try {
      r = await post();
    } catch (e) {
      // The terminal let go above may not have gone at the server yet.
      if (!(hadTerm && vetoOf(e) === "open in a terminal")) throw e;
      await new Promise((res) => setTimeout(res, SLEEP_RETRY_MS));
      r = await post();
    }
    if (r?.sleeping) patchInstance(title, { sleeping: r.sleeping });
    void refreshInstances();
    return true;
  } catch (e) {
    patchInstance(title, { sleeping: before });
    toast(sleepRefusedText(displayName(title), vetoOf(e) || errMsg(e)), { duration: 5000 });
    void refreshInstances();
    return false;
  }
}

/** How long a sleep waits before its one retry (see sleepSession). */
export const SLEEP_RETRY_MS = 300;

function vetoOf(e: unknown): string {
  const body = e instanceof ApiError ? (e.body as { veto?: unknown } | null) : null;
  return body && typeof body.veto === "string" ? body.veto : "";
}
