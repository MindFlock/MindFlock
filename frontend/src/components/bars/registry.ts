/** The bar item registry: one API for every item in the three bars (SPEC
 * §5.1, §5.5; OD-45 as changed in round 3).
 *
 *   the upper bar   what you do, app-wide: + New, the top box, the bell,
 *                   More, Help, Settings (zones left · center · right)
 *   the lower bar   where you are: the views, then the open view's own
 *                   controls (zones left: the view tabs · middle: per view ·
 *                   right: the focused session's items and About this page)
 *   the bottom bar  what is true right now: the focused session's facts at
 *                   the left, working · queued, devices, memory and usage at
 *                   the right (zones left · right)
 *
 * Every item names exactly ONE bar: registering an id that another bar
 * already holds throws (and `validateBarItems` says so for a test). An item
 * with nothing to say is not drawn: its `render` returns null, and the bar
 * draws no wrapper around it, so nothing is left behind (no gap, no hover
 * target).
 *
 * In code (the item's owner, at module level):
 *   registerBarItem({
 *     id: "bottom.usage", bar: "bottom", zone: "right", order: 90,
 *     label: "Usage", optional: true,
 *     render: UsageItem,                 // <BarButton …>[C] 42%</BarButton>, or null
 *     popover: { title: "Usage", body: UsagePopover },   // opens upward here
 *     foldAs: { step: FOLD.usageOne, to: "short" },
 *   });
 *
 * The bars draw them with <Bar name="bottom" ctx={…} /> (BarItem.tsx); which
 * optional items are shown is the person's `ui.bars` (state/bars.ts).
 */

import type { ComponentType, ReactNode } from "react";
import type { MenuItem } from "../ui/Menu";
import type { PopoverAction } from "../ui/Popover";

export type BarName = "upper" | "lower" | "bottom";

/** The zones of each bar, left to right. */
export const BAR_ZONES = {
  upper: ["left", "center", "right"],
  lower: ["left", "middle", "right"],
  bottom: ["left", "right"],
} as const satisfies Record<BarName, readonly string[]>;

export type BarZone<B extends BarName = BarName> = (typeof BAR_ZONES)[B][number];

/** The bars in the order they sit on screen, and their names in words. */
export const BAR_NAMES: readonly BarName[] = ["upper", "lower", "bottom"];
export const BAR_LABEL: Record<BarName, string> = {
  upper: "the upper bar",
  lower: "the lower bar",
  bottom: "the bottom bar",
};

/** The open view (the lower bar's tabs, SPEC §5.1) or a page with one
 * session on it. */
export type BarView =
  | "terminals"
  | "incoming"
  | "routes"
  | "needs-you"
  | "reports"
  | "settings"
  | "session";

/** What the bars know about the window right now. The shell fills it in;
 * items read it in `visibleWhen` and `render`. */
export type BarContext = {
  view: BarView;
  /** The focused session's id, or null when none is focused. */
  session: string | null;
  /** Something is drawn over the view (the top box's list, a dialog): the
   * session items stay, because the session is still in sight under it. */
  overlay?: boolean;
};

/** The views where a session is in sight (SPEC §5.5: "on Terminals, a
 * session's page, Dispatch and anything drawn over them"). */
export const SESSION_VIEWS: ReadonlySet<BarView> = new Set<BarView>(["terminals", "session"]);

/** `visibleWhen` for the focused session's items (branch, PR, route, ports):
 * views with no session in sight hide them. */
export function sessionInSight(ctx: BarContext): boolean {
  return ctx.session !== null && SESSION_VIEWS.has(ctx.view);
}

/** The narrow-window fold order (SPEC §5.1 "Narrow windows"). A bar too
 * narrow for its items folds them one step at a time, lowest step first,
 * until they fit. + New, the top box, Help, Settings, the bell, the window
 * buttons and the Needs you tab never fold: they have no `foldAs`. */
