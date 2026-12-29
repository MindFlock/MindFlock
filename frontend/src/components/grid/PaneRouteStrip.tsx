/** The tile's route slot (SPEC §5.4, §7.4, §7.5): PaneStatus's `route`.
 *
 *   inline  folded into the status row's right end while there is no card:
 *           the route chip `Ship it ▾`, the strip-size segments, "Step 2 of
 *           5" (the status sentence already says what the stop does)
 *   strip   its own 22 px row under a compact card: the chip, the segments,
 *           "Step 2 of 5 · Run the tests" (no running time, never buttons:
 *           the card above holds them)
 *
 * Not on a route: no strip; hovering the status line shows a quiet "Put on a
 * route ▾" at its right end. A session on one of the four lane routes
 * (Commit · Push · Open a PR · Merge when green) shows that route's chip.
 *
 * The chip opens the switch menu (ui/Menu): Just the agent 0, the starred
 * routes 1, 2, 3… (the picker's rows and digits, RoutePicker
 * `routePickerItems`), the current one checked "on it now · stop 3 of 5",
 * More routes… (every other saved route, with search), Start at… (a route's
 * stops), and one line "Keeps the 4 done stops · undo for 10 s". Picking
 * switches at once (POST /api/flights/switch: the route stops where it is and
 * the new one starts after the agent stop); the toast offers Undo for 10 s,
 * which flies the old route again at the same stop. Two clicks.
 *
 * The tile's ⋯ › Route items reach the same menu: `openRouteSwitch(title)`
 * opens it on the chip that is on screen for that session, and
 * `editRouteOf(flightId)` opens the route's editor on the Routes page. */

import { useCallback, useEffect, useId, useMemo, useRef, useState, type RefObject } from "react";
import { ApiError, api } from "../../api/client";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { ROUTE_LABEL, laneOfRoute, normalizeLane, routeOfLane, type Lane } from "../../lib/autopilot";
import { errorPop } from "../../lib/errorPop";
import { isLive, isShown, type Flight, type FlightPlan, type FlightRow, type StepKindDef } from "../../lib/flights";
import { refreshFlights } from "../../lib/flightsApi";
import { routeLineOf, routeLineOfPlan, type RouteLine } from "../../lib/routeLine";
import { retractToast, toast } from "../../lib/toast";
import { queryClient, refreshInstances, useFlightKinds, useFlightPlans, useFlights } from "../../state/queries";
import { JUST_THE_AGENT, JUST_THE_AGENT_DOES, JUST_THE_AGENT_LABEL, routePickerItems } from "../routes/RoutePicker";
import { ProgressLine } from "../routes/ProgressLine";
import { openRoutes } from "../routes/RoutesPage";
import { chipClass } from "../ui/Chip";
import { Menu, type MenuEntry, type MenuItem } from "../ui/Menu";
import { PickerList } from "../ui/Picker";
import { btnClass } from "../ui/Button";
import type { RouteSize } from "./PaneStatus";
import "./paneRouteStrip.css";

/** How long a switch can be undone (the toast's Undo). */
export const UNDO_MS = 10_000;

export type RouteStripInst = Pick<Instance, "title" | "flight" | "lane">;

/** The undo body the server answers a switch with. */
export type SwitchUndo = { title: string; back_to: string; lane: string };
export type SwitchAnswer = { flight: Flight | null; from: string; kept: number; route: string; undo: SwitchUndo | null };

// --- What the session is on ---------------------------------------------------

/** The flight row a tile draws (one in the air or built and waiting). */
export function shownRow(inst: Pick<Instance, "flight">): FlightRow | null {
  const row = (inst.flight as FlightRow | null | undefined) || null;
  return row && isShown(row) ? row : null;
}

/** The lane route the session's own record carries, "" for none (a copy
 * window shows its owner's lane but is not on it). */
export function laneRouteOf(inst: Pick<Instance, "title" | "lane">): Lane | "" {
  const lane = normalizeLane(inst.lane?.target || "");
  if (!lane || lane === "leave") return "";
  if (inst.lane?.owner && inst.lane.owner !== inst.title) return "";
  return lane;
}

