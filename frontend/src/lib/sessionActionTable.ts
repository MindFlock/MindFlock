/** ONE table of the per-session actions. The sidebar row's › menu, the
 * command palette and the Ctrl+K chords (lib/keymap CHORDS) all read it, so
 * an action's label, shortcut and enable rule live here once; each surface
 * keeps only its own ORDER (a list of ids) and its own layout.
 *
 *   label    what the item says (the palette appends " — <session>")
 *   short    a tighter word for the row menu's end group ("Close", "Delete…")
 *   keys     the shortcut drawn beside it ("Ctrl+K C")
 *   chord    the Ctrl+K second key, when there is one (the user can rebind it;
 *            the letter is also the chord's stable id)
 *   note     one line on what it does: the palette hint after the keys, and
 *            the row menu's sub-line
 *   external ends in the browser (GitHub's own page) — the row adds the external glyph
 *   enabled  whether the action applies to this session right now. The palette
 *            and the row menu leave out an action that doesn't; a chord
 *            refuses with a toast.
 *   why      for a disabled action whose reason is worth SAYING rather than
 *            hiding the entry (Branch on a folder outside git): the row menu
 *            draws it greyed with this as its note, the palette lists it with
 *            this as its hint, and the chord raises it as an error card.
 *
 * Every rule reads the same context (`actionCtx`): the session row, the
 * server caps, whether it is a shared (peer, sandboxed) folder — where the
 * server refuses commit/push/PR/rename/copies/IDE, so they aren't offered. */

import { lacks } from "./capabilities";
import type { Caps, Config, Instance } from "../api/types";
import { queryClient } from "../state/queries";
import { displayName, useUi } from "../state/store";
import {
  branchSession,
  closeSession,
  commitSession,
  copySession,
  deleteSession,
  dockSession,
  hasPrSupport,
  hideSession,
  ideSession,
  showInHerdr,
  instances,
  makePrSession,
  mergeHereBase,
  mergeHereSession,
  mergeSession,
  pauseSession,
  popOutSession,
  pushSession,
  resumeSession,
} from "./sessionActions";
import { laneChoice, openRouteTab, splitBlockReason, splitSession } from "./laneActions";
import { ROUTE_LABEL } from "./autopilot";
import { fastTrackStep } from "./stage";
import { focusQueueInput, isRemote } from "./playbooks";
import { sleepSession, sleepWhy, wakeSession } from "./wake";
import { leadsTeamRun } from "./thread";
import { errMsg } from "./format";
import { toast } from "./toast";
import { errorPop } from "./errorPop";
import { focusPopout, isPoppedOut, popoutSupported } from "./popout";
import {
  ASK_WORKERS_KEYS,
  FLOCK_KEYS,
  flockActionLabel,
  flockAvailable,
  flockDecides,
  insertWorkersRequest,
  openWorkersMenu,
  toggleFlock,
} from "./workersRequest";

export interface ActionCtx {
  title: string;
  inst: Instance | undefined;
  caps: Caps;
  /** A shared (peer) folder: runs sandboxed, the server refuses most verbs. */
  shared: boolean;
  /** gh or a token can file/merge PRs; false ends in GitHub's own page. */
  prSupport: boolean;
  ideName: string;
  /** Sessions run in herdr on this computer (Health › This computer › Run
   * sessions in). */
  herdr: boolean;
  /** The pane is hidden (client-side). */
  hidden: boolean;
  /** In a window of its own (lib/popout). */
  popped: boolean;
}

const DEFAULT_CAPS: Caps = { git: true, tailscale: true, ticketing: true, github: true };

/** The context every rule reads. `inst`/`caps`/`ideName` default to the live
 * caches; the row passes what it already rendered from. */
