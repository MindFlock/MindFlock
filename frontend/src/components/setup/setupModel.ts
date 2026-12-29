/** The first-run checklist's small decisions, pure so vitest covers them.
 *
 * The server owns the steps and their state (`GET /api/setup`, built by
 * backend/web/core/setup_steps.py — the same definition `mindflock init`
 * prints). This module only decides what to draw from it: whether the empty
 * grid shows the card, whether the rail chip shows, what the chip says, which
 * group a step sits in, and how a step's row reads.
 *
 * Three groups, drawn in this order by the Setup checklist:
 *   Get started        tools · agent_login · repo   (required)
 *   Connect your work  github · tracker              (optional, counted)
 *   Optional, later    phone                         (folded, not counted)
 *
 * Finish setting up (SPEC §10.2, below) is the 1.0 list the sidebar chip and
 * the Settings row open: what the first run left for later, with one count. */

import type { IconName } from "../../icons";
import type {
  DoctorCheckItem,
  SetupGroup,
  SetupStatus,
  SetupStep,
  SetupStepId,
} from "../../api/types";

/** The order every surface uses — the server's, restated so a stale or
 * partial payload still draws in the right order. */
export const STEP_ORDER: SetupStepId[] = ["tools", "agent_login", "repo", "github", "tracker", "phone"];

/** The server's names, kept here only as the fallback for a payload that has
 * not arrived yet (the card still draws its rows). */
export const STEP_TITLES: Record<SetupStepId, string> = {
  // The server names the default agent ("Install Claude Code"); this is the
  // fallback before its payload lands, for the default default.
  tools: "Install Claude Code",
  agent_login: "Sign in to your agent",
  repo: "Start your first agent",
  github: "Connect GitHub",
  tracker: "Connect your tracker",
  phone: "Use it from your phone",
};

export const REQUIRED_STEPS: SetupStepId[] = ["tools", "agent_login", "repo"];

/** The server's groups (`group` on each step), restated for an older or
 * partial payload. Required is exactly the "start" group. */
export const STEP_GROUP: Record<SetupStepId, SetupGroup> = {
  tools: "start",
  agent_login: "start",
  repo: "start",
  github: "connect",
  tracker: "connect",
  phone: "later",
};

/** A step's group: the payload's, else the known one, else "later" (an
 * unknown step never lands in Get started). */
export function stepGroup(step: Pick<SetupStep, "id" | "group">): SetupGroup {
  const g = step.group;
  if (g === "start" || g === "connect" || g === "later") return g;
  return STEP_GROUP[step.id as SetupStepId] || "later";
}

/** Each step state's glyph of the icon set: done the check, skipped the
 * chevron past it, still to do a dot. */
export const STATUS_ICON: Record<string, IconName> = { done: "check", skipped: "chev-r", todo: "dot" };

/** The steps in order, filled in from the payload; a missing one draws as
 * to-do under its known title. */
export function orderedSteps(status: SetupStatus | null | undefined): SetupStep[] {
  const by = new Map((status?.steps || []).map((s) => [s.id, s]));
  return STEP_ORDER.map(
    (id) =>
      by.get(id) || {
        id,
        title: STEP_TITLES[id],
        required: REQUIRED_STEPS.includes(id),
        group: STEP_GROUP[id],
        done: false,
        at: null,
        skipped: false,
        status: "todo",
      }
  );
}

/** Whether the empty grid shows the checklist card: a required step is still
 * to do. Until the payload lands the server's `onboarded` flag (true once a
 * session has ever existed) stands in, so a veteran's empty grid never flashes
 * the card while /api/setup is in flight. */
export function showSetupCard(opts: {
  sessions: number;
  status: SetupStatus | null | undefined;
  onboarded: boolean | undefined;
}): boolean {
  if (opts.sessions !== 0) return false;
  // The first-run card (components/firstrun) is a first run's surface; once
  // it is finished or skipped the empty grid is the plain Terminals view and
  // the chip carries what is left (SPEC §10.1).
  if (opts.status?.first_run?.done) return false;
  if (opts.status) return !opts.status.summary.required_done;
  return opts.onboarded === false;
}

/** Whether an agent has been seen at work in any session: proof the three
 * required steps are done (it is installed, signed in, and started on a
 * task), whatever the last doctor run or a stale /api/setup read says. The
 * server marks `repo` on the first working reading and `agent_login` only on
 * a doctor run, so a user who signed in inside the session's own terminal
 * kept a "Setup 2 of 3" chip beside a running agent. */