/** Whether PaneRouteStrip draws anything at `size`: a strip only on a route
 * or a lane; inline also offers Put on a route. PaneStatus draws the strip's
 * band only when this says so: a session on no route under a card had an
 * empty 22 px band. Pure. */
export function routeStripShown(inst: RouteStripInst, size: RouteSize): boolean {
  return size === "inline" || !!shownRow(inst) || !!laneRouteOf(inst);
}

/** Whether a session is on a route now, by Running by itself's rule: one of
 * its routes is live, or a short route (Commit, Push, Open a PR, Merge) has
 * not reached its end. Pure. */
export function onRouteNow(i: Pick<Instance, "title" | "flight" | "lane" | "autopilot">): boolean {
  if (i.flight && isLive(i.flight)) return true;
  return !!laneRouteOf(i) && i.autopilot?.state !== "done";
}

/** "Keeps the 4 done stops · undo for 10 s" — the switch menu's one line. */
export function switchHint(done: number, onRoute: boolean): string {
  const undo = "undo for " + UNDO_MS / 1000 + " s";
  if (!onRoute) return "Starts after the agent's stop · " + undo;
  if (!done) return "Nothing is done yet · " + undo;
  return "Keeps the " + done + " done stop" + (done === 1 ? "" : "s") + " · " + undo;
}

/** The done stops on a line (a group counts once, as the line draws it). */
export function doneStops(line: RouteLine | null): number {
  return line ? line.stops.filter((s) => s.tone === "done").length : 0;
}

/** "on it now · stop 3 of 5". */
export function onItNow(line: RouteLine | null): string {
  if (!line || !line.stops.length) return "on it now";
  const n = line.stops.length;
  const at = line.current >= 0 ? line.current + 1 : line.state === "done" ? n : 1;
  return "on it now · stop " + at + " of " + n;
}

/** The toast after a switch. `waits`: the new route was built ready for ▶
 * Run ("Picked routes wait for Run" is on), so it has not started. */
export function switchedText(title: string, to: string, from: string, waits = false): string {
  if (to === JUST_THE_AGENT_LABEL) return from ? "Took " + title + " off " + from : title + " is on Just the agent";
  if (waits) return title + " is on " + to + ": it waits for you to press Run";
  return title + " started " + to;
}

/** The toast at the click, before the server answers. */
export function switchingText(title: string, to: string, from: string): string {
  if (to === JUST_THE_AGENT_LABEL) return from ? "Taking " + title + " off " + from + "…" : "Putting " + title + " on Just the agent…";
  return "Putting " + title + " on " + to + "…";
}

// --- Switching ------------------------------------------------------------------

function refusal(err: unknown): string {
  if (err instanceof ApiError) {
    const b = (err as ApiError & { body?: { detail?: string; error?: string } }).body;
    if (b && typeof b === "object") return String(b.detail || b.error || err.message);
  }
  return err instanceof Error ? err.message : String(err);
}

async function postSwitch(body: Record<string, unknown>): Promise<SwitchAnswer | null> {
  try {
    return await api<SwitchAnswer>("/api/flights/switch", { json: body });
  } catch (err) {
    errorPop("Switching the route failed", refusal(err));
    return null;
  } finally {
    void refreshFlights();
    void refreshInstances();
  }
}

/** Switch `title` to `planId` (a saved route, a lane route or Just the
 * agent), optionally at `startAt`; the toast offers Undo for 10 s. */
export async function switchRoute(title: string, planId: string, opts: { startAt?: string; to: string; from: string }): Promise<SwitchAnswer | null> {
  // Said at the click (judge 3, D8: no confirmation, so it looked failed);
  // the answer replaces it in place, with its Undo.
  const id = "route-switch:" + title;
  const asked = switchingText(title, opts.to, opts.from);
  toast(asked, { id, icon: "st-waiting" });
  const d = await postSwitch({ title, plan_id: planId, ...(opts.startAt ? { start_at: opts.startAt } : {}) });
  if (!d) {
    retractToast(asked);
    return null;
  }
  const undo = d.undo;
  toast(switchedText(title, opts.to, opts.from, d.flight?.state === "ready"), {
    id,
    duration: UNDO_MS,
    action: undo
      ? {
          label: "Undo",
          ariaLabel: "Undo: put " + title + (opts.from ? " back on " + opts.from : " back on no route"),
          onClick: () => void undoSwitch(undo, opts.from || "", opts.to),
        }
      : undefined,
  });
  return d;
}

