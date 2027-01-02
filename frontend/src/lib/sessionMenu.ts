/** THE per-session menu: one model, drawn by the sidebar row's ⋯ (an inline
 * accordion) and the pane header's ⋯ (a popover) alike, so a session has one
 * set of actions wherever you open it. The verbs themselves (label, keys,
 * enable rule) still come from the session action table; this module only
 * decides the GROUPS and the ORDER:
 *
 *   Work     Message…, Queue prompt…
 *   Ship     Commit… (only once there is something to commit), Push, Open PR,
 *            Merge PR, View PR, Fast-track…, Verify checklist…, Run checks now
 *   Session  Rename…, Move to › (your computers; first of the three moves),
 *            Move to a folder… (this machine's own rows), Move to repo…, Move to
 *            new window (or, once it is in one: Back to main window, Show
 *            its window — lib/popout), Resume (a paused session), Wake (a
 *            sleeping one), Pause, Sleep, Workers…
 *            (the ONE entry for workers: it opens the picker under the pane's
 *            Workers control — let the agent split this now, ask for workers
 *            once, workers on every prompt; see `workersModes`), Add to
 *            favorites, Couldn't do this… (lib/couldntDo)
 *   More ▸   the rare ones, folded: Terminal, Diff, Code map, Thread, Browse
 *            history, Copy entire history (pane only), Duplicate, Open in the IDE,
 *            Open preview, Select, Hide window, Move out of a group, Setup
 *            log, Run the setup again, Copy folder path, Customize header…
 *            (pane only)
 *   Danger   Close, Delete…
 *
 * The row's ⋯ draws this model with the rare ones of Work, Ship and Session
 * folded under More and the three moves as one "Move to ›"
 * (components/sidebar/SessionMenu.tsx, whole-day judge, fault 18: nineteen
 * entries open at once); the tile's ⋯ groups it its own way (lib/paneHeader).
 *
 * A group with nothing in it is left out. A pane passes what its own header
 * already shows (a visible tab is not repeated) and what only a pane has
 * (Browse history, Copy entire history), and — when its header leaves the
 * guided button out (Customize → Pane header) — that button's step, first
 * under Ship unless Ship already offers it by name, so whatever the header
 * hides is still here. */

import { lacks } from "./capabilities";
import type { Instance } from "../api/types";
import { instApi } from "../api/client";
import { isMovingRow, queryClient, refreshInstances } from "../state/queries";
import type { DevicesResponse } from "../api/types";
import { startableDevices } from "./devices";
import { displayName, useUi } from "../state/store";
import { PR_FALLBACK_HINT, cleanupMissing, deleteConfirmText, deleteMenuTitle, deleteSession, openMoveSession, selectSession, showSetupLog, type DeleteHow } from "./sessionActions";
import { api } from "../api/client";
import { CONNECT_GITHUB_FOR_PRS, NOTHING_TO_PUSH } from "./vocab";
import { actionLabel, actionNote, sessionAction, type ActionCtx, type SessionActionId } from "./sessionActionTable";
import { detachableGroup, laneChoice, moveOutOfGroup, splitBlockReason, splitSession } from "./laneActions";
import { ROUTE_LABEL } from "./autopilot";
import { fastTrackStep } from "./stage";
import { isRemote } from "./playbooks";
import { openChecklist } from "./checklistLink";
import { openSettings } from "./openSettings";
import { PEER_SCREEN } from "./peer";
import { copyText } from "./clipboard";
import {
  ASK_WORKERS_KEYS,
  FLOCK_KEYS,
  flockModeNote,
  insertWorkersRequest,
  toggleFlock,
} from "./workersRequest";
import { errorPop } from "./errorPop";
import { errMsg } from "./format";
import { toast } from "./toast";
import { showInSky } from "./viewMode";
import { isAutoClosable, setKeepOpen } from "./autoClose";
import { favoriteMenuLabel, setFavorite } from "./favorites";
import { leadsTeamRun } from "./thread";
import type { IconName } from "../icons";
import type { MenuEntry as UiMenuEntry } from "../components/ui/Menu";
import { moveToSubmenu } from "../components/devices/MoveToMenu";

