/** Notification center bell (port of section 7): a FEED of what happened
 * while you were away (docs/vision/todo.md: "the bell = what happened").
 *
 * What waits on you is To-do's (components/todo/TodoDialog): the bell used
 * to carry a "Needs you" section, and those rows — an agent asking, an
 * approval, a route waiting for you or halted, a plan waiting for Go — are
 * To-do's "Blocking an agent" group now. The bell keeps one line pointing
 * there, "N need you → To-do" (N = lib/needsYou's count, the number every
 * surface shows), while that group isn't empty. Its badge is NOT a need-you
 * count: it counts the unread ALERTS (lib/notifClass: an agent asking, a
 * Verify due, something failed, a device or a person waiting on your
 * answer), and says so — "3 new alerts"; the rest — started, finished,
 * committed, pushed, closed — is news: listed after them, dimmed, never
 * counted. The desktop-notification
 * switch lives in Settings → Notifications (the ⚙ here goes there).
 *
 * Other surfaces open it with a DOM event, `mf-open-bell`. With a
 * detail.title naming a row that blocks an agent (a session's title, a row
 * key, "run:<id>") — the rail's "— open the bell" lines, run toasts — To-do
 * opens on that row instead. A waiting row that navigates closes it with
 * `mf-close-bell`. A group's history row shows the group where it lives
 * (lib/showGroup.ts): its header on the rail, else — a split or one-for-all
 * group has none — its lead's Team run tab. */

import { UNATTENDED_RULE, unattendedNote, type UnattendedItem } from "../lib/unattended";
import { useEffect, useMemo, useRef, useState } from "react";
import { queryClient, useInstances, type EventEnvelope } from "../state/queries";
import type { Instance } from "../api/types";
import { displayName, useUi } from "../state/store";
import { relTime } from "../lib/format";
import { selectSession } from "../lib/sessionActions";
import { nameWithComputer } from "../lib/windowName";
import { messageNotif, type MessageEventData } from "../lib/agentMessages";
import { openTeamRun } from "../lib/flockActions";
// Where the AnswerStrip / VerifyConfirm / WaitingRow imports stood when the
// Needs-you rows were the bell's: the bundle's CSS order follows the import
// graph, so they are reached here first still.
import { VERIFY_NEEDS_YOU, blockingName } from "./todo/BlockingRow";
import { runNote } from "../lib/runs";
import { runLookups, useNotifyConfig, useRuns } from "../state/runs";
import { REASON_LABEL, STATE_LABEL } from "../lib/sessionState";
import { useNeedsYou, type NeedsYouRow } from "../lib/needsYou";
import { useOneCount } from "../lib/oneList";
import { STATE_WORDS, askWordKey } from "../lib/stateWords";
import { blockingRows, needYouWords, openWaiting, waitingLine } from "../lib/todoHub";
import { showGroup } from "../lib/showGroup";
import { MovedHint } from "./tips/MovedHint";
import { approvableRequest, deviceEventNote, updateNote } from "../lib/fleet";
import { canOfferUpdate, updateEventNote, whatsNewCovers } from "../lib/updates";
import { startUpdateHere } from "../lib/updateRestart";
import { openWhatsNew } from "./whatsNew/open";
import { RELEASES } from "../whatsNew/releases";
import type { Config } from "../api/types";
import { approveJoinRequest } from "../lib/deviceActions";
import { PEER_SCREEN, peerEventNote } from "../lib/peer";
import { peerRowKey, peerSessionName, peerSessionNote, type PeerSessionEventData } from "../lib/peerSessions";
import { openSettings, type SettingsScreen } from "../lib/openSettings";
import { jobPastExpectedRow } from "../lib/jobExpectation";
import { longSpan, longUse } from "../lib/longCommandWords";
import { leaveLongCommand, stopLongCommand } from "../lib/longCommands";
import { fairShareOf, giveFullSpeed } from "../lib/fairShare";
import { openBehaviors } from "../lib/behaviorsFocus";
import { bellCount, bellOrder, notifClass } from "../lib/notifClass";
import { Icon } from "../icons";
import { quietBellRow, type QuietRow } from "../lib/quietNews";
import { btnClass } from "./ui/Button";
import { MenuRowContent, menuRowClass, type MenuItem } from "./ui/Menu";
import { Popover } from "./ui/Popover";
import { toastStore, type ToastItem } from "./ui/Toast";
import { prFailedLine } from "../lib/decisions";

const NOTIF_CAP = 100;
const NOTIF_SEEN_KEY = "mf_notif_seen_ts";
export const NOTIF_CLEARED_KEY = "mf_notif_cleared_ts";

export interface Notif {
  seq: number;
  ts: number;
  session: string;
  text: string;
  cls: string;
  /** A run event's group: the row reveals its header on the rail. */
  run?: string;
  /** A group's lead whose Thread holds the click (a plan, the one PR). */
  lead?: string;
  /** Same fact, same key — a replay under a new seq adds no second row. */
  dedupe?: string;
  /** The notify rule that gated it ("run_needs_you" rows point at a needs row). */
  rule?: string;
  /** A device.* row ("Your devices"): named "Devices", opens Settings → Your devices. */
  device?: boolean;
  /** A peer.* row (another person): named "People", opens People. */
  peer?: boolean;
  /** A run.unattended_failed row: opens Decisions (on its session). */
  decisions?: boolean;
  /** A join request: the row's own Approve button answers it from here. */
  approve?: { id: string; via: string; code: string; host: string } | null;
  /** An update.* row: named "Updates", opens this Settings screen. */
  settings?: SettingsScreen;
  /** An update.available row the owner can act on: its Update button
   * installs this version here (null once pressed). */
  update?: string | null;
  /** An update.done row What's new has entries for: its button opens it. */
  whatsNew?: boolean;
  /** A Verify row: the plan id whose steps a click opens in the Sky. */
  verify?: string;
  /** A Verify row's title words ("Verify failed", "Verify needs you", …). */
  verifyTitle?: string;
  /** The row's name when it isn't a session's (a plan's title). */
  name?: string;
  /** A template.* row with no session: named "Schedule", opens Schedule. */
  template?: boolean;
  /** The row's one button (lib/quietNews); null once pressed. */
  action?: QuietRow["action"] | null;
  /** Several buttons (a long command: Stop it · Let it run · Full
   * speed when slowed, SPEC §12.2 S39); null once one is pressed. */
  actions?: NotifAction[] | null;
  /** It needs you (lib/notifClass): counted on the badge, listed first.
   * Otherwise news: listed after, dimmed, never counted. */
  need: boolean;
}

