/** The New dialog's create path, lifted out of NewSessionDialog.tsx: the one
 * body builder, the one POST /api/instances (and everything that follows it),
 * the run-mode start and the submit that picks between them. Built per render
 * from the dialog's state, exactly as the closures it replaces were, so a
 * caller that reaches postCreate from a several-renders-old closure (page 1's
 * immediate start, after a model turn) still sees that render's form. */

import { fullPathHint } from "./serverPaths";
import { memoryConfirmOf, withMemoryConfirm, type Elsewhere } from "./memoryConfirm";
import { batchProfile } from "./nextWithRoom";
import { ApiError } from "../api/client";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import type { Instance } from "../api/types";
import { refreshInstances } from "../state/queries";
import { deviceApi, deviceTitle } from "./devices";
import { rememberNewSessionChoice, useUi } from "../state/store";
import { toast } from "./toast";
import { placedToast, type PlacementDecision } from "./placement";
import { claimTry } from "./couldntDo";
import {
  clearStaleAlias,
  failPendingSession,
  landPendingSession,
  selectSession,
  startPendingCreate,
} from "./sessionActions";
import { tokenize } from "../components/dialogs/FlagChips";
import { startedWords } from "../components/work/ManyLines";
import type { RunDraft } from "../components/dialogs/NewList";
import { setLaneWhenReady, type Lane } from "./laneActions";
import { ROUTE_LABEL, laneOfRoute } from "./autopilot";
import { clampSplit } from "./runStart";
import {
  baseBranchFields,
  isNameQuery,
  pendingTitleFor,
  submitHoldReason,
  type PlanFolderAction,
} from "../components/dialogs/newSession";
import {
  accountWords,
  routeFailedWords,
  startRefusal,
  type StartAccount,
} from "../components/dialogs/newSession/startWords";
import { landingCreated, landingFailed, landingPending, takeLanding } from "../components/dialogs/newSession/landing";
import { showStartedRun } from "./routesPick";

/** What the dialog had chosen at the press: the route (a saved route's id,
 * builtin:* or builtin:lane-*; "none" = Just the agent) and its name, and
 * the "Ask me before it ships" toggle. Read through a ref, because an
 * immediate start reaches postCreate from a closure several renders old. */
export type AtPress = { lane: Lane; askFirst: boolean; route: string; routeName: string };

/** The 202 of the one start path (POST /api/instances): the session, how its
 * route went, and the account the pool picked when it was not the default. */
export type StartAnswer = Instance & {
  route?: { plan?: string; flight?: string | null; error?: string };
  account?: StartAccount;
  placement?: PlacementDecision;
};

/** The 202 of POST /api/instances/batch (several sessions at once): the
 * names in task order, how many wait their turn, the ones refused. */
export type BatchAnswer = {
  titles: string[];
  started: { title: string; queued?: boolean; position?: number }[];
  waiting: number;
  failed: { task: string; error: string; status: number }[];
  count: number;
};

/** Several sessions from New's lines: the tasks, and the id that makes a
 * second press answer the first instead of starting them again. */
/** Several sessions: each line, or a line in a project of its own as
 * `{task, repo_path}` (lib/linePlaces). */
export type ManyStart = { tasks: Array<string | { task: string; repo_path: string }>; requestId: string };

