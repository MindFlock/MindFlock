/** Routes › Saved, the editor's right column (SPEC §7.2): three short facts
 * about the picked route.
 *
 *   What it does   one sentence: the route's own description when it has
 *                  one, else said from its stops ("Works, runs the tests,
 *                  gets a second opinion, opens a PR and waits for green CI.
 *                  Asks you once, at green CI.")
 *   Used by        where it starts by itself or by default: "Default at
 *                  New" (`/api/config` default_route), "Default for batches"
 *                  (batch_route), "New tickets from Shortcut" (a ticket
 *                  source whose route it is), and the sessions on it now
 *   Usually        how long a run takes and its share of the 5-hour window,
 *                  from job usage (GET /api/job-usage, backend
 *                  core/job_usage): "24 min start to green · about 6% of a
 *                  5-hour window"
 *
 * plus "Open on the canvas" for a route with parallel stops or a loop, which
 * rows cannot draw. `RouteSideView` takes everything as props (SSR tests);
 * `RouteSide` fetches. */

import { useEffect, useMemo, useState } from "react";
import type { Instance, TicketingSource } from "../../api/types";
import { Icon, type IconName } from "../../icons";
import { isLive, type FlightPlan } from "../../lib/flights";
import { byJobId, fetchJobUsage, fmtJobDuration, fmtPct, jobKey, type JobUsageSummary } from "../../lib/jobUsage";
import { useConfig, useInstances, useTicketingCatalog, useTicketingSources } from "../../state/queries";
import { Button } from "../ui/Button";
import { openRoutes } from "./RoutesPage";
import "./routeSide.css";

// ---- pure helpers (tested in __tests__/routeSide.test.ts) -------------------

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
  const asks = (plan.needs_you || "").trim().replace(/\.$/, "");
  return cap(andList(phrases)) + "." + (asks ? " " + cap(asks) + "." : "");
}

export type UsedByLine = { icon: IconName; text: string; muted?: boolean };

/** Where the route is used: a default at New, a source's route, the
 * sessions on it now (named, at most three, then "+n"). */
export function usedByLines(
  plan: Pick<FlightPlan, "id" | "name">,
  opts: {
    defaultRoute?: string;
    batchRoute?: string;
    sources?: readonly { id: string; name: string; plan?: string }[];
    sessions?: readonly string[];
  }
): UsedByLine[] {
  const out: UsedByLine[] = [];
  if (opts.defaultRoute && opts.defaultRoute === plan.id) out.push({ icon: "plus", text: "Default at New" });
  if (opts.batchRoute && opts.batchRoute === plan.id) out.push({ icon: "plus", text: "Default for batches at New" });
  for (const s of opts.sources || []) if (s.plan && s.plan === plan.id) out.push({ icon: "incoming", text: "New tickets from " + s.name });
  const names = opts.sessions || [];
  if (names.length) {
    const shown = names.slice(0, 3).join(", ") + (names.length > 3 ? " +" + (names.length - 3) : "");
    out.push({ icon: "flock", text: (names.length === 1 ? "1 session" : names.length + " sessions") + " on it now: " + shown });
  } else out.push({ icon: "flock", text: "No session on it now", muted: true });
  return out;
}

/** The sessions on the route now: a live flight under its name. */
export function sessionsOn(plan: Pick<FlightPlan, "name">, instances: readonly Pick<Instance, "title" | "flight">[] | null | undefined): string[] {
  return (instances || []).filter((i) => !!i.flight && isLive(i.flight) && i.flight.plan_name === plan.name).map((i) => i.title);
}

/** How far "start to …" reaches: green CI, merged, or (anything else) the
 * route's end said by the time alone. */
function reach(plan: Pick<FlightPlan, "steps">): string {
  const last = plan.steps[plan.steps.length - 1];
  if (!last) return "";
  if (last.kind === "checks") return " start to green";
  if (last.kind === "ship" && last.config?.lane === "merge") return " start to merged";
  return "";
}

/** Usually: "24 min start to green · about 6% of a 5-hour window" (with
 * "per run" for a scheduled one); "" before any run is measured. */
