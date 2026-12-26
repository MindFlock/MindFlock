/* Opening What's new by hand, on its own so a caller that only needs the
 * opener (a toast, the bell) does not pull WhatsNew.tsx and its stylesheet
 * forward in the bundle: the built CSS follows import order. */

import { useUi } from "../../state/store";
import { reopenEntries } from "../../lib/whatsNew";
import { MOVED_MARK, movedIsTheNews } from "../../lib/whatMoved";
import { RELEASES } from "../../whatsNew/releases";
import { useWhatsNew } from "./seen";

/** Somebody who updated from 0.x: What moved was shown to them (the synced
 * mark), or is due or open now. */
export function updatedFrom0x(): boolean {
  return useUi.getState().toursSeen.includes(MOVED_MARK) || useWhatsNew.getState().moved !== "none";
}

/** Open What moved (SPEC §14.4) by hand. */
export function openWhatMoved(): void {
  useUi.getState().closeDialog();
  useWhatsNew.setState({ moved: "shown" });
}

/** Open What's new by hand: the latest release's entries. Closes whatever
 * dialog it was opened from (Settings → Help), so a "Show me" lands clean.
 * For somebody who updated from 0.x it opens as What moved (SPEC §5.7: Help ›
 * What's new; the logo; the palette), the sheet they saw once, until a
 * release after 1.0 has notes of its own (movedIsTheNews). */
export function openWhatsNew(): void {
  const entries = reopenEntries(RELEASES, useWhatsNew.getState().running);
  if (movedIsTheNews(updatedFrom0x(), entries)) return openWhatMoved();
  if (!entries.length) return;
  useUi.getState().closeDialog();
  useWhatsNew.getState().open(entries);
}
