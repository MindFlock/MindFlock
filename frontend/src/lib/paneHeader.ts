/** What a session tile's head shows, and in what order — Customize → Tile
 * head (components/customize/PaneHeaderPicker.tsx), read by grid/PaneHead.tsx
 * (SPEC §5.4).
 *
 * The head is 32 px and says who and where: title · branch · the chips that
 * show only when something is not the default (another device, a switched
 * account) · the tabs · ⋯. Everything else is in ⋯ (PaneMoreMenu, built by
 * `tileMenuEntries` below).
 *
 * Two kinds of item, each ordered among its own kind: TABS ([agent logo]
 * Claude · Shell · Diff n, then the contextual Queue, Map, Route and Team)
 * and BUTTONS (Goes as far as, Copy entire history, History, the next step,
 * the cost, the diff-stat, the memory number, Hide). Every button starts in ⋯
 * and Customize › Tile head pins it back to the head (the stored keys are
 * unchanged). ⋯ is not an item: it is always the far-right element, and
 * everything hidden here stays reachable from it, so hiding never loses a
 * feature. The Team tab (id "thread") is not an item either: it shows by
 * itself on a session that leads a team run.
 *
 * Map is off by default: it ARRIVES by itself when a situation calls for it
 * (lib/mapSituation: merge trouble, a rule hit, a plan waiting) and leaves
 * when it is over; ⋯ → More → Code map, the palette and the M chord still
 * open it any time. A saved choice that lists Map keeps it. Agent can't be
 * hidden. A hidden tab you are ON still shows while you are on it (opened
 * from ⋯, a shortcut or a link), so the active tab always has a place.
 *
 * Stored as the synced pref `pane_header` (lib/prefs.ts, localStorage
 * `mf_paneheader`): `{order, hidden}`, both lists of item ids, `null` = never
 * customized. An id the saved `order` never mentions is one added after the
 * save: it takes its default visibility and its default place, so a new item
 * neither vanishes for nor ambushes someone with an older choice.
 *
 * The calm first hour (lib/calm.ts) folds Queue and ⏩ while the header is
 * still the default, until each has state worth seeing. Once the person has
 * customized it, calm leaves their choice alone.
 *
 * Also here: `fitDecision`, the words → icons switch (inactive tabs drop
 * their word first), and the tile ⋯ menu's shape. Pure. */

import { shortReason } from "./menuReason";
import type { IconName } from "../icons";
import type { MenuEntry, MenuItem as UiMenuItem } from "../components/ui/Menu";
import type { MenuItem as SessionItem, SessionMenuModel } from "./sessionMenu";
import { AGENT_NAMES } from "./agentNames";

/** The session-menu keys the tile gathers under ⋯ › Verify ▸, in its order
 * (grid/TileMenuExtras withTileVerify makes them). */
export const VERIFY_KEYS = ["verify", "verify-stop", "verify-steps", "checklist", "verify-watch"] as const;

export type PaneTabId = "agent" | "shell" | "diff" | "queue" | "map" | "flight" | "thread";

/** Each header tab's glyph of the icon set (SPEC §4.5), drawn where the head
 * is too narrow for the words (Pane.tsx's measured fit sets .head-icons) and
 * in Customize → Pane header's preview. */
export const TAB_ICON: Record<PaneTabId, IconName> = {
  agent: "agent",
  shell: "terminal",
  diff: "diff",
  map: "k-plan",
  queue: "queue",
  flight: "route",
  thread: "send",
};
export type PaneButtonId = "copy" | "history" | "next" | "cost" | "diffstat" | "memory" | "hide";
/** Lines under the head, above the terminal (SPEC §12.2 P15). */
export type PaneLineId = "prompt";
export type PaneItemId = PaneTabId | PaneButtonId | PaneLineId;

export interface PaneItemDef {
  id: PaneItemId;
  kind: "tab" | "button" | "line";
  label: string;
  /** One line for Customize: what it is / when it shows. */
  note: string;
  /** Shown out of the box. */
  on: boolean;
  /** Can't be switched off (Agent). */
  locked?: boolean;
}

