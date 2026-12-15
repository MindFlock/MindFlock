/** Full-history overlay — browse a pane's whole tmux scrollback like a page.
 *
 * The live terminals mirror tmux: scrolled-back content is repainted in place
 * (tmux copy-mode), so an xterm drag-selection can never extend past the top
 * of the screen — the highlight is anchored to screen cells that tmux
 * rewrites underneath it. This overlay is the answer: it fetches the pane's
 * complete history (GET /api/instances/{title}/history, which falls back to
 * the provider transcript for alt-screen TUIs) and renders it as native DOM
 * text, so scrolling, drag-selecting past the viewport edge, and copying all
 * behave exactly like a web page.
 *
 * Opened from the pane header's history button or by drag-selecting past the
 * top edge of a live terminal (see attachDragHistoryGesture in
 * lib/terminals). Esc or the × closes it. Copy mirrors the terminals' house
 * rule: release the drag and the selection is already on the clipboard; the
 * bar's "Copy all" puts the whole history there — the same copy as the pane
 * header's copy button (lib/paneHistory).
 *
 * Ctrl+F on a terminal opens it straight into find mode (and Ctrl+F inside it
 * focuses the find box): the search runs over the WHOLE history, not just
 * the screen, highlights every hit, and teleports to the current one like a
 * browser's find bar. */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { copyText } from "../../lib/clipboard";
import { copyPaneHistory, fetchPaneHistory, historyForClipboard } from "../../lib/paneHistory";
import { type DragScreenCtx } from "../../lib/terminals";
import { FIND_MAX, findAll, pickStart, stepMatch } from "../../lib/textFind";
import { toast } from "../../lib/toast";
import { pollWhileVisible } from "./visiblePoll";

/** Caret under a viewport point, across the two DOM APIs. */
function caretAt(x: number, y: number): { node: Node; offset: number } | null {
  const doc = document as Document & {
    caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
  };
  if (doc.caretRangeFromPoint) {
    const r = doc.caretRangeFromPoint(x, y);
    return r ? { node: r.startContainer, offset: r.startOffset } : null;
  }
  if (doc.caretPositionFromPoint) {
    const p = doc.caretPositionFromPoint(x, y);
    return p ? { node: p.offsetNode, offset: p.offset } : null;
  }
  return null;
}

function occurrences(text: string, needle: string): number[] {
  const out: number[] = [];
  let i = text.indexOf(needle);
  while (i >= 0 && out.length < 50) {
    out.push(i);
    i = text.indexOf(needle, i + 1);
  }
  return out;
}

/** Locate the terminal's in-progress selection inside the captured history,
 * returning the offset of the end the drag started from (bottom end for a
 * top-edge drag, top end for a bottom-edge drag).
 *
 * The screen selection rarely matches the capture verbatim: xterm pads each
 * row to the terminal width, the capture joins wrapped rows into one long
 * line (capture-pane -J), and a drag past the bottom edge sweeps up the tmux
 * status line, which is not pane content at all. So after trying the exact
 * string, anchor on the first (bottom edge) / last (top edge) trimmed
 * selection line that exists in the capture — a trimmed visual row is always
 * a contiguous substring of its (possibly joined) captured line — using the
 * neighbouring line to pick between duplicate hits. Falls back to the tail
 * when nothing matches (alt-screen TUIs serve the provider transcript, whose
 * text differs from the screen). */