/** How long a join request's Approve stays on its bell row (the server's
 * request TTL: after that it has expired anyway). */
const APPROVE_SHOWN_S = 600;

/** A stage change, said as what happened. */
const STAGE_WORDS: Record<string, string> = {
  committed: "committed",
  pushed: "pushed",
  pr: "opened a PR",
  merged: "merged",
  interrupt: REASON_LABEL.precommit_failed,
  precommit: "running pre-commit hooks",
};

/** A notify stop's link, when it is one the bell may open: an app path
 * ("/api/…") or an http(s) URL; anything else (javascript:, data:) is dropped. */
export function notifiedLink(raw: unknown): string {
  const link = String(raw || "").trim();
  if (link.startsWith("/") && !link.startsWith("//")) return link;
  return /^https?:\/\//i.test(link) ? link : "";
}

/** A bell row as notifFromEvent produces it. `rule` names the notify rule that
 * gates it (the bell is the third, otherwise ungated channel). */
export interface NotifRow {
  text: string;
  cls: string;
  /** The session the row is about, when the event names none (a peer's
   * shared row, "<peer>::<title>"): its name and its click. */
  session?: string;
  run?: string;
  lead?: string;
  dedupe?: string;
  rule?: string;
  device?: boolean;
  peer?: boolean;
  approve?: { id: string; via: string; code: string; host: string } | null;
  settings?: SettingsScreen;
  update?: string | null;
  whatsNew?: boolean;
  verify?: string;
  verifyTitle?: string;
  name?: string;
  template?: boolean;
  /** Its click opens Decisions (on `session` when there is one). */
  decisions?: boolean;
  /** The row's one button (lib/quietNews: "Bring it back"); null once pressed. */
  action?: QuietRow["action"] | null;
  actions?: NotifAction[] | null;
}

/** One of a row's buttons. */
export interface NotifAction {
  label: string;
  title: string;
  run(): unknown;
}

/** A folded toast's heading by its kind, read from its glyph (judge 7 daily
 * 8: every one was headed "Notices", with the news in the grey line). */
const FOLD_KINDS: Partial<Record<string, string>> = {
  "st-failed": "Didn't work",
  route: "Routes",
  bell: "Notifications",
  plus: "Started",
  trash: "Removed",
  gear: "Settings",
  agent: "Agents",
  device: "Computers",
  send: "Sent",
  undo: "Undone",
  "st-landed": "Shipped",
  idea: "Ideas",
  terminal: "Sessions",
  session: "Sessions",
  edit: "Changed",
  check: "Done",
};