export const PANE_TABS: PaneItemDef[] = [
  { id: "agent", kind: "tab", label: "Agent", note: "The session's agent, named after it — always shown", on: true, locked: true },
  { id: "shell", kind: "tab", label: "Shell", note: "A shell in the session's folder (not for a shared folder)", on: true },
  { id: "diff", kind: "tab", label: "Diff", note: "What the session changed (git sessions)", on: true },
  { id: "queue", kind: "tab", label: "Queue", note: "Send a message now or queue prompts to run when idle", on: true },
  {
    id: "map",
    kind: "tab",
    label: "Map",
    note: "A picture of the code: where each agent is working, what could break, and which folders an agent may touch. Only with Settings › Experimental › Code tree on; then, off here, it still shows up by itself when it helps (a merge with conflicts, a rule hit, a plan to approve)",
    on: false,
  },
  {
    id: "flight",
    kind: "tab",
    label: "Route",
    note: "The session's live diagram: its route — how far it goes — and its workers — once it has one (More → Add a stop… always opens it)",
    on: true,
  },
];

export const PANE_BUTTONS: PaneItemDef[] = [
  { id: "copy", kind: "button", label: "Copy entire history", note: "The open terminal tab's whole scrollback to the clipboard", on: false },
  { id: "next", kind: "button", label: "Next step (Commit…)", note: "The guided button: Commit…, then Push, then Open PR", on: false },
  { id: "history", kind: "button", label: "History", note: "Scroll and select the full history like a page", on: false },
  { id: "cost", kind: "button", label: "Cost", note: "What the session has cost, click for its tokens", on: false },
  { id: "diffstat", kind: "button", label: "Diff stats", note: "+added −removed · files, against the base branch", on: false },
  // In ⋯ by default (SPEC §5.4: the head says who and where); pinned back,
  // it is drawn only once the server sends a reading.
  {
    id: "memory",
    kind: "button",
    label: "Memory",
    note: "What the session's processes hold — agent, MCP servers, tests, servers it runs",
    on: false,
  },
  { id: "hide", kind: "button", label: "Hide −", note: "Hide the window — the session keeps running", on: false },
];

/** The pinned prompt line (SPEC §12.2 P15): your last prompt stays above the
 * terminal, one line, its ❯ drops the whole prompt over it; scrolled back,
 * it follows the prompt of the part you are reading. On by default, as in
 * 0.24; off, it still shows while you are scrolled back. */
export const PANE_LINES: PaneItemDef[] = [
  {
    id: "prompt",
    kind: "line",
    label: "Your last prompt",
    note: "A line above the terminal with the last thing you asked it; its ❯ shows all of it. Off, it still shows while you scroll back",
    on: true,
  },
];

export const PANE_ITEMS: PaneItemDef[] = [...PANE_TABS, ...PANE_BUTTONS, ...PANE_LINES];
const BY_ID = new Map(PANE_ITEMS.map((d) => [d.id, d]));

export function paneItemDef(id: PaneItemId): PaneItemDef {
  return BY_ID.get(id)!;
}

/** The stored choice (`pane_header`); null = the defaults. */
export interface PaneHeaderPref {
  order: string[];
  hidden: string[];
}

/** A stored value of the right shape, or null (anything else reads as unset). */
export function asPaneHeaderPref(v: unknown): PaneHeaderPref | null {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const o = v as { order?: unknown; hidden?: unknown };
  const strs = (x: unknown) => (Array.isArray(x) ? x.filter((s): s is string => typeof s === "string") : null);
  const order = strs(o.order);
  const hidden = strs(o.hidden);
  if (!order || !hidden) return null;
  return { order, hidden };
}

/** One kind's ids in display order: the saved order first (unknown ids
 * dropped), then any the save never mentioned, each at its default place. */
function orderedKind(defs: PaneItemDef[], saved: string[]): PaneItemId[] {
  const known = new Set(defs.map((d) => d.id as string));
  const out: PaneItemId[] = [];
  for (const id of saved) if (known.has(id) && !out.includes(id as PaneItemId)) out.push(id as PaneItemId);
  defs.forEach((d, i) => {
    if (out.includes(d.id)) return;
    // Just after the default item before it that is placed, else first.
    let at = 0;
    for (let j = i - 1; j >= 0; j--) {
      const k = out.indexOf(defs[j].id);
      if (k >= 0) {
        at = k + 1;
        break;
      }
    }
    out.splice(at, 0, d.id);
  });
  return out;
}

export interface ResolvedHeader {
  tabs: PaneItemId[];
  buttons: PaneItemId[];
  lines: PaneItemId[];
  /** Switched on (Agent always). */
  shown: Set<PaneItemId>;
}