/** What the create path reads from the dialog at the render it was built in. */
export interface NewSessionSubmitCtx {
  title: string;
  repoPath: string;
  /** A General session: no folder, no repo ("Ask or do anything on this
   * computer") — the body says `general: true` and the folder guards rest. */
  general?: boolean;
  prompt: string;
  program: string;
  planFirst: boolean;
  planOk: boolean;
  launchArgs: string;
  profileId: string;
  /** The account the server picks for one person's start when none is
   * picked ("Next with room", lib/nextWithRoom); "" = none. */
  roomProfileId?: string;
  profileModel: string;
  strategy: string;
  inPlace: boolean;
  initRepo: boolean;
  provision: boolean;
  baseBranch: string;
  baseIsRemote: boolean;
  continueOn: string;
  activeTemplate: string;
  maxPieces: number;
  splitLimit: number;
  runMode: boolean;
  splitOn: boolean;
  laneNeedsWorktree: boolean;
  newFolderBlocked: string;
  provisionBlocked: string;
  draft: RunDraft;
  laneAtPress: MutableRefObject<AtPress>;
  deviceRef: MutableRefObject<string>;
  /** Runs on = Auto: the create carries `place: "auto"` (docs/placement.md). */
  autoRef?: MutableRefObject<boolean>;
  failedReopen: MutableRefObject<boolean>;
  submitArmAt: MutableRefObject<number>;
  setError: Dispatch<SetStateAction<string>>;
  setPlanError: Dispatch<SetStateAction<string>>;
  setPromptOpen: Dispatch<SetStateAction<boolean>>;
  setPage: Dispatch<SetStateAction<number>>;
  planFolderDo: Dispatch<PlanFolderAction>;
  closeDialog: () => void;
  /** This computer is short on memory and `there` has room (SPEC §13.1
   * step 1, OD-64): preset the Where chip to it and say true, and the form
   * comes back with no question; false (it can't be picked here) asks as
   * before. */
  onShort?: (there: Elsewhere) => boolean;
  /** The Where chip's "start here anyway": the next create here carries
   * `start_anyway`, once, so no question follows the click. */
  startAnywayRef?: MutableRefObject<boolean>;
  /** The server found no folder at `path` (400 `reason: "no_folder"`): mark
   * the folder missing, so the line under it says so with Create this
   * folder, and say true to come back on the short form (newcomer judge 10,
   * finding 12: it opened the long one, the folder half off the top). */
  onNoFolder?: (path: string) => boolean;
}

/** A refusal that is about the folder alone: the server found nothing there. */
export function noFolderPath(err: unknown): string {
  const body = err instanceof ApiError ? (err as ApiError & { body?: { reason?: string; path?: string } }).body : null;
  return body && typeof body === "object" && body.reason === "no_folder" ? String(body.path || "") || " " : "";
}

/** A start this computer is too short for, with a computer of yours that has
 * room: New comes back with its Where chip there (no question). */
export class ShortHere extends Error {
  there: Elsewhere;
  constructor(there: Elsewhere) {
    super("Memory: tight here");
    this.there = there;
  }
}