export function usuallyLine(summary: JobUsageSummary | null | undefined, plan: Pick<FlightPlan, "steps">): string {
  if (!summary || !summary.runs) return "";
  const bits = [fmtJobDuration(summary.median_duration_s ?? summary.avg_duration_s) + reach(plan)];
  if (summary.avg_session_pct !== null && summary.avg_session_pct !== undefined)
    bits.push("about " + fmtPct(summary.avg_session_pct) + " of a 5-hour window" + (summary.scheduled ? " per run" : ""));
  return bits.join(" · ");
}

/** The run count under Usually: "from the last 8 runs" / "from 1 run". */
export function usuallyFrom(summary: JobUsageSummary | null | undefined): string {
  const n = summary?.runs || 0;
  return n === 1 ? "From 1 run" : n ? "From the last " + n + " runs" : "";
}

/** Parallel stops or a loop: rows cannot draw it, the canvas can. */
export function needsCanvas(plan: Pick<FlightPlan, "steps">): boolean {
  return plan.steps.some((s) => s.kind === "split" || s.kind === "join" || s.kind === "loop");
}

// ---- the column -------------------------------------------------------------------

export type RouteSideViewProps = {
  plan: FlightPlan;
  usedBy: UsedByLine[];
  /** undefined while it loads; null when nothing is measured. */
  usage: JobUsageSummary | null | undefined;
};

export function RouteSideView({ plan, usedBy, usage }: RouteSideViewProps) {
  const usually = usuallyLine(usage, plan);
  return (
    <aside className="rs-side" aria-label={"About " + plan.name}>
      <section className="rs-sec">
        <h2 className="rs-h">What it does</h2>
        <p className="rs-does">{routeDoes(plan)}</p>
      </section>
      <section className="rs-sec">
        <h2 className="rs-h">Used by</h2>
        <ul className="rs-used">
          {usedBy.map((l, i) => (
            <li key={i} className={l.muted ? "rs-muted" : undefined}>
              <Icon name={l.icon} size={12} />
              <span>{l.text}</span>
            </li>
          ))}
        </ul>
      </section>
      <section className="rs-sec">
        <h2 className="rs-h">Usually</h2>
        {usage === undefined ? (
          <p className="rs-muted">…</p>
        ) : usually ? (
          <>
            <p className="rs-usually">{usually}</p>
            <p className="rs-muted rs-from">{usuallyFrom(usage)}</p>
          </>
        ) : (
          <p className="rs-muted">No run timed yet. Runs on a schedule or with Run now are timed.</p>
        )}
      </section>
      {needsCanvas(plan) && (
        <div>
          <Button size="sm" icon="bird" onClick={() => openRoutes("canvas")}>
            Open on the canvas
          </Button>
        </div>
      )}
    </aside>
  );
}

/** The column for `plan`, with what it reads fetched. */
export function RouteSide({ plan }: { plan: FlightPlan }) {
  const { data: config } = useConfig();
  const { data: instances } = useInstances();
  const sources = useTicketingSources(true).data;
  const catalog = useTicketingCatalog(true).data;
  const [usage, setUsage] = useState<JobUsageSummary | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    setUsage(undefined);
    fetchJobUsage()
      .then((list) => live && setUsage(byJobId(list)[jobKey("route", plan.id)] || null))
      .catch(() => live && setUsage(null));
    return () => {
      live = false;
    };
  }, [plan.id]);
  const usedBy = useMemo(
    () =>
      usedByLines(plan, {
        defaultRoute: config?.default_route,
        batchRoute: config?.batch_route,
        sources: (sources || []).map((s: TicketingSource) => ({ id: s.id, plan: s.plan, name: sourceName(s, catalog || []) })),
        sessions: sessionsOn(plan, instances),
      }),
    [plan, config?.default_route, config?.batch_route, sources, catalog, instances]
  );
  return <RouteSideView plan={plan} usedBy={usedBy} usage={usage} />;
}

/** A source as people know it: its label, else its provider's name. */
function sourceName(s: TicketingSource, catalog: readonly { id: string; label?: string }[]): string {
  const label = (s.label || "").trim();
  if (label) return label;
  return catalog.find((c) => c.id === s.provider)?.label || s.provider;
}
