/** New's words around a start (SPEC §8.4.1), pure so tests pin them: the
 * dialog's title and the line under the box, which route is preselected and
 * whose default it is, the amber line that says what Start sends out by
 * itself, why a route can't be picked here, the start path's refusals
 * (POST /api/instances 400 `{error, code, field}`) and its 202's `route` /
 * `account` blocks said in plain words, the "Send it there instead" hint,
 * and a box addressed to a running session (`@name …`). */

import type { FlightPlan } from "../../../lib/flights";
import { JUST_THE_AGENT, JUST_THE_AGENT_LABEL } from "../../routes/RoutePicker";
import { pageWords } from "../../../words";

export const NEW_TITLE = "New session";
export const NEW_PURPOSE = "Say what you want done. It starts on its own branch.";
/** The same line when the folder is not a git project (and is not being made
 * one): the promise of a branch would not be true (wave 1.20, N5). */
export const NEW_PURPOSE_PLAIN = "Say what you want done.";

// --- A folder that is not a git project (wave 1.20, N5) -------------------
// Said before going on, in New and in the first run, with the same words.

export const NOT_GIT_LINE = "This folder is not a git project. The agent would change your files directly.";
export const HOME_NOT_GIT_LINE = "This is your whole home folder, and it is not a git project. The agent would change your files directly.";
export const PICK_ANOTHER = "Pick another folder";
export const MAKE_PROJECT = "Make it a project";
export const GO_ON_ANYWAY = "Go on anyway";
export const MADE_PROJECT_LINE = "It becomes a git project first. The agent works on its own branch; your files stay as they are.";
export const DIRECT_LINE = "The agent will change the files in this folder directly.";
export const SEND_TITLE = "Send to a session";
export const SEND_PURPOSE = "The name at the front says who gets it. No new session starts.";
/** The one muted line under the box. Several lines (T-175) and completing
 * `@name` (T-176) extend it when they land. */
/** What several lines do, in New and in Settings › Keyboard (lib/keymap's
 * New line says the same words; daily judge D4). */
export const SEVERAL_LINES_NEW = "each line starts its own session";
/** What several lines (or sentences) do in the top box, in its footer, its
 * hint card and Settings › Keyboard alike. */
export const SEVERAL_LINES_TOP = "several lines or sentences: each goes to the session it is about, or starts one";
/** The line under the box, from the first moment (SPEC §8.4.1; judge 8
 * daily, finding 3: with it only after a second line, the judge started
 * three tasks one at a time and found the rule in Settings › Keyboard). */
export const BOX_HINT_LINES = "Shift+Enter adds a line: " + SEVERAL_LINES_NEW + ".";
/** Its second sentence, about `@name`. */
export const BOX_HINT_NAME = "@name at the front sends it to a session that is already running.";
export const BOX_HINT = BOX_HINT_LINES + " " + BOX_HINT_NAME;
/** The @name sentence shows only once it matters: two lines, or an "@"
 * (judge 6 newcomer 7: the whole rule was one of five things read before
 * typing anything). The several-lines sentence always shows; screen
 * readers always hear both (the box's aria-describedby). */
export function boxHintShown(text: string): boolean {
  return text.includes("\n") || text.includes("@");
}
export const BOX_PLACEHOLDER = "e.g. add a /health endpoint that returns the build version";
/** The Route row's label: what a route is, the first time it is met. One
 * definition everywhere (first-time judge, finding 8): the words table's,
 * the one About this page says on Routes, after its "Route" label ("A list
 * of stops a session goes through by itself: write the code, …"). */
export const ROUTE_SAYS = routeDefinition();

/** Where New remembers it has said what a route is (this browser). */
export const ROUTE_SAID_KEY = "mf.new.route-said";

/** What a route is shows once, and only while the person has no route of
 * their own (judge 6 newcomer 7). `plans` null: not known yet, so not. */
export function routeSaysShown(o: { ownRoute: boolean | null; saidBefore: boolean }): boolean {
  return o.ownRoute === false && !o.saidBefore;
}

/** The Route row's second sentence with no default route set: said with
 * the definition, and not again once that has gone. */
export const NO_DEFAULT_ROUTE = "You have no default route, so a new session starts with Just the agent.";

