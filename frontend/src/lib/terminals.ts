/** Terminal registry — xterm instances live OUTSIDE React.
 *
 * A terminal must never be torn down by a re-render: each one owns a detached
 * container <div> that a React pane adopts via ref (appendChild moves it
 * without disturbing xterm). Terminals are created on first use, survive
 * re-renders and tab switches, and are disposed only when their pane is
 * explicitly closed (grid membership change) or their session dies.
 *
 * Faithful port of app.js mkTerm + section 13 (mouse-reporting suppression,
 * copy-on-select, SGR wheel synthesis, touch scroll) — see the originals'
 * comments for the full why; the short version: tmux runs `mouse on`, which
 * would normally hand the mouse to the app and break native selection, so we
 * swallow the DECSET mouse enables and synthesize wheel events ourselves. */

import { addText, useHubUi } from "./hub";
import { errMsg } from "./format";
import { stateWord, waitWord } from "../words";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "@xterm/addon-web-links";
import { toast } from "./toast";
import { noteTyped } from "./typedPrompt";
import { askRow, rowHandedTo, rowHandoffKey, rowOnScreen } from "./rowHandoff";
import { attachFileDrop, copyText, pasteClipboard } from "./clipboard";
import { agentCopyText, runsClaudeCode } from "./agentCopy";
import { quoteBarCol } from "./claudeCopy";
import { findQuoteBlock, quoteBlockText, quoteFromTranscript } from "./quoteBlock";
import { apiText } from "../api/client";
import { controlNotice, HELD_CLOSE, PAUSED_CLOSE, setTermStall, showTermNotice, stallNotice } from "./wsTerm";
import { heldKeys } from "./heldKeys";
import { LIVE_FRAME, scrollFrame, setScrolledBack } from "./scrolledBack";
import { ansiPalette, SELECTION_DARK, SELECTION_LIGHT, withStateColours } from "./termPalette";
import { onTermFontChange, restyleTerm, TERM_FONT_FAMILY, termFontSize } from "./terminalFont";

export type TermKind = "agent" | "shell";

export interface TermHandle {
  term: Terminal;
  container: HTMLDivElement;
  connect(): void;
  doFit(): void;
  /** `keep`: its screen is kept as the session's last screen (a terminal
   * let go only to make room; see keepScreen). */
  dispose(keep?: boolean): void;
  /** Send raw data straight to the PTY (voice dictation etc.); false when
   * the socket isn't open. */
  send(data: string): boolean;
  /** Try again now: after the error retries ran out ("failed"), from a
   * "Can't reach" cover, or once a waiting worker was started early. A
   * socket already open or opening is left alone. */
  retry(): void;
  /** The last "[error] …" the server sent, for the "failed" cover. */
  readonly error: string;
  /** While "waiting": what for — "turn" (an ordered worker before its turn)
   * or "memory" (a sleeper's wake waits in the launch gate: memory is short,
   * or other agents are starting first). "" otherwise. */
  readonly waitingFor: "" | "turn" | "memory";
  /** When this terminal lost its socket (or, before the first attach, when
   * it was made); 0 while a socket is open. The pane's cover turns into
   * "Can't reach the session" after UNREACHABLE_MS of it. */
  readonly downSince: number;
  /** Re-assert this viewport's size to tmux even if unchanged on this
   * connection. Sessions run `window-size latest`, so ANOTHER attached
   * client (a second browser, a phone, a stale tab) can yank the window to
   * its own size; the "only send on change" guard in doFit then leaves this
   * pane drawing at the wrong width forever. Called when this client is the
   * one being looked at (focus / tab visible), so the window follows the
   * client you're using instead of the last one to attach. */
  resync(): void;
  /** Live connection state:
   * "connecting" | "connected" | "disconnected" | "error" | "gone" | "paused".
   * "paused" = the server refused the agent socket because the session is
   * paused (close code 4423): final, like "gone" — the pane shows its Paused
   * placeholder, and getTerm builds a fresh terminal once it is resumed.
   * "held" = the same for a session held offline after a crash (close code
   * 4424): the pane shows its Held placeholder (Start), never a retry.
   * "waiting" = an ordered worker whose turn hasn't come (close code 4410):
   * it checks again every WAITING_RETRY_MS, and the pane covers it with
   * "Waiting its turn" and Start now.
   * "failed" = the server answered ERROR_RETRY_LIMIT attempts in a row with
   * an error (the shell couldn't start, the attach failed or timed out):
   * no more tries until the pane's Retry.
   * "connected" means attached: set by the first PTY bytes, not the open
   * (the server accepts every socket before it decides).
   * "connecting" is only the pre-first-attach state; reconnects stay
   * "disconnected" so status UIs keep signalling a real outage. */
  readonly state: string;
  onState?: (state: string) => void;
  /** Fired once when the first PTY bytes arrive (hide the loading cover). */
  onBoot?: () => void;
  /** True once the first PTY bytes arrived. onBoot fires only once per
   * terminal lifetime, so a pane that remounts (grid drag/reorder) must read
   * this to know the cover should already be hidden. */
  readonly booted: boolean;
  /** Fired when a selection drag pushes past the top or bottom of the
   * terminal — the "keep dragging and more content loads" webpage gesture.
   * The pane answers by opening its full-history overlay (an xterm selection
   * can't extend into tmux history: tmux repaints scrolled content in place,
   * under the highlight's screen-cell anchors). Receives whatever the
   * terminal had selected so far, which edge fired, and a snapshot of the
   * visible screen (plus where the selection's anchor end sits in it), so
   * the overlay can continue the same selection seamlessly — positioned so
   * the content stays where the reader left it — while the button is still
   * held. */
  onHistoryDrag?: (selection: string, edge: "top" | "bottom", ctx?: DragScreenCtx) => void;
  /** Fired (debounced) with the terminal's top visible row after each
   * repaint. The pane watches it for the agent TUI's own pinned-prompt row
   * ("❯ …" while scrolled back) so the desktop prompt bar can mirror that
   * contextual text and mask the duplicate row. */
  onTopRow?: (text: string) => void;
}

/** The visible screen at gesture time: its rows (right-trimmed), and the
 * viewport row/column of the selection end the drag started from. */
export interface DragScreenCtx {
  screen: string[];
  rows: number;
  row: number;
  col: number;
}

// ---------------------------------------------------------------------------
// Theme
// ---------------------------------------------------------------------------

function cssVar(name: string, fallback: string): string {
  try {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  } catch {
    return fallback;
  }
}

let colourCtx: CanvasRenderingContext2D | null | undefined;

/** A colour token as #rrggbb, or "" when it can't be read. A custom property
 * reads back as written (`color-mix(…)` unevaluated), which xterm can't
 * parse, so a 1 px canvas paints it and the pixel says what it is. */