/** Every item, ordered, and which are on — what Customize lists. */
export function resolvePaneHeader(pref: PaneHeaderPref | null): ResolvedHeader {
  const order = pref?.order ?? [];
  const mentioned = new Set(order);
  const hidden = new Set(pref?.hidden ?? []);
  const shown = new Set<PaneItemId>();
  for (const d of PANE_ITEMS) {
    const on = d.locked || (mentioned.has(d.id) ? !hidden.has(d.id) : d.on);
    if (on) shown.add(d.id);
  }
  return { tabs: orderedKind(PANE_TABS, order), buttons: orderedKind(PANE_BUTTONS, order), lines: orderedKind(PANE_LINES, order), shown };
}

/** Back to a stored value from a resolved one. */
function toPref(r: ResolvedHeader): PaneHeaderPref {
  const order = [...r.tabs, ...r.buttons, ...r.lines];
  return { order, hidden: order.filter((id) => !r.shown.has(id)) };
}

/** The resolved list an item is ordered in. */
function kindList(r: ResolvedHeader, id: PaneItemId): PaneItemId[] {
  const k = paneItemDef(id).kind;
  return k === "tab" ? r.tabs : k === "line" ? r.lines : r.buttons;
}

/** Whether the pinned prompt line shows at live (P15). */
export function promptLineShown(pref: PaneHeaderPref | null): boolean {
  return resolvePaneHeader(pref).shown.has("prompt");
}

/** Switch one item on/off (Agent stays on). */
export function togglePaneItem(pref: PaneHeaderPref | null, id: PaneItemId): PaneHeaderPref {
  const r = resolvePaneHeader(pref);
  if (!paneItemDef(id)?.locked) {
    if (r.shown.has(id)) r.shown.delete(id);
    else r.shown.add(id);
  }
  return toPref(r);
}

/** Move one item up (-1) or down (+1) among its own kind. */
export function movePaneItem(pref: PaneHeaderPref | null, id: PaneItemId, dir: -1 | 1): PaneHeaderPref {
  const r = resolvePaneHeader(pref);
  const list = kindList(r, id);
  const i = list.indexOf(id);
  const j = i + dir;
  if (i >= 0 && j >= 0 && j < list.length) [list[i], list[j]] = [list[j], list[i]];
  return toPref(r);
}

/** Put `id` where `before` is (drag and drop), within its own kind; `before`
 * null = the end. */
export function placePaneItem(pref: PaneHeaderPref | null, id: PaneItemId, before: PaneItemId | null): PaneHeaderPref {
  const r = resolvePaneHeader(pref);
  const list = kindList(r, id);
  if (before && paneItemDef(before).kind !== paneItemDef(id).kind) return toPref(r);
  const from = list.indexOf(id);
  if (from < 0 || id === before) return toPref(r);
  list.splice(from, 1);
  const to = before ? list.indexOf(before) : list.length;
  list.splice(to < 0 ? list.length : to, 0, id);
  return toPref(r);
}

/** What one pane can draw, and its live state. */
export interface PaneHeaderCtx {
  /** The tab the pane is on. */
  active: string;
  /** A peer-shared folder: no Terminal (its shell would run outside the sandbox). */
  sharedFolder: boolean;
  /** A git session: Diff and Map exist. */
  git: boolean;
  /** The session leads a team run (lib/thread leadsTeamRun): its Team run tab
   * (id "thread") shows by itself, last among the tabs. It is not a choice in
   * Customize — a saved header that lists it drops it silently. */
  thread: boolean;
  /** The calm first hour (lib/calm.ts). */
  calm: boolean;
  /** Queue state worth seeing: prompts queued or held at a usage limit. */
  queueBusy: boolean;
  /** The Map arrived by itself (lib/mapSituation): drawn whatever the
   * person's choice, until the situation is over or dismissed. */
  mapArrived?: boolean;
  /** The session has a live diagram worth a tab (lib/flightDiagram
   * hasSessionDiagram: a flight, workers, a parent, an armed fast-track).
   * Absent = none — the tab then shows only while you are on it. */
  flight?: boolean;
}

/** The items this pane's header draws, in order: the person's choice, less
 * what this session can't have, plus the tab it is on. */