export function actionCtx(
  title: string,
  opts: { inst?: Instance; caps?: Caps; ideName?: string; hidden?: boolean; popped?: boolean } = {}
): ActionCtx {
  const config = queryClient.getQueryData<Config>(["config"]);
  const inst = opts.inst ?? instances().find((r) => r.title === title);
  const caps = opts.caps ?? config?.caps ?? DEFAULT_CAPS;
  return {
    title,
    inst,
    caps,
    shared: !!inst?.peer_share,
    prSupport: hasPrSupport(caps),
    ideName: opts.ideName ?? (config?.ide_name || "Cursor"),
    herdr: config?.multiplexer === "herdr",
    hidden: opts.hidden ?? useUi.getState().hidden.has(title),
    popped: opts.popped ?? isPoppedOut(title),
  };
}

export interface SessionAction {
  label: string | ((c: ActionCtx) => string);
  short?: string;
  keys?: string;
  chord?: string;
  note?: string | ((c: ActionCtx) => string);
  /** Ends in the browser (no gh/token): the row marks it ↗. */
  external?(c: ActionCtx): boolean;
  enabled(c: ActionCtx): boolean;
  /** Why a disabled action doesn't apply, when that is worth saying ("" =
   * nothing to say — the entry is simply left out). Only asked of an action
   * whose `enabled` is false. */
  why?(c: ActionCtx): string;
  run(title: string): void;
}

const cfg = () => queryClient.getQueryData<Config>(["config"]);
// A General session ("Ask or do anything on this computer") has no repo: its
// git, PR, route and workspace verbs are left out, not greyed.
const general = (c: ActionCtx) => !!c.inst?.general;
const git = (c: ActionCtx) => c.caps.git !== false && !general(c);
const gitHere = (c: ActionCtx) => git(c) && !c.shared;
const settled = (c: ActionCtx) => !!c.inst && !c.inst.pending;
// A session Sleep applies to: this machine's own, running, awake.
const sleepable = (c: ActionCtx) =>
  settled(c) && c.inst!.status === "running" && !c.inst!.sleeping && !c.shared && !isRemote(c.inst!);
// An agent that lacks a 1.0 feature says so in its own words (lib/
// capabilities, GET /api/providers): "" while it has it or nothing is known.
// Sleep for one that can't resume its conversation (the server refuses it,
// core/sleep.py); the Workers entries for one that gets no MindFlock tools.
const noSleep = (c: ActionCtx) => lacks(c.inst?.provider, "wake");
const noTools = (c: ActionCtx) => lacks(c.inst?.provider, "mcp");
// PR entries are never withheld: without gh/a token they still work, they
// just end in the browser — the note says so instead of the label.
const prNote = (c: ActionCtx) => (c.prSupport ? "" : "opens GitHub");
// Branch's say-why cases: the session is otherwise branchable, but its folder
// can't be. (A shared folder, another device's row or a session still starting
// just leaves the entry out.)
const branchWhy = (c: ActionCtx): string => {
  if (!c.inst || c.shared || isRemote(c.inst) || c.inst.general) return "";
  if (c.caps.git === false) return "git is not installed — install git to branch sessions";
  if (c.inst.git_repo === false)
    return `Branch needs a git repository — ${c.inst.folder || c.inst.path || "this folder"} isn’t one`;
  return "";
};