export function agentWorked(instances: readonly { activity?: string }[] | null | undefined): boolean {
  return (instances || []).some((i) => i.activity === "working");
}

/** Whether the older Setup checklist still has something to say beside the
 * empty grid (the sidebar's doctor line waits it out): something is still to
 * do, and the grid card is not already showing the same list. The Finish
 * setting up chip has its own rule (showFinish, below). `worked` (an agent has
 * been seen at work — agentWorked) counts the required steps as done, so the
 * chip only stays for optional steps still to settle. */
export function showSetupChip(opts: {
  sessions: number;
  status: SetupStatus | null | undefined;
  onboarded: boolean | undefined;
  worked?: boolean;
}): boolean {
  if (!opts.status) return false;
  if (opts.status.summary.complete) return false;
  if (opts.worked && setupCount(opts.status, true).optional === 0) return false;
  return !showSetupCard(opts);
}

/** The Setup checklist's count — its first line and the grid card say it
 * ("1 of 3 done"). The Finish setting up chip counts with setupLeft. It counts the three
 * REQUIRED steps (what "Get set up" promises); once those are done the
 * optional ones still to settle ride along as `optional`, never as a bigger
 * denominator. */
export function setupCount(
  status: SetupStatus | null | undefined,
  worked = false
): {
  done: number;
  total: number;
  optional: number;
} {
  const steps = orderedSteps(status);
  const req = steps.filter((x) => REQUIRED_STEPS.includes(x.id as SetupStepId));
  const done = worked ? req.length : req.filter((x) => x.done).length;
  const optional = steps.filter(
    (x) => stepGroup(x) === "connect" && !x.done && !x.skipped
  ).length;
  return { done, total: req.length, optional: done === req.length ? optional : 0 };
}

// --------------------------------------------------------------------------
// Finish setting up (SPEC §10.2): ONE checklist for everything the first run
// left for later, and ONE count. The sidebar chip ("Finish setting up · 3"),
// the Settings nav row ("Finish setting up · 3 left") and the list's own head
// all read `setupLeft`, so they can never disagree.
//
// Counted, in this order: your agent (only while a required step is left —
// after Skip setup), Connect GitHub, Connect your tracker, Your phone. Their
// state is the server's (`GET /api/setup`: a GitHub credential, the first
// ticket source, a phone fetching its QR), so a tick is real.
// Listed but not counted ("When you want them"): Notifications, Voice, People,
// Another computer. Each ticks from this computer's own state when the list
// is open; none of them makes the chip stay. There is no theme item: the
// theme is a Settings › Appearance choice, not a setup task.
// --------------------------------------------------------------------------

/** One item of the list. `word` is how the Settings row names it in "3 left
 * — GitHub, your tracker, phone". */
export type FinishId = "agent" | "github" | "tracker" | "phone" | "notifications" | "voice" | "people" | "computer";
export interface FinishItemDef {
  id: FinishId;
  label: string;
  /** What it is for, under the label while it is still to do. */
  sub: string;
  word: string;
  icon: IconName;
  /** Part of the "N left" count. */
  counted: boolean;
}

/** The agent row: drawn only while a required step is left. Its sub-line is
 * the step to do next ("Sign in to your agent"). */
export const FINISH_AGENT: FinishItemDef = {
  id: "agent",
  label: "Get your agent ready",
  sub: "Install it, sign in, start it on a task",
  word: "your agent",
  icon: "agent",
  counted: true,
};

export const FINISH_ITEMS: readonly FinishItemDef[] = [
  { id: "github", label: "Connect GitHub", sub: "Open pull requests and watch checks", word: "GitHub", icon: "pr", counted: true },
  { id: "tracker", label: "Connect your tracker", sub: "Tickets start work by themselves", word: "your tracker", icon: "incoming", counted: true },
  { id: "phone", label: "Your phone", sub: "Answer your agents from anywhere", word: "phone", icon: "phone", counted: true },
  { id: "notifications", label: "Notifications", sub: "A nudge when a session needs you", word: "notifications", icon: "bell", counted: false },
  { id: "voice", label: "Voice", sub: "Talk to your sessions", word: "voice", icon: "mic", counted: false },
  { id: "people", label: "People", sub: "Work with someone else's flock", word: "people", icon: "shared", counted: false },
  { id: "computer", label: "Another computer", sub: "Sessions can move there", word: "another computer", icon: "device", counted: false },
];