/** Undo a switch: the old route flies again at the same stop (or the
 * session goes back to no route). */
export async function undoSwitch(undo: SwitchUndo, from: string, to: string): Promise<SwitchAnswer | null> {
  const d = await postSwitch({ ...undo });
  if (d) toast(from ? undo.title + " is back on " + from : "Took " + undo.title + " off " + to);
  return d;
}

/** ⋯ › Route › Edit "Ship it"…: the route's editor on the Routes page;
 * `fallback` (the Route tab) for a route that is not a saved one. */
export async function editRouteOf(flightId: string, fallback: () => void): Promise<void> {
  const cached = (queryClient.getQueryData<Flight[] | null>(["flights"]) || []).find((f) => f.id === flightId);
  let planId = cached?.plan_id || "";
  if (!cached) {
    try {
      planId = (await api<{ flight?: Flight }>("/api/flights/" + encodeURIComponent(flightId)))?.flight?.plan_id || "";
    } catch {
      planId = "";
    }
  }
  // Only a saved route this session is on opens Saved; with the list not
  // read yet, read it first (Saved with an unknown id showed its first
  // route instead: first-time judge, finding 3).
  let plans = queryClient.getQueryData<FlightPlan[] | null>(["flight-plans"]);
  if (!plans && planId) {
    try {
      plans = (await api<{ plans?: FlightPlan[] }>("/api/flights/plans"))?.plans || [];
    } catch {
      plans = null;
    }
  }
  if (planId && plans && plans.some((p) => p.id === planId)) openRoutes("saved", { id: planId });
  else fallback();
}

// --- ⋯ › Route: open the menu on the chip on screen ------------------------------

const OPEN_EVENT = "mf-route-switch";

/** Open the switch menu on `title`'s tile. False when no chip or "Put on a
 * route" is on screen for it (the caller falls back to the Route tab). */
export function openRouteSwitch(title: string): boolean {
  if (typeof window === "undefined") return false;
  const ev = new CustomEvent(OPEN_EVENT, { detail: { title }, cancelable: true });
  return !window.dispatchEvent(ev);
}

function useOpenRequests(title: string, open: () => void) {
  useEffect(() => {
    const on = (e: Event) => {
      if ((e as CustomEvent<{ title: string }>).detail?.title !== title) return;
      e.preventDefault();
      // After the ⋯ menu has closed and handed focus back to its button.
      setTimeout(open, 0);
    };
    window.addEventListener(OPEN_EVENT, on);
    return () => window.removeEventListener(OPEN_EVENT, on);
  }, [title, open]);
}

// --- The switch menu -----------------------------------------------------------

type Current = { id: string; name: string; line: RouteLine | null };

export type SwitchMenuProps = {
  title: string;
  current: Current | null;
  plans: readonly FlightPlan[] | null | undefined;
  kinds?: readonly StepKindDef[] | null;
  anchor: { ref: RefObject<HTMLElement | null> };
  onClose(): void;
  /** For tests: what a pick does (default: switch on the server). */
  onPick?(id: string, startAt?: string): void;
};

/** The id the menu checks: the route's own, else (only the row's brief is
 * loaded) the saved route of that name, else a key of its own (a route drawn
 * by hand is checked, never offered); Just the agent off a route. */
export function currentId(current: Current | null, plans: readonly FlightPlan[] | null | undefined): string {
  if (!current) return JUST_THE_AGENT;
  if (current.id) return current.id;
  return (plans ?? []).find((x) => x.name === current.name)?.id || "current:" + current.name;
}