function cssColour(name: string): string {
  try {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    if (!v) return "";
    colourCtx ??= document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    const ctx = colourCtx;
    if (!ctx) return "";
    const unset = "#010203";
    ctx.fillStyle = unset;
    ctx.fillStyle = v;
    if (ctx.fillStyle === unset) return ""; // not a colour this canvas reads
    ctx.clearRect(0, 0, 1, 1);
    ctx.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
    if (a < 255) return "";
    return "#" + [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");
  } catch {
    return "";
  }
}

export function termTheme() {
  const light = document.documentElement.classList.contains("light");
  return {
    background: cssVar("--term-bg", light ? "#ffffff" : "#0f1117"),
    foreground: cssVar("--term-fg", light ? "#1f2430" : "#d7dae3"),
    cursor: cssVar("--accent", "#7d56f4"),
    selectionBackground: light ? SELECTION_LIGHT : SELECTION_DARK,
    ...withStateColours(ansiPalette(light), cssColour),
  };
}

/** Re-apply the theme to every live terminal (theme/appearance change). */
export function rethemeAll() {
  const theme = termTheme();
  for (const entry of registry.values()) {
    for (const h of [entry.agent, entry.shell]) {
      if (h) h.term.options.theme = theme;
    }
  }
}

// ---------------------------------------------------------------------------
// Mouse-reporting suppression + copy-on-select + wheel (port of section 13)
// ---------------------------------------------------------------------------

const MOUSE_MODES = [1000, 1001, 1002, 1003, 1004, 1005, 1006, 1015, 1016];

function disableAppMouseReporting(term: Terminal) {
  try {
    const parser = (term as unknown as { parser?: { registerCsiHandler?: Function } }).parser;
    if (!parser?.registerCsiHandler) return;
    const swallow = (params: Array<number | number[]>) => {
      if (!params || !params.length) return false;
      for (const raw of params) {
        const p = typeof raw === "number" ? raw : raw[0];
        if (MOUSE_MODES.indexOf(p) === -1) return false;
      }
      return true; // handled -> xterm's built-in never activates mouse mode
    };
    parser.registerCsiHandler({ prefix: "?", final: "h" }, swallow);
    parser.registerCsiHandler({ prefix: "?", final: "l" }, swallow);
  } catch {
    /* parser API moved: leave defaults */
  }
}

const QUOTE_TIP = "Click the bar to copy this whole quote";

/** In a Claude Code agent pane, the bar in front of a blockquote's rows
 * ("▎ ") is a link: clicking it copies the whole quote as clean prose, without
 * the bars or the wrapping (lib/quoteBlock) — the rows on screen, or, when the
 * quote runs off the screen's edge, the whole quote from the session's
 * transcript. Hovering it shows a pointer and says so. */
function attachQuoteCopy(host: HTMLElement, term: Terminal, session?: string) {
  let saved: string | null = null;
  try {
    term.registerLinkProvider({
      provideLinks(y, callback) {
        const buf = term.buffer.active;
        const bar = runsClaudeCode(session) ? quoteBarCol(buf.getLine(y - 1)?.translateToString(true) ?? "") : -1;
        if (bar < 0) return callback(undefined);
        callback([
          {
            // The bar and the space after it (buffer ranges are 1-based).
            range: { start: { x: bar + 1, y }, end: { x: bar + 2, y } },
            text: "▎",
            decorations: { pointerCursor: true, underline: false },
            hover: () => {
              if (saved === null) saved = host.title;
              host.title = QUOTE_TIP;
            },
            leave: () => {
              if (saved !== null) host.title = saved;
              saved = null;
            },
            activate: () => {
              // The screen only: the wheel scrolls tmux, never xterm, so the
              // rows above it are leftovers of earlier repaints, not the quote.
              const b = term.buffer.active;
              const top = b.viewportY;
              const block = findQuoteBlock(
                (i) => b.getLine(top + i)?.translateToString(true),
                term.rows,
                y - 1 - top
              );
              const shown = block ? quoteBlockText(block, term.cols) : "";
              if (!block || !shown) return;
              term.clearSelection();
              // Running off the screen's edge, the rest of it is gone from the
              // terminal: take the whole quote from the transcript instead.
              const whole: Promise<string | null> =
                block.cut && session
                  ? apiText(`/api/instances/${encodeURIComponent(session)}/history?pane=agent`).then(
                      (md) => quoteFromTranscript(md, shown),
                      () => null
                    )
                  : Promise.resolve(shown);
              void whole.then((text) =>
                copyText(text || shown).then((ok) => {
                  if (!ok) toast("Couldn't copy the quote");
                  else if (text) toast("Copied quote");
                  else toast("Copied the part of the quote on screen");
                })
              );
            },
          },
        ]);
      },
    });
  } catch {
    /* no link API (a test double): no quote links */
  }
}

export function attachCopyOnSelect(
  host: HTMLElement,
  term: Terminal,
  opts: { session?: string; agent?: boolean; canSend?: () => boolean }
) {
  disableAppMouseReporting(term);
  try {
    term.loadAddon(new WebLinksAddon((_ev, uri) => window.open(uri, "_blank")));
  } catch {
    /* link provider unavailable: skip */
  }
  host.title =
    "Drag to select · release to copy · Ctrl+V / right-click pastes (text or image) · wheel scrolls · Ctrl+Shift+C";
  const interactive = !term.options.disableStdin;
  const session = opts.session;
  if (interactive) {
    host.title += " · drop / paste files to upload";
    // The same wiring the assistant window gets (clipboard.attachFileDrop): one
    // gesture, one implementation, so the two cannot drift apart again.
    attachFileDrop(host, term, session, opts.canSend);
  }
  // Capture the selection continuously (a TUI repaint can wipe the highlight
  // right after mouse-up) and copy the captured value on release/right-click.
  let captured = "";
  let capturedCol = 0;
  const startCol = () => term.getSelectionPosition()?.start.x ?? 0;
  term.onSelectionChange(() => {
    const s = term.getSelection();
    if (s && s.trim()) {
      captured = s;
      capturedCol = startCol();
    }
  });
  if (opts.agent) attachQuoteCopy(host, term, session);
  // Claude Code draws its own gutter and wraps its own rows: an agent pane
  // copies the text, not the layout (see claudeCopy / agentCopy).
  const forClipboard = (text: string, col: number) =>
    opts.agent ? agentCopyText(text, session, term.cols, col) : text;
  // Cmd+C / Ctrl+C / the Edit menu's Copy go through the browser's copy
  // event, which xterm answers with its raw selection: answer it first.
  host.addEventListener(
    "copy",
    (ev) => {
      const live = term.getSelection();
      if (!opts.agent || !live || !live.trim() || !ev.clipboardData) return;
      ev.clipboardData.setData("text/plain", forClipboard(live, startCol()));
      ev.preventDefault();
      ev.stopPropagation();
    },
    true
  );
  function doCopy(): boolean {
    const live = term.getSelection();
    const isLive = !!(live && live.trim());
    const sel = forClipboard(isLive ? live : captured, isLive ? startCol() : capturedCol);
    if (sel && sel.trim()) {
      copyText(sel).then((ok) => {
        if (!ok) return;
        // With Shared files open, the copy offers to keep the text there too
        // (a snippet every session can use) — never otherwise: copying is
        // too frequent for an action toast each time.
        if (useHubUi.getState().open)
          toast("Copied " + sel.length + " chars", {
            action: {
              label: "Add to Shared files",
              ariaLabel: "Add the selected text to Shared files as a snippet",
              onClick: () =>
                void addText(sel)
                  .then((it) => toast("Added a snippet to Shared files — " + it.ref))
                  .catch((err) => toast("Couldn't add it to Shared files: " + errMsg(err))),
            },
          });
        else toast("Copied " + sel.length + " chars");
      });
      return true;
    }
    return false;
  }
  host.addEventListener("mousedown", (e) => {
    if (e.button === 0) captured = "";
  });
  host.addEventListener("mouseup", (e) => {
    if (e.button === 0) setTimeout(doCopy, 0);
  });
  host.addEventListener("contextmenu", (e) => {
    // The Menu key with the keyboard handed over by a row click is the row's
    // (lib/rowHandoff), never a paste into the agent.
    if (e.button !== 2 && rowHandoffKey({ key: "ContextMenu" }, session)) {
      e.preventDefault();
      return;
    }
    if (term.options.disableStdin) {
      if (doCopy()) e.preventDefault();
      return;
    }
    e.preventDefault();
    pasteClipboard(term, session, opts.canSend);
  });
  term.attachCustomKeyEventHandler((ev) => {
    // F2 and the Menu key right after a click on this session's row are the
    // row's (rename, its menu), not the agent's (lib/rowHandoff).
    // F2 renames only a row that is drawn; with the sidebar hidden it stays
    // the terminal's, so no key is kept for a name box that never comes.
    const handed = rowHandoffKey(ev, session);
    const forRow = handed === "rename" && !rowOnScreen(session || rowHandedTo()) ? null : handed;
    if (forRow) {
      ev.preventDefault();
      if (ev.type === "keydown") askRow(forRow);
      return false;
    }
    const mod = ev.ctrlKey || ev.metaKey;
    if (ev.type === "keydown" && mod && ev.shiftKey && (ev.key === "C" || ev.key === "c")) {
      if (doCopy()) {
        ev.preventDefault();
        return false;
      }
    }
    // Ctrl+V: don't forward ^V to the PTY — returning false WITHOUT
    // preventDefault lets the browser fire native paste on xterm's textarea;
    // the capture-phase paste listener above routes it.
    if (
      ev.type === "keydown" &&
      mod &&
      !ev.shiftKey &&
      !ev.altKey &&
      (ev.key === "v" || ev.key === "V") &&
      !term.options.disableStdin
    ) {
      return false;
    }
    // Let native (centered) zoom handle Ctrl/Cmd +/-/0.
    if (mod && !ev.altKey) {
      const c = ev.code;
      if (
        c === "Equal" ||
        c === "Minus" ||
        c === "Digit0" ||
        c === "NumpadAdd" ||
        c === "NumpadSubtract" ||
        c === "Numpad0"
      ) {
        return false;
      }
    }
    return true;
  });
}

// Wheel speed: thirds of a line (0.33…3); tmux -N counts whole lines, so the
// settings loader stores the residual ratio here (see Settings → scroll speed).
let wheelDamping = 1;
export function setWheelDamping(speed: number) {
  wheelDamping = speed / Math.max(1, Math.round(speed));
}

export function attachWheelScroll(host: HTMLElement, term: Terminal, getWs: () => WebSocket | null) {
  function cellHeight() {
    return host.getBoundingClientRect().height / (term.rows || 24) || 16;
  }
  function sendWheel(clientX: number, clientY: number, up: boolean, count: number): boolean {
    const ws = getWs();
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    const rect = host.getBoundingClientRect();
    const cols = term.cols || 80,
      rows = term.rows || 24;
    const cellW = rect.width / cols || 8,
      cellH = rect.height / rows || 16;
    const col = Math.max(1, Math.min(cols, Math.floor((clientX - rect.left) / cellW) + 1));
    const row = Math.max(1, Math.min(rows, Math.floor((clientY - rect.top) / cellH) + 1));
    const btn = up ? 64 : 65;
    let seq = "";
    for (let i = 0; i < count; i++) seq += "\x1b[<" + btn + ";" + col + ";" + row + "M";
    ws.send(seq);
    return true;
  }
  let wheelAcc = 0,
    wheelAt = 0;
  host.addEventListener(
    "wheel",
    (ev) => {
      if (!ev.deltaY) return;
      const ws = getWs();
      if (!ws || ws.readyState !== WebSocket.OPEN) return; // no PTY -> xterm scrolls
      const raw = ev.deltaMode === 1 ? ev.deltaY : ev.deltaY / cellHeight();
      const now = ev.timeStamp || performance.now();
      if (now - wheelAt > 250 || (wheelAcc && Math.sign(wheelAcc) !== Math.sign(raw)))
        wheelAcc = 0;
      wheelAt = now;
      wheelAcc += raw * wheelDamping;
      const lines = Math.min(8, Math.floor(Math.abs(wheelAcc)));
      if (lines) {
        const up = wheelAcc < 0;
        wheelAcc += up ? lines : -lines;
        sendWheel(ev.clientX, ev.clientY, up, lines);
      }
      ev.preventDefault();
      ev.stopPropagation();
    },
    { capture: true, passive: false }
  );

  // Touch: translate a clearly-vertical one-finger drag into SGR wheel ticks
  // (natural-scrolling direction); taps still focus, horizontal is untouched.
  host.style.touchAction = "none";
  let touchLast: { x: number; y: number } | null = null;
  let touchScrolling = false;
  host.addEventListener(
    "touchstart",
    (ev) => {
      if (ev.touches.length !== 1) {
        touchLast = null;
        return;
      }
      touchLast = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      touchScrolling = false;
    },
    { capture: true, passive: true }
  );
  host.addEventListener(
    "touchmove",
    (ev) => {
      if (!touchLast || ev.touches.length !== 1) return;
      const t = ev.touches[0];
      const dy = t.clientY - touchLast.y,
        dx = t.clientX - touchLast.x;
      if (!touchScrolling) {
        if (Math.abs(dy) < 8 || Math.abs(dy) <= Math.abs(dx)) return;
        touchScrolling = true;
      }
      const TOUCH_SCROLL_MULT = 3; // 1:1 finger-to-line feels glacial (see mobile.js)
      const lines = Math.floor((Math.abs(dy) * TOUCH_SCROLL_MULT) / cellHeight());
      if (lines > 0) {
        if (!sendWheel(t.clientX, t.clientY, dy > 0, Math.min(24, lines))) return;
        touchLast = { x: t.clientX, y: t.clientY };
      }
      ev.preventDefault();
      ev.stopPropagation();
    },
    { capture: true, passive: false }
  );
  host.addEventListener(
    "touchend",
    () => {
      touchLast = null;
      touchScrolling = false;
    },
    { capture: true, passive: true }
  );
}

// Drag-past-the-edge → history gesture. A left-button drag that starts in
// the terminal and holds past its top (or bottom) edge for a beat reads as
// "keep scrolling, I want more than the screen holds" — the browser gesture
// for extending a selection beyond the viewport. We can't honor it in xterm
// (tmux repaints history in place, so the selection anchors point at
// rewritten cells); instead it fires once per drag and the pane opens the
// full-history overlay. The hold delay keeps an overshoot while selecting an
// edge line from triggering it.
/** How far INSIDE each edge the gesture arms. Both zones reach inward, and
 * for the same reason: a drag that runs out of screen comes to rest ON the
 * edge row, not past the container. Downward that row is the tmux status bar;
 * upward it is the top line, where the selection visibly stops growing —
 * exactly the moment the reader is asking for more than the screen holds.
 * Requiring the pointer to LEAVE the element made both gestures nearly
 * impossible to hit; the top one, the one people actually reach for, was
 * unreachable in practice, since nothing tells you to keep dragging up into
 * the pane header. The hold delay is what keeps an ordinary overshoot from
 * firing it. */
export const DRAG_EDGE_ZONE = 18;

/** Which edge zone a pointer at ``y`` is in, or null for the middle. Pure, so
 * the geometry that decides whether the gesture is reachable at all can be
 * tested without a DOM. */
export function dragEdgeAt(
  y: number,
  r: { top: number; bottom: number },
  zone: number = DRAG_EDGE_ZONE
): "top" | "bottom" | null {
  if (y < r.top + zone) return "top";
  if (y > r.bottom - zone) return "bottom";
  return null;
}

export function attachDragHistoryGesture(
  host: HTMLElement,
  fire: (edge: "top" | "bottom") => void
) {
  const HOLD_MS = 220;
  host.addEventListener("mousedown", (down: MouseEvent) => {
    if (down.button !== 0) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onMove = (ev: MouseEvent) => {
      const edge = dragEdgeAt(ev.clientY, host.getBoundingClientRect());
      if (edge && timer === undefined) {
        timer = setTimeout(() => {
          cleanup();
          fire(edge);
        }, HOLD_MS);
      } else if (!edge && timer !== undefined) {
        clearTimeout(timer);
        timer = undefined;
      }
    };
    const cleanup = () => {
      if (timer !== undefined) clearTimeout(timer);
      window.removeEventListener("mousemove", onMove, true);
      window.removeEventListener("mouseup", cleanup, true);
    };
    window.addEventListener("mousemove", onMove, true);
    window.addEventListener("mouseup", cleanup, true);
  });
}

// ---------------------------------------------------------------------------
// Terminal handle (port of mkTerm) + registry
// ---------------------------------------------------------------------------

/** When the person last typed into each session's terminals (ms). The ask
 * pop-up (lib/ask.ts) stays down for a session you are typing to. */
const typedAt = new Map<string, number>();

/** When the person last typed into `title`'s terminals (ms; 0 = never). */
export function lastTypedAt(title: string): number {
  return typedAt.get(title) || 0;
}

/** Who hears the person's own keys into an agent terminal (the tile's
 * "This looks like …" hint, dispatch/tileHint): called after the keys went
 * to the agent, never before and never in their way. */
const agentKeyListeners = new Set<(title: string, data: string) => void>();

/** Hear the keys a person types into any agent terminal. */
export function onAgentKeys(fn: (title: string, data: string) => void): () => void {
  agentKeyListeners.add(fn);
  return () => agentKeyListeners.delete(fn);
}

// ---------------------------------------------------------------------------
// The last screen: a terminal attached afresh is not blank while it attaches
// ---------------------------------------------------------------------------
//
// A session further back than the parked ones (PARKED_MAX) gets a new xterm
// and a new socket when it is shown again, and the server's attach takes a
// moment (about 170 ms measured): the pane was a spinner on an empty
// background on every such switch. When a terminal that has drawn something
// is disposed, a still copy of its screen is kept (the DOM clone freezeTerm
// uses: it looks the same); the next terminal made for that session shows
// the copy until its own first bytes are painted. A copy is a few rows of
// DOM, and only the most recent KEEPSAKE_MAX are kept.

/** How many disposed terminals' last screens are kept. */
export const KEEPSAKE_MAX = 6;
/** The longest a last screen stands in for a terminal that has not drawn:
 * past it the pane's own "Loading session…" cover says what is happening. */
export const KEEPSAKE_MS = 3000;

const keepsakes = new Map<string, HTMLElement>();
const keepsakeKey = (title: string, wsPath: string) => title + "\u0000" + wsPath;

/** `order` (oldest first) after `key` is kept: it is the newest, and the
 * oldest beyond `max` are dropped. Pure, for the node tests. */
export function keepsakePlan(order: readonly string[], key: string, max: number = KEEPSAKE_MAX): { order: string[]; drop: string[] } {
  const next = order.filter((k) => k !== key).concat(key);
  const over = Math.max(0, next.length - Math.max(0, max));
  return { order: next.slice(over), drop: next.slice(0, over) };
}

function keepScreen(title: string, wsPath: string, el: HTMLElement | undefined) {
  if (!el) return;
  let snap: HTMLElement;
  try {
    snap = el.cloneNode(true) as HTMLElement;
  } catch {
    return;
  }
  snap.querySelectorAll("textarea").forEach((t) => t.remove());
  snap.setAttribute("aria-hidden", "true");
  snap.classList.add("term-keepsake");
  const key = keepsakeKey(title, wsPath);
  const { drop } = keepsakePlan([...keepsakes.keys()], key);
  keepsakes.delete(key);
  keepsakes.set(key, snap);
  for (const k of drop) keepsakes.delete(k);
}

/** Forget a session's last screens: it was closed, and a new session under
 * the same name must not open on the old one's screen. */
export function forgetScreens(title: string) {
  for (const k of [...keepsakes.keys()]) if (k.startsWith(title + "\u0000")) keepsakes.delete(k);
}

/** The titles|kinds with a last screen kept, oldest first (tests). */
export function keptScreens(): readonly string[] {
  return [...keepsakes.keys()];
}

function makeTerm(
  title: string,
  wsPath: string,
  interactive: boolean
): TermHandle {
  const container = document.createElement("div");
  container.className = "term-container";
  const term = new Terminal({
    cursorBlink: interactive,
    fontSize: termFontSize(),
    theme: termTheme(),
    disableStdin: !interactive,
    fontFamily: TERM_FONT_FAMILY,
    // 2000 lines: full history lives in tmux ("Copy all" → /history); with up
    // to 9 panes × 2 terminals, oversized buffers were the dominant heap cost.
    scrollback: 2000,
    macOptionClickForcesSelection: true,
  });
  const fit = new FitAddon();
  term.loadAddon(fit);
  term.open(container);
  // This session's last screen, until this terminal has drawn its own.
  // It sits in a box of no height at the top of the container, so it lies
  // over the terminal without moving it (FitAddon measures the container).
  const keptScreen = keepsakes.get(keepsakeKey(title, wsPath)) || null;
  let keepsake: HTMLElement | null = null;
  if (keptScreen) {
    keepsake = document.createElement("div");
    keepsake.className = "term-keepsake-box";
    keepsake.appendChild(keptScreen);
  }
  let keepsakeTimer: ReturnType<typeof setTimeout> | undefined;
  const dropKeepsake = () => {
    if (keepsakeTimer) clearTimeout(keepsakeTimer);
    keepsakeTimer = undefined;
    keepsake?.remove();
    keepsake = null;
  };
  if (keepsake) {
    keepsakes.delete(keepsakeKey(title, wsPath));
    container.insertBefore(keepsake, container.firstChild);
    keepsakeTimer = setTimeout(dropKeepsake, KEEPSAKE_MS);
  }
  attachCopyOnSelect(container, term, {
    session: title,
    agent: wsPath === "/terminal",
    canSend: () => canSend(),
  });
  // Clicking into a terminal makes this client the one in use — claim the
  // tmux window size for it (see resync).
  container.addEventListener("focusin", () => handle.resync());
  attachDragHistoryGesture(container, (edge) => {
    let ctx: DragScreenCtx | undefined;
    try {
      const buf = term.buffer.active;
      const rows = term.rows || 24;
      const screen: string[] = [];
      for (let r = 0; r < rows; r++)
        screen.push(buf.getLine(buf.viewportY + r)?.translateToString(true) ?? "");
      // The anchor end of the selection — where the drag STARTED: its top
      // end when dragging down (bottom edge), its bottom end dragging up.
      const p = term.getSelectionPosition();
      const side = edge === "bottom" ? p?.start : p?.end;
      const row = side
        ? Math.max(0, Math.min(rows - 1, side.y - buf.viewportY))
        : edge === "bottom"
          ? 0
          : rows - 1;
      ctx = { screen, rows, row, col: side?.x ?? 0 };
    } catch {
      /* buffer API moved: the overlay falls back to selection matching */
    }
    handle.onHistoryDrag?.(term.getSelection() || "", edge, ctx);
  });
  // Top-row watcher (see TermHandle.onTopRow). THROTTLED, not debounced: a
  // streaming turn renders continuously, and a trailing debounce would never
  // settle — the watcher then missed the TUI's pinned row for the whole
  // stream. Leading edge fires immediately; the trailing timer catches the
  // final state after a burst.
  let topRowAt = 0;
  let topRowTimer: ReturnType<typeof setTimeout> | undefined;
  const emitTopRow = () => {
    if (!handle.onTopRow) return;
    try {
      const buf = term.buffer.active;
      handle.onTopRow(buf.getLine(buf.viewportY)?.translateToString(true) ?? "");
    } catch {
      /* buffer API moved */
    }
  };
  // The agent TUI's own pinned-prompt row ("❯ …", drawn at the top while
  // scrolled back) is mirrored by the pane's prompt bar, so the terminal's
  // copy is hidden. Decided HERE, synchronously: xterm fires onRender inside
  // the same animation frame it painted the rows in, before the browser
  // shows it — so the row is never on screen, not even for the frame or two
  // a React-state mask (throttled via onTopRow) takes to catch up on a jump.
  const agent = wsPath === "/terminal";
  term.onRender(() => {
    if (agent) {
      try {
        const buf = term.buffer.active;
        const top = buf.getLine(buf.viewportY)?.translateToString(true) ?? "";
        container.classList.toggle("tui-pinned-row", /^\s*[❯>]\s+\S/.test(top));
      } catch {
        /* buffer API moved */
      }
    }
    const now = performance.now();
    clearTimeout(topRowTimer);
    if (now - topRowAt > 150) {
      topRowAt = now;
      emitTopRow();
    } else {
      topRowTimer = setTimeout(() => {
        topRowAt = performance.now();
        emitTopRow();
      }, 160);
    }
  });

  let ws: WebSocket | null = null;
  let sentSize = "";
  let closed = false;
  let booted = false;
  let disposed = false;
  let reconnectAttempt = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
  let state = "connecting";
  // Consecutive attempts the server ended with an error; the last error line
  // written into the terminal (never written twice in a row).
  let errorRuns = 0;
  let lastError = "";
  let waitingFor: "" | "turn" | "memory" = "";
  let downSince = Date.now();
  let notSentAt = 0;
  // Input to a socket that isn't open is dropped: say so over the pane
  // (throttled — a held key or a paste is many onData calls), never a
  // "Pasted" toast for text that went nowhere.
  const sayNotSent = () => {
    const now = Date.now();
    if (now - notSentAt <= NOT_SENT_THROTTLE_MS) return;
    notSentAt = now;
    showTermNotice(container, notSentLine(state, waitingFor));
  };
  const canSend = (): boolean => {
    if (ws && ws.readyState === WebSocket.OPEN) return true;
    sayNotSent();
    return false;
  };
  // Until the first attach, letters wait for it (lib/heldKeys).
  let firstAttach = true;
  const held = heldKeys();

  const handle: TermHandle & { _setState(s: string): void } = {
    term,
    container,
    get state() {
      return state;
    },
    get booted() {
      return booted;
    },
    get error() {
      return lastError;
    },
    get waitingFor() {
      return waitingFor;
    },
    get downSince() {
      return downSince;
    },
    _setState(s: string) {
      state = s;
      handle.onState?.(s);
      notifyTermStates();
    },
    send(data: string) {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(data);
        return true;
      }
      return false;
    },
    resync() {
      sentSize = "";
      handle.doFit();
    },
    doFit() {
      // Skip while hidden/zero-sized — fitting then locks in a 1x1 grid.
      if (!container.clientWidth || !container.clientHeight || container.offsetParent === null)
        return;
      try {
        fit.fit();
      } catch {
        return;
      }
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      // Resize tmux only when the size CHANGED on this connection: sessions
      // run window-size latest, and unconditional sends make clients with
      // different viewports endlessly yank the windows back and forth.
      const size = term.cols + "x" + term.rows;
      if (sentSize === size) return;
      sentSize = size;
      ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
    },
    connect() {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const path = "/api/instances/" + encodeURIComponent(title) + wsPath + sizeQuery(fit);
      const sock = new WebSocket(proto + "://" + location.host + path);
      sock.binaryType = "arraybuffer";
      ws = sock;
      sentSize = ""; // fresh attach (PTY spawns 24x80) always gets one real size
      // This socket's own story: did it attach (PTY bytes came), and what
      // error did the server send before closing it.
      let attached = false;
      let errorHere = "";
      let memoryHere = false;
      const markAttached = () => {
        if (attached) return;
        attached = true;
        waitingFor = "";
        reconnectAttempt = 0;
        errorRuns = 0;
        lastError = "";
        firstAttach = false;
        handle._setState("connected");
        const waited = held.take();
        if (waited && sock.readyState === WebSocket.OPEN) {
          sock.send(waited);
          if (wsPath === "/terminal") noteTyped(title, waited);
        }
      };
      sock.onopen = () => {
        downSince = 0;
        handle.doFit();
      };
      sock.onmessage = (ev) => {
        // The driver/readonly control frames arrive before any PTY bytes: they
        // must not lift the "Loading session…" cover.
        let control = false;
        if (typeof ev.data === "string") {
          try {
            const t = JSON.parse(ev.data)?.type;
            control = t === "driver" || t === "readonly" || t === "stalled" || t === "scroll";
          } catch {
            control = false;
          }
        }
        if (!booted && !control) {
          booted = true;
          handle.onBoot?.();
        }
        if (typeof ev.data === "string") {
          try {
            const j = JSON.parse(ev.data);
            if (j.type === "error") {
              // Written when the socket closes, and only if it isn't the
              // line already on screen: a retry loop adds no new lines, and a
              // waiting worker's refusal is the pane's cover, not a line.
              errorHere = String(j.message ?? "");
              memoryHere = j.waiting_for_memory === true;
              return;
            }
            // The agent is waiting on memory (core.agent_cgroups): the keys
            // arrived, the screen will lag — say so until it clears.
            const stall = stallNotice(j);
            if (stall !== null) {
              setTermStall(container, stall);
              return;
            }
            // Scrolled back in tmux (core.scroll_back): say so, with the way
            // back; typing goes back by itself.
            const back = scrollFrame(j);
            if (back !== null) {
              setScrolledBack(container, back, () => {
                if (ws && ws.readyState === WebSocket.OPEN) ws.send(LIVE_FRAME);
                term.focus();
              });
              return;
            }
            // Another person drives (core.ownership): say so over the pane.
            const ctl = controlNotice(j);
            if (ctl) {
              if (ctl.notice) showTermNotice(container, ctl.notice);
              return;
            }
          } catch {
            markAttached();
            term.write(ev.data);
          }
        } else {
          markAttached();
          term.write(new Uint8Array(ev.data));
        }
        // Its own screen is here: once xterm has parsed it and a frame has
        // painted it, the last screen goes (one change, no blank between).
        if (keepsake && attached) {
          const mine = keepsake;
          term.write("", () =>
            requestAnimationFrame(() => {
              if (keepsake === mine) dropKeepsake();
            })
          );
        }
      };
      sock.onclose = (ev) => {
        setTermStall(container, ""); // the next socket says so again if it holds
        setScrolledBack(container, false, () => {});
        if (!downSince) downSince = Date.now();
        const code = closed ? undefined : ev?.code;
        // A waiting worker stays "waiting" across its slow re-checks (no
        // "disconnected" flash under the cover each time).
        if (closeAction(code) !== "waiting") handle._setState("disconnected");
        firstAttach = false;
        if (held.drop()) sayNotSent();
        if (closed) return;
        if (closeAction(code) === "waiting") {
          dropKeepsake();
          waitingFor = memoryHere ? "memory" : "turn";
          handle._setState("waiting");
          reconnectTimer = setTimeout(() => {
            if (!closed) handle.connect();
          }, WAITING_RETRY_MS);
          return;
        }
        if (errorHere && errorHere !== lastError)
          term.write("\r\n[error] " + errorHere + "\r\n");
        if (errorHere) lastError = errorHere;
        // 4404 = instance gone, 4409 = workspace gone, 4423 = paused, 4424 =
        // held offline after a crash -> stop retrying. Paused and held are
        // never retried: a reconnect is exactly what used to relaunch the
        // agent Pause had just stopped (or a crash had just taken down).
        const action = closeAction(ev?.code);
        if (action !== "retry") {
          dropKeepsake(); // the pane's own placeholder says what happened
          closed = true;
          handle._setState(action);
          if (!booted) {
            booted = true;
            handle.onBoot?.();
          }
          return;
        }
        // The server said no with an error (4500 "failed to start shell",
        // a failed attach, an attach timeout): give it a few tries, then stop
        // and let the pane offer Retry instead of an endless loop.
        if (errorHere && !attached) {
          errorRuns += 1;
          if (errorRuns >= ERROR_RETRY_LIMIT) {
            closed = true;
            handle._setState("failed");
            return;
          }
        }
        // Backoff: probe fast first (0.4s), ease out to the 2.5s cap — on a
        // restore the backend may need a beat to relaunch the agent.
        const n = (reconnectAttempt += 1);
        const delay = Math.min(2500, 400 * Math.pow(2, n - 1));
        reconnectTimer = setTimeout(() => {
          if (!closed) handle.connect();
        }, delay);
      };
      sock.onerror = () => handle._setState("error");
    },
    retry() {
      if (disposed) return;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      closed = false;
      errorRuns = 0;
      lastError = "";
      reconnectAttempt = 0;
      if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
      if (state === "failed") {
        downSince = Date.now();
        handle._setState("disconnected");
      }
      handle.connect();
    },
    dispose(keep = false) {
      disposed = true;
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      // What it showed is kept for the next terminal made for this session.
      // One that never drew (or still shows an older keepsake) keeps nothing.
      const hadKeepsake = !!keepsake;
      dropKeepsake();
      if (keep && booted && !hadKeepsake && state === "connected") keepScreen(title, wsPath, term.element);
      try {
        ws?.close();
      } catch {
        /* already closed */
      }
      try {
        term.dispose();
      } catch {
        /* already disposed */
      }
      container.remove();
    },
  };

  if (interactive) {
    term.onData((data) => {
      typedAt.set(title, Date.now());
      if (firstAttach && held.hold(data)) return;
      // Never past the letters that wait: Enter would land before them.
      if (firstAttach && held.waiting()) return sayNotSent();
      if (canSend()) ws!.send(data);
      else return;
      // Sent, and to the agent: a typed prompt's Enter marks the row Working.
      if (wsPath === "/terminal") {
        noteTyped(title, data);
        for (const fn of agentKeyListeners) {
          try {
            fn(title, data);
          } catch {
            /* a listener never costs a key */
          }
        }
      }
    });
    attachWheelScroll(container, term, () => ws);
  }
  return handle;
}

