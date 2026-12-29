/** The rail holds its place when several rows go at once (the selection
 * bar's Close and Delete): what was on screen stays where it was, and the
 * keyboard goes to the next row that stays (below the first that went).
 *
 * Taken just before the rows leave (`holdRailPlace(titles)`), it notes the
 * first row on screen that stays and where it sits in the list's scroll
 * box, and the row that comes next after the ones going; `restore()`, a
 * frame after they are gone, scrolls so that row sits where it sat and
 * focuses the next one (without scrolling to it, and only when the
 * keyboard was in the list or on the page, never out of a terminal). */

export interface RailPlace {
  restore(): void;
}

const NONE: RailPlace = { restore() {} };

function scrollBox(el: HTMLElement | null): HTMLElement | null {
  for (let p = el; p; p = p.parentElement) {
    const oy = getComputedStyle(p).overflowY;
    if ((oy === "auto" || oy === "scroll") && p.scrollHeight > p.clientHeight) return p;
  }
  return null;
}

const rowOf = (list: HTMLElement, title: string) =>
  Array.from(list.querySelectorAll<HTMLElement>("li.inst[data-title]")).find((li) => li.dataset.title === title) || null;

/** The first row after the first of `going` in `order` that is not going; else the
 * one before the first. Pure. */
export function nextAfter(order: readonly string[], going: ReadonlySet<string>): string | null {
  let first = -1;
  order.forEach((t, i) => {
    if (!going.has(t)) return;
    if (first < 0) first = i;
  });
  if (first < 0) return null;
  // The first row that stays after the first one that goes: the next row
  // the eye was on, even when the picks were spread down the list.
  for (let i = first + 1; i < order.length; i++) if (!going.has(order[i])) return order[i];
  for (let i = first - 1; i >= 0; i--) if (!going.has(order[i])) return order[i];
  return null;
}

export function holdRailPlace(titles: readonly string[]): RailPlace {
  if (typeof document === "undefined") return NONE;
  const list = document.getElementById("instance-list");
  if (!list) return NONE;
  const going = new Set(titles);
  const rows = Array.from(list.querySelectorAll<HTMLElement>("li.inst[data-title]"));
  const order = rows.map((li) => li.dataset.title || "");
  const box = scrollBox(list);
  const top = box ? box.getBoundingClientRect().top : 0;
  // The first row that stays and is (at least partly) on screen.
  const anchor = rows.find((li) => !going.has(li.dataset.title || "") && li.getBoundingClientRect().bottom > top + 1);
  const anchorTitle = anchor?.dataset.title || "";
  const anchorAt = anchor ? anchor.getBoundingClientRect().top - top : 0;
  const next = nextAfter(order, going);
  const active = document.activeElement;
  const keysHere = !active || active === document.body || list.contains(active) || !!(active as HTMLElement).closest?.("#sidebar");
  return {
    restore() {
      if (box && anchorTitle) {
        const li = rowOf(list, anchorTitle);
        if (li) box.scrollTop += li.getBoundingClientRect().top - box.getBoundingClientRect().top - anchorAt;
      }
      if (next && keysHere) {
        const li = rowOf(list, next);
        if (li) {
          if (!li.hasAttribute("tabindex")) li.tabIndex = -1;
          li.focus({ preventScroll: true });
        }
      }
    },
  };
}

/** Restore `place` once the rows have left (two frames: the store's change,
 * then React's paint). */
export function restoreSoon(place: RailPlace): void {
  if (typeof requestAnimationFrame === "undefined") return place.restore();
  requestAnimationFrame(() => requestAnimationFrame(() => place.restore()));
}
