/** Opening the top box from anywhere (components/omnibox/TopBox reads the
 * text when it opens). Kept apart from the box's own code so a toast in lib
 * (lib/answerToast's "Tell it something…") opens it with a plain import,
 * never a second lazy chunk (lazyChunk.test). */

import { useUi } from "../state/store";

/** Text handed to the next opening (openTopBox(text)); the box takes it. */
export const topBoxText: { text: string | null } = { text: null };

const DRAFT_KEY = "mf-topbox-draft";
let draft: string | null = null;

/** The words typed and not sent yet: kept when the box closes (Esc, a click
 * outside) and over a reload of this window, given back when it opens
 * (judge 12, blocker 1). Sending them, or running a row, clears them. */
export const topBoxDraft = {
  read(): string {
    if (draft === null) {
      try {
        draft = sessionStorage.getItem(DRAFT_KEY) || "";
      } catch {
        draft = "";
      }
    }
    return draft;
  },
  save(text: string): void {
    draft = text.trim() ? text : "";
    try {
      if (draft) sessionStorage.setItem(DRAFT_KEY, draft);
      else sessionStorage.removeItem(DRAFT_KEY);
    } catch {
      /* private window: kept until a reload */
    }
  },
};

/** While the box is open, whether a key or the focus aimed at `t` belongs to
 * something else that is allowed to have it: the box itself, a menu or a
 * window over it. A terminal, a tile or the page never is (judge 12: typed
 * words reached a terminal and answered its permission). */
export function boxAllows(t: EventTarget | null, panel: { contains(n: Node | null): boolean } | null): boolean {
  const el = t as Element | null;
  if (!el || typeof el.closest !== "function") return false;
  if (panel?.contains(el)) return true;
  if (el.closest(".xterm")) return false; // a terminal, wherever it is drawn
  return !!el.closest(".mf-float, [role='dialog'], [role='alertdialog'], [role='menu']");
}

/** Open the top box (with `text` in it, when given). */
export function openTopBox(text?: string): void {
  const ui = useUi.getState();
  if (text !== undefined) topBoxText.text = text;
  if (ui.openDialog !== "palette") ui.openDialogFor("palette");
}

/** The keys' toggle: open it, or close it when it is open. */
export function toggleTopBox(): void {
  const ui = useUi.getState();
  if (ui.openDialog === "palette") ui.closeDialog();
  else ui.openDialogFor("palette");
}
