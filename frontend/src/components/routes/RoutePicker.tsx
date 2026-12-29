/** `<RoutePicker>`: THE route picker (SPEC §7.3), one component in every
 * place work starts or runs: New, Incoming (a source's route and each
 * item's Start ▾), Your list › Ideas, Incoming › Scheduled, the tile's route
 * chip, the selection bar, the top box, first run. Every place reads the
 * same saved routes the same way, so the chips and their numbers are the
 * same everywhere.
 *
 *   chips    Just the agent (0), then your starred routes in their order
 *            (1, 2, 3…; a plan's `starred` + `order`, set on the Routes
 *            page), then More ▾: every other saved route, with search, and
 *            "New route…". With no starred route, Just the agent carries
 *            no digit (a lone "0" read as stray). More lists Your routes
 *            first, then Ready-made (the built-in ones), under those headings (newcomer judge
 *            4, finding 10)
 *   digits   while the chips have focus or More is open, a digit picks
 *            (ui/ChipPicker; no Alt keys, C22)
 *   preview  one line under the chips: the route's stop glyphs and ONE
 *            sentence on when it will need you ("5 stops · asks you once,
 *            at green CI"; the sentence is the server's `needs_you`)
 *
 * It is ui/ChipPicker with the routes filled in. `RoutePicker` reads the
 * routes itself (GET /api/flights/plans); `RoutePickerView` takes them, for
 * a place that already holds them and for tests. `routePickerItems` and
 * `routePreview` are the same data for a place that draws rows instead of
 * chips (the tile's switch popover).
 *
 *   <RoutePicker value={route} onChange={setRoute} onNewRoute={openEditor} />
 *
 * The value is a saved route's id, or `JUST_THE_AGENT`. */
import { useMemo } from "react";
import { Icon, type IconName } from "../../icons";
import { ChipPicker } from "../ui/ChipPicker";
import type { PickerItem } from "../ui/Picker";
import type { FlightPlan, StepKindDef } from "../../lib/flights";
import { routeLineOfPlan } from "../../lib/routeLine";
import { routeDoes } from "../../lib/routeDoes";
import { useFlightKinds, useFlightPlans } from "../../state/queries";
import "./routePicker.css";

/** The first chip: the agent works and nothing runs after it. */
export const JUST_THE_AGENT = "none";
export const JUST_THE_AGENT_LABEL = "Just the agent";
/** More's two headings, the Routes page's own words. */
export const YOUR_ROUTES = "Your routes";
export const OTHER_ROUTES = "Ready-made";
/** What Just the agent does, said like a route's "What it does". */
export const JUST_THE_AGENT_DOES = "The agent works; nothing runs after it.";
/** At most this many starred routes are chips: they take the digits 1–9
 * (backend flights.MAX_STARRED). */
export const MAX_CHIPS = 9;

/** The starred routes in picker order: `order`, then name. */
export function starredRoutes(plans: readonly FlightPlan[] | null | undefined): FlightPlan[] {
  return (plans ?? [])
    .filter((p) => p.starred)
    .sort((a, b) => (a.order || MAX_CHIPS + 1) - (b.order || MAX_CHIPS + 1) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id))
    .slice(0, MAX_CHIPS);
}

/** "5 stops", "1 stop": the route's stops as its line draws them (a group
 * is one stop). */
export function stopCount(n: number): string {
  return n + (n === 1 ? " stop" : " stops");
}

export type RouteItems = {
  /** Just the agent, then the starred routes, each with its digit. */
  chips: PickerItem[];
  /** Every other saved route, in the server's order (built-ins first). */
  more: PickerItem[];
};

/** The picker's items. The digits are fixed here (0 for Just the agent, 1, 2,
 * 3… for the starred routes in order), so rows drawn from these carry the
 * same numbers as the chips. */
