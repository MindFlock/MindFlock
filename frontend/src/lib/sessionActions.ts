/** Session actions shared by the sidebar ⋯ menu, keyboard shortcuts, the
 * command palette, and pane buttons (port of app.js section 10).
 *
 * Dialog-opening actions (commit/rename/device) go through the UI store; the
 * dialog components own their submit logic. */

import { wentElsewhere } from "./wentElsewhere";
import { openSettings } from "./openSettings";
import { COMMIT_AND_PUSH, PUSH_COMMITTED_ONLY, prBlock, pushWarning } from "./pushGuard";
import { isMemoryCancel, withMemoryConfirm } from "./memoryConfirm";
import { ApiError, api, instApi } from "../api/client";
import type { Caps, Config, Instance } from "../api/types";
import { computeVisibleSlots, placeInGrid, type DropSide } from "../components/grid/layout";
import {
  closePopout,
  closeViewPopout,
  focusMainWindow,
  focusPopout,
  focusViewPopout,
  isPoppedOut,
  isPopoutWindow,
  isViewPoppedOut,
  openPopout,
  openViewPopout,
  poppedOut,
  popoutSupported,
  popoutView,
  usePopouts,
  VIEW_LABEL,
  viewPopoutSupported,
  type PopoutPlacement,
  type PopView,
} from "./popout";
import { postLink } from "./windowLink";
import { pickInDecisions } from "./decisionsPick";
import { orderWithAfter } from "../components/sidebar/ordering";
import {
  clearEnding,
  endFailed,
  endSettled,
  landPendingRow,
  markEnding,
  markMoving,
  patchInstance,
  queryClient,
  refreshInstances,
  refreshRecentlyClosed,
  holdStatus,
  releaseStatus,
} from "../state/queries";
import { freshStage } from "./stageWatch";
import { displayName, effectiveViewMode, setSessionSelector, useUi, windowKey, type EndingKind } from "../state/store";
import { retractToast, toast } from "./toast";
import { closedWaitingText, putBackWaiting } from "./launchGate";
import { errMsg } from "./format";
import { clearLoopReset, clearStep, markLoopReset, markStep } from "./stage";
import { focusTermAfterJump, releaseTerms } from "./terminals";
import { confirmPop, errorPop } from "./errorPop";
import { windowName } from "./windowName";
import { keptBranchText, riskLine, type BranchRisk } from "./deleteCheck";
import { leftoversChanged } from "../components/tidy/useLeftovers";
import { othersText } from "../components/tidy/tidyModel";

function caps() {
  return queryClient.getQueryData<Config>(["config"])?.caps ?? {
    git: true,
    tailscale: true,
    ticketing: true,
    github: true,
  };
}

function ideName() {
  return queryClient.getQueryData<Config>(["config"])?.ide_name || "Cursor";
}

export function instances(): Instance[] {
  return queryClient.getQueryData<Instance[]>(["instances"]) || [];
}

/** Select a session — the unified "work on this one now" action. Marks it
 * most-recently-used, unhides it, and focuses it; the sidebar order is NOT
 * touched. When the grid is full (capped view) and the session has no pane
 * yet, it takes the FOCUSED window's exact spot (the focused one is demoted
 * below every other visible window in the MRU, making it the eviction
 * candidate) rather than evicting whichever window is least-recently-used.
 *
 * `null` selects nothing (the sky's empty-sky click and Esc — docs/flights.md
 * "Round 13": selection may be empty): no session is focused, in either view;
 * the MRU, the hidden set and the keyboard are left as they are.
 *
 * `voice`: a voice switch — its rail row also pulses once
 * (components/sidebar/railFollow), so the eye finds it; every switch scrolls
 * the rail to the focused row. */
export function selectSession(
  title: string | null,
  opts?: {
    noKeyboard?: boolean;
    voice?: boolean;
    /** A command that names the session (the palette's Focus, Open session,
     * a tab of it): while Decisions shows, it makes way — never "show its
     * card" (lib/decisionsPick). A voice switch is one too. */
    open?: boolean;
    /** Not the person's pick (following a guest's focus): Decisions, when it
     * shows, is left as it is. */
    stay?: boolean;
  }
) {
  const ui = useUi.getState();
  if (title === null) {
    ui.setFocused(null);
    return;
  }
  // The person's pick goes there: what is open over the grid (Home open
  // large) gets out of the way, also for the row already focused under it.
  if (!opts?.stay) wentElsewhere();
  // Decisions in front (lib/decisionsPick): a pick shows the session's card
  // or row when it has one, and takes the person to the session when it
  // needs nothing — or is already in front. Never a click that does nothing.
  if (ui.view === "decisions" && !isPopoutWindow() && !opts?.stay) {
    if (!opts?.open && !opts?.voice && pickInDecisions(title) === "shown") return;
    ui.setView("grid");
  } else if (!opts?.stay && isViewPoppedOut("todo") && !isPopoutWindow()) {
    // Decisions in a window of its own: the session comes up here, and its
    // card comes forward there (without raising that window).
    postLink({ t: "todo", target: title, pick: true });
  }
  // To-do in a window of its own has no grid: "open that session" is the
  // main window's to do (lib/windowLink), and the main window comes forward.
  if (popoutView() === "todo") {
    postLink({ t: "select", title });
    focusMainWindow();
    return;
  }
  // In a window of its own (lib/popout): bring THAT window forward. It is on
  // screen there, so nothing here changes — not the hidden set (it would not
  // come into the grid anyway), not the MRU, not the focus (the grid would
  // only hand that straight back to a pane it shows).
  if (isPoppedOut(title)) {
    focusPopout(title);
    if (opts?.voice) ui.pulseRail(title);
    return;
  }
  ui.setHidden(title, false);
  // Visibility is judged over the UNION the grid actually renders — sessions
  // AND open windows, one cap, one MRU (computeVisibleSlots, exactly as
  // TerminalGrid calls it). Judging with sessions-only computeVisible
  // over-reported: a session whose slot a window held counted as visible, so
  // the demotion below promoted that phantom and shoved the on-screen window
  // under the demoted focused session — selecting a session evicted the
  // window you had just picked. The keys must cover every open window kind
  // (the same three lists windowRows in sidebar/WindowList.tsx renders).
  const windowKeys = [
    ...ui.specialOpen.map((k) => windowKey(k)),
    ...ui.verifyPanes.map((t) => windowKey("verify", t)),
    ...ui.extPanes.map((p) => windowKey("ext", p.key)),
  ];
  // A quiet session (lib/quietSession) has no pane, so it takes no slot — the
  // grid leaves it out the same way (TerminalGrid's `workable`).
  const visible = computeVisibleSlots(instances().filter((i) => !i.quiet), windowKeys, {
    hidden: ui.hidden,
    viewMode: effectiveViewMode(ui),
    mru: ui.mru,
    order: ui.order,
    poppedOut: poppedOut(),
    focused: ui.focused,
    urgent: ui.urgentOrder,
  });
  const focused = ui.focused;
  if (!visible.includes(title) && focused && focused !== title && visible.includes(focused)) {
    const keep = visible.filter((t) => t !== focused);
    const keepMru = ui.mru.filter((t) => keep.includes(t));
    const keepRest = keep.filter((t) => !keepMru.includes(t));
    ui.setOrderlessMru(
      keepMru.concat(keepRest, [focused], ui.mru.filter((t) => t !== focused && !keep.includes(t)))
    );
  }
  ui.touchMru(title);
  ui.setFocused(title);
  if (opts?.voice) ui.pulseRail(title);
  // The keyboard follows the highlight: the old terminal lets go now and
  // the new one takes it once it is on screen (focusTerm alone did nothing
  // for a session not on screen yet — typing stayed in the old one).
  if (!opts?.noKeyboard) focusTermAfterJump(title);
}
// The store's own actions that bring a session forward (threadOpen) go through
// this function too, so there is one selection rule, not a second copy of it.
setSessionSelector(selectSession);

/** Move a session into a window of its own (lib/popout): "Open in new window"
 * and a drag that ends outside the main window. Without `at`, the new window
 * opens over the session's pane when it has one (same place, same size).
 *
 * A browser counts a drag's end as no click, so its popup blocker may refuse
 * the window then: the toast's button tries again — a click it lets through. */
export function popOutSession(title: string, at?: PopoutPlacement) {
  if (!title || isPoppedOut(title)) {
    if (title) focusPopout(title);
    return;
  }
  const place = at ?? paneScreenRect(title);
  void openPopout(title, place).then((ok) => {
    if (ok || !popoutSupported()) return;
    toast("Your browser blocked the new window", {
      error: true,
      duration: 8000,
      action: {
        label: "Open in new window",
        ariaLabel: "Open " + displayName(title) + " in a new window",
        onClick: () =>
          void openPopout(title, place).then((again) => {
            if (!again) errorPop("Couldn’t open a new window", "Allow pop-ups for this site, then try again.");
          }),
      },
    });
  });
}

/** Put a whole view in a window of its own (lib/popout): the Sky, or To-do.
 * Without `at` it opens over where the view is drawn now (the Sky's main
 * area, the To-do dialog), at its size. Already out: its window comes
 * forward. The main window then shows the grid (the Sky) or closes the
 * dialog (To-do); asking for that view here raises its window instead. */
export function popOutView(v: PopView, at?: PopoutPlacement) {
  if (isViewPoppedOut(v)) {
    focusViewPopout(v);
    return;
  }
  if (!viewPopoutSupported()) return;
  const place = at ?? viewScreenRect(v);
  const after = () => {
    const ui = useUi.getState();
    if (v === "sky" && ui.view === "sky") ui.setView("grid");
    if (v === "todo" && ui.openDialog === "todo") ui.closeDialog();
    if (v === "todo" && ui.view === "decisions") ui.setView("grid");
  };
  void openViewPopout(v, place).then((ok) => {
    if (ok) {
      after();
      return;
    }
    toast("Your browser blocked the new window", {
      error: true,
      duration: 8000,
      action: {
        label: "Open in new window",
        ariaLabel: "Open " + VIEW_LABEL[v] + " in a new window",
        onClick: () =>
          void openViewPopout(v, place).then((again) => {
            if (again) after();
            else errorPop("Couldn’t open a new window", "Allow pop-ups for this site, then try again.");
          }),
      },
    });
  });
}

/** Bring a view back from its own window: the window closes, and the main
 * window shows it (the Sky and Decisions as their view). */
export function dockView(v: PopView) {
  closeViewPopout(v);
  focusMainWindow();
  const ui = useUi.getState();
  if (v === "sky") ui.setView("sky");
  else ui.openDecisions();
}

/** "Open in new window" (Alt+O) on whatever is in front: the Sky or
 * Decisions when that is the view, else the focused session — never from
 * behind a dialog. */
export function popOutCurrent() {
  const ui = useUi.getState();
  if (ui.openDialog) return;
  if (ui.view === "sky") return popOutView("sky");
  if (ui.view === "decisions") return popOutView("todo");
  if (ui.focused) popOutSession(ui.focused);
}