/** The longest session name `text` mentions as a whole word, or "". */
function namedIn(text: string, names: ReadonlySet<string>): string {
  let best = "";
  for (const n of names) {
    if (!n || n.length <= best.length) continue;
    const at = text.indexOf(n);
    if (at < 0) continue;
    const before = at === 0 ? " " : text[at - 1];
    const after = text[at + n.length] ?? " ";
    if (/[\s“"'(]/.test(before) && /[\s:,.;”"')]/.test(after)) best = n;
  }
  return best;
}

/** A folded toast's heading and line. One about a session is headed by the
 * session's name, as the rows under Needs you are ("Carry on: run “Push”
 * — search-index" → search-index, "Carry on: run “Push”"); another by its
 * kind; a failure "Didn't work". `sessions`: the session names there are. */
export function foldedHeading(t: Pick<ToastItem, "title" | "message" | "icon" | "stays">, sessions: readonly string[] = []): { name: string; text: string } {
  const names = new Set(sessions);
  const msg = (t.message || "").trim();
  if (msg && names.has(msg)) return { name: msg, text: t.title };
  const colon = /^([^:\s]+): (.+)$/.exec(t.title);
  if (colon && names.has(colon[1])) return { name: colon[1], text: colon[2] + (msg ? " — " + msg : "") };
  const text = t.title + (msg ? " — " + msg : "");
  // A failure that names its session ("Shipping failed on release-notes: …")
  // is headed by it too, never only "Didn't work" (judge 8, finding 4).
  const named = namedIn(t.title + " " + msg, names);
  if (named) return { name: named, text };
  if (t.stays) return { name: "Didn't work", text };
  if (/^Route\b/.test(t.title)) return { name: "Routes", text };
  return { name: FOLD_KINDS[t.icon || "check"] || "Note", text };
}

/** A toast that folded into the bell, as its row: headed by its session or
 * its kind (:func:`foldedHeading`), its words, its button and its link; a
 * failure is listed first, with those that need you. Pure. */
export function foldedToastRow(t: ToastItem, ts: number, sessions: readonly string[] = []): Notif {
  const acts: NotifAction[] = [];
  if (t.action) acts.push({ label: t.action.label, title: t.action.label, run: () => t.action!.onRun() });
  if (t.link) acts.push({ label: t.link.label, title: t.link.label, run: () => t.link!.onRun() });
  const { name, text } = foldedHeading(t, sessions);
  return {
    seq: 0,
    ts,
    session: "",
    name,
    text,
    cls: t.stays ? "n-fail" : "n-info",
    dedupe: "toast:" + t.id + ":" + t.title,
    actions: acts.length ? acts : null,
    need: !!t.stays,
  };
}

/** A long command's row buttons, the same three as the rail mark's menu and
 * the bottom-right card (SPEC §12.2 S39): Stop it, Let it run (stop
 * mentioning it), and Full speed while the session is slowed. */
export function longCommandActions(title: string, pid: number, slowed: boolean): NotifAction[] {
  if (!title || !pid) return [];
  return [
    { label: "Stop it", title: "Stop it and what it started. The agent is told why", run: () => stopLongCommand(title, pid) },
    { label: "Let it run", title: "Let it run and stop mentioning it", run: () => leaveLongCommand(title, pid) },
    ...(slowed
      ? [{ label: "Full speed", title: "Stop slowing this session to make room for other work, for this run of its agent", run: () => giveFullSpeed(title) }]
      : []),
  ];
}

/** A Verify event's plan: its id (what the click opens — the session's
 * Verify steps) and the title the row is named by. */
function planOf(env: EventEnvelope, d: Record<string, unknown>): { verify: string; name: string } {
  const verify = String(d.plan || env.session || "");
  return { verify, name: String(d.title || "") };
}

/** "Verify needs you" — Verify's words for a person's turn, in the bell
 * (and on To-do's Blocking rows, where it is defined). */
export { VERIFY_NEEDS_YOU };

/** A live check's failure, after the merge (backend work_open_cards LINE_WORDS). */
export const LIVE_CHECK_FAILED = "Live check failed";

/** A Verify row's title: "Verify failed — <session>" (its body says what). */
export function verifyNotifTitle(row: Pick<NotifRow, "verifyTitle">, name: string): string {
  return (row.verifyTitle || "Verify") + " — " + name;
}

/** Whether this browser is the owner's (not a guest link): only the owner
 * gets an update row's Update button. */
function viewerIsOwner(): boolean {
  return !queryClient.getQueryData<Config>(["config"])?.guest;
}

/** Map a raw event envelope to a notification, or null to ignore the noise. */
/** Permission or Question (lib/stateWords), from the session's cached row,
 * the word its chip says: the event only says "clarify". No row (or no
 * dialog on it) yet: Question, as the chip says then too. */
function askWord(title: string): string {
  const row = (queryClient.getQueryData<Instance[]>(["instances"]) || []).find((i) => i.title === title);
  return STATE_WORDS[askWordKey(row)].label;
}

/** An automatic event's row (lib/quietNews), as the bell's news. */
function quietRow(env: EventEnvelope): NotifRow | null {
  const q = quietBellRow(env);
  return q ? { ...q, cls: "n-info" } : null;
}

export function notifFromEvent(env: EventEnvelope): NotifRow | null {
  const d = env.data || {};
  switch (env.event) {
    // Ship lanes: a group's escalation, a line shipped, a group finished. One
    // emitter on the server sends each once; `run.changed` is a refetch, not
    // news, and a "prompt" needs-you is the session's own clarify row above.
    case "run.needs_you":
    case "run.task_shipped":
    case "run.finished":
      return runNote(env.event, d, runLookups);
    case "session.created":
      return { text: "created", cls: "n-info" };
    // A Yes that went to a PR stopped after its push (its Fast-track run
    // halted at the push, on the way to the PR): the card's own words
    // (lib/decisions prFailedLine), never only "pushed" (judge 3, D10).
    case "session.autopilot_changed": {
      const a = d as { state?: string; depth?: string; step?: string; reason?: string };
      if (a.state !== "halted" || a.step !== "push" || (a.depth !== "pr" && a.depth !== "merge") || !a.reason) return null;
      const line = prFailedLine(String(a.reason));
      return { text: line.charAt(0).toLowerCase() + line.slice(1), cls: "n-warn", decisions: true, dedupe: "prfail:" + String(env.session || "") + ":" + String(a.reason) };
    }
    // Template schedules (core.template_schedule): a scheduled run that
    // couldn't start, or was skipped because the previous one hadn't
    // finished — both happened with nobody watching. A start is not news (the
    // new session's own "created" row says it).
    // A run that started by itself and didn't succeed (core/unattended),
    // here or on another of your devices: the headline, the reason and the
    // fix. One row per run (its key); the click opens Decisions on it.
    case "run.unattended_failed": {
      const n = unattendedNote(d as Partial<UnattendedItem>);
      if (!n) return null;
      return {
        text: n.title + " — " + n.body,
        cls: "n-warn",
        session: String(d.session || "") || undefined,
        rule: UNATTENDED_RULE,
        dedupe: "unattended:" + String(d.key || ""),
        template: true,
        decisions: true,
      };
    }
    case "template.run_failed":
      // Said by its unattended row (above) when that one was raised.
      if (d.covered_by) return null;
      return {
        text: String(d.detail || "a scheduled run couldn't start — " + (d.error || "failed")),
        cls: "n-warn",
        template: true,
        rule: "template_run_failed",
      };
    case "template.run_skipped":
      return { text: String(d.detail || "skipped a scheduled run — " + (d.reason || "")), cls: "n-muted" };
    case "session.create_failed":
      // A forced PR review / ticket start that dies during background
      // provisioning (clone, comment fetch) only emits this — without a case
      // here it was dropped, so the user saw an optimistic "starting…" toast
      // and then nothing. Surface the error so the failure is visible.
      return { text: "couldn't start — " + (d.error || "failed"), cls: "n-warn" };
    case "session.deleted":
      // One event for both ends: `closed` keeps the worktree (reopen from
      // Recently closed), anything else removed it. Say which one happened.
      return { text: d.closed && !d.wiped ? "closed" : "deleted", cls: "n-muted" };
    case "session.activity_changed":
      // The session state's own word (lib/sessionState) — the same one its
      // chip and its toast use. Gated by the needs_input switch for the
      // toast/badge only: the bell is the source of truth and keeps the row.
      if (env.new === "clarify") return { text: askWord(String(env.session || "")), cls: "n-warn" };
      // An agent whose terminal died: the row's chip offers Restart.
      if (env.new === "offline") return { text: STATE_LABEL.offline, cls: "n-warn" };
      // idle / working / offline are chip colours, not news. `new === "idle"`
      // used to render "finished — now idle" here, with no rule gate and no
      // dedupe — so it logged a row at the end of every assistant turn, between
      // two prompts of a draining queue, and for a re-opened window whose agent
      // had run nothing at all. "Finished" is a claim about work, and the event
      // that can actually make it is session.turn_ended below.
      return null;
    case "session.turn_ended": {
      // Say how long, using the dwell the event carries — the whole claim of
      // this event is that the quiet lasted, so a bare "finished" throws away
      // the part that makes it trustworthy.
      const secs = Math.round(Number((d as { idle_for?: number }).idle_for) || 0);
      const held = secs >= 90 ? Math.round(secs / 60) + "m" : secs + "s";
      return { text: secs ? "finished — idle " + held : "finished", cls: "n-done" };
    }
    // A background job ran past the time it was expected to take (lib/
    // jobExpectation) — once per job. It isn't stuck yet (the rail chip says
    // that); this is the heads-up.
    case "session.job_past_expected": {
      const dd = d as { job_id?: string; expect_s?: number };
      return {
        text: jobPastExpectedRow(Number(dd.expect_s) || 0),
        cls: "n-warn",
        dedupe: "job-past:" + String(env.session || "") + ":" + String(dd.job_id || ""),
      };
    }
    // A command the agent started has run long while still busy (backend
    // core/long_commands.py) — once per process.
    case "session.long_command": {
      const dd = d as { pid?: number; command?: string; elapsed_s?: number; cpu_pct?: number; io_mb_s?: number | null; blocked?: boolean };
      const cmd = String(dd.command || "a command").replace(/\s+/g, " ").trim();
      const who = String(env.session || "");
      const row = (queryClient.getQueryData<Instance[]>(["instances"]) || []).find((i) => i.title === who);
      return {
        actions: longCommandActions(who, Number(dd.pid) || 0, !!fairShareOf(row)?.slowed),
        text: (cmd.length > 50 ? cmd.slice(0, 49).trimEnd() + "…" : cmd) + " has run " + longSpan(Number(dd.elapsed_s) || 0) + " at " + longUse({ cpu_pct: Number(dd.cpu_pct) || 0, io_mb_s: dd.io_mb_s ?? null, blocked: !!dd.blocked }),
        cls: "n-warn",
        dedupe: "long:" + String(env.session || "") + ":" + String(dd.pid || ""),
      };
    }
    case "session.stage_changed":
      return { text: STAGE_WORDS[String(env.new || "")] || String(env.new || ""), cls: "n-info" };
    case "session.budget_exceeded":
      return { text: "cost over budget ($" + (Number(d.cost) || 0).toFixed(2) + ")", cls: "n-warn" };
    case "session.prompt_sent":
      return { text: "sent the next queued prompt (" + (Number(d.remaining) || 0) + " left)", cls: "n-info" };
    case "session.setup_finished": {
      if (env.new === "ok") return { text: "worktree setup finished", cls: "n-done" };
      // hold: false = the automatic preparation, which holds no prompts.
      const sd = d as { hold?: boolean; error?: string };
      if (sd.hold === false)
        return { text: "setup didn't finish" + (sd.error ? ": " + sd.error : "") + " · see log", cls: "n-warn" };
      return { text: REASON_LABEL.setup_failed + " — prompts held", cls: "n-warn" };
    }
    case "session.check_finished":
      return env.new === "ok"
        ? { text: "checks passed", cls: "n-done" }
        : { text: REASON_LABEL.checks_failing + " (exit " + ((d as { rc?: number }).rc ?? "?") + ")", cls: "n-warn" };
    // Red zones (SPEC §3). `detail` is the server's own sentence ("blocked 3
    // edits to config.toml"), so the bell says what happened, not just that
    // something did.
    case "session.red_zone_blocked": {
      const detail = String((d as { detail?: string }).detail || "").trim();
      return { text: "zone — " + (detail || "blocked an edit"), cls: "n-warn" };
    }
    case "session.red_zone_breached": {
      const detail = String((d as { detail?: string }).detail || "").trim();
      return { text: "zone breached — " + (detail || "a protected file changed"), cls: "n-warn" };
    }
    case "session.red_zone_tampered": {
      const what = String((d as { what?: string }).what || "guard");
      return { text: "red-zone guard tampered (" + what + ")", cls: "n-warn" };
    }
    // Verify: the moments a session's Verify needs you — it came due (the
    // work shipped), its steps couldn't be written, or a step failed. Each is
    // gated by its own notify rule; the row is titled "Verify failed —
    // <session>" (or needs you / blocked) and its body says what, and a click
    // flies the Sky to the session's Verify steps (openBehaviors,
    // docs/behaviors.md §4) — where the chip and the Ship menu go too.
    case "session.test_plan_due": {
      const p = planOf(env, d);
      return { text: "it shipped — verify it now", verifyTitle: VERIFY_NEEDS_YOU, cls: "n-info", rule: "verify_plan_due", dedupe: "plan-due:" + p.verify, ...p };
    }
    case "session.test_plan_failed":
      return { text: "its steps couldn't be written", verifyTitle: REASON_LABEL.verify_blocked, cls: "n-warn", rule: "verify_plan_failed", ...planOf(env, d) };
    case "session.test_plan_checked": {
      // Only a run that FOUND a failure is news here (the emitter stamps
      // new = "failed"); a clean run is the opt-in toast's, not the bell's.
      if (env.new !== "failed") return null;
      const n = Number((d as { failed?: number }).failed) || 0;
      return {
        text: n ? n + (n === 1 ? " step failed" : " steps failed") : "a step failed",
        // Open work's live check, after the merge: said so (judge 10, daily 1).
        verifyTitle: (d as { live?: boolean }).live === true ? LIVE_CHECK_FAILED : REASON_LABEL.verify_failed,
        cls: "n-warn",
        rule: "verify_run_failed",
        ...planOf(env, d),
      };
    }
    // A PERSON's Fail turned Verify red (the agent's runs arrive as
    // test_plan_checked above). Same rule, same row, same click.
    case "session.test_plan_step_failed": {
      const step = Number((d as { step?: number }).step) || 0;
      const text = String((d as { text?: string }).text || "");
      return {
        text: text ? (text.length > 60 ? text.slice(0, 59) + "…" : text) : step ? "step " + step + " failed" : "a step failed",
        verifyTitle: REASON_LABEL.verify_failed,
        cls: "n-warn",
        rule: "verify_run_failed",
        ...planOf(env, d),
      };
    }
    // Agent-to-agent traffic (MindFlock MCP): only a worker's REPORT is news
    // (done / blocked / failed, filed under the parent it reported to). Plain
    // A route's Notify stop: the text its author wrote. The stop's receipt
    // promises "shown in the bell", so this row is what keeps that true.
    case "flight.notified": {
      const text = String((d as { text?: string }).text || "").trim();
      if (!text) return null;
      const row: NotifRow = { text, cls: "n-info", dedupe: "flight-notified:" + String((d as { id?: string }).id || "") + ":" + text };
      // Where the note leads (Start right's finished note: the page that
      // shows it working): the row's one button opens it in a new tab.
      const link = notifiedLink((d as { link?: string }).link);
      if (link) {
        row.action = {
          label: link.includes("/api/start-right/proof/") ? "See it working" : "Open",
          run: () => void window.open(link, "_blank", "noopener,noreferrer"),
        };
      }
      return row;
    }
    // messages between agents are toasted but stay out of the feed — the bell
    // has no dedupe, and an orchestrator's chatter would bury every row here.
    case "session.message":
      return messageNotif(d as MessageEventData, displayName);
    // Your devices (no session): a request to join, a join, a removal — and
    // settings sync pausing itself, which only Settings → Your devices can answer.
    case "device.join_requested":
    case "device.joined":
    case "device.removed":
    case "device.pair_unfinished":
    case "settings.sync_paused": {
      const n = deviceEventNote(env.event, d);
      const approve = approvableRequest(env.event, d);
      return n ? { text: n.text, cls: n.cls, device: true, ...(approve ? { approve } : {}) } : null;
    }
    // Another person (peer links): they joined, unlinked (your shared folder
    // kept), left a message, re-paired with a new safety number, or your
    // relay moved under the people you invited.
    case "peer.link_added":
    case "peer.link_removed":
    case "peer.state":
    case "peer.message":
    case "peer.relay_changed":
    // A joint task: proposed to you, answered or ended by them, an agent's
    // contract change waiting on a person; the mirror moved or failed.
    case "peer.joint_proposed":
    case "peer.joint_state":
    case "peer.joint_contract":
    case "peer.mirror_updated":
    case "peer.mirror_failed": {
      const n = peerEventNote(env.event, d);
      // A toast-only note (your own agent's contract proposal) has no row.
      return n?.text ? { text: n.text, cls: n.cls, peer: true } : null;
    }
    // A session shared over a peer link (lib/peerSessions): theirs is a row
    // named by, and opening, the session on your rail; mine and every
    // withdrawal are quiet rows that open People. Never a push.
    case "peer.session_shared":
    case "peer.session_unshared": {
      const sd = d as PeerSessionEventData;
      const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
      const n = peerSessionNote(env.event, sd, {
        name: sd.theirs ? peerSessionName(sd, rows) : displayName(String(sd.title || "")),
        rowKey: sd.theirs ? peerRowKey(sd, rows) : "",
      });
      if (!n?.text) return null;
      return n.select ? { text: n.text, cls: n.cls, session: n.select } : { text: n.text, cls: n.cls, peer: true };
    }
    // A newer release, and which of your devices are behind it: the click
    // opens where the Update button is (Devices when others are behind).
    // When only this device is behind and the owner is looking, the row's
    // Update installs it from here (lib/updateRestart startUpdateHere).
    case "update.available": {
      const n = updateNote(d);
      if (!n) return null;
      const dedupe = "update:" + String(d.latest || "") + ":" + String(d.count ?? "");
      const row: NotifRow = { text: n.text, cls: "n-info", settings: n.screen, dedupe };
      if (n.screen === "advanced" && canOfferUpdate(d, viewerIsOwner())) row.update = String(d.latest);
      return row;
    }
    // An update finished ("Updated to v0.14.22", with What's new when it has
    // entries for it) or failed (why, in a sentence). The install's start is
    // a toast only.
    case "update.done":
    case "update.failed": {
      const n = updateEventNote(env.event, d);
      if (!n) return null;
      if (env.event === "update.failed")
        return { text: n.text, cls: n.cls, settings: "advanced", dedupe: "update-failed:" + n.version + ":" + env.ts };
      const row: NotifRow = { text: n.text, cls: n.cls, settings: "advanced", dedupe: "update-done:" + n.version };
      if (whatsNewCovers(RELEASES, n.version, String(d.from_version || ""))) row.whatsNew = true;
      return row;
    }
    default:
      // Automatic housekeeping (lib/quietNews): a row here, never a toast.
      return quietRow(env);
  }
}

/** The bell button's spoken name: the count its badge shows, said for what
 * it is — "Notifications, 3 new alerts". Never "need you": that number is
 * lib/needsYou's (To-do's count), and this one counts unread alerts. */
export function bellLabel(needCount: number): string {
  if (needCount > 0) return "Notifications, " + needCount + (needCount === 1 ? " new alert" : " new alerts");
  return "Notifications";
}

/** The Blocking row an `mf-open-bell` title names — a session's title, a
 * row key, or "run:<id>" for a group's own rows — or null (the bell opens). */
export function blockingRowFor(rows: readonly NeedsYouRow[], title: string): NeedsYouRow | null {
  if (!title) return null;
  const runId = title.startsWith("run:") ? title.slice(4) : "";
  return (
    rows.find((r) => r.title === title || r.key === title) ||
    (runId ? rows.find((r) => !r.title && r.waiting?.run?.id === runId) || rows.find((r) => r.waiting?.run?.id === runId) || null : null)
  );
}

/** Enter / Space on a row that is a click target (role="button") clicks it —
 * only when the row itself has focus, never a button inside it. */
function rowKey(e: React.KeyboardEvent<HTMLElement>) {
  if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  e.currentTarget.click();
}

/** Clear's mark, kept across reloads: the event bus replays its backlog on
 * every page load, so without it each row Clear removed came straight back.
 * Rows at or before the mark stay cleared. */
export function loadClearedTs(): number {
  try {
    return parseFloat(localStorage.getItem(NOTIF_CLEARED_KEY) || "0") || 0;
  } catch {
    return 0;
  }
}

/** Clear: the mark moves to the newest row being cleared (its server-clock
 * ts, the same clock as every replayed row) and is saved. Returns the mark. */
export function saveClearedTs(rows: ReadonlyArray<{ ts: number }>, prev: number): number {
  const mark = rows.reduce((m, n) => Math.max(m, n.ts), prev);
  try {
    localStorage.setItem(NOTIF_CLEARED_KEY, String(mark));
  } catch {
    /* storage unavailable: Clear still clears for this page */
  }
  return mark;
}

export function NotificationsBell() {
  const { data: instances = [] } = useInstances();
  // The groups' names for the feed's run rows (runLookups) — and the bridge
  // that keeps them fresh from run events.
  useRuns();
  const [notifs, setNotifs] = useState<Notif[]>([]);
  const [open, setOpen] = useState(false);
  const [seenTs, setSeenTs] = useState(() => {
    try {
      return parseFloat(localStorage.getItem(NOTIF_SEEN_KEY) || "0") || 0;
    } catch {
      return 0;
    }
  });
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const clearedTs = useRef(loadClearedTs());

  // Feed from the event bus; the replayed backlog IS the away-history,
  // deduped by seq. "Unread" keys on ts (seq resets on server restart).
  // The per-rule switches (Settings → Notifications), read for the rows that
  // name a rule — kept warm here because the bell is always mounted.
  useNotifyConfig();
  useEffect(() => {
    const bus = window.mindflock?.events;
    if (!bus) return;
    return bus.subscribe("*", (env) => {
      const n = notifFromEvent(env);
      if (!n) return;
      // No rule check: the bell lists everything (SPEC §12, Notifications). A
      // rule's switches choose what reaches this computer and the phone.
      const seq = typeof env.seq === "number" ? env.seq : 0;
      const ts = env.ts || Date.now() / 1000;
      if (ts <= clearedTs.current) return; // cleared before this page loaded
      setNotifs((prev) => {
        if (seq && prev.some((x) => x.seq === seq)) return prev;
        if (n.dedupe && prev.some((x) => x.dedupe === n.dedupe)) return prev;
        const need = notifClass(env) === "needs_you";
        const next = [...prev, { seq, ts, session: env.session || "", ...n, need }].sort((a, b) => a.ts - b.ts);
        return next.length > NOTIF_CAP ? next.slice(next.length - NOTIF_CAP) : next;
      });
    });
  }, []);

  // A toast that folded into the bell (ui/Toast: an older failure, or one
  // past the stack's three) is a row here, with its button (judge 5 daily 4:
  // "2 more · see them" opens the bell on them).
  useEffect(
    () =>
      toastStore.onFold((t) => {
        const sessions = (queryClient.getQueryData<Instance[]>(["instances"]) || []).map((i) => i.title);
        const row = foldedToastRow(t, Date.now() / 1000, sessions);
        setNotifs((prev) => (prev.some((x) => x.dedupe === row.dedupe) ? prev : [...prev, row]));
      }),
    []
  );

  const byTitle = useMemo(() => new Map(instances.map((i) => [i.title, i])), [instances]);
  // What blocks an agent (THE one Needs-you list, lib/needsYou — its length
  // is the need-you count): To-do's first group. The bell only points there.
  const needs = useNeedsYou();
  const attn = useMemo(() => blockingRows(needs), [needs]);
  // THE count for the first line (lib/oneList, T-173): the server's, the
  // same number as the tab, the page head and the phone; the rows' own
  // count only from a server without it.
  const oneCount = useOneCount();
  const needN = oneCount ? oneCount.count : attn.length;
  // The badge: unread ALERTS (lib/notifClass) — never the news, and not the
  // need-you count (bellLabel says which).
  const needCount = bellCount(notifs, seenTs);
  const { needs: needRows, news: newsRows } = useMemo(() => bellOrder(notifs), [notifs]);
  // Rows are named by windowName, which reads the renames from the store: keep
  // a subscription so a rename repaints the open panel.
  useUi((s) => s.aliases);

  const openPanel = () => {
    const newest = notifs.reduce((m, n) => Math.max(m, n.ts), seenTs);
    setSeenTs(newest);
    try {
      localStorage.setItem(NOTIF_SEEN_KEY, String(newest));
    } catch {
      /* storage unavailable */
    }
    setOpen(true);
    // The toasts waiting here are seen: "N more · see them" goes.
    toastStore.clearFolded();
  };
  // The DOM-event listeners below are registered once; they reach the
  // current render's state through these refs.
  const openRef = useRef(openPanel);
  openRef.current = openPanel;
  const attnRef = useRef(attn);
  attnRef.current = attn;

  // `mf-open-bell` (detail.title optional) opens the panel from anywhere —
  // or, when the title names a row that blocks an agent, To-do on that row;
  // `mf-close-bell` closes it after a waiting row navigated away.
  useEffect(() => {
    const onOpen = (e: Event) => {
      const title = String((e as CustomEvent<{ title?: string } | null>).detail?.title || "");
      const row = blockingRowFor(attnRef.current, title);
      if (row) {
        setOpen(false);
        openWaiting(row.key);
        return;
      }
      openRef.current();
    };
    const onClose = () => setOpen(false);
    document.addEventListener("mf-open-bell", onOpen);
    document.addEventListener("mf-close-bell", onClose);
    return () => {
      document.removeEventListener("mf-open-bell", onOpen);
      document.removeEventListener("mf-close-bell", onClose);
    };
  }, []);

  /** Close the bell and open Decisions — on a row when one is named, else
   * on the focused session's item. */
  const toTodo = (rowKey?: string) => {
    setOpen(false);
    openWaiting(rowKey || null);
  };

  const jump = (title: string) => {
    if (byTitle.has(title)) {
      selectSession(title);
      setOpen(false);
    }
  };

  /** What a row is called: its session, or the place it is about. */
  const rowName = (n: Notif): string =>
    n.device && !n.session
      ? "Computers"
      : n.peer && !n.session
      ? "People"
      : n.settings && !n.session
      ? "Updates"
      : n.template && !n.session
      ? "Schedule"
      : n.run && !n.session
      ? runLookups.name(n.run) || "Team run"
      : n.verify
      ? verifyNotifTitle(n, n.name || nameWithComputer(n.session))
      : // The name alone (judge 2 N9): the rail slot's "[5]" showed nowhere else.
        n.session
        ? nameWithComputer(n.session)
        : n.name || "—";

  /** Where a row's click goes. */
  const openRow = (n: Notif) => {
    if (n.lead) {
      // The plan to approve / the one PR to open live on the lead's Team run
      // tab — the click goes there.
      setOpen(false);
      openTeamRun(n.lead);
    } else if (n.run && n.rule === "run_needs_you") {
      // What it asks for is a Needs you row, if it still waits: open Needs
      // you on it rather than leaving it unsaid.
      const row =
        attn.find((r) => r.waiting?.run?.id === n.run && (!n.session || r.title === n.session)) ||
        attn.find((r) => r.waiting?.run?.id === n.run);
      if (row) toTodo(row.key);
      else {
        // Answered already: show the group where it lives.
        setOpen(false);
        showGroup(n.run);
      }
    } else if (n.device) {
      // Approve / Deny, and the roster, are in Settings → Your devices.
      setOpen(false);
      openSettings("devices");
    } else if (n.peer) {
      setOpen(false);
      openSettings(PEER_SCREEN);
    } else if (n.settings) {
      setOpen(false);
      openSettings(n.settings);
    } else if (n.verify) {
      // The session's Verify steps, on the route in the Sky.
      setOpen(false);
      openBehaviors({ planId: n.verify, title: n.session || n.verify });
    } else if (n.decisions) {
      setOpen(false);
      useUi.getState().openDecisions(n.session ? { target: n.session } : {});
    } else if (n.template && !n.session) {
      setOpen(false);
      useUi.getState().openDialogFor("schedule");
    } else if (n.run) {
      // A group's row shows the group where it lives: its header on the rail
      // (its ⋯ holds the summary, the queued lines, Pause and Cancel), else
      // its lead's Team run tab (a split / one-for-all group).
      setOpen(false);
      showGroup(n.run);
    } else jump(n.session);
  };

  /** One row of the feed: a row that needs you (its amber icon), or news
   * (dimmed). A finished one carries the done icon. Colour lives only in
   * those icons. */
  const renderRow = (n: Notif, i: number) => {
    const icon = n.need ? "st-asks" : n.cls === "n-done" ? "st-landed" : null;
    return (
      <div
        key={n.seq || (n.need ? "y" : "n") + n.ts + ":" + i}
        className={"notif-item" + (n.need ? " is-need" : " is-news") + (n.ts > seenTs ? " unread" : "")}
        data-session={n.session}
        role="button"
        tabIndex={0}
        onKeyDown={rowKey}
        onClick={() => openRow(n)}
      >
        <span className={"notif-ic" + (icon ? " tone-" + (n.need ? "attn" : "done") : "")} aria-hidden="true">
          {icon && <Icon name={icon} size={14} />}
        </span>
        <span className="notif-main">
          <span className="notif-line">
            <span className="notif-sess">{rowName(n)}</span>
            <span className="notif-time">{relTime(n.ts)}</span>
          </span>
          <span className="notif-text">{n.text}</span>
          {(n.approve && Date.now() / 1000 - n.ts < APPROVE_SHOWN_S) || n.update || n.whatsNew || n.action || n.actions?.length ? (
            <span className="notif-acts">
              {n.approve && Date.now() / 1000 - n.ts < APPROVE_SHOWN_S && (
                // Approve from the bell, after comparing the code on the
                // asking computer (it is in the row's text).
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  data-bell-approve={n.approve.id}
                  onClick={(e) => {
                    e.stopPropagation();
                    const req = n.approve!;
                    void approveJoinRequest(req).then((ok) => {
                      if (ok) setNotifs((prev) => prev.map((x) => (x.approve?.id === req.id ? { ...x, approve: null } : x)));
                    });
                  }}
                >
                  Approve
                </button>
              )}
              {n.update && (
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  data-bell-update={n.update}
                  onClick={(e) => {
                    e.stopPropagation();
                    const v = n.update!;
                    setNotifs((prev) => prev.map((x) => (x.update === v ? { ...x, update: null } : x)));
                    void startUpdateHere(v);
                  }}
                >
                  Update
                </button>
              )}
              {n.whatsNew && (
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpen(false);
                    openWhatsNew();
                  }}
                >
                  What’s new
                </button>
              )}
              {n.action && (
                // The row's one action (lib/quietNews): "Bring it back",
                // "Move it back". Pressed once, it leaves the row.
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  onClick={(e) => {
                    e.stopPropagation();
                    const act = n.action!;
                    setNotifs((prev) => prev.map((x) => (x.action === act ? { ...x, action: null } : x)));
                    act.run();
                  }}
                >
                  {n.action.label}
                </button>
              )}
              {n.actions?.map((a) => (
                // Several buttons (a long command's three); one pressed,
                // they all leave the row.
                <button
                  key={a.label}
                  type="button"
                  className={btnClass("secondary", "sm")}
                  title={a.title}
                  onClick={(e) => {
                    e.stopPropagation();
                    const list = n.actions;
                    setNotifs((prev) => prev.map((x) => (x.actions === list ? { ...x, actions: null } : x)));
                    void a.run();
                  }}
                >
                  {a.label}
                </button>
              ))}
            </span>
          ) : null}
        </span>
      </div>
    );
  };

  // "N need you → Needs you": the first row, a Menu row with its chevron.
  const waiting: MenuItem | null = needN
    ? { id: "waiting", label: needYouWords(needN), icon: "st-asks", detail: "Needs you" }
    : null;

  return (
    <>
      <button
        id="notif-btn"
        ref={btnRef}
        className={"tb-item" + (needCount > 0 ? " has-unread" : "")}
        type="button"
        title={
          "Notifications — what happened while you were away. The number counts new alerts you haven't opened (an agent asking, something failed); the rest is listed, not counted." +
          (needN > 0 ? "\n" + waitingLine(needN) : "")
        }
        aria-label={bellLabel(needCount)}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={(e) => {
          e.stopPropagation();
          open ? setOpen(false) : openPanel();
        }}
      >
        <Icon name="bell" size={16} />
        <span className={"notif-badge unread" + (needCount === 0 ? " hidden" : "")} id="notif-badge">
          {needCount > 99 ? "99+" : String(needCount)}
        </span>
      </button>
      {open && (
        <Popover
          id="notif-pop"
          title="Notifications"
          anchor={{ ref: btnRef }}
          align="end"
          width={380}
          onClose={() => setOpen(false)}
          action={
            notifs.length
              ? {
                  icon: "trash",
                  label: "Clear all",
                  onClick: () => {
                    clearedTs.current = saveClearedTs(notifs, clearedTs.current);
                    setNotifs([]);
                  },
                }
              : undefined
          }
          footer={[
            { id: "settings", label: "Notification settings", icon: "gear", onSelect: () => openSettings("notifications") },
          ]}
        >
          {waiting && (
            // What blocks an agent lives in Needs you: one row pointing there.
            <button
              type="button"
              id="notif-waiting"
              className={menuRowClass(waiting) + " notif-waiting"}
              aria-label={waitingLine(needN)}
              title={"Open Needs you — " + (oneCount ? oneCount.parts : attn.slice(0, 5).map(blockingName).join(", ") + (attn.length > 5 ? "…" : ""))}
              onClick={() => toTodo()}
            >
              <MenuRowContent item={waiting} chevron />
            </button>
          )}
          {needN === 0 && (
            // Nothing waits: say once (until its date) where Needs you went.
            <MovedHint id="bell-needs-you" className="notif-moved" onOpen={() => toTodo()} />
          )}
          {notifs.length ? (
            <div className="notif-list">
              {needRows.length > 0 && (
                // The alerts the badge counts ("3 new alerts"): what
                // happened, not what waits. Never "Needs you": a question
                // answered since still has its row here, and the line above
                // already says where what waits lives (whole-day walk).
                <div className="mf-mlabel" id="notif-group-need">
                  Alerts
                </div>
              )}
              {needRows.map(renderRow)}
              {needRows.length > 0 && newsRows.length > 0 && (
                <div className="mf-mlabel" id="notif-group-news">
                  Everything else
                </div>
              )}
              {newsRows.map(renderRow)}
            </div>
          ) : (
            // An empty state says what will land here, not just that nothing
            // has.
            <div className="notif-empty">
              {/* Never "All caught up" under a line that says N need you. */}
              {attn.length > 0 ? "No other news. " : "All caught up. "}A finished turn, a question or a pull request that
              changes shows up here.
            </div>
          )}
        </Popover>
      )}
    </>
  );
}
