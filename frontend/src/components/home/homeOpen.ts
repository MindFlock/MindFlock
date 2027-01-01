/** Opening Home (in app.js: the grid's Home pane may be the first thing on
 * screen, so this decides before anything of Home is fetched). Opening the
 * app lands on Home, "Home + what needs me" (the owner's pick), unless the
 * address names a place: a session, a page, a deep link. A reload of a page
 * that named one stays there. Within a visit, a click off Home goes where it
 * was clicked (lib/wentElsewhere), and Home stays closed until opened. */

import { useEffect, useSyncExternalStore } from "react";
import { useUi, windowKey } from "../../state/store";
import { useConfig } from "../../state/queries";
import { selectWindow } from "../../lib/sessionActions";
import { HOME_TOGGLE_EVENT } from "../../lib/keymap";
import { dropHeldKeys, holdKeysForHome } from "./heldKeys";
import { onWentElsewhere } from "../../lib/wentElsewhere";
import { loadPages } from "../../lib/pagesChunk";

export const HOME_WINDOW = windowKey("home");

/** The address the page opened with, read when this module loads: the
 * app writes the view's own hash (lib/surfaceHash, `#terminals`) into a bare
 * address as soon as it mounts, before Home's config has come. */
const OPENED_AT = typeof location !== "undefined" ? location.hash : "";

/** Whether an address names a place to open on (anything but none, or
 * Home's own #home). Pure. */
export function namesPlace(hash: string): boolean {
  return !!hash && hash !== "#" && hash !== "#home";
}

/** Where Home opens: "over" the grid, large (so a terminal someone is
 * typing in never shrinks), or docked as a "tile" in it. The person's last
 * choice is kept. */
export type HomePlace = "over" | "tile";
const PLACE = "mf.home.place";

export function homePlace(): HomePlace {
  try {
    return localStorage.getItem(PLACE) === "tile" ? "tile" : "over";
  } catch {
    return "over";
  }
}

function setPlace(p: HomePlace): void {
  try {
    localStorage.setItem(PLACE, p);
  } catch {
    /* private mode: over, each time */
  }
}

/** Home's field's mode (Best place, New session, Ask Home) is part of where
 * the person was: a reload of the tab brings it back with the half-written
 * words (lib/topBoxOpen's draft). Per tab, as the address is: a new tab
 * starts at Best place. */
const MODE = "mf.home.mode";
export type FieldMode = "auto" | "new" | "ask";

export function keptHomeMode(): FieldMode {
  try {
    const m = sessionStorage.getItem(MODE);
    return m === "new" || m === "ask" ? m : "auto";
  } catch {
    return "auto";
  }
}

export function keepHomeMode(m: FieldMode): void {
  try {
    if (m === "auto") sessionStorage.removeItem(MODE);
    else sessionStorage.setItem(MODE, m);
  } catch {
    /* private mode: Best place after a reload */
  }
}

let over = false;
/** How Home open large was last closed: "back" (Escape, its ✕, the key
 * that toggles it, docking it) gives the focus back to what opened it;
 * "away" (the person went elsewhere) leaves it to where they went. */
let closedBy: "back" | "away" = "back";
const overSubs = new Set<() => void>();
function setOver(on: boolean, by: "back" | "away" = "back"): void {
  if (!on) dropHeldKeys();
  if (over === on) return;
  // Left before the config came (a row, Escape): the opening the first
  // paint decided is spent, and nothing reopens it by itself.
  if (!on && atBoot) (atBoot = false), (bootLeft = true);
  over = on;
  if (!on) {
    closedBy = by;
    leaveHomeAddress(by);
  }
  overSubs.forEach((f) => f());
}

/** Home open large is a place in the history, as New, Incoming and Settings
 * are (lib/surfaceHash): the person's open pushes one entry, #home, so Back
 * closes Home instead of leaving MindFlock, and Forward opens it again.
 * Whether the entry on screen is that one. */
let pushedHome = false;

/** The mark on an entry Home's open pushed: Back onto it, then Escape, steps
 * back over it; an entry the tab opened on (a link to #home) has none, so
 * Escape there never steps out of MindFlock. */
const PUSHED = "mfHome";

function pushHomeAddress(): void {
  try {
    if (location.hash === "#home") return;
    history.pushState({ ...(history.state || {}), [PUSHED]: true }, "", location.pathname + location.search + "#home");
    pushedHome = true;
  } catch {
    /* a sandboxed frame: the app still works */
  }
}