/** Close code the server sends when an ordered worker is waiting its turn
 * (backend agent_sessions.WAITING_TURN_REFUSED): its agent starts when the
 * workers before it finish, or on a person's Start. Not final — the pane
 * checks again every WAITING_RETRY_MS and attaches once it is running. */
export const WAITING_CLOSE = 4410;

/** How often a waiting worker's pane checks whether its turn came, in ms. */
export const WAITING_RETRY_MS = 5000;

/** Attempts in a row the server may end with an error before the terminal
 * stops and the pane offers Retry. */
export const ERROR_RETRY_LIMIT = 5;

/** How long a terminal may be without a socket before its cover says it
 * can't reach the session (it keeps retrying underneath), in ms. */
export const UNREACHABLE_MS = 10_000;

/** At most one "that wasn't sent" notice per this long, in ms. */
const NOT_SENT_THROTTLE_MS = 1500;

/** The notice over a terminal when typed or pasted input was dropped because
 * its socket isn't open, by the terminal's state. Pure, for the node tests. */
export function notSentLine(state: string, waitingFor: string = ""): string {
  // "memory" is the socket's word for any launch-gate wait (memory, the
  // agent limit, spacing): the notice does not guess which.
  if (state === "waiting") return (waitingFor === "memory" ? stateWord("waiting") + " to start" : waitWord("turn")) + " — that wasn't sent";
  if (state === "failed" || state === "gone") return "Not connected — that wasn't sent";
  return "Reconnecting — that wasn't sent";
}

