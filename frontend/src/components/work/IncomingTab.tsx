/** Incoming, a view of its own (SPEC §8.4.2, T-053): the first step of the
 * loop Incoming › Routes › Needs you. Work that arrives or starts by itself.
 *
 * Where it lives: the lower bar's Incoming tab (`#intake-btn`, Alt+I) opens
 * it; it is drawn as a page under the two top bars, over the view you came
 * from (the same frame as Settings, SPEC §9.1), so Esc, the Incoming tab
 * again or another view's tab put you back where you were. In the store it
 * is still `openDialog === "intake"` and `dialogTarget` its place, so every
 * old link (`openDialogFor("intake", "tickets:jira")`, `#incoming/prs`,
 * `#intake/…`) lands on it unchanged.
 *
 * The shell is small on purpose (T-054 builds beside it):
 *
 *   INCOMING_TABS     the view's tabs, drawn in the lower bar's middle:
 *                     Arrived · 4 and Scheduled · 2 (`#incoming`,
 *                     `#incoming/scheduled`); a tab is a key, a label, a
 *                     target and a count hook.
 *   IncomingPage      the page frame; Arrived is ../intake/IntakeDialog (the
 *                     Intake window's content, now the page's body), Scheduled
 *                     is ./ScheduledTab (T-055).
 *   IncomingHead      the page's title row: "Incoming", its pill, one line.
 *
 * And the pieces the rows and source headings share (TicketsTab uses them):
 * the source route chip ("New stories take [Ticket to merge ▾]"), Start ▾'s
 * menu (a route for this ticket only · Save as an idea in Your list · Skip),
 * the Auto-start switch on a ticket source's heading, and the skipped list. */

import { useState, useSyncExternalStore } from "react";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { laneOfRoute, routeOfLane } from "../../lib/autopilot";
import { errorPop } from "../../lib/errorPop";
import { sourceReach, type FlightPlan, type StepKindDef } from "../../lib/flights";
import { toast } from "../../lib/toast";
import { useFlightKinds, useFlightPlans, useMindflockStatus } from "../../state/queries";
import { pageShown, useUi } from "../../state/store";
import { FOLD, registerBarItem, type BarItemProps } from "../bars/registry";
import { embeddedGuard } from "../flights/embedGuard";
import { flipTickets } from "../intake/AutoStartSwitches";
import { IntakeDialog, useArrivedCount } from "../intake/IntakeDialog";
import { useScheduledTemplates, scheduledRows, timedRouteCount } from "../intake/ScheduledTemplates";
import { Modal } from "../Modal";
import { ScheduledFailedMark, ScheduledTab } from "./ScheduledTab";
import { JUST_THE_AGENT, routePickerItems } from "../routes/RoutePicker";
import { chipClass } from "../ui/Chip";
import { Menu, useMenuTrigger, type MenuEntry, type MenuItem } from "../ui/Menu";
import { Switch } from "../ui/Switch";
import { Tooltip } from "../ui/Tooltip";
import type { PickerItem } from "../ui/Picker";
import "./incomingTab.css";

// ---- where Incoming is ---------------------------------------------------------

export type IncomingTabKey = "arrived" | "scheduled";

export type IncomingTab = {
  key: IncomingTabKey;
  /** The lower-bar button's id. */
  id: string;
  label: string;
  /** The store's `dialogTarget` for it (null: Arrived, where it last was). */
  target: string | null;
  tip: string;
};

/** The view's tabs, in the lower bar's middle (SPEC §8.4.2). */
export const INCOMING_TABS: readonly IncomingTab[] = [
  { key: "arrived", id: "lb-arrived", label: "Arrived", target: null, tip: "Tickets, pull requests and issues that arrived by themselves" },
  { key: "scheduled", id: "lb-scheduled", label: "Scheduled", target: "scheduled", tip: "Everything on a timer: its next run and its last result" },
];

/** The tab a target names: "scheduled" is Scheduled; anything else (a tab
 * of Arrived, a source after a colon, nothing) is Arrived. */
export function incomingTabOf(target: string | null | undefined): IncomingTabKey {
  const t = (target || "").trim();
  return t === "scheduled" || t.startsWith("scheduled:") ? "scheduled" : "arrived";
}

/** Open Incoming on a tab (Alt+I: Arrived; Alt+S: Scheduled). */
export function openIncoming(tab: IncomingTabKey = "arrived") {
  useUi.getState().openDialogFor("intake", INCOMING_TABS.find((t) => t.key === tab)?.target ?? null);
}