/** Where a view is drawn now, on the SCREEN: the new window opens over it. */
function viewScreenRect(v: PopView): PopoutPlacement {
  if (typeof document === "undefined") return {};
  const el = document.querySelector<HTMLElement>(v === "todo" ? "#decisions-view" : "#sky-view");
  return el ? screenRectOf(el) : {};
}

function screenRectOf(el: HTMLElement): PopoutPlacement {
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return {};
  const chromeY = Math.max(0, window.outerHeight - window.innerHeight);
  return { x: window.screenX + r.left, y: window.screenY + chromeY + r.top, width: r.width, height: r.height };
}

/** The session's pane as a pop-out placement: its place on the SCREEN and
 * its size, so the new window opens right over it. Empty when it has none. */
function paneScreenRect(title: string): PopoutPlacement {
  if (typeof document === "undefined") return {};
  const pane = [...document.querySelectorAll<HTMLElement>("#grid .pane[data-title]")].find(
    (el) => el.dataset.title === title
  );
  if (!pane) return {};
  const r = pane.getBoundingClientRect();
  // The page's top-left on the screen: the window's, past its own frame.
  const chromeY = Math.max(0, window.outerHeight - window.innerHeight);
  return {
    x: window.screenX + r.left,
    y: window.screenY + chromeY + r.top,
    width: r.width,
    height: r.height,
  };
}

/** Bring a popped-out session back into the main window: its window closes,
 * it takes the grid spot it left (or `place`, a drop beside another pane),
 * and it is selected. The popped-out set is updated here at once, not when
 * the shell next says so, so the selection lands on the grid — not on the
 * window that is closing. */
export function dockSession(title: string, place?: { target: string; side: DropSide }) {
  if (!title) return;
  closePopout(title);
  if (isPoppedOut(title)) usePopouts.getState().drop(title);
  const ui = useUi.getState();
  if (place?.target && place.target !== title)
    ui.setGridRows(placeInGrid(ui.gridRows, title, place.target, place.side));
  focusMainWindow();
  selectSession(title);
}

/** Select a non-session window by its grid sentinel: top of the MRU, so a
 * capped view ("1", "2", "4") gives it a slot — the same thing selecting a
 * session does — and then bring it on screen. Deliberately NOT `setFocused`:
 * focus is the KEYBOARD target and the shortcuts behind it (Ctrl+W closes the
 * focused session) only mean anything for a session.
 *
 * The scroll is best-effort and NOT a CSS attribute selector: the sentinel
 * starts with U+0000, which CSS.escape must replace with U+FFFD (per spec), so
 * a selector can never match it — compare the attribute value directly. */
export function selectWindow(sent: string) {
  wentElsewhere();
  useUi.getState().touchMru(sent);
  // After the store update the pane may not exist yet (it was outside the cap
  // a moment ago), so look for it on the next frame.
  requestAnimationFrame(() => {
    for (const pane of document.querySelectorAll(".pane")) {
      if (pane.getAttribute("data-title") === sent) {
        pane.scrollIntoView({ block: "nearest", behavior: "smooth" });
        return;
      }
    }
  });
}

/** Select any rail row by its order key — a session title, or a window's
 * NUL-prefixed sentinel. What Alt+N / Ctrl+N / Ctrl+Tab dispatch through:
 * the rail numbers sessions and windows in one list, so its shortcuts have
 * to land on either kind. */
export function selectRailKey(key: string) {
  // Alt+N and Ctrl+Tab point at a rail row: in Decisions, the same as a
  // click on it (lib/decisionsPick).
  if (key.startsWith("\u0000")) selectWindow(key);
  else selectSession(key);
}

export function requireGit(): boolean {
  if (caps().git) return true;
  toast("git is not installed — install git to use diffs, commits and PRs");
  return false;
}

// --- PR support: gh is optional, never required ------------------------------
// Pushing is always plain `git push` over whatever remote (SSH or HTTPS) the
// user configured — MindFlock is never in that path. Only *opening* and
// *merging* a PR need GitHub credentials, and even then the server degrades to
// handing back a prefilled GitHub URL. So "no PR support" is a detour sign, not
// a wall: every entry point stays clickable and ends on github.com.

/** The one remedy sentence. Asserted verbatim in docs and tests — if you
 * change it, change it there too. */
export const PR_REMEDY =
  "add a GitHub token in Settings → Connections → GitHub → Connect, or install the GitHub CLI";

/** Tooltip for a PR/Merge affordance that will fall back to the browser. */
export const PR_FALLBACK_HINT =
  "MindFlock can’t open or merge the PR for you yet — " +
  PR_REMEDY +
  ".\nThis still works: it opens GitHub’s prefilled page in your browser instead.";

/** POST /make-pr — 200 either way. `ok: false` carries the browser fallback. */
interface MakePrResult {
  ok?: boolean;
  url?: string;
  compare_url?: string;
  message?: string;
  /** "PR already open": the branch had one; `url` is it. */
  note?: string;
  /** "Using main: this repository has no staging branch" — a configured base
   * this repository lacks was passed over (backend/repo_base.py). */
  base_note?: string;
}

/** POST /merge-pr — 200 either way; `pr_url` is where to merge by hand.
 * `base` is the branch it merged into (an older server doesn't send it). */
interface MergePrResult {
  ok?: boolean;
  pr_url?: string;
  message?: string;
  base?: string;
}

/** The merge's success toast: "Merged fix-typo into main". */
export function mergedText(name: string, base?: string | null): string {
  return "Merged " + name + (base ? " into " + base : "");
}

/** True when the server can open/merge PRs itself (gh authenticated OR a
 * GitHub token resolves). Feature-detected against an explicit `false` so an
 * older server that never reports the capability is assumed capable and
 * nothing regresses. */
export function hasPrSupport(c?: Partial<Caps>): boolean {
  return (c ?? caps()).github !== false;
}

/** Whether the person is typing now: the keyboard is in a text field, a
 * picker or a terminal (xterm's own textarea). (lib/keymap's
 * isEditingTarget, which imports this module.) */
function typingNow(): boolean {
  const el = typeof document !== "undefined" ? document.activeElement : null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (el as HTMLElement).isContentEditable === true;
}

/** Open `url` in a new tab, and if the popup blocker ate it (we are in an
 * async continuation, not a click handler) fall back to a clickable toast —
 * the user's click then counts as the gesture. Never blocks the UI.
 *
 * Not while the person is typing: the answer comes seconds after the click
 * (a PR opening), a new tab takes the keyboard, and the letters typed next
 * went to it (Home's box lost "po " of a line typed as the PR arrived).
 * Then the toast offers it, and the click opens it. */
export function offerUrl(url: string, msg: string, id?: string) {
  const win = typingNow() ? null : window.open(url, "_blank");
  if (win) {
    toast(msg, { duration: 6000, ...(id ? { id } : {}) });
    return;
  }
  toast(msg + " — click to open", {
    onClick: () => window.open(url, "_blank"),
    duration: 9000,
    ...(id ? { id } : {}),
  });
}

/** Stack of sessions closed this run (newest last) so Ctrl+Shift+T reopens
 * exactly what you closed. */
const closeUndo: string[] = [];

/* --- Ending a session -------------------------------------------------------
 * Exactly two verbs, everywhere (row menu, ✕, Ctrl+W, palette, bulk bar):
 *   Close   POST /close    — stops the agent and moves the session to
 *                            Recently closed (worktree kept); reopen it there.
 *   Delete  POST /cleanup  — removes the worktree and its branch. Asked first,
 *                            inline (the row's confirm strip, or a neutral card).
 * Both answer `{title, wiped, children}`; `children` are the worker sessions
 * that stay running without their parent. Delete (and the bare DELETE that
 * Clean up uses for a gone workspace) answers 409 "folder in use" when another
 * live session shares the folder — a Duplicate session runs in place — and
 * that is a thing to say, not a failure to swallow. */

/** What /close, /cleanup and DELETE answer. Older servers answered `{ok}`;
 * every field is read defensively. */
export interface EndResult {
  title?: string;
  wiped?: boolean;
  children?: string[];
  /** It was waiting for a slot: the Close took its start out of the queue
   * (its Undo is putBackWaiting, not Reopen). */
  waiting?: boolean;
}

/** The live sessions a 409 "folder in use" names, or null for any other error. */
export function folderInUse(err: unknown): string[] | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { error?: unknown; sessions?: unknown } | null;
  if (!body || body.error !== "folder in use") return null;
  return Array.isArray(body.sessions) ? body.sessions.map(String) : [];
}

export interface ShellBusy {
  programs: string[];
  detached: string[];
  /** Everything that would keep running in the folder that moves. */
  here: string[];
  /** Of `here`, what MindFlock didn't start (judge 17, Z2): never
   * signalled. */
  others?: string[];
}

/** What a 409 "shell busy" names: the programs the Shell tab still runs (a
 * Delete ends them only on "End them and delete") and those detached on
 * purpose (nohup, setsid: never signalled, they keep running) — or a 409
 * "in use": programs MindFlock didn't start work in the folder (judge 17,
 * Z2). Null for any other error. */
export function shellBusy(err: unknown): ShellBusy | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { error?: unknown; programs?: unknown; detached?: unknown; here?: unknown; others?: unknown } | null;
  if (!body || (body.error !== "shell busy" && body.error !== "in use")) return null;
  const list = (v: unknown) => (Array.isArray(v) ? v.map(String) : []);
  return { programs: list(body.programs), detached: list(body.detached), here: list(body.here), others: list(body.others) };
}

/** The programs a 409 "in use" names (a Move to Trash over a folder others
 * work in, judge 17, Z2), or null for any other error. */
export function inUseOthers(err: unknown): string[] | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { error?: unknown; others?: unknown } | null;
  if (!body || body.error !== "in use" || !Array.isArray(body.others)) return null;
  return body.others.map(String);
}

// The sentence about programs MindFlock didn't start in a folder that is
// about to move: components/tidy/tidyModel (the phone's Left over says it too).
export { othersText };

/** Only programs MindFlock didn't start: the card's button is "Delete
 * anyway" (nothing of the session's to end). */
export function onlyOthers(busy: ShellBusy): boolean {
  const others = busy.others ?? [];
  return !!others.length && !busy.programs.length && !(busy.here ?? []).some((h) => !others.includes(h));
}

/** The "shell busy" card's words: what still runs is the person's; what
 * would keep running in the folder that moves is named too (judge 15); and
 * what MindFlock didn't start (judge 17). */
export function shellBusyText(busy: ShellBusy): string {
  const others = busy.others ?? [];
  const here = (busy.here ?? []).filter((h) => !others.includes(h));
  const parts: string[] = [];
  if (busy.programs.length || (!here.length && !others.length))
    parts.push("Its Shell tab is still running " + (busy.programs.length ? busy.programs.join(", ") : "programs") + ". They're yours: Delete ends them only if you say so.");
  if (here.length)
    parts.push(here.join(", ") + (here.length === 1 ? " is" : " are") + " still running in this folder, and would keep writing into it in the Trash. Delete ends " + (here.length === 1 ? "it" : "them") + " only if you say so.");
  if (others.length) parts.push(othersText(others));
  if (busy.detached.length) parts.push(busy.detached.join(", ") + " was detached to keep running, so it keeps running either way.");
  return parts.join(" ");
}