function findAnchor(
  text: string,
  sel: string,
  edge: "top" | "bottom",
  ctx: DragScreenCtx | null,
  // The TUI's pinned-prompt row at gesture time ("❯ …"): the prompt that
  // governs the visible section. The last-resort anchor — tool output on a
  // TUI screen never reaches the transcript, but its prompt does.
  ghost: string | null
): { anchor: number; matched: boolean; frac?: number } {
  // Best case: locate the whole visible screen block in the capture. It has
  // far more signal than the selection alone, and knowing which captured
  // line was which screen row lets the overlay open with the content parked
  // exactly where the reader left it (same viewport fraction).
  if (ctx) {
    const tLines = text.split("\n");
    const starts: number[] = [];
    let off = 0;
    for (const l of tLines) {
      starts.push(off);
      off += l.length + 1;
    }
    const usable: Array<[number, string]> = [];
    ctx.screen.forEach((s, r) => {
      const t = s.trim();
      // Require real words, not just length: TUI chrome rows (╭───╮ borders,
      // ─── separators) are long but can never match the capture/transcript,
      // and they were crowding real text out of the candidate slots.
      if (t.length >= 4 && (t.match(/[A-Za-z0-9]/g) || []).length >= 4)
        usable.push([r, t]);
    });
    if (usable.length >= 2) {
      // Base candidates: longest lines first (most distinctive), but try
      // several — the longest screen line is often the tmux status bar,
      // which is not pane content and has no hits at all.
      const candidates = [...usable]
        .sort((a, b) => b[1].length - a[1].length)
        .slice(0, 8);
      // The capture's last screen-worth of lines is the CURRENT frame. A
      // scrolled-back TUI redraws OLD content there, so pure recency would
      // anchor on that tail copy — a dead end for downward drags, with the
      // TUI's bottom chrome right below it. On score ties, prefer a match
      // that lies BEFORE the live frame; the tail copy only wins when it is
      // the sole occurrence (a live, unscrolled screen).
      const liveTailStart = Math.max(0, tLines.length - ctx.rows - 2);
      let bestJ = -1,
        bestScore = -1,
        bestBase = 0;
      for (const base of candidates) {
        // Scan from the end (latest first) — re-run commands leave identical
        // earlier copies in the history, and recency breaks those ties.
        const hits: number[] = [];
        for (let j = tLines.length - 1; j >= 0 && hits.length < 50; j--)
          if (tLines[j].includes(base[1])) hits.push(j);
        for (const j of hits) {
          let score = 0;
          for (const [r, s] of usable) {
            if (r === base[0]) continue;
            // ±3 lines of slack: capture-pane -J collapses wrapped rows (and
            // a TUI's transcript fallback wraps/paces lines differently), so
            // screen-row deltas only approximate captured-line deltas.
            const at = j + (r - base[0]);
            for (let d = -3; d <= 3; d++) {
              const tl = tLines[at + d];
              if (tl && tl.includes(s)) {
                score++;
                break;
              }
            }
          }
          const beats =
            score > bestScore ||
            (score === bestScore &&
              bestJ >= liveTailStart &&
              j < liveTailStart);
          if (beats) {
            bestScore = score;
            bestJ = j;
            bestBase = base[0];
          }
        }
      }
      if (bestJ >= 0 && bestScore >= Math.min(2, usable.length - 1)) {
        let line = Math.max(
          0,
          Math.min(tLines.length - 1, bestJ + (ctx.row - bestBase))
        );
        // Row deltas drift by one per wrapped screen line between the base
        // and the anchor (the capture joins wraps) — snap to the anchor
        // row's own content nearby when it's distinctive enough.
        const rowText = (ctx.screen[ctx.row] || "").trim();
        if (rowText.length >= 4 && (rowText.match(/[A-Za-z0-9]/g) || []).length >= 4) {
          for (const d of [0, -1, 1, -2, 2, -3, 3]) {
            const tl = tLines[line + d];
            if (tl && tl.includes(rowText)) {
              line += d;
              break;
            }
          }
        }
        return {
          anchor: starts[line] + Math.min(ctx.col, tLines[line].length),
          matched: true,
          frac: ctx.rows > 0 ? ctx.row / ctx.rows : undefined,
        };
      }
    }
  }
  if (sel) {
    const exact = text.lastIndexOf(sel);
    if (exact >= 0)
      return { anchor: edge === "bottom" ? exact : exact + sel.length, matched: true };
    const lines = sel
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => l.length >= 4);
    if (edge === "top") lines.reverse();
    for (let i = 0; i < lines.length; i++) {
      const hits = occurrences(text, lines[i]);
      if (!hits.length) continue;
      let hit = hits[hits.length - 1];
      const buddy = lines[i + 1];
      if (hits.length > 1 && buddy) {
        for (const h of hits) {
          const near =
            edge === "bottom"
              ? text.slice(h, h + lines[i].length + buddy.length + 400)
              : text.slice(Math.max(0, h - buddy.length - 400), h + lines[i].length);
          if (near.includes(buddy)) {
            hit = h;
            break;
          }
        }
      }
      return {
        anchor: edge === "bottom" ? hit : hit + lines[i].length,
        matched: true,
      };
    }
  }
  // Section fallback via the pinned prompt: anchor just past its end — the
  // beginning of the section the reader was inside. Whitespace-stripped
  // matching, since the row is width-wrapped and the transcript is not.
  if (ghost) {
    const want = ghost.replace(/[…]+\s*$/, "").replace(/\s+/g, "");
    if (want.length >= 12) {
      const map: number[] = [];
      let stripped = "";
      for (let i = 0; i < text.length; i++) {
        const c = text.charCodeAt(i);
        if (c !== 32 && c !== 10 && c !== 13 && c !== 9) {
          stripped += text[i];
          map.push(i);
        }
      }
      const j = stripped.lastIndexOf(want);
      if (j >= 0) {
        return {
          anchor: map[Math.min(j + want.length - 1, map.length - 1)] + 1,
          matched: true,
          frac: 0.15,
        };
      }
    }
  }
  return { anchor: text.length, matched: false };
}

