/** Moving on a route that runs on another of your devices, from here: the
 * Decisions card (lib/decisionsRun), the To-do/List row (todo/TodoRow) and
 * the Waiting row (outbox/WaitingRow) all go through `remoteRouteAct`.
 * The device's server resolves the session's own route and its current
 * stop (core/session_route.py) — no flight or stop id crosses as an
 * address; the stop the person saw rides along as a guard. */

import { ApiError } from "../api/client";
import { errorPop } from "./errorPop";
import { toast } from "./toast";
import { windowName } from "./windowName";
import { refreshInstances } from "../state/queries";
import { routeAction, routeActionError, type RouteVerb } from "./unattended";

/** Move on a route that runs on another of your devices (the card's
 * `device`): POST /api/instances/<device>::<title>/route/<verb> with the stop
 * the card saw. Every outcome says something: the device's answer lands in
 * the rows first (the proxy re-reads them), a stop that moved on refreshes
 * the card, and an unreachable or older device is said in words. */
export async function remoteRouteAct(card: { title: string; device: string; flight?: { step_id: string } }, verb: RouteVerb): Promise<boolean> {
  const name = windowName(card.title);
  try {
    await routeAction(card.title, verb, card.flight?.step_id || "");
    toast(remoteDoneWords(verb, name));
    return true;
  } catch (err) {
    const body = err instanceof ApiError && err.body && typeof err.body === "object" ? (err.body as { error?: string; detail?: string }) : {};
    if (err instanceof ApiError && err.status === 409 && body.error === "moved_on") {
      toast(body.detail || "That stop has moved on — showing where the route is now");
      return false;
    }
    errorPop("Couldn't move " + (name || "the route") + " on", routeActionError(err, card.device));
    return false;
  } finally {
    void refreshInstances();
  }
}

/** The toast after a route moved on on another device. */
export function remoteDoneWords(verb: RouteVerb, name: string): string {
  const who = name || "the route";
  if (verb === "retry") return "Retrying the stop on " + who;
  if (verb === "done") return "Marked done on " + who;
  if (verb === "resume") return "Carrying on with " + who;
  return "Skipped the stop on " + who;
}