/** "Folder in use by a, b. Close those first." — one sentence, shared by the
 * row's inline card, the corner card and the bulk bar. */
export function folderInUseText(titles: string[]): string {
  const names = titles.map((t) => displayName(t));
  return "Folder in use by " + (names.length ? names.join(", ") : "another session") + ". Close those first.";
}

/** A Delete the server refused because another session works in the folder
 * (`deleteSession` resolved to `{ inUse }`): the card's title and words, or
 * null when it was not refused. Every menu that runs Delete shows it. */
export function refusedDelete(name: string, res: unknown): [string, string] | null {
  const inUse = res && typeof res === "object" ? (res as { inUse?: unknown }).inUse : undefined;
  return Array.isArray(inUse) && inUse.length ? ["Can't delete " + name, folderInUseText(inUse as string[])] : null;
}

/** "3 worker sessions kept running" — the after-note for an end whose
 * children stayed up; null when there were none. */
export function keptRunningText(result: EndResult | null | undefined): string | null {
  const n = result?.children?.length || 0;
  if (!n) return null;
  return n === 1 ? "1 worker session kept running" : `${n} worker sessions kept running`;
}

/** What the page knew about a session before its end began: enough to put
 * it back if the server refuses. */
export interface EndUndo {
  title: string;
  hidden: boolean;
  focused: boolean;
}

/** An end begins, at the click: the rows leave the list (and no poll brings
 * them back — state/queries `markEnding`), they are unhidden and unfocused,
 * and their terminal panes are released, all before the request is sent.
 * Returns what `endRefused` needs to put each one back. */
export function beginEnd(titles: string[]): EndUndo[] {
  const ui = useUi.getState();
  const before = titles.map((title) => ({ title, hidden: ui.hidden.has(title), focused: ui.focused === title }));
  markEnding(titles);
  for (const title of titles) {
    ui.setHidden(title, false);
    if (useUi.getState().focused === title) ui.setFocused(null);
    releaseTerms(title);
  }
  return before;
}

/** The server refused these ends (or the request failed): the rows come back
 * as they were — listed, hidden again if they were hidden, and focused again
 * if nothing else took the focus meanwhile. */
export async function endRefused(before: EndUndo[]) {
  if (!before.length) return;
  await endFailed(before.map((b) => b.title));
  const ui = useUi.getState();
  const live = new Set(instances().map((i) => i.title));
  for (const b of before) {
    if (!live.has(b.title)) continue;
    if (b.hidden) ui.setHidden(b.title, true);
    if (b.focused && !useUi.getState().focused) ui.setFocused(b.title);
  }
}

/** End requests on their way (Close, Delete, the bulk bar). Undo and
 * Ctrl+Shift+T wait for them: a reopen asked before the close has landed
 * would find no Recently closed entry to reopen. */
const endsInFlight = new Set<Promise<void>>();

/** Count `request` as an end on its way until it settles; returns it. */
export function trackEnd<T>(request: Promise<T>): Promise<T> {
  const done: Promise<void> = request.then(
    () => undefined,
    () => undefined
  );
  endsInFlight.add(done);
  void done.then(() => endsInFlight.delete(done));
  return request;
}

/** Resolves once every end request sent so far has been answered. */
export function endsSettled(): Promise<void> {
  return Promise.all([...endsInFlight]).then(() => undefined);
}

/** Longest session name the server takes (backend/web/core/rename.py
 * MAX_TITLE_LEN): the New dialog's Name box and the rail's rename box stop
 * there rather than let the server refuse it. */
export const MAX_TITLE_LEN = 120;

/** Run `work` with the row marked "Closing…" / "Deleting…" (store `ending`),
 * cleared once it settles. Resolves to undefined, without running `work`,
 * when an end is already in flight for that session: a second click must not
 * fire a second request at a session the first one is removing. */
export async function whileEnding<T>(
  title: string,
  kind: EndingKind,
  work: () => Promise<T>
): Promise<T | undefined> {
  const ui = useUi.getState();
  if (ui.ending[title]) return undefined;
  ui.setEnding(title, kind);
  try {
    return await work();
  } finally {
    useUi.getState().setEnding(title, null);
  }
}

/* --- Closing a lead (SPEC §5.2.2, T-180) ------------------------------------
 * A lead with workers on this computer is one unit: its Close asks ONCE,
 * "Close orchestrator, and its 3 workers?", with Close the lead only and
 * Close the lead and its 3 workers (grid/TeamTab's TeamCloseAsk, mounted
 * once per window, draws it from here). Workers are never orphaned without
 * the person choosing it. */

let teamAsk: string | null = null;
const teamAskSubs = new Set<() => void>();

/** The lead whose Close is being asked about, or null. */
export function teamCloseAsk(): string | null {
  return teamAsk;
}

export function subscribeTeamCloseAsk(fn: () => void): () => void {
  teamAskSubs.add(fn);
  return () => {
    teamAskSubs.delete(fn);
  };
}

/** Ask about closing `lead` and its workers (null: the question is gone). */
export function setTeamCloseAsk(lead: string | null) {
  teamAsk = lead;
  for (const fn of teamAskSubs) fn();
}

/** This computer's workers of `title` that are open: what closing the lead
 * asks about. A lead on another computer asks nothing here. */
export function liveWorkersOf(title: string, list: readonly Instance[] = instances()): string[] {
  if (!title || title.includes("::")) return [];
  return list.filter((i) => i.parent === title && i.title !== title && !i.pending).map((i) => i.title);
}

/** Close: stop the agent and move the session to Recently closed (its
 * worktree is kept); reopen it from there. Not Pause, which leaves the
 * session in the sidebar. A lead with workers asks first (see above);
 * `leadOnly` is that question's "Close the lead only". */
export async function closeSession(title: string, opts?: { leadOnly?: boolean }) {
  if (!title) return;
  if (!opts?.leadOnly && liveWorkersOf(title).length) {
    setTeamCloseAsk(title);
    return;
  }
  await whileEnding(title, "closing", () => closeNow(title));
}

async function closeNow(title: string) {
  const name = displayName(title);
  // At the click, before the request: the row is gone, its pane is released
  // and the Undo is on screen. The server answers in a few milliseconds and
  // stops the agent behind its answer; nothing here waits for either.
  const before = beginEnd([title]);
  rememberClosed(title);
  const request = trackEnd(instApi<EndResult>(title, "/close", { method: "POST" }));
  const said = closedToastText(name);
  // The toast carries the Undo: its button reopens exactly this session (the
  // same path as Ctrl+Shift+T, which waits for the close to land first), and
  // it stays up long enough to be pressed.
  toast(said, {
    action: { label: "Undo", onClick: () => void undoLastClose(), ariaLabel: "Undo closing “" + name + "”" },
    title: CLOSED_UNDO_HINT,
    duration: 7000,
  });
  let r: EndResult | null = null;
  try {
    r = await request;
  } catch (err) {
    // It did not close: take back the toast and the Undo entry, put the row
    // back, and say so.
    forgetClosed(title);
    retractToast(said);
    await endRefused(before);
    errorPop("Close failed", closeFailedText(err, name));
    return;
  }
  if (r?.waiting) {
    // It had not started (judge 6 daily 5): nothing is in Recently closed,
    // so the Undo puts it back in the queue instead.
    forgetClosed(title);
    retractToast(said);
    toast(closedWaitingText(name), {
      action: { label: "Undo", onClick: () => void putBackWaiting(title), ariaLabel: "Undo closing “" + name + "”" },
      title: "It waits for a slot again — click to Undo",
      duration: 7000,
    });
    await endSettled([title]);
    return;
  }
  const kept = keptRunningText(r);
  if (kept) toast(kept, { duration: 5000 });
  void refreshRecentlyClosed();
  await endSettled([title]);
}

/** Why a Close or Delete did not happen, and where that leaves the session:
 * "“name” is still open: <reason>". One that was gone already (404) has
 * only the server's sentence. */
export function closeFailedText(err: unknown, name: string): string {
  if (err instanceof ApiError && err.status === 404) return errMsg(err);
  return "“" + name + "” is still open: " + errMsg(err);
}

/** The three ends the bulk bar offers: Close (worktrees kept), Delete (the
 * row menu's Delete: worktree and branch removed) and Delete missing (the
 * DELETE door, for sessions whose folder is already gone). */
export type EndKind = "close" | "delete" | "cleanmissing";

/** What a bulk end came to. */
export interface EndManyResult {
  /** Titles the server ended. */
  done: string[];
  /** Worker sessions that kept running under the ended ones. */
  kept: number;
  /** Live sessions holding a folder a Delete could not remove (409). */
  inUse: string[];
  /** Titles that were not ended, each with why. */
  failed: Array<{ title: string; why: string }>;
  /** Of `done`, the ones that were waiting for a slot (not reopened by an
   * Undo: put back in the queue). */
  waited?: string[];
}

interface EndManyAnswer {
  ended?: EndResult[];
  in_use?: Record<string, string[]>;
  failed?: Record<string, string>;
}

/** One title through its own route (a session on another device, or a
 * server without the bulk route). */
async function endOne(kind: EndKind, title: string, out: EndManyResult, deleteBranch = false) {
  try {
    const r =
      kind === "close"
        ? await instApi<EndResult>(title, "/close", { method: "POST" })
        : kind === "delete"
          ? await instApi<EndResult>(title, "/cleanup", deleteBranch ? { method: "POST", json: { delete_branch: true } } : { method: "POST" })
          : await instApi<EndResult>(title, "", { method: "DELETE" });
    out.done.push(title);
    out.kept += r?.children?.length || 0;
  } catch (err) {
    const held = folderInUse(err);
    const busy = shellBusy(err);
    if (held) out.inUse.push(...held.filter((x) => !out.inUse.includes(x)));
    out.failed.push({ title, why: held ? folderInUseText(held) : busy ? shellBusyText(busy) : errMsg(err) });
  }
}

/** End `titles` with ONE request (`POST /api/instances/end`: one Recently
 * closed write and one save on the server, however many sessions). Sessions
 * on other devices (`device::title`) go through their own route, as does
 * everything when the server has no bulk route. Never throws: what could not
 * be ended is in `failed`. */
