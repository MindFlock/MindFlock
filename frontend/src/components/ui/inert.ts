/** The page under an open dialog is out of reach (SPEC §15.1): while
 * Settings, Incoming or any dialog is open, everything beneath it is
 * `inert` — Tab never lands there and a screen reader does not read it —
 * except what must stay reachable over a dialog:
 *
 *   - the dialog on top itself (a dialog opened over another one is the
 *     top: the one under it goes inert too, until the top one closes);
 *   - menus, pickers and popovers (`.mf-float`, drawn in <body> by ui/),
 *     so a Picker opened from a dialog works;
 *   - the notices (`.ui-toasts`: their Undo and ×) and the corner card
 *     (`.corner-card`: a session asking you, SPEC §6.6.1), which sit over
 *     every view and never take focus by themselves;
 *   - anything marked `data-keep-reachable`.
 *
 * Only elements this module made inert are given back when the dialog
 * closes; one some other code made inert stays so.
 *
 *   const release = holdInert(layerElement);   // on open
 *   release();                                 // on close
 *
 * components/Modal.tsx (Settings, Incoming: pages under the two top bars,
 * which stay reachable) and ui/Dialog (every dialog, through useModalFocus)
 * both hold it. A dialog that opens by itself and
 * leaves the keys where they are (`keepFocus`) holds nothing. */

/** What stays reachable over a dialog, besides the dialog itself. */
export const KEEP_REACHABLE = ".mf-float, .ui-toasts, .corner-card, [data-keep-reachable]";

/** The few things of an element the walk needs (a DOM Element has them). */
export interface InertNode {
  readonly children: ArrayLike<InertNode>;
  contains(other: InertNode | null): boolean;
  inert: boolean;
  readonly tagName?: string;
}

const SKIP = new Set(["SCRIPT", "STYLE", "LINK", "META", "TEMPLATE", "NOSCRIPT"]);

/** Makes inert every element under `root` that holds none of `keep`,
 * descending into those that hold one (so the notices inside the app's
 * root stay reachable while the rest of it does not). Returns the elements
 * it made inert (never one that was inert already). */
export function inertAround(root: InertNode, keep: readonly InertNode[]): InertNode[] {
  const made: InertNode[] = [];
  const walk = (parent: InertNode) => {
    for (const child of Array.from(parent.children)) {
      if (child.tagName && SKIP.has(child.tagName.toUpperCase())) continue;
      if (keep.includes(child)) continue;
      if (keep.some((k) => child.contains(k))) {
        walk(child);
        continue;
      }
      if (child.inert) continue;
      child.inert = true;
      made.push(child);
    }
  };
  walk(root);
  return made;
}

/** The open layers, oldest first: only the top one is reachable. */
const layers: Element[] = [];
let made: InertNode[] = [];
let watcher: MutationObserver | null = null;
const keepFor = new WeakMap<Element, string>();

function release() {
  for (const el of made) el.inert = false;
  made = [];
  watcher?.disconnect();
  watcher = null;
}

/** Puts the page around the top layer out of reach, again: on a layer
 * opening or closing, and when something new arrives beside it (a Picker's
 * list in <body>, the corner card in the app's root). */
function apply() {
  release();
  const top = layers[layers.length - 1];
  if (!top || typeof document === "undefined" || !document.body) return;
  const more = keepFor.get(top);
  const keep: InertNode[] = [top as unknown as InertNode, ...(Array.from(document.querySelectorAll(KEEP_REACHABLE + (more ? ", " + more : ""))) as unknown as InertNode[])];
  made = inertAround(document.body as unknown as InertNode, keep);
  if (typeof MutationObserver === "undefined") return;
  // Only the lists walked: <body> and each ancestor of a kept element.
  watcher = new MutationObserver((records) => {
    if (records.some((r) => r.addedNodes.length)) apply();
  });
  const watched = new Set<Element>([document.body]);
  for (const k of keep as unknown as Element[]) for (let p = k.parentElement; p && p !== document.body; p = p.parentElement) watched.add(p);
  for (const el of watched) watcher.observe(el, { childList: true });
}

/** The two top bars: a page drawn under them (Settings, Incoming) keeps
 * them reachable; they are not the view underneath it (SPEC §9.1). */
export const TOP_BARS = "#topbar, .mf-lower-bar";

/** Holds the page around `layer` inert until the returned function runs.
 * `alsoKeep`: a selector of more that stays reachable while it is the top. */
export function holdInert(layer: Element | null, alsoKeep?: string): () => void {
  if (!layer || typeof document === "undefined") return () => {};
  if (alsoKeep) keepFor.set(layer, alsoKeep);
  layers.push(layer);
  apply();
  return () => {
    const at = layers.lastIndexOf(layer);
    if (at >= 0) layers.splice(at, 1);
    apply();
  };
}

/** How many layers hold the page now (for the tests). */
export function inertDepth(): number {
  return layers.length;
}
