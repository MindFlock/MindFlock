/** The app's windows talking to each other: the main window and its pop-outs
 * (lib/popout — a session's window, or a whole view's: the Sky, To-do).
 *
 * One BroadcastChannel ({@link LINK_CHANNEL}) on the page's origin, which
 * every window of the app shares: browser popups and the desktop app's
 * BrowserWindows alike (one session, one origin). lib/popout's own channel
 * says which windows are out; this one carries what they ask of each other:
 *
 * - **held** (main → every window): the sessions the main grid has on screen
 *   now. A session's terminal is held by ONE window, so tmux is never sized
 *   by two at once: the Sky in a window of its own shows a session the grid
 *   has as "On the main window" instead of a second terminal, the way the
 *   grid leaves out a session in a window of its own. A window that opens
 *   asks (**held?**) and the main window answers.
 * - **select** (a view's window → main): bring this session up in the main
 *   window's grid (To-do's "Open session", the Sky card's "Show").
 * - **dialog** (any pop-out → main): a dialog only the main window has
 *   (Intake, New session, Settings, …), opened there instead of behind
 *   nothing.
 * - **sky** / **todo** (main → that view's window): the main window was asked
 *   for the Sky (on a session) or To-do (on a target) while that view is in a
 *   window of its own: the window shows it, and is raised (`raise`). The
 *   Sky's window asks once as it opens (**sky?**), so it starts on the
 *   session the main window has focused. A **todo** with `pick` is a session
 *   picked in the main window: Decisions' window brings its card forward,
 *   unraised, and does nothing when it has none.
 * - **dock-view** (a view's window → main): its "Back to main window": the
 *   main window shows that view again (the Sky as its view, To-do's dialog)
 *   as the window closes.
 *
 * Every message is a plain object; anything else on the channel is ignored. */

import { create } from "zustand";

export const LINK_CHANNEL = "mf-window-link";

export type LinkMsg =
  | { t: "held"; titles: string[] }
  | { t: "held?" }
  | { t: "select"; title: string }
  | { t: "dialog"; name: string; target?: string | null }
  | { t: "sky"; focus?: string | null; mode?: string | null; raise?: boolean }
  | { t: "sky?" }
  | { t: "todo"; target?: string | null; pick?: boolean }
  | { t: "dock-view"; view: string };

let channel: BroadcastChannel | null = null;

function chan(): BroadcastChannel | null {
  if (channel || typeof BroadcastChannel === "undefined") return channel;
  try {
    channel = new BroadcastChannel(LINK_CHANNEL);
  } catch {
    channel = null;
  }
  return channel;
}

/** Send to every other window of the app (never to this one). */
export function postLink(m: LinkMsg): void {
  try {
    chan()?.postMessage(m);
  } catch {
    /* a closed channel: nobody to tell */
  }
}

/** A message is one of ours: an object with a known `t`. Pure. */
export function isLinkMsg(m: unknown): m is LinkMsg {
  if (!m || typeof m !== "object") return false;
  const t = (m as { t?: unknown }).t;
  switch (t) {
    case "held":
      return Array.isArray((m as { titles?: unknown }).titles);
    case "select":
      return typeof (m as { title?: unknown }).title === "string" && !!(m as { title: string }).title;
    case "dialog":
      return typeof (m as { name?: unknown }).name === "string" && !!(m as { name: string }).name;
    case "dock-view":
      return typeof (m as { view?: unknown }).view === "string";
    case "held?":
    case "sky?":
    case "sky":
    case "todo":
      return true;
    default:
      return false;
  }
}

/** Every message from the other windows; returns an unsubscribe. */
export function onLink(cb: (m: LinkMsg) => void): () => void {
  const c = chan();
  if (!c) return () => {};
  const h = (e: MessageEvent) => {
    if (isLinkMsg(e.data)) cb(e.data);
  };
  c.addEventListener("message", h);
  return () => c.removeEventListener("message", h);
}

// --------------------------------------------------------------------------- //
// The main grid's held sessions
// --------------------------------------------------------------------------- //

interface HeldState {
  /** In a pop-out: the sessions the main window's grid has on screen. */
  held: ReadonlySet<string>;
  setHeld(titles: Iterable<string>): void;
}

export const useHeld = create<HeldState>((set) => ({
  held: new Set<string>(),
  setHeld: (titles) => set({ held: new Set(titles) }),
}));

/** The main window's grid holds `title`'s terminal (a React hook). */
export function useHeldByMain(title: string): boolean {
  return useHeld((s) => s.held.has(title));
}

/** The main window's last word on what its grid holds, kept to answer a
 * window that opens later. */
let lastHeld: string[] = [];

/** Same set, same order: no message. Pure. */
export function sameTitles(a: readonly string[], b: readonly string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((t, i) => t === sb[i]);
}

/** The main window: its grid now holds `titles` (TerminalGrid calls this as
 * its visible sessions change). */
export function publishHeld(titles: readonly string[]): void {
  if (sameTitles(lastHeld, titles)) return;
  lastHeld = [...titles];
  postLink({ t: "held", titles: lastHeld });
}

export interface MainLinkHandlers {
  select(title: string): void;
  dialog(name: string, target: string | null): void;
  /** What the Sky shows here now: its window starts there. */
  sky?(): { focus: string | null; mode: string | null };
  /** A view's window gave it back: show it here. */
  dockView?(view: string): void;
}

/** The main window's half: answer "held?", and act on what the pop-outs ask.
 * Returns an uninstall. */
export function installMainLink(h: MainLinkHandlers): () => void {
  return onLink((m) => {
    if (m.t === "held?") postLink({ t: "held", titles: lastHeld });
    else if (m.t === "select") h.select(m.title);
    else if (m.t === "dialog") h.dialog(m.name, m.target ?? null);
    else if (m.t === "sky?" && h.sky) postLink({ t: "sky", ...h.sky(), raise: false });
    else if (m.t === "dock-view") h.dockView?.(m.view);
  });
}

export interface PopoutLinkHandlers {
  sky?(focus: string | null, mode: string | null, raise: boolean): void;
  /** `pick`: a session picked in the main window while Decisions is here —
   * its card comes forward when it has one; nothing else moves and the
   * window is not raised (lib/decisionsPick). */
  todo?(target: string | null, pick: boolean): void;
}

/** A pop-out's half: follow what the main grid holds, and (a view's window)
 * the main window's requests for it. Returns an uninstall. */
export function installPopoutLink(h: PopoutLinkHandlers = {}): () => void {
  const off = onLink((m) => {
    if (m.t === "held") useHeld.getState().setHeld(m.titles.filter((t) => typeof t === "string"));
    else if (m.t === "sky") h.sky?.(m.focus ?? null, m.mode ?? null, !!m.raise);
    else if (m.t === "todo") h.todo?.(m.target ?? null, !!m.pick);
  });
  postLink({ t: "held?" });
  if (h.sky) postLink({ t: "sky?" });
  return off;
}

/** Test hook: forget the cached channel and last word. */
export function _resetLinkForTests(): void {
  try {
    channel?.close();
  } catch {
    /* already closed */
  }
  channel = null;
  lastHeld = [];
  useHeld.getState().setHeld([]);
}
