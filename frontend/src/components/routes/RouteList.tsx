/** Routes › Saved, the left list (SPEC §7.2): "Find a route", **New route**
 * (Blank · Describe it in a sentence · Duplicate… · Import…, RouteFileIO), then "Shown in New ★"
 * (the starred routes in their picker order), "Your routes" (the other
 * routes you made) and "Built-in routes" (once "Other routes", read twice by newcomer judge 4). Judge 2 N9 read
 * "In your picker" and "More" twice; judge 3 N9 found a new route last of
 * 23, under the built-in ones.
 *
 * Each item: the name, its stop glyphs in a row at a fixed pitch (so a longer
 * route is a longer row, left-aligned), and one line: what starts it ("By
 * hand", "Every day at 03:00", "Each new ticket"), "1 running", "default"
 * when it is the route New starts on. The four built-in lane routes say
 * "built in": they are fixed (RouteEditor shows them read-only).
 *
 * While the person has no route of their own (judge 6 newcomer 6: 18
 * built-in routes overwhelmed someone who had none), Built-in routes shows
 * the few they will use first (FIRST_ROUTES: Commit, Push, Open a PR, Work
 * then open a PR) and folds the rest under "More built-in routes (N)";
 * opening it is remembered (MORE_KEY). A search lists every match, and the
 * pickers (RoutePicker) list every route as before.
 *
 * The list only picks; RouteEditor edits. `RouteListView` takes everything
 * as props (SSR tests); the Saved tab wires it (RoutesPage). */

import { useMemo, useState } from "react";
import { Icon, type IconName } from "../../icons";
import type { FlightPlan, StepKindDef } from "../../lib/flights";
import { routeLineOfPlan } from "../../lib/routeLine";
import { scheduleLabel, type TemplateSchedule } from "../../lib/templates";
import { catalogMatch } from "../../lib/stopCatalog";
import { Field } from "../ui/Field";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { importEntry } from "./RouteFileIO";
import { starredRoutes } from "./RoutePicker";
import "./routeEditor.css";

/** The built-in routes a newcomer uses first, in this order: the three
 * one-stop lanes and "Work, then open a PR". */
export const FIRST_ROUTES = ["builtin:lane-commit", "builtin:lane-push", "builtin:lane-pr", "builtin:schedule"] as const;

/** Where "More built-in routes" being open is remembered (this browser). */
export const MORE_KEY = "mf.routes.more-open";

function moreOpenStored(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(MORE_KEY) === "1";
  } catch {
    return false;
  }
}

function storeMoreOpen(open: boolean): void {
  try {
    localStorage.setItem(MORE_KEY, open ? "1" : "0");
  } catch {
    /* storage unavailable */
  }
}

/** The person has a route of their own (not built in). */
export function hasOwnRoute(plans: readonly FlightPlan[]): boolean {
  return plans.some((p) => !p.builtin && !isFixedRoute(p));
}

/** Built-in routes split for someone with no route of their own: the
 * first few (FIRST_ROUTES order) and the rest, folded. With a route of
 * their own, or a search, nothing is folded. */
export function foldBuiltIns(
  more: readonly FlightPlan[],
  o: { own: boolean; query: string }
): { first: FlightPlan[]; folded: FlightPlan[] } {
  if (o.own || o.query.trim()) return { first: [...more], folded: [] };
  const rank = (p: FlightPlan) => (FIRST_ROUTES as readonly string[]).indexOf(p.id);
  const first = more.filter((p) => rank(p) >= 0).sort((a, b) => rank(a) - rank(b));
  if (!first.length) return { first: [...more], folded: [] };
  return { first, folded: more.filter((p) => rank(p) < 0) };
}

/** The route the Saved tab opens on when none is picked: the server's first
 * — except for someone with no route of their own, the first route the
 * folded list shows (a starred one, else Commit), never a folded 10-stop
 * route (judge 6 newcomer 6). */
export function firstShownRoute(plans: readonly FlightPlan[]): FlightPlan | null {
  if (hasOwnRoute(plans)) return plans[0] || null;
  const g = routeListGroups(plans, "");
  if (g.picker.length) return g.picker[0];
  const f = foldBuiltIns(g.more, { own: false, query: "" });
  return f.first[0] || plans[0] || null;
}

/** A row of stop glyphs is this many px per stop (SPEC §7.2: "at a fixed
 * pitch"); the editor's full line uses the 96 px pitch (routeLine PITCH). */
export const GLYPH_PITCH = 20;

/** One of the four fixed lane routes (Commit · Push · Open a PR · Merge when
 * green, T-042): never edited, only duplicated. */