export interface MenuItem {
  /** Stable id (data-menu): tests and the pane/row tell items apart by it. */
  key: string;
  label: string;
  keys?: string;
  /** A muted line under the label (where the session goes, what it opens). */
  note?: string;
  title?: string;
  /** Ends in the browser: drawn with the external glyph after the label. */
  external?: boolean;
  /** A switch's state (Keep open, Favorites): on draws the check glyph before
   * the label, in place of `icon`. */
  checked?: boolean;
  /** A glyph of the icon set drawn before the label (Close's x). */
  icon?: IconName;
  /** A muted short line under the label: how this one differs from the
   * entries like it (STOP_LINES). */
  sub?: string;
  /** A menu one level in (Move to ›: the computers, devices/MoveToMenu). */
  submenu?: UiMenuEntry[];
  /** Drawn, greyed, and says why in its title. */
  disabled?: boolean;
  danger?: boolean;
  /** Asks on an inline strip first; the text is the question's one line. */
  confirm?: string;
  /** Delete's answer carries the branch box (components/sidebar/
   * DeleteConfirm): `how.deleteBranch` when it was ticked. */
  run(how?: DeleteHow): void | Promise<unknown>;
  /** Delete's session, for its question (the branch's check). */
  row?: { title: string; branch?: string; in_place?: boolean };
}

export type MenuGroupId = "work" | "ship" | "session" | "danger";

/** The muted line under each way to stop a session, and under the two
 * entries a newcomer could not guess (newcomer judge 5, finding 5): what
 * stops, what stays, and how to get it back, true to what each does —
 * Pause kills the agent and keeps the folder and branch until Resume
 * (POST /pause; nothing wakes it, a message waits), Sleep frees its memory
 * and wakes with its conversation on your next message (core/sleep.py;
 * opening it to read does not wake it), Close moves it to Recently closed with its
 * folder (Undo, Reopen), Delete ends it and puts its folder in Left over
 * (Reopen brings it all back: the cleanup story, never "for good"). */
export const STOP_LINES = {
  pause: "Stops the agent until you press Resume. Messages wait for it",
  sleep: "Stops the agent to free memory. Wakes on your next message",
  close: "Stops it and leaves the sidebar. Reopen it from Recently closed",
  delete: "Ends it and puts its folder away; Reopen brings it all back",
  deleteInPlace: "Removes it from MindFlock. Its folder and branch stay",
  workers: "Helper sessions this one starts, each on its own branch",
  couldntDo: "Puts it on a list of work to try again later",
} as const;

export interface MenuGroup {
  id: MenuGroupId;
  /** The small heading drawn over the group ("" = none: Danger is its own). */
  label: string;
  items: MenuItem[];
}

export interface SessionMenuModel {
  groups: MenuGroup[];
  /** The folded "More" items (empty = no More fold). */
  more: MenuItem[];
}

export interface SessionMenuOpts {
  /** Tabs the pane header already shows: their openers are left out. Only a
   * pane passes it (an empty list included), so it also marks a pane's menu:
   * that one ends in "Customize header…". */
  visibleTabs?: string[];
  /** Pane-only: open the history view. */
  onHistory?: () => void;
  /** Pane-only: copy the active terminal tab's whole history (absent on a
   * tab with no terminal). */
  onCopyHistory?: () => void;
  /** Pane-only: the guided next step its header doesn't show (Commit…,
   * Push, Open PR, Re-commit…), so it is one click away here instead. */
  onNextStep?: { label: string; title?: string; disabled?: boolean; external?: boolean; run(): unknown };
  /** Row-only: pick the row for the bulk bar. */
  onSelect?: () => void;
  picked?: boolean;
  /** Row-only, a lead with workers: pick it with all of them at once. */
  family?: { label: string; run(): void };
}

