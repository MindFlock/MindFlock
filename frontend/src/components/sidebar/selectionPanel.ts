/** What is open on the selection bar, on its own so the shortcut table
 * (lib/keymap) can open the Delete question without the bar's code. */

import { create } from "zustand";

/** The bar's open panel: the message line or the Close question. In a store
 * so the head's Esc (./SelectByState) answers it before it clears. */
export type SelectionPanel = "message" | "close" | "delete" | "cleanmissing" | null;
/** The Close question's facts, while it is up. */
export type CloseAsk = { titles: string[]; risks: string[]; workers: string[] };
export const useSelectionPanel = create<{ panel: SelectionPanel; set(p: SelectionPanel): void; ask: CloseAsk | null; setAsk(a: CloseAsk | null): void }>(
  (set) => ({ panel: null, set: (panel) => set({ panel }), ask: null, setAsk: (ask) => set({ ask }) }),
);

/** The one Delete question for the selection (Delete…, the Delete key). */
export function pressDeleteMany(): void {
  useSelectionPanel.getState().set("delete");
}