export function isFixedRoute(p: Pick<FlightPlan, "id" | "lane">): boolean {
  return !!p.lane || p.id.startsWith("builtin:lane-");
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

/** What starts a route, in the list's words: "By hand", "Every day at 03:00",
 * "Each new ticket"; a paused trigger says so. A schedule with no time is
 * "Not scheduled yet", never "On a schedule" (judge 8 finding 2). */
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

/** The item's one line: what starts it · n running · default · built in. */
export function routeItemLine(p: FlightPlan, running: number, isDefault: boolean): string {
  return [routeStarts(p), running ? running + " running" : "", isDefault ? "default" : "", isFixedRoute(p) ? "built in" : ""].filter(Boolean).join(" · ");
}

/** The list's three sections for a search: the starred routes in picker
 * order, then the other routes you made, then the built-in ones (each in
 * the server's order). */
export function routeListGroups(
  plans: readonly FlightPlan[],
  query: string
): { picker: FlightPlan[]; yours: FlightPlan[]; more: FlightPlan[] } {
  const hit = (p: FlightPlan) => !query.trim() || catalogMatch(query, p.name, p.description, ...p.steps.map((s) => s.title));
  const picker = starredRoutes(plans);
  const inPicker = new Set(picker.map((p) => p.id));
  const rest = plans.filter((p) => !inPicker.has(p.id) && hit(p));
  return {
    picker: picker.filter(hit),
    yours: rest.filter((p) => !p.builtin && !isFixedRoute(p)),
    more: rest.filter((p) => p.builtin || isFixedRoute(p)),
  };
}

/** The stop glyphs of a saved route, one per stop as its line draws them. */
export function routeGlyphs(p: Pick<FlightPlan, "name" | "steps">, kinds?: readonly StepKindDef[] | null): { glyph: IconName; title: string }[] {
  return routeLineOfPlan({ name: p.name, steps: p.steps }, kinds).stops.map((s) => ({ glyph: s.glyph, title: s.title }));
}

/** The glyph row: a stop every GLYPH_PITCH px, joined by a hairline, as long
 * as the route (never stretched to the column). */
export function RouteGlyphs({ plan, kinds }: { plan: Pick<FlightPlan, "name" | "steps">; kinds?: readonly StepKindDef[] | null }) {
  const glyphs = routeGlyphs(plan, kinds);
  if (!glyphs.length) return null;
  return (
    <span
      className="re-glyphs"
      role="img"
      aria-label={glyphs.map((g) => g.title).join(", ")}
      data-stops={glyphs.length}
      style={{ width: (glyphs.length - 1) * GLYPH_PITCH + 14 }}
    >
      <i className="re-glyphs-rail" style={{ width: (glyphs.length - 1) * GLYPH_PITCH }} />
      {glyphs.map((g, i) => (
        <span key={i} className="re-glyph" style={{ left: i * GLYPH_PITCH }}>
          <Icon name={g.glyph} size={14} />
        </span>
      ))}
    </span>
  );
}

export type RouteListViewProps = {
  plans: readonly FlightPlan[];
  kinds?: readonly StepKindDef[] | null;
  /** The picked route's id. */
  picked: string;
  onPick(id: string): void;
  /** Sessions on each route now, by route name. */
  running?: ReadonlyMap<string, number>;
  /** The route New starts on (`/api/config` default_route). */
  defaultRoute?: string;
  onBlank(): void;
  onDescribe(): void;
  onDuplicate(id: string): void;
  /** New route ▾ › Import… (a route file, RouteFileIO). */
  onImport?(): void;
  /** The search, for a test to draw a filtered list. */
  initialQuery?: string;
  /** "More built-in routes" open, for a test (else as remembered). */
  initialMoreOpen?: boolean;
};

export function RouteListView(props: RouteListViewProps) {
  const { plans, kinds, picked, onPick, running, defaultRoute } = props;
  const [query, setQuery] = useState(props.initialQuery ?? "");
  const groups = useMemo(() => routeListGroups(plans, query), [plans, query]);
  const own = useMemo(() => hasOwnRoute(plans), [plans]);
  const fold = useMemo(() => foldBuiltIns(groups.more, { own, query }), [groups.more, own, query]);
  const [moreOpen, setMoreOpen] = useState(() => props.initialMoreOpen ?? moreOpenStored());
  // The picked route is never hidden in the fold.
  const showFolded = moreOpen || fold.folded.some((p) => p.id === picked);
  const item = (p: FlightPlan) => {
    const on = p.id === picked;
    return (
      <button
        key={p.id}
        type="button"
        className={"re-item" + (on ? " re-item-on" : "")}
        aria-current={on ? "true" : undefined}
        data-route={p.id}
        onClick={() => onPick(p.id)}
      >
        <span className="re-item-name">{p.name}</span>
        <RouteGlyphs plan={p} kinds={kinds} />
        <span className="re-item-sub">{routeItemLine(p, running?.get(p.name) || 0, !!defaultRoute && defaultRoute === p.id)}</span>
      </button>
    );
  };
  const none = !groups.picker.length && !groups.yours.length && !groups.more.length;
  return (
    <nav className="re-list" aria-label="Saved routes">
      <div className="re-list-head">
        <Field icon="search" value={query} onChange={setQuery} label="Find a route" placeholder="Find a route" className="re-find" />
        <NewRouteButton plans={plans} onBlank={props.onBlank} onDescribe={props.onDescribe} onDuplicate={props.onDuplicate} onImport={props.onImport} />
      </div>
      {groups.picker.length > 0 && (
        <>
          <h2 className="re-group">
            <Icon name="star" size={12} /> Shown in New
          </h2>
          {groups.picker.map(item)}
        </>
      )}
      {groups.yours.length > 0 && (
        <>
          <h2 className="re-group">Your routes</h2>
          {groups.yours.map(item)}
        </>
      )}
      {groups.more.length > 0 && (
        <>
          <h2 className="re-group">Built-in routes</h2>
          {fold.first.map(item)}
          {fold.folded.length > 0 && (
            <button
              type="button"
              className="re-list-more"
              aria-expanded={showFolded}
              onClick={() => {
                setMoreOpen(!showFolded);
                storeMoreOpen(!showFolded);
              }}
            >
              <Icon name={showFolded ? "chev-d" : "chev-r"} size={12} />
              {"More built-in routes (" + fold.folded.length + ")"}
            </button>
          )}
          {showFolded && fold.folded.map(item)}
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