export const FOLD = {
  /** About this page drops its words to the `help` icon. */
  aboutWords: 1,
  /** The top box drops its key hint and shrinks to "Tell your agents, or search". */
  topBoxHint: 2,
  /** The disk item keeps this computer and any low one. */
  diskSome: 3,
  /** The disk item keeps the lowest number alone. */
  diskLeast: 4,
  /** The bottom bar's session facts fold to the branch alone. */
  sessionFacts: 5,
  /** The devices item drops the name to the `device` icon. */
  deviceName: 6,
  /** The usage item keeps one agent. */
  usageOne: 7,
  /** The lower bar's middle folds into a ▾ beside the tabs. */
  lowerMiddle: 8,
  /** The view tabs drop their labels to icons (tooltips stay). */
  viewLabels: 9,
} as const;

export type FoldStep = (typeof FOLD)[keyof typeof FOLD];

/** What an item becomes once its step is reached:
 *   short  its own shorter form (the item's render reads `folded`)
 *   icon   its icon alone; the label moves to the tooltip
 *   menu   a row in the lower bar middle's ▾ (needs `menuEntry`)
 *   hide   not drawn (e.g. route and ports when session facts fold) */
export type FoldTo = "short" | "icon" | "menu" | "hide";
export type FoldRule = { step: FoldStep; to: FoldTo };

/** What an item's render gets. */
export type BarItemProps = {
  ctx: BarContext;
  /** How the item is folded right now, or null at full width. */
  folded: FoldTo | null;
  bar: BarName;
  /** The step of the rule now in force (an item that folds twice, the disk
   * item, tells its two short forms apart by it), or null at full width. */
  foldStep?: FoldStep | null;
};

export type BarPopoverProps = { ctx: BarContext; close: () => void };

/** What an open popover may set beside its body: its head's status words and
 * one action, its footer rows, and a body and title of its own (a drill-in
 * such as Usage › Usage history). */
export type BarPopoverFrame = {
  title?: string;
  status?: ReactNode;
  action?: PopoverAction;
  footer?: MenuItem[];
  /** Replaces `body` while set. */
  children?: ReactNode;
};

export type BarPopoverSpec = {
  /** The popover's head ("Usage", "Devices"). */
  title: string;
  /** Its body. May be left out when `useFrame` returns `children`. */
  body?: ComponentType<BarPopoverProps>;
  /** A hook, called while the popover is open, for its head, footer and a
   * body that shares their state. The same function for the item's life. */
  useFrame?: (p: BarPopoverProps) => BarPopoverFrame;
  /** Default 340 (ui/Popover). */
  width?: number;
};

type BarItemCommon = {
  /** Stable and unique across ALL bars; by custom `<bar>.<name>`. */
  id: string;
  /** Left to right inside its zone; ties keep registration order. */
  order: number;
  /** The item's name in words: its row under "Show in the bar". */
  label: string;
  /** May be turned off from the bar's right-click menu (SPEC §5.1 "All
   * three bars"). Items that are not optional are always drawn. */
  optional?: boolean;
  /** An optional item's state before the person has ticked anything.
   * Default true. */
  defaultShown?: boolean;
  /** Draws the item; returns null when there is nothing to say. A component,
   * so it may use hooks. */
  render: ComponentType<BarItemProps>;
  /** Drawn only when this says so (and the person has not turned it off). */
  visibleWhen?: (ctx: BarContext) => boolean;
  /** A popover the item's <BarButton> opens: downward from the upper and
   * lower bars, upward from the bottom bar. */
  popover?: BarPopoverSpec;
  /** How it folds in a narrow window. None: it never folds. A list: it
   * folds more than once, one rule per step (the disk item). */
  foldAs?: FoldRule | readonly FoldRule[];
  /** Its row in the lower bar middle's ▾ when folded `to: "menu"`. */
  menuEntry?: (ctx: BarContext) => MenuItem;
};