/** The switch menu's rows, a pure function for tests. */
export function switchEntries(p: Pick<SwitchMenuProps, "current" | "plans" | "kinds">, pick: (id: string, startAt?: string) => void, openMore: () => void): MenuEntry[] {
  const { chips, more } = routePickerItems(p.plans, p.kinds);
  const cur = currentId(p.current, p.plans);
  const now = onItNow(p.current?.line || null);
  const row = (id: string, label: string, detail: string | undefined, digit?: number, sub?: string): MenuItem => {
    const on = id === cur;
    return {
      id: "route-" + id,
      label,
      sub,
      icon: id === JUST_THE_AGENT ? "stop-agent" : "route",
      checked: on ? true : undefined,
      detail: on ? (id === JUST_THE_AGENT ? "now" : now) : detail,
      shortcut: digit !== undefined && !on ? String(digit) : undefined,
      onSelect: on ? undefined : () => pick(id),
    };
  };
  // Just the agent needs no words beside it (its long detail cut its name).
  // Each row says what it does under its name, so its digit (the key that
  // picks it) is never a bare number beside a name (first-time judge,
  // finding 8: "Just the agent 0").
  const out: MenuEntry[] = chips.map((c) => row(c.id, c.label, c.id === JUST_THE_AGENT ? undefined : c.detail, c.digit, c.id === JUST_THE_AGENT ? JUST_THE_AGENT_DOES : c.sub));
  if (cur !== JUST_THE_AGENT && !chips.some((c) => c.id === cur)) out.push(row(cur, p.current?.name || cur, undefined));
  const rest = more.filter((m) => m.id !== cur);
  if (rest.length) out.push({ id: "route-more", label: "More routes…", detail: rest.length + " more", onSelect: openMore, keepOpen: true });
  const startable = (p.plans ?? []).filter((x) => !x.lane && (x.starred || x.id === cur));
  if (startable.length) {
    out.push({ kind: "group" });
    out.push({
      id: "route-start-at",
      label: "Start at…",
      icon: "play",
      submenu: startable.map((plan) => ({
        id: "start-at-" + plan.id,
        label: plan.name,
        submenu: routeLineOfPlan(plan, p.kinds).stops.map((s, i) => ({
          id: "start-at-" + plan.id + "-" + s.stepId,
          label: i + 1 + ". " + s.title,
          icon: s.glyph,
          onSelect: () => pick(plan.id, s.stepId),
        })),
      })),
    });
  }
  return out;
}

export function SwitchMenu(props: SwitchMenuProps) {
  const { title, current, plans, kinds, anchor, onClose } = props;
  const [more, setMore] = useState(false);
  const menuId = useId();
  const names = useMemo(() => new Map((plans ?? []).map((p) => [p.id, p.name])), [plans]);
  const pick = useCallback(
    (id: string, startAt?: string) => {
      onClose();
      if (props.onPick) return props.onPick(id, startAt);
      const lane = laneOfRoute(id);
      const to = id === JUST_THE_AGENT ? JUST_THE_AGENT_LABEL : names.get(id) || (lane ? ROUTE_LABEL[lane] : id);
      void switchRoute(title, id, { startAt, to, from: current?.name || "" });
    },
    [onClose, props, names, title, current]
  );
  const entries = useMemo(() => switchEntries({ current, plans, kinds }, pick, () => setMore(true)), [current, plans, kinds, pick]);
  const { chips, more: rest } = useMemo(() => routePickerItems(plans, kinds), [plans, kinds]);
  const cur = currentId(current, plans);

  // Digits pick while the menu has focus, as on the picker's chips (C22).
  useEffect(() => {
    if (more) return;
    const on = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || !/^[0-9]$/.test(e.key)) return;
      const host = document.getElementById(menuId);
      if (!host || !host.contains(document.activeElement)) return;
      const hit = chips.find((c) => c.digit === Number(e.key));
      if (!hit || hit.id === cur || hit.disabled) return;
      e.preventDefault();
      e.stopPropagation();
      pick(hit.id);
    };
    document.addEventListener("keydown", on, true);
    return () => document.removeEventListener("keydown", on, true);
  }, [more, menuId, chips, cur, pick]);

  if (more)
    return (
      <PickerList
        label="More routes"
        items={rest.filter((m) => m.id !== cur)}
        onPick={(id) => pick(id)}
        onClose={onClose}
        anchor={anchor}
        searchPlaceholder="Find a route…"
      />
    );
  return (
    <Menu
      id={menuId}
      label={current ? "Switch route" : "Put it on a route"}
      head={{ icon: "route", title: current ? "Switch route" : "Put it on a route", sub: switchHint(doneStops(current?.line || null), !!current && current.id !== JUST_THE_AGENT) }}
      entries={entries}
      anchor={anchor}
      onClose={onClose}
      width={320}
      className="prs-menu"
    />
  );
}

