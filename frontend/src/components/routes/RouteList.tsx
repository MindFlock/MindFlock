/** Routes › Saved, the left list (SPEC §7.2): "Find a route", **New route**
 * (Blank · Describe it in a sentence · Duplicate… · Import…, RouteFileIO),
 * then every route ONCE (the owner, 29 Dec: "the routes page looks busy"):
 *
 *   your routes      the routes you made, the ones shown in New first (in
 *                    their picker order), each of those with a small star
 *   Ready-made (N)   the built-in routes, under a fold that is shut while
 *                    you have a route of your own. It opens when you search,
 *                    when you have none of your own, and when the picked
 *                    route is in it. A ready-made route shown in New, or
 *                    with a session on it now, stays in sight under the
 *                    shut fold.
 *
 * Each row: the name, a small mark only when a session on it is working or
 * waits for you, and ONE plain line: what starts it when that is not you
 * ("Each new ticket", "Every day at 03:00"; never "By hand") and what it does
 * in a few words ("Runs the tests, opens a PR; asks you once, at green CI").
 * No stop glyphs here: the editor draws the stops, once.
 *
 * The list only picks; RouteEditor edits. `RouteListView` takes everything
 * as props (SSR tests); the Saved tab wires it (RoutesPage). */

import { useMemo, useState } from "react";
import { Icon } from "../../icons";
import type { FlightPlan } from "../../lib/flights";
import { BLANK_ROUTE_DOES, stopPhrase } from "../../lib/routeDoes";
import { scheduleLabel, type TemplateSchedule } from "../../lib/templates";
import { catalogMatch } from "../../lib/stopCatalog";
import { Field } from "../ui/Field";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { importEntry } from "./RouteFileIO";
import { OTHER_ROUTES, starredRoutes } from "./RoutePicker";
import "./routeEditor.css";

/** The built-in routes a newcomer uses first, at the top of Ready-made in
 * this order: the three one-stop lanes and "Work, then open a PR". */
export const FIRST_ROUTES = ["builtin:lane-commit", "builtin:lane-push", "builtin:lane-pr", "builtin:schedule"] as const;

/** The fold's word: "Ready-made (18)", New's picker's heading too. */
export const READY_MADE = OTHER_ROUTES;

/** One of the four fixed lane routes (Commit · Push · Open a PR · Merge when
 * green, T-042): never edited, only duplicated. */
export function isFixedRoute(p: Pick<FlightPlan, "id" | "lane">): boolean {
  return !!p.lane || p.id.startsWith("builtin:lane-");
}

function isBuiltIn(p: FlightPlan): boolean {
  return !!p.builtin || isFixedRoute(p);
}

/** The person has a route of their own (not built in). */
export function hasOwnRoute(plans: readonly FlightPlan[]): boolean {
  return plans.some((p) => !isBuiltIn(p));
}

/** Whether the Ready-made fold is open: when asked, on a search, with no
 * route of your own, or when the picked route would be hidden in it. */
export function readyOpen(o: { asked: boolean; own: boolean; query: string; pickedInside: boolean }): boolean {
  return o.asked || !o.own || !!o.query.trim() || o.pickedInside;
}

/** The list's two parts for a search: your routes (the ones shown in New
 * first, in picker order, then the rest in the server's order) and the
 * ready-made ones (those shown in New first, then FIRST_ROUTES, then the
 * server's order). Each route is in one part, once. */
export function routeListGroups(plans: readonly FlightPlan[], query: string): { yours: FlightPlan[]; ready: FlightPlan[] } {
  const hit = (p: FlightPlan) => !query.trim() || catalogMatch(query, p.name, p.description, ...p.steps.map((s) => s.title));
  const starred = starredRoutes(plans);
  const starIds = new Set(starred.map((p) => p.id));
  const ordered = [...starred, ...plans.filter((p) => !starIds.has(p.id))].filter(hit);
  const rank = (p: FlightPlan) => {
    const i = (FIRST_ROUTES as readonly string[]).indexOf(p.id);
    return i < 0 ? FIRST_ROUTES.length : i;
  };
  const rest = ordered
    .filter((p) => isBuiltIn(p) && !starIds.has(p.id))
    .map((p, i) => ({ p, i }))
    .sort((a, b) => rank(a.p) - rank(b.p) || a.i - b.i)
    .map((x) => x.p);
  return {
    yours: ordered.filter((p) => !isBuiltIn(p)),
    ready: [...ordered.filter((p) => isBuiltIn(p) && starIds.has(p.id)), ...rest],
  };
}

/** The route the Saved tab opens on when none is picked: the first row the
 * list shows (your first route; with none of your own, the first
 * ready-made one, Commit for a newcomer). */
export function firstShownRoute(plans: readonly FlightPlan[]): FlightPlan | null {
  const g = routeListGroups(plans, "");
  return g.yours[0] || g.ready[0] || plans[0] || null;
}

const EACH: Record<string, string> = {
  ticket: "Each new ticket",
  pr: "Each new pull request",
  issue: "Each new issue",
  main_push: "When main moves",
  main_red: "When main is red",
  hook: "When a hook fires",
};

