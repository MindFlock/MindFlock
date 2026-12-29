/** First run, step 2: "Which project?" (SPEC §10.1, row 2).
 *
 * The card (./FirstRun) draws the question, the line under it and the
 * footer; this is the body under them:
 *   - the git repos found on this computer, most recently changed first
 *     (GET /api/repos/recent): the name, its branch and "changed 2 h ago",
 *     the path; the first is picked already, so Continue is one click;
 *   - Choose another folder… (the New dialog's folder browser, inline: the
 *     card is the top layer, so nothing it needs opens under it) ·
 *     Clone from a URL… (POST /api/repos/clone) · Start an empty project
 *     (a new folder and git repo, made when Start creates the session);
 *     with no repo found, the last two lead;
 *   - without git, one note: sessions still run, in the folder itself;
 *   - a folder that is not a git project (the home folder above all) is said
 *     plainly before Continue (wave 1.20, N5): "Pick another folder", "Make
 *     it a project" (never for the home folder or one above it) and, quiet,
 *     "Go on anyway" — Continue waits for one of them. The card's line "Your
 *     folder stays as it is" shows only when it is true (`keepsFolder`).
 *
 * The pick is kept (firstRunProject) for step 3, which names it on its
 * summary line and starts the session in it, and survives a reload. */

import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { queryClient } from "../../state/queries";
import { FolderBrowser } from "../dialogs/newSession/FolderBrowser";
import { homeOrAbove } from "../dialogs/newSession";

export { homeOrAbove };
import {
  DIRECT_LINE,
  GO_ON_ANYWAY,
  HOME_NOT_GIT_LINE,
  MADE_PROJECT_LINE,
  MAKE_PROJECT,
  NOT_GIT_LINE,
  PICK_ANOTHER,
} from "../dialogs/newSession/startWords";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import type { FirstRunStepProps } from "./FirstRun";
import "./stepProject.css";

// --- The words (exact copy, SPEC §10.1 and §10.4) ---------------------------

export const NO_GIT_LINE = "Git isn't installed — sessions still run, but in the folder itself.";
export const NONE_FOUND_LINE = "No projects found on this computer yet.";
export const CHOOSE_FOLDER = "Choose another folder…";
export const CLONE_URL = "Clone from a URL…";
export const START_EMPTY = "Start an empty project";
/** Step 2's line when its promise ("Your folder stays as it is") isn't true. */
export const PLAIN_LEAD = "The agent works in the folder you pick.";

// --- The data ---------------------------------------------------------------

/** One folder GET /api/repos/recent offers. */
export interface RecentRepo {
  path: string;
  name: string;
  is_git: boolean;
  source: string;
  /** The checked-out branch ("" for a plain folder). */
  branch: string;
  /** Epoch seconds; 0 when unknown. */
  changed_at: number;
  /** Its origin is on github.com. */
  github: boolean;
}

export interface RecentRepos {
  repos: RecentRepo[];
  home: string;
  /** Whether git is installed. */
  git: boolean;
}

export const RECENT_KEY = ["repos-recent"] as const;

/** What the person picked: a folder that is there, or an empty project made
 * when Start creates the session. */
export type ProjectPick =
  | {
      kind: "repo";
      path: string;
      name: string;
      branch: string;
      github: boolean;
      isGit: boolean;
      /** Not a git project, and the person said "Make it a project": Start
       * git-inits it first (`init_repo`), so the agent gets its own branch. */
      makeRepo?: boolean;
      /** Not a git project, and the person said "Go on anyway". */
      direct?: boolean;
    }
  | { kind: "empty"; path: string; name: string };

const PICK_KEY = "mf_first_run_project";
let picked: ProjectPick | null | undefined;

/** The project step 2 picked, kept for step 3 (and a reload). */
export const firstRunProject = {
  get(): ProjectPick | null {
    if (picked !== undefined) return picked;
    try {
      const raw = globalThis.localStorage?.getItem(PICK_KEY);
      const v = raw ? (JSON.parse(raw) as ProjectPick) : null;
      picked = v && typeof v.path === "string" && v.path ? v : null;
    } catch {
      picked = null;
    }
    return picked;
  },
  set(p: ProjectPick | null): void {
    picked = p;
    try {
      if (p) globalThis.localStorage?.setItem(PICK_KEY, JSON.stringify(p));
      else globalThis.localStorage?.removeItem(PICK_KEY);
    } catch {
      /* private mode: kept for this page only */
    }
  },
};

