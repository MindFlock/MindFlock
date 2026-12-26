/** The first-run flows' small decisions — pure, so vitest covers them:
 * the first-run card's words and rules (components/firstrun),
 * the picture in one breath every first-run surface says (the welcome card,
 * How MindFlock works, the empty Sky and Grid, the Sky guide), Connect GitHub (the device flow, gh, or a token), each device's own
 * readiness on the Devices screen, and the toast a failed push raises.
 * The Setup checklist's own model lives in components/setup/setupModel.ts. */

// --- The first-run card (components/firstrun/FirstRun, SPEC §10.1) --------
// One full-window card, three steps, one question each. The step bodies are
// their own components (StepAgent, StepProject, StepTask); the card owns the
// frame, the stepper, the keys and where the person is.

export type FirstRunStep = 1 | 2 | 3;

/** The stepper's words, in order. */
export const FIRST_RUN_STEPS: readonly string[] = ["Agent", "Project", "First task"];

/** Above the agent step only. */
export const FIRST_RUN_WELCOME = "Welcome to your flock";
export const FIRST_RUN_WELCOME_LINE =
  "MindFlock runs coding agents for you, several at once, each on its own branch.";

/** Each step's one question and the line under it (exact copy, SPEC §10.1). */
export const FIRST_RUN_QUESTIONS: Readonly<Record<FirstRunStep, { title: string; lead: string }>> = {
  1: {
    title: "Who does the work?",
    lead: "Pick the coding agent you have an account for. You can add more later.",
  },
  2: {
    title: "Which project?",
    lead: "The agent works on its own branch, in its own copy. Your folder stays as it is.",
  },
  3: {
    title: "What should it do first?",
    lead: "Say it the way you'd say it to a colleague.",
  },
};

/** The first-run card's place, as GET /api/setup carries it (`first_run`). */
export interface FirstRunPlace {
  step: number;
  done: boolean;
  skipped: boolean;
}

/** A step from anything stored: 1, 2 or 3. */
export function clampStep(n: unknown): FirstRunStep {
  const v = Math.round(Number(n));
  if (!Number.isFinite(v) || v <= 1) return 1;
  return v >= 3 ? 3 : (v as FirstRunStep);
}

/** Whether the first-run card opens. Only on a real first run: an owner (a
 * guest never sets up someone else's computer), no session yet, nothing ever
 * started (`onboarded`), the card neither finished nor skipped, and no
 * welcome seen on this account before (someone updating from 0.x saw it on
 * their first launch, and an updater never sees the card, SPEC §10.6).
 * `null` while something it needs is still loading: draw nothing yet, so a
 * person who skipped never sees it flash. */
export function firstRunDue(opts: {
  /** null while the settings pull has not answered. */
  welcomeSeen: boolean | null;
  /** -1 while the session list is loading. */
  sessions: number;
  place: FirstRunPlace | null | undefined;
  /** undefined while GET /api/setup is in flight. */
  statusLoaded: boolean;
  onboarded: boolean | undefined;
  guest: boolean | undefined;
}): boolean | null {
  if (opts.guest) return false;
  if (opts.onboarded === true) return false;
  if (opts.sessions > 0) return false;
  if (opts.welcomeSeen === true) return false;
  if (opts.place?.done) return false;
  if (opts.welcomeSeen === null || opts.sessions < 0 || !opts.statusLoaded || opts.onboarded === undefined) return null;
  // A server from before the card (no `first_run` in GET /api/setup) cannot
  // keep its place: leave the first run to the checklist it does have.
  if (!opts.place) return false;
  return true;
}

// --- The picture in one breath (docs/vocabulary.md — binding) ---------------
// One copy of the vision, so the welcome card, Settings → Help → How MindFlock
// works, the empty Sky, the empty Grid and the Sky guide never drift apart.

/** "The picture in one breath", sentence by sentence — in two layers (the
 * usability study, E03): a plain first line anyone reads, then the precise
 * model a programmer trusts, each term glossed where it first appears
 * ("its own branch (its own copy of the code)"). One wording could not serve
 * both: the plain card won non-programmers 78 but lost programmers 26, the
 * precise one the other way round; the two-layer form gives up least. */
export const VISION_BREATH: readonly string[] = [
  "MindFlock runs AI agents for you, several at once, side by side.",
  "Each session is one agent on one task, on its own branch (its own copy of the code).",
  "Its route is the steps the work goes through until it is merged — the agent, its checks, your OK, the pull request (PR).",
  "Routes › Canvas shows every route at once, and what needs you.",
];

/** The Sky in one line. */
export const SKY_LINE =
  "Air traffic control for your agents — every piece of work in flight, the route it's cleared to fly, and the ones that need you.";

/** The Grid in one line. */
export const GRID_LINE = "Inside the work — your sessions side by side, talk to the agents.";

/** The empty Overview's card, in two layers (the usability study, E09): the
 * plain line and the way in first — they took non-programmers from 24 to 76
 * — then ONE precise sentence, the model programmers asked to keep. The
 * air-traffic line (SKY_LINE) stays in How it works and the guide. */
export const OVERVIEW_EMPTY_LEAD =
  "This is where you'll see every task your agents are working on, the steps each one goes through, and which ones need you.";
export const OVERVIEW_EMPTY_ACTION =
  "Start a session — tell an agent what to do — or connect your tracker so new tickets arrive by themselves.";
