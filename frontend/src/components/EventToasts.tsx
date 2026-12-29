/** E2 — transition notifications (port of section 25). Subscribes to the
 * client event bus and dedupes toasts per session+state (30s); every toast is
 * drawn by ui/Toast (SPEC §4.7), whose stack this component mounts — and it
 * routes lib/toast's calls there too (lib/toastLook), so the app has one toast
 * look. Things MindFlock did by itself raise no toast (SPEC §1.3 principle 6):
 * they are bell rows (lib/quietNews). The "● (n)" title badge and the favicon
 * dot are lib/titleBadge's — this component only mounts its hook and tells it
 * when an event changed what needs you. */

import { nameWithComputer } from "../lib/windowName";
import { useEffect } from "react";
import type { Instance, Person } from "../api/types";
import {
  patchInstance,
  queryClient,
  refreshInstances,
  refreshInstancesSoon,
  type EventEnvelope,
} from "../state/queries";
import { displayName, effectiveViewMode, useUi } from "../state/store";
import { fmtUsd } from "../lib/format";
import { clearStep, dropActivity, followAutopilot, forceActivity, stepInFlight, sweepSteps, takePushNoWord } from "../lib/stage";
import { pushNoWord, pushedTail } from "../lib/pushGuard";
import { deriveSessionState, notifyRuleFor, type SessionState } from "../lib/sessionState";
import { selectSession } from "../lib/sessionActions";
import { say, installToastLook, shipFailedToast, type LookOpts } from "../lib/toastLook";
import { answerToastId } from "../lib/answerToast";
import { quietToastFor } from "../lib/quietNews";
import { messageToastText, type MessageEventData } from "../lib/agentMessages";
import { runNote } from "../lib/runs";
import { openTeamRun } from "../lib/flockActions";
import { refreshRuns, ruleOn, runLookups } from "../state/runs";
import { UNATTENDED_RULE, unattendedNote, type UnattendedItem } from "../lib/unattended";
import { showGroup } from "../lib/showGroup";
import { PEER_NEWS_EVENTS, PEER_SCREEN, isPeerSender, noteSasChanged, peerEventNote } from "../lib/peer";
import {
  forgetPeerRow,
  installPeerRowMemory,
  peerBackToast,
  peerLinkDown,
  peerLinkUp,
  peerRowKey,
  peerSessionName,
  peerSessionNote,
  type PeerSessionEventData,
} from "../lib/peerSessions";
import { deviceEventNote, updateNote, updateToastWanted } from "../lib/fleet";
import {
  canOfferUpdate,
  doneToastWanted,
  updateEventNote,
  whatsNewCovers,
  type UpdateCheck,
} from "../lib/updates";
import {
  clearUpdateRestart,
  expectUpdateRestart,
  installUpdateRecovery,
  onUpdateDone,
  startUpdateHere,
} from "../lib/updateRestart";
import { openWhatsNew } from "./whatsNew/open";
import { RELEASES } from "../whatsNew/releases";
import { api } from "../api/client";
import { movedToast, moveWithAsk, placementApi, proposalToast } from "../lib/placement";
import type { Config } from "../api/types";
import { desktopNotify, installDesktopNotifyClicks, openNeedsYouAt } from "../lib/desktopNotify";
import { pushFailedNote } from "../lib/onboarding";
import { isPopoutWindow, poppedOut } from "../lib/popout";
import { toastRepeatsScreen } from "../lib/toastOnScreen";
import { reviveSession } from "../lib/revive";
import { lostKeyboardNote } from "../lib/presence";
import { refreshSetupTrust } from "./setup/SetupApproval";
import { installPresenceReporter } from "../lib/lookingPresence";
import { clearAttention, updateTitleBadge, useTitleBadge } from "../lib/titleBadge";

// The theme toggle (TopBar) redraws the favicon through here.
export { redrawFavicon } from "../lib/titleBadge";
import { openSettings } from "../lib/openSettings";
import { cleanupNoticeText, finishedOfferText, finishedStillClearing, type FinishedStatus } from "../lib/cleanup";
import { jobPastExpectedNote } from "../lib/jobExpectation";
import { longCommandNote } from "../lib/longCommandWords";
import { allowPath } from "../lib/codemapApi";
import { allowableBlock, baseName, redZoneEventFocus, type RedZoneEventData } from "../lib/mapEntry";
import { errMsg } from "../lib/format";
import { AUTO_CLOSED_EVENT, autoClosedToast, type AutoClosedData } from "../lib/autoClose";
import { sayMoveFailed } from "./devices/MoveToMenu";

function instances(): Instance[] {
  return queryClient.getQueryData<Instance[]>(["instances"]) || [];
}

/** The toast line for a session that came to need you: its rail slot and
 * name, then the state's own word — the one the chip and the bell use. */
export function attentionToast(name: string, ss: SessionState, snippet?: string | null): string {
  return name + ": " + ss.label + (snippet ? " — “" + snippet + "”" : "");
}

// Non-spammy toasts: at most one per session+state per 30s. The dedupe key is
// the raw title on purpose — renaming a session mid-storm must not reset its
// 30s window — while the message text names the session by displayName(), the
// same saved-name rule the bell, sidebar and panes use: a toast that says
// "untitled needs your input" about the tab you renamed to "rapisynth" makes
// the reader hunt for a session that doesn't appear to exist.
// The same key again, after its 30s, replaces its toast if still up.
const notifyAt = new Map<string, number>();
/** A failure toast's Open: the session it is about, in front (judge 4
 * daily 5: it opened a page that said nothing about it). Never "show its
 * card" while Needs you shows: Open means the session. */