export function headerItems(pref: PaneHeaderPref | null, ctx: PaneHeaderCtx): { tabs: PaneTabId[]; buttons: PaneButtonId[] } {
  const r = resolvePaneHeader(pref);
  const possible = (id: PaneItemId) =>
    !(id === "shell" && ctx.sharedFolder) &&
    !((id === "diff" || id === "map") && !ctx.git) &&
    !(id === "thread" && !ctx.thread) &&
    !(id === "flight" && !ctx.flight && ctx.active !== "flight");
  // Calm folds Queue — only while the header is the default, and
  // never what is state rather than an option.
  const calmFolds = (id: PaneItemId) =>
    ctx.calm && pref === null && id === "queue" && !ctx.queueBusy;
  const tabs = r.tabs.filter(
    (id) =>
      possible(id) &&
      (id === ctx.active || (r.shown.has(id) && !calmFolds(id)) || (id === "map" && !!ctx.mapArrived))
  ) as PaneTabId[];
  if (ctx.thread) tabs.push("thread");
  const buttons = r.buttons.filter((id) => r.shown.has(id) && !calmFolds(id)) as PaneButtonId[];
  return { tabs, buttons };
}

// --- Text until it doesn't fit, then icons ------------------------------------

/** Room the header must still leave the session's name before it gives up
 * its words: a name squeezed below this reads as nothing, so the words go
 * first. A shorter name needs only its own width. */
export const TITLE_ROOM_PX = 110;

/** The branch's share of the head before the tabs give up their words: it
 * ellipsizes past this (its full name is in the title's tooltip). */
export const BRANCH_ROOM_PX = 72;

/** Extra room needed before the words come BACK: without it a header right
 * at the edge would flip between words and icons on every pixel of a drag. */
export const FIT_HYSTERESIS_PX = 24;

export interface FitState {
  icons: boolean;
  /** What the header needed with words, measured the last time it showed
   * them (null = not measured since its contents changed). */
  textNeed: number | null;
}

/** One step of the words ↔ icons switch.
 *
 * `avail` is the header's width; `need` the width its items take as they are
 * drawn now (words or icons), name at its reserved room. With words, `need`
 * is remembered, and more than `avail` turns icons on. With icons, the words
 * come back only once `avail` holds the remembered need plus the hysteresis —
 * or, when that need is unknown (the contents changed), to measure it: the
 * caller does that before paint, so it never shows. */
export function fitDecision(cur: FitState, avail: number, need: number, hyst = FIT_HYSTERESIS_PX): FitState {
  if (avail <= 0) return cur;
  if (!cur.icons) return { icons: need > avail, textNeed: need };
  if (cur.textNeed === null) return { icons: false, textNeed: null };
  return { icons: avail < cur.textNeed + hyst, textNeed: cur.textNeed };
}

/** The head's steps, roomiest first (SPEC §5.4: "on narrow tiles inactive
 * tabs drop their word first"):
 *  0 every tab names itself and a pinned button keeps its words
 *    (`.head-words`);
 *  1 a pinned button's words give way (`.head-lean`): every tab still named;
 *  2 the tabs you are NOT on drop their words, the tab you are on keeps its
 *    word (`.head-tight`);
 *  3 icons only, and the branch gives way (`.head-icons`).
 * An icon-only tab is still named by its tooltip and its aria-label.
 *
 * A row of words↔icons switches, each a `fitDecision` with its own
 * remembered need: switch i is step i against the steps after it. */
export type FitSteps = FitState[];

export type FitLevel = 0 | 1 | 2 | 3;

/** How many steps a header has (FitSteps holds one switch fewer). */
export const FIT_LEVELS = 4;

/** A header that has measured nothing yet: it tries every word first. */
export const FIT_START: FitSteps = Array.from({ length: FIT_LEVELS - 1 }, () => ({ icons: false, textNeed: null }));

export function fitLevelOf(s: FitSteps): FitLevel {
  const i = s.findIndex((x) => !x.icons);
  return (i < 0 ? s.length : i) as FitLevel;
}

/** The header's contents changed: what each step needed is unknown again. */
export function fitForget(s: FitSteps): FitSteps {
  return s.map((x) => ({ ...x, textNeed: null }));
}

/** One measure of the header as drawn now (`need`, at its current step):
 * the next state. It first asks the step above whether it fits again (or,
 * unknown, tries it — before paint, by the caller), then lets the current
 * step record its need and give way to the next if it overflows; measured
 * again after each change, the header settles on the roomiest step that
 * fits. */