export const OVERVIEW_EMPTY_DETAIL =
  "Each session is one agent on its own branch; its route is the agent, its checks, your OK, the PR.";

/** How the two views relate. */
export const VIEWS_LINE = "Same sessions, seen three ways: Ctrl+Y cycles Terminals, Routes and Needs you.";

/** The test for anything on a route. */
export const STOP_TEST = "A stop moves the work, checks the work, or asks you.";

/** The three-part picture (components/onboarding/VisionPicture): session →
 * route → Needs you, each with its caption. */
export const VISION_PARTS: readonly { id: "session" | "route" | "needs"; title: string; line: string }[] = [
  { id: "session", title: "Session", line: "one agent on its own branch" },
  { id: "route", title: "Route", line: "the steps until it is merged" },
  { id: "needs", title: "Needs you", line: "what waits on your OK" },
];

// --- Connect GitHub ----------------------------------------------------------

export interface GithubFlow {
  state: "idle" | "pending" | "done" | "expired" | "denied" | "error" | string;
  user_code: string;
  verification_uri: string;
  expires_at: number;
  interval: number;
  login: string;
  error: string;
}

export interface GithubStatus {
  connected: boolean;
  source: string;
  login?: string;
  scopes?: string[];
  user_error?: string;
  gh?: { installed: boolean; authenticated: boolean };
  /** Sign-in methods available here, best first: device | gh | token. */
  methods?: string[];
  token_url?: string;
  identity?: { name: string; email: string };
  identity_suggested?: { name: string; email: string };
  credential_helper?: string;
  flow?: GithubFlow;
}

export type GithubMethod = "device" | "gh" | "token";

/** The one way Setup offers first: GitHub's device flow when an OAuth App is
 * configured, else `gh auth login --web` when gh is installed, else a
 * pre-filled token page + a paste box. */
export function primaryGithubMethod(st: GithubStatus | null | undefined): GithubMethod {
  const m = st?.methods || [];
  if (m.includes("device")) return "device";
  if (m.includes("gh") || st?.gh?.installed) return "gh";
  return "token";
}

/** Whether the identity form should show: git doesn't know your name or
 * email yet. */
export function needsIdentity(st: GithubStatus | null | undefined): boolean {
  const id = st?.identity;
  return !!st && !(id?.name && id?.email);
}

/** The device-flow poll is done (stop polling). */
export function flowFinished(f: GithubFlow | null | undefined): boolean {
  return !!f && f.state !== "pending";
}

/** Seconds until the next poll: the interval GitHub set, never under 2s. */
export function pollDelay(f: GithubFlow | null | undefined): number {
  return Math.max(2, Number(f?.interval || 5));
}

// --- Devices: each member's own readiness (GET /api/fleet/readiness) ---------

export interface MemberReadiness {
  version?: string;
  deps_ok?: boolean;
  missing?: string[];
  agent?: { provider: string; signed_in: boolean | null };
  deferred?: string[];
  push?: { ok: boolean | null; message: string };
  tailscale?: { running: boolean; key_expiry_days: number | null; key_expired: boolean; key_warn: boolean };
  ready?: boolean;
  fixes?: string[];
  error?: string;
}

/** One line for a member row: "ready to work", or what's missing there —
 * computed by that member about itself; the fix runs on that device. */
export function readinessLine(r: MemberReadiness | null | undefined): { text: string; warn: boolean } | null {
  if (!r) return null;
  if (r.error) return { text: "readiness unknown — " + r.error, warn: false };
  const bits: string[] = [];
  if (r.missing?.length) bits.push("missing " + r.missing.join(", "));
  if (r.agent?.signed_in === false) bits.push((r.agent.provider || "agent") + " not signed in");
  if (r.deferred?.length) bits.push(r.deferred.join(", ") + " not installed");
  if (r.push?.ok === false) bits.push("can't push");
  if (r.tailscale?.key_expired) bits.push("Tailscale key expired");
  else if (r.tailscale?.key_warn && r.tailscale.key_expiry_days != null)
    bits.push("Tailscale key expires in " + r.tailscale.key_expiry_days + "d");
  if (!bits.length) return { text: "ready to work", warn: false };
  return { text: bits.join(" · "), warn: true };
}

/** Whether the doctor's install plan carries a synced agent CLI (settings
 * sync is holding a default agent back until it is installed here). */
export function hasSyncedAgentStep(steps: { id: string }[] | null | undefined): boolean {
  return (steps || []).some((s) => /^synced-.+-cli$/.test(s.id));
}

/** The toast for `session.push_failed`: what went wrong and where the fix
 * is. `setup` = the fix is in Setup (Connect GitHub / git identity). */
export function pushFailedNote(
  session: string,
  data: { reason?: string; message?: string; fix?: string } | null | undefined
): { text: string; setup: boolean } {
  const reason = String(data?.reason || "");
  const setup = reason === "https_auth" || reason === "identity";
  // "no_word": the server watched for three minutes and the branch never
  // reached origin; "git": git refused it. Both name the place to look.
  const what = String(data?.message || "the push was refused");
  const tail = setup
    ? reason === "identity"
      ? " — set your git name and email in Setup"
      : " — Connect GitHub in Setup"
    : data?.fix
      ? " — " + data.fix
      : "";
  return { text: "Push failed on " + session + ": " + what + tail, setup };
}