export async function endMany(kind: EndKind, titles: string[], deleteBranch = false): Promise<EndManyResult> {
  const out: EndManyResult = { done: [], kept: 0, inUse: [], failed: [] };
  const local = titles.filter((t) => !t.includes("::"));
  const remote = titles.filter((t) => t.includes("::"));
  const work: Promise<void>[] = remote.map((t) => endOne(kind, t, out, deleteBranch));
  if (local.length)
    work.push(
      (async () => {
        let r: EndManyAnswer;
        try {
          r = await api<EndManyAnswer>("/api/instances/end", {
            // A branch with commits that are nowhere else stays unless the
            // box was ticked (the server keeps it without the word too).
            json: { titles: local, wipe: kind !== "close", scrub: kind === "delete", ...(deleteBranch && kind === "delete" ? { delete_branch: true } : {}) },
          });
        } catch (err) {
          if (err instanceof ApiError && (err.status === 404 || err.status === 405)) {
            await Promise.all(local.map((t) => endOne(kind, t, out, deleteBranch)));
            return;
          }
          for (const t of local) out.failed.push({ title: t, why: errMsg(err) });
          return;
        }
        for (const e of r?.ended || []) {
          if (!e?.title) continue;
          out.done.push(e.title);
          if (e.waiting) (out.waited ??= []).push(e.title);
          out.kept += e.children?.length || 0;
        }
        for (const [t, held] of Object.entries(r?.in_use || {})) {
          out.inUse.push(...held.filter((x) => !out.inUse.includes(x)));
          out.failed.push({ title: t, why: folderInUseText(held) });
        }
        for (const [t, why] of Object.entries(r?.failed || {})) out.failed.push({ title: t, why: String(why) });
        // A title the answer does not mention was not ended.
        const said = new Set([...out.done, ...out.failed.map((f) => f.title)]);
        for (const t of local) if (!said.has(t)) out.failed.push({ title: t, why: "no answer" });
      })()
    );
  await trackEnd(Promise.all(work));
  return out;
}

/** Record a session as closed this run, so Ctrl+Shift+T (and an Undo) can
 * reopen exactly it. Every Close calls it, single or bulk. */
export function rememberClosed(title: string) {
  if (title) closeUndo.push(title);
}

/** A close that did not happen leaves the Ctrl+Shift+T stack again. */
export function forgetClosed(title: string) {
  const at = closeUndo.lastIndexOf(title);
  if (at >= 0) closeUndo.splice(at, 1);
}

/** The Close toast's words: what closed and where it lives afterwards. Its
 * Undo is a button beside them, and the keyboard road is the tooltip. */
export function closedToastText(name: string, kept?: string | null): string {
  return "Closed “" + name + "”" + (kept ? " · " + kept : "");
}

/** The Close toast's tooltip: the Undo button, and its shortcut. */
export const CLOSED_UNDO_HINT = "Reopen it — click to Undo (Ctrl+Shift+T)";

/** What Delete does, said once for every question (the cleanup story's
 * model: Delete is Close and Put away in one): the folder moves whole to
 * Left over, uncommitted changes and all, the row stays in Recently closed,
 * and Reopen brings it all back, agent included. Never "for good": only
 * Move to Trash in Left over leaves MindFlock. */
const MOVES_ONE = "Ends the session and puts its folder in Left over, uncommitted changes and all; Reopen brings it all back.";

/** Delete's question, wherever it is asked (the menu's inline strip, the
 * corner card): where the folder goes (Left over, uncommitted changes and
 * all, Put back returns it), what happens to the branch, and that the
 * session itself is what can't come back, Close being the keeping
 * alternative. `risk` (components/sidebar/DeleteConfirm, from
 * `GET /api/delete-check`): the branch's commits that are nowhere else — it
 * stays unless the box is ticked (judge 10 daily 5); null: nothing on the
 * branch is lost; "checking": not known yet. */
export function deleteConfirmText(inst: { branch?: string; in_place?: boolean } | undefined, risk?: BranchRisk | null | "checking"): string {
  if (inst?.in_place)
    return "Removes this session. Its folder and branch stay as they are; Close keeps the session to reopen.";
  const branch = inst?.branch ? " “" + inst.branch + "”" : "";
  if (risk === "checking") return MOVES_ONE + " Its branch" + branch + " goes too, unless it has commits that are not merged or pushed; its commits stay in the repository either way.";
  if (risk) return MOVES_ONE + " " + riskLine([risk]);
  return MOVES_ONE + " Its branch" + branch + " goes too; its commits stay in the repository, and Reopen brings the branch back.";
}

/** The row menu's Delete tooltip. A session working in place keeps its
 * folder and branch, so it must not promise to remove them. */
export function deleteMenuTitle(inst: { in_place?: boolean } | undefined): string {
  return inst?.in_place
    ? "Removes it from MindFlock; its folder and branch stay (asks first)"
    : "Puts its folder in Left over, uncommitted changes included, and Reopen brings it all back; a branch with unmerged commits stays unless you tick it (asks first)";
}

/** The bulk bar's Delete question for several sessions: the single-row
 * wording (deleteConfirmText) said for all of them, including that sessions
 * working in place keep their folder and branch. `risks`: as
 * deleteConfirmText's, for all of them (an empty list: nothing is lost). */
export function deleteManyConfirmText(insts: ReadonlyArray<{ branch?: string; in_place?: boolean }>, risks?: readonly BranchRisk[] | "checking"): string {
  if (insts.length <= 1) return deleteConfirmText(insts[0], risks === "checking" ? "checking" : risks ? risks[0] || null : undefined);
  const inPlace = insts.filter((i) => i.in_place).length;
  if (inPlace === insts.length)
    return "Removes these sessions. Their folders and branches stay as they are; Close keeps them to reopen.";
  const where = inPlace ? " (the " + inPlace + " working in place keep theirs)" : "";
  const moves = "Ends these sessions and puts their folders in Left over" + where + ", uncommitted changes and all; Reopen brings each back.";
  if (risks === "checking") return moves + " Their branches go too, unless they have commits that are not merged or pushed; their commits stay in the repository either way.";
  if (risks && risks.length) return moves + " " + riskLine(risks, true);
  return moves + " Their branches go too; their commits stay in the repository, and Reopen brings each branch back.";
}

/** Delete: remove the worktree and the branch. Asks first unless `confirmed`
 * — the row's menu asks on its own inline strip and passes true; the palette
 * and the pane go through the neutral corner card here.
 *
 * Resolves to the sessions holding the folder on a 409 (the caller draws
 * "Folder in use by …" where its button is), `"done"` after a delete, and
 * `null` for anything else (already reported on a card, or not confirmed). */
/** How a confirmed Delete goes: `deleteBranch` (the box "Also delete its
 * branch" was ticked) and `risks` (the branches the question said stay:
 * components/sidebar/DeleteConfirm). Without the tick such a branch stays. */
export interface DeleteHow {
  deleteBranch?: boolean;
  risks?: BranchRisk[];
  /** The question's check had answered when Delete was pressed: `risks`
   * then says for sure which branches stay, so the toast may say the
   * branch went. */
  checked?: boolean;
  /** The person pressed "End them and delete" on the card that named what
   * the Shell tab still runs (a 409 "shell busy"). */
  endShell?: boolean;
  /** The person pressed "Delete anyway" on the card that named programs
   * MindFlock didn't start (a 409 "in use", judge 17): never ended. */
  anyway?: boolean;
}

/** The Delete question with the branch's number and its box: the one
 * components/sidebar/DeleteConfirm draws, registered when that module loads
 * (a lib never imports a component; the main bundle always has it). */
export type AskDelete = (
  titles: readonly string[],
  rows: ReadonlyArray<{ title?: string; branch?: string; in_place?: boolean }>,
  heading: string,
  verb: string,
  onYes: (deleteBranch: boolean, risks: BranchRisk[], checked?: boolean) => void
) => void;
let askDeleteNow: AskDelete | null = null;
export function setAskDelete(ask: AskDelete | null): void {
  askDeleteNow = ask;
}

export async function deleteSession(
  title: string,
  confirmed = false,
  how: DeleteHow = {}
): Promise<"done" | { inUse: string[] } | null> {
  if (!title) return null;
  if (!confirmed) {
    const done = (r: Awaited<ReturnType<typeof deleteSession>>) => {
      const refused = refusedDelete(displayName(title), r);
      if (refused) errorPop(...refused);
    };
    // The question with the branch's number and its box (judge 10 daily 5).
    const row = instances().find((i) => i.title === title);
    if (askDeleteNow)
      askDeleteNow([title], [row || { title }], "Delete " + displayName(title) + "?", "Delete session", (deleteBranch, risks, checked) =>
        void deleteSession(title, true, { deleteBranch, risks, checked }).then(done)
      );
    else
      // Not loaded (a test, a page without the sidebar): the plain question,
      // which says a branch with unmerged commits stays — the server keeps it.
      confirmPop("Delete " + displayName(title) + "?", deleteConfirmText(row, "checking"), [
        { label: "Delete", primary: true, danger: true, run: () => void deleteSession(title, true).then(done) },
      ]);
    return null;
  }
  return (await whileEnding(title, "deleting", () => deleteNow(title, how))) ?? null;
}

async function deleteNow(title: string, how: DeleteHow = {}): Promise<"done" | { inUse: string[] } | null> {
  const name = displayName(title);
  // Read before the delete: the row is gone afterwards.
  const row = instances().find((i) => i.title === title);
  const inPlace = !!row?.in_place;
  // Another computer's session (lib/playbooks isRemote): its folder is in
  // that computer's Left over.
  const elsewhere = row && (row.device || row.title.includes("::")) ? row.device_label || row.device || row.title.split("::")[0] : "";
  // The question was asked and answered; the row and its pane go at the
  // click, as for Close, but the "Deleted" toast waits for the server's
  // answer (it may ask once more first). The server checks the folder is
  // not in use, records the session and answers; the folder and branch are
  // removed behind the answer (a failure there raises its own card). A
  // branch with commits that are nowhere else stays unless the box was
  // ticked (the server keeps it without the word too).
  const before = beginEnd([title]);
  // The branch: one that stays says why; one the check said goes (or the
  // box deleted) says it went and that Put back brings it back.
  const stays = keptBranchText(how.risks || [], !!how.deleteBranch);
  const went = !inPlace && !!row?.branch && !stays && !!how.checked && (!!how.deleteBranch || !(how.risks || []).length);
  const said = deletedToastText(name, inPlace, null, stays || (went ? BRANCH_WENT : ""), elsewhere);
  const openLeftOver = () => {
    leftoversChanged();
    useUi.getState().openDecisions({ tab: "leftovers" });
  };
  let r: EndResult | null = null;
  try {
    const json = { ...(how.deleteBranch ? { delete_branch: true } : {}), ...(how.endShell ? { end_shell: true } : {}), ...(how.anyway ? { anyway: true } : {}) };
    r = await trackEnd(instApi<EndResult>(title, "/cleanup", Object.keys(json).length ? { method: "POST", json } : { method: "POST" }));
  } catch (err) {
    // Nothing was said yet: "Deleted" waits for the server to take the
    // Delete, so a second question (programs still running, a folder in
    // use) comes before any toast, never after one.
    await endRefused(before);
    const busy = shellBusy(err);
    if (busy) {
      // Nothing was changed: the programs are the person's, so the Delete
      // asks once more, naming them (judge 14). Programs MindFlock didn't
      // start are named too, and never ended: "Delete anyway" (judge 17).
      confirmPop("Delete " + name + "?", shellBusyText(busy), [
        onlyOthers(busy)
          ? { label: "Delete anyway", primary: true, danger: true, run: () => void deleteSession(title, true, { ...how, anyway: true }) }
          : { label: "End them and delete", primary: true, danger: true, run: () => void deleteSession(title, true, { ...how, endShell: true }) },
      ]);
      return null;
    }
    const held = folderInUse(err);
    // The row is back, and with it the menu that asked: it says who holds
    // the folder under the row. Anything else goes on a card.
    if (held) return { inUse: held };
    errorPop("Delete failed", closeFailedText(err, name));
    return null;
  }
  // Taken: the row went at the click; now the toast says where the folder
  // went (the move itself runs behind the answer).
  toast(said, inPlace || elsewhere ? undefined : { action: { label: OPEN_LEFT_OVER, onClick: openLeftOver } });
  const kept = keptRunningText(r);
  if (kept) toast(kept, { duration: 5000 });
  // The folder is put away behind the answer: Left over reads it now.
  if (!inPlace && !elsewhere) leftoversChanged();
  await endSettled([title]);
  return "done";
}