export type UpperBarItem = BarItemCommon & { bar: "upper"; zone: BarZone<"upper">; view?: never };
export type LowerBarItem = BarItemCommon & {
  bar: "lower";
  zone: BarZone<"lower">;
  /** The lower bar's middle belongs to the open view: the views this item
   * is drawn on. Left out: every view. */
  view?: BarView | readonly BarView[];
  /** While `get()` says so, this item has the middle to itself: the view's
   * own middle items fold into the ▾ beside it (those with a `menuEntry`),
   * so it fits on every view (the selection bar on Routes: judge 2 D6). A
   * tiny store, so the bar redraws when it changes. */
  takesMiddle?: { get(): boolean; subscribe(fn: () => void): () => void };
};
export type BottomBarItem = BarItemCommon & { bar: "bottom"; zone: BarZone<"bottom">; view?: never };

export type BarItemSpec = UpperBarItem | LowerBarItem | BottomBarItem;

/** What is wrong with a set of items, one sentence each; empty when sound.
 * The registry refuses an item that would add a problem. */
/** An item's fold rules as a list, lowest step first. */
export function foldRules(it: Pick<BarItemCommon, "foldAs">): FoldRule[] {
  if (!it.foldAs) return [];
  const list: readonly FoldRule[] = Array.isArray(it.foldAs) ? it.foldAs : [it.foldAs as FoldRule];
  return [...list].sort((a, b) => a.step - b.step);
}

/** The rule in force at a fold level, or null. */
export function foldRuleAt(it: Pick<BarItemCommon, "foldAs">, level: number): FoldRule | null {
  let hit: FoldRule | null = null;
  for (const r of foldRules(it)) if (r.step <= level) hit = r;
  return hit;
}

export function validateBarItems(items: readonly BarItemSpec[]): string[] {
  const problems: string[] = [];
  const barOf = new Map<string, BarName>();
  for (const it of items) {
    if (!it.id || !it.id.trim()) problems.push(`a bar item in ${BAR_LABEL[it.bar]} has no id`);
    const seen = barOf.get(it.id);
    if (seen && seen !== it.bar) {
      problems.push(`"${it.id}" is in ${BAR_LABEL[seen]} and in ${BAR_LABEL[it.bar]}: an item lives in exactly one bar`);
    } else if (seen) {
      problems.push(`"${it.id}" is registered twice in ${BAR_LABEL[it.bar]}`);
    } else barOf.set(it.id, it.bar);
    if (!(BAR_ZONES[it.bar] as readonly string[]).includes(it.zone)) {
      problems.push(`"${it.id}": ${BAR_LABEL[it.bar]} has no "${it.zone}" zone`);
    }
    if (it.view !== undefined && !(it.bar === "lower" && it.zone === "middle")) {
      problems.push(`"${it.id}": only the lower bar's middle belongs to a view`);
    }
    const toMenu = foldRules(it).some((r) => r.to === "menu");
    if (toMenu && !(it.bar === "lower" && it.zone === "middle")) {
      problems.push(`"${it.id}": only the lower bar's middle folds into its ▾`);
    }
    if (toMenu && !it.menuEntry) {
      problems.push(`"${it.id}": folds into the ▾ but has no menuEntry`);
    }
    if (it.defaultShown !== undefined && !it.optional) {
      problems.push(`"${it.id}": defaultShown only means something on an optional item`);
    }
    if (!it.label.trim()) problems.push(`"${it.id}" has no label`);
  }
  return problems;
}

// ---- the registry ---------------------------------------------------------

const items = new Map<string, BarItemSpec>();
const listeners = new Set<() => void>();
let version = 0;
const snapshots = new Map<string, { version: number; list: BarItemSpec[] }>();

function emit() {
  version += 1;
  for (const l of [...listeners]) l();
}

/** Add an item, or replace one with the same id in the same bar (a module
 * reloaded in development). Throws when the id is another bar's, or the
 * item is unsound (see validateBarItems). Returns its unregister. */
