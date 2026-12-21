/** The Router window (components/router/RouterWindow): one chat box that
 * sends each prompt to the session it belongs to (backend
 * core/prompt_router.py, docs/web-ui.md "Router"). Opened from the top bar's
 * Router button, the palette and Alt+P; never for a guest.
 *
 * This module is only the open/closed state, so the top bar, the palette and
 * the keymap can open the window without importing it (and its stylesheet,
 * whose place in the bundle follows the first import). */

import { create } from "zustand";

interface RouterUi {
  open: boolean;
  /** Bumped per open, so the box is focused each time. */
  n: number;
  show(): void;
  close(): void;
  toggle(): void;
}

export const useRouterUi = create<RouterUi>((set, get) => ({
  open: false,
  n: 0,
  show: () => set({ open: true, n: get().n + 1 }),
  close: () => set({ open: false }),
  toggle: () => (get().open ? set({ open: false }) : set({ open: true, n: get().n + 1 })),
}));

export function openRouter(): void {
  useRouterUi.getState().show();
}

export function toggleRouter(): void {
  useRouterUi.getState().toggle();
}

/** The window's name, everywhere it is offered. */
export const ROUTER_LABEL = "Router";
/** What it does, in one line (the button's tooltip, the palette's hint). */
export const ROUTER_BLURB = "Type once — it goes to the right session";
