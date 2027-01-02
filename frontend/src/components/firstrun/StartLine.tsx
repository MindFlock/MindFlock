/** The first start: ONE line above Home's box on a new install (GET
 * /api/first-start, backend/web/core/first_start.py). Home is the first
 * screen and the box is the way in; this line only says what is still
 * missing before a sentence typed there becomes a session in the person's
 * own repository, worst first, one thing at a time:
 *
 *   1. no coding agent: "No coding agent on this computer yet." · Install
 *      Claude Code · or run `the one command` (offline: the run fails and
 *      says to run it yourself, never spins);
 *   2. installed, not signed in: Sign in (the agent's own login, in a
 *      terminal under the line);
 *   3. no git: what to install;
 *   4. no project found: Start a new project · Choose a folder…;
 *   5. a project with no commits (the agent's copy would be empty): Save its
 *      files as the first commit · Choose another…;
 *   6. all there: "Works in demo-app with Claude Code · Change", quiet.
 *
 * A found project is kept for Home's router at once (POST
 * /api/first-start/project) — the line says where the session will start,
 * so typing is the only step. Nothing is sent before the person presses
 * Enter in the box. While a session could only fail (no agent, not signed
 * in, no git), Enter in Home's box and its send button are held: the words
 * stay in the box, the line says they are kept and what to fix, and after
 * the fix the same Enter starts it. Once anything was ever started (the server's onboarded
 * flag), the line is never drawn again: someone updating from 0.24 and every
 * returning person never see it. When another MindFlock of theirs answers on
 * the network, one more line offers to join it (./FoundLine). */

import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { copyText } from "../../lib/clipboard";
import { openFolderPicker } from "../../lib/folderPicker";
import { toast } from "../../lib/toast";
import { queryClient, useConfig } from "../../state/queries";
import { Button } from "../ui/Button";
import { FoundLine } from "./FoundLine";
import { openJoinFlock } from "./joinOpen";
import { SignInTerm, installAgent, runVerdict, type InstallState } from "./StepAgent";
import "./startLine.css";

export type AgentState = "ready" | "sign_in" | "missing";

export interface FirstStartAgent {
  name: string;
  label: string;
  state: AgentState;
  install: string;
}

export interface FirstStartProject {
  path: string;
  /** Where it is, as the person reads it ("~/my-project"); older servers
   * send none. */
  shown?: string;
  name: string;
  kept: boolean;
  commits: boolean;
  files: number;
}

export interface FirstStart {
  due: boolean;
  agent?: FirstStartAgent;
  project?: FirstStartProject | null;
  git?: boolean;
}

export const FIRST_START_KEY = ["first-start"] as const;

/** How often the line looks again while the agent is not ready: an install
 * or a sign-in done in a terminal of the person's own ticks without a click. */
export const RECHECK_MS = 3000;

/** The one thing the line is about now, worst first. Pure. */
export type StartNeed = "agent" | "sign_in" | "git" | "project" | "commits" | "ready";
export function startNeed(f: FirstStart | undefined): StartNeed | null {
  if (!f?.due || !f.agent) return null;
  if (f.agent.state === "missing") return "agent";
  if (f.agent.state === "sign_in") return "sign_in";
  if (f.git === false) return "git";
  if (!f.project) return "project";
  if (!f.project.commits) return "commits";
  return "ready";
}

/** The line's words for each need (exact copy; the buttons are beside it). */
export function startWords(f: FirstStart): string {
  const a = f.agent?.label || "a coding agent";
  const p = f.project;
  switch (startNeed(f)) {
    case "agent":
      return "No coding agent on this computer yet.";
    case "sign_in":
      return a + " is installed. Sign in once and you're set.";
    case "git":
      return "Git isn't installed. Install it so the agent can work on its own copy of your project.";
    case "project":
      return "No git project found on this computer.";
    case "commits":
      return (p?.name || "This project") + " has no saved work yet (no commit), so the agent would start from an empty folder.";
    case "ready":
      // Where it is too: "Start a new project" makes one without asking, and
      // a found project can be any folder of the person's (the walk: "which
      // my-project?").
      return "Works in " + (p?.name || "your project") + (p?.shown && p.shown !== p.name ? " (" + middleCut(p.shown) + ")" : "") + " with " + a + ".";
    default:
      return "";
  }
}

/** A long path cut in its middle: the start says where, the end names it. */
function middleCut(path: string, max = 48): string {
  if (path.length <= max) return path;
  const head = Math.ceil((max - 1) * 0.4);
  return path.slice(0, head) + "\u2026" + path.slice(path.length - (max - 1 - head));
}

/** The needs a session could only fail with: Home's Enter waits for them. */
export const HOLD_NEEDS: ReadonlySet<StartNeed> = new Set<StartNeed>(["agent", "sign_in", "git"]);