export function registerBarItem(spec: BarItemSpec): () => void {
  const held = items.get(spec.id);
  const problems = validateBarItems(held && held.bar !== spec.bar ? [held, spec] : [spec]);
  if (problems.length) throw new Error(problems.join("; "));
  items.set(spec.id, spec);
  emit();
  return () => {
    if (items.get(spec.id) === spec) {
      items.delete(spec.id);
      emit();
    }
  };
}

/** One registered item by id, or null (the same object until it is
 * re-registered: a stable snapshot). */
export function barItem(id: string): BarItemSpec | null {
  return items.get(id) ?? null;
}

/** Every registered item, in registration order. */
export function allBarItems(): BarItemSpec[] {
  return [...items.values()];
}

/** One bar's items, sorted by zone then order. The same array until the
 * registry changes (a stable snapshot for useSyncExternalStore). */
export function barItems(bar: BarName): BarItemSpec[] {
  const hit = snapshots.get(bar);
  if (hit && hit.version === version) return hit.list;
  const zones = BAR_ZONES[bar] as readonly string[];
  const list = [...items.values()]
    .map((it, i) => ({ it, i }))
    .filter(({ it }) => it.bar === bar)
    .sort((a, b) => zones.indexOf(a.it.zone) - zones.indexOf(b.it.zone) || a.it.order - b.it.order || a.i - b.i)
    .map(({ it }) => it);
  snapshots.set(bar, { version, list });
  return list;
}

export function subscribeBarItems(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** Tests only: empty the registry. */
export function _resetBarItems(): void {
  items.clear();
  snapshots.clear();
  emit();
}

// ---- what a bar draws -------------------------------------------------------

/** Whether the item belongs on screen in this context: its view, and its
 * own `visibleWhen`. (The person's ticks are state/bars.ts's `isItemShown`.) */
export function itemInContext(it: BarItemSpec, ctx: BarContext): boolean {
  if (it.view !== undefined) {
    const views: readonly BarView[] = typeof it.view === "string" ? [it.view] : it.view;
    if (!views.includes(ctx.view)) return false;
  }
  return it.visibleWhen ? it.visibleWhen(ctx) : true;
}

/** The fold steps a bar's items use, lowest first, each once. */
export function foldSteps(list: readonly BarItemSpec[]): FoldStep[] {
  return [...new Set(list.flatMap((it) => foldRules(it).map((r) => r.step)))].sort((a, b) => a - b);
}

/** The fold level after `taken` steps of `steps` (0: nothing folded). */
export function foldLevel(steps: readonly FoldStep[], taken: number): number {
  if (taken <= 0 || steps.length === 0) return 0;
  return steps[Math.min(taken, steps.length) - 1];
}

/** How an item draws at a fold level: null at full width. `holder`: the id
 * of an item that has the lower bar's middle to itself now (`takesMiddle`);
 * the other middle items that have a ▾ row go there meanwhile. */
export function foldedAs(it: BarItemSpec, level: number, holder: string | null = null): FoldTo | null {
  if (holder && it.bar === "lower" && it.zone === "middle" && it.id !== holder && it.menuEntry) return "menu";
  return foldRuleAt(it, level)?.to ?? null;
}

/** The id of the drawn item that has the lower bar's middle now, or null. */
export function middleHolder(drawn: readonly BarItemSpec[]): string | null {
  for (const it of drawn) if (it.bar === "lower" && it.zone === "middle" && it.takesMiddle?.get()) return it.id;
  return null;
}

/** Popovers open away from the window's edge: downward from the upper and
 * lower bars, upward from the bottom bar. */
export function popoverSide(bar: BarName): "bottom" | "top" {
  return bar === "bottom" ? "top" : "bottom";
}

/** A popover lines up with its item's outer edge: the right zone's open to
 * the left, so they stay on screen. */
export function popoverAlign(zone: string): "start" | "end" {
  return zone === "right" ? "end" : "start";
}