// --- The chip and the slot --------------------------------------------------------

function useSwitchMenu(title: string) {
  const [open, setOpen] = useState(false);
  const show = useCallback(() => setOpen(true), []);
  useOpenRequests(title, show);
  return { open, setOpen };
}

/** The route chip `Ship it ▾` and its switch menu. */
export function RouteChip({ title, current }: { title: string; current: Current }) {
  const ref = useRef<HTMLButtonElement>(null);
  const { open, setOpen } = useSwitchMenu(title);
  const plans = useFlightPlans(open).data;
  const kinds = useFlightKinds(open).data;
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={chipClass() + " prs-chip"}
        title="Switch route"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        data-route={current.id}
      >
        <Icon name="route" size={12} />
        <span className="ui-chip-label">{current.name}</span>
        <Icon name="chev-d" size={12} />
      </button>
      {open && <SwitchMenu title={title} current={current} plans={plans} kinds={kinds} anchor={{ ref }} onClose={() => setOpen(false)} />}
    </>
  );
}

/** "Put on a route ▾": quiet, shown while the status line is hovered. */
export function PutOnRoute({ title }: { title: string }) {
  const ref = useRef<HTMLButtonElement>(null);
  const { open, setOpen } = useSwitchMenu(title);
  const plans = useFlightPlans(open).data;
  const kinds = useFlightKinds(open).data;
  return (
    <>
      <button
        ref={ref}
        type="button"
        className={btnClass("quiet", "sm") + " prs-put" + (open ? " is-open" : "")}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        Put on a route
        <Icon name="chev-d" size={12} />
      </button>
      {open && <SwitchMenu title={title} current={null} plans={plans} kinds={kinds} anchor={{ ref }} onClose={() => setOpen(false)} />}
    </>
  );
}

/** PaneStatus's `route` slot for one session, at `size`. */
export function PaneRouteStrip({ inst, size }: { inst: RouteStripInst; size: RouteSize }) {
  const row = shownRow(inst);
  const flights = useFlights(!!row).data;
  const kinds = useFlightKinds(!!row).data;
  const flight = (row && flights?.find((f) => f.id === row.id)) || null;
  const line = useMemo(() => (flight ? routeLineOf({ flight, kinds }) : row ? routeLineOf({ row }) : null), [flight, row, kinds]);
  if (row) {
    const current: Current = { id: flight?.plan_id || "", name: flight?.plan_name || row.plan_name, line };
    return (
      <ProgressLine
        size="strip"
        flight={flight}
        row={flight ? null : row}
        kinds={kinds || null}
        brief={size === "inline"}
        className={"prs prs-" + size}
        chip={<RouteChip title={inst.title} current={current} />}
      />
    );
  }
  const lane = laneRouteOf(inst);
  if (lane)
    return (
      <span className={"prs prs-" + size + " prs-lane"}>
        <RouteChip title={inst.title} current={{ id: routeOfLane(lane), name: ROUTE_LABEL[lane], line: null }} />
      </span>
    );
  if (size !== "inline") return null;
  return <PutOnRoute title={inst.title} />;
}

/** The chip a tile alone on screen leads its full line with. */
export function PaneRouteChip({ inst }: { inst: RouteStripInst }) {
  const row = shownRow(inst);
  const flights = useFlights(!!row).data;
  const kinds = useFlightKinds(!!row).data;
  const flight = (row && flights?.find((f) => f.id === row.id)) || null;
  const line = useMemo(() => (flight ? routeLineOf({ flight, kinds }) : row ? routeLineOf({ row }) : null), [flight, row, kinds]);
  if (!row) return null;
  return <RouteChip title={inst.title} current={{ id: flight?.plan_id || "", name: flight?.plan_name || row.plan_name, line }} />;
}