/** The line's words once Enter was held (exact copy). Pure. */
export function heldWords(need: StartNeed, label: string): string {
  const fix = need === "agent" ? "Install " + label : need === "sign_in" ? "Sign in to " + label : "Install Git";
  return "Your words are kept. " + fix + " first, then press Enter again.";
}

/** Whether a key or click would send what is in Home's box now: Enter in
 * the box, or its send / start button, with words in the box. Pure but for
 * reading the DOM it is given. */
export function sendsHome(ev: Pick<KeyboardEvent, "type" | "target"> & Partial<Pick<KeyboardEvent, "key" | "shiftKey" | "altKey" | "isComposing">>): boolean {
  const t = ev.target as Element | null;
  if (!t || typeof (t as Element).closest !== "function") return false;
  const field = t.closest(".home-field");
  const box = field?.querySelector<HTMLTextAreaElement>("textarea.home-input");
  if (!field || !box || !box.value.trim()) return false;
  if (ev.type === "keydown") return t === box && ev.key === "Enter" && !ev.shiftKey && !ev.altKey && !ev.isComposing;
  if (ev.type === "click") return !!t.closest(".home-field-foot button.btn-primary, .home-plan-stop button");
  return false;
}

/** Whether an install worked: the agent is no longer missing (or there is
 * no first start any more). Pure. */
export function installedNow(f: FirstStart | undefined): boolean {
  return !f?.due || f.agent?.state !== "missing";
}

/** "Save its 3 files as the first commit". */
export function commitWords(files: number): string {
  if (files <= 0) return "Make a first commit";
  return "Save its " + files + (files === 1 ? " file" : " files") + " as the first commit";
}

export function useFirstStart(enabled: boolean) {
  return useQuery(
    {
      queryKey: FIRST_START_KEY,
      queryFn: () => api<FirstStart>("/api/first-start"),
      enabled,
      staleTime: 2000,
      refetchOnWindowFocus: true,
      refetchInterval: (q) => {
        const d = q.state.data as FirstStart | undefined;
        return d?.due && d.agent && d.agent.state !== "ready" ? RECHECK_MS : false;
      },
    },
    queryClient
  );
}

function setFacts(f: FirstStart): void {
  queryClient.setQueryData(FIRST_START_KEY, f);
}

async function post(path: string, json: Record<string, unknown> = {}): Promise<boolean> {
  try {
    setFacts(await api<FirstStart>(path, { json }));
    return true;
  } catch (err) {
    toast((err as Error)?.message || "That didn't work.", { error: true });
    return false;
  }
}

/** Pick a folder for the first session: the folder window, starting home. */
function chooseFolder(e: MouseEvent<HTMLElement>, start: string): void {
  openFolderPicker({
    title: "Where should the agent work?",
    start,
    anchor: e.currentTarget,
    onPick: (path) => void post("/api/first-start/project", { path }),
  });
}

/** The install, run by MindFlock: "running" while it goes, then the verdict. */
function useInstall(agent: FirstStartAgent | undefined) {
  const [phase, setPhase] = useState<"idle" | "running" | "failed">("idle");
  const started = useRef(0);
  const saw = useRef(false);
  useEffect(() => {
    if (phase !== "running") return;
    const t = window.setInterval(async () => {
      try {
        const s = await api<InstallState>("/api/doctor/install-state");
        // A run that began after the click counts as seen even when it
        // ended between two looks (offline, the installer fails at once).
        if (s?.running || (s?.started_at && s.started_at * 1000 >= started.current - 1000)) saw.current = true;
        const v = runVerdict(s, saw.current, Date.now() - started.current);
        if (v === "done") {
          // The run says it finished; the agent being here says it worked.
          // Offline, `curl … | bash` exits 0 having installed nothing.
          window.clearInterval(t);
          const f = await queryClient.fetchQuery({ queryKey: FIRST_START_KEY, queryFn: () => api<FirstStart>("/api/first-start"), staleTime: 0 });
          setPhase(installedNow(f) ? "idle" : "failed");
        } else if (v === "failed") setPhase("failed");
      } catch {
        /* the server may be busy; look again */
      }
    }, 1000);
    return () => window.clearInterval(t);
  }, [phase]);
  const start = () => {
    if (!agent) return;
    started.current = Date.now();
    saw.current = false;
    setPhase("running");
    void installAgent(agent.name);
  };
  return { phase, start };
}

/** Home's one line. Carries the app's query client itself, so Home still
 * draws where nothing provides one (a static render, a test). */
export function StartLine() {
  return (
    <QueryClientProvider client={queryClient}>
      <Line />
    </QueryClientProvider>
  );
}