/** What a pane draws over a terminal: nothing; the loading spinner (no
 * bytes yet); a "Reconnecting…" line over the old screen; the "Can't reach
 * the session" cover with Retry (down for UNREACHABLE_MS, still retrying);
 * the "Waiting its turn" cover with Start now; or the "failed" cover with
 * the error and Retry. Paused, held and gone have the pane's own
 * placeholders. Pure, for the node tests. */
export type TermCoverKind = "none" | "loading" | "reconnecting" | "unreachable" | "waiting" | "failed";

export function termCover(state: string, booted: boolean, downFor: number): TermCoverKind {
  if (state === "waiting") return "waiting";
  if (state === "failed") return "failed";
  if (state === "connected") return booted ? "none" : "loading";
  if (state === "connecting" || state === "disconnected" || state === "error") {
    if (downFor >= UNREACHABLE_MS) return "unreachable";
    return booted ? "reconnecting" : "loading";
  }
  return "none";
}

/** What a terminal does when its socket closes with `code`: stop for good
 * ("gone": 4404 instance gone, 4409 workspace gone), stop because the session
 * is paused ("paused": 4423 — the server will not relaunch a paused agent, and
 * Resume is the way back), stop because it is held offline after a crash
 * ("held": 4424 — nothing starts it by itself; the pane's Start does), check
 * again slowly ("waiting": 4410 — an ordered worker before its turn), or
 * reconnect with backoff ("retry": anything else, e.g. a server restart or
 * the agent rebooting). Pure, for the node tests. */