/** The words of the group under the counted items. */
export const FINISH_LATER_WORDS = "When you want them";

/** A row's second line: "Done", "Skipped for now" only for what the person
 * skipped, "Not set up yet" for a counted item still to do (never
 * "Skipped" for something they did not skip: newcomer judge 4, finding 6);
 * an item for when you want it says what it gives. */
export const FINISH_NOT_YET = "Not set up yet";
export function finishSub(item: Pick<FinishItem, "id" | "state" | "counted" | "sub">): string {
  if (item.state === "done") return "Done";
  if (item.state === "skipped") return "Skipped for now";
  // The agent row's line is the step to do next ("Sign in to Claude Code").
  if (item.id === FINISH_AGENT.id) return item.sub;
  return item.counted ? FINISH_NOT_YET : item.sub;
}

/** What this computer knows about the items the server does not track; an
 * unknown fact (undefined) reads as not done. */
export interface FinishFacts {
  notifications?: boolean;
  voice?: boolean;
  people?: boolean;
  computer?: boolean;
}

export type FinishState = "done" | "skipped" | "todo";
export type FinishItem = FinishItemDef & { state: FinishState };

/** Whether getting an agent going is still to do: a required step is left,
 * no agent has been seen at work (`worked`, setupModel agentWorked), and the
 * first run was not finished with Start (finishing it picked the agent and
 * started it on a task; only Skip setup leaves it to the list). */
export function requiredLeft(status: SetupStatus | null | undefined, worked = false): boolean {
  if (!status || worked) return false;
  const fr = status.first_run;
  if (fr?.done && !fr.skipped) return false;
  return orderedSteps(status).some((s) => REQUIRED_STEPS.includes(s.id as SetupStepId) && !s.done);
}

/** The whole list, in order, each with its state. */
export function finishItems(
  status: SetupStatus | null | undefined,
  facts: FinishFacts = {},
  worked = false
): FinishItem[] {
  const steps = new Map(orderedSteps(status).map((s) => [s.id as string, s]));
  const out: FinishItem[] = [];
  if (requiredLeft(status, worked)) {
    const next = orderedSteps(status).find((s) => REQUIRED_STEPS.includes(s.id as SetupStepId) && !s.done);
    out.push({ ...FINISH_AGENT, sub: next?.title || FINISH_AGENT.sub, state: "todo" });
  }
  for (const def of FINISH_ITEMS) {
    const step = steps.get(def.id);
    let state: FinishState;
    if (step) state = step.done ? "done" : step.skipped ? "skipped" : "todo";
    else state = facts[def.id as keyof FinishFacts] ? "done" : "todo";
    out.push({ ...def, state });
  }
  return out;
}

/** THE count: the counted items still to do (a skipped one is settled).
 * The chip, the Settings row and the list's head all say it. */
export function setupLeft(status: SetupStatus | null | undefined, worked = false): number {
  return finishItems(status, {}, worked).filter((x) => x.counted && x.state === "todo").length;
}

/** "Setup · 3: finish setting up": the sidebar chip's name. It starts with
 * the words on the chip (SPEC §5.2, §10.1). */
export function chipLabel(status: SetupStatus | null | undefined, worked = false): string {
  if (!status?.summary) return "Setup: finish setting up";
  return "Setup · " + setupLeft(status, worked) + ": finish setting up";
}

/** What is left, in words: "GitHub, your tracker, phone". */
export function finishWords(status: SetupStatus | null | undefined, worked = false): string {
  return finishItems(status, {}, worked)
    .filter((x) => x.counted && x.state === "todo")
    .map((x) => x.word)
    .join(", ");
}

/** The Settings nav row's two lines: "Finish setting up · 3 left" and what
 * is left ("GitHub, your tracker, phone"); null when nothing is. */
export function finishLine(
  status: SetupStatus | null | undefined,
  worked = false
): { title: string; sub: string } | null {
  if (!status?.summary) return null;
  const left = setupLeft(status, worked);
  if (left <= 0) return null;
  const words = finishWords(status, worked);
  return { title: "Finish setting up · " + left + " left", sub: words.charAt(0).toUpperCase() + words.slice(1) };
}