export function openSession(title: string): void {
  selectSession(title, { open: true });
}

/** The one offer for finished work's folders: Clear it, the list one click
 * away (Settings → Disk cleanup), and once pressed, one line of progress
 * updated in place until it is done. Letting it go is the Not now. */
function sayFinishedOffer(d: Record<string, unknown>) {
  const { title, message } = finishedOfferText(d);
  const id = "finished-tidy";
  say(title, {
    id,
    message,
    duration: 30000,
    icon: "st-waiting",
    action: { label: "Clear it", onClick: () => void clearFinished(id) },
    link: { label: "See the list", onClick: () => openSettings("cleanup") },
  });
}

async function clearFinished(id: string) {
  try {
    await api("/api/cleanup/finished/clear", { json: {} });
  } catch (e) {
    say("Couldn't clear finished work: " + String((e as Error)?.message || e), { id });
    return;
  }
  for (let i = 0; i < 1800; i++) {
    let s: FinishedStatus | null = null;
    try {
      s = await api<FinishedStatus>("/api/cleanup/finished");
    } catch {
      s = null;
    }
    if (s?.line) say(s.line, { id, duration: finishedStillClearing(s) ? 60000 : 8000 });
    if (s && !finishedStillClearing(s)) return;
    await new Promise((r) => setTimeout(r, 2000));
  }
}

function notifyOnce(session: string, state: string, msg: string, opts?: LookOpts) {
  const key = session + "|" + state;
  const now = Date.now();
  if (now - (notifyAt.get(key) || 0) < 30000) return;
  notifyAt.set(key, now);
  say(msg, { ...opts, id: opts?.id || "ev:" + key });
}

/** A merged PR's toast: "<session> landed" over "PR #312 merged into main",
 * with the landed icon (a check on a line, never a bird — SPEC §3.1). The
 * number comes from the PR's URL, the base from the event. */
export function landedToast(name: string, url: string, base?: string): { title: string; message: string } {
  const num = /\/pull\/(\d+)/.exec(url || "")?.[1];
  return {
    title: name + " landed",
    message: (num ? "PR #" + num : "PR") + " merged" + (base ? " into " + base : ""),
  };
}

/** The session's tile is on screen in a focused window: a "needs you" toast
 * would only repeat its band and chip (lib/toastOnScreen). */
function repeatsScreen(title: string): boolean {
  const ui = useUi.getState();
  return toastRepeatsScreen(title, {
    focused: typeof document !== "undefined" && document.hasFocus(),
    view: ui.view,
    instances: instances(),
    layout: {
      hidden: ui.hidden,
      viewMode: effectiveViewMode(ui),
      mru: ui.mru,
      order: ui.order,
      poppedOut: poppedOut(),
      focused: ui.focused,
      urgent: ui.urgentOrder,
    },
  });
}

/** Whether this browser is the owner's (not a guest link): only the owner
 * may start an update. Unknown (config not loaded yet) reads as the owner,
 * like the rest of the page; the server refuses a guest anyway. */
function viewerIsOwner(): boolean {
  return !queryClient.getQueryData<Config>(["config"])?.guest;
}

/** The version whose "Updated" toast this browser already showed. */
const DONE_TOASTED_KEY = "mf_update_done_toasted";
function readDoneToasted(): string | null {
  try {
    return localStorage.getItem(DONE_TOASTED_KEY);
  } catch {
    return null;
  }
}
function writeDoneToasted(v: string): void {
  try {
    localStorage.setItem(DONE_TOASTED_KEY, v);
  } catch {
    /* storage unavailable: at worst a second page says it too */
  }
}

// The session's name as the rail shows it. It led with its rail slot
// ("[3] sitecheck-bot7") until judge 2 (N9): that number showed nowhere else
// in the app, so it read as part of the name. The bell and the OS
// notification say the name alone too.
function namedSlot(session: string): string {
  // With its computer when another computer has a session of that name.
  return nameWithComputer(session);
}

/** A question's words in a toast: one line, short. */
function clipSnippet(text: string, max = 120): string {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length > max ? t.slice(0, max - 1).trimEnd() + "…" : t;
}

/** A toast about something waiting on you (an ask, an agent that closed):
 * its click opens Needs you on that session's card, not the session (SPEC
 * §6.6; lib/desktopNotify openNeedsYouAt). */
function openCardFromToast(title: string) {
  openNeedsYouAt(title);
}

function instByTitle(title: string): Instance | null {
  return instances().find((i) => i.title === title) || null;
}

/** Open a session a peer just shared with me: its row once the list has it
 * (the event can beat the poll by a few seconds — ask now, then select). */
function openPeerShare(d: PeerSessionEventData): void {
  const pick = () => {
    const key = peerRowKey(d, instances());
    if (!instByTitle(key)) return false;
    selectSession(key);
    return true;
  };
  if (!pick()) void refreshInstances().then(pick);
}

/** Jump to a session's Map — where every red-zone event is explained — on
 * the file and the part the event is about (lib/mapEntry redZoneEventFocus).
 * A store-level event (no session) opens the repo-wide Red zones dialog. */
function openMap(env: EventEnvelope) {
  const session = env.session;
  if (!session || !instByTitle(session)) {
    useUi.getState().openDialogFor("red-zones");
    return;
  }
  useUi.getState().openMap(session, redZoneEventFocus(env.event, env.data as RedZoneEventData));
}

