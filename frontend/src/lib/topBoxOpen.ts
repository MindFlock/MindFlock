/** Opening the top box from anywhere (components/omnibox/TopBox reads the
 * text when it opens). Kept apart from the box's own code so a toast in lib
 * (lib/answerToast's "Tell it something…") opens it with a plain import,
 * never a second lazy chunk (lazyChunk.test). */

import { useUi } from "../state/store";

/** Text handed to the next opening (openTopBox(text)); the box takes it. */
export const topBoxText: { text: string | null } = { text: null };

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