export function newSessionSubmit(ctx: NewSessionSubmitCtx) {
  const {
    title,
    repoPath,
    general = false,
    prompt,
    program,
    planFirst,
    planOk,
    launchArgs,
    profileId,
    profileModel,
    strategy,
    inPlace,
    initRepo,
    provision,
    baseBranch,
    baseIsRemote,
    continueOn,
    activeTemplate,
    maxPieces,
    splitLimit,
    runMode,
    splitOn,
    laneNeedsWorktree,
    newFolderBlocked,
    provisionBlocked,
    draft,
    laneAtPress,
    deviceRef,
    autoRef,
    failedReopen,
    submitArmAt,
    setError,
    setPlanError,
    setPromptOpen,
    setPage,
    planFolderDo,
    closeDialog,
  } = ctx;

  /** A start in run mode: POST /api/runs, and the dialog closes only once the
   * server has taken it — a refusal ("one-for-all needs a single repository",
   * "repo_path must be a git repository") has to land beside the choices it
   * is about: page 1's note for a batch, the form's error row for a split. */
  const startRun = async () => {
    const fail = splitOn ? setError : setPlanError;
    setPlanError("");
    setError("");
    if (splitOn && !prompt.trim()) {
      setPromptOpen(true);
      fail("Splitting into workers needs a task — write it in the Task below, or untick “Let it split”.");
      return;
    }
    const r = await draft.start({
      split: splitOn,
      maxPieces: clampSplit(maxPieces, splitLimit),
      name: title.trim(),
      initRepo,
    });
    if (!r.ok) {
      if (r.error) fail(r.error);
      return;
    }
    const n = Array.isArray(r.body.items) ? r.body.items.length : 0;
    const name = String(r.body.name || "");
    closeDialog();
    refreshInstances();
    if (splitOn)
      toast(
        `Starting it${name ? " — “" + name + "”" : ""}. Its agent decides whether to split; a plan shows in its Team run tab`,
        { duration: 6000 }
      );
    else if (n >= 2) {
      const c = Math.min(n, draft.concurrency);
      toast(
        `Started “${name}” — ${n} sessions, ${c === n ? "all at once" : c + " at a time"} · route ${ROUTE_LABEL[draft.lane]}`,
        { duration: 6000 }
      );
    } else toast("Starting it — the session appears in the rail", { duration: 4000 });
  };

  /** Report a create that never happened. The line beside the Create button is
   * the primary surface, but this card scrolls and its actions row is off the
   * bottom of a small window (and a reopened dialog comes back scrolled to the
   * top), so the same words also go to the toast — fixed to the viewport, and
   * impossible to be scrolled away from. */
  const failCreate = (msg: string) => {
    setError(msg);
    // An error, marked as one: never the plain toast's tick beside it.
    toast(msg, { duration: 9000, error: true });
  };

  /** The create body for one session.
   *
   * The six fields a plan decides are PARAMETERS; everything else — agent,
   * launch flags, account, model pin, workspace strategy — is read from the
   * form, where it is either the user's own pick or the default loaded when the
   * dialog opened, and where no plan ever writes. That split is what lets an
   * immediate start build a body from an answer it has just received while the
   * form still holds the previous opening's values. */
  const buildBody = (p: {
    title: string;
    repoPath: string;
    prompt: string;
    inPlace: boolean;
    initRepo: boolean;
    provisioned: boolean;
    /** The Base branch pick; "" = the server's own choice. */
    baseBranch?: string;
    /** The pick is a remote-tracking name ("origin/feature"). */
    baseBranchRemote?: boolean;
    /** Work ON that remote branch itself instead of a new one. */
    continueBranch?: boolean;
    /** A General session: no repo_path, no workspace fields at all. */
    general?: boolean;
  }): Record<string, unknown> => {
    const body: Record<string, unknown> = {
      title: p.title.trim(),
      program: program.trim(),
      repo_path: p.general ? "" : p.repoPath.trim(),
    };
    if (p.general) body.general = true;
    const promptVal = p.prompt.trim();
    if (promptVal) body.prompt = promptVal;
    // The server appends the plan request to the prompt (and never twice).
    if (planFirst && planOk) body.plan_first = true;
    // Sent EXPLICITLY (even empty) so a toggled-off default is honored.
    body.launch_args = tokenize(launchArgs);
    // Absent = inherit the app-wide default account (same tri-state as
    // launch_args), so only an explicit pick rides along.
    if (profileId) body.profile_id = profileId;
    // The Model pick, with or without an account (the agent's own Fable /
    // Opus…, or a key account's model). "" = Default: NO key at all, so the
    // CLI runs on whatever it normally uses.
    if (profileModel.trim()) body.profile_model = profileModel.trim();
    if (p.general) {
      // Nothing about a workspace: the server makes the session's own folder.
    } else if (p.provisioned) {
      body.provisioned = true;
      body.workspace_strategy = strategy;
      if (body.repo_path) body.init_repo = p.initRepo;
    } else {
      body.init_repo = p.initRepo;
      body.in_place = p.inPlace;
      // A chosen base for a NEW WORKTREE only — the server refuses the pair
      // for in-place and provisioned sessions, and base_branch needs base_ref.
      // base_ref is the thing the worktree is cut from (a remote-tracking
      // name included); base_branch is the branch its diff and PR are read
      // against, which never carries a remote prefix — "origin/feature" cuts
      // from the remote and compares against "feature". "Work on feature
      // itself" sends continue_branch instead (baseBranchFields).
      const base = (p.baseBranch || "").trim();
      if (base && !p.inPlace)
        Object.assign(body, baseBranchFields(base, !!p.baseBranchRemote, !!p.continueBranch));
      // None picked: the project's main branch, whatever its folder has open
      // (backend core/repo_branches start_point).
      else if (!p.inPlace) body.from_main = true;
    }
    return body;
  };

  /** POST the create, and own everything that follows it.
   *
   * BOTH ways of starting a session end here — the form's Start on page 2, and
   * page 1's Start when the sentence named one known git repo (an instant
   * start, which never shows the form) — so
   * the optimistic close, the pending row, the alias fix and the failure reopen
   * happen once and identically. It takes a finished body rather than reading
   * state because that is the only way the second caller can work: applyPlan's
   * setState calls have not been flushed when an immediate start needs the
   * values, so it passes the answer's own fields and this function cannot tell
   * the two apart. Resolves true once the server made the session, false
   * when it refused (the form is back on screen saying why). */
  const postCreate = async (body: Record<string, unknown>): Promise<boolean> => {
    // The route picked in the dialog, as it stood at the press. Read through
    // a ref: an immediate start reaches here from a closure that is several
    // renders old. It rides on the create itself (the one start path, SPEC
    // §8.5): the server checks it before anything is made and starts it on
    // the session it makes, so there is no second call after the create.
    const { askFirst, route, routeName } = laneAtPress.current;
    body.plan = route || "none";
    body.from = "new";
    setError("Creating…");
    // Close NOW with an optimistic "provisioning" row — the POST can take
    // seconds; on failure the dialog re-opens with fields and error intact.
    // Where it was aimed at the press — the picker can move once the dialog
    // has closed and reopened while this POST is still in flight.
    const target = deviceRef.current;
    if (!target && autoRef?.current) body.place = "auto";
    // Named as the server will name it (the dialog's preview) — or no row at
    // all, and a "Creating…" toast, when there is nothing to name it from:
    // a row called "untitled" never shows during a create.
    const guess = startPendingCreate(pendingTitleFor(body), target);
    // Started with the Canvas on screen from a spot the person clicked (a
    // double-click, a drop): the session's line lands there. Otherwise null,
    // and it takes the next automatic place.
    const landing = takeLanding();
    landingPending(landing, guess);
    closeDialog();
    try {
      // On another device the create is answered there, and the session joins
      // this rail under its namespaced title (the server refreshes that
      // device's list before answering, so the row is already in the poll).
      // A person's create: while memory is low the server asks first, and
      // Start anyway resends it (lib/memoryConfirm). Cancel lands back on the
      // form, which says why.
      // The Where chip's "start here anyway" (OD-64): this once, no question.
      const anywayNow = !target && !!ctx.startAnywayRef?.current;
      if (ctx.startAnywayRef) ctx.startAnywayRef.current = false;
      const made = await withMemoryConfirm("a new agent", async (anyway) => {
        try {
          return await deviceApi(target)<StartAnswer>("/api/instances", {
            json: anyway || anywayNow ? { ...body, start_anyway: true } : body,
          });
        } catch (e) {
          // Short here, with a computer of yours that has room: the form
          // comes back with Where on it, instead of the question.
          const there = !target && !anyway ? memoryConfirmOf(e)?.elsewhere : undefined;
          if (there && ctx.onShort?.(there)) throw new ShortHere(there);
          throw e;
        }
      });
      const inst = { ...made, title: deviceTitle(target, made.title) };
      // Auto sent it elsewhere (or fell back here): say where and why.
      const placed = placedToast(made.placement);
      if (placed) toast(placed);
      // The session was made but its route was not (the session stays, on
      // Just the agent): say so, in words, rather than leave it to be found.
      if (made.route?.error) toast(routeFailedWords(inst.title, routeName, made.route.error), { error: true, duration: 9000 });
      // The pool started it on another account than the default: say which and why.
      const moved = accountWords(made.account);
      if (moved) toast(moved, { duration: 6000 });
      // The pending row BECOMES the answer, in place — renamed when the
      // server numbered it ("-2") — before the refresh, so there is never a
      // moment with no row, or with two.
      if (guess) landPendingSession(guess, inst);
      landingCreated(landing, inst.title, guess);
      // The create came back 200, so the plan's folder is on disk now — and the
      // question about making it goes with it. A reopen deliberately KEEPS the
      // plan (see planFolderReducer), so without this the next opening would
      // offer to create a folder that is already there.
      planFolderDo({ t: "created" });
      // What Name → Enter reuses next time in this folder.
      if (!target && !body.general)
        rememberNewSessionChoice(String(body.repo_path || ""), {
          template: activeTemplate,
          program: String(body.program || ""),
          profile_id: String(body.profile_id || ""),
        });
      // A "Couldn't do" Try again: the new session is its item's next try.
      if (!target) claimTry(inst.title, body);
      // Same reason as the guess in addPendingSession: the server's real title
      // must not arrive wearing a closed session's rename.
      clearStaleAlias(inst.title);
      await refreshInstances();
      // Plan first lands on the Map's Plan section, to watch the plan arrive
      // and press Go there; anything else on the Agent tab.
      if (body.plan_first) useUi.getState().openMap(inst.title, { section: "plan" });
      // Started on a route from the Routes page: its run, not the editor.
      else if (!made.route?.error && showStartedRun(inst.title, route)) selectSession(inst.title, { noKeyboard: true });
      else selectSession(inst.title);
      // "Ask me before it ships" is the one choice the create can't carry
      // (a lane route arms its lane without it): only when it is ticked does
      // the lane get re-armed with it, once the workspace is there.
      const lane = laneOfRoute(route);
      if (askFirst && lane && lane !== "leave" && !body.general && !made.route?.error)
        void setLaneWhenReady(inst.title, lane, true);
      return true;
    } catch (err) {
      if (guess) failPendingSession(guess);
      landingFailed(landing, guess);
      if (err instanceof ShortHere) {
        // Not a failure: the same form, on page 1 where the Where chip is,
        // with the task still in the box. Nothing to fix, so no error line.
        setError("");
        const ui = useUi.getState();
        if (ui.openDialog !== "new-session") {
          failedReopen.current = true;
          setPage(1);
          ui.openDialogFor("new-session");
        }
        return false;
      }
      // No folder there: the same short form, the line under the folder
      // saying so with Create this folder — nothing else to fix.
      const missing = noFolderPath(err);
      if (missing && ctx.onNoFolder?.(missing.trim())) {
        setError("");
        toast((err as Error).message, { duration: 9000, error: true });
        const ui = useUi.getState();
        if (ui.openDialog !== "new-session") {
          failedReopen.current = true;
          setPage(1);
          ui.openDialogFor("new-session");
        }
        return false;
      }
      // A refused route (400 {error, code, field}) is said in plain words;
      // anything else is the server's own sentence.
      failCreate(err instanceof ApiError ? startRefusal(err.body, err.message, routeName) : (err as Error).message);
      const ui = useUi.getState();
      // Armed only when there is a reopen to arm it for. Someone who reopened
      // the dialog by hand while the POST was in flight is already looking at
      // it, and a flag left set here would go on to suppress the reset of an
      // open that had nothing to do with this failure.
      if (ui.openDialog !== "new-session") {
        failedReopen.current = true;
        // The FORM, not the sentence — including for a create fired from page
        // 1, which is the case that needs it most: a refused create is a thing
        // to fix, every field to fix it with is here, and applyPlan has already
        // put the plan's values in them. Set before the reopen, because the
        // reset effect early-returns on failedReopen and will not touch it.
        setPage(2);
        ui.openDialogFor("new-session");
      }
      return false;
    }
  };

  /** Several sessions at once (New's lines, SPEC §8.4.1): the body every
   * one of them shares — the same agent, account, folder, computer and
   * route a single start sends — plus `tasks`, in ONE POST
   * /api/instances/batch, where each task goes through the one start path.
   * The dialog stays open (and says "Starting…") until the server answers,
   * so a refusal lands beside the switch; `requestId` makes a second press
   * answer the first. Resolves true once the server started any. */
  const postMany = async (body: Record<string, unknown>, many: ManyStart): Promise<boolean> => {
    const { route, routeName } = laneAtPress.current;
    delete body.title;
    delete body.prompt;
    body.plan = route || "none";
    body.from = "new";
    const target = deviceRef.current;
    if (!target && autoRef?.current) body.place = "auto";
    // Every line on the account one start would get (lib/nextWithRoom).
    const account = batchProfile(String(body.profile_id || ""), ctx.roomProfileId || "");
    if (account && !target) body.profile_id = account;
    setError("");
    try {
      const made = await withMemoryConfirm(many.tasks.length + " new agents", (anyway) =>
        deviceApi(target)<BatchAnswer>("/api/instances/batch", {
          json: { ...body, tasks: many.tasks, request_id: many.requestId, ...(anyway ? { start_anyway: true } : {}) },
        })
      );
      closeDialog();
      const titles = (made.titles || []).map((t) => deviceTitle(target, t));
      const said = startedWords(titles, made.waiting || 0);
      toast(said, { duration: 8000, title: said });
      for (const f of made.failed || []) toast("Couldn't start “" + f.task.split("\n")[0] + "”: " + f.error, { error: true, duration: 9000 });
      await refreshInstances();
      if (titles[0]) selectSession(titles[0]);
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? startRefusal(err.body, err.message, routeName) : (err as Error).message);
      return false;
    }
  };

  /** Create from the form. `over.prompt` is page 1's Create session, which
   * starts from the sentence as typed (it is also written into the Task box,
   * so a refusal lands on a form that still holds it). Resolves true once a
   * create or run has been sent, false when a guard refused it here. */
  const submit = async (over: { prompt?: string; many?: ManyStart } = {}): Promise<boolean> => {
    if (runMode) {
      if (splitOn && isNameQuery(repoPath)) {
        setError(
          `“${repoPath.trim()}” is a name to look up, not a folder — pick one of the matches, or type a full path.`
        );
        return false;
      }
      void startRun();
      return true;
    }
    const held = submitHoldReason(submitArmAt.current, Date.now());
    if (held) {
      // First, and — like the guards below — before the optimistic close:
      // once the dialog has shut there is nothing on screen to correct. setError
      // rather than failCreate because a half-second hold is not a create
      // failure and does not deserve a nine-second toast for it.
      setError(held);
      return false;
    }
    if (general) {
      // No folder to check: the guards below are all about one.
      const body = buildBody({ title, repoPath: "", prompt: over.prompt ?? prompt, inPlace: false, initRepo: false, provisioned: false, general: true });
      await (over.many ? postMany(body, over.many) : postCreate(body));
      return true;
    }
    if (newFolderBlocked) {
      // failCreate, not setError, for the reason its two siblings below give:
      // this card scrolls, its actions row is off the bottom of a small window,
      // and the refusal has to reach somebody whose confirm row is three screens
      // up. And before the optimistic close, like every guard here — once the
      // dialog has shut the directory is made and there is nothing to correct.
      failCreate(newFolderBlocked);
      return false;
    }
    if (provisionBlocked) {
      // Before the optimistic close below, for the same reason the name guard
      // is: once the dialog has shut there is nothing on screen to correct.
      failCreate(provisionBlocked);
      return false;
    }
    if (isNameQuery(repoPath)) {
      // Every way of reaching Create lands here — the button, Ctrl/Cmd+Enter,
      // and Enter in any other field — so this is the one place that can stop a
      // search term being sent as a folder. It has to stop it BEFORE the
      // optimistic close below: the dialog shuts and the POST goes out in the
      // same breath, so by the time the server has made its stray directory
      // there is nothing left on screen to cancel. See isNameQuery for what the
      // server does with a name.
      failCreate(
        `“${repoPath.trim()}” is a name to look up, not a folder — pick one of the matches, or type ${fullPathHint()} (Browse… fills one in).`
      );
      return false;
    }
    const body = buildBody({
      title,
      repoPath,
      prompt: over.prompt ?? prompt,
      inPlace: inPlace && !laneNeedsWorktree,
      initRepo,
      provisioned: provision,
      baseBranch,
      baseBranchRemote: baseIsRemote,
      continueBranch: !!baseBranch && continueOn === baseBranch,
    });
    // Several of New's lines: each its own session, none of them in place
    // (two agents in one folder would edit each other's files).
    if (over.many) {
      if (body.in_place) body.in_place = false;
      return postMany(body, over.many);
    }
    await postCreate(body);
    return true;
  };

  return { failCreate, buildBody, postCreate, postMany, startRun, submit };
}