export function routePickerItems(
  plans: readonly FlightPlan[] | null | undefined,
  kinds?: readonly StepKindDef[] | null,
  why?: (id: string) => string
): RouteItems {
  const starred = starredRoutes(plans);
  const inChips = new Set(starred.map((p) => p.id));
  const stops = (p: FlightPlan) => stopCount(routeLineOfPlan(p, kinds).stops.length);
  // A route this place can't start now stays in its place (same chips, same
  // digits everywhere), greyed, saying why.
  const off = (id: string) => (why ? why(id) || undefined : undefined);
  const chips: PickerItem[] = [
    { id: JUST_THE_AGENT, label: JUST_THE_AGENT_LABEL, ...(starred.length ? { digit: 0 } : {}), detail: "Nothing runs after the agent", disabled: off(JUST_THE_AGENT) },
    ...starred.map((p, i) => ({ id: p.id, label: p.name, digit: i + 1, detail: stops(p), sub: routeDoes(p), keywords: [p.id], disabled: off(p.id) })),
  ];
  const rest = (plans ?? []).filter((p) => !inChips.has(p.id));
  // Your own routes first, then the built-in ones; headed only when both
  // are there.
  const mine = rest.filter((p) => !p.builtin);
  const theirs = rest.filter((p) => p.builtin);
  const headed = mine.length > 0 && theirs.length > 0;
  const more: PickerItem[] = [...mine, ...theirs]
    // Under each name, what the route does ("Pull request", "Bot PR" and
    // "Open a PR" read the same as names: first-time judge, finding 8).
    .map((p) => ({
      id: p.id,
      label: p.name,
      icon: "route" as IconName,
      detail: stops(p),
      sub: routeDoes(p),
      keywords: [p.id],
      disabled: off(p.id),
      ...(headed ? { group: p.builtin ? OTHER_ROUTES : YOUR_ROUTES } : {}),
    }));
  return { chips, more };
}

export type RoutePreview = {
  /** The stops' glyphs, in order. */
  glyphs: { glyph: IconName; title: string }[];
  /** "5 stops · asks you once, at green CI". */
  text: string;
};

/** The line under the chips for `value`; null for a route not (yet) known. */
export function routePreview(value: string | null | undefined, plans: readonly FlightPlan[] | null | undefined, kinds?: readonly StepKindDef[] | null): RoutePreview | null {
  if (!value || value === JUST_THE_AGENT) {
    return { glyphs: [{ glyph: "stop-agent", title: "The agent works" }], text: stopCount(1) + " · the agent works and stops; nothing ships" };
  }
  const plan = (plans ?? []).find((p) => p.id === value);
  if (!plan) return null;
  const line = routeLineOfPlan(plan, kinds);
  const words = (plan.needs_you ?? "").trim();
  return {
    glyphs: line.stops.map((s) => ({ glyph: s.glyph, title: s.title })),
    text: stopCount(line.stops.length) + (words ? " · " + words : ""),
  };
}

export type RoutePickerViewProps = {
  value: string | null;
  onChange(id: string): void;
  plans: readonly FlightPlan[] | null | undefined;
  kinds?: readonly StepKindDef[] | null;
  /** The group's name (default "Route"). */
  label?: string;
  /** "New route…" at the foot of More; left out, it is not offered. */
  onNewRoute?(): void;
  /** Why a route can't be picked here ("" = it can): it stays in its
   * place, greyed, with the reason as its detail. */
  why?(id: string): string;
  /** Leave the preview line out (a row too narrow for it). */
  noPreview?: boolean;
  disabled?: boolean;
  className?: string;
};

export function RoutePickerView(props: RoutePickerViewProps) {
  const { value, onChange, plans, kinds, onNewRoute, disabled, why } = props;
  const items = useMemo(() => routePickerItems(plans, kinds, why), [plans, kinds, why]);
  const preview = useMemo(() => (props.noPreview ? null : routePreview(value, plans, kinds)), [props.noPreview, value, plans, kinds]);
  return (
    <ChipPicker
      label={props.label ?? "Route"}
      className={"rpick" + (props.className ? " " + props.className : "")}
      chips={items.chips}
      numbered={items.chips.length > 1}
      more={items.more}
      footer={onNewRoute ? { label: "New route…", icon: "plus", onSelect: onNewRoute } : undefined}
      value={value}
      onChange={onChange}
      searchPlaceholder="Find a route…"
      disabled={disabled}
      preview={
        preview ? (
          <>
            <span className="rpick-glyphs" role="img" aria-label={preview.glyphs.map((g) => g.title).join(", ")}>
              {preview.glyphs.map((g, i) => (
                <Icon key={i} name={g.glyph} size={14} />
              ))}
            </span>
            <span className="rpick-when">{preview.text}</span>
          </>
        ) : null
      }
    />
  );
}

export type RoutePickerProps = Omit<RoutePickerViewProps, "plans" | "kinds">;

/** The route picker on the saved routes (GET /api/flights/plans). */
export function RoutePicker(props: RoutePickerProps) {
  const plans = useFlightPlans();
  const kinds = useFlightKinds();
  return <RoutePickerView {...props} plans={plans.data} kinds={kinds.data} />;
}
