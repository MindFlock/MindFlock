/** "Put idle agents to sleep", pressed: one press for the memory notice and
 * the sidebar's Sleep idle sessions, so the two put the same agents to sleep
 * by the same rule (the server's `sleep_now`, backend core/sleep.offer). */

import { markSlept, queryClient, refreshInstances } from "../../state/queries";
import { memoryConfirmDeps, sleptLine, type SleepIdleAnswer } from "../../lib/memoryConfirm";
import { toast } from "../../lib/toast";
import { releaseTerms } from "../../lib/terminals";
import { SLEEP_RETRY_MS } from "../../lib/wake";
import { displayName } from "../../state/store";

/** The press: let go of the terminals this window keeps off screen on the
 * agents it is about to put to sleep (`release`; the server keeps an agent
 * with a terminal on it awake), then ask the server to put the idle ones to
 * sleep. A terminal just let go may not have gone at the server yet: then
 * once more, a moment later. Exported for tests. */
export async function pressSleep(
  release: readonly string[],
  deps: { let: (t: string) => void; wait: (ms: number) => Promise<void>; sleepIdle: () => Promise<SleepIdleAnswer> } = {
    let: (t) => releaseTerms(t, true),
    wait: (ms) => new Promise((res) => setTimeout(res, ms)),
    sleepIdle: () => memoryConfirmDeps.sleepIdle(),
  }
): Promise<SleepIdleAnswer> {
  for (const t of release) deps.let(t);
  if (release.length) await deps.wait(SLEEP_RETRY_MS);
  const a = await deps.sleepIdle();
  const late = release.filter((t) => !a.slept.includes(t) && (a.stays || {})[t] === "open in a terminal");
  if (!late.length) return a;
  await deps.wait(SLEEP_RETRY_MS);
  const b = await deps.sleepIdle();
  return { slept: [...a.slept, ...b.slept], freed_mb: (a.freed_mb || 0) + (b.freed_mb || 0), stays: b.stays };
}

/** Press, say what it did (a toast: "Put 2 idle agents to sleep." or, with
 * the failed mark, "Couldn't put an agent to sleep: …"), then read the
 * memory and the sessions again. */
export function pressSleepAndSay(release: readonly string[]): Promise<void> {
  return pressSleep(release)
    .then((a) => {
      // The sidebar says Sleeping at once, not a poll later (judge 6 daily 11).
      markSlept(a.slept);
      toast(sleptLine(a, displayName));
    })
    .catch((err) => void toast("Couldn't put them to sleep: " + (err as Error).message, { error: true }))
    .finally(() => {
      void queryClient.invalidateQueries({ queryKey: ["system-memory"] });
      void refreshInstances();
    });
}