export function routeDefinition(): string {
  const said = pageWords("routes").for.replace(/^A route is\s+/i, "");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

/** A route's name for people: Just the agent, a saved route's name, else its id. */
export function routeName(id: string | null | undefined, plans: readonly Pick<FlightPlan, "id" | "name">[] | null | undefined): string {
  const r = String(id || "").trim();
  if (!r || r === JUST_THE_AGENT) return JUST_THE_AGENT_LABEL;
  return (plans ?? []).find((p) => p.id === r)?.name || r;
}

/** The route New preselects: Settings' "Default route for new sessions"
 * (`config.default_route`, already checked by the server: a saved route's
 * id, else "none"). Never a repository's saved 0.x depth. A route the list
 * no longer has (deleted since) falls back to Just the agent. */
export function defaultRouteFor(configured: string | null | undefined, plans: readonly Pick<FlightPlan, "id">[] | null | undefined): string {
  const r = String(configured || "").trim();
  if (!r || r === JUST_THE_AGENT) return JUST_THE_AGENT;
  if (plans && !plans.some((p) => p.id === r)) return JUST_THE_AGENT;
  return r;
}

/** The Route row's second sentence: whose default is preselected (a
 * sentence of its own after the definition; newcomer judge, read twice:
 * "… and so on. · Just the agent: no default route set"). */
export function routeWhose(
  defaultId: string,
  plans: readonly Pick<FlightPlan, "id" | "name">[] | null | undefined,
  project = ""
): string {
  // A project's page picked it (Settings › Projects): the project's, not yours.
  if (project) return routeName(defaultId || JUST_THE_AGENT, plans) + " is " + project + "'s default.";
  if (!defaultId || defaultId === JUST_THE_AGENT) return NO_DEFAULT_ROUTE;
  return routeName(defaultId, plans) + " is your default for new sessions.";
}

type ShipLane = "push" | "pr" | "merge";
const OUT_WORDS: Record<ShipLane, string> = {
  push: "push the branch",
  pr: "open a PR",
  merge: "open a PR and merge it",
};
const OUT_RANK: ShipLane[] = ["push", "pr", "merge"];

/** A stop that waits for a person before the route goes on: a halt point
 * (it pauses before the stop), Wait for me, a Verify stop whose check is
 * yours too (Who checks: "Agent, then me" or "my sign-off"; only "Agent
 * only" goes on without you), and a Ship stop set to ask before the work
 * leaves this computer. What comes after one is not "by itself". */
function waitsForYou(s: { kind: string; halt?: boolean; config?: Record<string, unknown> }): boolean {
  const cfg = s.config || {};
  if (s.halt) return true;
  if (s.kind === "you") return true;
  if (s.kind === "verify") return String(cfg.who || "both") !== "agent";
  return s.kind === "ship" && cfg.ask_first === true;
}

/** The amber line beside Start: how far the chosen route carries the work
 * out of this computer before anybody is asked ("Ship it will open a PR by
 * itself"), read from its stops in order the way the server runs them (a
 * Ship stop with no lane pushes, backend flights.normalize_step), up to the
 * first stop that waits for you. "" for Just the agent, for a route that
 * asks before anything leaves, and for a lane route while "Ask me before it
 * ships" is ticked (`askFirst`: New re-arms the lane with it).
 *
 * `gap`: the folder's repository can't send work out (no remote, backend
 * core.remote_gap): the line says where it stops instead, "Open a PR:
 * acme-api has no remote, so it stops at commit" (judge 7 daily 2). */
export function startNote(
  id: string | null | undefined,
  plans: readonly FlightPlan[] | null | undefined,
  o: { askFirst?: boolean; gap?: { says: string } | null } = {}
): string {
  const r = String(id || "").trim();
  if (!r || r === JUST_THE_AGENT) return "";
  const plan = (plans ?? []).find((p) => p.id === r);
  if (!plan) return "";
  if (plan.lane && o.askFirst) return "";
  const steps = plan.steps || [];
  let most = -1;
  // A lane route an older server sent without its one stop: its lane.
  if (!steps.length && plan.lane) most = OUT_RANK.indexOf(plan.lane as ShipLane);
  for (const s of steps) {
    if (waitsForYou(s)) break;
    if (s.kind !== "ship") continue;
    most = Math.max(most, OUT_RANK.indexOf(String(s.config?.lane || "push") as ShipLane));
  }
  if (most < 0) return "";
  if (o.gap?.says) return `${plan.name}: ${o.gap.says}`;
  return `${plan.name} will ${OUT_WORDS[OUT_RANK[most]]} by itself`;
}

/** Why a route can't be picked in New ("" = it can). Every saved route can
 * be started now (the one start path takes `plan`); only the four lane
 * routes have needs of their own: git, a project, and GitHub for a PR. */
export function newRouteWhy(
  id: string,
  plans: readonly Pick<FlightPlan, "id" | "lane">[] | null | undefined,
  o: { git: boolean; general: boolean; prOk: boolean; prWhy?: string }
): string {
  const lane = (plans ?? []).find((p) => p.id === id)?.lane;
  if (!lane) return "";
  if (o.general) return "Needs a project: a General session has no branch to ship";
  if (!o.git) return "Needs git, and git isn't installed here";
  if ((lane === "pr" || lane === "merge") && !o.prOk) return o.prWhy || "Needs GitHub: connect it in Settings › Connections";
  return "";
}

/** The start path's 400 (`{error, code, field, problems?}`), in plain words.
 * Anything without a route code is the server's own sentence. */
export function startRefusal(body: unknown, fallback: string, route: string): string {
  const b = body && typeof body === "object" ? (body as Record<string, unknown>) : {};
  const err = typeof b.error === "string" && b.error.trim() ? b.error.trim() : fallback;
  switch (b.code) {
    case "unknown_plan":
      return `The route ${route} no longer exists. Pick another route, or Just the agent.`;
    case "unknown_step":
      return `${route} has no stop to start at by that name. Pick the route again.`;
    case "needs_project":
      return `${route} ships a branch, and a General session has none. Pick a project folder, or Just the agent.`;
    case "preflight": {
      const probs = Array.isArray(b.problems) ? b.problems : [];
      const words = probs
        .map((p) => (p && typeof p === "object" ? String((p as Record<string, unknown>).detail || "") : ""))
        .filter(Boolean);
      return `${route} can't start here: ${(words.length ? words.join("; ") : err).replace(/\.$/, "")}. Nothing was started.`;
    }
    case "bad_plan":
      return `That route can't be started from here (${err}). Nothing was started.`;
    case "bad_from":
      return `The server didn't accept this start (${err}). Nothing was started.`;
    default:
      return err;
  }
}

export type StartAccount = { profile_id?: string; label?: string; from?: string; why?: string };

/** The 202's `account` (the pool picked another one): a toast. */
export function accountWords(a: StartAccount | null | undefined): string {
  if (!a || !(a.label || a.profile_id)) return "";
  const on = a.label || a.profile_id;
  const from = a.from ? a.from : "your default account";
  const why =
    a.why === "limit"
      ? `${from} is at its limit`
      : a.why === "early"
      ? `${from} is past 90% of its 5-hour window`
      : a.why === "kept"
      ? `${from} is kept for sessions you start`
      : "";
  return `Started on ${on}` + (why ? `: ${why}` : "");
}

/** The 202's `route: {plan, error}`: the session was made, its route was not. */
export function routeFailedWords(title: string, route: string, error: string): string {
  const e = String(error || "").trim().replace(/\.$/, "");
  return `${title || "The session"} started on Just the agent: ${route} didn't start${e ? ` (${e})` : ""}.`;
}

/** The session the work box matched with confidence, for "This looks like
 * api-auth's work". Not when the box already names it (`@api-auth …`). */
export type BoxMatch = { title: string; agent: string; how: string; why: string; confidence: string };
export function matchHint(match: BoxMatch | null | undefined, text: string): BoxMatch | null {
  if (!match || match.confidence !== "high" || match.how === "name") return null;
  if (/^\s*@/.test(text)) return null;
  return match;
}

/** "Send it there instead": the name written in front of the task. */
export function sendInsteadText(title: string, text: string): string {
  return `@${title} ${text.replace(/^\s+/, "")}`;
}

/** The `@name`s at the front of a box, in order, each once: "@api-auth
 * @worker-ui use it" names two (T-176). */
export function frontNames(text: string): string[] {
  const run = /^\s*((?:@[^\s,]+[\s,]*)+)/.exec(text);
  if (!run) return [];
  const out: string[] = [];
  for (const m of run[1].matchAll(/@([^\s,]+)/g)) if (!out.includes(m[1])) out.push(m[1]);
  return out;
}

/** The running session a box that starts with `@name` goes to: the work
 * box's own answer when it says the person named it. null = a new session,
 * or several names (`addressedAll`). */
export function addressed(match: BoxMatch | null | undefined, text: string, liveTitles: readonly string[]): string | null {
  const names = frontNames(text);
  if (names.length !== 1) return null;
  if (match && match.how === "name" && match.title) return match.title;
  return liveTitles.includes(names[0]) ? names[0] : null;
}

/** Every running session the box is addressed to: one name (`addressed`),
 * or each of several names at the front when every one of them matches a
 * session. [] = a new session, or a name that matches none. */
export function addressedAll(match: BoxMatch | null | undefined, text: string, liveTitles: readonly string[]): string[] {
  const names = frontNames(text);
  if (names.length <= 1) {
    const one = addressed(match, text, liveTitles);
    return one ? [one] : [];
  }
  return names.every((n) => liveTitles.includes(n)) ? names : [];
}

/** A name at the front that matches no session: said under the box, and
 * nothing is sent — to any of them — until every name does. */
export function unknownName(text: string, liveTitles: readonly string[]): string {
  const names = frontNames(text);
  const bad = names.find((n) => !liveTitles.includes(n));
  if (!bad) return "";
  return `No session is called @${bad}. Nothing will be sent until ${names.length > 1 ? "every name matches" : "the name matches"}.`;
}

/** The words after the names, which is what each session gets. */
export function addressedBody(text: string): string {
  return text.replace(/^\s*(?:@[^\s,]+[\s,]*)+/, "").trim();
}

/** "a and b", "a, b and c": who the box goes to, by name. */
export function namesAnd(names: readonly string[]): string {
  if (names.length <= 1) return names[0] || "";
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

/** The toast after a send to several sessions: "2 of 2 sessions got it",
 * and who did not, with why. */
export function sentToWords(got: readonly string[], failed: readonly { title: string; error: string }[]): string {
  const n = got.length + failed.length;
  const head = `${got.length} of ${n} sessions got it`;
  return failed.length ? head + ". " + failed.map((f) => `${f.title} didn't: ${f.error}`).join("; ") : head;
}