/** What a route on a schedule with no time saved says, everywhere (the
 * route list, its editor, Incoming › Scheduled): it never starts by itself. */
export const NOT_SCHEDULED = "Not scheduled yet";

/** What starts a route: "By hand", "Every day at 03:00", "Each new ticket";
 * a paused trigger says so. A schedule with no time is "Not scheduled yet",
 * never "On a schedule" (judge 8 finding 2). */
export function routeStarts(p: Pick<FlightPlan, "trigger">): string {
  const t = p.trigger;
  const k = t?.kind || "manual";
  let words = "By hand";
  if (k === "schedule") {
    const label = scheduleLabel((t.schedule || null) as TemplateSchedule | null);
    if (!label) return NOT_SCHEDULED;
    words = label;
  } else if (k !== "manual") words = EACH[k] || "When something happens";
  return k !== "manual" && t?.paused ? words + " (paused)" : words;
}

/** What starts it, only when that is not you ("" for by hand: the list
 * says only what is not by hand). */
export function startsIfNotByHand(p: Pick<FlightPlan, "trigger">): string {
  return (p.trigger?.kind || "manual") === "manual" ? "" : routeStarts(p);
}

/** The longest description sentence a row says as it is. */
export const SHORT_LINE = 90;

/** What a route does, in a few words, for its row: the first sentence of
 * its own description (when at most SHORT_LINE long), else its stops (the agent's turn left out when
 * there is more), at most three, then when it asks you (not the usual
 * "never asks you unless it fails"). The editor says the whole sentence
 * (lib/routeDoes). */
export function shortDoes(p: Pick<FlightPlan, "description" | "steps" | "needs_you">): string {
  // Its own words when they are short; a long description is the editor's
  // to say, and the row says the stops instead.
  const own = (p.description || "").trim().split(/(?<=[.!?])\s+/)[0].replace(/\.$/, "");
  if (own && own.length <= SHORT_LINE) return own;
  if (!p.steps.length) return "No stops yet";
  if (p.steps.every((s) => s.kind === "agent")) return BLANK_ROUTE_DOES.replace(/\.$/, "");
  const phrases: string[] = [];
  for (const s of p.steps) {
    const ph = stopPhrase(s);
    if (ph && ph !== "works" && !phrases.includes(ph)) phrases.push(ph);
  }
  const shown = phrases.slice(0, 3);
  const more = phrases.length - shown.length;
  let words = shown.join(", ") + (more ? " and " + more + " more" : "");
  words = words.charAt(0).toUpperCase() + words.slice(1);
  // When it asks you, unless it is the usual "never asks you unless it
  // fails" (the editor's sentence says that one).
  const asks = (p.needs_you || "").trim().replace(/\.$/, "");
  return asks && !/^never asks/i.test(asks) ? words + "; " + asks : words;
}

/** The row's one line: what starts it (when not by hand) · what it does. */
export function routeItemLine(p: FlightPlan): string {
  return [startsIfNotByHand(p), shortDoes(p)].filter(Boolean).join(" · ");
}

/** The small mark on a row: a session on it waits for you, else some are
 * working; nothing when neither. */
export function rowMark(running: number, waiting: number): { icon: "st-waiting" | "st-working"; label: string } | null {
  if (waiting) return { icon: "st-waiting", label: waiting === 1 ? "1 waits for you" : waiting + " wait for you" };
  if (running) return { icon: "st-working", label: running + " running" };
  return null;
}

/** A session on a route now, for the wide list's "Running now". */
export type RouteSession = { title: string; where: string; waits: boolean };

/** The wide list's top: the routes a session is on now, once each. */
export const RUNNING_NOW = "Running now";

export type RouteListViewProps = {
  plans: readonly FlightPlan[];
  /** The picked route's id. */
  picked: string;
  onPick(id: string): void;
  /** Sessions on each route now, by route name. */
  running?: ReadonlyMap<string, number>;
  /** …of those, the ones that wait for you, by route name. */
  waiting?: ReadonlyMap<string, number>;
  /** The sessions on each route now, by route name (the wide list says them). */
  sessions?: ReadonlyMap<string, readonly RouteSession[]>;
  /** No route picked: the list alone, wide, what runs now on top. */
  wide?: boolean;
  onBlank(): void;
  onDescribe(): void;
  onDuplicate(id: string): void;
  /** New route ▾ › Import… (a route file, RouteFileIO). */
  onImport?(): void;
  /** The search, for a test to draw a filtered list. */
  initialQuery?: string;
  /** Ready-made open, for a test. */
  initialReadyOpen?: boolean;
};

