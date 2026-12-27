/** A worker forked from a session (the tile menu's Start worker,
 * grid/TileMenuExtras): its create body and the create itself.
 *
 * What is left of the Canvas's old new-session card (retired in wave 1.20:
 * the Canvas opens the one New dialog now). The body is the New dialog's own
 * (`newSessionSubmit(ctx).buildBody`), so the prompt, the worktree rules and
 * the launch flags are exactly what the dialog would send; a fork adds a
 * worktree on the parent's branch and the lineage keys, as `spawn_session`
 * does. */

import { api } from "../api/client";
import type { Instance } from "../api/types";
import { deviceApi, deviceTitle } from "./devices";
import { withMemoryConfirm } from "./memoryConfirm";
import { newSessionSubmit, type NewSessionSubmitCtx } from "./newSessionSubmit";

/** The New dialog's fields a create body is built from. */
export interface BlockOptions {
  /** "" = the app's default account; "default" = the CLI's own login. */
  profileId: string;
  /** A key account's model ("" = the account's own pin). */
  profileModel: string;
  /** Work in the folder itself instead of a worktree of its own. */
  inPlace: boolean;
  /** The worktree's base ("" = the server's choice). */
  baseBranch: string;
  /** The base is a remote-tracking name ("origin/feature"). */
  baseRemote: boolean;
  /** The template picked ("" = none). */
  template: string;
  /** A template's workspace. */
  provision: boolean;
  strategy: string;
  initRepo: boolean;
  /** "" = this device; else a connected tailnet device. */
  device: string;
}

export function defaultOptions(): BlockOptions {
  return {
    profileId: "",
    profileModel: "",
    inPlace: false,
    baseBranch: "",
    baseRemote: false,
    template: "",
    provision: false,
    strategy: "worktree",
    initRepo: false,
    device: "",
  };
}

/** The session a worker forks from: its title, its repository, its branch. */
export interface ParentChoice {
  title: string;
  repo: string;
  branch: string;
}

/** The MCP's slug (backend/mcp/tools.py `_slug`). */
function slug(text: string): string {
  return (text || "").replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^[-.]+|[-.]+$/g, "");
}

/** A worker's title the way `spawn_session` names one: the lowest free
 * `<parent>-w<N>` (the parent slugged, at most 40 characters). */
export function workerTitle(parent: string, taken: Iterable<string>): string {
  const s = slug(parent).slice(0, 40);
  const prefix = s ? s + "-w" : "worker-";
  const used = new Set(taken);
  let n = 1;
  while (used.has(prefix + n)) n++;
  return prefix + n;
}

/** What a fork does to the options: a worktree (never in place, never
 * provisioned) on this device, based on the parent's branch — so the body
 * builder cuts it at the parent's HEAD and reads its diff against it, as
 * `spawn_session` does. */
export function forkOptions(o: BlockOptions, parent: Pick<ParentChoice, "branch">): BlockOptions {
  return { ...o, inPlace: false, provision: false, strategy: "worktree", initRepo: false, device: "", baseBranch: parent.branch, baseRemote: false };
}

/** The lineage keys a fork adds to the create body (the server's
 * `parent` / `spawned`, as `spawn_session` sends them). */
export function forkFields(parent: Pick<ParentChoice, "title">): { parent: string; spawned: true } {
  return { parent: parent.title, spawned: true };
}

/** What a create is made of: the folder, the task, the agent, the options,
 * and the session it forks from (null = none). */
export interface BlockChoice {
  repo: string;
  prompt: string;
  program: string;
  launchArgs: string;
  options: BlockOptions;
  /** The session's title ("" = the server names it from the task). */
  title?: string;
  parent?: ParentChoice | null;
}

const noop = () => {};

/** The New dialog's create body, with these choices and the dialog's own
 * defaults for everything else. A fork rides the same body: its repository,
 * a worktree on the parent's branch (forkOptions), the lineage keys
 * (forkFields). */
export function blockBody(c: BlockChoice): Record<string, unknown> {
  const ref = <T>(v: T) => ({ current: v });
  const o = c.parent ? forkOptions(c.options, c.parent) : c.options;
  const repo = c.parent ? c.parent.repo : c.repo;
  const ctx: NewSessionSubmitCtx = {
    title: c.title || "",
    repoPath: repo,
    prompt: c.prompt,
    program: c.program,
    planFirst: false,
    planOk: false,
    launchArgs: c.launchArgs,
    profileId: o.device ? "" : o.profileId,
    profileModel: o.device ? "" : o.profileModel,
    strategy: o.strategy,
    inPlace: o.inPlace,
    initRepo: o.initRepo,
    provision: o.provision,
    baseBranch: o.baseBranch,
    baseIsRemote: o.baseRemote,
    continueOn: "",
    activeTemplate: o.template,
    maxPieces: 0,
    splitLimit: 0,
    runMode: false,
    splitOn: false,
    laneNeedsWorktree: false,
    newFolderBlocked: "",
    provisionBlocked: "",
    draft: null as unknown as NewSessionSubmitCtx["draft"],
    laneAtPress: ref({ lane: "leave", askFirst: false }) as NewSessionSubmitCtx["laneAtPress"],
    deviceRef: ref(o.device),
    failedReopen: ref(false),
    submitArmAt: ref(0),
    setError: noop,
    setPlanError: noop,
    setPromptOpen: noop,
    setPage: noop,
    planFolderDo: noop,
    closeDialog: noop,
  };
  const body = newSessionSubmit(ctx).buildBody({
    title: c.title || "",
    repoPath: repo,
    prompt: c.prompt,
    inPlace: o.inPlace,
    initRepo: o.initRepo,
    provisioned: o.provision,
    baseBranch: o.baseBranch,
    baseBranchRemote: o.baseRemote,
  });
  return c.parent ? { ...body, ...forkFields(c.parent) } : body;
}

/** POST the create — here, or on the device it is aimed at, where the
 * session joins the rail under its namespaced title (the New dialog's
 * `postCreate` does the same). Resolves the session's title. */
export async function postInstance(body: Record<string, unknown>, device: string): Promise<string> {
  if (device) return deviceTitle(device, (await deviceApi(device)<Instance>("/api/instances", { json: body })).title);
  // A person's create: while memory is low the server asks first, and Start
  // anyway resends it (lib/memoryConfirm).
  const inst = await withMemoryConfirm("a new agent", async (anyway) =>
    anyway
      ? await api<Instance>("/api/instances", { json: { ...body, start_anyway: true } })
      : await api<Instance>("/api/instances", { json: body })
  );
  return inst.title;
}
