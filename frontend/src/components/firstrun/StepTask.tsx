/** First run, step 3: "What should it do first?" (SPEC §10.1, row 3 and its
 * continuation; the landing row).
 *
 * The card (./FirstRun) draws the question, the line under it and the
 * footer (Start); this is the body under them:
 *   - the work box (WorkBox's own task box; its one destination here is
 *     Start a new session, so it has no destination rows): Enter starts,
 *     Shift+Enter is a new line; Start stays disabled until there is a task;
 *   - three safe chips, each a whole first task (an empty project's own:
 *     there is no code to explain or test yet);
 *   - the summary line, each part a button: the agent (back to step 1), the
 *     folder (back to step 2), the branch (name it), and how much it asks (a
 *     click turns it to "doesn't ask", the agent's own flag). The route is
 *     not named to a person who has not met routes (SPEC §10.1; wave 1.20,
 *     N12): the first session is Just the agent;
 *   - "Later, tickets and pull requests can start work by themselves:" GitHub issues and
 *     PRs (on when the project's remote is on GitHub) · Shortcut · Jira ·
 *     Linear: a pick keeps its sign-in in Finish setting up, a chip left off
 *     takes it out; nothing here blocks Start;
 *   - the git name and email, only when git doesn't know them.
 *
 * Start is the one start path (POST /api/instances with `plan`); then the
 * card closes on the new session and the one welcome card, "Your first bird
 * is flying", shows in the corner (onboarding/WelcomeTour). */

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Instance, SetupStatus } from "../../api/types";
import { agentName } from "../../lib/agentNames";
import { isMemoryCancel, withMemoryConfirm } from "../../lib/memoryConfirm";
import { needsIdentity, type GithubStatus } from "../../lib/onboarding";
import { selectSession } from "../../lib/sessionActions";
import { toast } from "../../lib/toast";
import { queryClient, refreshInstances, useGithubStatus } from "../../state/queries";
import { titleFromPrompt } from "../dialogs/newSession";
import { tokenize } from "../dialogs/FlagChips";
import { JUST_THE_AGENT } from "../routes/RoutePicker";
import { SETUP_KEY } from "../setup/useSetup";
import { AgentLogo } from "../ui/AgentLogo";
import { Chip } from "../ui/Chip";
import { Field } from "../ui/Field";
import { showWelcome } from "../onboarding/WelcomeTour";
import type { FirstRunStepProps } from "./FirstRun";
import { firstRunProject, pickOf, useRecentRepos, type ProjectPick } from "./StepProject";
import "../work/workBox.css";
import "./stepTask.css";

// --- The words (exact copy, SPEC §10.1) ------------------------------------

export const TASK_PLACEHOLDER = "e.g. add a /health endpoint that returns the build version";

/** The safe first tasks, safest first. */
export const SAFE_CHIPS = ["Explain how this project fits together", "Find and fix a failing test", "Improve the README"] as const;

/** A new, empty project has no code to explain or test yet: its first
 * tasks start something (newcomer judge 5, finding 11). The CLI's
 * init_wizard.EMPTY_CHIPS says the same. */
export const EMPTY_CHIPS = ["Set up a starter app", "Add a README that says what this is for", "Ask me what to build, then plan it"] as const;
export const EMPTY_PLACEHOLDER = "e.g. a small web page that keeps a to-do list";

/** The chips for the project picked: an empty one gets its own. */
export function chipsFor(project: Pick<ProjectPick, "kind"> | null | undefined): readonly string[] {
  return project?.kind === "empty" ? EMPTY_CHIPS : SAFE_CHIPS;
}

export const ASKS_WORDS = "asks before it acts";
export const NO_ASK_WORDS = "doesn't ask";
export const ASKS_TIP = "It asks before running commands or editing outside its task. Click to change.";
export const NO_ASK_TIP = "Faster, but it can change anything in the project. Only for code you trust. Click to change.";

export const SOURCES_LINE = "Later, tickets and pull requests can start work by themselves:";

/** The work that can come in by itself, and the Finish setting up item each
 * one's sign-in waits in. */
export const SOURCES = [
  { id: "github", label: "GitHub issues and PRs", step: "github" },
  { id: "shortcut", label: "Shortcut", step: "tracker" },
  { id: "jira", label: "Jira", step: "tracker" },
  { id: "linear", label: "Linear", step: "tracker" },
] as const;
export type SourceId = (typeof SOURCES)[number]["id"];

/** The landing card's words live with the card (onboarding/WelcomeTour). */
export { BIRD_TITLE, landingLine } from "../onboarding/WelcomeTour";