/** Allow the one file an "only here" zone blocked, from its toast — the
 * Map's Allow — and say how it went. */
async function allowFromToast(session: string, path: string) {
  try {
    await allowPath(session, path);
    refreshInstances();
    say("Allowed " + path + " for " + displayName(session), {
      onClick: () => useUi.getState().openMap(session, { path, section: "scope" }),
    });
  } catch (x) {
    say("Couldn't allow " + path + ": " + errMsg(x), {
      onClick: () => useUi.getState().openMap(session, { path, section: "scope" }),
      duration: 8000,
    });
  }
}

/** The toast line for a red-zone event, or null for an unknown event. */
export function redZoneToast(env: EventEnvelope, name: string): string | null {
  const d = (env.data || {}) as { detail?: string; what?: string; paths?: string[] };
  const detail = String(d.detail || "").trim();
  switch (env.event) {
    case "session.red_zone_blocked":
      return "⛔ " + name + " — " + (detail || "a zone blocked an edit");
    case "session.red_zone_breached":
      return (
        "⛔ Zone breached on " +
        name +
        " — " +
        (detail || (d.paths && d.paths.length ? d.paths.slice(0, 3).join(", ") : "a protected file changed"))
      );
    case "session.red_zone_tampered": {
      const what = d.what === "hooks" ? "its hooks" : d.what === "store" ? "the zone list" : "the guard file";
      return env.session
        ? "Red-zone guard tampered on " + name + " (" + what + " changed outside MindFlock)" + (detail ? " — " + detail : "")
        : "Red zones changed outside MindFlock (" + what + ")";
    }
    default:
      return null;
  }
}

/** Mounted by the main window only: a pop-out window (lib/popout.ts) hears
 * the same events, and a second set of toasts, OS notifications and title
 * badges would say everything twice. */
export function EventToasts() {
  // Every toast, in this window too, is drawn by the one stack.
  useEffect(() => installToastLook(), []);
  // The stack itself is drawn in the corner stack (App, components/corner).
  return isPopoutWindow() ? null : <MainWindowToasts />;
}