export const SESSION_ACTIONS = {
  commit: { label: "Commit…", keys: "Ctrl+K C", chord: "c", enabled: gitHere, run: (t) => commitSession(t) },
  // Plain `git push` over the user's own remote — SSH or HTTPS, whatever they
  // configured. Never gated on the GitHub CLI.
  push: { label: "Push", keys: "Ctrl+K P", chord: "p", enabled: gitHere, run: (t) => pushSession(t) },
  // Stays enabled whether or not gh/a token is present: makePrSession degrades
  // to GitHub's prefilled compare page, so it never dead-ends.
  pr: {
    label: "Open PR",
    keys: "Ctrl+K R",
    chord: "r",
    note: prNote,
    external: (c) => !c.prSupport,
    enabled: gitHere,
    run: (t) => makePrSession(t),
  },
  // Deliberately unbound (the most consequential action) — and offered only
  // once there IS a PR. mergeSession() asks first and owns the
  // can't-merge-from-here fallback.
  merge: {
    label: "Merge PR",
    note: prNote,
    external: (c) => !c.prSupport,
    enabled: (c) => gitHere(c) && c.inst?.stage === "pr",
    run: (t) => void mergeSession(t),
  },
  // A project with no remote (the row's has_origin false): nowhere to push,
  // no PR to open, so its committed work goes into main here
  // (core/merge_here.py). Asks first.
  mergeHere: {
    label: (c) => "Merge into " + mergeHereBase(c.inst) + " here…",
    enabled: (c) => gitHere(c) && c.inst?.has_origin === false && c.inst?.stage === "committed",
    run: (t) => void mergeHereSession(t),
  },
  viewPr: {
    label: "View PR",
    external: () => true,
    enabled: (c) => gitHere(c) && !!c.inst?.pr_url,
    run: (t) => {
      const url = instances().find((r) => r.title === t)?.pr_url;
      if (url) window.open(url, "_blank");
    },
  },
  rename: {
    label: "Rename…",
    enabled: (c) => !c.shared,
    run: (t) => useUi.getState().openDialogFor("rename", t),
  },
  // Move the session's folder somewhere new (round 12): the dialog pauses the
  // agent, moves the worktree and resumes it there — this machine's rows only.
  move: {
    label: "Move to a folder…",
    enabled: (c) => !c.shared && !!c.inst && !isRemote(c.inst) && c.inst.status !== "loading" && !general(c),
    run: (t) => useUi.getState().openDialogFor("move", t),
  },
  // Started in the wrong place (a General session that turned into work on a
  // project, or a guess that picked the wrong repo): a fresh worktree in the
  // chosen repo, the conversation carried where the CLI can resume it there,
  // else a fresh start on a summary. The server refuses a worktree that has
  // work of its own (ship it instead).
  moveToRepo: {
    label: "Move to repo…",
    note: (c) => (general(c) ? "give it a repo and a branch" : "a fresh worktree in another repo"),
    enabled: (c) =>
      settled(c) &&
      !c.shared &&
      !isRemote(c.inst!) &&
      c.inst!.status !== "loading" &&
      !c.inst!.provisioned &&
      c.caps.git !== false,
    run: (t) => useUi.getState().openDialogFor("move-repo", t),
  },
  // Move to › (SPEC §13.1.1, devices/MoveToMenu): a live handoff to another
  // of your computers — this machine's own, settled sessions in a git
  // worktree. The menus carry the computers as its submenu (no dialog); the
  // server waits for a turn boundary, proves the work arrived, and rolls
  // back on failure.
  moveToDevice: {
    label: "Move to",
    note: "another of your computers",
    enabled: (c) =>
      settled(c) &&
      !c.shared &&
      !isRemote(c.inst!) &&
      c.inst!.status !== "loading" &&
      !general(c) &&
      c.caps.git !== false,
    // The menus open its submenu; nothing runs from the item itself.
    run: () => undefined,
  },
  // Opens the Queue tab's box, whose Send goes in now — what you type there
  // goes in as YOU, never through the agents' mailbox. (It opened the Thread
  // composer until the Thread left the header, 2026-12-15.)
  message: {
    label: "Message…",
    keys: "Ctrl+K S",
    chord: "s",
    enabled: () => true,
    run: (t) => focusQueueInput(t),
  },
  // Opens the Queue tab with its box focused (Ctrl+K Q, like Map's M).
  queue: {
    label: "Queue prompt…",
    keys: "Ctrl+K Q",
    chord: "q",
    note: "sent when the agent is free",
    enabled: () => true,
    run: (t) => focusQueueInput(t),
  },
  // Opens the session's Route tab, where its route is shown and switched
  // (the four lanes are routes, SPEC §7.3; the tile's ⏩ picker is gone).
  // The id stays `fastTrack` so a saved shortcut keeps working.
  fastTrack: {
    label: "Route…",
    keys: "Ctrl+K F",
    chord: "f",
    note: (c) => (c.inst ? ROUTE_LABEL[laneChoice(c.inst).lane] : ""),
    enabled: (c) => settled(c) && !c.shared && !general(c) && !!fastTrackStep(c.inst!),
    run: (t) => openRouteTab(t),
  },
  // Workers — sessions this one starts. ONE entry, "Workers…", opens the
  // picker hung under the pane's Workers control (components/grid/
  // WorkersMenu) with the three modes below; each mode is also its own row
  // here, for the palette and the shortcuts. Offered on the same rows as the
  // control: this machine's own settled sessions, never a guest's.
  workers: {
    label: "Workers…",
    note: (c) => (c.inst?.flock ? "on every prompt" : "helper sessions it starts"),
    enabled: (c) => flockAvailable(c.inst, cfg()) && !noTools(c),
    why: (c) => (flockAvailable(c.inst, cfg()) ? noTools(c) : ""),
    run: (t) => openWorkersMenu(t),
  },
  // Let the agent split this now: acts at once through the server (a split
  // team run). Local rows only: another device's group and split routes
  // aren't forwarded.
  split: {
    label: "Workers: let the agent split this now",
    note: "it proposes workers; you approve them",
    enabled: (c) =>
      settled(c) && !c.shared && !general(c) && !c.inst!.device && !c.title.includes("::") && !splitBlockReason(c.caps, c.inst!),
    run: (t) => {
      const inst = instances().find((r) => r.title === t);
      if (!inst) return;
      const name = displayName(t);
      splitSession(inst, name)
        .then((said) => toast(said, { duration: 5000 }))
        .catch((err) => toast(`${name}: ${errMsg(err)}`, { duration: 6000 }));
    },
  },
  // MindFlock workers without typing the ask (lib/workersRequest): once, typed
  // into the terminal for you to finish; or on every prompt, where the server
  // adds it to everything you send. This machine's own settled sessions only,
  // never a guest's — the same rows Pause/Resume act on.
  askWorkers: {
    label: "Ask for workers once",
    keys: ASK_WORKERS_KEYS,
    note: "types the workers request into its terminal",
    enabled: (c) => flockAvailable(c.inst, cfg()) && c.inst!.status !== "paused" && !noTools(c),
    why: (c) => (flockAvailable(c.inst, cfg()) ? noTools(c) : ""),
    run: (t) => void insertWorkersRequest(t),
  },
  flock: {
    label: (c) => flockActionLabel(!!c.inst?.flock),
    keys: FLOCK_KEYS,
    note: () =>
      flockDecides(cfg())
        ? "the agent places each prompt: here, across workers, or on its own branch"
        : "adds the workers request to everything you send here",
    enabled: (c) => flockAvailable(c.inst, cfg()) && !noTools(c),
    why: (c) => (flockAvailable(c.inst, cfg()) ? noTools(c) : ""),
    run: (t) => void toggleFlock(t),
  },
  // The Team run tab (id "thread"): only a session that leads a team run has
  // one (lib/thread leadsTeamRun), so for any other the menu and the palette
  // leave it out and the chord says it isn't available.
  thread: {
    label: "Team run",
    keys: "Ctrl+K T",
    chord: "t",
    note: "the plan, the merge order and the workers of the run it leads",
    enabled: (c) => leadsTeamRun(c.inst),
    run: (t) => useUi.getState().threadOpen(t),
  },
  ide: {
    // "Cursor" alone read as the mouse cursor: the note says it's an editor.
    label: (c) => "Open in " + c.ideName,
    note: "your code editor",
    keys: "Ctrl+K O",
    chord: "o",
    enabled: (c) => !c.shared,
    run: (t) => void ideSession(t),
  },
  herdr: {
    label: "Show in herdr",
    note: "brings its pane to the front in your herdr window",
    enabled: (c) => c.herdr && settled(c) && !!c.inst && !isRemote(c.inst),
    run: (t) => void showInHerdr(t),
  },
  duplicate: {
    label: "Duplicate session",
    keys: "Ctrl+K D",
    chord: "d",
    enabled: (c) => !c.shared && !general(c),
    run: (t) => void copySession(t),
  },
  // Duplicate's sibling for work that must not collide: its OWN worktree, on a
  // new branch cut from this one's HEAD, with a copy of its uncommitted
  // changes. Git only — the server refuses anything else, and so does `why`.
  branch: {
    label: "Branch session",
    keys: "Ctrl+K B",
    chord: "b",
    note: (c) => branchWhy(c) || "new worktree on a new branch from this one",
    enabled: (c) =>
      settled(c) &&
      c.inst!.status !== "loading" &&
      !c.shared &&
      !general(c) &&
      !isRemote(c.inst!) &&
      !branchWhy(c),
    why: branchWhy,
    run: (t) => void branchSession(t),
  },
  hide: {
    label: (c) => (c.hidden ? "Show window" : "Hide window"),
    keys: "Ctrl+K H",
    chord: "h",
    enabled: () => true,
    run: (t) => hideSession(t),
  },
  // Pop-out windows (lib/popout): a session in an OS window of its own, torn
  // off like a browser tab — or by dragging its pane header (or rail row) out
  // of the window. Offered where this window can open one (not on a phone,
  // not in an old desktop app); once it is out, the way back and the way to it.
  popout: {
    label: "Open in new window",
    keys: "Alt+O",
    note: "a window of its own; drag it back to dock",
    enabled: (c) => !c.popped && !!c.inst && !c.inst.pending && popoutSupported(),
    run: (t) => popOutSession(t),
  },
  dock: {
    label: "Back to main window",
    note: "closes its window; back in Terminals",
    enabled: (c) => c.popped,
    run: (t) => dockSession(t),
  },
  showWindow: {
    label: "Show its window",
    enabled: (c) => c.popped,
    run: (t) => void focusPopout(t),
  },
  // The Map tab: red zones, the plan, the blast radius. A plain open (no
  // file, no section) through store.openMap, which every "Open map" shares.
  map: {
    label: "Code map",
    keys: "Ctrl+K M",
    chord: "m",
    enabled: git,
    run: (t) => useUi.getState().openMap(t),
  },
  // The Diff tab, through store.openDiff (no file: the whole diff). G, as
  // D is Duplicate.
  diff: {
    label: "Diff",
    keys: "Ctrl+K G",
    chord: "g",
    note: "what this session changed",
    enabled: git,
    run: (t) => useUi.getState().openDiff(t),
  },
  // Pause and Close both stop the agent; WHERE the session goes is the
  // difference, so that is what each one says. A shared folder can't be
  // paused (its sandbox would be torn down), only resumed.
  pause: {
    label: "Pause session",
    note: "stops the agent; keeps it in the sidebar to resume",
    enabled: (c) => settled(c) && c.inst!.status !== "paused" && !c.shared,
    run: (t) => void pauseSession(t),
  },
  resume: {
    label: "Resume session",
    note: "starts the agent again in the same worktree",
    // A peer's session on my rail (remote_peer) is theirs to resume: the
    // server answers 409, so the verb is not offered. My own sandboxed share
    // (peer_share, not remote) is still resumable.
    enabled: (c) =>
      settled(c) && c.inst!.status === "paused" && !(c.inst as { remote_peer?: boolean }).remote_peer,
    run: (t) => void resumeSession(t),
  },
  // Sleep stops the agent to give its memory back and keeps everything else;
  // your next message wakes it (backend core/sleep.py). Opening it to read
  // does not: the pane and the phone show "Wakes on your next message". This machine's own running rows. One that is on screen
  // here is listed greyed, saying why (lib/wake sleepWhy).
  sleep: {
    label: "Sleep",
    note: "stops the agent to free its memory; your next message wakes it",
    enabled: (c) => sleepable(c) && !noSleep(c) && !sleepWhy(c.title),
    why: (c) => (sleepable(c) ? noSleep(c) || sleepWhy(c.title) : ""),
    run: (t) => void sleepSession(t),
  },
  wake: {
    label: "Wake",
    note: (c) => lacks(c.inst?.provider, "resume") || "starts the agent again, with its conversation",
    enabled: (c) => settled(c) && !!c.inst!.sleeping && !isRemote(c.inst!) && c.inst!.status !== "paused",
    run: (t) => void wakeSession(t),
  },
  // The "Couldn't do" list (lib/couldntDo): put what this session did not
  // finish on it, with what went wrong and why, to try again later. This
  // machine's own rows (the list is this server's).
  couldntDo: {
    label: "Couldn’t do this…",
    note: "put it on the Couldn’t do list, to try later",
    enabled: (c) => !!c.inst && !c.inst.pending && !isRemote(c.inst) && !c.title.includes("::"),
    run: (t) => useUi.getState().openDialogFor("couldnt-do", t),
  },
  // The two ways a session ends, and only these two.
  close: {
    label: "Close session",
    short: "Close",
    keys: "Ctrl+W",
    note: "stops the agent and moves it to Recently closed",
    enabled: () => true,
    run: (t) => void closeSession(t),
  },
  delete: {
    label: "Delete session…",
    short: "Delete…",
    note: "ends it for good; its folder moves to Left over",
    enabled: gitHere,
    run: (t) => void deleteSession(t),
  },
} satisfies Record<string, SessionAction>;

