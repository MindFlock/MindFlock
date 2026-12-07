/** todo/select.js — pick several rows of the To-do window at once.
 *
 * The rows of every list in the window (to-dos, history entries, follow-ups)
 * carry a `data-sel` key: "todo:<id>", "hist:<id>" or "fu:<id>". The way a
 * file manager does it:
 *
 *   click             the row's own action (unchanged); it also becomes the
 *                     anchor, and a selection that was there clears
 *   Ctrl/Cmd+click    add or remove one row
 *   Shift+click       every row from the anchor to this one
 *   Ctrl+Shift+click  add that range to what is selected
 *
 * The window redraws its lists from scratch; a MutationObserver paints the
 * selection back on the new rows and drops keys whose row is gone (filtered
 * out, deleted elsewhere), so a bulk action never reaches a row the person
 * cannot see. Rows waiting out a bulk delete's undo window are hidden the same
 * way. A click inside a `data-nosel` area of a row (the to-do's chat) is the
 * area's own: it neither selects nor clears, whatever the modifier keys, so
 * Shift+click can select text there and Ctrl+click can open a link. The pure
 * parts are exported for the tests. */

import { isTextEntry } from "./ui.js";

/** Keys from `anchor` to `target`, both included, in screen order. An anchor
 * that is not on screen any more counts as the target itself. */
export function rangeKeys(order, anchor, target) {
  const to = order.indexOf(target);
  if (to < 0) return [];
  let from = anchor == null ? -1 : order.indexOf(anchor);
  if (from < 0) from = to;
  const [a, b] = from <= to ? [from, to] : [to, from];
  return order.slice(a, b + 1);
}

/** The selection after a click on `target`.
 *   how: "toggle" (Ctrl/Cmd), "range" (Shift), "add-range" (Ctrl+Shift).
 * Returns {selected: Set, anchor}. A range keeps its anchor, so a second
 * Shift+click re-draws the range from the same row, as file managers do. */
export function nextSelection(order, selected, anchor, target, how) {
  const known = anchor != null && order.includes(anchor);
  if (how === "toggle") {
    const next = new Set(selected);
    if (next.has(target)) next.delete(target);
    else next.add(target);
    return { selected: next, anchor: target };
  }
  const range = rangeKeys(order, known ? anchor : target, target);
  const next = how === "add-range" ? new Set([...selected, ...range]) : new Set(range);
  return { selected: next, anchor: known ? anchor : target };
}

/** Is `node` inside a `data-nosel` area of its row? (Reads only `closest`,
 * so a plain object stands in for an element in the tests.) */
export function inNoSelect(node) {
  if (!node || typeof node.closest !== "function") return false;
  const zone = node.closest("[data-nosel]");
  if (!zone) return false;
  const row = node.closest("[data-sel]");
  // The zone must sit INSIDE the row (a zone around rows is no exception).
  return !row || (typeof row.contains === "function" ? row.contains(zone) && row !== zone : true);
}

/** "todo:ab12" → {kind: "todo", id: "ab12"}. */
export function splitKey(key) {
  const s = String(key || "");
  const at = s.indexOf(":");
  return at < 0 ? { kind: "", id: s } : { kind: s.slice(0, at), id: s.slice(at + 1) };
}

/** Words for a bulk delete: what the strip says and what the button says. */
export function deleteWords(keys) {
  const kinds = new Set(keys.map((k) => splitKey(k).kind));
  const n = keys.length;
  const noun = kinds.size === 1 && kinds.has("fu") ? (n === 1 ? "follow-up" : "follow-ups") : kinds.size === 1 && kinds.has("hist") ? (n === 1 ? "entry" : "entries") : n === 1 ? "item" : "items";
  return { button: kinds.size === 1 && kinds.has("hist") ? "Forget" : "Delete", done: (kinds.size === 1 && kinds.has("hist") ? "Forgot " : "Deleted ") + n + " " + noun };
}

/** Attach to `scope` (the window's scroll area). onChange(keys) runs after
 * every change of the selection. */