/** The Delete toast's words, said once the server took the Delete: where the folder went
 * (Left over, on the computer the session ran on: `elsewhere`, that
 * computer's name, for a session of another computer), and a branch that
 * stays because its commits are nowhere else (`branchKept`, lib/deleteCheck
 * keptBranchText). A session working in place keeps its folder and branch
 * (deleteConfirmText says so before), so it must not say they went. */
export function deletedToastText(name: string, inPlace: boolean, kept?: string | null, branchKept?: string, elsewhere?: string): string {
  return (
    "Deleted " +
    name +
    (inPlace ? " — its folder and branch were kept" : ": its folder is in Left over" + (elsewhere ? " on " + elsewhere : "") + (branchKept ? "; " + branchKept : "")) +
    (kept ? " · " + kept : "")
  );
}

/** The Delete toast's words for a branch that went with the session. */
export const BRANCH_WENT = "its branch went too, and Put back brings it back";

/** The Delete toast's button: Left over, where Put back is (this
 * computer's; another computer's Left over is opened there). */
export const OPEN_LEFT_OVER = "Open Left over";

export interface ClosedEntry {
  id: string;
  title: string;
  closed_at: number | string;
  exists: boolean;
}

const closedWhen = (x: ClosedEntry) => {
  const n = typeof x.closed_at === "number" ? x.closed_at : Date.parse(x.closed_at);
  return isNaN(n) ? 0 : n;
};

let undoBusy = false;

/** The newest Recently closed entry for each of `titles` (a title closed
 * twice has two entries; the latest is the one just closed). Titles with no
 * entry are left out. */
export function newestEntries(list: ClosedEntry[], titles: string[]): ClosedEntry[] {
  const out: ClosedEntry[] = [];
  for (const t of titles) {
    const ent = list.filter((e) => e.title === t).sort((a, b) => closedWhen(b) - closedWhen(a))[0];
    if (ent) out.push(ent);
  }
  return out;
}

/** "1 session", "3 sessions": a count of sessions, in words. */
export function sessionsWord(n: number): string {
  return n + (n === 1 ? " session" : " sessions");
}

/** The toast after reopening several at once: "Reopened 3 sessions", plus
 * what could not come back. */
export function reopenedManyText(reopened: number, failed: number): string {
  const head = reopened === 1 ? "Reopened 1 session" : "Reopened " + reopened + " sessions";
  return failed ? head + " · " + failed + " could not be reopened" : head;
}

/** Reopen one Recently closed entry, its row drawn at once as a create's
 * (the server may number the title). Throws what the server answered; the
 * pending row is dropped first. */
async function reopenEntry(ent: ClosedEntry): Promise<Instance> {
  // It is coming back under the name it was closed with: that name is no
  // longer "ending", or its new row would be filtered out of the list.
  if (ent.title) clearEnding(ent.title);
  const guess = addPendingSession(ent.title || "session", "", true);
  try {
    const inst = await api<Instance>("/api/recently-closed/" + encodeURIComponent(ent.id) + "/reopen", {
      method: "POST",
    });
    landPendingSession(guess, inst);
    return inst;
  } catch (err) {
    failPendingSession(guess);
    throw err;
  }
}

/** What a reopen says: the same words from Recently closed, Favorites and
 * Ctrl+Shift+T. */
export function reopenedText(title: string): string {
  return "Reopened " + (title ? displayName(title) : "session");
}

/** Reopen from a list of closed sessions (Recently closed, Favorites, a past
 * session): the row shows at the click, the pop-up has already gone, and the
 * session is in front when the server answers. A reopen the server refuses
 * takes the row back and says why; `onFail` lets the caller re-read its list.
 * → the reopened session, or null when it could not come back. */
export async function reopenFromList(ent: { id: string; title?: string }, onFail?: () => void): Promise<Instance | null> {
  try {
    const inst = await reopenEntry({ id: ent.id, title: ent.title || "" } as ClosedEntry);
    void refreshRecentlyClosed();
    void refreshInstances();
    if (inst?.title) selectSession(inst.title);
    toast(reopenedText(inst?.title || ent.title || ""));
    return inst;
  } catch (err) {
    void refreshInstances();
    errorPop("Reopen failed", errMsg(err));
    onFail?.();
    return null;
  }
}

/** Reopen several rows ticked in Recently closed at once (walk F21: three
 * meant opening the list three times, each Reopen closing it): their rows
 * show at the click, one toast says how many came back, and the ones that
 * could not say why. → the reopened sessions. */
export async function reopenManyFromList(ents: readonly { id: string; title?: string }[]): Promise<Instance[]> {
  const back: Instance[] = [];
  const errs: string[] = [];
  await Promise.all(
    ents.map(async (ent) => {
      try {
        back.push(await reopenEntry({ id: ent.id, title: ent.title || "" } as ClosedEntry));
      } catch (err) {
        errs.push(displayName(ent.title || "session") + " — " + errMsg(err));
      }
    })
  );
  void refreshRecentlyClosed();
  void refreshInstances();
  if (back[0]?.title) selectSession(back[0].title);
  toast(reopenedManyText(back.length, errs.length), errs.length ? { duration: 5000 } : undefined);
  if (errs.length) errorPop("Reopen failed for " + sessionsWord(errs.length), errs.join("; "));
  return back;
}

/** Undo for a bulk Close: reopen every one of `titles` from Recently closed,
 * and take them off the Ctrl+Shift+T stack (they are back). */
export async function reopenClosed(titles: string[]) {
  if (!titles.length || undoBusy) return;
  undoBusy = true;
  try {
    // An Undo pressed before the close has landed: wait for it, or the
    // entries to reopen are not there yet.
    await endsSettled();
    let list: ClosedEntry[];
    try {
      const data = await api<ClosedEntry[]>("/api/recently-closed");
      list = Array.isArray(data) ? data : [];
    } catch (err) {
      errorPop("Reopen failed", errMsg(err));
      return;
    }
    const ents = newestEntries(list, titles);
    for (const t of titles) {
      const at = closeUndo.lastIndexOf(t);
      if (at >= 0) closeUndo.splice(at, 1);
    }
    let ok = 0;
    let failed = titles.length - ents.length;
    const errs: string[] = [];
    await Promise.all(
      ents.map(async (ent) => {
        if (!ent.exists) {
          failed++;
          errs.push(displayName(ent.title) + " — its worktree is gone");
          return;
        }
        try {
          await reopenEntry(ent);
          ok++;
        } catch (err) {
          failed++;
          errs.push(displayName(ent.title) + " — " + errMsg(err));
        }
      })
    );
    void refreshRecentlyClosed();
    await refreshInstances();
    toast(reopenedManyText(ok, failed), failed ? { duration: 5000 } : undefined);
    if (errs.length) errorPop("Reopen failed for " + sessionsWord(errs.length), errs.join("; "));
  } finally {
    undoBusy = false;
  }
}

/** Ctrl+Shift+T: reopen exactly the session you last closed; fall back to the
 * newest reopenable entry. A gone worktree is reported, not skipped over. */
export async function undoLastClose() {
  if (undoBusy) return;
  undoBusy = true;
  try {
    // The close this undoes may still be on its way (the toast and its Undo
    // show at the click): wait for it, then look for its entry.
    await endsSettled();
    let list: ClosedEntry[];
    try {
      const data = await api<ClosedEntry[]>("/api/recently-closed");
      list = Array.isArray(data) ? data : [];
    } catch {
      return;
    }
    if (!list.length) {
      toast("Nothing to reopen", { icon: "st-idle" });
      return;
    }
    let ent: ClosedEntry | null = null;
    while (closeUndo.length && !ent) {
      const t = closeUndo.pop();
      const matches = list
        .filter((e) => e.title === t)
        .sort((a, b) => closedWhen(b) - closedWhen(a));
      if (matches.length) ent = matches[0];
    }
    if (!ent) ent = [...list].sort((a, b) => closedWhen(b) - closedWhen(a))[0];
    if (!ent) {
      toast("Nothing to reopen", { icon: "st-idle" });
      return;
    }
    if (!ent.exists) {
      toast("Can’t reopen “" + (ent.title ? displayName(ent.title) : "session") + "” — its worktree is gone", {
        duration: 5000,
      });
      return;
    }
    try {
      const inst = await reopenEntry(ent);
      void refreshRecentlyClosed();
      await refreshInstances();
      if (inst?.title) selectSession(inst.title);
      toast("Reopened " + (ent.title ? displayName(ent.title) : "session"));
    } catch (err) {
      errorPop("Reopen failed", errMsg(err));
    }
  } finally {
    undoBusy = false;
  }
}

/** L7: remove a session whose workspace directory vanished. Asks first on a
 * neutral card (the desktop app has no confirm(): it silently meant "no", so
 * Clean up did nothing there); the card's button re-enters `confirmed`. */
export async function cleanupMissing(title: string, confirmed = false) {
  if (!title) return;
  if (!confirmed) {
    confirmPop(
      "Delete “" + displayName(title) + "”?",
      "Its workspace folder no longer exists — this removes the dead session.",
      [{ label: "Delete", primary: true, danger: true, run: () => void cleanupMissing(title, true) }]
    );
    return;
  }
  // The row goes now, and a poll that lands during the DELETE does not put
  // it back (the same guard as Close and Delete).
  const before = beginEnd([title]);
  let r: EndResult | null = null;
  try {
    r = await trackEnd(instApi<EndResult>(title, "", { method: "DELETE" }));
  } catch (err) {
    await endRefused(before); // restore the row — the session still exists
    const held = folderInUse(err);
    if (held) errorPop("Can't delete " + displayName(title), folderInUseText(held));
    else errorPop("Delete failed", closeFailedText(err, displayName(title)));
    return;
  }
  const kept = keptRunningText(r);
  toast("Session removed" + (kept ? " · " + kept : ""), kept ? { duration: 5000 } : undefined);
  await endSettled([title]);
}

