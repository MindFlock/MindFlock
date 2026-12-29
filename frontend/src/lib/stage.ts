/** Workflow stage + live-activity chips and the guided next-step action
 * (port of app.js section 4). Shared by sidebar rows and pane headers. */

import { PUSH_WAIT_MS } from "./pushGuard";
import type { Instance } from "../api/types";
import { queryClient } from "../state/queries";
import type { Config } from "../api/types";
import { copyText } from "./clipboard";
import { confirmPop } from "./errorPop";
import { answerToastId } from "./answerToast";
import { toast } from "./toast";
import { waitWord } from "../words";
import {
  PR_FALLBACK_HINT,
  commitSession,
  offerUrl,
  hasPrSupport,
  makePrSession,
  mergeSession,
  pushSession,
  resetStage,
} from "./sessionActions";
import {
  LANE_DESC,
  LANE_SHORT,
  askFirstApplies,
  laneChoice,
  type Lane,
} from "./laneActions";
import { ROUTE_LABEL, autopilotChipTitle, mergeBlockerLabel } from "./autopilot";
import { useUi } from "../state/store";
import { openBehaviors } from "./behaviorsFocus";
import { deriveSessionState, isPausedRouteChip, REASON_LABEL, SLEEPING_LABEL, STATE_LABEL, verifyOf, type SessionState } from "./sessionState";
import type { SessionVerify, TestPlan, TestPlansResponse } from "../api/types";
import { verifyWords } from "./behaviors";
import type { SessionMenuModel } from "./sessionMenu";
import { planForSession, planVerdict } from "../components/dialogs/verify";

/** The ship stage's chip words. Sentence case, like the session state's
 * ("Working", "Question") they sit in the same chip slot as, and a verdict
 * mark goes AFTER the word ("Pre-commit ✗", "Checks ✓") everywhere. */
const STAGE_META: Record<string, { label: string }> = {
  provisioning: { label: "Provisioning" },
  agent: { label: "Agent" },
  precommit: { label: "Pre-commit" },
  interrupt: { label: "Pre-commit failed" },
  committed: { label: "Committed" },
  pushed: { label: "Pushed" },
  pr: { label: "PR open" },
  // F4: the server never emits "merged" (a merged PR moves the stage off
  // "pr"); kept as a harmless defensive default.
  merged: { label: "Complete" },
};

export function stageMeta(stage: string) {
  return STAGE_META[stage] || STAGE_META.agent;
}

// --- "Back to idle": restarting the guided cycle on a finished branch --------
// The workflow stage is git-derived, so it returns to "agent" on its own the
// moment the tree goes dirty. The gap is the CLEAN-tree window — committed,
// pushed, pr — where git says the branch is done and the header therefore
// insists on Push / Make PR / Merge, with no way to say "I opened the PR and I'm
// still working on this branch". The reset pin says exactly that.
//
// THE AUTHORITY IS THE SERVER: `inst.stage_reset`
// (backend/web/core/stage_reset.py). It has to be, for the two reasons a
// browser-local pin could not cover — it must survive a reload, and the sidebar,
// the pane header and /m must not disagree about it. The server releases it as
// soon as the worktree moves (a new commit, or a dirty tree).
//
// The map below is only an OPTIMISTIC ECHO for the gap between pressing the
// button and the row that confirms it (one round trip, or up to a poll if that
// request is lost). It expires on its own, so a failed POST degrades to "the
// button did nothing" rather than to a pin no server agrees with.
const echo = new Map<string, number>();
const ECHO_TTL_MS = 20_000;

function echoing(title?: string): boolean {
  if (!title) return false;
  const at = echo.get(title);
  if (at === undefined) return false;
  if (Date.now() - at > ECHO_TTL_MS) {
    echo.delete(title);
    return false;
  }
  return true;
}

export function markLoopReset(title: string) {
  if (title) echo.set(title, Date.now());
}

export function clearLoopReset(title: string) {
  echo.delete(title);
}

/** Per-poll reconcile: drop the local echo once the server's row carries the pin
 * itself (or once the echo has aged out), so exactly one of the two is ever in
 * play and the server's release is never overridden by a stale echo. */
export function reconcileLoopReset(inst: Instance) {
  if (!inst.title) return;
  if (inst.stage_reset) echo.delete(inst.title);
  else echoing(inst.title); // TTL sweep
}

/** True when this session's guided ladder is pinned back to its start. */
export function isStageReset(inst: Partial<Instance>): boolean {
  return !!inst.stage_reset || echoing(inst.title);
}