/** The place under Home, said in the address: Home open large sits on
 * Terminals (showHome), lib/surfaceHash's TERMINALS_HASH. */
function underHome(): string {
  return location.pathname + location.search + (useUi.getState().view === "grid" ? "#terminals" : "");
}

/** Closed: the address stops saying #home, or a reload would open it again
 * over a place the person left it for. Closed with Escape or its ✕: back
 * over the entry its open pushed, so Back after it does not land on Home's
 * address and do nothing. Closed by going elsewhere (a session's Open, a
 * row, a tab, a page): Home keeps its entry and the new place takes the next
 * one, so Back undoes that one change of place, back to Home (rule 3). A
 * view or a page pushes its own (lib/surfaceHash, while
 * lib/wentElsewhere leftHome() says so); a session on the grid under Home
 * changes no view, so its entry is pushed here once the move is done. */
function leaveHomeAddress(by: "back" | "away"): void {
  const ours = pushedHome;
  pushedHome = false;
  try {
    if (location.hash !== "#home") return;
    if (by === "back") {
      if (ours) history.back();
      else history.replaceState(history.state, "", underHome());
      return;
    }
    queueMicrotask(() => {
      try {
        if (location.hash === "#home") history.pushState(null, "", underHome());
      } catch {
        /* a sandboxed frame: the app still works */
      }
    });
  } catch {
    /* a sandboxed frame: the app still works */
  }
}

/** Whether Home open large was last closed by going elsewhere. */
export function homeLeftAway(): boolean {
  return closedBy === "away";
}

// A click elsewhere goes there (lib/wentElsewhere): a tab (Terminals too),
// a row, a link or notification, a key that does the same, Back. Home open
// large gets out of the way; its words stay in the field's draft (topBoxDraft)
// for the next time it opens, and a reload of where it went stays there (the
// address names it). The tile is a tile like any other: not touched.
onWentElsewhere(() => setOver(false, "away"));

/** The session a send is "here" in: the grid's focused session, or none
 * while Home is open large over the grid, where that session is not on
 * screen (the desktop walk: a task typed over Home was held with "Not sure
 * add-readme is on this", a session the person could not see). Home as a
 * tile leaves the grid in view, the focused tile with it. */
export function hereFor(focused: string | null): string | null {
  return over ? null : focused;
}

/** Whether Home is open over the grid. */
export function useHomeOver(): boolean {
  return useSyncExternalStore(
    (f) => {
      overSubs.add(f);
      return () => overSubs.delete(f);
    },
    () => over,
    // Drawn to a string (tests): the same flag.
    () => over
  );
}

function openTile(): void {
  const ui = useUi.getState();
  if (!ui.specialOpen.includes("home")) ui.toggleSpecial("home");
  else selectWindow(HOME_WINDOW);
}

/** Open Home where the person keeps it, or bring it forward. */
export function openHome(): void {
  showHome(true);
}

/** Opening the app on Home: decided before the first paint (main.tsx calls
 * this before React draws), so the first screen is Home, not the grid's
 * empty state or its tiles with Home landing over them a second later. Its
 * code is fetched at once, beside the sessions. useHomeKeep finishes the
 * opening (its address) once the config is in, and takes it back for a
 * guest's link; HomeOver draws nothing until then. */
let atBoot = false;
let bootLeft = false;
export function homeAtBoot(): void {
  if (namesPlace(OPENED_AT) || homePlace() !== "over") return;
  atBoot = true;
  over = true;
  if (useUi.getState().view !== "grid") useUi.getState().setView("grid");
  void loadPages().catch(() => {});
}

/** `push`: the person opened it (a row, + New, a key, a toast), so it takes
 * an entry in the history; not when MindFlock opens where it was left, nor
 * for Forward onto the entry it already has. */
function showHome(push: boolean): void {
  // Letters typed before the field has the keyboard are kept for it.
  holdKeysForHome();
  const ui = useUi.getState();
  // Incoming and Settings are pages over the view: Home opened from one
  // (its row, + New, a toast) is what the person sees, not drawn under it.
  // The page's own entry is stepped back over (lib/surfaceHash): Home takes
  // no entry of its own then, or that step would take it.
  const page = ui.openDialog === "intake" || ui.openDialog === "settings";
  if (page) ui.closeDialog();
  if (ui.view !== "grid") ui.setView("grid");
  if (homePlace() === "tile") return openTile();
  // Already open (the first screen is Home): the person asking for it again
  // (its row, a key) means its field, ready to type. Not the opening the app
  // decided before the first paint: that one still takes its entry.
  const boot = atBoot;
  atBoot = false;
  if (over && push && !boot) {
    if (typeof document !== "undefined") document.querySelector<HTMLTextAreaElement>("section.home-over .home-input")?.focus();
    return;
  }
  if (push && !page) pushHomeAddress();
  setOver(true);
}