// CSS Custom Highlight API (Chromium 105+, so every Electron we ship): paints
// the hits without splitting the <pre>'s single text node, which the drag
// continuation and caretAt both rely on. Absent (older browsers, jsdom), find
// falls back to selecting the current hit.
type HighlightRegistry = { set(name: string, h: unknown): void; delete(name: string): void };
function highlightRegistry(): HighlightRegistry | null {
  const reg = (globalThis as { CSS?: { highlights?: HighlightRegistry } }).CSS?.highlights;
  return reg && typeof (globalThis as { Highlight?: unknown }).Highlight === "function"
    ? reg
    : null;
}
function makeHighlight(ranges: Range[]): unknown {
  const H = (globalThis as unknown as { Highlight: new (...r: Range[]) => unknown }).Highlight;
  return new H(...ranges);
}
// Highlight names are document-global and several panes can each have an
// overlay open, so every overlay's ranges are pooled under the two names
// (styled in HistoryOverlay.css) instead of each one clobbering the others.
const FIND_HL = "hist-find";
const FIND_HL_CUR = "hist-find-cur";
const findHits = new Map<symbol, Range[]>();
const findCur = new Map<symbol, Range>();
function syncFindHighlights() {
  const reg = highlightRegistry();
  if (!reg) return;
  const all = [...findHits.values()].flat();
  const cur = [...findCur.values()];
  if (all.length) reg.set(FIND_HL, makeHighlight(all));
  else reg.delete(FIND_HL);
  if (cur.length) reg.set(FIND_HL_CUR, makeHighlight(cur));
  else reg.delete(FIND_HL_CUR);
}

// Last-fetched history per pane, so a reopen renders instantly and the fresh
// capture replaces it when it lands (stale-while-revalidate, like DiffTab).
const histCache = new Map<string, string>();
const HIST_CACHE_MAX = 8;

/** A pane's full scrollback as plain text — the overlay's load and Copy all
 * (shared with the pane header's copy button: lib/paneHistory). */
const fetchHistory = fetchPaneHistory;

/** Whether the overlay's document-level keys (Escape, Ctrl+F, F3, Ctrl+↑/↓)
 * are for it: focus is inside the pane that holds `overlayEl` (or the
 * overlay itself, outside a pane), or nothing has focus (`active` is the
 * body / null). Focus in a dialog, the sidebar or another pane is not. Pure
 * over its two elements, for the node tests. */