function MainWindowToasts() {
  useTitleBadge();

  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    const isReplay = (env: EventEnvelope) =>
      !!(typeof ev.isReplay === "function" && ev.isReplay(env));
    const unsubs: Array<() => void> = [];

    unsubs.push(
      ev.subscribe("session.activity_changed", (env) => {
        // Authoritative push — skip the 2-poll debounce. The row's state is
        // patched here and now; the full list refetch is gathered with the
        // other events of the burst (queries.refreshInstancesSoon).
        forceActivity(env.session, env.new || "idle");
        refreshInstancesSoon();
        updateTitleBadge();
        if (isReplay(env)) return;
        // The session state's word, behind the same Settings → Notifications
        // switch the run toasts check (the bell keeps the row regardless).
        const inst = instByTitle(env.session);
        if (env.new === "clarify" && inst) {
          const ss = deriveSessionState(inst, { activity: "clarify" });
          if (!ruleOn(notifyRuleFor(ss))) return;
          // The OS notification while the desktop app is in the background;
          // its click opens Needs you on the card, like the toast's.
          desktopNotify(env.event, { ...env.data, question: inst.asking?.text || "" }, env);
          // Its tile is in front of you: the band and chip say it already.
          if (repeatsScreen(env.session)) return;
          notifyOnce(env.session, "clarify", attentionToast(namedSlot(env.session), ss, inst.asking?.text || inst.last_turn), {
            icon: "st-asks",
            onClick: () => openCardFromToast(env.session),
          });
        } else if (env.new === "offline" && inst) {
          const ss = deriveSessionState(inst, { activity: "offline" });
          if (!ss.inBell || !ruleOn(notifyRuleFor(ss))) return;
          // Its tile shows "Agent closed" with Restart already.
          if (repeatsScreen(env.session)) return;
          notifyOnce(env.session, "offline", attentionToast(namedSlot(env.session), ss), {
            icon: "st-offline",
            onClick: () => openCardFromToast(env.session),
            action: { label: "Restart", onClick: () => void reviveSession(env.session) },
            duration: 8000,
          });
        }
      })
    );
    unsubs.push(
      // Its reply ended with a question in plain words (lib/ask.ts): the same
      // Question as a dialog, behind the same switch; the click opens Needs
      // you on its card. One per reply (the server says it once).
      ev.subscribe("session.question", (env) => {
        refreshInstancesSoon();
        updateTitleBadge();
        if (isReplay(env) || !env.session) return;
        const ss = deriveSessionState({ title: env.session, asking: { kind: "question", text: null, ts: 0, dialog_id: null, parsed: false, source: null } });
        if (!ruleOn(notifyRuleFor(ss))) return;
        desktopNotify(env.event, env.data, env);
        if (repeatsScreen(env.session)) return;
        const text = String(env.data?.text || "").trim();
        notifyOnce(env.session, "question", attentionToast(namedSlot(env.session), ss, text ? clipSnippet(text) : null), {
          icon: "st-asks",
          onClick: () => openCardFromToast(env.session),
          duration: 8000,
        });
      })
    );
    unsubs.push(
      ev.subscribe("session.setup_finished", (env) => {
        if (isReplay(env) || env.new === "ok") return;
        const ss = deriveSessionState({ title: env.session, setup: { state: "failed" } as Instance["setup"] });
        if (!ruleOn(notifyRuleFor(ss))) return;
        // The automatic preparation (deps, pin files) holds nothing: say why
        // it stopped and where its log is, not "prompts held".
        const d = (env.data || {}) as { hold?: boolean; error?: string };
        const tail =
          d.hold === false
            ? " — setup didn't finish" + (d.error ? ": " + d.error : "") + " · see log (session menu → Setup log)"
            : " — prompts held";
        notifyOnce(env.session, "setupfail", attentionToast(namedSlot(env.session), ss) + tail, {
          icon: "st-failed",
          onClick: () => openSession(env.session),
        });
      })
    );
    unsubs.push(
      ev.subscribe("session.setup_approval", (env) => {
        refreshSetupTrust();
        refreshInstances();
        if (isReplay(env) || env.new !== "waiting" || !env.session) return;
        const d = (env.data || {}) as { summary?: string };
        notifyOnce(env.session, "setupapproval", (d.summary || "A repository asks to run commands") + " — approve it on the session", {
          onClick: () => selectSession(env.session),
        });
      })
    );
    unsubs.push(
      ev.subscribe("session.check_finished", (env) => {
        if (isReplay(env) || env.new === "ok") return;
        const ss = deriveSessionState({ title: env.session, check: { state: "failed" } as Instance["check"] });
        if (!ruleOn(notifyRuleFor(ss))) return;
        notifyOnce(env.session, "checkfail", attentionToast(namedSlot(env.session), ss), {
          icon: "st-failed",
          onClick: () => openSession(env.session),
        });
      })
    );
    unsubs.push(
      // Presence (lib/presence): the rail dots and the pane's drive control
      // follow the push, not the next poll — and the person who just LOST the
      // keyboard to someone else is told so.
      ev.subscribe("session.presence_changed", () => refreshInstancesSoon()),
      ev.subscribe("session.driver_changed", (env) => {
        refreshInstances();
        if (isReplay(env)) return;
        const me = queryClient.getQueryData<Person>(["person"])?.id || "";
        const text = lostKeyboardNote(env, me, namedSlot(env.session));
        if (!text) return;
        notifyOnce(env.session, "driver", text, { onClick: () => selectSession(env.session) });
      })
    );
    unsubs.push(
      // The Push button's push failed for want of a sign-in or a git
      // identity: say so (the shell pane only shows git's wall of text) and
      // point at the fix — Setup's Connect GitHub step for those two.
      ev.subscribe("session.push_failed", (env) => {
        if (isReplay(env)) return;
        // The push is over: "pushing" leaves the header with this word.
        clearStep(env.session);
        refreshInstancesSoon();
        const n = pushFailedNote(namedSlot(env.session), env.data as Record<string, string>);
        notifyOnce(env.session, "pushfail", n.text, {
          onClick: () => (n.setup ? useUi.getState().openDialogFor("setup") : openSession(env.session)),
          duration: 10000,
        });
      })
    );
    unsubs.push(
      // A background job ran past the time it was expected to take (lib/
      // jobExpectation): said once per job; the click shows its session,
      // whose rail chip holds Stop and "Expected to take…".
      ev.subscribe("session.job_past_expected", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { job_id?: string; expect_s?: number };
        notifyOnce(env.session, "jobpast:" + String(d.job_id || ""), jobPastExpectedNote(namedSlot(env.session), Number(d.expect_s) || 0), {
          onClick: () => selectSession(env.session),
          duration: 8000,
        });
      })
    );
    unsubs.push(
      // A command an agent started has run long and still burns CPU or disk
      // (backend core/long_commands.py): said once per process; the click
      // shows its session, whose row chip and the bottom-right card hold
      // Stop it / Leave it.
      ev.subscribe("session.long_command", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { pid?: number; command?: string; elapsed_s?: number; cpu_pct?: number; io_mb_s?: number | null; blocked?: boolean };
        notifyOnce(env.session, "long:" + String(d.pid || ""), longCommandNote(namedSlot(env.session), d), {
          onClick: () => selectSession(env.session),
          duration: 10000,
        });
      })
    );
    unsubs.push(
      // Autopilot steps reached the UI only on the next 4s poll, so "pushing" could
      // be over before it appeared. Patch the cache from the socket instead — same
      // shape and same before-the-replay-guard reasoning as stage_changed below.
      ev.subscribe("session.autopilot_changed", (env) => {
        const d = (env.data || {}) as Record<string, unknown>;
        const depth = String(d.depth || "");
        patchInstance(env.session, {
          autopilot: depth
            ? {
                depth,
                state: String(env.new || d.state || "running"),
                step: String(d.step || ""),
                reason: String(d.reason || ""),
                note: String(d.note || ""),
                source: String(d.source || "session"),
                item: String(d.item || ""),
                skipped: Array.isArray(d.skipped) ? (d.skipped as string[]) : [],
              }
            : null,
        });
        if (isReplay(env)) return;
        // Follow the run to whatever it is doing (terminal on commit, the PR when
        // it opens). Shared with the per-poll reconcile in App.tsx via one guard,
        // so it happens exactly once per step whichever path notices first.
        followAutopilot(
          {
            title: env.session,
            autopilot: {
              depth: String(d.depth || ""),
              state: String(env.new || d.state || "running"),
              step: String(d.step || ""),
              reason: String(d.reason || ""),
              note: String(d.note || ""),
              url: String(d.url || ""),
              source: String(d.source || "session"),
              item: String(d.item || ""),
            },
          },
          { live: true }
        );
        if (String(env.new || "") === "halted")
          notifyOnce(
            env.session,
            "ftstop",
            // "halted" is a retired word (words table: Halted → Failed; judge 2 N9).
            shipFailedToast(namedSlot(env.session), String(d.reason || ""), !!d.note),
            // The answer's own toast ("Committed and pushed. Not done: …")
            // is this same failure: one toast, updated in place (judge 5
            // daily 4: it showed as two).
            { onClick: () => openSession(env.session), error: true, id: answerToastId(env.session) }
          );
      })
    );
    unsubs.push(
      ev.subscribe("session.stage_changed", (env) => {
        // Patch the cache BEFORE the replay guard: a replayed stage is still the
        // truth for the cache (only the toast must be suppressed). This is the
        // 0-round-trip half of the freshness fix — the socket is already open and
        // this subscriber already exists; the new stage was simply discarded
        // after toasting, leaving the UI to wait for its next 4s poll.
        if (env.new) patchInstance(env.session, { stage: String(env.new) as Instance["stage"] });
        if (isReplay(env)) return; // toast-only subscriber — skip stale history
        const title = env.session;
        if (env.new === "interrupt") {
          const ss = deriveSessionState({ title, stage: "interrupt", activity: "idle" }, { activity: "idle" });
          if (!ruleOn(notifyRuleFor(ss))) return;
          notifyOnce(title, "interrupt", attentionToast(namedSlot(title), ss), {
            icon: "st-failed",
            onClick: () => selectSession(title),
          });
        }
        // Both PR toasts moved to session.pr_state_changed below. The stage
        // ladder leaves and re-enters "pr" on every edit/commit/push cycle of a
        // PR that never moved, and notifyOnce only dedupes for 30s — so keying
        // them here re-toasted "PR merged or closed" and then "PR open" for the
        // rest of a review session.
      })
    );
    unsubs.push(
      ev.subscribe("session.pr_state_changed", (env) => {
        if (isReplay(env)) return;
        const title = env.session;
        const url = String((env.data as { url?: string } | undefined)?.url || "");
        if (env.new === "OPEN") {
          notifyOnce(title, "pr", "PR open for " + displayName(title), {
            onClick: () => {
              const inst = instByTitle(title);
              const href = inst?.pr_url || url;
              if (href) window.open(href, "_blank");
              else selectSession(title);
            },
          });
        } else if (env.old === "OPEN" && env.new === "MERGED") {
          const d = (env.data || {}) as { base?: string };
          const said = landedToast(displayName(title), instByTitle(title)?.pr_url || url, d.base);
          notifyOnce(title, "merged", said.title, {
            icon: "st-landed",
            message: said.message,
            onClick: () => selectSession(title),
          });
        } else if (env.old === "OPEN") {
          notifyOnce(title, "merged", displayName(title) + ": PR closed without merging", {
            onClick: () => selectSession(title),
          });
        }
      })
    );
    // Red zones: a block, a breach, or someone disarming the guard. The rail
    // chip reads the row summary, so refresh it now instead of on the next poll.
    for (const name of ["session.red_zone_blocked", "session.red_zone_breached", "session.red_zone_tampered"]) {
      unsubs.push(
        ev.subscribe(name, (env) => {
          refreshInstances();
          if (isReplay(env)) return;
          const msg = redZoneToast(env, env.session ? namedSlot(env.session) : "");
          if (!msg) return;
          // One file refused outside an "only here" zone: Allow it right
          // here; the rest of the toast still opens the Map on it.
          const allow = env.session && instByTitle(env.session) ? allowableBlock(env.event, env.data as RedZoneEventData) : null;
          notifyOnce(env.session || "*", name, msg, {
            icon: "st-failed",
            onClick: () => openMap(env),
            action: allow
              ? {
                  label: "Allow " + baseName(allow),
                  ariaLabel: "Allow " + allow + " for " + displayName(env.session) + " (outside its only-here zone)",
                  onClick: () => void allowFromToast(env.session, allow),
                }
              : undefined,
            duration: allow ? 10000 : name === "session.red_zone_blocked" ? 6000 : 9000,
          });
        })
      );
    }
    // Agent-to-agent messages (MindFlock MCP). Kept quiet on purpose: an
    // orchestrator fanning one instruction out to five workers is ONE toast,
    // not five — throttled per sender (30s, notifyOnce) — while each worker's
    // report is its own line (keyed per worker → parent pair), because "w3
    // reported: failed" is exactly the thing you'd otherwise miss. Never for a
    // replayed backlog: a reconnect must not re-announce old traffic.
    unsubs.push(
      ev.subscribe("session.message", (env) => {
        if (isReplay(env) || !env.session) return;
        const d = (env.data || {}) as MessageEventData;
        const from = String(d.from || "");
        // A person's message into your shared session: its peer.message twin
        // (below) already toasts it by person, not as "peer:Ben → peer-ben-…".
        if (isPeerSender(from)) return;
        const isResult = d.kind === "result";
        const line = messageToastText(env.session, d, displayName);
        // "": a message from outside the flock (its sender knows).
        if (!line) return;
        notifyOnce(
          isResult ? env.session : from || "*external",
          isResult ? "result:" + from : "message",
          line,
          {
            onClick: () => {
              if (instByTitle(env.session)) selectSession(env.session);
            },
            duration: isResult ? 8000 : 5000,
          }
        );
      })
    );
    // Ship lanes: a group that needs you, or has finished. At most ONE run
    // toast per 30s across every group (one notifyOnce key) — a group's lines
    // tend to finish together, and the bell keeps every row anyway. Same rule
    // switches as the bell; never for a replayed backlog; a line that merely
    // shipped is bell-only (its rule is off for push/desktop by default).
    for (const name of ["run.needs_you", "run.finished"]) {
      unsubs.push(
        ev.subscribe(name, (env) => {
          if (isReplay(env)) return;
          const n = runNote(env.event, env.data, runLookups);
          if (!n || !ruleOn(n.rule)) return;
          notifyOnce("*run", "run", n.text, {
            // A plan / the one PR: their click is on the lead's Team run tab.
            // Anything else that needs you waits in the bell; a finished
            // group is shown where it lives — its header on the rail, whose
            // ⋯ copies the summary, else its lead's Team run tab.
            onClick: () => {
              if (n.lead) openTeamRun(n.lead);
              else if (env.event === "run.needs_you")
                // A line's session, or the group's own row ("run:<id>") when
                // the escalation names no session.
                document.dispatchEvent(
                  new CustomEvent("mf-open-bell", {
                    detail: { title: String(env.data?.title || "") || (n.run ? "run:" + n.run : "") },
                  })
                );
              else showGroup(n.run);
            },
            duration: 8000,
          });
        })
      );
    }
    // A run that started by itself didn't succeed (backend core/unattended:
    // a schedule, a watched branch, a hook, the ticket pipeline — here or on
    // another of your devices). ONE toast per run, with the reason and the
    // fix; the click opens Decisions on it. The same switch as the push and
    // the bell ("A scheduled or automatic run didn't succeed"); never for a
    // replayed backlog (the bell keeps it). A cleared one refreshes the lists.
    unsubs.push(
      ev.subscribe("run.unattended_failed", (env) => {
        void refreshRuns();
        void refreshInstances();
        if (isReplay(env)) return;
        if (!ruleOn(UNATTENDED_RULE)) return;
        const d = (env.data || {}) as Partial<UnattendedItem>;
        const n = unattendedNote(d);
        if (!n) return;
        desktopNotify(env.event, env.data);
        notifyOnce("*unattended:" + String(d.key || ""), "failed", n.title + ": " + n.body, {
          onClick: () => useUi.getState().openDecisions(d.session ? { target: d.session } : {}),
          duration: 12000,
          error: true,
        });
      }),
      ev.subscribe("run.unattended_cleared", () => {
        void refreshRuns();
        void refreshInstances();
      })
    );
    // Your devices: someone asking to join is the one that needs you (the
    // click opens Settings → Your devices, where Approve is — after comparing the
    // code both screens show); a join is news; settings sync pausing itself
    // stops all syncing until it's answered there. Never for a replayed
    // backlog: a request from an hour ago has expired, and the bell keeps the
    // record.
    // The desktop app also raises an OS notification for the ones that need
    // you while it's minimized (lib/desktopNotify): a join request, someone
    // arriving on a peer link, an update (below, with the update toast).
    unsubs.push(installDesktopNotifyClicks());
    // Whether this window is being looked at, and at which session: the
    // phone push stays quiet while you are here (lib/lookingPresence).
    unsubs.push(installPresenceReporter());
    for (const name of ["device.join_requested", "device.joined", "device.pair_unfinished", "settings.sync_paused"]) {
      unsubs.push(
        ev.subscribe(name, (env) => {
          if (isReplay(env)) return;
          desktopNotify(env.event, env.data);
          const n = deviceEventNote(env.event, env.data);
          if (!n?.toast) return;
          notifyOnce("*device:" + String(env.data?.device || ""), name, n.toast, {
            onClick: () => openSettings("devices"),
            duration: 6000,
          });
        })
      );
    }
    // Another person (peer links): someone you invited arrived (compare the
    // safety number), unlinked you (your folder kept), re-paired with a new
    // safety number, left a message, or your relay moved; a joint task was proposed, answered or
    // ended, an agent proposes a contract change, the mirror moved or failed.
    // The click opens People.
    for (const name of PEER_NEWS_EVENTS) {
      unsubs.push(
        ev.subscribe(name, (env) => {
          // A new safety number is remembered even from a replay: the card's
          // "New safety number" callout reads it.
          if (name === "peer.state" && env.data?.sas_changed)
            noteSasChanged(String(env.data?.link_id || ""), String(env.data?.sas || ""));
          if (isReplay(env)) return;
          desktopNotify(env.event, env.data);
          const n = peerEventNote(env.event, env.data);
          if (!n?.toast) return;
          notifyOnce("*peer:" + String(env.data?.link_id || ""), name, n.toast, {
            onClick: () => openSettings(PEER_SCREEN),
            duration: 7000,
          });
        })
      );
    }
    // Sessions shared over a peer link (lib/peerSessions). A peer's share is a
    // toast whose click opens its row; mine and every withdrawal are quiet
    // bell rows (NotificationsBell) — a withdrawn row just leaves the rail,
    // never with an error. Their rows are kept a minute, greyed, while their
    // link is down (the memory below rides the instances cache), and their
    // return says so when they had sessions here.
    const peerRows = installPeerRowMemory(queryClient);
    unsubs.push(peerRows.stop);
    unsubs.push(
      ev.subscribe("peer.state", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as PeerSessionEventData;
        const link = String(d.link_id || "");
        if (d.connected === false) {
          peerLinkDown(link);
          peerRows.apply();
          return;
        }
        if (!d.connected || !peerLinkUp(link)) return;
        void refreshInstances();
        notifyOnce("*peer:" + link, "peer.back", peerBackToast(String(d.peer_name || "")), {
          onClick: () => {
            const row = instances().find((i) => (i as { peer_link?: string }).peer_link === link);
            if (row) selectSession(row.title);
          },
          duration: 6000,
        });
      })
    );
    for (const name of ["peer.session_shared", "peer.session_unshared"]) {
      unsubs.push(
        ev.subscribe(name, (env) => {
          if (isReplay(env)) return;
          const d = (env.data || {}) as PeerSessionEventData;
          const link = String(d.link_id || "");
          if (d.theirs) {
            // Theirs changed: the list catches up now, not at the next poll;
            // a withdrawn one is never remembered across a drop.
            if (name === "peer.session_unshared") forgetPeerRow(link, String(d.title || ""));
            void refreshInstances();
          }
          const rows = instances();
          const n = peerSessionNote(name, d, {
            name: d.theirs ? peerSessionName(d, rows) : displayName(String(d.title || "")),
            rowKey: d.theirs ? peerRowKey(d, rows) : "",
          });
          if (!n?.toast) return;
          notifyOnce("*peer-share:" + link + ":" + String(d.title || ""), name, n.toast, {
            onClick: () => openPeerShare(d),
            duration: 8000,
          });
        })
      );
    }
    // A newer release: one toast per answer, never for a replayed backlog —
    // the bell keeps the record. When this device is behind and its owner is
    // looking, the toast's Update installs it right here (lib/updateRestart
    // startUpdateHere); other devices behind keep the "N of your devices are
    // behind" pointer at Settings → Your devices. In the desktop app the
    // shell's own update toast covers this device where the shell drives
    // (a packaged app): only when the server says no shell manages this
    // engine (a dev engine) does the in-app toast offer it. The desktop app
    // also gets an OS notification while the window isn't focused, which the
    // shell shows at most once per release (electron/main.js).
    unsubs.push(
      ev.subscribe("update.available", (env) => {
        if (isReplay(env)) return;
        const desktop = !!(window as unknown as { mfengine?: unknown }).mfengine;
        if (desktop) desktopNotify(env.event, env.data);
        const n = updateNote(env.data);
        if (!n) return;
        const offer = canOfferUpdate(env.data, viewerIsOwner()) && n.screen === "advanced";
        const show = () => {
          const latest = String(env.data?.latest || "");
          notifyOnce(
            "*update:" + latest,
            "update.available",
            offer ? n.text : viewerIsOwner() ? n.toast : n.text,
            offer
              ? { action: { label: "Update", onClick: () => void startUpdateHere(latest) }, duration: 10000 }
              : viewerIsOwner()
                ? { onClick: () => openSettings(n.screen), duration: 8000 }
                : { duration: 8000 }
          );
        };
        if (updateToastWanted(env.data, desktop)) return show();
        // The desktop app, only this device behind: is the shell driving?
        api<UpdateCheck>("/api/update/check")
          .then((c) => {
            if (c?.managed_by_shell === false) show();
          })
          .catch(() => {});
      })
    );
    // Leftover worktrees worth reclaiming (backend core/worktree_gc_driver,
    // "Ask me" mode): said once by the server; live only, never on a replay.
    // A click opens Settings → Disk cleanup, where the person decides.
    // MindFlock restarting one of its own helpers to free memory (backend
    // core/self_watch) is housekeeping: a bell row, no toast (lib/quietNews).
    unsubs.push(
      ev.subscribe("system.cleanup_available", (env) => {
        if (isReplay(env)) return;
        // Finished work from before this version (core/finished_tidy_driver):
        // once, quietly; Clear it runs in the background with one line.
        if ((env.data as { kind?: string } | undefined)?.kind === "finished") {
          sayFinishedOffer(env.data as Record<string, unknown>);
          return;
        }
        notifyOnce("*cleanup", "system.cleanup_available", cleanupNoticeText(env.data), {
          action: { label: "Review", onClick: () => openSettings("cleanup") },
          duration: 12000,
        });
      })
    );
    // Placement (docs/placement.md): a move done (with Move it back), a move
    // proposed for an overloaded machine (one click), and a move that failed
    // and rolled back (the session is still here, untouched). Live only. A
    // move MindFlock made by itself — and every step it took for memory —
    // raises no toast: the bell has it (lib/quietNews quietToastFor).
    unsubs.push(
      ev.subscribe("placement.moved", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { id?: string; title?: string; device?: string; auto?: boolean; reason?: string };
        if (quietToastFor(env.event, d)) return;
        const n = movedToast(d);
        say(n, {
          duration: 15000,
          action: d.id
            ? {
                label: "Move it back",
                onClick: () =>
                  void moveWithAsk(
                    (ok) => placementApi.undo(String(d.id), ok),
                    "Moving it back…",
                    "Couldn't move it back: "
                  ),
              }
            : undefined,
        });
      })
    );
    // A move the person asked for failed (core/move_wait): what went wrong,
    // Try again, and that computer in Settings — once per failure.
    unsubs.push(
      ev.subscribe("placement.move_failed", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { title?: string; device?: string; label?: string; error?: string };
        sayMoveFailed({ title: String(d.title || ""), device: String(d.device || ""), label: d.label, error: d.error });
      })
    );
    unsubs.push(
      ev.subscribe("placement.move_proposed", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { id?: string; title?: string; label?: string; device?: string; reason?: string };
        if (!d.id || quietToastFor(env.event, d)) return;
        notifyOnce(String(d.title || ""), "placement.move_proposed", proposalToast(d), {
          duration: 30000,
          action: {
            label: "Move it",
            onClick: () =>
              void moveWithAsk(
                (ok) => placementApi.accept(String(d.id), ok),
                "Moving " + (d.title || "it") + "…",
                "Couldn't move it: "
              ),
          },
        });
      })
    );
    unsubs.push(
      ev.subscribe("placement.decision", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { kind?: string; session?: string; reason?: string; auto?: boolean };
        if (d.kind !== "move.rolled_back" || quietToastFor(env.event, d)) return;
        // A move the person asked for says it again with Try again
        // (placement.move_failed, a moment later): that toast takes this
        // one's place rather than standing beside it.
        say("Move of " + (d.session || "a session") + " didn't finish — it is still here, untouched. " + (d.reason || ""), {
          id: "move-failed:" + (d.session || ""),
          duration: 12000,
          error: true,
        });
      })
    );
    // The install and its outcome (backend core/update_watch): one quiet
    // toast each, live only — except "Updated", which the page that reloaded
    // onto the new version sees as a replay and still says once. The bell
    // keeps done and failed (in the desktop app, where its shell drives, the
    // shell says "Updated" itself). An install under way makes the restart
    // expected: the connection card stays calm and the window reloads onto
    // the new build by itself (lib/updateRestart).
    unsubs.push(installUpdateRecovery(ev));
    unsubs.push(
      ev.subscribe("update.installing", (env) => {
        const d = env.data || {};
        expectUpdateRestart(String(d.version || ""), (env.ts || Date.now() / 1000) * 1000);
        if (isReplay(env)) return;
        const n = updateEventNote(env.event, d);
        if (n) say(n.toast, { duration: 4000 });
      })
    );
    unsubs.push(
      ev.subscribe("update.failed", (env) => {
        clearUpdateRestart();
        if (isReplay(env)) return;
        const n = updateEventNote(env.event, env.data);
        if (n)
          say(n.toast, {
            error: true,
            ...(viewerIsOwner() ? { onClick: () => openSettings("advanced") } : {}),
          });
      })
    );
    unsubs.push(
      ev.subscribe("update.done", (env) => {
        const live = !isReplay(env);
        if (onUpdateDone(live)) return; // reloading: the new page says it
        const d = env.data || {};
        const n = updateEventNote(env.event, d);
        if (!n) return;
        const seen = readDoneToasted();
        if (!doneToastWanted({ version: n.version, replay: !live, ts: env.ts || 0, nowS: Date.now() / 1000, seen }))
          return;
        const sayDone = () => {
          writeDoneToasted(n.version);
          const news = whatsNewCovers(RELEASES, n.version, String(d.from_version || ""));
          say(n.toast, news ? { action: { label: "What's new", onClick: openWhatsNew } } : { duration: 4000 });
        };
        // In the desktop app the shell says "Updated" itself after an update
        // it drove (managed_by_shell: true); the bell row is enough then.
        if (!(window as unknown as { mfengine?: unknown }).mfengine) return sayDone();
        api<UpdateCheck>("/api/update/check")
          .then((c) => {
            if (c?.managed_by_shell !== true) sayDone();
          })
          .catch(sayDone);
      })
    );
    unsubs.push(
      // Finished workers closed by themselves (lib/autoClose): one toast per
      // parent per pass, with Undo. Never for a replayed backlog — a
      // reconnect must not offer to undo old closes.
      ev.subscribe(AUTO_CLOSED_EVENT, (env) => {
        if (isReplay(env)) return;
        autoClosedToast((env.data || {}) as AutoClosedData);
        refreshInstances();
      })
    );
    // One model ran out while the plan has room (backend
    // core/model_downshift) and MindFlock switched the session down a model:
    // housekeeping, so a bell row and no toast (lib/quietNews).
    unsubs.push(
      ev.subscribe("session.deleted", (env) => {
        dropActivity(env.session);
        clearAttention(env.session);
      })
    );
    unsubs.push(
      ev.subscribe("session.budget_exceeded", (env) => {
        if (isReplay(env)) return;
        const d = (env.data || {}) as { cost?: number; budget?: number };
        notifyOnce(
          env.session,
          "budget",
          namedSlot(env.session) + " exceeded its budget (" + fmtUsd(d.cost || 0) + " of " + fmtUsd(d.budget || 0) + ")",
          { onClick: () => selectSession(env.session), duration: 8000 }
        );
      })
    );
    unsubs.push(
      // The branch reached origin: "pushing" ends here, whatever the stage
      // reads (with uncommitted files it never reads "pushed", and the word
      // stood for two minutes). The pressed Push gets its answer in words.
      ev.subscribe("session.pushed", (env) => {
        if (isReplay(env)) return;
        const mine = stepInFlight(env.session) === "push";
        clearStep(env.session);
        refreshInstancesSoon();
        if (mine) say("Pushed " + namedSlot(env.session) + pushedTail(instances().find((i) => i.title === env.session)));
      })
    );
    // A push that never reported back ends with a plain line, not silently.
    const sweep = setInterval(() => {
      sweepSteps();
      for (const t of takePushNoWord()) {
        refreshInstancesSoon();
        say(pushNoWord(namedSlot(t)), { duration: 10000, onClick: () => openSession(t) });
      }
    }, 5000);
    unsubs.push(() => clearInterval(sweep));
    return () => unsubs.forEach((u) => u());
  }, []);

  return null;
}
