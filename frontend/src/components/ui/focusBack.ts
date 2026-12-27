/** focusBack — where focus goes when a dialog closes (SPEC §15.1).
 *
 * A dialog hands focus back to what had it when the dialog opened. A dialog
 * opened from a menu row (More › Prompts…, a session's ⋯ › Rename…) opened
 * while that row had focus; the menu then closed and its row left the page,
 * so the dialog had nothing to hand focus back to and focus fell to the
 * view's main area (the grid). The opener the person meant is the button
 * that opened the menu.
 *
 * Every open float (ui/Menu, ui/Picker, ui/Popover: `useReturnFocus` in
 * placement.ts) says here what had focus when it opened. `openerBehind`
 * walks out of those floats (a submenu's row → its menu's row → the
 * trigger), and `focusBackTarget` picks the first of the dialog's own opener
 * and that trigger that is still in the page. Shared by ui/Dialog
 * (`useModalFocus`) and components/Modal, so no caller fixes it alone.
 *
 * No React and no `document` here: vitest runs in node and tests this with
 * stand-ins. */

type FocusLike = { isConnected: boolean; tagName?: string; focus?: unknown };

type OpenFloat<E> = {
  /** Whether an element belongs to the float (a menu counts its submenus). */
  inside: (el: E) => boolean;
  /** What had focus when it opened (or the anchor it prefers to go back to). */
  opener: () => E | null;
};

const openFloats = new Set<OpenFloat<unknown>>();

/** Registers an open float; the returned function forgets it (on close). */
export function trackFloat<E>(float: OpenFloat<E>): () => void {
  const f = float as unknown as OpenFloat<unknown>;
  openFloats.add(f);
  return () => {
    openFloats.delete(f);
  };
}

/** `el` sits in an open float: the element that had focus when that float
 * opened, walked out of nested floats. Otherwise null. */
export function openerBehind<E>(el: E | null): E | null {
  let cur = el;
  let found: E | null = null;
  for (let hops = 0; cur && hops < 8; hops++) {
    let next: E | null = null;
    for (const f of openFloats) {
      if (f.inside(cur)) {
        next = f.opener() as E | null;
        break;
      }
    }
    if (!next || next === cur) break;
    found = next;
    cur = next;
  }
  return found;
}

function usable(el: FocusLike | null | undefined): boolean {
  return !!el && el.isConnected && el.tagName !== "BODY" && typeof el.focus === "function";
}

/** Where a closing dialog puts focus: its opener while that is still in the
 * page, else the trigger of the float the opener sat in, else nothing. */
export function focusBackTarget<E extends FocusLike>(opener: E | null | undefined, behind: E | null | undefined): E | null {
  if (opener && usable(opener)) return opener;
  if (behind && usable(behind)) return behind;
  return null;
}