export function RouteListView(props: RouteListViewProps) {
  const { plans, picked, onPick, running, waiting, sessions, wide } = props;
  const [query, setQuery] = useState(props.initialQuery ?? "");
  const [asked, setAsked] = useState(!!props.initialReadyOpen);
  const groups = useMemo(() => routeListGroups(plans, query), [plans, query]);
  const own = useMemo(() => hasOwnRoute(plans), [plans]);
  const readyCount = useMemo(() => plans.filter(isBuiltIn).length, [plans]);
  const pickedInside = groups.ready.some((p) => p.id === picked && !p.starred && !running?.get(p.name));
  const open = readyOpen({ asked, own, query, pickedInside });
  // Under a shut fold, the ready-made routes shown in New or with a session
  // on them now stay in sight.
  const readyShown = open ? groups.ready : groups.ready.filter((p) => p.starred || running?.get(p.name) || waiting?.get(p.name));
  const item = (p: FlightPlan) => {
    const on = p.id === picked;
    const mark = rowMark(running?.get(p.name) || 0, waiting?.get(p.name) || 0);
    const starts = startsIfNotByHand(p);
    return (
      <button
        key={p.id}
        type="button"
        className={"re-item" + (on ? " re-item-on" : "")}
        aria-current={on ? "true" : undefined}
        data-route={p.id}
        onClick={() => onPick(p.id)}
      >
        <span className="re-item-top">
          <span className="re-item-name">{p.name}</span>
          {p.starred && <Icon name="star" size={12} className="re-item-star" label="Shown in New" />}
          {mark && <Icon name={mark.icon} size={12} className={"re-item-mark re-mark-" + mark.icon} label={mark.label} />}
        </span>
        <span className="re-item-sub">
          {starts && <span className="re-item-starts">{starts + " · "}</span>}
          {shortDoes(p)}
        </span>
        {wide &&
          (sessions?.get(p.name) || []).map((s) => (
            <span key={s.title} className={"re-item-run" + (s.waits ? " re-item-waits" : "")}>
              <span className="re-item-run-name">{s.title}</span>
              {s.where && " · " + s.where}
            </span>
          ))}
      </button>
    );
  };
  const none = !groups.yours.length && !groups.ready.length;
  // Wide: the routes a session is on now first, under Running now; each
  // route still once.
  const runsNow = wide ? [...groups.yours, ...groups.ready].filter((p) => running?.get(p.name)) : [];
  const nowIds = new Set(runsNow.map((p) => p.id));
  const yours = groups.yours.filter((p) => !nowIds.has(p.id));
  const readyRows = readyShown.filter((p) => !nowIds.has(p.id));
  return (
    <nav className="re-list" aria-label="Saved routes">
      <div className="re-list-head">
        <Field icon="search" value={query} onChange={setQuery} label="Find a route" placeholder="Find a route" className="re-find" />
        <NewRouteButton plans={plans} onBlank={props.onBlank} onDescribe={props.onDescribe} onDuplicate={props.onDuplicate} onImport={props.onImport} />
      </div>
      {runsNow.length > 0 && (
        <>
          <h2 className="re-group">{RUNNING_NOW}</h2>
          {runsNow.map(item)}
          <h2 className="re-group">All routes</h2>
        </>
      )}
      {yours.map(item)}
      {groups.ready.length > 0 && (
        <>
          <button
            type="button"
            className="re-list-more"
            aria-expanded={open}
            onClick={() => setAsked(!open)}
            title={open ? "Fold the ready-made routes" : "The routes that come with MindFlock"}
          >
            <Icon name={open ? "chev-d" : "chev-r"} size={12} />
            {READY_MADE + " (" + (query.trim() ? groups.ready.length : readyCount) + ")"}
          </button>
          {readyRows.map(item)}
        </>
      )}
      {none && <p className="re-none">No route matches “{query.trim()}”.</p>}
    </nav>
  );
}

/** The New route menu's rows: Blank · Describe it in a sentence · Duplicate ›
 * (every saved route) · Import… (when the page can import). */
export function newRouteEntries(
  plans: readonly Pick<FlightPlan, "id" | "name">[],
  on: { onBlank(): void; onDescribe(): void; onDuplicate(id: string): void; onImport?(): void }
): MenuEntry[] {
  const rows: MenuEntry[] = [
    { id: "blank", label: "Blank", icon: "plus", detail: "One stop: the agent works", onSelect: on.onBlank },
    { id: "describe", label: "Describe it in a sentence", icon: "edit", onSelect: on.onDescribe },
    {
      id: "duplicate",
      label: "Duplicate…",
      icon: "copy",
      disabled: plans.length ? undefined : "no saved route yet",
      submenu: plans.map((p) => ({ id: "dup:" + p.id, label: p.name, onSelect: () => on.onDuplicate(p.id) })),
    },
  ];
  if (on.onImport) rows.push(importEntry(on.onImport));
  return rows;
}

function NewRouteButton(p: { plans: readonly FlightPlan[]; onBlank(): void; onDescribe(): void; onDuplicate(id: string): void; onImport?(): void }) {
  const m = useMenuTrigger();
  return (
    <>
      <Button size="sm" icon="plus" {...m.triggerProps} className="re-new">
        New route
      </Button>
      {m.open && <Menu label="New route" entries={newRouteEntries(p.plans, p)} {...m.menuProps} align="end" />}
    </>
  );
}
