/** What a route does, in one sentence (SPEC §7.2 "What it does"): the
 * route's own description, else said from its stops ("Works, runs the
 * tests, gets a second opinion, opens a PR and waits for green CI. Asks you
 * once, at green CI."). Routes › Saved's right column and the route
 * picker's rows (under each name: first-time judge, finding 8) read the
 * same sentence. Pure. */

import type { FlightPlan } from "./flights";

/** A stop as a phrase in "What it does", by kind; a kind not named here
 * says its title in the third person ("Run the tests" → "runs the tests"). */
const DOES: Record<string, string> = {
  agent: "works",
  test: "runs the tests",
  review: "gets a second opinion",
  reviews: "answers the PR's reviews",
  checks: "waits for green CI",
  you: "waits for you to look it over",
  verify: "has an agent try it like a person",
  notify: "tells you",
  screenshot: "takes screenshots",
  preview: "starts a preview",
  sync: "catches up with main",
  land: "finishes the branch",
  ticket: "updates the ticket",
};

const SHIP: Record<string, string> = {
  commit: "commits",
  push: "pushes the branch",
  pr: "opens a PR",
  merge: "merges when green",
};

/** "Run" → "runs", "Push" → "pushes", "Verify" → "verifies". */
export function thirdPerson(verb: string): string {
  const w = verb.toLowerCase();
  if (/(s|sh|ch|x|z|o)$/.test(w)) return w + "es";
  if (/[^aeiou]y$/.test(w)) return w.slice(0, -1) + "ies";
  return w + "s";
}

/** One stop as a phrase. */
export function stopPhrase(step: Pick<FlightPlan["steps"][number], "kind" | "title" | "config">): string {
  if (step.kind === "ship") {
    const lane = String(step.config?.lane || "");
    if (SHIP[lane]) return SHIP[lane];
  }
  if (DOES[step.kind]) return DOES[step.kind];
  const words = (step.title || step.kind).trim().split(/\s+/);
  if (!words[0]) return "";
  return [thirdPerson(words[0]), ...words.slice(1).map((w) => (/.[A-Z]|\d/.test(w) ? w : w.toLowerCase()))].join(" ");
}

/** "a, b and c". */
function andList(xs: readonly string[]): string {
  if (xs.length <= 1) return xs.join("");
  return xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1];
}

const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

/** A route that is only the agent's turn (New route › Blank), said plainly
 * (judge 3 N9 read "Works. Never asks you unless it fails."). */
export const BLANK_ROUTE_DOES = "The agent works; nothing else happens.";

/** What it does, in one sentence (two with when it asks you): the route's
 * own description first; else its stops, each said once in order. */
export function routeDoes(plan: Pick<FlightPlan, "description" | "steps" | "needs_you">): string {
  const own = (plan.description || "").trim();
  if (own) return own;
  const phrases: string[] = [];
  for (const s of plan.steps) {
    const p = stopPhrase(s);
    if (p && !phrases.includes(p)) phrases.push(p);
  }
  if (!phrases.length) return "No stops yet.";
  if (plan.steps.every((s) => s.kind === "agent")) return BLANK_ROUTE_DOES;
  const asks = (plan.needs_you || "").trim().replace(/\.$/, "");
  return cap(andList(phrases)) + "." + (asks ? " " + cap(asks) + "." : "");
}