export function closeAction(
  code: number | undefined
): "gone" | "paused" | "held" | "waiting" | "retry" {
  if (code === 4404 || code === 4409) return "gone";
  if (code === WAITING_CLOSE) return "waiting";
  if (code === PAUSED_CLOSE) return "paused";
  if (code === HELD_CLOSE) return "held";
  return "retry";
}

interface RegistryEntry {
  agent?: TermHandle;
  shell?: TermHandle;
}

const registry = new Map<string, RegistryEntry>();

// Connection-state subscription for components OUTSIDE the owning pane (the
// sidebar dots). onState is a single slot the pane claims on adopt, so other
// listeners subscribe here; fired on every _setState and on registry removal.
const termStateListeners = new Set<() => void>();

export function subscribeTermStates(cb: () => void): () => void {
  termStateListeners.add(cb);
  return () => {
    termStateListeners.delete(cb);
  };
}

function notifyTermStates() {
  for (const cb of termStateListeners) cb();
}

/** Get (creating + connecting on first use) a session's terminal. */
export function getTerm(title: string, kind: TermKind): TermHandle {
  let entry = registry.get(title);
  if (!entry) {
    entry = {};
    registry.set(title, entry);
  }
  unpark(title);
  let h = entry[kind];
  if (h && (h.state === "paused" || h.state === "held")) {
    // Refused while paused (or held offline): that socket is done. The
    // session was resumed / started since (the pane mounts the terminal
    // again only then), so start over.
    h.dispose();
    h = undefined;
  }
  if (!h) {
    h = makeTerm(title, kind === "agent" ? "/terminal" : "/shell", true);
    h.connect();
    entry[kind] = h;
  }
  return h;
}