/** Uncommitted work in the session's folder (files counts too: an empty or
 * binary new file changes no lines). Unknown reads as none. */

/** Another of your devices answers right now (the devices list the sidebar
 * already polls): Move to device… is offered only then. */
function hasOtherDevice(): boolean {
  return startableDevices(queryClient.getQueryData<DevicesResponse>(["devices"])).length > 0;
}

export function hasUncommitted(inst: Partial<Instance> | undefined): boolean {
  const u = inst?.diff_stat?.uncommitted;
  return (u?.files || 0) + (u?.additions || 0) + (u?.deletions || 0) > 0;
}

/** Nothing to ship: the server's diff-stat is in and reads zero, committed
 * or not. Unknown (no stat yet, an older server) is NOT empty — a greyed Push
 * on a session that does have work would be the worse mistake. */
export function nothingToShip(inst: Partial<Instance> | undefined): boolean {
  const d = inst?.diff_stat;
  if (!d) return false;
  return !hasUncommitted(inst) && (d.files || 0) + (d.additions || 0) + (d.deletions || 0) === 0;
}

/** Whether the configured editor ("Open in Cursor") is installed here:
 * true / false once GET /api/ides has answered, null before (or when it
 * can't say — a custom command), which shows the item as it always was. */
let ideKnown: boolean | null = null;
let ideAsked = false;
function ideInstalled(): boolean | null {
  if (!ideAsked) {
    ideAsked = true;
    void api<{ ides?: Array<{ command: string; installed?: boolean }>; current?: string }>("/api/ides")
      .then((d) => {
        const cur = (d?.ides || []).find((i) => i.command === d?.current);
        ideKnown = cur && typeof cur.installed === "boolean" ? cur.installed : null;
      })
      .catch(() => {});
  }
  return ideKnown;
}

/** Show a tab of the session's pane from outside it (lastTab is what the pane
 * follows). */
function openTab(title: string, tab: string) {
  selectSession(title, { noKeyboard: true });
  useUi.getState().setLastTab(title, tab);
}

/** Run a server call, toast what it said (or the error) and refresh. */
function call(name: string, fn: () => Promise<string>) {
  return fn()
    .then((said) => {
      if (said) toast(said, { duration: 5000 });
      refreshInstances();
    })
    .catch((err) => toast(`${name}: ${errMsg(err)}`, { duration: 6000 }));
}