/** "Arrived · 4": the count only when there is one (SPEC §5.1: counts hide
 * at 0, the labels stay). */
export function tabWords(label: string, n: number): string {
  return n > 0 ? label + " · " + n : label;
}

/** Incoming's place: the store's `dialogTarget` while it is on screen, its
 * own while a dialog stands over it (store pageUnder). */
function incomingTarget(s: Parameters<typeof pageShown>[0]): string | null {
  const p = pageShown(s);
  return p?.name === "intake" ? p.target : null;
}

function useScheduledCount(): number {
  const { templates, status } = useScheduledTemplates();
  // A built-in example never switched on is not on a timer (timedRouteCount).
  return scheduledRows(templates, status).length + timedRouteCount(useFlightPlans().data);
}

/** The lower bar's middle while Incoming is open: Arrived · Scheduled. */
export function IncomingTabsItem(_: BarItemProps) {
  const target = useUi(incomingTarget);
  const on = incomingTabOf(target);
  const counts: Record<IncomingTabKey, number> = { arrived: useArrivedCount(), scheduled: useScheduledCount() };
  return (
    <span className="lb-views" id="lb-incoming-tabs">
      {INCOMING_TABS.map((t) => (
        <Tooltip key={t.key} label={t.tip}>
          <button
            type="button"
            id={t.id}
            className={"mf-bar-btn" + (on === t.key ? " is-active" : "")}
            aria-current={on === t.key ? "page" : undefined}
            onClick={() => openIncoming(t.key)}
          >
            {t.label}
            {counts[t.key] > 0 && <span className="lb-n">{counts[t.key]}</span>}
            {t.key === "scheduled" && <ScheduledFailedMark />}
          </button>
        </Tooltip>
      ))}
    </span>
  );
}

registerBarItem({
  id: "lower.incoming.tabs",
  bar: "lower",
  zone: "middle",
  order: 10,
  label: "Arrived and Scheduled",
  view: "incoming",
  render: IncomingTabsItem,
  foldAs: { step: FOLD.lowerMiddle, to: "menu" },
  menuEntry: () => ({
    id: "incoming.tabs",
    label: "Incoming",
    icon: "incoming",
    submenu: INCOMING_TABS.map((t) => ({ id: "incoming.tabs." + t.key, label: t.label, onSelect: () => openIncoming(t.key) })),
  }),
});

// ---- the page ------------------------------------------------------------------

/** The page's title row: "Incoming", its pill, one line under it, and the
 * page's own buttons on the right. */
export function IncomingHead({
  pill,
  line,
  actions,
}: {
  pill?: string;
  line: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="inc-head">
      <div className="inc-head-text">
        <h1 className="inc-title" id="incoming-title">
          Incoming
          {pill ? <span className="inc-pill">{pill}</span> : null}
        </h1>
        <p className="inc-line" id="intake-lede">
          {line}
        </p>
      </div>
      {actions ? <div className="inc-head-actions">{actions}</div> : null}
    </div>
  );
}

export function IncomingPage() {
  // Open, or standing under a dialog opened over it (store pageUnder).
  const open = useUi((s) => pageShown(s)?.name === "intake");
  // A dialog stands over it: it draws under that dialog (incomingTab.css).
  const under = useUi((s) => s.openDialog !== "intake");
  const target = useUi(incomingTarget);
  const close = useUi((s) => s.closeDialog);
  if (!open) return null;
  const tab = incomingTabOf(target);
  return (
    <Modal
      id="incoming-page"
      className={"inc-page" + (under ? " is-under" : "")}
      role="region"
      // Its own name: not the title row, which carries a count ("Incoming
      // 1 scheduled"), and never the same as Settings' region.
      aria-label="Incoming"
      closeOnBackdrop={false}
      // An embedded editor with unsaved work takes Escape first.
      onEscape={() => (tab === "scheduled" ? embeddedGuard.current?.escape() === true : false)}
      onClose={close}
    >
      <div className="inc-wrap" data-incoming-tab={tab}>
        {tab === "scheduled" ? <ScheduledTab target={target} /> : <IntakeDialog target={target} />}
      </div>
    </Modal>
  );
}

// ---- a source's route: "New stories take [Ticket to merge ▾]" ---------------

/** What a source saves for a route picked on its heading (the same fields
 * the source editor's Route row writes, components/flights/PlanSelect): Just
 * the agent clears both, a lane route is its rung, any other route is the
 * plan. */