// --- Pure helpers (vitest) ----------------------------------------------------

/** The summary's branch part: the name the session (and its branch) gets
 * from the task, or the one typed; "" before there is either. */
export function branchName(task: string, typed: string): string {
  return typed.trim() || titleFromPrompt(task);
}

/** Whether the session gets its own branch: a git repo, an empty project
 * made into one, or a plain folder the person said to make a project of;
 * else it works in the folder itself. */
export function ownBranch(p: ProjectPick | null, git: boolean): boolean {
  if (!git || !p) return false;
  return p.kind === "empty" || p.isGit || !!p.makeRepo;
}

/** The sources on by default: GitHub's when the project is on GitHub. */
export function defaultSources(p: ProjectPick | null): SourceId[] {
  return p?.kind === "repo" && p.github ? ["github"] : [];
}

/** What Start does to each Finish setting up item the chips speak for: a
 * picked source brings back one the person had skipped ("unskip"). A source
 * left off is not a skip: the person never said so, and Finish setting up
 * keeps it as "Not set up yet" (newcomer judge 4, finding 6: Start used to
 * mark GitHub and the tracker "Skipped for now" and the count fell by two).
 * An item already done is left alone. */
export function sourceSteps(on: readonly SourceId[], steps: SetupStatus["steps"] | undefined): Array<{ step: string; act: "unskip" }> {
  const out: Array<{ step: string; act: "unskip" }> = [];
  for (const step of ["github", "tracker"]) {
    const row = (steps || []).find((s) => s.id === step);
    if (!row || row.done) continue;
    const want = SOURCES.some((s) => s.step === step && on.includes(s.id));
    if (want && row.skipped) out.push({ step, act: "unskip" });
  }
  return out;
}

/** POST /api/instances' body for the first session (the one start path). */
export function startBody(o: {
  task: string;
  agent: string;
  project: ProjectPick;
  git: boolean;
  plan: string;
  name: string;
  skipFlag: string;
}): Record<string, unknown> {
  const body: Record<string, unknown> = { prompt: o.task.trim(), plan: o.plan || JUST_THE_AGENT };
  if (o.agent) body.program = o.agent;
  if (o.name.trim()) body.title = o.name.trim();
  body.repo_path = o.project.path;
  if (o.project.kind === "empty") {
    body.create_folder = true;
    if (o.git) body.init_repo = true;
  } else if (o.project.makeRepo && !o.project.isGit && o.git) {
    // "Make it a project" (step 2): git-init the folder, then its own branch.
    body.init_repo = true;
  } else if (!o.project.isGit || !o.git) {
    body.in_place = true;
  }
  if (o.skipFlag) body.extra_launch_args = tokenize(o.skipFlag);
  return body;
}

// --- Kept across a step change (Back to step 2 and on again) ----------------

let kept: { task: string; name: string; plan: string; noAsk: boolean; sources: SourceId[] | null } = {
  task: "",
  name: "",
  plan: JUST_THE_AGENT,
  noAsk: false,
  sources: null,
};

// --- The step -------------------------------------------------------------------

type Open = "" | "name";

/** The step, under the app's one query client (the same as the app root's),
 * so the shared hooks it uses (saved routes, GitHub status) work wherever
 * the card is drawn. */
export default function StepTask(props: FirstRunStepProps) {
  return (
    <QueryClientProvider client={queryClient}>
      <StepTaskLive {...props} />
    </QueryClientProvider>
  );
}