/** How far along the counted items are, 0–1: the ring's accent share. */
export function finishProgress(status: SetupStatus | null | undefined, worked = false): number {
  const counted = finishItems(status, {}, worked).filter((x) => x.counted);
  if (!counted.length) return 1;
  return counted.filter((x) => x.state !== "todo").length / counted.length;
}

/** Whether the sidebar chip (and the Settings row) shows: the checklist has
 * been read, something counted is left, and the person has not hidden it. */
export function showFinish(opts: {
  status: SetupStatus | null | undefined;
  dismissed: boolean;
  worked?: boolean;
}): boolean {
  if (!opts.status?.summary || opts.dismissed) return false;
  return setupLeft(opts.status, !!opts.worked) > 0;
}

/** Where "Hide this list" is kept (this browser): the chip is gone and the
 * Settings row shrinks to a small count by Back to your flock. */
export const FINISH_HIDDEN_KEY = "mindflock.finishSetup.hidden";

/** Where "asked once" is kept for the notifications nudge: this browser's
 * flag, and the mark in the person's synced `tours_seen` (prefs), so a new
 * address for the same MindFlock (localhost and 127.0.0.1, a Tailscale name,
 * the desktop app), whose browser storage starts empty, does not ask again
 * (newcomer judge 3: it came back on every load). */
export const NUDGE_ASKED_KEY = "mindflock.finishSetup.nudgeAsked";
export const NUDGE_MARK = "notify-nudge";

/** Whether the nudge was asked already: here, or for this person anywhere. */
export function nudgeAsked(flag: boolean, toursSeen: readonly string[]): boolean {
  return flag || toursSeen.includes(NUDGE_MARK);
}

/** The nudge's words (SPEC §10.2): a toast whose bold line says what just
 * happened, the question under it (the muted line wraps; the bold one is cut
 * to one line beside the button, so it stays short), and a short button. */
export const NUDGE_TITLE = "A session needs you";
export const NUDGE_WORDS = "Want a nudge when this happens?";
export const NUDGE_ACTION = "Turn on notifications";
export const NUDGE_BUTTON = "Turn on";

/** The view the nudge may show on: Needs you. Its toast sits bottom right
 * (ui/Toast), where the Canvas keeps its map, Terminals the last pane's
 * terminal (its newest lines, T-120) and a Settings page its last rows; Needs
 * you leaves that corner empty, so it waits for it. */
export const NUDGE_VIEWS: readonly string[] = ["decisions"];

/** Whether to ask for notifications now: the first time something needs you
 * (`needs` > 0), while this computer's notifications are off — not on, not
 * blocked by the browser, not unsupported — and never asked before; and
 * only while the person is on Needs you with no dialog (such
 * as Settings) over it (`view`, `dialog`; left out: anywhere). Elsewhere it
 * waits and asks when they get there. */
export function shouldNudge(opts: { needs: number; notif: string; asked: boolean; view?: string; dialog?: string | null }): boolean {
  if (opts.view !== undefined && (!NUDGE_VIEWS.includes(opts.view) || !!opts.dialog)) return false;
  return opts.needs > 0 && opts.notif === "off" && !opts.asked;
}

/** ①…⑤ for a counted step (Get started, then Connect your work); an
 * "Optional, later" extra has no number — it is not a step of setup. */
export function stepNumber(id: SetupStepId | string): string {
  const counted = STEP_ORDER.filter((s) => STEP_GROUP[s] !== "later");
  const i = counted.indexOf(id as SetupStepId);
  return i < 0 ? "" : "①②③④⑤⑥⑦⑧⑨".charAt(i);
}

/** The step to act on now: the server's `summary.next` (first to-do counted
 * step), or "tools" before the payload lands. */
export function nextStepId(status: SetupStatus | null | undefined): string {
  if (!status) return "tools";
  return status.summary.next || "";
}

/** Doctor rows that are optional extras — phone/tailnet access, peer links,
 * a local model, warm caches, the clipboard, the gh CLI (a token does its
 * job). Settings → Doctor lists them; getting started never does. */
export const EXTRA_CHECKS = new Set([
  "tailscale",
  "bwrap",
  "cloudflared",
  "devices-anywhere",
  "local-model",
  "cache-seeds",
  "tailnet-mtu",
  "clipboard",
  "gh",
]);

/** A doctor row as served: `required` (whether it can block getting
 * started — backend/web/core/setup_steps.tag_required) and `install` (the
 * one-click install covers it) ride along with the shared type's fields. */