export function sourcePatchOf(id: string): { depth?: string; plan: string } {
  if (id === JUST_THE_AGENT) return { depth: "", plan: "" };
  const lane = laneOfRoute(id);
  if (lane) return { depth: lane === "leave" ? "" : lane, plan: "" };
  return { plan: id };
}

/** The route id a source's saved fields mean (for the menu's check). */
export function sourceRouteId(src: { plan?: string | null; depth?: string | null }, plans: readonly FlightPlan[] | null | undefined): string {
  const reach = sourceReach("tickets", src, plans);
  return reach.own ? reach.planId : routeOfLane(reach.rung);
}

/** A source never merges by itself (the server caps a source's depth):
 * Merge when green is for one ticket at a time. */
export const NO_SOURCE_MERGE = "A source never merges by itself: pick it for one ticket, from its Start menu";

function routeEntries(
  plans: readonly FlightPlan[] | null | undefined,
  kinds: readonly StepKindDef[] | null | undefined,
  current: string,
  pick: (id: string) => void,
  why?: (id: string) => string
): MenuEntry[] {
  const items = routePickerItems(plans, kinds, why);
  const row = (it: PickerItem): MenuItem => ({
    id: "route." + it.id,
    label: it.label,
    detail: it.detail,
    disabled: it.disabled,
    checked: it.id === current ? true : undefined,
    onSelect: () => pick(it.id),
  });
  const out: MenuEntry[] = items.chips.map(row);
  if (items.more.length) out.push({ id: "route.more", label: "More routes", submenu: items.more.map(row) });
  return out;
}

/** The heading's route menu. Pure, for the test. */
export function sourceRouteEntries(
  plans: readonly FlightPlan[] | null | undefined,
  kinds: readonly StepKindDef[] | null | undefined,
  current: string,
  pick: (id: string) => void
): MenuEntry[] {
  return routeEntries(plans, kinds, current, pick, (id) => (id === routeOfLane("merge") ? NO_SOURCE_MERGE : ""));
}

/** "New stories take [Ticket to merge ▾]": the source's route, on its
 * heading. Picking one saves it on the source (`onPick` gets the fields). */
export function SourceRouteChip({
  name,
  plan,
  depth,
  onPick,
  lead = "New stories take",
}: {
  /** The source's name, for the menu's title. */
  name: string;
  plan?: string | null;
  depth?: string | null;
  onPick(patch: { depth?: string; plan: string }): void;
  lead?: string;
}) {
  const plans = useFlightPlans().data;
  const kinds = useFlightKinds().data;
  const m = useMenuTrigger();
  const reach = sourceReach("tickets", { plan, depth }, plans);
  const current = sourceRouteId({ plan, depth }, plans);
  return (
    <span className="inc-takes" data-route={current}>
      <span className="inc-takes-lead">{lead}</span>
      <button
        {...m.triggerProps}
        type="button"
        className={chipClass({ outline: true }) + " inc-route-chip"}
        title={"The route new stories from " + name + " start on"}
      >
        <Icon name="route" size={12} />
        <span className="ui-chip-label">{reach.words}</span>
        <Icon name="chev-d" size={12} />
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={"Route for new stories from " + name}
          head={{ title: "New stories take", sub: name + "'s route. A ticket's Start menu picks one for that ticket only." }}
          entries={sourceRouteEntries(plans, kinds, current, (id) => onPick(sourcePatchOf(id)))}
          align="end"
        />
      )}
    </span>
  );
}

// ---- Start ▾ on a ticket ----------------------------------------------------------

/** Start ▾'s menu on one ticket (SPEC §8.4.2): the route picker "for this
 * ticket only", then Save as an idea in Your list and Skip. Pure, for the
 * test. */
export function ticketStartEntries(o: {
  plans: readonly FlightPlan[] | null | undefined;
  kinds?: readonly StepKindDef[] | null;
  /** The source's route (its id, and its name for the label). */
  sourceRoute: string;
  sourceWords: string;
  start(choice: { plan?: string; depth?: string }): void;
  onIdea(): void;
  onSkip(): void;
}): MenuEntry[] {
  return [
    { kind: "group", label: "This ticket only. New stories still take " + o.sourceWords + "." },
    ...routeEntries(o.plans, o.kinds, o.sourceRoute, (id) => o.start(id === JUST_THE_AGENT ? { depth: "off" } : { plan: id })),
    { kind: "group" },
    { id: "idea", label: "Save as an idea in Your list", icon: "idea", onSelect: o.onIdea },
    { id: "skip", label: "Skip", icon: "x", detail: "hide it here", onSelect: o.onSkip },
  ];
}