/** A brand-new session must not wear a dead one's name.
 *
 * Renames are client-side aliases keyed by title, and they deliberately OUTLIVE
 * the session — a closed session can be reopened (Ctrl+Shift+T) and should come
 * back with the name the user gave it. The cost is that a REUSED title inherits
 * the alias: duplicating hit this every time, because the second `foo-copy`
 * picked up whatever the first `foo-copy` had been renamed to, and the new row
 * read as some unrelated session from last week. So creating a title drops any
 * alias left over for it. */
export function clearStaleAlias(title: string) {
  const ui = useUi.getState();
  if (title && ui.aliases[title]) ui.setAlias(title, "");
}

/** Optimistic "provisioning" row for create/duplicate/reopen (mirrors the
 * server's _unique_title numbering). It waits in the cache until the instances
 * snapshot lists the session — under the guess or a title the server numbered
 * from `bare` — for up to `PENDING_TTL_MS` (state/queries.ts `mergePending`);
 * `landPendingSession` swaps in the create's answer. */
export function addPendingSession(bare: string, device = "", keepAlias = false): string {
  // A session being started on another device waits in THAT device's group,
  // under the namespaced title it will arrive with.
  const base = device ? device + "::" + bare : bare;
  const taken = new Set(instances().map((i) => i.title));
  let title = base;
  if (taken.has(base)) {
    let i = 2;
    while (taken.has(base + "-" + i)) i++;
    title = base + "-" + i;
  }
  // A reopen comes back with the name it was given (see clearStaleAlias).
  if (!keepAlias) clearStaleAlias(title);
  const pending = {
    title,
    status: "loading",
    pending_create: true,
    pending_at: Date.now(),
    pending_base: base,
    ...(device ? { device, display_title: title.slice(device.length + 2) } : {}),
  } as unknown as Instance;
  queryClient.setQueryData<Instance[]>(["instances"], (prev) => [...(prev || []), pending]);
  return title;
}

/** A create's optimistic row, under `name` — the name the server will give
 * it (newSession.pendingTitleFor). With no name to give it, NO row: the
 * owner's rule is that a row called "untitled" never appears during a
 * create, so a "Creating…" toast stands in and the real row shows when the
 * server answers. → the guess, "" when no row was added (land/fail it only
 * when non-empty). */
export function startPendingCreate(name: string, device = ""): string {
  const n = (name || "").trim();
  if (!n) {
    toast("Creating…");
    return "";
  }
  return addPendingSession(n, device);
}

/** The create answered: its row replaces the optimistic one for `guess` (one
 * box, under the real title), still waiting for the snapshot to list it. */
export function landPendingSession(guess: string, inst: Instance | null | undefined) {
  if (!inst?.title) return;
  // Another device answers under its BARE title, while the row arrives here as
  // `device::title`: the guess waits for the poll (it matches by base) instead.
  if (guess.includes("::") && !inst.title.includes("::")) return;
  queryClient.setQueryData<Instance[]>(["instances"], (prev) => landPendingRow(prev || [], guess, inst, Date.now()));
}

export function failPendingSession(title: string) {
  queryClient.setQueryData<Instance[]>(["instances"], (prev) =>
    (prev || []).filter(
      (i) => !((i as unknown as { pending_create?: boolean }).pending_create && i.title === title)
    )
  );
  // A duplicate reserves the guessed title a slot in the sidebar order so the
  // row doesn't land at the bottom and then jump. If the create failed there
  // is no session to hold it — and the name is one the NEXT duplicate of the
  // same window will be handed, which would inherit a slot it never earned.
  dropFromOrder(title);
}

/** Forget a title that never became a session. */
function dropFromOrder(title: string) {
  const ui = useUi.getState();
  if (title && ui.order.includes(title)) ui.setOrder(ui.order.filter((t) => t !== title));
}

/** Put a freshly created session directly beneath the one it came from.
 *
 * The saved order is sparse — it only holds what has been dragged or placed —
 * so it is merged with the live list first, into exactly the arrangement
 * `orderedInstances` renders: saved slots in their saved order, then everything
 * it has never seen in server order.
 *
 * Deliberately a MERGE rather than that function's `nextOrder`. nextOrder is
 * the live list and nothing else, so persisting it would quietly erase the
 * saved slot of every session missing from the current snapshot — a remote
 * device that happens to be asleep, for one, whose rows would then come back at
 * the bottom in server order with nothing the user did to explain it.
 *
 * Both titles have to be live. A remote row's copy is answered by the device
 * that owns it, under its own BARE title rather than the `device::title` the
 * rail shows, and placing that would persist a slot for a session this browser
 * has never seen. */
function placeAfter(title: string, after: string) {
  const ui = useUi.getState();
  const live = instances().map((i) => i.title);
  if (!live.includes(title) || !live.includes(after)) return;
  const seen = new Set(ui.order);
  const merged = ui.order.concat(live.filter((t) => !seen.has(t)));
  const next = orderWithAfter(merged, title, after);
  if (next !== merged) ui.setOrder(next);
}

/** Copy a window: a second session sharing this one's worktree.
 *
 * The copy lands directly under its source, twice: once for the optimistic
 * provisioning row, so it doesn't appear at the bottom and then jump, and
 * again for the real title the server picked, which can differ from the guess. */
/** A copy's title, the server's `_copy_title`: the family name plus the
 * lowest free `-N` (N ≥ 2). `bot` → `bot-2`; with `bot` and `bot-3` open,
 * copying either → `bot-2`; `bot7-2` → `bot7-3`. A trailing `-2`…`-99` is a
 * copy number; a longer one is part of the name (`sc-25355` → `sc-25355-2`). */
export function copyTitle(title: string, taken: ReadonlySet<string>): string {
  const m = /^(.+)-([2-9]|[1-9]\d)$/.exec(title);
  const base = m ? m[1] : title;
  let i = 2;
  while (taken.has(base + "-" + i)) i++;
  return base + "-" + i;
}

export async function copySession(title: string) {
  if (!title) return;
  // Named after what it shows (a rename is its name), free as a title and as
  // a shown name — the server's copy_instance does the same.
  const titles = instances().map((i) => i.title);
  const guess = addPendingSession(copyTitle(displayName(title), new Set([...titles, ...titles.map((t) => displayName(t))])));
  placeAfter(guess, title);
  try {
    // A person's start: while memory is low the server asks first
    // (lib/memoryConfirm), and Start anyway resends it.
    const inst = await withMemoryConfirm("a duplicate of " + displayName(title), (anyway) =>
      instApi<Instance>(title, "/copy", anyway ? { json: { start_anyway: true } } : { method: "POST" })
    );
    // The server picks the real title (_copy_title), which can differ from
    // the optimistic guess — so clear that one's alias too.
    if (inst?.title) clearStaleAlias(inst.title);
    landPendingSession(guess, inst);
    await refreshInstances();
    if (inst?.title) {
      // The guessed title reserved a slot; if the server picked a different
      // one, that slot belongs to nothing.
      if (inst.title !== guess) dropFromOrder(guess);
      placeAfter(inst.title, title);
      selectSession(inst.title);
    }
  } catch (err) {
    failPendingSession(guess);
    if (!isMemoryCancel(err)) errorPop("Duplicate failed", errMsg(err));
  }
}

/** The body of POST /branch: the new row plus how it was cut. */
interface BranchResult extends Instance {
  branched_from?: string;
  base_branch?: string;
  /** The source had uncommitted changes and they came along. */
  carried?: boolean;
}

/** Branch a session: a NEW session in its own worktree, on a new branch cut
 * from this one's current HEAD, carrying a copy of its uncommitted changes
 * (the source is untouched). Lands under its source and takes focus, the
 * same way a Duplicate does; a refusal (not a git repo, still starting, …) is
 * an error card with the server's reason. */
export async function branchSession(title: string) {
  if (!title) return;
  const guess = addPendingSession(title + "-branch");
  placeAfter(guess, title);
  try {
    // A person's start, like Duplicate: while memory is low the server asks
    // first (lib/memoryConfirm), and Start anyway resends it.
    const inst = await withMemoryConfirm("a branch of " + displayName(title), (anyway) =>
      instApi<BranchResult>(title, "/branch", anyway ? { json: { start_anyway: true } } : { method: "POST" })
    );
    if (inst?.title) clearStaleAlias(inst.title);
    landPendingSession(guess, inst);
    await refreshInstances();
    if (inst?.title) {
      if (inst.title !== guess) dropFromOrder(guess);
      placeAfter(inst.title, title);
      selectSession(inst.title);
      toast(
        `Branched ${displayName(title)} → ${inst.title}` +
          (inst.carried ? " with its uncommitted changes" : ""),
        { duration: 4000 }
      );
    }
  } catch (err) {
    failPendingSession(guess);
    if (!isMemoryCancel(err)) errorPop("Branch failed", errMsg(err));
  }
}

/* --- Moving a session ------------------------------------------------------
 * POST /api/instances/{title}/move {dest, force} → 202 {title, from, to}: the
 * agent pauses, its folder moves to `dest`, and it resumes there; the
 * outcome arrives as `session.moved` / `session.move_failed` (state/queries
 * onSessionMoved / onSessionMoveFailed). docs/flights.md "Moving a session". */

/** Move to a folder… — the session ⋯ menu's item: opens MoveSessionDialog. */
export function openMoveSession(title: string) {
  if (title) useUi.getState().openDialogFor("move", title);
}

/** The refusals the move route names (its 400/404/409 `error`). */
export type MoveRefusal = "working" | "exists" | "in_flight" | "remote" | "bad_dest" | "unknown_session";

/** The dialog's own line for a 409 `working` (its checkbox is the remedy). */
export const MOVE_MID_TURN = "The agent is in the middle of a task — tick the box to move anyway";

const MOVE_REFUSALS: Record<MoveRefusal, string> = {
  working: MOVE_MID_TURN + ".",
  exists: "Something is already at that path — pick a folder that doesn't exist yet.",
  in_flight: "Its route is running — pause it first, or tick the box to move anyway.",
  remote: "That session lives on another computer — move it from there.",
  bad_dest: "Give a full path to a new folder outside the session's own.",
  unknown_session: "MindFlock couldn't find that session — it may have just been removed.",
};

/** Which refusal a failed move is ("" for anything else: a 500, a network
 * error). The route names it in `error` (or `code`). */
export function moveRefusal(err: unknown): MoveRefusal | "" {
  if (!(err instanceof ApiError)) return "";
  const body = err.body as { error?: unknown; code?: unknown } | null;
  for (const v of [body?.error, body?.code]) if (typeof v === "string" && v in MOVE_REFUSALS) return v as MoveRefusal;
  return "";
}

/** The sentence a failed move says: the server's own, unless all it sent is
 * the bare code. */
export function moveErrorText(err: unknown): string {
  const code = moveRefusal(err);
  const msg = errMsg(err);
  return code && (!msg || msg === code) ? MOVE_REFUSALS[code] : msg;
}

export type MoveResult = { ok: true; to: string } | { ok: false; refusal: MoveRefusal | ""; message: string };