/** The guided stage to render: "agent" while the reset pin holds, otherwise the
 * real git-derived stage. */
function guidedStage(inst: Partial<Instance>): string {
  if (isStageReset(inst)) return "agent";
  return inst.stage || "agent";
}

/** Stages a reset can act on: git considers the branch finished, so the ladder
 * has somewhere to be put back FROM. */
const RESETTABLE = new Set(["committed", "pushed", "pr"]);

/** What the header is currently asking for at each finished stage — named in the
 * tooltip, because "back to idle" only means something against the ask it
 * silences. */
const RESET_ASK: Record<string, string> = {
  committed: "push",
  pushed: "open a PR",
  pr: "merge",
};

/** The ↺ control beside the guided button: put this window back to idle.
 *
 * A ONE-SHOT ACTION, deliberately not a toggle like ⏩ beside it. "Back to idle"
 * is something you do to a window, not a mode the window is in — once the header
 * has stopped asking you to finish a cycle you consider finished, there is
 * nothing left to turn off, and a control that lingered in an ON state would
 * assert otherwise. So it does its job and leaves; the pin it set expires on its
 * own the moment you commit again.
 *
 * Shown only where the ladder has somewhere to be put back FROM — a clean branch
 * git considers finished, not already pinned. Returns null everywhere else. */
export function resetStep(inst: Partial<Instance>): NextStep | null {
  const title = inst.title;
  const caps = queryClient.getQueryData<Config>(["config"])?.caps;
  if (caps && !caps.git) return null;
  if (inst.general) return null; // no repo: no ladder to reset
  if (!title || inst.status === "loading" || inst.status === "paused") return null;
  if (inst.workspace_missing) return null;
  if (isStageReset(inst)) return null; // done — the ladder is back at its start
  const stage = inst.stage || "agent";
  if (!RESETTABLE.has(stage)) return null;
  return {
    label: "↺",
    title:
      "Back to idle — restart the guided cycle on this branch.\n" +
      "Nothing is undone: the commits stay, an open PR stays open. The header\n" +
      "just stops asking you to " +
      (RESET_ASK[stage] || "finish up") +
      " so you can keep working here.\n" +
      "It clears itself the moment you commit again.",
    run: () => resetStage(title),
  };
}

// --- Live agent activity ------------------------------------------------------
// The 2-poll debounce moved to lib/sessionState.ts (it is the input every
// session state reads); re-exported here so the ship ladder's callers keep
// their import.
export { noteActivity, forceActivity, dropActivity, effectiveActivity } from "./sessionState";

// --- The one persistent chip -------------------------------------------------

export interface ChipState {
  label: string;
  cls: string;
  title: string;
}

/** The CSS class a session state paints its chip with. The class names are
 * the old activity words (Pane.tsx keys its reduce-motion cover on
 * `s-running`); the colour comes from the tone class beside it. */
const STATE_CLS: Record<SessionState["state"], string> = {
  starting: "s-provisioning",
  working: "s-running",
  needs_you: "s-clarify",
  idle: "s-idle",
  limit: "s-limit",
  offline: "s-offline",
};

/** The chip for a derived session state alone — no git stage. */
export function stateChip(ss: SessionState): ChipState {
  let cls = STATE_CLS[ss.state];
  if (ss.label === "Paused") cls = "s-paused";
  else if (ss.label === SLEEPING_LABEL) cls = "s-sleeping";
  else if (ss.label === "Missing") cls = "s-missing";
  // A flight's chip carries the step's title, which can be long: it gets a
  // width cap and an ellipsis (SidebarRow.css), the full words in its title.
  if (ss.reason === "flight_you" || ss.reason === "flight_paused" || isPausedRouteChip(ss)) cls += " chip-flight";
  // An end state's own shape leads its words (■ Stopped by you, ◌ Can't
  // confirm it finished): it reads without colour, on the rail and the
  // grid header alike. `ss.label` stays the plain word for the bell/voice.
  if (ss.end) cls += " chip-end-" + ss.end;
  const label = ss.glyph ? ss.glyph + " " + ss.label : ss.label;
  return { label, cls: cls + " tone-" + ss.tone, title: ss.hint || ss.label };
}

/** The pill for a live agent state, on its own — no session, no stage.
 *
 * Split out of `chipState` so a window that has an AGENT but is not a session
 * (the Assistant) is painted from the same words with the same class and the
 * same tooltip as a session's row: both read `deriveSessionState`. */