function StepTaskLive({ setReady, setOnNext, next, go }: FirstRunStepProps) {
  const { data: status } = useQuery(
    { queryKey: SETUP_KEY, queryFn: () => api<SetupStatus>("/api/setup"), staleTime: 30_000 },
    queryClient
  );
  const { data: recent } = useRecentRepos();
  const { data: ghRaw } = useGithubStatus();
  const gh = ghRaw as GithubStatus | undefined;
  const { data: managed } = useQuery(
    {
      queryKey: ["providers-manage"],
      queryFn: () => api<{ providers?: Array<{ name: string; skip_perms_flag?: string }> }>("/api/providers/manage"),
      staleTime: 60_000,
    },
    queryClient
  );

  const [task, setTask] = useState(kept.task);
  const [name, setName] = useState(kept.name);
  const plan = kept.plan;
  const [noAsk, setNoAsk] = useState(kept.noAsk);
  const [open, setOpen] = useState<Open>("");
  const [error, setError] = useState("");
  const [idName, setIdName] = useState("");
  const [idEmail, setIdEmail] = useState("");

  const git = recent ? recent.git : true;
  const project: ProjectPick | null = firstRunProject.get() ?? (recent?.repos[0] ? pickOf(recent.repos[0]) : null);
  const [sources, setSources] = useState<SourceId[] | null>(kept.sources);
  const on = sources ?? defaultSources(project);
  const agent = status?.default_provider || "";
  const skipFlag = (managed?.providers || []).find((p) => p.name === agent)?.skip_perms_flag || "";
  const askIdentity = git && needsIdentity(gh);

  useEffect(() => {
    kept = { task, name, plan, noAsk, sources };
  }, [task, name, plan, noAsk, sources]);

  // The suggested identity (from GitHub) fills the row once it is known.
  useEffect(() => {
    if (!gh?.identity_suggested) return;
    setIdName((v) => v || gh.identity?.name || gh.identity_suggested?.name || "");
    setIdEmail((v) => v || gh.identity?.email || gh.identity_suggested?.email || "");
  }, [gh]);

  useEffect(() => {
    setReady(!!task.trim() && !!project);
  }, [task, project, setReady]);

  // Start: the identity (when typed), the session, the sources' items.
  const latest = useRef({ task, name, plan, noAsk, on, project, agent, git, skipFlag, askIdentity, idName, idEmail, status });
  latest.current = { task, name, plan, noAsk, on, project, agent, git, skipFlag, askIdentity, idName, idEmail, status };
  useEffect(() => {
    setOnNext(async () => {
      const c = latest.current;
      if (!c.project || !c.task.trim()) return false;
      setError("");
      if (c.askIdentity && (c.idName.trim() || c.idEmail.trim())) {
        try {
          await api("/api/github/identity", { json: { name: c.idName.trim(), email: c.idEmail.trim() } });
        } catch (e) {
          setError("Your name for commits: " + ((e as Error).message || "couldn't save it"));
          return false;
        }
      }
      const body = startBody({
        task: c.task,
        agent: c.agent,
        project: c.project,
        git: c.git,
        plan: c.plan,
        name: c.name,
        skipFlag: c.noAsk ? c.skipFlag : "",
      });
      let made: Instance & { route?: { plan: string; flight?: string; error?: string } };
      try {
        made = await withMemoryConfirm("your first agent", (anyway) =>
          api<Instance & { route?: { plan: string; flight?: string; error?: string } }>("/api/instances", {
            json: anyway ? { ...body, start_anyway: true } : body,
          })
        );
      } catch (e) {
        if (!isMemoryCancel(e)) setError((e as Error).message || "The session didn't start.");
        return false;
      }
      for (const s of sourceSteps(c.on, c.status?.steps)) {
        void api(`/api/setup/${s.step}/${s.act}`, { method: "POST" }).catch(() => {});
      }
      kept = { task: "", name: "", plan: JUST_THE_AGENT, noAsk: false, sources: null };
      void refreshInstances().then(() => selectSession(made.title));
      showWelcome({ agent: agentName(c.agent || made.program || ""), title: made.title });
      if (made.route?.error) toast(made.route.error, { error: true });
      return true;
    });
    return () => setOnNext(null);
  }, [setOnNext]);

  return (
    <StepTaskBody
      task={task}
      onTask={(t) => {
        setTask(t);
        setError("");
      }}
      onEnter={() => next?.()}
      agent={agent}
      project={project}
      ownBranch={ownBranch(project, git)}
      branch={branchName(task, name)}
      name={name}
      onName={setName}
      noAsk={noAsk}
      canSkipAsk={!!skipFlag}
      onAsk={() => setNoAsk((v) => !v)}
      open={open}
      onOpen={(o) => setOpen((cur) => (cur === o ? "" : o))}
      onAgent={() => go?.(1)}
      onProject={() => go?.(2)}
      sources={on}
      onSource={(id) => setSources(on.includes(id) ? on.filter((x) => x !== id) : [...on, id])}
      askIdentity={askIdentity}
      idName={idName}
      idEmail={idEmail}
      onIdName={setIdName}
      onIdEmail={setIdEmail}
      error={error}
    />
  );
}

// --- The view (pure props, so vitest renders it) ----------------------------