/** Ask the server to move `title`'s folder to `dest`. Accepted: the row says
 * "moving…" until the event, and a toast says it started. A 409 `working`
 * without `force` is the dialog's to answer (its checkbox); every other
 * failure goes on the error card. */
export async function moveSession(title: string, dest: string, force = false): Promise<MoveResult> {
  const name = windowName(title);
  let r: { to?: string } | null = null;
  try {
    r = await instApi<{ title?: string; from?: string; to?: string }>(title, "/move", { method: "POST", json: { dest, force } });
  } catch (err) {
    const refusal = moveRefusal(err);
    const message = moveErrorText(err);
    if (!(refusal === "working" && !force)) errorPop(`Moving “${name}” failed`, message);
    return { ok: false, refusal, message };
  }
  markMoving(title);
  toast(`Moving “${name}”…`);
  return { ok: true, to: r?.to || dest };
}

/** Ask the server to put `title` in a fresh worktree of `repo` ("Move to
 * repo…"; POST /move-to-repo). Accepted: the row says "moving…" until the
 * event (`session.moved` with `carried`, or `session.move_failed`). A 409
 * `working` without `force` is the dialog's to answer; every other failure
 * goes on the error card. */
export async function moveToRepoSession(title: string, repo: string, force = false): Promise<MoveResult> {
  const name = windowName(title);
  let r: { to?: string } | null = null;
  try {
    r = await instApi<{ title?: string; from?: string; to?: string }>(title, "/move-to-repo", {
      method: "POST",
      json: { repo_path: repo, force },
    });
  } catch (err) {
    const refusal = moveRefusal(err);
    const message = moveErrorText(err);
    if (!(refusal === "working" && !force)) errorPop(`Moving “${name}” into a repo failed`, message);
    return { ok: false, refusal, message };
  }
  markMoving(title);
  toast(`Moving “${name}” into ${repo.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || repo}…`);
  return { ok: true, to: r?.to || repo };
}

/** Commit… — the table's Commit action (lib/sessionActionTable): opens the
 * Commit dialog, whose submit calls commitNow. */
export function commitSession(title: string) {
  if (!requireGit() || !title) return;
  useUi.getState().openDialogFor("commit", title);
}

/** POST /commit with the typed message. `proceedAnyway` is the second click
 * past a red-zone warning (zones warn at a commit, they never block it). */
export async function commitNow(title: string, message: string, proceedAnyway = false): Promise<void> {
  await instApi(title, "/commit", { json: { message, ...(proceedAnyway ? { proceed_anyway: true } : {}) } });
}

/* --- Red-zone gate ----------------------------------------------------------
 * push-branch / make-pr / merge-pr refuse with 409 when the branch carries
 * changes inside a red zone (`red_zone_breaches` in the body). The override is
 * an explicit second click on an inline card — never confirm(), which the
 * Electron app does not implement (it would silently mean "no"). */

export interface RedZoneBreachHit {
  path: string;
  pattern: string;
  zone_id?: string | null;
  /** "green" = changed outside the session's green (only-here) scope. */
  kind?: string;
}

/** The breaches a red-zone 409 carries, or null for any other failure. */
export function redZoneBreaches(err: unknown): RedZoneBreachHit[] | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { red_zone_breaches?: unknown } | null;
  const list = body && Array.isArray(body.red_zone_breaches) ? (body.red_zone_breaches as RedZoneBreachHit[]) : null;
  return list && list.length ? list : null;
}

/** Explain the block and offer the two ways out: look at it on the map, or do
 * it anyway for this one action. */
export function offerRedZoneOverride(
  title: string,
  verb: "Push" | "Open PR" | "Merge",
  breaches: RedZoneBreachHit[],
  retry: () => void
) {
  const n = breaches.length;
  const shown = breaches
    .slice(0, 5)
    .map((b) => b.path + (b.pattern && b.pattern !== b.path ? " (" + b.pattern + ")" : ""))
    .join(" · ");
  // A green (only-here) breach is a file changed OUTSIDE the scope, not a
  // protected file — say which one it is.
  const green = breaches.every((b) => b.kind === "green");
  errorPop(
    green ? `${verb} blocked — changes outside the green zone` : `${verb} blocked — red zone changed`,
    `${displayName(title)} changed ${n} ${green ? "file" + (n === 1 ? "" : "s") + " outside its scope" : "protected file" + (n === 1 ? "" : "s")}: ${shown}` +
      (n > 5 ? ` · and ${n - 5} more` : "") +
      ". Revert them (the agent can: “revert your changes to …”), or override for this " +
      verb.toLowerCase() +
      " only.",
    [
      {
        label: "Open map",
        run: () => useUi.getState().openMap(title, { section: "breaches", path: breaches[0]?.path }),
      },
      {
        label: verb + " anyway",
        primary: true,
        title: "Override the zone gate for this one " + verb.toLowerCase(),
        run: retry,
      },
    ]
  );
}

/** The push route's 409 `diverged` answer — the remote branch moved on (a
 * teammate, or you on another machine, pushed to it) — or null. */
export interface DivergedPush {
  error: string;
  remote: string;
  branch: string;
  behind: number;
  authors: string[];
}

export function divergedPush(err: unknown): DivergedPush | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const b = err.body as Partial<DivergedPush> & { diverged?: unknown } | null;
  if (!b || typeof b !== "object" || b.diverged !== true) return null;
  return {
    error: String(b.error || err.message),
    remote: String(b.remote || "origin"),
    branch: String(b.branch || ""),
    behind: Number(b.behind) || 0,
    authors: Array.isArray(b.authors) ? b.authors.map(String) : [],
  };
}

/** The diverged card's "Rebase onto <remote>/<branch> and push": POST
 * /rebase-remote (one fetch, then a rebase onto exactly that commit; on a conflict the server aborts and the
 * tree is as it was), then the same push again. Never a force-push. */
/** The headline of a rebase that stopped: the server aborts a conflicted
 * rebase (nothing changed) unless the abort itself failed (`mid_rebase`:
 * the worktree is left partway). Pure. */
export function rebaseStoppedWords(err: unknown): string {
  const body = (err as { body?: unknown })?.body;
  const mid = !!body && typeof body === "object" && (body as { mid_rebase?: unknown }).mid_rebase === true;
  return mid ? "Rebase stopped partway — its worktree is still mid-rebase" : "Rebase stopped — nothing changed";
}

/** Rebase onto `remote`, then push. False when the rebase stopped (the
 * server's own words in the card), so a caller that answered with it (a
 * Needs you card) keeps its question; true once the push was started. */
export async function rebaseRemoteAndPush(
  title: string,
  remote: string,
  force = false,
  overrideRedZones = false
): Promise<boolean> {
  try {
    const r = await instApi<{ row?: Instance | null }>(title, "/rebase-remote", { json: { remote } });
    if (r?.row?.title) patchInstance(title, r.row);
  } catch (err) {
    errorPop(rebaseStoppedWords(err), displayName(title) + ": " + errMsg(err));
    void freshStage(title);
    return false;
  }
  await pushSession(title, force, overrideRedZones);
  return true;
}

/** Lanes the Commit dialog opens on, one use each ("Commit and push" from
 * the uncommitted-files question). */
export const commitLaneHint = new Map<string, "push">();

export async function pushSession(title: string, force = false, overrideRedZones = false, leaveUncommitted = false): Promise<void> {
  if (!title || !requireGit()) return;
  // Push sends only what is committed: ask before leaving work behind.
  const warn = leaveUncommitted ? null : pushWarning(instances().find((i) => i.title === title), displayName(title));
  if (warn) {
    confirmPop(
      warn.title,
      warn.detail,
      [
        {
          label: COMMIT_AND_PUSH,
          primary: true,
          title: "Write the commit message; it commits, then pushes",
          run: () => {
            commitLaneHint.set(title, "push");
            commitSession(title);
          },
        },
        {
          label: PUSH_COMMITTED_ONLY,
          title: "Push the commits there are; the uncommitted changes stay here",
          run: () => void pushSession(title, force, overrideRedZones, true),
        },
      ],
      "Cancel"
    );
    return;
  }
  selectSession(title, { noKeyboard: true });
  // Push/PR/merge have no stage of their own until the RESULT is observable, so
  // without this marker the header showed the previous step for seconds and people
  // pressed the button twice.
  markStep(title, "push");
  try {
    const body: Record<string, unknown> = {};
    if (force) body.force = true;
    if (overrideRedZones) body.override_red_zones = true;
    await instApi(title, "/push-branch", { json: body });
  } catch (err) {
    const rz = redZoneBreaches(err);
    const div = divergedPush(err);
    if (div) {
      // Someone else pushed to this branch: offer to replay this session's
      // commits on top of theirs, then push. The card names the session (the
      // same dedupe reason as the check gate's below).
      clearStep(title);
      const where = div.remote + "/" + div.branch;
      confirmPop(
        "Push blocked — " + where + " moved on",
        displayName(title) + ": " + div.error + ". Rebase its commits onto " + where + " and push?",
        [
          {
            label: "Rebase onto " + where + " and push",
            primary: true,
            title: "git fetch " + div.remote + " " + div.branch + ", rebase onto exactly that commit, then push (never a force-push)",
            run: () => void rebaseRemoteAndPush(title, div.remote, force, overrideRedZones),
          },
        ],
        "Cancel"
      );
    } else if (rz) {
      clearStep(title);
      offerRedZoneOverride(title, "Push", rz, () => void pushSession(title, force, true, true));
      // Falls through to freshStage below: that re-read is what repaints the
      // header off the cleared "pushing" marker.
    } else if ((err as Error).message === "checks haven't passed for this commit") {
      // O3 soft gate: checks haven't passed — offer an explicit override on
      // an inline card (confirm() is a silent "no" in the desktop app). A
      // red-zone override already given still applies to the re-push.
      // The card names its session: errorPop drops a card whose title+detail
      // is already on screen, so a nameless one meant a second blocked push
      // reused the first card — and its Push anyway pushed the OTHER session.
      clearStep(title);
      errorPop(
        "Push blocked — checks haven't passed",
        displayName(title) + "'s commit has no passing check run (see the Checks failed chip on its row). Override for this push only?",
        [
          {
            label: "Push anyway",
            primary: true,
            title: "Push " + displayName(title) + " past the check gate",
            run: () =>
              void (overrideRedZones ? pushSession(title, true, true, true) : pushSession(title, true, false, true)),
          },
        ]
      );
      return;
    } else {
      clearStep(title);
      errorPop("Push failed", errMsg(err));
    }
  }
  // The old `setTimeout(refreshInstances, 1000)` could not observe anything: the
  // server serves GET /api/instances from its tick snapshot for up to 10s. Read
  // the one session fresh instead — and the server's push watcher republishes the
  // moment the branch reaches origin, so "Make PR" appears without another poll.
  void freshStage(title);
}