export function activityChip(act: string): ChipState {
  return stateChip(deriveSessionState({ title: "", activity: act }, { activity: act }));
}

/** The one persistent chip: the session state (lib/sessionState) while the
 * agent is starting, working, waiting on you, limited or offline; the ship
 * stage (committed / pushed / PR open / pre-commit) while it sits idle on a
 * finished branch. Pass the row's already-derived `ss` so the dot beside the
 * chip is painted from the SAME object. */
export function chipState(inst: Partial<Instance>, ss: SessionState = deriveSessionState(inst)): ChipState {
  if (ss.state !== "idle" || ss.label !== STATE_LABEL.idle) return stateChip(ss);
  const stage = guidedStage(inst);
  if (stage === "agent" || stage === "interrupt") return stateChip(ss);
  const m = stageMeta(stage);
  // "Committed" is no chip word (lib/stateWords' table): a finished branch
  // that waits on a look reads "Ready to check" (above, from its check card),
  // anything else plain "Idle" — the stage stays in the tooltip.
  if (stage === "committed") {
    const c = stateChip(ss);
    return { ...c, title: m.label + " — " + c.title };
  }
  return { label: m.label, cls: "s-" + stage, title: ss.uncommitted && ss.hint ? ss.hint : m.label };
}

/** O3 verification-gate chip descriptor (second, smaller chip) or null. */
export function checkChip(
  inst: Partial<Instance>
): { label: string; cls: string; title: string } | null {
  const c = inst.check;
  if (!c || !c.state) return null;
  const cmd = String((c as { command?: string }).command || "");
  if (c.state === "running")
    return { label: "Checks…", cls: "s-provisioning", title: "Checks running: " + cmd };
  if (c.state === "approval")
    return {
      label: "Checks: approve?",
      cls: "s-idle",
      title: "Not run yet: approve the repository's check command first (" + cmd + ")",
    };
  if (c.state === "failed" && c.declined)
    return {
      label: "Checks declined",
      cls: "s-idle",
      title: "You declined the repository's check command (" + cmd + ") — push is gated (or push anyway)",
    };
  if (c.state === "failed") {
    const rc = (c as { rc?: number | null }).rc;
    return {
      label: "Checks failed",
      cls: "s-interrupt",
      title:
        "Checks failed (exit " + (rc == null ? "?" : rc) + ") — push is gated until they pass (or push anyway)",
    };
  }
  if (c.state === "ok") {
    return (c as { stale?: boolean }).stale
      ? {
          label: "Checks stale",
          cls: "s-idle",
          title: "Checks passed for an older commit — a fresh run starts after the next commit",
        }
      : { label: "Checks pass", cls: "s-committed", title: "Checks passed for this commit" };
  }
  return null;
}

// --- Guided next step ---------------------------------------------------------

// A *runnable* example, not a `<url>` placeholder: the copied line only needs
// owner/repo swapped. SSH is spelled out first because MindFlock never touches
// your remote — it pushes with plain `git push` over whatever you configure —
// and an SSH-only contributor should see her own setup treated as normal.
export const NO_ORIGIN_CMD = "git remote add origin git@github.com:owner/repo.git";
/** HTTPS is exactly as good; shown in the tooltip so neither reads as "the
 * supported one". */
export const NO_ORIGIN_ALT = "git remote add origin https://github.com/owner/repo.git";

export interface NextStep {
  label: string;
  run: () => void;
  hint?: boolean;
  title?: string;
  /** Rendered unclickable. Used when we KNOW the action would be refused — a merge
   * whose PR has conflicts, a failing required check, or a missing review. Offering
   * a button that cannot work is worse than showing why it cannot. */
  disabled?: boolean;
  /** Rendered as an ON toggle (filled rather than outlined). Used by the ⏩
   * fast-track control while a chain is armed, so the button you pressed stays
   * visible, visibly on, and clickable to turn back off. */
  active?: boolean;
  /** Ends in the browser (GitHub): drawn with the external glyph after the
   * label. */
  external?: boolean;
}

/* --- Live step indicator ----------------------------------------------------
 * What the top of a window says while work is actually happening.
 *
 * The header used to fill the primary button's slot with a DISABLED grey pill
 * whenever `nextStep()` returned null — so the single busiest moment in the
 * workflow (pre-commit hooks running) rendered as dead greyed-out text reading
 * "pre-commit". This replaces it with a small indicator that reads as active,
 * names the step, and — when a chain is armed — says what it is waiting on
 * (where it is heading is its route's to say).
 */

