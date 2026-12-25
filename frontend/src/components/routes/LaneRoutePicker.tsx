/** `<LaneRoutePicker>`: THE route picker (`RoutePicker`, SPEC §7.3) where
 * the choice is carried out as a lane — New's form and its list, which hand
 * the server a `lane` (POST /api/instances, POST /api/runs).
 *
 * "Goes as far as" is four one-stop built-in routes (OD-24): Commit · Push ·
 * Open a PR · Merge when green, with Just the agent as chip 0. Those five
 * are picked here and come back as the rung they are; every other saved
 * route stays in its place (same chips, same digits as everywhere else),
 * greyed, saying why, until New can start any route (T-052: POST
 * /api/instances takes a `plan`).
 *
 *   <LaneRoutePicker id="new-lane" value={draft.lane} onChange={draft.setLane}
 *     disabledReason={{ pr: "needs GitHub" }} /> */

import { useCallback, useMemo } from "react";
import type { FlightPlan } from "../../lib/flights";
import { laneOfRoute, routeOfLane, type Lane } from "../../lib/autopilot";
import { useFlightKinds, useFlightPlans } from "../../state/queries";
import { RoutePickerView } from "./RoutePicker";

/** Why a route that is not a lane can't be picked where a lane is sent. */
export const NOT_FROM_HERE = "Start it on the session once it is made (its Route tab)";

/** The saved routes with the four lane routes first (More's order here),
 * everything else in the server's order. */
export function lanesFirst(plans: readonly FlightPlan[] | null | undefined): FlightPlan[] {
  const all = [...(plans ?? [])];
  return [...all.filter((p) => p.lane), ...all.filter((p) => !p.lane)];
}

/** Why `id` can't be picked: a lane this place refuses (its own reason), a
 * rung this place does not offer, or a route that is not a lane. */
export function laneRouteWhy(
  id: string,
  offered: readonly Lane[] | undefined,
  disabledReason: Partial<Record<Lane, string>> | undefined
): string {
  const lane = laneOfRoute(id);
  if (!lane) return NOT_FROM_HERE;
  if (offered && !offered.includes(lane)) return "Not offered here";
  return disabledReason?.[lane] || "";
}

export function LaneRoutePicker({
  id,
  label = "Route",
  value,
  onChange,
  lanes,
  disabledReason,
  noPreview,
}: {
  id?: string;
  /** The group's name (default "Route"). */
  label?: string;
  value: Lane;
  onChange(lane: Lane): void;
  /** The rungs this place offers (default: all five). */
  lanes?: readonly Lane[];
  /** Why a rung can't be chosen here (shown on it, greyed). */
  disabledReason?: Partial<Record<Lane, string>>;
  noPreview?: boolean;
}) {
  const plans = useFlightPlans();
  const kinds = useFlightKinds();
  const ordered = useMemo(() => lanesFirst(plans.data), [plans.data]);
  const why = useCallback((rid: string) => laneRouteWhy(rid, lanes, disabledReason), [lanes, disabledReason]);
  return (
    <div id={id} className="lane-route-picker">
      <RoutePickerView
        label={label}
        value={routeOfLane(value)}
        onChange={(rid) => {
          const lane = laneOfRoute(rid);
          if (lane && !why(rid)) onChange(lane);
        }}
        plans={ordered}
        kinds={kinds.data}
        why={why}
        noPreview={noPreview}
      />
    </div>
  );
}