export function keysAreOurs(active: Element | null, overlayEl: Element | null): boolean {
  if (!active || active.tagName === "BODY") return true;
  if (!overlayEl) return false;
  const home = overlayEl.closest(".pane") || overlayEl.parentElement || overlayEl;
  return home.contains(active);
}

export function HistoryOverlay({
  title,
  pane,
  dragSelection,
  dragEdge,
  dragCtx,
  dragGhost,
  initialPos,
  initialFind,
  onClose,
}: {
  title: string;
  pane: "agent" | "shell";
  /** Non-null when opened by the drag-past-the-edge gesture, holding whatever
   * the terminal had selected when the overlay took over: the same drag
   * continues here — selection extends and the view auto-scrolls while the
   * button stays down. Null when opened from the header button or wheel. */
  dragSelection: string | null;
  /** Which terminal edge the gesture crossed: "top" extends the selection
   * upward from its end, "bottom" extends downward from its start. */
  dragEdge: "top" | "bottom";
  /** Visible-screen snapshot at gesture time (see DragScreenCtx) — lets the
   * overlay open with the content parked where the reader left it. */
  dragCtx: DragScreenCtx | null;
  /** The TUI's pinned-prompt row at gesture time — anchor of last resort
   * when the visible rows (tool output) aren't in the transcript. */
  dragGhost: string | null;
  /** Where the view opens: the tail by default, the very top for Ctrl+↑. */
  initialPos: "top" | "bottom";
  /** Defined = open with the find bar focused, prefilled with this (Ctrl+F
   * on the terminal passes its one-line selection, like a browser does). */
  initialFind?: string;
  onClose: () => void;
}) {
  // The transcript keeps Claude Code's own layout (markers, gutter, its hard
  // wraps): an agent pane running it copies the text instead (agentCopy).
  const forClipboard = (text: string) => historyForClipboard(text, title, pane);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState("");
  const scrollRef = useRef<HTMLDivElement | null>(null);
  // Scroll intent for the NEXT text commit: "bottom" follows the tail, "top"
  // starts at the beginning (Ctrl+↑), {fromTop} keeps the reader's absolute
  // position (a refresh landing while they browse — new output appends at
  // the END, so distance-from-top is what holds their text still). Applied
  // in the layout effect — scrollHeight is only correct after React commits
  // the new text.
  const pendingScroll = useRef<"top" | "bottom" | { fromTop: number } | null>(
    initialPos
  );

  const load = useCallback(async () => {
    const key = title + " " + pane;
    let t: string;
    try {
      t = await fetchHistory(title, pane);
    } catch (e) {
      setError((e as Error).message || "history fetch failed");
      return;
    }
    setError("");
    histCache.delete(key);
    histCache.set(key, t);
    while (histCache.size > HIST_CACHE_MAX)
      histCache.delete(histCache.keys().next().value!);
    // Fresh capture replacing what's shown: follow the tail if the reader is
    // there, otherwise hold their text still (fromTop). A still-pending
    // initial intent ("top"/"bottom" not yet applied) wins.
    const el = scrollRef.current;
    if (pendingScroll.current == null) {
      const atBottom =
        !el || el.scrollHeight - el.scrollTop - el.clientHeight < 8;
      pendingScroll.current = atBottom ? "bottom" : { fromTop: el!.scrollTop };
    }
    setText(t);
  }, [title, pane]);

  useEffect(() => {
    // Cached history renders instantly; the fetch below revalidates it.
    pendingScroll.current = initialPos;
    setText(histCache.get(title + " " + pane) ?? null);
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, title, pane]);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    const want = pendingScroll.current;
    if (!el || want == null || text == null) return;
    pendingScroll.current = null;
    el.scrollTop =
      want === "top" ? 0 : want === "bottom" ? el.scrollHeight : want.fromTop;
  }, [text]);

  // Live tail: re-capture every few seconds while open, so the page never
  // goes stale — scrolling to the bottom always reaches the present. Skipped
  // while the reader is mid-press or has text selected (a refresh would
  // shift the text under their highlight). Rests while the page is hidden
  // (each tick re-captures the whole scrollback) and catches up when shown.
  useEffect(() => {
    return pollWhileVisible(() => {
      if (pressAt.current) return;
      // Same reason while searching: a refresh that trims the top of the
      // history shifts every hit, and the one being read jumps away.
      if (findQueryRef.current) return;
      const sel = window.getSelection?.();
      if (sel && !sel.isCollapsed && sel.toString().trim()) return;
      load();
    }, 3000);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  // --- Mid-drag continuation --------------------------------------------
  // Opened by the gesture, the button may still be down. Track it from mount
  // (history takes a beat to fetch; a released button must not start a
  // phantom drag), and suppress the scroller's own copy-on-release when the
  // continuation's finish handler already copied.
  const buttonDown = useRef(dragSelection != null);
  const suppressElementCopy = useRef(false);
  useEffect(() => {
    if (dragSelection == null) return;
    const up = () => {
      buttonDown.current = false;
    };
    window.addEventListener("mouseup", up, true);
    return () => window.removeEventListener("mouseup", up, true);
  }, [dragSelection]);

  const contStarted = useRef(false);
  useEffect(() => {
    if (text == null || dragSelection == null || contStarted.current) return;
    contStarted.current = true;
    const el = scrollRef.current;
    const node = el?.querySelector("pre")?.firstChild;
    if (!el || !node || node.nodeType !== Node.TEXT_NODE) return;
    // Anchor where the terminal drag started: for a top-edge drag that is
    // the bottom end of what was already selected, for a bottom-edge drag
    // the top end. Falls back to the tail when nothing matched (alt-screen
    // TUIs serve the provider transcript, whose text differs from the
    // screen).
    const { anchor, matched, frac } = findAnchor(
      text,
      dragSelection,
      dragEdge,
      dragCtx,
      dragGhost
    );
    // Bring the anchor into view — with the terminal scrolled back, the
    // selection lives mid-history and the default tail-follow would teleport
    // the reader away from it. When the screen block was located, park the
    // anchor at the same viewport fraction it had in the terminal, so the
    // page reads as "didn't move"; otherwise leave room to grow in the drag
    // direction. Runs even if the button was already released: the reader's
    // place matters either way.
    if (matched) {
      try {
        const r = document.createRange();
        r.setStart(node, Math.min(anchor, text.length));
        r.collapse(true);
        const rr = r.getBoundingClientRect();
        const er = el.getBoundingClientRect();
        const park = frac ?? (dragEdge === "bottom" ? 0.3 : 0.7);
        el.scrollTop += rr.top - (er.top + er.height * park);
      } catch {
        /* keep the tail position */
      }
    }
    if (!buttonDown.current) return; // released before the history arrived
    let live = true;
    let raf = 0;
    // Until the first real mousemove, assume the pointer sits just past the
    // edge that fired, so scrolling starts at once.
    const rect0 = el.getBoundingClientRect();
    let px = rect0.left + rect0.width / 2;
    let py = dragEdge === "bottom" ? rect0.bottom + 24 : rect0.top - 24;
    const extend = () => {
      const r = el.getBoundingClientRect();
      const c = caretAt(
        Math.max(r.left + 4, Math.min(r.right - 4, px)),
        Math.max(r.top + 4, Math.min(r.bottom - 4, py))
      );
      const sel = window.getSelection();
      if (!c || !sel) return;
      try {
        sel.setBaseAndExtent(node, anchor, c.node, c.offset);
      } catch {
        /* caret landed outside the text node tree */
      }
    };
    // Browser-style edge autoscroll: scrolling starts while the pointer is
    // still INSIDE the view but near its edge (EDGE px), speeding up the
    // further past the threshold it goes — holding on the last visible line
    // must keep scrolling, not require pushing outside the pane.
    const EDGE = 24;
    const tick = () => {
      if (!live) return;
      const r = el.getBoundingClientRect();
      const topZone = r.top + EDGE;
      const bottomZone = r.bottom - EDGE;
      if (py < topZone) el.scrollTop -= Math.min(64, 4 + (topZone - py) * 0.3);
      else if (py > bottomZone) el.scrollTop += Math.min(64, 4 + (py - bottomZone) * 0.3);
      extend();
      raf = requestAnimationFrame(tick);
    };
    const onMove = (ev: MouseEvent) => {
      px = ev.clientX;
      py = ev.clientY;
    };
    const stop = () => {
      live = false;
      cancelAnimationFrame(raf);
      window.removeEventListener("mousemove", onMove, true);
      window.removeEventListener("mouseup", finish, true);
    };
    const finish = () => {
      stop();
      suppressElementCopy.current = true;
      setTimeout(() => {
        const s = forClipboard(window.getSelection()?.toString() || "");
        if (s.trim())
          copyText(s).then((ok) => {
            if (ok) toast("Copied " + s.length + " chars");
          });
        suppressElementCopy.current = false;
      }, 0);
    };
    window.addEventListener("mousemove", onMove, true);
    window.addEventListener("mouseup", finish, true);
    raf = requestAnimationFrame(tick);
    return stop;
  }, [text, dragSelection, dragEdge, dragCtx, dragGhost]);

  // --- Find (Ctrl+F) ------------------------------------------------------
  const [findOpen, setFindOpen] = useState(initialFind !== undefined);
  const [query, setQuery] = useState(initialFind ?? "");
  // The current hit, tagged with the hit list it indexes: a new list (query
  // typed, history reloaded) makes a stale index read as "none" until the
  // pick effect below chooses again, instead of pointing at a stranger.
  const [pick, setPick] = useState<{ m: number[]; i: number }>({ m: [], i: -1 });
  const findRef = useRef<HTMLInputElement | null>(null);
  // Read by the live-tail timer, which must not refresh under an active find.
  const findQueryRef = useRef("");
  useEffect(() => {
    findQueryRef.current = findOpen ? query : "";
  }, [findOpen, query]);
  const matches = useMemo(
    () => (findOpen && text ? findAll(text, query) : []),
    [findOpen, text, query]
  );
  const cur = pick.m === matches ? pick.i : -1;
  // Offset of the hit we're on, so refining the query ("foo" → "foob")
  // stays on it instead of hopping to another one in view.
  const curOff = useRef<number | null>(null);
  // Scroll only when the reader moved (typed, stepped) — not on re-renders.
  const reveal = useRef(false);
  const id = useMemo(() => Symbol("hist-find"), []);

  const textNode = (): Text | null => {
    const n = scrollRef.current?.querySelector("pre")?.firstChild;
    return n && n.nodeType === Node.TEXT_NODE ? (n as Text) : null;
  };
  const hitRange = (node: Text, off: number) => {
    const r = document.createRange();
    r.setStart(node, Math.min(off, node.length));
    r.setEnd(node, Math.min(off + query.length, node.length));
    return r;
  };

  // New hit list (query typed, history loaded): land on the hit nearest the
  // reader — the one they were on, else the last one above the bottom of
  // the view (see pickStart).
  useEffect(() => {
    if (!matches.length) {
      setPick({ m: matches, i: -1 });
      return;
    }
    let anchor = curOff.current;
    if (anchor == null) {
      anchor = text?.length ?? 0;
      const el = scrollRef.current;
      const node = textNode();
      if (el && node) {
        const r = el.getBoundingClientRect();
        const c = caretAt(r.right - 12, r.bottom - 6);
        if (c && c.node === node) anchor = c.offset;
      }
    }
    reveal.current = true;
    setPick({ m: matches, i: pickStart(matches, anchor) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matches]);

  // Paint every hit.
  useEffect(() => {
    const node = textNode();
    if (node && matches.length) findHits.set(id, matches.map((o) => hitRange(node, o)));
    else findHits.delete(id);
    syncFindHighlights();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matches, id]);

  // Paint the current hit and teleport to it.
  useEffect(() => {
    const node = textNode();
    const el = scrollRef.current;
    if (!node || !el || cur < 0) {
      if (pick.m === matches) curOff.current = null;
      findCur.delete(id);
      syncFindHighlights();
      return;
    }
    curOff.current = matches[cur];
    const r = hitRange(node, matches[cur]);
    findCur.set(id, r);
    syncFindHighlights();
    if (!reveal.current) return;
    reveal.current = false;
    const rr = r.getBoundingClientRect();
    const er = el.getBoundingClientRect();
    if (rr.top < er.top + 24 || rr.bottom > er.bottom - 24)
      el.scrollTop += rr.top - (er.top + er.height / 2);
    if (!highlightRegistry()) {
      // No Highlight API: select the hit so it still shows.
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(r);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pick, matches, id]);

  useEffect(
    () => () => {
      findHits.delete(id);
      findCur.delete(id);
      syncFindHighlights();
    },
    [id]
  );

  const step = (dir: 1 | -1) => {
    if (!matches.length) return;
    reveal.current = true;
    setPick((p) => (p.m.length ? { m: p.m, i: stepMatch(p.i, dir, p.m.length) } : p));
  };
  const openFind = () => {
    setFindOpen(true);
    // Mounting the input happens on the next commit when it was closed.
    setTimeout(() => {
      findRef.current?.focus();
      findRef.current?.select();
    }, 0);
  };
  const stepRef = useRef(step);
  stepRef.current = step;

  // Esc closes; Ctrl+↑ / Ctrl+↓ jump to the very top / bottom; Ctrl+F finds,
  // F3 / Ctrl+G step UP to older hits (Shift = newer) — the same direction
  // as Enter here and in the in-place PaneFindBar: you start at the bottom. Capture-phase so
  // neither the focused xterm nor the global keymap sees the keystrokes.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Only while focus is in THIS pane (or nowhere — on the body): Escape
      // in a dialog closes the dialog, Ctrl+F in Settings is its own search
      // (the guard PaneFindBar uses).
      if (!keysAreOurs(document.activeElement, scrollRef.current)) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
        return;
      }
      const mod = (e.ctrlKey || e.metaKey) && !e.altKey;
      if (mod && (e.key === "f" || e.key === "F")) {
        e.preventDefault();
        e.stopPropagation();
        openFind();
        return;
      }
      if (e.key === "F3" || (mod && (e.key === "g" || e.key === "G"))) {
        e.preventDefault();
        e.stopPropagation();
        stepRef.current(e.shiftKey ? 1 : -1);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
        e.preventDefault();
        e.stopPropagation();
        const el = scrollRef.current;
        if (el) el.scrollTop = e.key === "ArrowUp" ? 0 : el.scrollHeight;
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onClose]);

  // Same contract as the terminals: drag to select, release to copy.
  const copyOnRelease = () => {
    if (suppressElementCopy.current) return; // continuation already copied
    setTimeout(() => {
      const sel = forClipboard(window.getSelection?.()?.toString() || "");
      if (!sel.trim()) return;
      copyText(sel).then((ok) => {
        if (ok) toast("Copied " + sel.length + " chars");
      });
    }, 0);
  };

  // Click semantics, matching what hands already expect from text: a click
  // with text highlighted just deselects (you stay right where you are); a
  // click with nothing highlighted returns to the live terminal. A drag is
  // never a click (movement check), and the gesture's own release can't
  // trigger this (its mousedown landed on the terminal, so no press start is
  // recorded here).
  const pressAt = useRef<{ x: number; y: number; hadSelection: boolean } | null>(null);
  // The whole history to the clipboard: what is already loaded, or a fresh
  // fetch when nothing has arrived yet.
  const copyAll = () => void copyPaneHistory(title, pane, text);

  const onRootMouseDown = (e: React.MouseEvent) => {
    // The header (find box, its buttons) is chrome, not page: a click there
    // must neither deselect nor count as "return to live".
    if (e.button !== 0 || (e.target as HTMLElement).closest?.(".hist-bar")) {
      pressAt.current = null;
      return;
    }
    const sel = window.getSelection?.();
    const hadSelection = !!(sel && !sel.isCollapsed && sel.toString().trim());
    // Shift+click extends the selection from what's already highlighted to
    // the click point (the release copies it, per the house rule). Done by
    // hand: our collapse-on-press below would otherwise eat the browser's
    // native extension.
    if (e.shiftKey && hadSelection && sel) {
      e.preventDefault();
      const c = caretAt(e.clientX, e.clientY);
      if (c) {
        try {
          sel.extend(c.node, c.offset);
        } catch {
          /* caret outside the text node tree */
        }
      }
      pressAt.current = null; // never a "return" click
      return;
    }
    pressAt.current = {
      x: e.clientX,
      y: e.clientY,
      hadSelection,
    };
    // Pressing on already-selected text would start a native text
    // drag-and-drop, silently keeping the OLD selection (and re-copying it on
    // release). Collapse first so every new drag selects afresh — which is
    // also the "click deselects" half of the contract above.
    sel?.removeAllRanges();
  };
  const onRootMouseUp = (e: React.MouseEvent) => {
    const p = pressAt.current;
    pressAt.current = null;
    if (!p || e.button !== 0) return;
    if (Math.abs(e.clientX - p.x) > 4 || Math.abs(e.clientY - p.y) > 4) return;
    if (p.hadSelection) return; // this click's job was deselecting
    // After the browser settles: if the click somehow produced a selection
    // (double-click word select settling late), it wasn't a "return" click.
    setTimeout(() => {
      const sel = window.getSelection?.();
      if (sel && !sel.isCollapsed && sel.toString().trim()) return;
      onClose();
    }, 0);
  };

  return (
    <div
      className="hist-overlay"
      role="region"
      aria-label="Full pane history"
      onMouseDown={onRootMouseDown}
      onMouseUp={onRootMouseUp}
      onDragStart={(e) => e.preventDefault()}
    >
      <div className="hist-bar">
        <span className="hist-title">
          Full {pane === "shell" ? "terminal" : "agent"} history
        </span>
        {findOpen ? (
          <div className="hist-find" role="search">
            <input
              ref={findRef}
              type="text"
              autoFocus
              autoComplete="off"
              spellCheck={false}
              placeholder="Find in history"
              aria-label="Find in history"
              value={query}
              onFocus={(e) => e.currentTarget.select()}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  step(e.shiftKey ? 1 : -1);
                }
              }}
            />
            <span className="hist-find-count" aria-live="polite">
              {!query
                ? ""
                : !matches.length
                  ? text === null
                    ? "…"
                    : "No results"
                  : `${cur + 1} / ${matches.length >= FIND_MAX ? FIND_MAX + "+" : matches.length}`}
            </span>
            <button
              type="button"
              className="hist-find-btn"
              title="Older match (Enter)"
              aria-label="Older match"
              disabled={!matches.length}
              onClick={() => step(-1)}
            >
              ↑
            </button>
            <button
              type="button"
              className="hist-find-btn"
              title="Newer match (Shift+Enter)"
              aria-label="Newer match"
              disabled={!matches.length}
              onClick={() => step(1)}
            >
              ↓
            </button>
          </div>
        ) : null}
        <button
          type="button"
          className="btn btn-secondary btn-sm hist-copy"
          title="Copy this pane's whole history to the clipboard"
          onClick={copyAll}
        >
          Copy all
        </button>
        <span className="hist-hint">
          {findOpen
            ? "Enter older · Shift+Enter newer · Esc returns to live"
            : "drag to select · release to copy · Ctrl+F find · Ctrl+↑/↓ top/bottom · click or Esc returns to live"}
        </span>
      </div>
      <div className="hist-scroll" ref={scrollRef} onMouseUp={copyOnRelease}>
        {error ? (
          <div className="hist-msg error">{error}</div>
        ) : text === null ? (
          <div className="hist-msg">Loading history…</div>
        ) : text.trim() ? (
          <pre>{text}</pre>
        ) : (
          <div className="hist-msg">No history yet.</div>
        )}
      </div>
    </div>
  );
}