export type StepTone = "work" | "blocked" | "ok" | "quiet";

export interface LiveStep {
  label: string;
  tone: StepTone;
  title: string;
  /** Click opens the PR (only set when there is one to open). */
  href?: string;
}

/** Verbs that are in flight but have no stage of their own.
 *
 * Push, make-PR and merge all type a command / call a route and return; the stage
 * only moves once the RESULT is observable (origin matches, a PR exists). Between
 * the click and that flip the header would otherwise still show the previous
 * step, which is what made people press Push twice. Same self-clearing pattern as
 * `reconcileLoopReset`: the entry dies when the stage moves past it or on TTL. */
const inflight = new Map<string, { verb: "push" | "pr" | "merge"; at: number }>();
const INFLIGHT_TTL_MS = 120_000;
/** A push is typed into the session's shell and watched by the server,
 * which says "pushed" or "push failed" (up to 180 s): its marker waits for
 * that word (EventToasts ends it), and past this limit it ends with a
 * plain line instead of silently (lib/pushGuard PUSH_WAIT_MS). */
const PUSH_TTL_MS = PUSH_WAIT_MS;
const noWord = new Set<string>();

/** Sessions whose push marker ran out with no word from the server, taken
 * once: the caller says so (EventToasts' sweep). */
export function takePushNoWord(): string[] {
  const out = [...noWord];
  noWord.clear();
  return out;
}

/** Whether `title` has a step in flight (a push, a PR, a merge). */
export function stepInFlight(title: string): "push" | "pr" | "merge" | null {
  return inflight.get(title)?.verb || null;
}

/** End every push marker that is past its limit; the titles are then in
 * `takePushNoWord`. Called on a timer, so a header nobody redraws ends too. */
export function sweepSteps(now: number = Date.now()): void {
  for (const [title, rec] of inflight) {
    if (now - rec.at <= (rec.verb === "push" ? PUSH_TTL_MS : INFLIGHT_TTL_MS)) continue;
    inflight.delete(title);
    if (rec.verb === "push") noWord.add(title);
  }
}

export function markStep(title: string, verb: "push" | "pr" | "merge") {
  if (title) inflight.set(title, { verb, at: Date.now() });
}

export function clearStep(title: string) {
  inflight.delete(title);
}

function inflightVerb(inst: Partial<Instance>): "push" | "pr" | "merge" | null {
  const title = inst.title;
  if (!title) return null;
  const rec = inflight.get(title);
  if (!rec) return null;
  if (Date.now() - rec.at > (rec.verb === "push" ? PUSH_TTL_MS : INFLIGHT_TTL_MS)) {
    inflight.delete(title);
    if (rec.verb === "push") noWord.add(title);
    return null;
  }
  // The stage has caught up — the verb is done.
  const stage = inst.stage || "";
  if (
    (rec.verb === "push" && (stage === "pushed" || stage === "pr")) ||
    (rec.verb === "pr" && stage === "pr") ||
    (rec.verb === "merge" && stage !== "pr")
  ) {
    inflight.delete(title);
    return null;
  }
  return rec.verb;
}