/** The socket URL's `?rows=&cols=`: the size this terminal will fit to, so the
 * server starts its tmux client there (core/terminal_ws `initial_dims`)
 * instead of at 24x80 — a client that starts small reflows the session's
 * window for a moment and drops its copy-mode place (a pop-out taking a
 * session over lost the spot it was scrolled to). "" when the container is
 * not laid out yet: the server's default, then the usual resize. */
export function sizeQuery(fit: { proposeDimensions(): { rows: number; cols: number } | undefined }): string {
  let d: { rows: number; cols: number } | undefined;
  try {
    d = fit.proposeDimensions();
  } catch {
    d = undefined;
  }
  if (!d || !Number.isFinite(d.rows) || !Number.isFinite(d.cols) || d.rows < 4 || d.cols < 10) return "";
  return "?rows=" + Math.floor(d.rows) + "&cols=" + Math.floor(d.cols);
}

export function peekTerm(title: string, kind: TermKind): TermHandle | undefined {
  return registry.get(title)?.[kind];
}

/** Dispose ONE of a session's terminals: the agent's when the session is
 * paused (its shell keeps working — Pause stops only the agent). */
export function releaseTerm(title: string, kind: TermKind) {
  const entry = registry.get(title);
  const h = entry?.[kind];
  if (!entry || !h) return;
  // The pane stays mounted: its last word on this terminal is the pane's own
  // (the socket's closing "disconnected" must not reach it).
  h.onState = undefined;
  h.onBoot = undefined;
  h.dispose();
  delete entry[kind];
  if (!entry.agent && !entry.shell) registry.delete(title);
  notifyTermStates();
}

