/** The first-run flows' small decisions — pure, so vitest covers them:
 * the step a desktop hand-off names (lib/firstRunHandoff), the picture in
 * one breath every first-run surface says (the welcome card, How MindFlock
 * works, the empty Sky and Grid, the Sky guide), Connect GitHub (the device
 * flow, gh, or a token), each device's own readiness on the Devices screen,
 * and the toast a failed push raises. Home's first-start line has its own
 * rules (components/firstrun/StartLine); the Setup checklist's model lives
 * in components/setup/setupModel.ts. */

// --- The desktop hand-off's step (lib/firstRunHandoff) ----------------------
// The desktop app's first-launch card still says which step it was on
// (`fr_step`); the web page reads it and needs only the agent.

export type FirstRunStep = 1 | 2 | 3;

/** The welcome card's first line (components/onboarding/WelcomeTour). */
export const FIRST_RUN_WELCOME_LINE =
  "MindFlock runs coding agents for you, several at once, each on its own branch.";

/** A step from anything stored: 1, 2 or 3. */
export function clampStep(n: unknown): FirstRunStep {
  const v = Math.round(Number(n));
  if (!Number.isFinite(v) || v <= 1) return 1;
  return v >= 3 ? 3 : (v as FirstRunStep);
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
