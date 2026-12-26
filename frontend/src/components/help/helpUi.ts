/** What Help has open (SPEC §5.7, §10.3; T-143, T-181): the upper bar's Help
 * menu (F1 opens it as well as a click), Report a problem…, and the open
 * view's About this page card. One small store, so the keymap, the Help
 * menu's rows and a `#<view>/about` address can open each without importing
 * the components.
 *
 * Nothing here opens by itself: every setter is called from a click, a key
 * the person pressed, or an address they followed. */

import { create } from "zustand";
import type { PageId } from "../../words";
import { useUi } from "../../state/store";

interface HelpUi {
  /** Bumped by F1: the Help menu opens (or closes, when it is open). */
  menuAsk: number;
  report: boolean;
  /** The page whose About card is open, or null. */
  about: PageId | null;
  toggleMenu(): void;
  openReport(): void;
  closeReport(): void;
  openAbout(page: PageId): void;
  closeAbout(): void;
}

export const useHelpUi = create<HelpUi>((set, get) => ({
  menuAsk: 0,
  report: false,
  about: null,
  toggleMenu: () => set({ menuAsk: get().menuAsk + 1 }),
  openReport: () => set({ report: true }),
  closeReport: () => set({ report: false }),
  openAbout: (page) => set({ about: page }),
  closeAbout: () => set({ about: null }),
}));

/** F1 (lib/keymap "help"): the Help menu; when the person took Help off
 * the upper bar (right-click › Show in the bar), the shortcut sheet. */
export function toggleHelpMenu(): void {
  if (typeof document !== "undefined" && !document.getElementById("tb-help-btn")) {
    useUi.getState().openDialogFor("shortcuts");
    return;
  }
  useHelpUi.getState().toggleMenu();
}

export function openReportProblem(): void {
  useHelpUi.getState().openReport();
}

/** The docs (SPEC §5.7 "Docs ↗"). The docs live in the repository's
 * `docs/` folder; one constant to change when the docs site is up. */
export const DOCS_ROOT = "https://github.com/MindFlock/MindFlock/tree/main/docs";
const DOCS_FILE = "https://github.com/MindFlock/MindFlock/blob/main/docs/";

/** A page of the docs ("flights.md"), or the docs' front door. */
export function docsUrl(file?: string): string {
  return file ? DOCS_FILE + file : DOCS_ROOT;
}

/** Open a page in the browser (the desktop app hands it to the system's
 * browser: electron/main.js setWindowOpenHandler). */
export function openInBrowser(url: string): void {
  if (typeof window === "undefined") return;
  window.open(url, "_blank", "noopener,noreferrer");
}