export type SessionActionId = keyof typeof SESSION_ACTIONS;

/** An action by id, typed as the general shape (optional fields readable). */
export function sessionAction(id: SessionActionId): SessionAction {
  return SESSION_ACTIONS[id];
}

export function actionLabel(id: SessionActionId, c: ActionCtx): string {
  const l = sessionAction(id).label;
  return typeof l === "function" ? l(c) : l;
}

export function actionNote(id: SessionActionId, c: ActionCtx): string {
  const n = sessionAction(id).note;
  return (typeof n === "function" ? n(c) : n) || "";
}

/** The palette's hint column: the shortcut, then the note. */
export function actionHint(id: SessionActionId, c: ActionCtx): string | undefined {
  return [sessionAction(id).keys, actionNote(id, c)].filter(Boolean).join(" · ") || undefined;
}

/** The actions on a Ctrl+K chord, in the order the "?" sheet lists them. */
export const CHORD_ACTIONS: SessionActionId[] = [
  "commit",
  "push",
  "pr",
  "ide",
  "duplicate",
  "branch",
  "hide",
  "map",
  "diff",
  "queue",
  "message",
  "fastTrack",
  "thread",
];

/** The text the "?" sheet shows for a chord: the label (the IDE generic, the
 * window verb both ways) plus the note where it names the destination. */
export function chordDesc(id: SessionActionId): string {
  if (id === "ide") return "Open in your code editor";
  if (id === "hide") return "Hide / show window";
  if (id === "thread" || id === "diff") return sessionAction(id).label + " — " + actionNote(id, {} as ActionCtx);
  if (id === "flock") return "Workers on every prompt";
  const l = sessionAction(id).label;
  return typeof l === "string" ? l : id;
}

/** Run a chord's action on the focused session — or say why it doesn't apply
 * (a shared folder's Commit, Code map without git) instead of firing a call
 * the server would refuse. A title no row knows yet runs as before. */
export function runChordAction(id: SessionActionId, title: string) {
  const c = actionCtx(title);
  if (c.inst && !sessionAction(id).enabled(c)) {
    const why = sessionAction(id).why?.(c);
    if (why) errorPop(chordDesc(id) + " isn’t available for " + displayName(title), why);
    else toast(chordDesc(id) + " isn’t available for " + displayName(title));
    return;
  }
  sessionAction(id).run(title);
}
