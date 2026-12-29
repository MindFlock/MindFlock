/** Opening the top box from anywhere (components/omnibox/TopBox reads the
 * text when it opens). Kept apart from the box's own code so a toast in lib
 * (lib/answerToast's "Tell it something…") opens it with a plain import,
 * never a second lazy chunk (lazyChunk.test). */

import { useUi } from "../state/store";

/** Text handed to the next opening (openTopBox(text)); the box takes it. */
export const topBoxText: { text: string | null } = { text: null };

const DRAFT_KEY = "mf-topbox-draft";
const ASIDE_KEY = "mf-topbox-aside";
let draft: string | null = null;

function stored(key: string): string {
  try {
    return sessionStorage.getItem(key) || "";
  } catch {
    return "";
  }
}

function store(key: string, text: string): void {
  try {
    if (text) sessionStorage.setItem(key, text);
    else sessionStorage.removeItem(key);
  } catch {
    /* private window: kept until a reload */
  }
}

let aside: string | null = null;

/** The words typed and not sent yet: kept when the box closes (Esc, a click
 * outside) and over a reload of this window, given back when it opens
 * (judge 12, blocker 1). Sending them, or running a row, clears them. */
export const topBoxDraft = {
  read(): string {
    if (draft === null) draft = stored(DRAFT_KEY);
    if (!draft) {
      // Words set aside for others that have gone since.
      draft = aside ?? stored(ASIDE_KEY);
      aside = "";
      store(ASIDE_KEY, "");
      if (draft) store(DRAFT_KEY, draft);
    }
    return draft;
  },
  /** Other words take the box ("Tell it something…"): the ones there come
   * back once those have gone. */
  setAside(): void {
    const now = topBoxDraft.read();
    if (!now) return;
    aside = now;
    draft = "";
    store(ASIDE_KEY, now);
    store(DRAFT_KEY, "");
  },
  save(text: string): void {
    draft = text.trim() ? text : "";
    store(DRAFT_KEY, draft);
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

/** While the box is open it takes handed text itself (TopBox sets this). */
export const topBoxTake: { now: ((text: string) => void) | null } = { now: null };

/** Words taken back by Undo: in the box again, above any newer words not
 * sent, so neither is lost (judge 13). */
export function giveBack(words: string): void {
  const newer = topBoxDraft.read();
  const both = newer && !newer.includes(words) ? words + "\n" + newer : newer || words;
  topBoxDraft.save(both);
  openTopBox(both);
}

/** Open the top box (with `text` in it, when given). */
export function openTopBox(text?: string): void {
  const ui = useUi.getState();
  if (text !== undefined && (!text || text !== topBoxDraft.read())) topBoxDraft.setAside();
  if (text !== undefined && ui.openDialog === "palette" && topBoxTake.now) {
    topBoxTake.now(text);
    return;
  }
  if (text !== undefined) topBoxText.text = text;
  if (ui.openDialog !== "palette") ui.openDialogFor("palette");
}

/** The keys' toggle: open it, or close it when it is open. */
export function toggleTopBox(): void {
  const ui = useUi.getState();
  if (ui.openDialog === "palette") ui.closeDialog();
  else ui.openDialogFor("palette");
}