/** GET /api/repos/recent, shared by steps 2 and 3. */
export function useRecentRepos() {
  return useQuery(
    { queryKey: RECENT_KEY, queryFn: () => api<RecentRepos>("/api/repos/recent"), staleTime: 60_000 },
    queryClient
  );
}

// --- Pure helpers (vitest) ----------------------------------------------------

/** "changed 2 h ago", "changed yesterday", "changed 3 days ago"; "" when
 * unknown. */
export function changedWords(ts: number, now = Date.now() / 1000): string {
  if (!ts) return "";
  const s = Math.max(0, now - ts);
  if (s < 60) return "changed just now";
  if (s < 3600) return `changed ${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `changed ${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  if (d === 1) return "changed yesterday";
  if (d < 30) return `changed ${d} days ago`;
  const m = Math.floor(d / 30);
  if (m < 12) return m === 1 ? "changed a month ago" : `changed ${m} months ago`;
  return "changed over a year ago";
}

/** A path with the home folder written as ~. */
export function tildePath(path: string, home: string): string {
  if (!home) return path;
  const h = home.replace(/[\\/]+$/, "");
  if (path === h) return "~";
  if (path.startsWith(h + "/") || path.startsWith(h + "\\")) return "~" + path.slice(h.length);
  return path;
}

/** Whether the picked folder still waits for an answer: not a git project
 * (or no git on this computer), and neither made into one nor gone on with. */
export function folderAsk(p: ProjectPick | null, git: boolean): boolean {
  if (!p || p.kind !== "repo") return false;
  if (p.direct) return false;
  if (git && (p.isGit || p.makeRepo)) return false;
  return true;
}

/** Whether "The agent works on its own branch, in its own copy. Your folder
 * stays as it is." is true of the pick: a git project, one it will make, or
 * an empty project (git installed). Nothing picked yet: the promise stands. */
export function keepsFolder(p: ProjectPick | null, git: boolean): boolean {
  if (!p) return git;
  if (!git) return false;
  return p.kind === "empty" || p.isGit || !!p.makeRepo;
}

/** The last part of a path. */
export function leaf(path: string): string {
  return path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
}

function join(dir: string, name: string): string {
  const sep = dir.includes("\\") && !dir.includes("/") ? "\\" : "/";
  return dir.replace(/[\\/]+$/, "") + sep + name;
}

/** Where a clone or an empty project goes: beside the most recently changed
 * repo, else ~/code. */
export function newProjectParent(repos: readonly RecentRepo[], home: string): string {
  const h = home.replace(/[\\/]+$/, "");
  const first = repos.find((r) => r.is_git);
  if (first) {
    const path = first.path.replace(/[\\/]+$/, "");
    const parent = path.slice(0, path.length - leaf(path).length).replace(/[\\/]+$/, "");
    if (parent && parent !== h) return parent;
  }
  return join(h || "~", "code");
}

/** The folder name a clone of `url` gets (the server's rule:
 * project_pick.repo_name). */
export function repoNameOf(url: string): string {
  let t = url.trim().replace(/\/+$/, "");
  if (t.endsWith(".git")) t = t.slice(0, -4);
  const last = t ? t.split(/[/:]/).pop() || "" : "";
  return last.replace(/[^A-Za-z0-9._-]/g, "-").replace(/^[.-]+|[.-]+$/g, "");
}

/** A folder name a person may give an empty project ("" = fine). */
export function nameProblem(name: string): string {
  const n = name.trim();
  if (!n) return "Give it a name.";
  if (/[\\/]/.test(n)) return "Just a name, no slashes.";
  if (n === "." || n === "..") return "Give it a name.";
  return "";
}

/** The pick for a listed repo. */
export function pickOf(r: RecentRepo): ProjectPick {
  return { kind: "repo", path: r.path, name: r.name || leaf(r.path), branch: r.branch, github: r.github, isGit: r.is_git };
}

/** The repo list's rows: what the server found, in its order, then a folder
 * chosen or cloned here (or kept from before a reload) that it doesn't
 * list, on top. */
export function listRows(found: readonly RecentRepo[], added: readonly RecentRepo[]): RecentRepo[] {
  const known = new Set(found.map((r) => r.path));
  const seen = new Set<string>();
  const out: RecentRepo[] = [];
  for (const r of [...added.filter((a) => !known.has(a.path)), ...found]) {
    if (seen.has(r.path)) continue;
    seen.add(r.path);
    out.push(r);
  }
  return out;
}

/** How many repos show before "Show all". */
export const LIST_COUNT = 4;

type Panel = "" | "folder" | "clone" | "empty";

// --- The step -------------------------------------------------------------------

export default function StepProject({ setReady, setLead, next }: FirstRunStepProps) {
  const { data, isError, refetch } = useRecentRepos();
  const [pick, setPickState] = useState<ProjectPick | null>(() => firstRunProject.get());
  // A folder chosen or cloned here; a stored pick from before a reload
  // keeps its row even when the server's list no longer has it.
  const [added, setAdded] = useState<RecentRepo[]>(() => {
    const p = firstRunProject.get();
    return p?.kind === "repo"
      ? [{ path: p.path, name: p.name, is_git: p.isGit, source: "chosen", branch: p.branch, changed_at: 0, github: p.github }]
      : [];
  });
  const [panel, setPanel] = useState<Panel>("");
  const [showAll, setShowAll] = useState(false);

  const home = data?.home || "";
  const rows = useMemo(() => listRows(data?.repos || [], added), [data, added]);

  const setPick = (p: ProjectPick | null) => {
    firstRunProject.set(p);
    setPickState(p);
  };

  // Prefilled: the most recently changed repo, once the list is in; with
  // none found, an empty project (its name box open), so Continue is still
  // one click.
  useEffect(() => {
    if (pick || !data) return;
    if (rows[0]) setPick(pickOf(rows[0]));
    else setPanel("empty");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // Continue needs a project — and, for a folder that is not a git
  // project, an answer to the question about it.
  const git = data ? data.git : true;
  const [emptyOk, setEmptyOk] = useState(true);
  useEffect(() => {
    setReady(!!pick && (pick.kind !== "empty" || emptyOk) && !folderAsk(pick, git));
  }, [pick, emptyOk, git, setReady]);
  // The card's promise only while it is true of the pick.
  const keeps = keepsFolder(pick, git);
  useEffect(() => {
    setLead?.(keeps ? null : PLAIN_LEAD);
  }, [keeps, setLead]);

  const addRepo = (r: RecentRepo) => {
    setAdded((a) => [r, ...a.filter((x) => x.path !== r.path)]);
    setPick(pickOf(r));
    setPanel("");
  };

  const parent = newProjectParent(rows, home);
  const none = !!data && rows.length === 0;
  const shown = showAll || rows.length <= LIST_COUNT + 1 ? rows : rows.slice(0, LIST_COUNT);

  return (
    <StepProjectBody
      loading={!data && !isError}
      loadFailed={isError && !data}
      onRetry={() => void refetch()}
      rows={shown}
      hidden={rows.length - shown.length}
      onShowAll={() => setShowAll(true)}
      home={home}
      git={git}
      none={none}
      pick={pick}
      onPick={(r) => {
        setPick(pickOf(r));
        setPanel("");
      }}
      onFolderAnswer={(a) => {
        if (pick?.kind !== "repo") return;
        if (a === "another") {
          setPick(null);
          setPanel("folder");
        } else setPick({ ...pick, makeRepo: a === "make", direct: a === "direct" });
      }}
      panel={panel}
      onPanel={(p) => {
        const to: Panel = panel === p ? "" : p;
        setPanel(to);
        // Leaving the empty project puts the pick back on the list.
        if (to !== "empty" && pick?.kind === "empty") setPick(rows[0] ? pickOf(rows[0]) : null);
      }}
      parent={parent}
      onAdd={addRepo}
      // One click in Choose another folder… picks it: Continue lights, the
      // browser stays open (newcomer judge 10, finding 6).
      onChoose={(r) => setPick(pickOf(r))}
      onNext={next}
      onEmpty={(p, ok) => {
        setEmptyOk(ok);
        setPick(p);
      }}
    />
  );
}

// --- The view (pure props, so vitest renders it) ----------------------------

export interface StepProjectViewProps {
  loading: boolean;
  loadFailed: boolean;
  onRetry(): void;
  rows: RecentRepo[];
  /** Repos left out until Show all. */
  hidden: number;
  onShowAll(): void;
  home: string;
  git: boolean;
  /** Nothing found: the last two ways lead. */
  none: boolean;
  pick: ProjectPick | null;
  onPick(r: RecentRepo): void;
  panel: Panel;
  onPanel(p: Exclude<Panel, "">): void;
  /** Where a clone or an empty project goes. */
  parent: string;
  onAdd(r: RecentRepo): void;
  onEmpty(p: ProjectPick | null, ok: boolean): void;
  /** A folder clicked in Choose another folder…: the pick, the panel open. */
  onChoose?(r: RecentRepo): void;
  /** Continue, as Enter on the picked folder's row says it. */
  onNext?(): void;
  /** The answer about a folder that is not a git project. */
  onFolderAnswer?(a: "another" | "make" | "direct"): void;
  /** The clock for "changed …" (epoch seconds; default now). */
  now?: number;
}

export function StepProjectBody(props: StepProjectViewProps) {
  const { rows, home, pick, panel, none } = props;
  // Esc inside a panel closes the panel, not the card.
  const panelKeys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      e.preventDefault();
      props.onPanel(panel as Exclude<Panel, "">);
    }
  };
  const ways: { id: Exclude<Panel, "">; label: string; icon: "folder" | "cloud" | "plus" }[] = [
    { id: "folder", label: CHOOSE_FOLDER, icon: "folder" },
    { id: "clone", label: CLONE_URL, icon: "cloud" },
    { id: "empty", label: START_EMPTY, icon: "plus" },
  ];
  const order = none ? [ways[2], ways[1], ways[0]] : ways;
  return (
    <div className="fr-project-step">
      {!props.git ? (
        <p className="fr-project-note" role="note">
          <Icon name="help" size={14} />
          {NO_GIT_LINE}
        </p>
      ) : null}
      {props.loading ? <p className="fr-project-note">Looking for your projects…</p> : null}
      {props.loadFailed ? (
        <p className="fr-project-note">
          Couldn't look for your projects.{" "}
          <Button variant="quiet" size="sm" onClick={props.onRetry}>
            Try again
          </Button>
        </p>
      ) : null}
      {none ? <p className="fr-project-note">{NONE_FOUND_LINE}</p> : null}
      {rows.length ? (
        <div className="fr-repos" role="radiogroup" aria-label="Your projects">
          {rows.map((r) => {
            const on = pick?.kind === "repo" && pick.path === r.path;
            const facts = [r.branch, changedWords(r.changed_at, props.now)].filter(Boolean).join(" · ");
            return (
              <button
                key={r.path}
                type="button"
                role="radio"
                aria-checked={on}
                className={"fr-repo" + (on ? " is-on" : "")}
                onClick={() => props.onPick(r)}
                title={r.path}
              >
                <Icon name={r.is_git ? "branch" : "folder"} size={14} />
                <b className="fr-repo-name">{r.name || leaf(r.path)}</b>
                <span className="fr-repo-facts">{facts}</span>
                <span className="fr-repo-path">
                  <bdi>{tildePath(r.path, home)}</bdi>
                </span>
              </button>
            );
          })}
          {props.hidden > 0 ? (
            <Button variant="quiet" size="sm" className="fr-repo-more" onClick={props.onShowAll}>
              Show all {rows.length + props.hidden}
            </Button>
          ) : null}
        </div>
      ) : null}
      <div className="fr-ways">
        {order.map((w) => (
          <Button
            key={w.id}
            variant={none && w.id !== "folder" ? "secondary" : "quiet"}
            icon={w.icon}
            aria-expanded={panel === w.id}
            className={"fr-way" + (panel === w.id ? " is-open" : "")}
            onClick={() => props.onPanel(w.id)}
          >
            {w.label}
          </Button>
        ))}
      </div>
      <FolderAsk pick={pick} home={home} git={props.git} onAnswer={(a) => props.onFolderAnswer?.(a)} />
      {panel ? (
        <div className="fr-panel" onKeyDown={panelKeys}>
          {panel === "folder" ? (
            <ChooseFolder home={home} onAdd={props.onAdd} onChoose={props.onChoose} onNext={props.onNext} picked={pick?.kind === "repo" ? pick.path : ""} />
          ) : null}
          {panel === "clone" ? <CloneUrl parent={props.parent} home={home} git={props.git} onAdd={props.onAdd} /> : null}
          {panel === "empty" ? (
            <EmptyProject parent={props.parent} home={home} pick={pick} onEmpty={props.onEmpty} git={props.git} />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

// --- A folder that is not a git project ----------------------------------------

/** Said before going on (wave 1.20, N5): what happens in a folder that is not
 * a git project, and the three ways on. Once answered, one quiet line says
 * what was chosen. */
export function FolderAsk({
  pick,
  home,
  git,
  onAnswer,
}: {
  pick: ProjectPick | null;
  home: string;
  git: boolean;
  onAnswer(a: "another" | "make" | "direct"): void;
}) {
  if (!pick || pick.kind !== "repo" || (git && pick.isGit)) return null;
  if (pick.makeRepo && git)
    return (
      <p className="fr-project-note fr-nogit-done" role="status">
        <Icon name="branch" size={14} />
        {MADE_PROJECT_LINE}
      </p>
    );
  if (pick.direct)
    return (
      <p className="fr-project-note fr-nogit-done" role="status">
        <Icon name="folder" size={14} />
        {DIRECT_LINE}
      </p>
    );
  const top = homeOrAbove(pick.path, home);
  return (
    <div className="fr-nogit" role="group" aria-label="Not a git project">
      <p className="fr-nogit-line" role="alert">
        <Icon name="folder" size={14} />
        {top ? HOME_NOT_GIT_LINE : NOT_GIT_LINE}
      </p>
      <div className="fr-nogit-acts">
        <Button variant="secondary" size="sm" className="fr-nogit-another" onClick={() => onAnswer("another")}>
          {PICK_ANOTHER}
        </Button>
        {git && !top ? (
          <Button variant="secondary" size="sm" className="fr-nogit-make" onClick={() => onAnswer("make")}>
            {MAKE_PROJECT}
          </Button>
        ) : null}
        <Button variant="quiet" size="sm" className="fr-nogit-anyway" onClick={() => onAnswer("direct")}>
          {GO_ON_ANYWAY}
        </Button>
      </div>
    </div>
  );
}

// --- Choose another folder… ---------------------------------------------------

/** Enter on a folder's row in Choose another folder…: the picked one goes
 * on (Continue), any other is picked first. Pure. */
export function folderEnter(path: string, picked: string, canGoOn: boolean): "next" | "choose" {
  return canGoOn && !!path && path === picked ? "next" : "choose";
}

/** Choose another folder…, the way New's picker works: one click picks the
 * folder (Continue lights, the browser stays open to look further), Enter
 * on the picked row goes on, Enter on another row picks that one, and
 * "Use this folder" (or a double-click into an empty one) picks and closes
 * (newcomer judge 10, finding 6: a click only highlighted, Continue stayed
 * grey, Enter did nothing). */
function ChooseFolder({
  home,
  onAdd,
  onChoose,
  onNext,
  picked = "",
}: {
  home: string;
  onAdd(r: RecentRepo): void;
  onChoose?(r: RecentRepo): void;
  onNext?(): void;
  picked?: string;
}) {
  const [sel, setSel] = useState(home);
  const [error, setError] = useState("");
  // The last folder asked about: a slow answer for an older click is dropped.
  const asked = useRef("");
  const check = async (path: string): Promise<RecentRepo | null> => {
    setError("");
    asked.current = path;
    try {
      const c = await api<{ path: string; exists: boolean; is_dir: boolean; is_git: boolean }>(
        "/api/repos/check?path=" + encodeURIComponent(path)
      );
      if (asked.current !== path) return null;
      if (!c.exists || !c.is_dir) {
        setError("That folder isn't there any more.");
        return null;
      }
      return { path: c.path || path, name: leaf(c.path || path), is_git: !!c.is_git, source: "chosen", branch: "", changed_at: 0, github: false };
    } catch (e) {
      setError((e as Error).message || "Couldn't open that folder.");
      return null;
    }
  };
  const use = async (path: string) => {
    const r = await check(path);
    if (r) onAdd(r);
  };
  const choose = async (path: string) => {
    setSel(path);
    if (!onChoose) return;
    const r = await check(path);
    if (r) onChoose(r);
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.altKey || e.nativeEvent.isComposing) return;
    const t = e.target as HTMLElement;
    if (t.closest(".rb-new")) return; // the new-folder name box has its own Enter
    const row = t.closest<HTMLElement>(".rb-item:not(.rb-use)");
    const path = row?.dataset.path;
    if (!path) return;
    e.preventDefault();
    e.stopPropagation();
    if (folderEnter(path, picked, !!onNext) === "next") onNext?.();
    else void choose(path);
  };
  return (
    <div className="fr-browse" onKeyDown={onKeyDown}>
      <FolderBrowser initialPath={home} selected={sel} onSelect={(p) => void choose(p)} onPick={(p) => void use(p)} />
      {error ? (
        <p className="fr-panel-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

// --- Clone from a URL… ----------------------------------------------------------

function CloneUrl({ parent, home, git, onAdd }: { parent: string; home: string; git: boolean; onAdd(r: RecentRepo): void }) {
  const [url, setUrl] = useState("");
  const [into, setInto] = useState("");
  const [edited, setEdited] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const urlRef = useRef<HTMLInputElement>(null);
  useEffect(() => urlRef.current?.focus({ preventScroll: true }), []);
  const name = repoNameOf(url);
  const dest = edited ? into : name ? join(parent, name) : "";
  const go = async () => {
    if (!url.trim() || !dest.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const made = await api<RecentRepo>("/api/repos/clone", { json: { url: url.trim(), path: expandTilde(dest, home) } });
      onAdd(made);
    } catch (e) {
      setError((e as Error).message || "The clone didn't work.");
    } finally {
      setBusy(false);
    }
  };
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      e.stopPropagation();
      void go();
    }
  };
  return (
    <div className="fr-form" onKeyDown={keys}>
      <Field
        inputRef={urlRef}
        label="Repository URL"
        icon="cloud"
        placeholder="https://github.com/you/project or git@github.com:you/project.git"
        value={url}
        onChange={setUrl}
        disabled={busy || !git}
        spellCheck={false}
        autoComplete="off"
      />
      <div className="fr-form-row">
        <span className="fr-form-label">Into</span>
        <Field
          label="Clone into"
          icon="folder"
          className="fr-form-grow"
          value={tildePath(dest, home)}
          onChange={(v) => {
            setEdited(true);
            setInto(expandTilde(v, home));
          }}
          disabled={busy || !git}
          spellCheck={false}
          autoComplete="off"
        />
        <Button variant="secondary" onClick={() => void go()} disabled={busy || !git || !url.trim() || !dest.trim()}>
          {busy ? "Cloning…" : "Clone"}
        </Button>
      </div>
      {error ? (
        <p className="fr-panel-error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function expandTilde(p: string, home: string): string {
  return home && (p === "~" || p.startsWith("~/")) ? home.replace(/\/+$/, "") + p.slice(1) : p;
}

// --- Start an empty project -------------------------------------------------------

function EmptyProject({
  parent,
  home,
  pick,
  git,
  onEmpty,
}: {
  parent: string;
  home: string;
  pick: ProjectPick | null;
  git: boolean;
  onEmpty(p: ProjectPick | null, ok: boolean): void;
}) {
  const [name, setName] = useState(pick?.kind === "empty" ? pick.name : "my-project");
  const [taken, setTaken] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
    ref.current?.select();
  }, []);
  const problem = nameProblem(name);
  const path = join(parent, name.trim());

  // The pick follows the name; a folder already there can't be a new project.
  useEffect(() => {
    let live = true;
    if (problem) {
      onEmpty(null, false);
      return;
    }
    onEmpty({ kind: "empty", path, name: name.trim() }, !taken);
    const t = window.setTimeout(() => {
      void api<{ exists: boolean }>("/api/repos/check?path=" + encodeURIComponent(path))
        .then((c) => {
          if (!live) return;
          setTaken(!!c.exists);
          onEmpty({ kind: "empty", path, name: name.trim() }, !c.exists);
        })
        .catch(() => {});
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, problem]);

  return (
    <div className="fr-form">
      <div className="fr-form-row">
        <span className="fr-form-label">Name</span>
        <Field inputRef={ref} label="Project name" className="fr-form-grow" value={name} onChange={setName} invalid={!!problem || taken} spellCheck={false} autoComplete="off" />
      </div>
      <p className={"fr-panel-line" + (problem || taken ? " is-bad" : "")} aria-live="polite">
        {problem || (taken ? `There's already a folder at ${tildePath(path, home)}. Pick it from the list, or give another name.` : `Makes ${tildePath(path, home)}${git ? ", a new git repo," : ""} when the agent starts.`)}
      </p>
    </div>
  );
}