export interface StepTaskViewProps {
  task: string;
  onTask(t: string): void;
  /** Enter in the task box: Start. */
  onEnter(): void;
  agent: string;
  project: ProjectPick | null;
  ownBranch: boolean;
  branch: string;
  name: string;
  onName(n: string): void;
  noAsk: boolean;
  /** The agent has a "don't ask" flag. */
  canSkipAsk: boolean;
  onAsk(): void;
  open: Open;
  onOpen(o: Exclude<Open, "">): void;
  onAgent(): void;
  onProject(): void;
  sources: readonly SourceId[];
  onSource(id: SourceId): void;
  askIdentity: boolean;
  idName: string;
  idEmail: string;
  onIdName(v: string): void;
  onIdEmail(v: string): void;
  error: string;
}

export function StepTaskBody(p: StepTaskViewProps) {
  const rows = Math.min(6, Math.max(2, p.task.split("\n").length));
  const boxKeys = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.altKey && !e.nativeEvent.isComposing) {
      // The card's own Ctrl/⌘+Enter would start it a second time.
      e.preventDefault();
      e.stopPropagation();
      if (p.task.trim()) p.onEnter();
    }
  };
  const sep = <span aria-hidden="true"> · </span>;
  return (
    <div className="fr-task-step">
      <div className="wb">
        <textarea
          className="wb-box"
          rows={rows}
          value={p.task}
          aria-label="Your first task"
          placeholder={p.project?.kind === "empty" ? EMPTY_PLACEHOLDER : TASK_PLACEHOLDER}
          onChange={(e) => p.onTask(e.target.value)}
          onKeyDown={boxKeys}
        />
      </div>
      <div className="fr-task-chips" role="group" aria-label="Or start with one of these">
        {chipsFor(p.project).map((t) => (
          <Chip key={t} selected={p.task === t} onClick={() => p.onTask(p.task === t ? "" : t)}>
            {t}
          </Chip>
        ))}
      </div>
      <div className="fr-summary" aria-label="What starts">
        {p.agent ? <AgentLogo agent={p.agent} size={14} decorative /> : null}
        <button type="button" className="fr-part" onClick={p.onAgent} title="Pick another agent">
          {p.agent ? agentName(p.agent) : "The default agent"}
        </button>
        {sep}
        <span>in </span>
        <button type="button" className="fr-part" onClick={p.onProject} title={p.project ? p.project.path : "Pick a project"}>
          {p.project ? p.project.name : "pick a project"}
        </button>
        {sep}
        {p.ownBranch ? (
          <button
            type="button"
            className="fr-part"
            aria-expanded={p.open === "name"}
            onClick={() => p.onOpen("name")}
            title="Name its branch"
          >
            new branch{p.branch ? <span className="fr-part-mono"> {p.branch}</span> : null}
          </button>
        ) : (
          <button type="button" className="fr-part" onClick={p.onProject} title="Not a git project: the agent changes your files directly. Pick another folder, or make it a project.">
            changes your files directly
          </button>
        )}
        {sep}
        <button
          type="button"
          className="fr-part"
          onClick={p.onAsk}
          disabled={!p.canSkipAsk && !p.noAsk}
          aria-pressed={p.noAsk}
          title={p.noAsk ? NO_ASK_TIP : p.canSkipAsk ? ASKS_TIP : "It asks before it acts; this agent has no setting to change that."}
        >
          {p.noAsk ? NO_ASK_WORDS : ASKS_WORDS}
        </button>
      </div>
      {p.open === "name" ? (
        <div className="fr-task-more">
          <Field
            label="Branch name"
            icon="branch"
            value={p.name}
            placeholder={p.branch || "named from the task"}
            onChange={p.onName}
            spellCheck={false}
            autoComplete="off"
          />
        </div>
      ) : null}
      <div className="fr-sources" role="group" aria-label={SOURCES_LINE}>
        <span className="fr-sources-line">{SOURCES_LINE}</span>
        {SOURCES.map((s) => (
          <Chip
            key={s.id}
            selected={p.sources.includes(s.id)}
            onClick={() => p.onSource(s.id)}
            title={p.sources.includes(s.id) ? "Its sign-in waits in Finish setting up" : "Connect " + s.label + " later, in Finish setting up"}
          >
            {s.label}
          </Chip>
        ))}
      </div>
      {p.askIdentity ? (
        <div className="fr-identity">
          <span className="fr-identity-line">Your name on commits (git doesn't know it yet):</span>
          <Field label="Your name" placeholder="Name" value={p.idName} onChange={p.onIdName} autoComplete="name" />
          <Field label="Your email" placeholder="Email" type="email" value={p.idEmail} onChange={p.onIdEmail} autoComplete="email" />
        </div>
      ) : null}
      {p.error ? (
        <p className="fr-task-error" role="alert">
          {p.error}
        </p>
      ) : null}
    </div>
  );
}