export type SetupCheck = DoctorCheckItem & { required?: boolean; install?: boolean };

/** Whether a doctor row can block steps ①–③: the server's `required` when it
 * says, else "not an optional extra" (an older server). The setup checklist's
 * "All checks" lists only these; phone, Tailscale, MTU and the like belong to
 * Settings → Your phone and Settings → Doctor. */
export function isRequiredCheck(c: SetupCheck): boolean {
  if (typeof c.required === "boolean") return c.required;
  return !EXTRA_CHECKS.has(String(c.id || ""));
}

/** A doctor row's name as people read it. The agent rows say "agent" and
 * "sign-in", the terminal doctor's words (backend/cli.py `_row_label`) —
 * not the wire labels "agent CLI (claude)" / "agent auth (claude)", which
 * stay as they are (InstallTerminal reads the agent out of them). */
export function checkLabel(c: DoctorCheckItem): string {
  const id = String(c.id || "");
  if (id === "agent-cli" && c.provider) return `agent (${c.provider})`;
  if (id === "agent-auth" && c.provider) return `agent sign-in (${c.provider})`;
  return c.label || id;
}

/** Whether a row asks for the git name and email in place: the git identity
 * row while either is unset. Its fix is a terminal command, which is no
 * answer in a browser — the row writes them itself (POST
 * /api/github/identity, the global git config). */
export function asksGitIdentity(c: DoctorCheckItem): boolean {
  return c.id === "git-identity" && (c.status === "warn" || c.status === "fail");
}

/** The rows the checklist's "All checks (N)" fold lists. */
export function requiredChecks<T extends SetupCheck>(checks: readonly T[] | undefined): T[] {
  return (checks || []).filter(isRequiredCheck);
}

/** Whether the setup checklist's "Install the tools" step shows a doctor
 * row: only a problem (fail / warn) with something getting started needs.
 * Agent sign-in rows belong to the next step, extras to Settings → Doctor. */
export function isEssentialCheck(c: SetupCheck): boolean {
  const id = String(c.id || "");
  if (!isRequiredCheck(c)) return false;
  if (id.startsWith("agent-auth")) return false;
  return c.status === "fail" || c.status === "warn";
}

/** The problems step ① shows OUTSIDE "All checks": essential ones the
 * install button does not already fix. A row the button installs (`install`)
 * would only repeat the button ("Install Claude Code" next to "✗ agent CLI
 * (claude) not found"), so it shows inside All checks only. */
export function stepProblems<T extends SetupCheck>(checks: readonly T[] | undefined): T[] {
  return (checks || []).filter((c) => isEssentialCheck(c) && !c.install);
}

/** Whether the phone extra should offer to install Tailscale rather than the QR: the
 * doctor's Tailscale row says it is missing (or broken). A payload without
 * the row (doctor unavailable) still offers the QR — Settings → Your phone is
 * the authority on whether it can be served. */
export function tailscaleMissing(status: SetupStatus | null | undefined): boolean {
  const ts = status?.tailscale;
  if (!ts) return false;
  return ts.status !== "ok";
}

/** Whether Tailscale is actually absent (the doctor's row says "not found"),
 * as opposed to installed but stopped, signed out or unreachable — which
 * `tailscaleMissing` also covers, and whose fix starts it rather than
 * installs it. */
export function tailscaleNotInstalled(status: SetupStatus | null | undefined): boolean {
  const ts = status?.tailscale;
  return !!ts && ts.status !== "ok" && /^not found/i.test(ts.detail || "");
}

/** Did the desktop app (or a link) ask for the Setup modal? `?setup=1` is
 * what the desktop sends after a first-launch engine install; `install` is
 * its older spelling. Strips the parameter so a reload doesn't ask again. */
export function consumeSetupIntent(
  loc: { search: string; pathname: string; hash: string } = window.location,
  hist: { replaceState(data: unknown, unused: string, url?: string): void } = window.history
): boolean {
  const params = new URLSearchParams(loc.search);
  const v = params.get("setup");
  if (v !== "1" && v !== "install") return false;
  params.delete("setup");
  const q = params.toString();
  try {
    hist.replaceState(null, "", loc.pathname + (q ? "?" + q : "") + loc.hash);
  } catch {
    /* a URL we can't rewrite still opened the dialog */
  }
  return true;
}
