/** The route powers 0.24 had that the 1.0 surfaces carry (SPEC §12.2, T-167):
 *
 *   Run again (R18)     an ended route: the stop popover's "Run again from
 *                       here" (`runAgainFrom`) and "Run it again" (a menu) on its row
 *                       (`RunAgainButton`: where it stopped, the beginning,
 *                       or any stop). Both post `/api/flights/{id}/again`.
 *   This session only   a live route's stops, from the full line's stop
 *   (P36, R20)          popover: Edit… (the Canvas, at the session) · Add a
 *                       stop after › (a kind, tacked on right after it) ·
 *                       Remove (with Undo). They change the session's own
 *                       copy of the route; the saved route stays as it is.
 *   Add a stop (M22)    ⋯ › Route › "Add a stop for this session…": the
 *                       Canvas at the session (`addStopForSession`).
 *   Per source (R32)    a source's "Duplicate and edit for this source…":
 *                       a copy of what the source runs now, saved under the
 *                       source's name and picked for it (`duplicateForSource`).
 *
 * The server does every change; nothing here talks to it a new way. */

import type { JSX } from "react";
import { Icon, stopIconName } from "../../icons";
import type { Flight, FlightPlan, FlightStep, StepKindDef } from "../../lib/flights";
import { blankPlan, newStep } from "../../lib/flights";
import { dropStop, flyAgain, savePlanResult, tackOn } from "../../lib/flightsApi";
import { canFlyAgain, carryIndex, ownSteps } from "../../lib/routeStart";
import type { RouteStop } from "../../lib/routeLine";
import { familyLabel } from "../../lib/stopCatalog";
import { toast } from "../../lib/toast";
import { showInSky } from "../../lib/viewMode";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import "./routeActions.css";

// ---- Run again ------------------------------------------------------------------

/** Whether an ended route can run again (done, stopped or failed, on a
 * session, with stops of its own). */
export const endedCanRunAgain = (f: Flight | null | undefined): f is Flight => canFlyAgain(f);

/** The stop popover's "Run again from here", for an ended route. */
export function runAgainFrom(flight: Flight | null | undefined): ((stepId: string) => void) | undefined {
  if (!endedCanRunAgain(flight)) return undefined;
  return (stepId) => void flyAgain(flight.id, stepId);
}

/** "Run it again"'s rows: where it stopped first (when it stopped short),
 * then the beginning, then every other stop. */
export function runAgainEntries(f: Pick<Flight, "id" | "steps" | "cursor" | "step_states" | "plan_name"> & Partial<Flight>, run: (at: string) => void = (at) => void flyAgain(f.id, at)): MenuEntry[] {
  const own = ownSteps(f);
  const k = carryIndex(f as Flight);
  const rows: MenuEntry[] = [];
  if (k > 0 && k < own.length) rows.push({ id: "again-carry", label: "From where it stopped", icon: "play", detail: own[k].title, onSelect: () => run("") });
  if (own.length) rows.push({ id: "again-start", label: "From the beginning", icon: "restart", detail: own[0].title, onSelect: () => run(own[0].id) });
  const rest = own.filter((_, i) => i !== 0 && i !== k);
  if (rest.length) {
    rows.push({ kind: "group", label: "From a stop" });
    for (const s of rest) rows.push({ id: "again:" + s.id, label: s.title, icon: stopIconName(s.kind), onSelect: () => run(s.id) });
  }
  return rows;
}

/** An ended route's "Run it again" menu button (Routes › Running › Finished, and
 * wherever an ended route is drawn). Nothing for a route that cannot. */
export function RunAgainButton({ flight, size = "sm" }: { flight: Flight | null | undefined; size?: "sm" | "md" }): JSX.Element | null {
  const m = useMenuTrigger();
  if (!endedCanRunAgain(flight)) return null;
  return (
    <>
      <Button size={size} variant="quiet" icon="restart" className="re-again" title={"Run “" + flight.plan_name + "” again"} {...m.triggerProps}>
        Run it again
        <Icon name="chev-d" size={12} />
      </Button>
      {m.open && (
        <Menu label={"Run “" + flight.plan_name + "” again"} head={{ icon: "route", title: "Run “" + flight.plan_name + "” again" }} entries={runAgainEntries(flight)} {...m.menuProps} align="end" />
      )}
    </>
  );
}

// ---- This session only ----------------------------------------------------------

/** What the stop popover's "This session only" row may do to a stop. */
export interface SessionOnlyEdits {
  onEdit?(stop: RouteStop): void;
  onAddAfter?(stop: RouteStop, def: StepKindDef): void;
  onRemove?(stop: RouteStop): void;
  /** The kinds a stop can be (Add a stop after ›). */
  kinds?: readonly StepKindDef[] | null;
}

/** Which of the three a stop allows: a stop still to come can be edited or
 * removed; anything not behind the route (to come, or the stop it is at)
 * can have a stop added after it. */
export function sessionOnlyCan(stop: Pick<RouteStop, "tone" | "current">): { edit: boolean; add: boolean; remove: boolean } {
  const ahead = stop.tone === "future" && !stop.current;
  const add = ahead || stop.current;
  return { edit: ahead, add, remove: ahead };
}