/** The current step for a session, or null when nothing is happening. */
export function liveStep(inst: Partial<Instance>): LiveStep | null {
  const stage = guidedStage(inst);

  if (inst.workspace_missing)
    return { label: "workspace gone", tone: "blocked", title: "The workspace directory no longer exists." };
  if (inst.status === "paused")
    return { label: "paused", tone: "quiet", title: "Session paused — resume it to continue." };

  // Worktree setup outranks everything: queued prompts are HELD while it runs,
  // and the autopilot refuses to act at all, so it must be visible.
  const setup = inst.setup;
  // The repository's own setup commands are new or changed: nothing of them
  // ran, and queued prompts wait for a person (core/setup_trust.py). The
  // card on the pane holds the text and the buttons.
  if (setup?.state === "approval" || inst.approval?.id)
    return {
      // The one word of a session held back until you answer (words.json
      // waits.approval: the row, the tile and the phone say it too).
      label: waitWord("approval").toLowerCase(),
      tone: "blocked",
      title: "MindFlock held something back here and asks you: read what would run and answer its card in Needs you.",
    };
  if (setup?.state === "declined")
    return {
      label: "setup not run",
      tone: "quiet",
      title: "You declined the repository's setup commands, so they didn't run. Prompts are not held.",
    };
  // The automatic preparation (deps, pin files) holds nothing: the agent works
  // beside it, so it is said, not escalated.
  if (setup && setup.hold === false) {
    if (setup.state === "running")
      return {
        label: "preparing",
        tone: "work",
        title:
          "Preparing the worktree in the background (dependencies, pin files). The agent can already read code; " +
          "tests and builds wait for it.",
      };
    if (setup.state === "failed")
      return {
        label: "setup didn't finish",
        tone: "blocked",
        title:
          "Setup didn't finish" +
          (setup.error ? ": " + setup.error : "") +
          " · see the log (" +
          (setup.log || ".mindflock_setup.log") +
          ", or Setup log in the session menu). Prompts are not held.",
      };
  }
  if (setup?.state === "running")
    return { label: "setting up", tone: "work", title: "Running the workspace setup commands." };
  if (setup?.state === "failed")
    return {
      label: "setup failed",
      tone: "blocked",
      title:
        "Workspace setup failed" +
        (setup.failed_step ? " at " + setup.failed_step : "") +
        ". Queued prompts are held until it succeeds.",
    };

  if (stage === "provisioning")
    return { label: "provisioning", tone: "work", title: "Creating the workspace." };
  if (stage === "precommit")
    return { label: "pre-commit", tone: "work", title: "Running the pre-commit hooks." };
  if (stage === "interrupt")
    return {
      label: "pre-commit failed",
      tone: "blocked",
      title:
        "A pre-commit hook blocked the commit" +
        (inst.failed_step ? " at " + inst.failed_step : "") +
        ".",
    };

  const verb = inflightVerb(inst);
  if (verb === "push") return { label: "pushing", tone: "work", title: "Pushing the branch to origin." };
  if (verb === "pr") return { label: "opening PR", tone: "work", title: "Opening the pull request." };
  if (verb === "merge") return { label: "merging", tone: "work", title: "Merging the pull request." };

  // Verification checks run while the stage still reads "committed", and the push
  // route soft-rejects a push until they pass — so say so before Push is pressed.
  const check = inst.check;
  if (check?.state === "running")
    return { label: "checks", tone: "work", title: "Running the verification check." };
  if (check?.state === "approval")
    return {
      label: waitWord("approval").toLowerCase(),
      tone: "blocked",
      title:
        "The repository's check command is new or changed and hasn't run: read it and answer its card in " +
        "Needs you. Push stays gated until it passes.",
    };
  if (check?.state === "failed" && check.declined)
    return {
      label: "checks declined",
      tone: "quiet",
      title: "You declined the repository's check command, so it didn't run. Push stays gated (or push anyway).",
    };
  if (check?.state === "failed")
    return {
      label: "checks failed",
      tone: "blocked",
      title: "The verification check failed" + (check.failed_step ? " at " + check.failed_step : "") + ".",
    };

  // An armed chain: say what it is waiting on, in the server's words. Where
  // it is going is its route's to say (the Route tab and the menu's note
  // name it), so the step never repeats it; with no note there is nothing
  // the route doesn't already say and the step falls through. A halt falls
  // through too: the ⏩ turns red with ✗ and carries the reason.
  const run = inst.autopilot;
  if (run && run.depth && run.state === "running" && run.note)
    return { label: run.note, tone: "work", title: autopilotChipTitle(run) };

  if (stage === "pr") {
    const ms = inst.merge_state;
    if (ms && !ms.can_merge)
      // Say WHAT is blocking it, right in the header — "PR open" is true but
      // useless when the thing you want to know is why Merge is greyed out.
      return {
        label: mergeBlockerLabel(ms),
        tone: "blocked",
        title:
          "This PR cannot be merged yet:\n" +
          (ms.blockers || []).map((b) => "• " + b).join("\n"),
        href: inst.pr_url || ms.url || undefined,
      };
    return {
      label: "PR open",
      tone: "ok",
      title: inst.pr_url ? "Open the pull request" : "A pull request is open for this branch.",
      href: inst.pr_url || undefined,
    };
  }
  return null;
}

/* --- Follow an autopilot run ------------------------------------------------
 * When the driver reaches a step, do what pressing that button by hand would do:
 * the commit step focuses the window and shows its shell (so the pre-commit hooks
 * are watchable), and the PR step opens the pull request.
 *
 * Driven from BOTH the `session.autopilot_changed` event (sub-second) and the 4s
 * poll (guaranteed). Relying on the event alone made this depend on catching one
 * transient message: the socket can be disconnected, the server's per-client queue
 * drops events when full, and a page can load mid-commit. Both paths share the
 * guard below, so it still happens exactly once per step.
 */