export function fitStep(s: FitSteps, avail: number, need: number, hyst = FIT_HYSTERESIS_PX): FitSteps {
  if (avail <= 0) return s;
  const level = fitLevelOf(s);
  const next = s.slice();
  if (level > 0) {
    next[level - 1] = fitDecision(s[level - 1], avail, need, hyst);
    if (!next[level - 1].icons) return next;
  }
  if (level < s.length) next[level] = fitDecision(s[level], avail, need, hyst);
  return next;
}

// --- The agent tab, the Diff tab, the chips -------------------------------------

/** Short names for the agent tab where dropping the product's last word
 * would read wrong. */
const TAB_NAME: Record<string, string> = {
  copilot: "Copilot",
  droid: "Droid",
  "command-code": "Command Code",
  "mimo-code": "MiMo",
  "minimax-code": "MiniMax",
};

/** The agent tab is named after its agent ("Claude", "Codex", SPEC §4.6):
 * the product name without a trailing "Code" / "CLI" / "Build" / "Agent" /
 * "Dev" / "Harness"; a custom agent reads as its id, capitalised. */
export function agentTabName(provider: string): string {
  if (TAB_NAME[provider]) return TAB_NAME[provider];
  const full = AGENT_NAMES[provider] || (provider ? provider.charAt(0).toUpperCase() + provider.slice(1) : "Agent");
  const short = full.replace(/\s+(Code|CLI|Build|Agent|Dev|Harness)$/, "");
  return short || full;
}

/** "Diff" and "Diff 3", with the tooltip "3 files changed". */
export function diffTab(files: number | null | undefined): { label: string; tip: string } {
  const n = Math.max(0, files || 0);
  if (!n) return { label: "Diff", tip: "What this session changed" };
  return { label: "Diff " + n, tip: n + (n === 1 ? " file changed" : " files changed") };
}

/** The `@Work` chip shows only when the session runs on an account other
 * than the one it would by default. The pin is a tri-state (lib/accountRows):
 * "" follows the app default, "default" is the CLI's own login, anything else
 * a profile id. */
export function accountSwitched(pin: string | null | undefined, appDefault: string | null | undefined): boolean {
  const p = pin || "";
  const d = appDefault || "";
  if (!p) return false;
  if (p === "default") return !!d;
  return p !== d;
}

// --- The tile's ⋯ ----------------------------------------------------------------

/** What only the tile knows, beside the session's one menu model. */
export interface TileMenuExtras {
  /** The session's route, when it has one. Until the route switch lands
   * (T-041) Switch and Edit open the Route tab. */
  route?: {
    name: string;
    paused: boolean;
    onSwitch(): void;
    onPause(): void;
    onResume(): void;
    onStop(): void;
    onEdit(): void;
    /** "Add a stop for this session…": the Canvas at it (T-167). */
    onAddStop?(): void;
  } | null;
  /** No route: put it on one (opens the Route tab). */
  onPutOnRoute?: (() => void) | null;
  /** The cost, as read ("$1.20"); and what a click on it does. */
  cost?: { detail: string; run?: () => void } | null;
  /** The memory number ("412 MB"). */
  memory?: string | null;
  /** Account ▸: the rows to run it as (lib/accountRows), or none. */
  accounts?: Array<{ id: string; label: string; current: boolean }>;
  onAccount?: (id: string) => void;
  onAccountSettings?: () => void;
  /** Account ▸'s Model rows on a session that runs on a key (P5): the
   * pinned model ("" = the account's default) and the key's catalog. */
  models?: { current: string; choices: string[]; pick(model: string): void } | null;
  /** Back to idle (lib/stage resetStep), when it applies. */
  reset?: { title?: string; run(): void } | null;
  /** Commits on the remote branch this session doesn't have (Push offers to
   * rebase): said beside Push. */
  behind?: number;
  /** Workers ▸ — the Workers… picker's modes; "Team · 3 workers ▸" on a lead. */
  workers?: Array<{ key: string; label: string; checked?: boolean; why: string; keys?: string; run(): unknown }>;
  /** "Team · 3 workers ›" on a lead: the Team tab, then `items` (Pause team ·
   * Message the team… · The team's result · Close the team…, grid/TeamTab). */
  team?: { count: number; open(): void; items?: MenuEntry[] } | null;
  /** Workers ▸ "Start a worker from here…" (grid/TileMenuExtras
   * openStartWorker, SPEC §12.2 W14); absent where none can be forked. */
  onStartWorker?: (() => void) | null;
  /** Close session…: asks first (ui/Confirm). */
  onClose(): void;
  /** An item that asks before it acts (Delete…): the caller shows a Confirm. */
  onConfirm(item: { label: string; question: string; title?: string; verb?: string; run(): unknown }): void;
}