export function sessionMenu(inst: Instance, ctx: ActionCtx, opts: SessionMenuOpts = {}): SessionMenuModel {
  const title = inst.title;
  const name = displayName(title);
  const peer = !!inst.peer_share;
  const remote = isRemote(inst);
  const missing = !!inst.workspace_missing;
  const tabs = new Set(opts.visibleTabs || []);
  const fromTable = (id: SessionActionId, extra: Partial<MenuItem> = {}): MenuItem | null => {
    const a = sessionAction(id);
    if (!a.enabled(ctx)) {
      // Shown greyed, saying why, when the table has a reason worth saying.
      const why = a.why?.(ctx);
      if (!why) return null;
      return { key: id, label: actionLabel(id, ctx), keys: a.keys, disabled: true, title: why, run: () => {}, ...extra, note: why };
    }
    const ext = !!a.external?.(ctx);
    return {
      key: id,
      label: actionLabel(id, ctx),
      keys: a.keys,
      external: ext,
      title: ext ? PR_FALLBACK_HINT : undefined,
      run: () => a.run(title),
      ...extra,
    };
  };
  const keep = (xs: Array<MenuItem | null | false | undefined>) => xs.filter(Boolean) as MenuItem[];

  // A session whose folder is gone has one thing left to do.
  if (missing)
    return {
      groups: [
        {
          id: "danger",
          label: "",
          items: [
            {
              key: "delete",
              label: "Delete — remove session",
              danger: true,
              run: () => cleanupMissing(title),
            },
          ],
        },
      ],
      more: [],
    };

  const work = keep([
    fromTable("message"),
    fromTable("queue", { label: "Queue prompt…", note: actionNote("queue", ctx) }),
  ]);

  const ft = fastTrackStep(inst);
  // Shipping with nothing to ship, or a PR with no GitHub to open it on: the
  // item stays where it is, greyed, saying why (the Ctrl+K chords and the
  // pane's guided button still answer — nothing is taken away).
  const empty = nothingToShip(inst);
  const greyed = (item: MenuItem | null, why: string): MenuItem | null =>
    item && why && !item.disabled ? { ...item, disabled: true, external: false, title: why, note: why, run: () => {} } : item;
  const noGithub = ctx.prSupport === false ? CONNECT_GITHUB_FOR_PRS : "";
  const ship = keep([
    // Nothing to commit = no Commit… (the Ctrl+K C chord still answers).
    hasUncommitted(inst) && fromTable("commit"),
    greyed(fromTable("push"), empty ? NOTHING_TO_PUSH : ""),
    greyed(fromTable("pr"), empty ? NOTHING_TO_PUSH : noGithub),
    greyed(fromTable("merge"), noGithub),
    fromTable("mergeHere"),
    fromTable("viewPr"),
    ft &&
      !peer &&
      !inst.general && {
        key: "fast-track",
        label: "Route…",
        note: ROUTE_LABEL[laneChoice(inst).lane],
        keys: sessionAction("fastTrack").keys,
        title: ft.title,
        run: () => sessionAction("fastTrack").run(title),
      },
    !!inst.branch &&
      !peer && {
        key: "checklist",
        label: "Verify steps…",
        title: "The steps Verify checked for " + inst.branch + ", with the evidence for each",
        run: () => openChecklist(inst.branch),
      },
    inst.check &&
      inst.check.state !== "running" &&
      !peer && {
        key: "run-checks",
        label: "Run the check",
        title: "Runs the project's check command on this session now",
        run: () =>
          instApi(title, "/check", { method: "POST" })
            .then(() => toast("Checks running…"))
            .catch((err) => errorPop("Check run failed", errMsg(err)))
            .finally(() => refreshInstances()),
      },
    peer && {
      key: "bring-home",
      label: "Bring work home…",
      title: "Checkpoint the shared folder and bring it into your own repo as a peer/… branch",
      run: () => openSettings(PEER_SCREEN),
    },
  ]);
  const next = opts.onNextStep;
  const shipGroup =
    next && !ship.some((i) => i.label === next.label)
      ? [
          {
            key: "next-step",
            label: next.label,
            note: "next step",
            title: next.title,
            disabled: !!next.disabled,
            external: !!next.external,
            run: () => void next.run(),
          },
          ...ship,
        ]
      : ship;

  // Workers… opens the one workers picker (its three modes are
  // `workersModes`); the note says when every prompt asks for them. Same rows
  // as Resume — this machine's own, settled.
  const moving = isMovingRow(inst);
  const session = keep([
    fromTable("rename"),
    // Move to › (SPEC §13.1.1, devices/MoveToMenu): your computers, each
    // with its room or why it can't take this session; Bring back on a
    // session that was moved from here. Only once a second computer answers.
    // First of the three moves (judge finding 8): it is the one that moves
    // the session to a computer; a folder and a repo come after.
    hasOtherDevice() &&
      (remote
        ? !peer && {
            key: "moveToDevice",
            label: "Move to",
            icon: "k-move" as IconName,
            title: "Bring it back to this computer",
            submenu: moveToSubmenu(inst),
            run: () => undefined,
          }
        : fromTable("moveToDevice", {
            disabled: moving,
            title: "Move it to another of your computers: its branch and uncommitted files go with it; logins never do",
            submenu: moveToSubmenu(inst),
          })),
    // Move to a folder… (docs/flights.md "Moving a session"): this machine's
    // own rows only — a peer's shared folder or another device's session is
    // moved where it lives.
    !remote &&
      !peer &&
      !inst.general &&
      !inst.pending && {
        key: "move",
        label: "Move to a folder…",
        disabled: moving,
        note: moving ? "moving…" : undefined,
        title: moving
          ? "Being moved — it resumes in its new folder when the move is done"
          : "Pauses the agent, moves the session's folder somewhere new, and resumes it there",
        run: () => openMoveSession(title),
      },
    // Move to repo… — a General session (or one in the wrong repo) gets a
    // worktree in the repo picked (MoveToRepoDialog).
    fromTable("moveToRepo", {
      disabled: moving,
      note: moving ? "moving…" : actionNote("moveToRepo", ctx),
      title: inst.general
        ? "Give it a repo: a new branch there, the conversation carried where the agent can resume it"
        : "A fresh worktree in another repo — for a session that started in the wrong one",
    }),
    // Pop-out windows (lib/popout): out, or — once it is out — back, and to it.
    fromTable("popout", { title: "Opens it in a window of its own (or drag its header out of this window)" }),
    fromTable("dock", { title: "Closes its own window; it comes back to its place in Terminals" }),
    fromTable("showWindow", { title: "Brings its own window to the front" }),
    // Stop and start the agent from the row: Pause (it stays in the sidebar,
    // stopped, until Resume), Sleep (it gives its memory back and wakes on
    // your next message) and their ways back. Each shows on the row at the click.
    fromTable("resume", { note: actionNote("resume", ctx) }),
    fromTable("wake", { note: actionNote("wake", ctx) }),
    fromTable("pause", { note: actionNote("pause", ctx), sub: STOP_LINES.pause }),
    fromTable("sleep", { note: actionNote("sleep", ctx), sub: STOP_LINES.sleep }),
    fromTable("workers", {
      note: inst.flock ? "on every prompt" : undefined,
      sub: STOP_LINES.workers,
      title: "Sessions this one starts: let the agent split this now, ask for workers once, or on every prompt",
    }),
    // A worker an agent started closes by itself once it is finished and its
    // work merged (lib/autoClose); this switch keeps this one open.
    isAutoClosable(inst) && {
      key: "keep-open",
      label: "Keep open",
      checked: !!inst.auto_close?.keep_open,
      note: inst.auto_close?.keep_open ? "won't close by itself" : undefined,
      title: inst.auto_close?.keep_open
        ? "On: this worker stays open when it is finished. Click to let it close by itself again"
        : "This worker closes by itself once it has finished and its work is merged. Keep it open instead",
      run: () => setKeepOpen(title, !inst.auto_close?.keep_open),
    },
    // Favorites (lib/favorites): a session you keep coming back to — listed
    // under the sidebar's Favorites open or closed, never closed by itself.
    !remote &&
      !peer &&
      !inst.pending && {
        key: "favorite",
        label: favoriteMenuLabel(inst),
        checked: !!inst.favorite,
        icon: "pin",
        title: inst.favorite
          ? "In Favorites. Click to remove it (the session itself is not touched)"
          : "Keep coming back to this session: list it under Favorites, open or closed, and never close it by itself",
        run: () => void setFavorite(title, !inst.favorite),
      },
    // The "Couldn't do" list (lib/couldntDo): what it did not finish, kept to
    // try again later.
    fromTable("couldntDo", { note: actionNote("couldntDo", ctx), sub: STOP_LINES.couldntDo }),
  ]);

  const group = remote ? null : detachableGroup(inst);
  const folder = inst.folder || inst.path || "";
  const more = keep([
    !peer && !tabs.has("shell") && { key: "terminal", label: "Terminal", title: "A shell in this session's folder", run: () => openTab(title, "shell") },
    ctx.caps.git !== false &&
      !inst.general &&
      !tabs.has("diff") && { key: "diff", label: "Diff", title: "What this session changed", run: () => useUi.getState().openDiff(title) },
    ctx.caps.git !== false && !inst.general && !tabs.has("map") && fromTable("map"),
    // Chains: the session's Chain tab — its live diagram, with + to tack a
    // stop on and the saved chains to add (docs/flights.md "The session diagram").
    !remote &&
      !peer &&
      !inst.general &&
      !inst.pending && {
        key: "flyway",
        label: "Add a stop…",
        title: "Open this session's Route tab: add a stop, or a saved route, to its route",
        run: () => openTab(title, "flight"),
      },
    // The Sky on this one session: its line filling the sky, the bird where
    // it is (docs/flights.md "The Overview").
    !remote &&
      !peer &&
      !inst.pending && {
        key: "sky",
        label: "Open on the canvas",
        title: "Routes › Canvas on this session's line alone, with the bird where it is",
        run: () => showInSky(title),
      },
    // Only a session that leads a team run has a Team run tab.
    leadsTeamRun(inst) && fromTable("thread", { note: actionNote("thread", ctx) }),
    opts.onHistory && {
      key: "history",
      label: "Browse history",
      title: "Scroll and select the full history like a page",
      run: opts.onHistory,
    },
    opts.onCopyHistory && {
      key: "copy-history",
      label: "Copy entire history",
      title: "Copy the open terminal tab's whole history to the clipboard",
      run: opts.onCopyHistory,
    },
    group && {
      key: "detach",
      label: "Move out of " + group.name,
      title: "The team run stops driving it; the session and how far it goes stay",
      run: () =>
        call(name, async () => {
          await moveOutOfGroup(group.id, group.task);
          return `${name} is out of ${group.name} — its session and how far it goes stay as they are`;
        }),
    },
    fromTable("duplicate"),
    fromTable("branch", { note: actionNote("branch", ctx) }),
    // Only when the editor is there (or nobody can tell): an "Open in
    // Cursor" for an editor this machine doesn't have is a dead end.
    (remote || ideInstalled() !== false) && fromTable("ide", { note: actionNote("ide", ctx) }),
    fromTable("herdr", { note: actionNote("herdr", ctx) }),
    !!inst.ports?.base && {
      key: "preview",
      label: "Open preview",
      external: true,
      keys: ":" + inst.ports!.base,
      title: "Opens what this session serves on port " + inst.ports!.base + " (its dev server) in a new tab",
      run: () => void window.open(`http://${location.hostname}:${inst.ports!.base}/`, "_blank"),
    },
    opts.onSelect && {
      key: "select",
      label: opts.picked ? "Unselect" : "Select",
      keys: "Ctrl+click",
      title: "Pick several to act on together; Shift+click picks a run",
      run: opts.onSelect,
    },
    opts.family && {
      key: "select-family",
      label: opts.family.label,
      title: "This lead and every one of its workers, folded or not",
      run: opts.family.run,
    },
    // Hidden, the session can't be focused, so its chord can't reach it: the
    // shortcut is drawn only for Hide.
    fromTable("hide", ctx.hidden ? { keys: undefined } : {}),
    !!inst.setup?.state &&
      !peer && {
        key: "setup-log",
        label: "Setup log",
        title: "What the worktree preparation did (pin files, dependencies, setup commands) — and why it stopped",
        run: () => void showSetupLog(title),
      },
    inst.setup?.state === "failed" &&
      !peer && {
        key: "rerun-setup",
        label: "Run the setup again",
        title: "Prepares its copy of the project again: pin files, dependencies, the setup commands",
        run: () =>
          instApi(title, "/setup/rerun", { method: "POST" })
            .then(() => toast("Setting up its copy of the project again"))
            .catch((err) => errorPop("Setup re-run failed", errMsg(err)))
            .finally(() => refreshInstances()),
      },
    !!folder && {
      key: "copy-path",
      label: "Copy folder path",
      title: folder,
      run: () =>
        copyText(folder).then((ok) => {
          if (ok) toast("Copied path");
        }),
    },
    // A pane's own: Customize opened on its Pane header page (what Customize's
    // intro points at), the way the footer's ⚙ Customize opens it.
    !!opts.visibleTabs && {
      key: "customize-header",
      label: "Customize header…",
      title: "Choose what a pane's header shows: tabs, chips, the next step",
      run: () => {
        const ui = useUi.getState();
        ui.setCustomizePage("pane");
        ui.openDialogFor("customize");
      },
    },
  ]);

  const danger = keep([
    {
      key: "close",
      label: sessionAction("close").short || "Close",
      icon: "x",
      keys: sessionAction("close").keys,
      note: actionNote("close", ctx),
      sub: STOP_LINES.close,
      title: "Stops the agent and moves the session to Recently closed; reopen it from there (Ctrl+Shift+T)",
      run: () => sessionAction("close").run(title),
    },
    sessionAction("delete").enabled(ctx) && {
      key: "delete",
      label: sessionAction("delete").short!,
      danger: true,
      sub: inst.in_place ? STOP_LINES.deleteInPlace : STOP_LINES.delete,
      confirm: deleteConfirmText(inst),
      row: { title, branch: inst.branch, in_place: inst.in_place },
      title: deleteMenuTitle(inst),
      // Already asked (the strip): the answer may name the sessions holding
      // its folder, which the menu shows under the row.
      run: (how?: DeleteHow) => deleteSession(title, true, how),
    },
  ]);

  const groups: MenuGroup[] = [
    { id: "work" as const, label: "Work", items: work },
    { id: "ship" as const, label: "Ship", items: shipGroup },
    { id: "session" as const, label: "Session", items: session },
    { id: "danger" as const, label: "", items: danger },
  ].filter((g) => g.items.length);
  return { groups, more };
}

