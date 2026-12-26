/** Customize: the layout editors live in Settings › Appearance › Layout now
 * (SPEC §9.3, T-070: one home each). This module keeps what the old window
 * owned and every door to it working:
 *
 *  - `openDialogFor("customize")` (the sidebar footer's ⚙ Customize, the
 *    palette's "Customize…", Extensions' "Arrange bars…", a tile's "Customize
 *    header") still names it: CustomizeDialog draws nothing and hands off to
 *    Appearance › Layout on the card the person asked for (`customizePage`:
 *    Sidebar, or Tile head for "pane");
 *  - `resetLayout`, what each card's "Reset to default" does, with its Undo.
 *
 * The pages themselves are SidebarBarsPicker and PaneHeaderPicker, drawn in
 * the cards by settings/screens/Layout.tsx. */

import { useEffect } from "react";
import { useUi } from "../../state/store";
import { openLayout } from "./openLayout";

type UiState = ReturnType<typeof useUi.getState>;

/** Reset one Customize page to its defaults and hand back the undo: it
 * restores exactly what that page showed just before. A sidebar whose bars
 * were the defaults stays on the defaults (so the calm first hour can still
 * extend them); a chosen set is re-applied bar by bar. */
export function resetLayout(page: "pane" | "sidebar", get: () => UiState = useUi.getState): () => void {
  const ui = get();
  if (page === "pane") {
    const prev = ui.paneHeader;
    ui.setPaneHeader(null);
    return () => get().setPaneHeader(prev);
  }
  const hidden = new Set(ui.hiddenBars);
  const { barsExplicit, barOrder, showFilter } = ui;
  ui.resetSidebarBars();
  return () => {
    get().setBarOrder(barOrder);
    get().setShowFilter(showFilter);
    if (!barsExplicit) return;
    for (const k of new Set([...hidden, ...get().hiddenBars])) {
      if (hidden.has(k) !== get().hiddenBars.has(k)) get().toggleBarHidden(k);
    }
  };
}

export function CustomizeDialog() {
  const open = useUi((s) => s.openDialog === "customize");
  const page = useUi((s) => s.customizePage);
  useEffect(() => {
    if (open) openLayout(page === "pane" ? "pane" : "sidebar");
  }, [open, page]);
  return null;
}