export function selectionController(scope, onChange) {
  let selected = new Set();
  let anchor = null;
  const gone = new Set();

  function rows() {
    return [...scope.querySelectorAll("[data-sel]")].filter((n) => !gone.has(n.dataset.sel) && n.getClientRects().length > 0);
  }
  function order() {
    const seen = new Set();
    const out = [];
    for (const n of rows()) {
      const k = n.dataset.sel;
      if (!seen.has(k)) {
        seen.add(k);
        out.push(k);
      }
    }
    return out;
  }
  function paint() {
    for (const n of scope.querySelectorAll("[data-sel]")) {
      const k = n.dataset.sel;
      const on = selected.has(k);
      n.classList.toggle("is-selected", on);
      n.classList.toggle("is-gone", gone.has(k));
      if (on) n.setAttribute("aria-selected", "true");
      else n.removeAttribute("aria-selected");
    }
  }
  function changed() {
    paint();
    try {
      onChange([...selected]);
    } catch (_) {
      /* the window's problem, not the selection's */
    }
  }
  function set(next, nextAnchor) {
    selected = next;
    if (nextAnchor !== undefined) anchor = nextAnchor;
    changed();
  }

  function rowOf(e) {
    const t = e.target;
    if (!t || !t.closest) return null;
    const row = t.closest("[data-sel]");
    return row && scope.contains(row) ? row : null;
  }

  function onClick(e) {
    if (e.button !== 0) return;
    const row = rowOf(e);
    if (!row || isTextEntry(e.target) || inNoSelect(e.target)) return;
    const mod = e.ctrlKey || e.metaKey;
    const key = row.dataset.sel;
    if (!e.shiftKey && !mod) {
      anchor = key;
      if (selected.size) set(new Set());
      return;
    }
    // Ours, not the row's: no expand, no checkbox tick, no session jump.
    e.preventDefault();
    e.stopPropagation();
    const how = e.shiftKey ? (mod ? "add-range" : "range") : "toggle";
    const r = nextSelection(order(), selected, anchor, key, how);
    set(r.selected, r.anchor);
    // Keep the keyboard where the pointer was.
    if (row.tabIndex >= 0 && document.activeElement !== row) row.focus({ preventScroll: true });
  }
  // Shift+mousedown would also start a text selection across the rows.
  function onMouseDown(e) {
    if (e.button !== 0 || !(e.shiftKey || e.ctrlKey || e.metaKey)) return;
    if (rowOf(e) && !isTextEntry(e.target) && !inNoSelect(e.target)) e.preventDefault();
  }

  scope.addEventListener("click", onClick, true);
  scope.addEventListener("mousedown", onMouseDown, true);

  // Redraws replace the rows: paint the new ones, drop keys that left.
  let painting = false;
  const mo =
    typeof MutationObserver === "function"
      ? new MutationObserver(() => {
          if (painting) return;
          painting = true;
          try {
            const present = new Set([...scope.querySelectorAll("[data-sel]")].map((n) => n.dataset.sel));
            const kept = new Set([...selected].filter((k) => present.has(k) && !gone.has(k)));
            if (kept.size !== selected.size) {
              selected = kept;
              changed();
            } else paint();
          } finally {
            // paint() toggles classes, which is an attribute change, not
            // childList: no loop. Reset after the observer's own records.
            painting = false;
          }
        })
      : null;
  if (mo) mo.observe(scope, { childList: true, subtree: true });

  return {
    keys: () => [...selected],
    size: () => selected.size,
    clear() {
      if (selected.size) set(new Set());
    },
    selectAll() {
      set(new Set(order()));
    },
    /** Hide rows (a bulk delete inside its undo window). */
    hide(keys) {
      for (const k of keys) gone.add(k);
      selected = new Set([...selected].filter((k) => !gone.has(k)));
      changed();
    },
    show(keys) {
      for (const k of keys) gone.delete(k);
      paint();
    },
    dispose() {
      if (mo) mo.disconnect();
      scope.removeEventListener("click", onClick, true);
      scope.removeEventListener("mousedown", onMouseDown, true);
      for (const n of scope.querySelectorAll(".is-selected, .is-gone")) n.classList.remove("is-selected", "is-gone");
    },
  };
}