/** Keys of the session menu the tile places by name; anything else goes in
 * More ▸, so a new item in lib/sessionMenu is never lost from the tile. */
const PLACED = new Set([
  "resume",
  "wake",
  "rename",
  "popout",
  "dock",
  "showWindow",
  "history",
  "copy-history",
  "move",
  "moveToRepo",
  "moveToDevice",
  "keep-open",
  "favorite",
  "hide",
  "setup-log",
  "rerun-setup",
  "workers",
  "thread",
  "close",
  // Route ▸ covers these two.
  "flyway",
]);

/** A detail short enough to sit at a row's right; a longer note is the
 * row's tooltip only. */
const DETAIL_MAX = 26;

const ICON_OF: Record<string, IconName> = {
  resume: "play",
  wake: "play",
  rename: "edit",
  popout: "popout",
  dock: "popout",
  showWindow: "popout",
  history: "restart",
  "copy-history": "copy",
  "keep-open": "pin",
  favorite: "pin",
  "bring-home": "undo",
  "verify-watch": "external",
  commit: "commit",
  push: "push",
  pr: "pr",
  merge: "merge",
  viewPr: "external",
  message: "send",
  queue: "queue",
  pause: "pause",
  delete: "trash",
};

/** One session-menu item as a ui/Menu row. A disabled one carries its reason
 * as the detail (ui/Menu needs one); an item that asks first goes through
 * `onConfirm`. */
function row(item: SessionItem, x: Pick<TileMenuExtras, "onConfirm">, label?: string, detail?: string): UiMenuItem {
  const note = detail ?? item.note;
  const out: UiMenuItem = {
    id: item.key,
    label: label ?? item.label,
    // The muted line under a way to stop (Close, Delete…), as in the row
    // menu (newcomer judge 5).
    sub: item.sub,
    // An item that leaves the app (Merge or Open PR without GitHub access
    // opens the browser) wears the "opens elsewhere" mark, as in the row menu.
    icon: item.checked === undefined ? (item.icon ?? (item.external ? "external" : ICON_OF[item.key])) : undefined,
    shortcut: item.keys,
    detail: note && note.length <= DETAIL_MAX ? note : undefined,
    danger: item.danger,
    checked: item.checked,
  };
  if (item.disabled) {
    out.disabled = shortReason(item.note || item.title || "");
    out.detail = undefined;
    // Its reason says enough; a second line beside it wraps a word per line.
    out.sub = undefined;
    return out;
  }
  out.onSelect = item.confirm
    ? () => x.onConfirm({ label: item.label, question: item.confirm!, run: () => item.run() })
    : () => void item.run();
  return out;
}

/** The tile's ⋯, in SPEC §5.4's order:
 *
 *   Resume / Wake (only when it is paused or asleep)
 *   Rename… · Open in its own window
 *   Route ▸ (Switch route… · Pause the route · Stop… · Edit "…"…)
 *   Git ▸ (Commit… · Push · Open pull request… · Merge · Run the check ·
 *          Have an agent review the PR · …)
 *   Verify ▸ (Verify / Verify again / Stop verifying · Verify steps… ·
 *          Open the agent verifying), between Git and History (SPEC §12.2 M6);
 *          a session never verified has just Verify, a row with no ›
 *   Bring work home… (a peer's shared folder only, M10)
 *   ─ History · Copy history · Cost · Memory
 *   ─ Account ▸ · Move to ▸ (computers · A folder… · Another project…) ·
 *     Keep open · Add to Favorites · Hide · Reset
 *   ─ Team · 3 workers ▸ on a lead, else Workers ▸ (… · Start a worker from
 *     here…) · Project setup ▸ (Setup log · Run the setup again, M31) ·
 *     More ▸ (everything else)
 *   ─ Close session…  (red, behind a hairline)
 *
 * "Keep on screen" in the spec is the existing Keep open switch (SPEC M18).
 * Empty submenus and groups are left out. */