/** Dispose a session's terminals (pane closed / session killed). */
export function releaseTerms(title: string, keepScreens = false) {
  unpark(title);
  const h = handoffs.get(title);
  if (h) {
    clearTimeout(h);
    handoffs.delete(title);
  }
  // Closed, hidden, gone: nothing of it is shown again (a new session under
  // the same name must not open on the old one's screen).
  if (!keepScreens) forgetScreens(title);
  const entry = registry.get(title);
  if (!entry) return;
  entry.agent?.dispose(keepScreens);
  entry.shell?.dispose(keepScreens);
  registry.delete(title);
  notifyTermStates();
}

// ---------------------------------------------------------------------------
// Parking: a session switched out of a capped grid keeps its terminals
// ---------------------------------------------------------------------------
//
// At view "1" / "2" / "4", picking another session takes the old one's slot.
// Disposing its terminals then closed its tmux client, and the session's
// window fell back to the size of the clients still attached — the engine
// keeps a 24x80 one (session/tmux/tmux.py restore), and sessions run
// `window-size latest`. tmux reflowed the window to 80x23, the agent redrew
// itself at 80 columns, any copy-mode scroll position was lost, and coming
// back attached a brand-new client (spawned 24x80, then resized) that made it
// all happen once more: the screen jumped and showed older output — "switching
// sessions weirdly scrolls up". A parked terminal stays attached, off screen,
// so the window keeps its size and tmux keeps the place you scrolled to; the
// pane re-adopts the very same xterm when the session comes back.

/** How many sessions switched out of the grid keep their terminals attached
 * (the most recently shown ones). Each is up to two xterms and two sockets —
 * and each socket a tmux client on the server that tmux keeps drawing every
 * line of output to — so the list is short; the oldest is released when a new
 * one is parked. Three (it was six) covers going back and forth between a
 * few sessions; a session further back than that re-attaches like any pane
 * opened fresh (its tmux window reflows once, the scroll position goes). */
export const PARKED_MAX = 3;

/** Parked session titles, oldest first. */
const parked: string[] = [];

/** The parked list after `title` leaves the grid: it goes to the end (newest),
 * and the oldest beyond `max` are evicted. Pure, for the node tests. */
export function parkPlan(
  order: readonly string[],
  title: string,
  max: number = PARKED_MAX
): { order: string[]; evict: string[] } {
  const next = order.filter((t) => t !== title).concat(title);
  const over = Math.max(0, next.length - Math.max(0, max));
  return { order: next.slice(over), evict: next.slice(0, over) };
}

/** What happens to a session's terminals when its pane leaves the grid:
 * "park" when it was only switched out of a capped view (it is still live,
 * not hidden on purpose, not moved to a window of its own); "handoff" when it
 * moved to a window of its own (kept attached until that window's terminal
 * has had time to attach — {@link handOffTerms}); "release" otherwise. Pure,
 * for the node tests. */
export function leaveGridAction(
  title: string,
  s: { live: ReadonlySet<string>; hidden: ReadonlySet<string>; popped: ReadonlySet<string> }
): "park" | "release" | "handoff" {
  if (!s.live.has(title) || s.hidden.has(title)) return "release";
  if (s.popped.has(title)) return "handoff";
  return "park";
}

// ---------------------------------------------------------------------------
// Handoff: a session moving to a window of its own keeps its terminal here a
// little longer
// ---------------------------------------------------------------------------
//
// Released at once, this window's tmux client was gone before the pop-out's
// attached: for that moment the only client left was the engine's 24x80 one,
// tmux reflowed the window to it and the pane lost its copy-mode place — the
// pop-out opened at the bottom, not where its person had scrolled to. Held
// until the new window's terminal has attached (at its own size: the socket
// says it, lib/terminals sizeQuery), the window goes straight from this size
// to that one. The held terminal is off screen: it never sends a size, so it
// never fights the pop-out over it.

/** How long a session moving to its own window keeps its terminal here: a
 * window's page load and its terminal's attach, with room to spare. */
export const HANDOFF_MS = 8000;

const handoffs = new Map<string, ReturnType<typeof setTimeout>>();

/** Keep `title`'s terminals attached for {@link HANDOFF_MS}, then release them
 * if `stillAway()` (it has not come back to the grid in the meantime). */
export function handOffTerms(title: string, stillAway: () => boolean, ms: number = HANDOFF_MS) {
  if (!registry.has(title) || handoffs.has(title)) return;
  unpark(title);
  handoffs.set(
    title,
    setTimeout(() => {
      handoffs.delete(title);
      if (stillAway()) releaseTerms(title);
    }, ms)
  );
}

// ---------------------------------------------------------------------------
// Leases: a view's own window (the Sky's) has no grid to release terminals
// ---------------------------------------------------------------------------
//
// In the main window the grid decides when a session's terminals go (above).
// The Sky in a window of its own draws a terminal only in a box opened into
// its session; each such card holds a lease, and the terminals go a moment
// after the last lease ends — a moment, because a re-render that moves the
// card unmounts and remounts it, and that must not reattach.