const followed = new Map<string, string>();

export function resetFollow(title?: string) {
  if (title) followed.delete(title);
  else followed.clear();
}

/** React to an autopilot run reaching a new step. `live` marks a real-time event,
 * where firing on a first sighting is correct; a poll seeds silently instead, so
 * loading the page during a commit does not yank focus. */
export function followAutopilot(
  inst: Partial<Instance>,
  opts?: { live?: boolean }
): string | null {
  const title = inst.title;
  const run = inst.autopilot;
  if (!title) return null;
  if (!run || !run.depth || run.state !== "running") {
    followed.delete(title);
    return null;
  }
  const step = String(run.step || "");
  const seen = followed.get(title);
  if (seen === step) return null;
  const first = seen === undefined;
  followed.set(title, step);

  if (step === "commit") {
    // SWITCH THE TAB, DO NOT TAKE FOCUS. Autopilot runs unattended and often on a
    // window you are not looking at, so yanking the view away from whatever you
    // ARE doing is wrong. Setting the tab is harmless and does the useful half:
    // whenever you next look at that window, it is already showing the hooks.
    // (The manual Commit dialog still focuses, because you asked for it there.)
    //
    // Fires even on a first sighting, including from a poll: with no focus theft
    // there is nothing to protect against, and a page loaded mid-commit should
    // still find the right tab selected.
    try {
      useUi.getState().setLastTab(title, "shell");
    } catch {
      /* following is a courtesy — never let it break the poll */
    }
    return "commit";
  }
  if (step === "pr") {
    // Opening a browser tab IS intrusive, so this one stays limited to a real live
    // transition: a page load must not re-open a PR you have already seen.
    if (first && !opts?.live) return null;
    const url = String(run.url || "") || inst.pr_url || "";
    if (url) {
      try {
        // The answer that shipped it keeps one toast (lib/answerToast):
        // this updates it rather than adding a second "PR opened".
        offerUrl(url, "PR opened for " + title, answerToastId(title));
      } catch {
        /* a blocked/absent window must not break the loop */
      }
    }
    return "pr";
  }
  return null;
}

/** A session's lane route as the Route… menu row and the palette read it
 * (1.0: the tile's ⏩ button and its picker are gone, T-042 / OD-24 — the
 * four lanes are routes, switched in the session's Route tab).
 *
 * It SAYS where the session's route carries it ("off", "Commit", "PR",
 * "Merge"; `askFirst` adds the "ask me first" mark), is `active` while a run
 * is working, says why on a halt (`halted`), and an ARMED route is never
 * hidden — an intake-armed session spends its first minutes provisioning,
 * which is precisely when you might change your mind.
 *
 * Returns null only when there is nothing it could set: no git, a session
 * that isn't there yet, a missing workspace, or a workspace still being made
 * for a session with no target. */
export interface FastTrackButton {
  lane: Lane;
  askFirst: boolean;
  /** "⏩ PR" — plus " ✗" on a halt. */
  label: string;
  /** A run is working toward the target right now. */
  active: boolean;
  /** The run stopped short and said why (in `title`). */
  halted: boolean;
  title: string;
}

export function fastTrackStep(inst: Partial<Instance>): FastTrackButton | null {
  const title = inst.title;
  const caps = queryClient.getQueryData<Config>(["config"])?.caps;
  if (caps && !caps.git) return null;
  if (!title || inst.workspace_missing) return null;
  // A shared-folder (peer) session runs sandboxed: the server refuses
  // autopilot and ship for it, so there is no ⏩ to offer.
  if (inst.peer_share) return null;
  // A General session has no repo: nothing to commit, push or fly a route to.
  if (inst.general) return null;

  const { lane, askFirst } = laneChoice(inst);
  const run = inst.autopilot;
  const running = !!(run && run.depth && run.state === "running");
  const halted = !!(run && run.depth && run.state === "halted");
  // Nothing it could set yet — the session or its workspace is still being
  // made — unless a run is armed: that one must stay visible and changeable.
  if (!running && !halted) {
    if (inst.status === "loading") return null;
    if (lane === "leave" && guidedStage(inst) === "provisioning") return null;
  }

  const ask = askFirstApplies(lane) && askFirst;
  const where = ROUTE_LABEL[lane] + (ask ? ", asks first" : "");
  const change = "\n\nPick another route in its Route tab (Ctrl+K F).";
  let tip: string;
  if (running && run) {
    const doing = run.note
      ? " — " + run.note
      : run.step
        ? " (last step: " + run.step + ")"
        : " (waits for the agent to finish)";
    const skipped = run.skipped?.length ? "\nSkipped hooks: " + run.skipped.join(", ") : "";
    tip = "Route: " + where + doing + skipped + change;
  } else if (halted && run) {
    tip =
      "Shipping halted: " +
      (run.reason || "unknown reason") +
      "\n\nPick its route again in its Route tab (Ctrl+K F).";
  } else if (lane === "leave") {
    tip =
      "Just the agent. Pick a route in its Route tab for what MindFlock does once its agent is " +
      "done — commit, push, open a PR, or merge when green (Ctrl+K F).";
  } else {
    tip = "Route: " + where + ": " + LANE_DESC[lane] + "." + change;
  }
  return {
    lane,
    askFirst: ask,
    // Words only: the pane draws the route glyph before them, and the
    // failed glyph after them while shipping is halted (`halted`).
    label: LANE_SHORT[lane],
    active: running,
    halted,
    title: tip,
  };
}

