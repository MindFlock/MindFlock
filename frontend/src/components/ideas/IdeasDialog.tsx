/** The Ideas window's door (dialog "ideas"). Ideas are a section of Your
 * list since 1.0 (SPEC §8.4.3, T-054: components/work/IdeasTab), so the
 * window is gone and every door that still asks for it — the palette's
 * "Ideas…", What's new's "Show me", an extension's `openDialogFor("ideas")`
 * — lands on Your list, scrolled to Ideas with its add box focused.
 *
 * Where each thing the window did went: the add box (Enter, Shift+Enter, a
 * multi-line paste's "Add as N ideas?") is the section's; drag and ↑/↓ are
 * the row's grip; Start now is Start (▾: another route · Schedule it… ·
 * Delete); Running in <session> opens it; Again puts a done idea back in
 * line (under Done · N); Delete of a started or done idea is its ⋯; the
 * status line is the head line; "Pick up ideas by myself" is the switch
 * "Start ideas by themselves when usage is low" and its three limits are
 * behind the head line's Change… (and in Settings › New work › Ideas). */

import { useEffect } from "react";
import { useUi } from "../../state/store";
import { openIdeas } from "../work/IdeasTab";

export function IdeasDialog() {
  const open = useUi((s) => s.openDialog === "ideas");
  useEffect(() => {
    if (!open) return;
    useUi.getState().closeDialog();
    openIdeas();
  }, [open]);
  return null;
}