/** What an idea saved from a ticket says: its reference, its title and a
 * link back to it. */
export function ideaTextOf(t: { slug: string; name?: string; url?: string }): string {
  return [t.slug, (t.name || "").trim()].filter(Boolean).join(" ") + (t.url ? " · " + t.url : "");
}

/** Save as an idea in Your list: the ticket becomes an idea (with a link
 * back) and leaves Arrived (it is skipped here, so it does not show twice). */
export async function saveTicketAsIdea(t: { key: string; slug: string; name?: string; url?: string }): Promise<void> {
  try {
    await api("/api/ideas", { json: { text: ideaTextOf(t) } });
  } catch (err) {
    errorPop("Couldn't save " + t.slug + " as an idea", (err as Error).message || "error");
    return;
  }
  skipItem(t.key);
  toast("Saved " + t.slug + " as an idea in Your list", {
    action: { label: "Open Your list", onClick: () => useUi.getState().openDecisions({ tab: "todo" }) },
  });
}

// ---- Skip: hidden from Arrived on this computer -------------------------------------

const SKIPPED_KEY = "mf_incoming_skipped";
let skipped: ReadonlySet<string> = readSkipped();
const listeners = new Set<() => void>();

function readSkipped(): ReadonlySet<string> {
  try {
    const v = JSON.parse(localStorage.getItem(SKIPPED_KEY) || "[]");
    return new Set(Array.isArray(v) ? v.map(String) : []);
  } catch {
    return new Set();
  }
}

function writeSkipped(next: ReadonlySet<string>) {
  skipped = next;
  try {
    localStorage.setItem(SKIPPED_KEY, JSON.stringify([...next]));
  } catch {
    /* storage unavailable: skipped for this page life only */
  }
  listeners.forEach((f) => f());
}

/** A row's key in the skipped list: "tickets:<source>:<id>". */
export function skipKey(kind: string, source: string, id: string | number): string {
  return kind + ":" + source + ":" + String(id);
}

export function skipItem(key: string) {
  if (!skipped.has(key)) writeSkipped(new Set([...skipped, key]));
}

export function unskipAll(keys: readonly string[]) {
  const next = new Set(skipped);
  keys.forEach((k) => next.delete(k));
  writeSkipped(next);
}

/** The skipped keys, live. */
export function useSkipped(): ReadonlySet<string> {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    () => skipped,
    () => skipped
  );
}

/** Skip on a row: hidden here, with Undo on the toast. */
export function skipWithUndo(key: string, slug: string) {
  skipItem(key);
  toast("Skipped " + slug + ". It stays in your tracker.", { action: { label: "Undo", onClick: () => unskipAll([key]) } });
}

// ---- Auto-start on a ticket source's heading -----------------------------------------

/** The heading's Auto-start switch (today's Auto-start tab, moved onto the
 * heading). Tickets have one switch for every source (the pipeline's ticket
 * half), so each ticket source's heading shows the same switch. */
export function TicketsAutoStart() {
  const { data: st, refetch } = useMindflockStatus();
  const [busy, setBusy] = useState(false);
  const [optimistic, setOptimistic] = useState<boolean | null>(null);
  const available = !!st?.available;
  const on = available && (optimistic ?? !!(st?.desired ?? st?.running));
  const flip = async (next: boolean) => {
    if (busy) return;
    setBusy(true);
    setOptimistic(next);
    try {
      await flipTickets(next);
      toast(next ? "Auto-start tickets on" : "Auto-start tickets off");
    } catch (err) {
      errorPop("Auto-start tickets didn't turn " + (next ? "on" : "off"), (err as Error).message || "the server gave no reason");
    } finally {
      setBusy(false);
      setOptimistic(null);
      void refetch();
    }
  };
  return (
    <Tooltip
      label={
        available
          ? "Auto-start: new tickets in a source's auto-start states start by themselves. One switch for all your ticket sources."
          : "Auto-start needs a ticket source with a repository to start in"
      }
    >
      <span className="inc-auto">
        <span className="inc-auto-label" aria-hidden="true">
          Auto-start
        </span>
        <Switch checked={on} disabled={!available || busy} label="Auto-start new tickets" onChange={(v) => void flip(v)} className="inc-auto-switch" />
      </span>
    </Tooltip>
  );
}