function Line() {
  const { data: config } = useConfig();
  const maybe = config?.onboarded === false && !config?.guest;
  const { data: facts } = useFirstStart(maybe);
  const need = startNeed(facts);
  const install = useInstall(facts?.agent);
  const [signingIn, setSigningIn] = useState(false);

  // A session now could only fail: Home's Enter (and send button) waits,
  // the words stay in the box, and the line says what to fix first. Caught
  // before the page sees the event, so Home's own handler never runs.
  const [held, setHeld] = useState(false);
  const holding = maybe && !!need && HOLD_NEEDS.has(need);
  useEffect(() => {
    if (!holding) return;
    const stop = (ev: Event) => {
      if (!sendsHome(ev as KeyboardEvent)) return;
      ev.preventDefault();
      ev.stopPropagation();
      setHeld(true);
    };
    window.addEventListener("keydown", stop, true);
    window.addEventListener("click", stop, true);
    return () => {
      window.removeEventListener("keydown", stop, true);
      window.removeEventListener("click", stop, true);
    };
  }, [holding]);

  // A found project is where Home starts the first session: kept for Home's
  // router as soon as the line names it (it says so; Change picks another).
  const keeping = useRef("");
  const proj = facts?.project;
  useEffect(() => {
    if (!proj || proj.kept || keeping.current === proj.path) return;
    keeping.current = proj.path;
    void post("/api/first-start/project", { path: proj.path });
  }, [proj]);

  // All there: the box is the one thing left, so it takes the keyboard, once
  // (never from a field the person is in, never on a touch screen, where it
  // would raise the keyboard over the page).
  const focused = useRef(false);
  useEffect(() => {
    if (need !== "ready" || focused.current) return;
    focused.current = true;
    const at = document.activeElement;
    if (at && at !== document.body) return;
    if (window.matchMedia?.("(pointer: coarse)").matches) return;
    document.querySelector<HTMLTextAreaElement>("textarea.home-input")?.focus({ preventScroll: true });
  }, [need]);

  if (!maybe || !facts?.due || !need) return null;
  const agent = facts.agent!;
  const home = proj?.path ? proj.path.replace(/\/[^/]+\/?$/, "") : "~";

  let acts: ReactNode = null;
  const keptNow = held && HOLD_NEEDS.has(need);
  let words = keptNow ? heldWords(need, agent.label) : startWords(facts);
  if (need === "agent") {
    if (install.phase === "running") words = "Installing " + agent.label + "… it takes a minute or two." + (keptNow ? " Your words are kept." : "");
    else if (install.phase === "failed") words = "The install didn't finish (it needs the internet). Run it yourself:";
    acts = (
      <>
        {install.phase === "idle" ? (
          <Button size="sm" variant="primary" className="sl-install" onClick={install.start}>
            Install {agent.label}
          </Button>
        ) : null}
        {install.phase === "failed" ? (
          <Button size="sm" className="sl-retry" onClick={install.start}>
            Try again
          </Button>
        ) : null}
        {agent.install && install.phase !== "running" ? (
          <span className="sl-cmd">
            {install.phase === "idle" ? <span className="sl-or">or run</span> : null}
            <code>{agent.install}</code>
            <Button size="sm" className="sl-copy" onClick={() => void copyText(agent.install).then(() => toast("Copied"))}>
              Copy
            </Button>
          </span>
        ) : null}
      </>
    );
  } else if (need === "sign_in") {
    acts = signingIn ? null : (
      <Button size="sm" variant="primary" className="sl-signin" onClick={() => setSigningIn(true)}>
        Sign in
      </Button>
    );
  } else if (need === "project") {
    acts = (
      <>
        <Button size="sm" variant="primary" className="sl-scratch" onClick={() => void post("/api/first-start/scratch")}>
          Start a new project
        </Button>
        <Button size="sm" className="sl-choose" onClick={(e) => chooseFolder(e, "~")}>
          Choose a folder…
        </Button>
      </>
    );
  } else if (need === "commits" && proj) {
    acts = (
      <>
        <Button size="sm" variant="primary" className="sl-commit" onClick={() => void post("/api/first-start/commit", { path: proj.path })}>
          {commitWords(proj.files)}
        </Button>
        <button type="button" className="linklike sl-change" onClick={(e) => chooseFolder(e, home)}>
          Choose another…
        </button>
      </>
    );
  } else if (need === "ready") {
    acts = (
      <button type="button" className="linklike sl-change" onClick={(e) => chooseFolder(e, home)}>
        Change
      </button>
    );
  }

  return (
    <div className="start-line" data-need={need} data-held={keptNow ? "1" : undefined} role={need === "ready" ? undefined : "status"}>
      <p className="sl-row">
        <span className="sl-words">{words}</span>
        {acts}
      </p>
      {need === "sign_in" && signingIn ? (
        <SignInTerm
          provider={agent.name}
          onClose={() => {
            setSigningIn(false);
            void queryClient.invalidateQueries({ queryKey: FIRST_START_KEY });
          }}
        />
      ) : null}
      <FoundLine onJoin={openJoinFlock} />
    </div>
  );
}