export function tileMenuEntries(model: SessionMenuModel, x: TileMenuExtras): MenuEntry[] {
  const all = new Map<string, SessionItem>();
  for (const g of model.groups) for (const it of g.items) all.set(it.key, it);
  for (const it of model.more) all.set(it.key, it);
  const take = (key: string) => all.get(key);
  const out: MenuEntry[] = [];
  const push = (e: UiMenuItem | null | undefined | false) => {
    if (e) out.push(e);
  };
  const group = () => out.push({ kind: "group" });

  // A session whose folder is gone: only its Delete is left.
  if (model.groups.length === 1 && model.groups[0].id === "danger" && !take("close")) {
    return model.groups[0].items.map((it) => row(it, x));
  }

  const resume = take("resume");
  const wake = take("wake");
  if (resume) push(row(resume, x, "Resume"));
  if (wake) push(row(wake, x));
  const rename = take("rename");
  if (rename) push(row(rename, x));
  const win = take("popout") || take("dock") || take("showWindow");
  if (win) push(row(win, x, win.key === "popout" ? "Open in its own window" : undefined, ""));

  const r = x.route;
  if (r) {
    push({
      id: "route",
      label: "Route",
      icon: "route",
      detail: r.name,
      submenu: [
        { id: "route-switch", label: "Switch route…", onSelect: r.onSwitch },
        r.paused
          ? { id: "route-resume", label: "Carry on with the route", icon: "play", onSelect: r.onResume }
          : { id: "route-pause", label: "Pause the route", icon: "pause", onSelect: r.onPause },
        { id: "route-stop", label: "Stop…", icon: "stop", onSelect: r.onStop },
        { id: "route-edit", label: "Edit \u201c" + r.name + "\u201d…", icon: "edit", onSelect: r.onEdit },
        ...(r.onAddStop ? [{ id: "route-add-stop", label: "Add a stop for this session…", icon: "plus" as const, onSelect: r.onAddStop }] : []),
      ],
    });
  } else if (x.onPutOnRoute && take("flyway")) {
    push({ id: "route", label: "Route", icon: "route", submenu: [{ id: "route-put", label: "Put on a route…", onSelect: x.onPutOnRoute }] });
  }

  const shipAll = model.groups.find((g) => g.id === "ship")?.items || [];
  // Verify ▸ and Bring work home… are rows of their own, not Git's.
  const own = new Set<string>([...VERIFY_KEYS, "bring-home"]);
  const ship = shipAll.filter((it) => !own.has(it.key));
  if (ship.length) {
    push({
      id: "git",
      label: "Git",
      icon: "branch",
      submenu: ship.map((it) => {
        if (it.key === "pr") return row(it, x, "Open pull request…");
        if (it.key === "push" && (x.behind || 0) > 0) return row(it, x, undefined, x.behind + " behind");
        return row(it, x);
      }),
    });
  }
  // Git's rows are placed; Verify's and Bring work home are taken below.
  for (const it of ship) all.delete(it.key);
  const verify = VERIFY_KEYS.map((k) => take(k)).filter((it): it is SessionItem => !!it);
  for (const it of verify) all.delete(it.key);
  const stepsLabel = (it: SessionItem) => (it.key === "checklist" || it.key === "verify-steps" ? "Verify steps…" : undefined);
  if (verify.length === 1) {
    // One row (a session never verified: just Verify) needs no ›.
    push({ ...row(verify[0], x, stepsLabel(verify[0])), icon: "k-review" });
  } else if (verify.length) {
    const steps = verify.find((it) => it.key === "verify-steps" || it.key === "checklist");
    const verdict = steps?.note && steps.note.length <= DETAIL_MAX ? steps.note : undefined;
    push({
      id: "verify",
      label: "Verify",
      icon: "k-review",
      detail: verdict,
      submenu: verify.map((it) => row(it, x, stepsLabel(it))),
    });
  }
  const home = take("bring-home");
  if (home) {
    all.delete("bring-home");
    push(row(home, x, undefined, ""));
  }

  group();
  const hist = take("history");
  if (hist) push(row(hist, x, "History", ""));
  const copy = take("copy-history");
  if (copy) push(row(copy, x, "Copy history", ""));
  if (x.cost) push({ id: "cost", label: "Cost", detail: x.cost.detail, onSelect: x.cost.run });
  if (x.memory) push({ id: "memory", label: "Memory", icon: "memory", detail: x.memory });

  group();
  const accounts = x.accounts || [];
  const models = x.models;
  const modelRows: MenuEntry[] = models
    ? [
        { kind: "group", label: "Model" },
        { id: "model-default", label: "Account default", checked: !models.current, onSelect: () => models.pick("") },
        ...models.choices.map((m) => ({ id: "model-" + m, label: m, checked: m === models.current, onSelect: () => models.pick(m) })),
      ]
    : [];
  if (accounts.length && x.onAccount) {
    const pick = x.onAccount;
    push({
      id: "account",
      label: "Account",
      icon: "account",
      detail: accounts.find((a) => a.current)?.label,
      submenu: [
        ...accounts.map((a) => ({ id: "acct-" + (a.id || "inherit"), label: a.label, checked: a.current, onSelect: () => pick(a.id) })),
        ...modelRows,
        ...(x.onAccountSettings ? [{ kind: "group" as const }, { id: "acct-settings", label: "Accounts & limits…", onSelect: x.onAccountSettings }] : []),
      ],
    });
  } else if (x.onAccountSettings) {
    push({ id: "account", label: "Account", icon: "account", submenu: [{ id: "acct-settings", label: "Accounts & limits…", onSelect: x.onAccountSettings }] });
  }
  // Move to ▸ (SPEC §13.1.1): your computers first (devices/MoveToMenu's
  // rows, carried on the session item's submenu), then the folder moves.
  const dev = take("moveToDevice");
  const computers: MenuEntry[] = dev?.submenu && !dev.disabled ? dev.submenu : [];
  const folders = (["move", "moveToRepo"] as const)
    .map((k) => take(k))
    .filter((it): it is SessionItem => !!it)
    .map((it) => row(it, x, { move: "A folder…", moveToRepo: "Another project…" }[it.key]));
  const moves: MenuEntry[] = [...computers, ...(computers.length && folders.length ? [{ kind: "group" as const }] : []), ...folders];
  if (moves.length) push({ id: "move-to", label: "Move to", icon: "k-move", submenu: moves });
  const keep = take("keep-open");
  if (keep) push(row(keep, x, undefined, ""));
  // Add to Favorites (M19): a switch; on, it reads "In Favorites" with a check.
  const fav = take("favorite");
  if (fav) push(row(fav, x, undefined, ""));
  const hide = take("hide");
  if (hide) push(row(hide, x, hide.label.replace(/ window$/, ""), ""));
  if (x.reset) {
    const reset = x.reset;
    push({ id: "reset", label: "Reset", icon: "undo", detail: "back to idle", onSelect: () => reset.run() });
  }

  group();
  const modes = x.workers || [];
  const workerRows: UiMenuItem[] = modes.map((m) => ({
    id: "workers-" + m.key,
    label: m.label,
    shortcut: m.keys,
    checked: m.checked,
    disabled: m.why || undefined,
    onSelect: m.why ? undefined : () => void m.run(),
  }));
  const startWorker: MenuEntry[] = x.onStartWorker
    ? [{ kind: "group" }, { id: "workers-start", label: "Start a worker from here…", icon: "plus", onSelect: x.onStartWorker }]
    : [];
  if (x.team) {
    const team = x.team;
    push({
      id: "team",
      label: "Team \u00b7 " + team.count + (team.count === 1 ? " worker" : " workers"),
      icon: "flock",
      submenu: [
        { id: "team-open", label: "Open the Team tab", onSelect: team.open },
        ...(team.items?.length ? [{ kind: "group" as const }, ...team.items] : []),
        ...(workerRows.length ? [{ kind: "group" as const }, ...workerRows] : []),
        ...startWorker,
      ],
    });
  } else if ((workerRows.length || startWorker.length) && take("workers")) {
    push({ id: "workers", label: "Workers", icon: "flock", submenu: workerRows.length ? [...workerRows, ...startWorker] : startWorker.slice(1) });
  }

  // Project setup ▸ (M31): what preparing its copy of the project did, and
  // doing it again after a failure.
  const setup = ["setup-log", "rerun-setup"].map((k) => take(k)).filter((it): it is SessionItem => !!it);
  if (setup.length) push({ id: "project-setup", label: "Project setup", icon: "gear", submenu: setup.map((it) => row(it, x)) });

  // Everything the tile does not place by name: More ▸.
  const rest: UiMenuItem[] = [];
  for (const [key, it] of all) {
    if (PLACED.has(key)) continue;
    rest.push(row(it, x, key === "customize-header" ? "Customize tile head…" : undefined));
  }
  if (rest.length) push({ id: "more", label: "More", icon: "more", submenu: rest });

  const close = take("close");
  if (close) {
    push({
      id: "close",
      label: "Close session…",
      sub: close.sub,
      icon: "x",
      shortcut: close.keys,
      danger: true,
      onSelect: x.onClose,
    });
  }
  return out;
}