export function nextStep(inst: Partial<Instance>): NextStep | null {
  const title = inst.title;
  const caps = queryClient.getQueryData<Config>(["config"])?.caps;
  if (caps && !caps.git) return null; // no git -> no commit/push/PR workflow
  if (!title || inst.status === "loading" || inst.status === "paused") return null;
  if (inst.workspace_missing) return null; // L7: Clean up lives in the row
  if (inst.peer_share) return null; // sandboxed shared folder: commit/push/PR are refused
  if (inst.general) return null; // a General session: no repo, no commit/push/PR
  // An armed chain deliberately does NOT take over this slot. It used to, which
  // meant arming fast-track replaced your manual Commit/Push/Make PR button with
  // a status readout and left no way to act by hand. Autopilot state lives on the
  // ⏩ toggle beside this button (see fastTrackStep); the manual ladder below
  // always keeps working, so you can still drive a step yourself at any time.
  switch (guidedStage(inst)) {
    case "agent":
      return {
        label: "Commit…",
        title: "Commit this session's changes — you check the message first. Next: Push, then Open PR",
        run: () => commitSession(title),
      };
    case "interrupt":
      return { label: "Re-commit", run: () => commitSession(title) };
    case "committed":
      // L8: no origin remote -> swap Push for a non-destructive hint that
      // copies the fix command.
      if (inst.has_origin === false) {
        return {
          label: "No remote — add origin…",
          hint: true,
          title:
            "This repo has no origin remote, so there is nowhere to push.\n" +
            "Run this in the workspace (click to copy):\n" +
            NO_ORIGIN_CMD +
            "\nHTTPS works just as well:\n" +
            NO_ORIGIN_ALT,
          run: () =>
            copyText(NO_ORIGIN_CMD).then((ok) => {
              toast(ok ? "command copied" : "copy failed — " + NO_ORIGIN_CMD);
            }),
        };
      }
      return { label: "Push", run: () => pushSession(title) };
    case "pushed":
      // The branch is already on the remote — plain git got it there. Only
      // *filing* the PR may need credentials we don't have, and that degrades
      // to GitHub's compare page, so the step stays clickable either way; it
      // just renders as a hint that says where the click will land.
      return hasPrSupport(caps)
        ? { label: "Open PR", run: () => makePrSession(title) }
        : {
            label: "Open PR",
            external: true,
            hint: true,
            title: PR_FALLBACK_HINT,
            run: () => makePrSession(title),
          };
    case "pr":
      if (!hasPrSupport(caps))
        // Merging is the one thing a browser does better than we can here.
        return inst.pr_url
          ? {
              label: "Merge on GitHub",
              external: true,
              hint: true,
              title: PR_FALLBACK_HINT,
              run: () => window.open(inst.pr_url!, "_blank"),
            }
          : { label: "Merge", external: true, hint: true, title: PR_FALLBACK_HINT, run: () => mergeSession(title) };
      // Only offer Merge when GitHub says it would actually go through. `merge_state`
      // absent means we could not find out (no token, no gh, a network fault) — in
      // that case leave the button alone rather than block on a guess.
      {
        const ms = inst.merge_state;
        if (ms && !ms.can_merge) {
          const why = "This PR cannot be merged yet:\n" + (ms.blockers || []).map((b) => "• " + b).join("\n");
          // With a PR to go to, the step goes there (like "Merge on GitHub"
          // above): the blockers are resolved on the PR, not here.
          return inst.pr_url
            ? {
                label: "Merge blocked",
                external: true,
                hint: true,
                title: why + "\n\nOpens the PR to resolve it.",
                run: () => window.open(inst.pr_url!, "_blank"),
              }
            : { label: "Merge blocked", disabled: true, title: why, run: () => {} };
        }
      }
      return { label: "Merge", run: () => mergeSession(title) };
    case "merged":
      return inst.pr_url
        ? { label: "View PR", external: true, run: () => window.open(inst.pr_url!, "_blank") }
        : null;
    default:
      return null; // precommit (running), provisioning
  }
}