/** The kinds as Add a stop after ›'s submenu, by family. */
export function addAfterEntries(kinds: readonly StepKindDef[], pick: (def: StepKindDef) => void): MenuEntry[] {
  const fams = new Map<string, StepKindDef[]>();
  for (const k of kinds) {
    const f = familyLabel(k.family);
    fams.set(f, [...(fams.get(f) || []), k]);
  }
  const out: MenuEntry[] = [];
  for (const [f, list] of fams) {
    if (fams.size > 1) out.push({ kind: "group", label: f });
    for (const k of list) out.push({ id: "add:" + k.kind, label: k.label, icon: stopIconName(k.kind), onSelect: () => pick(k) });
  }
  return out;
}

/** The row's menu entries for one stop. */
export function sessionOnlyEntries(stop: RouteStop, e: SessionOnlyEdits, done: () => void = () => {}): MenuEntry[] {
  const can = sessionOnlyCan(stop);
  const rows: MenuEntry[] = [];
  if (can.edit && e.onEdit) rows.push({ id: "so-edit", label: "Edit…", icon: "edit", detail: "on the Canvas", onSelect: () => (e.onEdit?.(stop), done()) });
  if (can.add && e.onAddAfter && e.kinds?.length)
    rows.push({ id: "so-add", label: "Add a stop after", icon: "plus", submenu: addAfterEntries(e.kinds, (def) => (e.onAddAfter?.(stop, def), done())) });
  if (can.remove && e.onRemove) rows.push({ id: "so-remove", label: "Remove", icon: "trash", danger: true, onSelect: () => (e.onRemove?.(stop), done()) });
  return rows;
}

/** The popover's "This session only ⋯" row; nothing when no edit applies. */
export function SessionOnlyMenu({ stop, edits, onDone }: { stop: RouteStop; edits: SessionOnlyEdits; onDone(): void }): JSX.Element | null {
  const m = useMenuTrigger();
  const entries = sessionOnlyEntries(stop, edits, onDone);
  if (!entries.length) return null;
  return (
    <div className="pl-pop-only">
      <span className="pl-pop-only-label">This session only</span>
      <Button size="sm" variant="ghost" icon="more" aria-label={"Change “" + stop.title + "” for this session only"} title="Changes this session's copy of the route; the saved route stays as it is" {...m.triggerProps} />
      {m.open && <Menu label={"This session only: " + stop.title} entries={entries} {...m.menuProps} align="end" />}
    </div>
  );
}

/** The edits wired to a live flight: Edit opens the Canvas at its session;
 * Add after tacks a new stop on right after this one; Remove takes it off,
 * with Undo putting it back where it was. */
export function sessionOnlyEdits(flight: Pick<Flight, "id" | "session" | "steps"> | null | undefined, kinds?: readonly StepKindDef[] | null): SessionOnlyEdits | undefined {
  if (!flight?.id) return undefined;
  const fid = flight.id;
  const session = flight.session || "";
  return {
    kinds,
    onEdit: session
      ? (stop) => {
          showInSky(session);
          toast("“" + stop.title + "” is on the Canvas: open it there to change it for this session only.");
        }
      : undefined,
    onAddAfter: (stop, def) => {
      const step = newStep(def, flight.steps.map((s) => s.id));
      void tackOn(fid, step, stop.last + 1).then((ok) => ok && toast("Added “" + step.title + "” after “" + stop.title + "”, for this session only."));
    },
    onRemove: (stop) => {
      const step = flight.steps.find((s) => s.id === stop.stepId);
      void dropStop(fid, stop.stepId).then((ok) => {
        if (!ok) return;
        toast("Removed “" + stop.title + "” for this session only.", step ? { action: { label: "Undo", onClick: () => void tackOn(fid, step, stop.index) } } : {});
      });
    },
  };
}

/** ⋯ › Route › "Add a stop for this session…": the Canvas at the session,
 * where its line takes a new stop (the + at its end, or the shelf). */
export function addStopForSession(title: string, route: string): void {
  showInSky(title);
  toast("Add the stop on “" + route + "” here: it changes this session only.");
}

// ---- Per source -----------------------------------------------------------------

/** A free name for a route: the source's own, else with " 2", " 3"… */
export function freeRouteName(want: string, plans: readonly Pick<FlightPlan, "name">[]): string {
  const base = want.trim() || "Route";
  const names = new Set(plans.map((p) => p.name));
  if (!names.has(base)) return base;
  let n = 2;
  while (names.has(base + " " + n)) n++;
  return base + " " + n;
}

/** The route "Duplicate and edit for this source…" saves: the stops the
 * source runs now, under the source's name, started by hand (the source
 * picks it; nothing else starts it). */
export function sourceRouteOf(name: string, steps: readonly FlightStep[], plans: readonly Pick<FlightPlan, "name">[]): FlightPlan {
  return {
    ...blankPlan(),
    name: freeRouteName(name, plans),
    description: "Made for " + name + ".",
    steps: steps.map((s) => ({ ...s, config: { ...s.config } })),
  };
}

/** Save the source's own copy, pick it for the source, and open it in the
 * editor. Resolves to the new route's id ("" when it could not be saved). */
export async function duplicateForSource(
  name: string,
  steps: readonly FlightStep[],
  plans: readonly Pick<FlightPlan, "name">[],
  pick: (planId: string) => void,
  open: (planId: string) => void
): Promise<string> {
  if (!steps.length) {
    toast("This source runs no stops yet: pick a route first.", { error: true });
    return "";
  }
  const res = await savePlanResult(sourceRouteOf(name, steps, plans));
  if (!res.plan) {
    toast(res.detail || "The route could not be saved.", { error: true });
    return "";
  }
  pick(res.plan.id);
  open(res.plan.id);
  toast("Made “" + res.plan.name + "” for this source. Change it here; only this source uses it.");
  return res.plan.id;
}