/** Whether Home is on screen now: open large, or its tile is the grid's
 * newest window. */
export function homeOnScreen(): boolean {
  const ui = useUi.getState();
  return over || (ui.view === "grid" && ui.specialOpen.includes("home") && ui.mru[0] === HOME_WINDOW);
}

/** What + New asked Home's field for: New session chosen, with these words
 * or this project, and maybe one of Options' panels open ("schedule":
 * Incoming › Scheduled's "+ Schedule a task"). Taken once, by the field
 * (now, or when it mounts). */
export interface HomeNew {
  text?: string;
  repo?: string;
  keep?: "schedule" | "setup";
}
let wantNew: HomeNew | null = null;
const newSubs = new Set<() => void>();
/** The field listens while it is on screen; returns the removal. */
export function onHomeNew(f: () => void): () => void {
  newSubs.add(f);
  return () => void newSubs.delete(f);
}
export function takeHomeNew(): HomeNew | null {
  const w = wantNew;
  wantNew = null;
  return w;
}

/** + New, Ctrl+N and the empty states: Home's field with New session. */
export function openHomeNew(w: HomeNew = {}): void {
  wantNew = w;
  openHome();
  for (const f of [...newSubs]) f();
}

/** Home at one entry of its thread: Incoming's ticket that waits in Home
 * for a few answers (the start's `home`, its entry id). The thread brings
 * it to the middle (now, or once a poll has it); taken once. */
let wantAt: string | null = null;
const atSubs = new Set<() => void>();
export function onHomeAt(f: () => void): () => void {
  atSubs.add(f);
  return () => void atSubs.delete(f);
}
export function peekHomeAt(): string | null {
  return wantAt;
}
export function takeHomeAt(): string | null {
  const w = wantAt;
  wantAt = null;
  return w;
}
export function openHomeAt(id: string): void {
  wantAt = id || null;
  openHome();
  for (const f of [...atSubs]) f();
}

/** Ctrl+Shift+Space: Home, or away from it when it is open large. */
export function toggleHome(): void {
  if (over) setOver(false);
  else openHome();
}

/** Close Home's large view (the tile closes with its own ✕). */
export function closeHomeOver(): void {
  setOver(false);
}

/** "Dock as a tile": Home takes a place in the grid from now on. */
export function dockHome(): void {
  setPlace("tile");
  setOver(false);
  openTile();
}

/** "Open large": Home opens over the grid from now on; its tile closes. */
export function liftHome(): void {
  setPlace("over");
  const ui = useUi.getState();
  if (ui.specialOpen.includes("home")) ui.toggleSpecial("home");
  setOver(true);
}

/** Opening the app: Home, unless the address the page opened with names a
 * place (a link to #home opens it too: the phone, a note, a bookmark). Not
 * for a guest link. */
export function useHomeKeep(): void {
  const { data: config } = useConfig();
  const guest = !!config?.guest;
  useEffect(() => {
    if (config === undefined) return;
    // A guest's link: no Home (the first paint's opening is taken back).
    if (guest) {
      atBoot = false;
      return setOver(false);
    }
    // With its own entry (#home), as a person's open takes: a reload is Home
    // again, and Back closes it instead of leaving MindFlock on a fresh tab.
    if (!namesPlace(OPENED_AT) && !bootLeft) showHome(true);
  }, [guest, config !== undefined]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (guest) return;
    window.addEventListener(HOME_TOGGLE_EVENT, toggleHome);
    // Back or Forward onto Home's entry opens it again (after
    // lib/surfaceHash's own popstate, which says "went elsewhere" for every
    // Back and Forward).
    const onPop = () =>
      setTimeout(() => {
        if (location.hash !== "#home" || over) return;
        pushedHome = !!history.state?.[PUSHED];
        showHome(false);
      }, 0);
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener(HOME_TOGGLE_EVENT, toggleHome);
      window.removeEventListener("popstate", onPop);
    };
  }, [guest]);
}