// --- Verify's verdict where you merge (round 5, M6) --------------------------
// The SHIP menu offered Open PR with no word about the branch's Verify, so a
// FAILED branch was one click from a PR with nothing in the way. The verdict
// rides on the Open PR item as its note, a failed Verify asks first, and the
// menu has ONE Verify entry (it shows the steps once a verify exists).

/** "Verify: Verify failed" — the verdict as a menu note, or "" with nothing
 * verified. Reads the session row's `verify` first, the plan after. */
export function verdictNote(plan: TestPlan | null | undefined, verify: SessionVerify | null = null): string {
  if (verify) {
    const w = verifyWords(verify);
    return "Verify: " + w.label;
  }
  if (!plan) return "";
  const v = planVerdict(plan);
  return "Verify: " + v.short;
}

/** The question Open PR asks first when Verify failed, or "". */
export function prVerdictConfirm(plan: TestPlan | null | undefined, verify: SessionVerify | null = null): string {
  const failed = verify ? verify.state === "failed" : !!plan && planVerdict(plan).key === "failed";
  return failed ? REASON_LABEL.verify_failed + " — open the PR anyway?" : "";
}

/** The checklist covering a session, from the list the top bar keeps warm —
 * never a request of its own (the menu is built on open, outside render). */
export function cachedPlanFor(inst: Partial<Instance>): TestPlan | null {
  const data = queryClient.getQueryData<TestPlansResponse>(["test-plans"]);
  if (!inst.title) return null;
  return planForSession(data?.plans || [], {
    title: inst.title,
    branch: inst.branch,
    repo: inst.repo,
  });
}

/** The session menu with the verdict beside Open PR (and Merge PR), a confirm
 * when Verify failed, and ONE Verify entry: once a verify exists (a plan, or
 * the row's `verify`) the Ship group's steps item becomes "Verify" and shows
 * the steps on the session's route in the Sky (docs/behaviors.md §4) — the
 * same place the chip, the pill and a bell event go. With nothing verified
 * yet the steps item is dropped: the Verify that STARTS one
 * (components/sidebar/verifyMenu `withVerifyItem`) is the entry. */
export function withVerifyVerdict(
  menu: SessionMenuModel,
  inst: Partial<Instance>,
  plan: TestPlan | null | undefined = cachedPlanFor(inst),
): SessionMenuModel {
  const verify = verifyOf(inst);
  const note = verdictNote(plan, verify);
  const confirm = prVerdictConfirm(plan, verify);
  const show = () => openBehaviors({ planId: verify?.plan || plan?.id, title: inst.title, branch: plan?.branch || inst.branch || "" });
  const exists = !!plan || !!verify;
  return {
    ...menu,
    groups: menu.groups.map((g) =>
      g.id !== "ship"
        ? g
        : {
            ...g,
            items: g.items.flatMap((item) => {
              if (item.key === "checklist")
                return exists
                  ? [
                      {
                        ...item,
                        key: "verify",
                        label: "Verify",
                        note: note.replace(/^Verify: /, ""),
                        title: "See the steps its agent checked, and where they stand — on its route on the Canvas",
                        run: show,
                      },
                    ]
                  : [];
              if ((item.key === "pr" || item.key === "merge") && !item.disabled && note)
                return [{
                  ...item,
                  note: item.note ? item.note + " · " + note : note,
                  // A question card, not the menu's own `confirm` strip: that
                  // strip is Delete's, and the menu arms one at a time.
                  run: confirm
                    ? () =>
                        confirmPop(
                          confirm,
                          "A step on this branch failed — see which, or go ahead.",
                          [
                            { label: "Show the steps", run: show },
                            {
                              label: item.label.replace(/…$/, "") + " anyway",
                              primary: true,
                              run: () => void item.run(),
                            },
                          ],
                        )
                    : item.run,
                }];
              return [item];
            }),
          },
    ),
  };
}