/** How long terminals with no lease stay attached. */
export const LEASE_GRACE_MS = 1500;

const leases = new Map<string, number>();
const leaseTimers = new Map<string, ReturnType<typeof setTimeout>>();

/** Hold `title`'s terminals while the returned release has not been called. */
export function leaseTerms(title: string, graceMs: number = LEASE_GRACE_MS): () => void {
  leases.set(title, (leases.get(title) || 0) + 1);
  const pending = leaseTimers.get(title);
  if (pending) {
    clearTimeout(pending);
    leaseTimers.delete(title);
  }
  let done = false;
  return () => {
    if (done) return;
    done = true;
    const n = (leases.get(title) || 1) - 1;
    if (n > 0) {
      leases.set(title, n);
      return;
    }
    leases.delete(title);
    leaseTimers.set(
      title,
      setTimeout(() => {
        leaseTimers.delete(title);
        if (!leases.has(title)) releaseTerms(title);
      }, graceMs)
    );
  };
}

/** A handoff in progress for `title` (tests, the grid's sweep). */
export function inHandoff(title: string): boolean {
  return handoffs.has(title);
}

function unpark(title: string) {
  const i = parked.indexOf(title);
  if (i >= 0) parked.splice(i, 1);
}

/** Keep a session's terminals attached while its pane is off the grid (see
 * above); releases the oldest parked session past PARKED_MAX. A session with
 * no terminals is not parked. */
export function parkTerms(title: string) {
  if (!registry.has(title)) return;
  const { order, evict } = parkPlan(parked, title);
  parked.splice(0, parked.length, ...order);
  // Let go only to make room: its screen is kept for when it is shown again.
  for (const t of evict) releaseTerms(t, true);
}

/** The parked sessions, oldest first (a gone or popped-out one is released
 * by the grid). */
export function parkedTitles(): readonly string[] {
  return parked.slice();
}

// The Terminal font size (lib/terminalFont) changed: every live terminal takes it and refits, so the tmux window is
// resized to the new number of cells. A parked (hidden) one skips the fit and
// fits when it is shown again.
onTermFontChange(() => {
  for (const entry of registry.values()) {
    for (const h of [entry.agent, entry.shell]) {
      if (!h) continue;
      restyleTerm(h.term);
      h.doFit();
    }
  }
});

export function fitAll() {
  for (const entry of registry.values()) {
    entry.agent?.doFit();
    entry.shell?.doFit();
  }
}

/** Re-assert every live terminal's size (see TermHandle.resync). */
export function resyncAll() {
  for (const entry of registry.values()) {
    entry.agent?.resync();
    entry.shell?.resync();
  }
}

// Coming back to this tab makes it the client in use: reclaim the tmux window
// size for it. Only one tab is visible at a time, so this can't ping-pong the
// way an unconditional periodic re-send would.
if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) resyncAll();
  });
}

/** Lay a still snapshot over a session's terminal (a deep clone of its DOM
 * — xterm's DOM renderer styles hang off a class on the terminal element, so
 * the copy looks identical) while the real one changes underneath: the
 * scroll-mode find moves the agent app's view through a tall window and a
 * sweep, and none of that should be seen. Returns the thaw function, which
 * waits until xterm has taken every byte that arrived meanwhile and painted
 * it, so the reader sees one change — straight to the landing. */
export function freezeTerm(title: string, kind: TermKind): () => void {
  const h = peekTerm(title, kind);
  const el = h?.term.element;
  const host = h?.container.parentElement;
  if (!h || !el || !host) return () => {};
  const snap = el.cloneNode(true) as HTMLElement;
  const er = el.getBoundingClientRect();
  const hr = host.getBoundingClientRect();
  Object.assign(snap.style, {
    position: "absolute",
    left: `${er.left - hr.left}px`,
    top: `${er.top - hr.top}px`,
    width: `${er.width}px`,
    height: `${er.height}px`,
    zIndex: "3",
    pointerEvents: "none",
  });
  snap.setAttribute("aria-hidden", "true");
  snap.querySelectorAll("textarea").forEach((t) => t.remove());
  // The copy sits outside .term-container, so the rule hiding the TUI's
  // pinned-prompt row (.tui-pinned-row) doesn't reach it — hide it on the
  // copy itself, or the snapshot shows the row for as long as it's up.
  if (h.container.classList.contains("tui-pinned-row")) {
    const first = snap.querySelector(".xterm-rows > div") as HTMLElement | null;
    if (first) first.style.visibility = "hidden";
  }
  host.appendChild(snap);
  return () => {
    // Everything written up to now is parsed, then one more frame paints it.
    h.term.write("", () => requestAnimationFrame(() => snap.remove()));
  };
}

/** Focus the logical terminal for a session (agent pane by default). */
export function focusTerm(title: string, kind: TermKind = "agent") {
  peekTerm(title, kind)?.term.focus();
}

/** What a jump to a session does with the keyboard, given where it is now.
 * "done": the session's terminal has it. "blur": another session's terminal
 * still has it — typing there would go to the wrong session, so it lets go.
 * "retry": the terminal is not on screen yet (not attached, or its pane is
 * still coming into the grid). "stop": the person is typing somewhere else
 * (a field, a dialog), which is never taken from them. Pure. */
export function jumpFocusStep(at: { inTarget: boolean; inOtherTerm: boolean; editingElsewhere: boolean; targetShown: boolean }): "done" | "blur" | "retry" | "stop" {
  if (at.inTarget) return "done";
  if (at.editingElsewhere) return "stop";
  if (at.inOtherTerm) return "blur";
  return at.targetShown ? "done" : "retry";
}

/** How long a jump keeps trying to hand the keyboard over, in ms. */
export const JUMP_FOCUS_MS = 2000;
let jumpSeq = 0;

/** Give the keyboard to `title`'s agent terminal after a jump (Alt+N, the
 * palette's Focus, Ctrl+K N), and never leave it in another session's.
 * `focusTerm` alone did nothing when the terminal was not attached or not
 * on screen yet: the highlight moved and typing stayed in the old session.
 * The old terminal lets go at once; the new one is focused as soon as it is
 * on screen (tried for JUMP_FOCUS_MS). A newer jump replaces this one. */
export function focusTermAfterJump(title: string, kind: TermKind = "agent"): void {
  if (typeof document === "undefined") return;
  const seq = ++jumpSeq;
  const started = Date.now();
  const step = (first: boolean) => {
    if (seq !== jumpSeq) return;
    const el = peekTerm(title, kind)?.term.element || null;
    const active = document.activeElement as HTMLElement | null;
    const inTerm = !!active?.closest?.(".xterm");
    const inTarget = !!(el && active && el.contains(active));
    const tag = active?.tagName || "";
    // The jump itself may come from a field (the palette's box): only a
    // field the person is in on a LATER try is theirs to keep.
    const editingElsewhere = !first && !inTerm && (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!active?.isContentEditable);
    const targetShown = !!(el && el.isConnected && el.getClientRects().length);
    const next = jumpFocusStep({ inTarget, inOtherTerm: inTerm && !inTarget, editingElsewhere, targetShown });
    if (next === "stop") return;
    if (next === "blur") active?.blur();
    if (first || targetShown) peekTerm(title, kind)?.term.focus();
    if (targetShown || inTarget) return;
    if (Date.now() - started < JUMP_FOCUS_MS) setTimeout(() => step(false), 80);
  };
  step(true);
}