/** POST /reset-stage — the ↺ control: put this window back to idle.
 *
 * Nothing git-facing happens; the server records a display pin it releases as
 * soon as the worktree moves, and hands back the recomputed row. The local echo
 * (markLoopReset) flips the header on the press so the click feels immediate,
 * and expires by itself if the request never lands.
 *
 * `cleared` names the previous cycle's leftovers the server took down with it
 * (a halted fast-track, a stale check result) — worth saying out loud, since
 * they are badges the user can see disappear. */
export async function resetStage(title: string, opts?: { quiet?: boolean }) {
  if (!title || !requireGit()) return;
  markLoopReset(title);
  try {
    // `method` is NOT optional here: api() only upgrades to POST when a `json`
    // body is passed, and this route needs none — omitting it sent a GET, which
    // the static fallback answers with a 404 ("Not Found") rather than a 405.
    const r = await instApi<{ row?: Instance | null; cleared?: string[] }>(
      title,
      "/reset-stage",
      { method: "POST" }
    );
    if (r?.row?.title) patchInstance(title, r.row);
    const cleared = r?.cleared || [];
    // `quiet` is for the automatic reset that follows a successful Make PR: the
    // user just got a PR tab and a toast about it, and a second toast narrating
    // a header that reset itself is noise.
    if (!opts?.quiet)
      toast(
        "Back to idle" + (cleared.length ? " — also cleared " + cleared.join(" + ") : "")
      );
  } catch (err) {
    clearLoopReset(title);
    toast("Could not reset this session: " + errMsg(err), { duration: 6000 });
  }
}

export async function ideSession(title: string, quiet = false) {
  if (!title) return;
  try {
    await instApi(title, "/ide", { method: "POST" });
  } catch (err) {
    if (quiet) toast(ideName() + ": " + errMsg(err), { duration: 7000 });
    else errorPop(ideName() + " failed", errMsg(err));
  }
}

/** The words after Show in herdr (exported for tests). The browser can't
 * raise the herdr window, so they say where to look. */
export const SHOWN_IN_HERDR = "Its pane is in front in herdr. Switch to your herdr window.";

/** Bring the session's pane to the front in herdr (docs/herdr.md). */
export async function showInHerdr(title: string) {
  try {
    await instApi(title, "/show-in-herdr", { method: "POST" });
    toast(SHOWN_IN_HERDR);
  } catch (err) {
    errorPop("Couldn’t show it in herdr", errMsg(err));
  }
}

/** Open the Make-PR dialog (branch picker). The dialog calls submitMakePr with
 * the chosen base — so every entry point (button, palette, keymap, stage pill)
 * asks which branch to merge into first. */
export function makePrSession(title: string) {
  if (!title || !requireGit()) return;
  // Known before the form: no remote, so no pull request (it used to fail
  // only after the form was filled, with a passing toast).
  const block = prBlock(instances().find((i) => i.title === title), displayName(title));
  if (block) {
    errorPop(block.title, block.detail);
    return;
  }
  useUi.getState().openDialogFor("make-pr", title);
}

/** Actually open the PR into `base` (empty = let the server decide). Called by
 * the Make-PR dialog once the user picks a branch.
 *
 * The server always answers 200. `ok: false` is the "I pushed your branch but
 * I can't file the PR for you" case (no gh, no token): it comes with a
 * prefilled `compare_url`, so we send the user straight there rather than
 * showing them a modal about a CLI they never asked for. */
export async function submitMakePr(title: string, base: string, overrideRedZones = false) {
  if (!title || !requireGit()) return;
  markStep(title, "pr");
  try {
    const body: Record<string, unknown> = {};
    if (base) body.base = base;
    if (overrideRedZones) body.override_red_zones = true;
    const r = await instApi<MakePrResult>(title, "/make-pr", { json: body });
    if (r && r.ok === false) {
      // Not opened, and nothing more is on its way: "opening PR" ends here
      // (it stood in the header until its two-minute limit).
      clearStep(title);
      const msg = r.message || PR_REMEDY;
      if (r.compare_url) offerUrl(r.compare_url, "Opened GitHub’s compare page — " + msg);
      else
        errorPop("Pull request not opened", displayName(title) + ": " + msg, [
          {
            label: "Open Settings › Connections",
            primary: true,
            run: () => openSettings("connections"),
          },
        ]);
    } else {
      // We are past an await, so a bare window.open is popup-blocked and the
      // PR opened in silence: offerUrl says so, and falls back to a click.
      const said =
        (r?.note ? "PR already open for " : "Opened PR for ") +
        displayName(title) +
        (r?.base_note ? ". " + r.base_note : "");
      if (r?.url) offerUrl(r.url, said);
      else toast(said);
      // PR is open — restart the guided cycle: put the pill back to idle so the
      // button reads "Commit…" again and the commit→push→PR loop can repeat in
      // this session. Server-side (the same route the ↺ button uses), so it also
      // survives a reload and reaches /m; it self-clears once the worktree moves.
      await resetStage(title, { quiet: true });
    }
  } catch (err) {
    clearStep(title);
    const rz = redZoneBreaches(err);
    if (rz) offerRedZoneOverride(title, "Open PR", rz, () => void submitMakePr(title, base, true));
    else errorPop("Open PR failed", errMsg(err));
  }
  await freshStage(title);
}

/** Merge the branch's PR. Same shape as make-pr: `ok: false` + `pr_url` means
 * "merge it yourself on GitHub", which is a link, not a failure. */
export async function mergeSession(title: string, overrideRedZones = false, confirmed = false) {
  if (!title || !requireGit()) return;
  // Asked on a neutral inline card (confirm() is a silent "no" in the desktop
  // app, so Merge did nothing there); its button re-enters `confirmed`. The
  // red-zone override re-entry skips the question: its click on the card IS
  // the answer.
  if (!overrideRedZones && !confirmed) {
    confirmPop(
      "Merge this PR?",
      displayName(title) + "'s pull request merges on GitHub — this can't be undone from MindFlock.",
      [{ label: "Merge PR", primary: true, run: () => void mergeSession(title, false, true) }]
    );
    return;
  }
  markStep(title, "merge");
  try {
    const r = await instApi<MergePrResult>(
      title,
      "/merge-pr",
      overrideRedZones ? { json: { override_red_zones: true } } : { method: "POST" }
    );
    if (r && r.ok === false) {
      const msg = r.message || PR_REMEDY;
      if (r.pr_url) offerUrl(r.pr_url, "Opened the PR on GitHub to merge there — " + msg);
      else toast(msg, { duration: 9000 });
    } else {
      toast(mergedText(displayName(title), r?.base));
    }
  } catch (err) {
    clearStep(title);
    const rz = redZoneBreaches(err);
    if (rz) offerRedZoneOverride(title, "Merge", rz, () => void mergeSession(title, true));
    else errorPop("Merge failed", errMsg(err));
  }
  await freshStage(title);
}

/** What "Merge into <base> here" answers (POST /api/instances/<t>/merge-here). */
interface MergeHereResult {
  ok?: boolean;
  result?: string;
  says?: string;
  base?: string;
}

/** The base a session's work goes into ("main" until the row says). */
export function mergeHereBase(inst: Instance | undefined): string {
  return (inst?.base_branch || "").trim() || "main";
}

/** Merge the session's branch into its base on this computer: a project with
 * no remote has nowhere to push and no pull request to open, so this is how
 * its work reaches main (core/merge_here.py). Asked first; a refusal says why
 * in the server's words and changes nothing. */
export async function mergeHereSession(title: string, confirmed = false) {
  if (!title || !requireGit()) return;
  const base = mergeHereBase(instances().find((r) => r.title === title));
  if (!confirmed) {
    confirmPop(
      "Merge into " + base + " here?",
      displayName(title) + "'s branch goes into " + base + " in this project's own folder on this computer. " +
        "It has no remote, so this is how its work reaches " + base + ".",
      [{ label: "Merge into " + base, primary: true, run: () => void mergeHereSession(title, true) }]
    );
    return;
  }
  try {
    const r = await instApi<MergeHereResult>(title, "/merge-here", { method: "POST" });
    toast(r?.says || "Merged into " + base + " on this computer");
  } catch (err) {
    errorPop("Couldn't merge it here", errMsg(err));
  }
  await freshStage(title);
}

/** Re-run a session's worktree setup (deps / env files) after it failed —
 * the row's "Setup failed" chip; its prompts are held until setup passes. */
export async function rerunSetup(title: string) {
  if (!title) return;
  try {
    await instApi(title, "/setup/rerun", { method: "POST" });
    toast("Worktree setup re-running — watch the setup chip");
  } catch (err) {
    errorPop("Setup re-run failed", errMsg(err));
  }
  await refreshInstances();
}

/** Show the tail of a session's worktree setup log (`.mindflock_setup.log`):
 * what the preparation did (pin files carried, deps cloned or installed) and,
 * when it stopped, why. */
export async function showSetupLog(title: string) {
  if (!title) return;
  try {
    const d = await instApi<{ status?: { state?: string; error?: string } | null; log?: string }>(
      title,
      "/setup?lines=40"
    );
    const st = d.status || {};
    const head = st.state === "failed" ? "Setup didn't finish" + (st.error ? ": " + st.error : "") + "\n\n" : "";
    confirmPop("Worktree setup log", head + ((d.log || "").trim() || "(the log is empty)"), [], "Close");
  } catch (err) {
    errorPop("Couldn't read the setup log", errMsg(err));
  }
}

/** Hide/show a session's pane (client-side only; the session keeps running). */
export function hideSession(title: string) {
  if (!title) return;
  const ui = useUi.getState();
  if (ui.hidden.has(title)) {
    ui.setHidden(title, false);
    return;
  }
  ui.setHidden(title, true);
  if (ui.focused === title) ui.setFocused(null);
  toast("Hid " + (ui.aliases[title] || title), {
    action: {
      label: "Undo",
      onClick: () => useUi.getState().setHidden(title, false),
      ariaLabel: "Undo hiding “" + (ui.aliases[title] || title) + "”",
    },
    duration: 5000,
  });
}

/** Pause: stops the agent and the session STAYS in the sidebar (status
 * paused; no commit, nothing removed). Resume starts the agent again in the
 * same worktree. Close is the other stop: it moves the session to Recently
 * closed. */
export async function pauseSession(title: string) {
  if (!title) return;
  // The row says paused at the click; stopping the agent takes a moment.
  holdStatus(title, "paused");
  try {
    await instApi(title, "/pause", { method: "POST" });
  } catch (err) {
    releaseStatus(title);
    errorPop("Pause failed", errMsg(err));
  }
  await refreshInstances();
}

export async function resumeSession(title: string) {
  if (!title) return;
  try {
    await withMemoryConfirm(displayName(title), (anyway) => {
      // Starting: the row leaves "paused" at the click (and again after a
      // memory warning was answered "start anyway").
      holdStatus(title, "loading", ["loading", "running", "ready"]);
      return instApi(title, "/resume", anyway ? { json: { start_anyway: true } } : { method: "POST" });
    });
  } catch (err) {
    releaseStatus(title);
    if (!isMemoryCancel(err)) errorPop("Resume failed", errMsg(err));
  }
  // Started: the hold ends with the first read that no longer says paused.
  await refreshInstances();
}
