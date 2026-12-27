/** Which bell rows need you — the one rule behind the bell's number.
 *
 * The bell (components/NotificationsBell) lists every row it makes; its
 * NUMBER counts only the unread rows that need the person: an agent asking
 * or stuck on a dialog, a Verify or a route waiting on you, something that
 * failed and wants a decision, a device or a person waiting for your answer.
 * Everything else — a session started, finished a turn, committed, pushed,
 * shipped a line, was closed, an update landed — is news: still a row,
 * drawn after the rows that need you and dimmed, never counted. With 20–40
 * sessions those fire constantly, and a number that counts them means
 * nothing.
 *
 * The key is the event's name (the row's kind). Every kind
 * `notifFromEvent` turns into a row is in `NOTIF_CLASS`, and
 * __tests__/notifClass.test.ts checks the two lists against each other, so
 * a new kind cannot reach the bell unclassified. A kind whose nature hangs
 * on a field (a check that passed or failed, a setup that held prompts or
 * not) is a function of the event, said in place.
 *
 * Kinds that never make a row today and so are not here: a usage limit
 * (`session.activity_changed` new="limit" — the chip and the usage meter say
 * it), memory and disk pressure (the memory gauge, Cleanup), a route halted
 * or waiting (To-do's Blocking group, which the bell's "N waiting on you"
 * line points at). If one of them gets a row, it goes in as "needs_you". */

export type NotifClass = "needs_you" | "info";

/** The part of an event envelope a rule reads. */
export interface NotifEnvelope {
  event: string;
  new?: unknown;
  data?: Record<string, unknown> | null;
}

type Rule = NotifClass | ((env: NotifEnvelope) => NotifClass);

const need = (yes: boolean): NotifClass => (yes ? "needs_you" : "info");

/** Every bell row kind → needs you or news. */
export const NOTIF_CLASS: Readonly<Record<string, Rule>> = {
  // Team runs: an escalation (a plan to approve, the one PR to open, a check
  // that failed on the merged branch, a line stuck) waits on you; a line
  // shipping is news; a finished group needs you only when lines failed.
  "run.needs_you": "needs_you",
  "run.task_shipped": "info",
  "run.finished": (e) => need((Number(e.data?.failed) || 0) > 0),
  // Sessions starting, ending and moving along.
  "session.created": "info",
  "session.create_failed": "needs_you",
  "session.deleted": "info",
  // Only two activities make a row: a question or dialog (clarify) and an
  // agent whose terminal died (offline, Restart). Both need you.
  "session.activity_changed": (e) => need(e.new === "clarify" || e.new === "offline"),
  "session.turn_ended": "info",
  // A background job past its expected time is a heads-up, not stuck yet.
  "session.job_past_expected": "info",
  // A command an agent started runs long and still burns CPU or disk: the
  // machine may be crawling because of it — Stop it / Leave it waits on you.
  "session.long_command": "needs_you",
  // committed / pushed / opened a PR / merged / running hooks are news; a
  // pre-commit hook that FAILED ("interrupt") stops the commit.
  "session.stage_changed": (e) => need(e.new === "interrupt"),
  "session.budget_exceeded": "needs_you",
  "session.prompt_sent": "info",
  // Setup that holds the prompts needs you; the automatic preparation
  // (hold: false) failing leaves the session working, so it is news.
  "session.setup_finished": (e) => need(e.new !== "ok" && e.data?.hold !== false),
  "session.check_finished": (e) => need(e.new !== "ok"),
  // A red zone that blocked an edit did its job; a breach or a tampered
  // guard wants a decision.
  "session.red_zone_blocked": "info",
  "session.red_zone_breached": "needs_you",
  "session.red_zone_tampered": "needs_you",
  // Verify: due, couldn't be written, or an agent's run found a failure. A
  // PERSON's own Fail is something they just did — news.
  "session.test_plan_due": "needs_you",
  "session.test_plan_failed": "needs_you",
  "session.test_plan_checked": (e) => need(e.new === "failed"),
  "session.test_plan_step_failed": "info",
  // A worker's report goes to the agent that asked for it; if that agent
  // needs you it asks, in its own row.
  "session.message": "info",
  // A route's Notify stop says something and carries on.
  "flight.notified": "info",
  // Schedule: a run that couldn't start needs you; a skipped one is news.
  "template.run_failed": "needs_you",
  // A run that started by itself didn't succeed (lib/unattended): you are
  // the one who can fix it.
  "run.unattended_failed": "needs_you",
  // A ship whose PR step failed after the push (the only autopilot change
  // that makes a row): its card waits on you with Try again.
  "session.autopilot_changed": "needs_you",
  "template.run_skipped": "info",
  // Your devices: a join to approve, a pairing that didn't finish, sync
  // paused until answered need you; a join or removal done is news.
  "device.join_requested": "needs_you",
  "device.joined": "info",
  "device.removed": "info",
  "device.pair_unfinished": "needs_you",
  "settings.sync_paused": "needs_you",
  // People: a person writing to you, proposing, or a safety number / relay
  // to redo needs you; links and answers that already happened are news.
  "peer.link_added": "info",
  "peer.link_removed": "info",
  "peer.state": "needs_you",
  "peer.message": "needs_you",
  "peer.relay_changed": "needs_you",
  "peer.joint_proposed": "needs_you",
  "peer.joint_state": "info",
  "peer.joint_contract": "needs_you",
  "peer.mirror_updated": "info",
  "peer.mirror_failed": "needs_you",
  "peer.session_shared": "info",
  "peer.session_unshared": "info",
  // Updates: a new release or a finished update is news; a failed one
  // needs you.
  "update.available": "info",
  "update.done": "info",
  "update.failed": "needs_you",
};

/** Does this bell row need the person, or is it news? A kind not in the
 * table is news: an unclassified row never inflates the number. */
export function notifClass(env: NotifEnvelope): NotifClass {
  const rule = NOTIF_CLASS[env.event];
  if (!rule) return "info";
  return typeof rule === "function" ? rule(env) : rule;
}

/** The bell's number: unread rows that need you (seen = the last time the
 * panel opened, on the rows' own server clock). */
export function bellCount(rows: ReadonlyArray<{ ts: number; need: boolean }>, seenTs: number): number {
  return rows.filter((n) => n.need && n.ts > seenTs).length;
}

/** The list's order: the rows that need you first, then the news — each
 * newest first. */
export function bellOrder<T extends { ts: number; need: boolean }>(rows: readonly T[]): { needs: T[]; news: T[] } {
  const newest = [...rows].sort((a, b) => b.ts - a.ts);
  return { needs: newest.filter((n) => n.need), news: newest.filter((n) => !n.need) };
}