/** One mode of the Workers… picker. */
export interface WorkersMode {
  key: "split" | "ask" | "flock";
  label: string;
  /** The picker's letter for it. */
  letter: string;
  /** The default shortcut (the pane passes the live rebinds). */
  keys?: string;
  note: string;
  /** A switch (Workers on every prompt): its state. */
  checked?: boolean;
  /** Why it doesn't apply right now ("" = it does). */
  why: string;
  run(): void | Promise<unknown>;
}

/** The Workers… picker's three modes — the one entry for workers, whatever
 * engine each runs on:
 *
 *   Let the agent split this now   a split team run (POST …/split): the agent
 *                                  proposes workers with separate paths, you
 *                                  approve them on its Thread tab
 *   Ask for workers once           Alt+G: the workers request typed into its
 *                                  terminal, no Enter
 *   Workers on every prompt        Alt+Shift+G: a ✓ switch, the server adds its
 *                                  words to everything you send — by default
 *                                  the agent places each prompt (here,
 *                                  workers, or its own branch) */
export function workersModes(inst: Instance, ctx: ActionCtx): WorkersMode[] {
  const title = inst.title;
  const name = displayName(title);
  const on = !!inst.flock;
  const splitWhy = isRemote(inst) ? "Split runs on the machine the session lives on" : splitBlockReason(ctx.caps, inst);
  const paused = inst.status === "paused";
  // An agent that gets no MindFlock tools can't see or message other
  // sessions: each mode says so in its words (lib/capabilities).
  const noTools = lacks(inst.provider, "mcp");
  return [
    {
      key: "split",
      label: "Let the agent split this now",
      letter: "S",
      note: "It proposes workers, each with its own paths; you approve them on its Team run tab",
      why: noTools || splitWhy,
      run: () => call(name, () => splitSession(inst, name)),
    },
    {
      key: "ask",
      label: "Ask for workers once",
      letter: "A",
      keys: ASK_WORKERS_KEYS,
      note: "Types the workers request into its terminal — add the task, press Enter",
      why: noTools || (paused ? "Its agent is paused — resume it first" : ""),
      run: () => void insertWorkersRequest(title),
    },
    {
      key: "flock",
      label: "Workers on every prompt",
      letter: "E",
      keys: FLOCK_KEYS,
      checked: on,
      note: flockModeNote(on),
      why: on ? "" : noTools,
      run: () => void toggleFlock(title),
    },
  ];
}
