/** The top box (SPEC §5.6, OD-59): one box at the centre of the upper bar
 * that tells your agents, or finds. It replaced the command palette, the
 * session finder and the 0.x prompt window (what you sent before is
 * Recently sent, shown in this box: "Everything you have sent…").
 *
 *   <TopBoxField />          the box as the bar shows it (TopBar's slot):
 *                            "➤ Tell your agents anything, or find a
 *                            session…" and its key; a click opens it
 *   <TopBox host={host} />   the open box (mounted once, in App): the field
 *                            grows to five lines, the list opens under it,
 *                            640 px, centred on the same line, no scrim
 *
 * Open it with Ctrl+Space, Ctrl+P, `/` or Alt+P (⌘K or ⌘P on macOS); Enter
 * sends or opens, Shift+Enter is a new line, Tab reaches the work box's four
 * destinations, ↑↓ move, Esc closes. What the list shows is omniModel.ts;
 * where each thought will go is thoughts.ts and usePlacements.ts (a preview:
 * the server splits and places again on Enter). Enter sends the whole text
 * to Home (POST /api/home/say, components/home/quickSend): it is an entry
 * in Home's thread, where each part is seen and changed; while Home is off
 * screen one notice offers Undo or Choose. No panel opens and no pane moves.
 *
 * Open is the store's `openDialog === "palette"` (the id stays, so the
 * keymap's overlay guard, the feature tip and every "is the palette open"
 * check keep working), and the panel keeps the palette's element ids
 * (`#palette`, `#palette-input`). */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { displayName, useUi } from "../../state/store";
import { useConfig, useDevices, useExtensions, useFlightPlans } from "../../state/queries";
import { setTheme } from "../../lib/theme";
import { requestMove } from "../devices/MoveToMenu";
import { commandFor, commandWords, type BoxCommand } from "./boxCommands";
import { verbOnName } from "./verbOnName";
import { verbRows } from "./verbRows";
import type { KeymapHost } from "../../lib/keymap";
import { reopenFromList, selectSession } from "../../lib/sessionActions";
import { openRoutesView } from "../../lib/viewMode";
import { nameWithComputer, windowName } from "../../lib/windowName";
import { toast } from "../../lib/toast";
import { needsYouNow } from "../../lib/needsYou";
import { TEMPLATES_CHANGED, ensureTemplates } from "../../lib/templates";
import { routePastedCode } from "../../lib/deviceActions";
import { findSessions, finderManyDevices, finderSub, resetPaletteScope, usePaletteScope } from "../../lib/sessionFinder";
import { MIN_QUERY, openPastSession, searchRows, searchSessions, setSearchEnabled, usePastSession, type SearchResponse } from "../../lib/sessionSearch";
import { buildPaletteActions, finderRows } from "../palette/CommandPalette";
import { fuzzyScore, paletteCode, rankActions, type PaletteAction } from "../palette/paletteRank";
import { searchSettings, settingsMatchScore } from "../palette/settingsSearch";
import { settingsIndexActions, useSettingsIndexSchema } from "../../lib/settingsSearch";
import { Button } from "../ui/Button";
import { Kbd } from "../ui/Kbd";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { StateChip } from "../ui/StateChip";
import type { StateTone } from "../../lib/stateWords";
import { useWorkBox, WorkBoxView, WrongOne, cycleDest, DEST_ORDER } from "../work/WorkBox";
import { usePagesChunk } from "../../lib/pagesChunk";
import { chipClass } from "../ui/Chip";
import { PlacePicker } from "./PlacePicker";
import { bareTitle } from "./placeChoice";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import {
  asksAboutMindFlock,
  askRowLabel,
  asksForLegend,
  boxMode,
  clearClosed,
  closedRows,
  commandHolds,
  exactName,
  exactNames,
  findClosed,
  isKeyHint,
  LEGEND_KEYWORDS,
  looseStop,
  reopenRowWords,
  stopRequest,
  type ClosedRow,
  type StopAsk,
  EXAMPLE_TEXT,
  fieldRows,
  footerWords,
  looksLikeFind,
  readsAsTask,
  nameMatches,
  OPEN_ROWS_MAX,
  settingsRowLabel,
} from "./omniModel";
import { openStopAll } from "../../lib/stopAllOpen";
import { openAskHelp } from "../../lib/helpAsk";
import { actionCtx, actionLabel, actionNote, sessionAction } from "../../lib/sessionActionTable";
import { isReply, noSessionCalled, placeByCue, sendAllWords, placeWords, sessionHow, splitThoughts, unknownAtName, waitingPiece, type Piece, type Place } from "./thoughts";
import { LOOKING, leadOf, serverCommandText, piecesForEnter, previewKey, seenPieces, useServerPlaces, wireOf, type SeenPiece } from "./serverPlaces";
import { namesLine } from "./placer";
import { noticeIfAway, quickSend } from "../home/quickSend";
import { useHomeLately } from "../home/homeSay";
import { hereFor, openHome, useHomeOver } from "../home/homeOpen";
import { placeWords as homePlaceWords } from "../home/homeApi";
import { onMac, platformKey, topBoxKey } from "../../lib/platform";
import { useFolderPicker } from "../../lib/folderPicker";
import { SEVERAL_LINES_TOP } from "../dialogs/newSession/startWords";
import { boxAllows, openTopBox, toggleTopBox, topBoxDraft, topBoxNew, topBoxTake, topBoxText, giveBack } from "../../lib/topBoxOpen";
import { ALONE_WORDS, codesOnly, pressEnter, useTopBoxFiles } from "./topBoxFiles";
import "./topBox.css";

// --------------------------------------------------------------------------- //
// Open / close
// --------------------------------------------------------------------------- //

// openTopBox / toggleTopBox live in lib/topBoxOpen (a toast opens the box
// without loading it); the box takes the text handed to it from there.
export { openTopBox, toggleTopBox };

/** The placeholder, in full and as a narrow bar folds it (SPEC §5.1). */
export const TOP_BOX_PLACEHOLDER = "Tell your agents anything, or find a session…";
export const TOP_BOX_PLACEHOLDER_SHORT = "Tell your agents, or search";
/** What a guest link can do: find, never send. */
export const TOP_BOX_PLACEHOLDER_GUEST = "Find a session or a command…";

// --------------------------------------------------------------------------- //
// The field in the bar
// --------------------------------------------------------------------------- //

/** The box as the upper bar shows it while closed. */
export function TopBoxField({ after }: { after?: ReactNode }) {
  const [mac] = useState(onMac);
  const open = useUi((s) => s.openDialog === "palette");
  const key = topBoxKey(mac);
  return (
    <div className="tb-box-slot" id="tb-box">
      <button
        id="palette-btn"
        type="button"
        className="tb-box"
        aria-label="Tell your agents anything, or find a session"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-keyshortcuts={mac ? "Meta+K" : "Control+Space"}
        title={"Tell your agents anything, or find a session · " + platformKey(mac ? "Ctrl+K" : "Ctrl+Space", mac)}
        onClick={() => openTopBox()}
      >
        <Icon name="send" size={14} />
        <span className="tb-box-words">
          <span className="tb-box-long">{TOP_BOX_PLACEHOLDER}</span>
          <span className="tb-box-short">{TOP_BOX_PLACEHOLDER_SHORT}</span>
        </span>
        <Kbd>{key}</Kbd>
      </button>
      {after}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// The open box
// --------------------------------------------------------------------------- //

type Row = {
  key: string;
  kind: "lead" | "open" | "reopen" | "dispatch" | "dest" | "session" | "command" | "setting" | "route" | "past" | "pick";
  label: string;
  sub?: string;
  hint?: string;
  icon?: IconName;
  state?: { label: string; tone: string; title?: string };
  /** The destination's index (kind "dest"). */
  dest?: number;
  keepOpen?: boolean;
  /** Its run moves the cursor itself (keepOpen rows otherwise go back to
   * the first row). */
  moves?: boolean;
  run?: () => void;
};

type Section = { id: string; label: string; rows: Row[]; dests?: boolean };

const SESSIONS_MAX = 4;
const COMMANDS_MAX = 6;
const SETTINGS_MAX = 3;
const ROUTES_MAX = 3;
const CLOSED_MAX = 3;

/** The row that brings a closed session back (Recently closed): Reopen, or
 * the Recently closed window when its folder is gone. */
function reopenRow(r: ClosedRow): Row {
  const w = reopenRowWords(r);
  return {
    key: "reopen:" + r.id,
    kind: "reopen",
    label: w.label,
    sub: w.sub,
    icon: "restart",
    run: () => (r.exists ? void reopenFromList({ id: r.id, title: r.title }) : useUi.getState().openDialogFor("recent")),
  };
}

/** About this page on Terminals, the card that holds the legend (every
 * row sign with its word, the route dots), opened by its own address. */
function openLegend(): void {
  window.location.hash = "#terminals/about";
}

/** The legend's command: found by "colours", "icons", "legend", "dots". */
export const LEGEND_ACTION: PaletteAction = {
  label: "What the colours and icons mean",
  hint: "About this page › Terminals",
  keywords: LEGEND_KEYWORDS,
  run: openLegend,
};

/** The rows a request to stop leads with (newcomer judge N1): Stop all…
 * (Running by itself's own, with its confirm), or the named session's own
 * Pause or Close. Never a send, never a new session. */
export function stopRows(ask: StopAsk, focused: string | null): Row[] {
  if (ask.kind === "all") {
    const rows: Row[] = [
      {
        key: "stop:all",
        kind: "lead",
        label: "Stop all…",
        sub: "Routes, schedules and agents running by themselves · asks before it stops anything",
        icon: "stop",
        run: openStopAll,
      },
    ];
    const c = focused ? actionCtx(focused) : null;
    if (focused && c && sessionAction("pause").enabled(c))
      rows.push({
        key: "stop:focused",
        kind: "command",
        label: actionLabel("pause", c) + " — " + windowName(focused),
        sub: actionNote("pause", c),
        icon: "pause",
        run: () => sessionAction("pause").run(focused),
      });
    return rows;
  }
  const c = actionCtx(ask.title);
  if (sessionAction(ask.action).enabled(c))
    return [
      {
        key: "stop:" + ask.action + ":" + ask.title,
        kind: "lead",
        label: actionLabel(ask.action, c) + " — " + ask.name,
        sub: actionNote(ask.action, c),
        icon: ask.action === "pause" ? "pause" : "x",
        run: () => sessionAction(ask.action).run(ask.title),
      },
    ];
  const paused = c.inst?.status === "paused";
  return [
    {
      key: "stop:open:" + ask.title,
      kind: "lead",
      label: paused ? ask.name + " is paused already" : ask.name + " can't be paused now",
      sub: "Enter opens it",
      icon: "chev-r",
      run: () => selectSession(ask.title, { open: true }),
    },
  ];
}

/** The sessions an "@name" that is no session is offered, closest name
 * first (the finder's order after that), at most SESSIONS_MAX. */
export function pickOrder<T extends { name: string }>(name: string, sessions: readonly T[]): T[] {
  const scored = sessions.map((s, i) => ({ s, i, f: fuzzyScore(name, s.name) }));
  const near = scored.filter((x) => x.f >= 0).sort((a, b) => a.f - b.f || a.i - b.i);
  const rest = scored.filter((x) => x.f < 0);
  return [...near, ...rest].slice(0, SESSIONS_MAX).map((x) => x.s);
}

/** The rows an "@name" that is no session leads with (newcomer judge 4,
 * finding 4): "No session called zebra" first, then a Send to row per
 * session, closest name first, then Start a new session instead. Enter on
 * the first row opens the list and chooses nothing, however often it is
 * pressed (newcomer judge 5, finding 3): only an arrow key, a click or more
 * typing chooses a row below it. */
export function unknownNameRows(
  at: { name: string; body: string },
  sessions: readonly { title: string; name: string; state?: Row["state"] }[],
  go: { send(title: string): void; startNew(): void; open(): void; opened?: boolean; newDetail?: string }
): Row[] {
  const picks = pickOrder(at.name, sessions);
  return [
    {
      key: "unknown:" + at.name,
      kind: "lead",
      label: noSessionCalled(at.name),
      sub: !picks.length ? "No session is running" : go.opened ? "Choose one with ↓ or a click. Enter alone sends nothing" : "Pick the session it is for",
      icon: "st-asks",
      keepOpen: true,
      run: go.open,
    },
    ...picks.map(
      (r): Row => ({
        key: "pick:" + r.title,
        kind: "pick",
        label: "Send to " + r.name,
        sub: "“" + at.body + "”",
        icon: "terminal",
        state: r.state,
        keepOpen: true,
        run: () => go.send(r.title),
      })
    ),
    {
      key: "unknown:new",
      kind: "command",
      label: "Start a new session instead",
      sub: go.newDetail,
      icon: "plus",
      keepOpen: true,
      run: go.startNew,
    },
  ];
}

function fromAction(a: PaletteAction, kind: Row["kind"], i: number): Row {
  return { key: kind + ":" + a.label + ":" + i, kind, label: a.label, sub: a.sub, hint: a.hint, state: a.state, keepOpen: a.keepOpen, run: () => a.run() };
}

/** The Enter row for words that are a command (boxCommands): the switch,
 * the move, or the command whose label they are. */
export function commandRow(c: BoxCommand, actions: readonly PaletteAction[], lightNow: boolean): Row {
  const { label, sub } = commandWords(c, lightNow);
  if (c.kind === "action") {
    const a = actions.find((x) => x.label === c.label);
    if (a) return { ...fromAction(a, "lead", 0), key: "cmd:" + a.label, sub: a.sub || sub, icon: "chev-r" };
  }
  return {
    key: "cmd:" + label,
    kind: "lead",
    label,
    sub,
    icon: c.kind === "theme" ? "moon" : c.kind === "move" ? "device" : "chev-r",
    run: () => {
      if (c.kind === "theme") setTheme(c.light);
      else if (c.kind === "move") requestMove(c.title, c.device, c.computer);
    },
  };
}

export function TopBox({ host }: { host: KeymapHost }) {
  const open = useUi((s) => s.openDialog === "palette");
  const closeDialog = useUi((s) => s.closeDialog);
  const { data: config } = useConfig();
  const { data: extensions } = useExtensions();
  const plans = useFlightPlans(open);
  const { data: devices } = useDevices();
  const computers = devices?.devices;
  const themeLight = useUi((s) => s.themeLight);
  const guest = !!config?.guest;
  const scope = usePaletteScope((s) => s.scope);
  const [mac] = useState(onMac);
  const [text, setText] = useState("");
  const [cursor, setCursor] = useState(0);
  // New session (the chip, Alt+N): + New's cards from the lazy chunk, the
  // same as Home's field; Enter starts what they say.
  const [newOn, setNewOn] = useState(false);
  const newPages = usePagesChunk(newOn);
  const startNew = useRef<(() => void) | null>(null);
  useEffect(() => {
    if (!open || guest) return setNewOn(false);
    topBoxNew.now = () => setNewOn((v) => !v);
    return () => void (topBoxNew.now = null);
  }, [open, guest]);
  const [onePlace, setOnePlace] = useState(false);
  // Where the person sent a thought before Send (each line's Change), by its
  // words; Dispatch takes these over its own split (POST /api/dispatch places).
  const [picks, setPicks] = useState<Record<string, Place>>({});
  // The lines as they were when the person last picked a place (lineKeys),
  // and the lines to check after an edit made a pick fit no line.
  const pickedFrom = useRef<ReadonlySet<string>>(new Set());
  const [changed, setChanged] = useState<ReadonlySet<string>>(new Set());
  const [showAll, setShowAll] = useState(false);
  const [tplVersion, setTplVersion] = useState(0);
  const [sending, setSending] = useState(false);
  const lately = useHomeLately(open && !guest);
  // "Schedule it…"'s Other folder… opens the folder picker window: the box
  // steps under it while it is open, so the window is never covered.
  const pickerOpen = !!useFolderPicker();
  const fieldRef = useRef<HTMLTextAreaElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const backTo = useRef<HTMLElement | null>(null);

  /** Kept words to select once they are drawn. */
  const selectKept = useRef<string | null>(null);
  /** What the person writes: shown, and kept until it is sent. */
  const write = useCallback((t: string) => {
    selectKept.current = null;
    setText(t);
    topBoxDraft.save(t);
  }, []);
  // Pictures and files: chips at once, Enter waits for them (topBoxFiles).
  const files = useTopBoxFiles(fieldRef, text, write);
  const writeRef = useRef<(key: string) => void>(() => {});
  writeRef.current = (key) => write(text + key);

  // Opening: the text handed over, or the words typed last and not sent
  // (selected: typing starts afresh), focus in the field at once: a key
  // pressed right after the box opened is the box's.
  useLayoutEffect(() => {
    if (open) {
      backTo.current = document.activeElement as HTMLElement | null;
      const handed = topBoxText.text;
      topBoxText.text = null;
      const finding = usePaletteScope.getState().scope === "sessions";
      const kept = handed === null && !finding ? topBoxDraft.read() : "";
      if (handed) topBoxDraft.save(handed);
      setText(handed ?? kept);
      setCursor(0);
      setOnePlace(false);
      setPicks({});
      setChanged(new Set());
      setShowAll(false);
      fieldRef.current?.focus();
      selectKept.current = kept || null;
      void ensureTemplates().catch(() => {});
    } else {
      resetPaletteScope();
      const back = backTo.current;
      backTo.current = null;
      // Focus goes back where it was, unless something else took it.
      if (back && back.isConnected && (document.activeElement === document.body || panelRef.current?.contains(document.activeElement))) back.focus?.();
    }
  }, [open]);

  // The kept words are selected as soon as they are drawn, never later: a
  // late select would take the first letters typed with it. After the opening
  // effect, so words already in the field are selected in that same pass.
  useLayoutEffect(() => {
    if (!open || selectKept.current === null || text !== selectKept.current) return;
    selectKept.current = null;
    fieldRef.current?.select();
  }, [open, text]);

  // Text handed over while it is open (Undo in a notice, "Choose"): "" shows
  // the trail; the words typed so far stay kept.
  useEffect(() => {
    if (!open) return;
    topBoxTake.now = (t) => {
      if (t) write(t);
      else setText("");
      setCursor(0);
      fieldRef.current?.focus();
    };
    return () => {
      topBoxTake.now = null;
    };
  }, [open, write]);

  // While it is open the keyboard is the box's. A session just clicked gives
  // its terminal the focus a moment later: the box takes it back, and a key
  // aimed at anything under the box never gets there.
  useEffect(() => {
    if (!open || pickerOpen) return;
    const onFocus = (e: FocusEvent) => {
      if (!boxAllows(e.target, panelRef.current)) fieldRef.current?.focus();
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (document.activeElement === document.body || !boxAllows(e.target, panelRef.current)) {
        if (["Shift", "Control", "Alt", "Meta"].includes(e.key)) return;
        fieldRef.current?.focus();
        if (e.metaKey || e.ctrlKey) return; // the app's own keys, ⌘V too
        e.preventDefault();
        e.stopImmediatePropagation();
        if (e.key === "Escape") closeDialog();
        else if (e.key.length === 1) writeRef.current(e.key);
      }
    };
    document.addEventListener("focusin", onFocus, true);
    window.addEventListener("keydown", onKeyDown, true);
    if (!boxAllows(document.activeElement, panelRef.current)) fieldRef.current?.focus();
    return () => {
      document.removeEventListener("focusin", onFocus, true);
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [open, pickerOpen, closeDialog]);

  // Switched to finding while open ("Find a session…"): a fresh box.
  useEffect(() => {
    if (!open || scope !== "sessions") return;
    setText("");
    setCursor(0);
    fieldRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  useEffect(() => {
    if (!open) return;
    const bump = () => setTplVersion((v) => v + 1);
    document.addEventListener(TEMPLATES_CHANGED, bump);
    return () => document.removeEventListener(TEMPLATES_CHANGED, bump);
  }, [open]);

  // A press outside closes it (menus the box opened are inside its tree).
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const t = e.target as Element | null;
      if (!t || panelRef.current?.contains(t)) return;
      if (t.closest?.(".mf-float, #tb-box, .ui-toasts, [role='dialog']:not(#palette)")) return;
      closeDialog();
    };
    document.addEventListener("mousedown", onDown, true);
    return () => document.removeEventListener("mousedown", onDown, true);
  }, [open, closeDialog]);

  // --- what the box knows -----------------------------------------------------
  const sessions = useMemo(() => (open ? finderRows() : []), [open]);
  const nameToTitle = useMemo(() => {
    // A name sessions on two computers share names neither: it is left out,
    // so the server asks "Which one: here or on mac-mini?" rather than this
    // box picking one silently.
    const m = new Map<string, string>();
    const shared = new Set<string>();
    const put = (name: string, title: string) => {
      const had = m.get(name);
      if (had !== undefined && had !== title) shared.add(name);
      else m.set(name, title);
    };
    for (const s of sessions) {
      put(s.title, s.title);
      if (s.name) put(s.name, s.title);
    }
    for (const n of shared) m.delete(n);
    return m;
  }, [sessions]);
  const names = useMemo(() => [...nameToTitle.keys()], [nameToTitle]);
  // Recently closed (the sidebar's key and endpoint): a closed session is
  // found by its name and reopened from here; its exact name never starts a
  // second session of that name.
  const { data: closedList } = useQuery({
    queryKey: ["recently-closed"],
    queryFn: () => api<unknown[]>("/api/recently-closed"),
    staleTime: 30_000,
    retry: false,
    enabled: open && !guest,
  });
  const closed = useMemo(() => (open && !guest ? closedRows(closedList, sessions, displayName) : []), [open, guest, closedList, sessions]);
  const boxModeNow = guest ? (text.trim() ? "one" : "empty") : boxMode(text, sessions, closed);
  // A request to stop ("stop everything", "pause api-auth"): its command
  // leads, and nothing is sent or started from it.
  const stopAsk = useMemo(
    () => (open && !guest && boxModeNow !== "name" && boxModeNow !== "closed" ? stopRequest(text, sessions) : null),
    [open, guest, boxModeNow, text, sessions]
  );
  const mode = stopAsk && boxModeNow === "many" ? "one" : boxModeNow;
  const many = mode === "many" && !onePlace;
  const actions = useMemo<PaletteAction[]>(
    () => (open ? [...buildPaletteActions({ config, host, extensions }), LEGEND_ACTION] : []),
    // tplVersion: the Templates list landed or changed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [open, config, host, extensions, tplVersion]
  );

  // Past sessions (lib/sessionSearch): after a pause, MIN_QUERY+ characters.
  const [searched, setSearched] = useState<{ q: string; res: SearchResponse } | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchTick, setSearchTick] = useState(0);
  const findText = mode === "one" && looksLikeFind(text) ? text.trim() : "";
  useEffect(() => {
    const q = findText;
    if (!open || q.length < MIN_QUERY) {
      setSearched(null);
      setSearching(false);
      return;
    }
    let live = true;
    setSearching(true);
    const t = setTimeout(() => {
      searchSessions(q)
        .then((res) => live && setSearched({ q, res }))
        .catch(() => live && setSearched(null))
        .finally(() => live && setSearching(false));
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [open, findText, searchTick]);

  // The project you are in: the session in focus (new work and schedules
  // the text names no project for run there); none while Home is open
  // large over the grid, which hides it (homeOpen.hereFor).
  const homeOver = useHomeOver();
  const focusedNow = useUi((s) => s.focused);
  const here = homeOver ? null : focusedNow;
  // Where each thought goes, one thought or several: the server's split and
  // places (POST /api/dispatch/preview), the very ones Enter sends. Until it
  // has answered, each line is still looking (judge 10 newcomer 1).
  const server = useServerPlaces(text, open && !guest && !stopAsk && (mode === "one" || mode === "many"), here);
  const serverPieces = server.pieces;
  const placedRaw = useMemo(
    () => ({ pieces: serverPieces ?? splitThoughts(text).map(waitingPiece), ready: !!serverPieces, failed: server.failed }),
    [serverPieces, text, server.failed]
  );
  const placed = useMemo(
    () => {
      const keys = lineKeys(placedRaw.pieces.map((p) => p.quote));
      return { ...placedRaw, pieces: placedRaw.pieces.map((p, i) => (picks[keys[i]] ? { ...p, to: picks[keys[i]] } : p)) };
    },
    [placedRaw, picks]
  );
  // The one thought's place: the server's (an answer to an open question,
  // a name, a project named in the words, a held "which one?"), the place
  // Enter uses. Looking until it has answered.
  const onePiece = useMemo<Piece | null>(() => {
    if (mode !== "one" || guest || !text.trim()) return null;
    if (!serverPieces) return { ...waitingPiece(text.trim()), why: LOOKING };
    return serverPieces.length === 1 ? serverPieces[0] : null;
  }, [mode, guest, text, serverPieces]);
  // The four rows below say what Enter says (one decision, one source).
  const lead = useMemo(() => leadOf(onePiece), [onePiece]);
  const close = useCallback(() => closeDialog(), [closeDialog]);
  const wbText = !guest && !newOn && !stopAsk && (mode === "one" || (mode === "many" && onePlace)) ? text : "";
  const wb = useWorkBox({
    text: wbText,
    place: "top",
    here,
    onDone: () => {
      write("");
      close();
    },
    // The send's toast Undo: the words come back in the box, to send elsewhere.
    onUndo: (t) => giveBack(t),
    lead,
  });

  // "@zebra fix the header" with no session called zebra: pick a session
  // first (the server's near miss, "@dark-mood", is a name and goes on as
  // before). Until the server has answered, Enter waits.
  const unknownAt = useMemo(
    () => (mode === "one" && !guest && !stopAsk ? unknownAtName(text, names, wb.data ? wb.data.match?.how ?? "" : undefined) : null),
    [mode, guest, stopAsk, text, names, wb.data]
  );
  const atWaiting = !!unknownAt && !wb.data;
  // Its rows appear with nothing chosen: the cursor on "No session called…",
  // even when it sat lower while the server was answering, and the list
  // closed again for a new name.
  const [unknownOpen, setUnknownOpen] = useState(false);
  const unknownKey = unknownAt && !atWaiting ? unknownAt.name : "";
  useEffect(() => {
    setUnknownOpen(false);
    if (unknownKey) setCursor(0);
  }, [unknownKey]);
  const wbNow = useRef(wb);
  wbNow.current = wb;
  const newDetail = wb.viewProps.rows[DEST_ORDER.indexOf("new")]?.detail;


  // Enter: the whole text goes to Home, which splits and places it (at
  // most 12 pieces) and keeps it in its thread. The text stays in the box
  // until the server has it.
  const send = useCallback(async (all: string) => {
    const t = all.trim();
    if (!t || sending) return;
    // A request to stop never goes to an agent and never starts a session.
    if (stopRequest(t, finderRows())) return;
    // What the line showed is what is sent: the server's lines with their
    // places, a line placed by hand with its pick. Pressed before the
    // answer came: it is asked now and awaited a moment; none came, the
    // text goes alone and the trail says where each piece went. An edit
    // that left a pick on no line sends nothing: the lines to check say so.
    const hereNow = hereFor(useUi.getState().focused);
    const shown = server.key === previewKey(t, hereNow) ? serverPieces : null;
    const lines = Object.keys(picks).length ? shown : await piecesForEnter(t, hereNow, shown);
    const plan = sendPlan(t, picks, lines, pickedFrom.current);
    if (!plan.go) {
      setPicks(plan.picks);
      setChanged(new Set(plan.changed));
      return;
    }
    setSending(true);
    try {
      await quickSend(t, hereNow, plan.pieces);
      write("");
      setOnePlace(false);
      setPicks({});
      setChanged(new Set());
      setCursor(0);
    } catch (err) {
      toast("Couldn't send it: " + (err as Error).message);
    } finally {
      setSending(false);
    }
  }, [picks, server.key, serverPieces, write, sending]);

  // A session picked for an "@name" that is no session: the line goes there
  // as written (the server takes the name off and sends the rest).
  const sendPicked = useCallback(async (all: string, title: string) => {
    const t = all.trim();
    if (!t || sending) return;
    setSending(true);
    try {
      await quickSend(t, hereFor(useUi.getState().focused), [{ quote: t, to: { kind: "session", title }, picked: true }]);
      write("");
      setOnePlace(false);
      setPicks({});
      setChanged(new Set());
      setCursor(0);
    } catch (err) {
      toast("Couldn't send it: " + (err as Error).message);
    } finally {
      setSending(false);
    }
  }, [write, sending]);

  // --- the list ---------------------------------------------------------------
  // The registry, read once someone types (the settings rows' index).
  const settingsSchema = useSettingsIndexSchema(open && text.trim().length >= 2);
  const sections = useMemo<Section[]>(() => {
    const out: Section[] = [];
    const q = text.trim();
    const sessionRow = (r: (typeof sessions)[number], i: number, many: boolean): Row => ({
      key: "s:" + r.title + ":" + i,
      kind: "session",
      label: r.name,
      sub: finderSub(r, many) || undefined,
      state: r.state,
      run: () => selectSession(r.title, { open: true }),
    });
    const manyDevices = finderManyDevices(sessions);

    if (mode === "empty") {
      if (scope === "sessions") {
        out.push({ id: "sessions", label: "Sessions", rows: findSessions(sessions, "", needsYouNow()).map((r, i) => sessionRow(r, i, manyDevices)) });
        return out;
      }
      // Lately in Home: the newest sends, each where it went; Home holds
      // the rest, and a part that needs a place is chosen there.
      if (!guest && lately?.length)
        out.push({
          id: "lately",
          label: "Lately in Home",
          rows: [
            ...[...lately].sort((a, b) => b.at - a.at).map((e): Row => {
              const held = e.legs.some((l) => l.state === "held" || l.state === "failed");
              return {
                key: "lately:" + e.id,
                kind: "command",
                label: "“" + e.text.slice(0, 80) + (e.text.length > 80 ? "…" : "") + "”",
                sub: held ? "Not sent yet: choose where it goes" : e.legs.map((l) => homePlaceWords(l.session, l.computer, !!l.this_computer)).filter(Boolean).join(", ") || undefined,
                icon: held ? "st-asks" : "send",
                run: openHome,
              };
            }),
            { key: "lately:open", kind: "command", label: "Open in Home", sub: "Everything you sent, on every computer", icon: "send", run: openHome },
          ],
        });
      const menu = rankActions(actions, "", {
        showAll,
        allRow: (n) => ({ label: "All commands…", hint: n + " — or type to search", keepOpen: true, run: () => setShowAll(true) }),
      });
      const focus = menu.filter((a) => a.label.startsWith("Focus: "));
      const rest = menu.filter((a) => !a.label.startsWith("Focus: "));
      if (focus.length)
        out.push({
          id: "sessions",
          label: "Sessions",
          rows: focus.map((a, i) => ({ ...fromAction(a, "session", i), label: a.label.slice("Focus: ".length) })),
        });
      out.push({ id: "commands", label: "Commands", rows: rest.map((a, i) => fromAction(a, "command", i)) });
      return out;
    }

    if (many) {
      out.push({
        id: "dispatch",
        label: "Home",
        rows: [{ key: "dispatch", kind: "dispatch", label: sendManyWords(placed.pieces.length), sub: "each goes to the right session, or starts one", icon: "send" }],
      });
      return out;
    }

    // The exact name of sessions on two computers: both are offered, each
    // with its computer, and Enter opens neither until one is picked.
    const hits = mode === "name" ? exactNames(text, sessions) : [];
    const hit = hits.length === 1 ? hits[0] : null;
    const twins: Row[] =
      hits.length > 1
        ? hits.map((r, i) => ({ ...sessionRow(r, i, manyDevices), key: "open:" + r.title, kind: "open", label: "Open " + nameWithComputer(r.title), icon: "chev-r" }))
        : [];
    const closedHit = mode === "closed" ? exactName(text, closed) : null;
    // A short search that something holds leads with that match.
    let lead: Row | null = null;
    const ranked = rankActions(actions, q).filter((a) => !a.label.startsWith("Focus: "));
    // The settings index (lib/settingsSearch): sections, every registry row
    // and the curated entries, each landing on its row.
    const settings = q.length >= 2 ? settingsIndexActions(q, settingsSchema).slice(0, SETTINGS_MAX) : [];
    // Words that read as a task (a send: not a short search) list no
    // settings, and two hits that read the same are one row (judge 9,
    // finding 6: "Settings › Updates" and "Settings › Updates · Updates"
    // under "Update the README").
    const settingRows: Row[] = readsAsTask(text, mode)
      ? []
      : settings
          .map((a, i) => ({ ...fromAction(a, "setting", i), label: settingsRowLabel(a.label.replace(/^Settings → /, "")), icon: "gear" as const, hint: undefined }))
          .filter((r, i, all) => all.findIndex((x) => x.label === r.label) === i);
    const foundSessions = findSessions(sessions, q).filter((r) => r.title !== hit?.title);
    // Words that ARE a command or a setting MindFlock has ("switch to
    // light", "move billing-export to mac-mini"): that is the Enter row,
    // sending them to an agent one row down (judge 4 daily 7, boxCommands).
    // A command word and part of a name ("close add-health", "move flaky-ci
    // to mac-mini"): that command on that session leads (judge 6 daily 2).
    // "pause X at 6pm": never now. The server says what it can do instead.
    const timed = !!onePiece?.timed || saysTime(text);
    const verbAsk = !timed && mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt ? verbOnName(text, sessions, computers || [], closed) : null;
    // A command the server read in other words ("db migration agent
    // closed? restart it"): its command rows lead, as if typed plainly.
    const serverText = !timed && mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt && !verbAsk && onePiece?.ask === "command" ? serverCommandText(onePiece.command) : "";
    const serverVerb = serverText ? verbOnName(serverText, sessions, computers || [], closed) : null;
    const cmd = !timed && mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt && !verbAsk ? commandFor(text, { sessions, computers: computers || [], actions }) : null;
    // One or two words that are part of open sessions' names (judge 5
    // daily 1): "Open <session>" rows lead, the best first; "Send it" comes
    // after them, so a name search never starts an agent.
    const named = !verbAsk && !cmd && !hit && !closedHit && !stopAsk && !unknownAt && mode === "one" ? nameMatches(text, sessions).slice(0, OPEN_ROWS_MAX) : [];
    const openRows: Row[] = twins.length
      ? twins
      : named.map((r, i) => ({
          ...sessionRow(r, i, manyDevices),
          key: "open:" + r.title,
          kind: "open",
          label: "Open " + nameWithComputer(r.title),
          icon: "chev-r",
        }));
    // A question about MindFlock itself ("how do I use this from my
    // phone", "where is Needs you") or a stop with a slip in it ("stop
    // allstop everything"): Ask how something works (or Stop all…) is the
    // Enter row and "Send it" comes second (judge 6 newcomer 1). A session's
    // name in the text still sends it there; a question about the person's
    // code holds no MindFlock word and stays a send.
    const plain = mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt && !cmd && !openRows.length && !serverVerb;
    const named1 = plain ? placeByCue(text.trim(), names) : null;
    // The server decided the kind (brief w130): a question about MindFlock
    // leads with Ask; a question about a session leads with that session.
    const serverAsk = plain ? onePiece?.ask : undefined;
    const lookRow = (serverAsk === "status" || onePiece?.lookTab) && onePiece?.look ? sessions.find((r) => r.title === onePiece.look) : undefined;
    const askFirst =
      plain && !lookRow && (serverAsk === "help" || (named1?.to?.kind !== "session" && !asksForLegend(text) && asksAboutMindFlock(text, [...names, wb.data?.repo?.name || ""])));
    if (cmd) lead = commandRow(cmd, actions, themeLight);
    else if (openRows.length) lead = null;
    else if (lookRow)
      lead = {
        ...sessionRow(lookRow, 0, manyDevices),
        key: "look:" + lookRow.title,
        kind: "lead",
        ...lookWords(onePiece?.lookTab, lookRow.name),
        icon: "chev-r",
        ...(onePiece?.lookTab === "question"
          ? { run: () => useUi.getState().openDecisions({ target: lookRow.title }) }
          : onePiece?.lookTab
            ? { run: () => (selectSession(lookRow.title, { open: true }), useUi.getState().openDiff(lookRow.title)) }
            : {}),
      };
    else if (serverAsk === "needs_you")
      lead = {
        key: "ask:needs-you",
        kind: "lead",
        label: "Open Needs you",
        sub: "everything waiting on you, and what the others are doing",
        icon: "st-asks",
        run: () => useUi.getState().openDecisions({ target: "" }),
      };
    else if (plain && looseStop(text)) lead = { ...stopRows({ kind: "all" }, null)[0], key: "stop:loose" };
    else if (askFirst)
      lead = {
        key: "ask",
        kind: "lead",
        label: askRowLabel(text),
        sub: "an answer from MindFlock's docs, and where it is · Send it is next",
        icon: "help",
        run: () => openAskHelp(text.trim()),
      };
    else if (!hit && !closedHit && !guest && asksForLegend(text)) lead = { ...fromAction(LEGEND_ACTION, "lead", 0), icon: "help" };
    // A reply ("yes", "no, don't…") is for a session, never a search or a
    // settings page (judge 10 newcomer 1: "yes" led with Settings).
    else if (!hit && !closedHit && (guest || (looksLikeFind(text) && !isReply(text)))) {
      const strongSetting =
        settings[0]?.strong ||
        searchSettings(q, 1).find((e) => {
          const s = settingsMatchScore(e, q.toLowerCase());
          return s >= 0 && s <= 4;
        });
      const nameStarts = foundSessions.find((r) => r.name.toLowerCase().startsWith(q.toLowerCase()));
      const closedLead = guest ? null : clearClosed(text, closed, sessions);
      if (nameStarts) lead = { ...sessionRow(nameStarts, 0, manyDevices), kind: "lead" };
      else if (closedLead) lead = { ...reopenRow(closedLead), kind: "lead" };
      else if (ranked.length && commandHolds(q, ranked[0].label) && !ranked[0].outward) lead = { ...fromAction(ranked[0], "lead", 0), icon: "chev-r" };
      else if (strongSetting && settingRows.length) lead = { ...settingRows[0], kind: "lead" };
    }
    if (stopAsk) {
      out.push({ id: "stop", label: stopAsk.kind === "all" ? "Stop" : "Session", rows: stopRows(stopAsk, useUi.getState().focused) });
    } else if (hit) {
      out.push({
        id: "open",
        label: "Session",
        rows: [{ key: "open:" + hit.title, kind: "open", label: "Open " + hit.name, sub: "That's its name · Enter opens it", icon: "chev-r", state: hit.state, run: () => selectSession(hit.title, { open: true }) }],
      });
    } else if (closedHit) {
      out.push({ id: "open", label: "Closed session", rows: [reopenRow(closedHit)] });
    } else if (verbAsk) {
      out.push({ id: "verb", label: verbAsk.hits.length > 1 ? "Sessions" : "Session", rows: verbRows(verbAsk, computers || [], () => setCursor(1)) });
    } else if (serverVerb) {
      out.push({ id: "verb", label: serverVerb.hits.length > 1 ? "Sessions" : "Session", rows: verbRows(serverVerb, computers || [], () => setCursor(1)) });
    } else if (openRows.length) {
      out.push({ id: "open", label: "Open a session", rows: openRows });
    } else if (lead) {
      out.push({ id: "lead", label: "Best match", rows: [lead] });
    }
    if (unknownAt && !atWaiting && !hit && !closedHit) {
      out.push({
        id: "unknown",
        label: "Send it to",
        rows: unknownNameRows(unknownAt, sessions, {
          send: (title) => void sendPicked(text, title),
          startNew: () => wbNow.current.viewProps.onDo(DEST_ORDER.indexOf("new")),
          open: () => setUnknownOpen(true),
          opened: unknownOpen,
          newDetail,
        }),
      });
    } else if (!guest && !stopAsk && (mode === "one" || mode === "many")) {
      const where = enterLine(mode, onePiece, placedRaw.ready);
      out.push({
        id: "dispatch",
        label: "Home",
        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many" ? sendManyWords(placed.pieces.length) : oneSendWords(onePiece), sub: where, icon: "send" }],
      });
      // Send it already starts a new session: "Start a new session" is not
      // listed twice (judge 9, finding 6). Each row keeps its DEST_ORDER index.
      const hidden = hiddenDest(mode, onePiece);
      out.push({
        id: "dests",
        label: "Where should your task go?",
        dests: true,
        rows: DEST_ORDER.map((id, i): Row => ({ key: "dest:" + id, kind: "dest", label: id, dest: i })).filter((r) => r.label !== hidden),
      });
    }
    // A held question: Ask how something works is always offered (brief
    // w130), one row under the places; never the Enter row here.
    if (mode === "one" && !guest && !askFirst && onePiece?.offerHelp && !onePiece.to)
      out.push({
        id: "ask",
        label: "Or ask MindFlock",
        rows: [{ key: "ask:offer", kind: "command", label: askRowLabel(text), icon: "help", run: () => openAskHelp(text.trim()) }],
      });
    if (onePlace) return out;
    const sessionRows = foundSessions
      .filter((r) => !(lead?.kind === "lead" && lead.key.startsWith("s:" + r.title + ":")))
      .filter((r) => !named.includes(r))
      .slice(0, SESSIONS_MAX)
      .map((r, i) => sessionRow(r, i, manyDevices));
    if (sessionRows.length) out.push({ id: "sessions", label: "Sessions", rows: sessionRows });
    const closedFound = guest
      ? []
      : findClosed(q, closed)
          .filter((r) => r.id !== closedHit?.id && !(lead && lead.key === "reopen:" + r.id))
          .slice(0, CLOSED_MAX)
          .map(reopenRow);
    if (closedFound.length) out.push({ id: "closed", label: "Recently closed", rows: closedFound });
    const commandRows: Row[] = [];
    const code = paletteCode(q);
    if (code.kind)
      commandRows.push({
        key: "code",
        kind: "command",
        label: code.kind === "anywhere" ? "Join your computers with this code" : "Join with " + (code.kind === "peer" ? "invite " : "code ") + code.code,
        hint: code.kind === "peer" ? "another person · People" : "your computers",
        run: () => void routePastedCode(q),
      });
    ranked
      .filter((a) => !(lead && lead.kind === "lead" && lead.label === a.label))
      .filter((a) => !(stopAsk && a.label.startsWith("Pause session — ")))
      .slice(0, COMMANDS_MAX)
      .forEach((a, i) => commandRows.push(fromAction(a, "command", i)));
    settingRows.filter((r) => !(lead && lead.label === r.label)).forEach((r) => commandRows.push(r));
    if (commandRows.length) out.push({ id: "commands", label: "Commands", rows: commandRows });
    const routeRows: Row[] = (plans.data || [])
      .filter((p) => q && fuzzyScore(q, p.name) >= 0 && fuzzyScore(q, p.name) < 1000)
      .slice(0, ROUTES_MAX)
      .map((p, i) => ({ key: "route:" + p.id + ":" + i, kind: "route", label: "Routes › " + p.name, icon: "route", run: () => openRoutesView() }));
    if (routeRows.length) out.push({ id: "routes", label: "Routes", rows: routeRows });
    const res = searched && searched.q === findText ? searched.res : null;
    const past: Row[] = searchRows(findText, res, searching).map((row, i) => ({
      key: "past:" + i,
      kind: "past",
      label: row.label,
      sub: row.sub,
      hint: row.hint,
      keepOpen: row.keepOpen,
      run: () => {
        if (row.kind === "enable")
          void setSearchEnabled(true)
            .then(() => {
              toast("Session search is on. The first index takes a few minutes.");
              setSearchTick((n) => n + 1);
            })
            .catch((err) => toast("Couldn't turn on session search: " + (err as Error).message));
        else if (row.kind === "hit" && row.hit) openPastSession({ target: { key: row.hit.key }, hit: row.hit });
        else setSearchTick((n) => n + 1);
      },
    }));
    if (past.length) out.push({ id: "past", label: "Past sessions", rows: past });
    return out;
  }, [mode, many, onePlace, scope, text, sessions, actions, showAll, placed.pieces.length, onePiece, guest, plans.data, searched, searching, findText, settingsSchema, closed, stopAsk, unknownAt, unknownOpen, atWaiting, sendPicked, newDetail, computers, themeLight, names, wb.data, lately]);

  const rows = useMemo(() => sections.flatMap((s) => s.rows), [sections]);
  useEffect(() => {
    if (cursor >= rows.length) setCursor(Math.max(0, rows.length - 1));
  }, [rows.length, cursor]);
  // A new kind of list puts the cursor on its first row (or where Tab asked).
  const cursorAfter = useRef<number | null>(null);
  useEffect(() => {
    setCursor(cursorAfter.current ?? 0);
    cursorAfter.current = null;
  }, [mode, onePlace]);

  const active = rows[cursor];
  const destSel = active?.kind === "dest" ? active.dest! : -1;
  const destStart = rows.findIndex((r) => r.kind === "dest");
  /** The cursor of destination `i` (a DEST_ORDER index): a hidden one is not
   * in the rows, so the place is looked up, never counted from the first. */
  const destAt = (i: number) => rows.findIndex((r) => r.kind === "dest" && r.dest === i);
  const destHidden = hiddenDest(mode, onePiece);

  useEffect(() => {
    if (!active) return;
    panelRef.current?.querySelector<HTMLElement>(`[data-row="${CSS.escape(active.key)}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  if (!open) return <PastSessionSlot />;

  // --- doing ---------------------------------------------------------------------
  const runRow = (r: Row | undefined) => {
    if (!r) return;
    if (r.kind === "dispatch") {
      // An "@name" the server has not answered for yet: Enter waits.
      if (atWaiting) return;
      // Asked here, a new session first: Enter starts it (through Home,
      // with its wait and Undo), as the row below would.
      if (onePiece?.enterFirst) {
        wb.viewProps.onDo(DEST_ORDER.indexOf("new"));
        return;
      }
      void send(text);
      return;
    }
    if (r.kind === "dest") {
      wb.viewProps.onDo(r.dest!);
      return;
    }
    if (r.keepOpen) {
      r.run?.();
      if (!r.moves) setCursor(0);
      return;
    }
    // A whole sentence that only opened something is not done with: it stays
    // for the next opening (judge 13: a request that began like a question).
    if (!keepsWords(r.key, text)) write("");
    close();
    r.run?.();
  };

  const onKey = (e: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    const ne = e.nativeEvent;
    if (ne.isComposing) return;
    if (files.composer.onKeyDown(e)) return; // the file: picker took the key
    if (e.key === "Escape") {
      e.preventDefault();
      close();
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (e.altKey || e.shiftKey || e.metaKey || e.ctrlKey) return;
      // Inside several lines the caret moves first; at the edge, the list.
      const el = e.currentTarget;
      const pos = el.selectionStart ?? 0;
      if (e.key === "ArrowUp" && text.lastIndexOf("\n", pos - 1) >= 0) return;
      if (e.key === "ArrowDown" && text.indexOf("\n", pos) >= 0) return;
      e.preventDefault();
      if (!rows.length) return;
      setCursor((c) => (e.key === "ArrowDown" ? Math.min(rows.length - 1, c + 1) : Math.max(0, c - 1)));
      return;
    }
    if (newOn && e.key === "Enter" && !e.shiftKey && !text.trim().startsWith("@")) {
      e.preventDefault();
      startNew.current?.();
      return;
    }
    if (e.key === "Tab" && !newOn && !e.altKey && !e.ctrlKey && !e.metaKey && text.trim() && !guest) {
      if (mode === "many" && !onePlace) {
        e.preventDefault();
        // The rows rebuild as list 2; land on the first destination.
        cursorAfter.current = 1;
        wb.viewProps.onSelect(0);
        setOnePlace(true);
        return;
      }
      if (destStart >= 0) {
        e.preventDefault();
        let next = destSel < 0 ? (e.shiftKey ? DEST_ORDER.length - 1 : 0) : cycleDest(destSel, e.shiftKey ? -1 : 1);
        if (DEST_ORDER[next] === destHidden) next = cycleDest(next, e.shiftKey ? -1 : 1);
        setCursor(destAt(next));
        wb.viewProps.onSelect(next);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      // A picture still on its way: Enter waits for it, then goes.
      if (files.waitThen(() => pressEnter(fieldRef.current))) return;
      // Only pictures: where they go is asked, never guessed.
      if (!many && cursor === 0 && codesOnly(text)) {
        toast(ALONE_WORDS);
        return;
      }
      if (wb.viewProps.confirm) {
        wb.viewProps.onConfirm?.();
        return;
      }
      if (many) void send(text);
      else runRow(active);
    }
  };

  // --- drawing -------------------------------------------------------------------
  const footState = many ? "many" : "list";
  const placeholder = guest ? TOP_BOX_PLACEHOLDER_GUEST : scope === "sessions" ? "Find a session — name, branch, task or computer…" : TOP_BOX_PLACEHOLDER;
  const optId = (r: Row) => "palette-opt-" + rows.indexOf(r);

  const drawRow = (r: Row) => {
    const on = r === active;
    return (
      <div
        key={r.key}
        id={optId(r)}
        data-row={r.key}
        role="option"
        aria-selected={on}
        className={"tbx-row" + (on ? " is-on" : "") + (r.kind === "dispatch" ? " is-dispatch" : "")}
        onMouseMove={() => !on && setCursor(rows.indexOf(r))}
        onClick={() => {
          if (files.waitThen(() => (document.querySelector('[data-row="' + CSS.escape(r.key) + '"]') as HTMLElement | null)?.click())) return;
          runRow(r);
        }}
      >
        <span className="tbx-ic" aria-hidden="true">
          {r.icon ? <Icon name={r.icon} size={14} /> : null}
        </span>
        <span className="tbx-text">
          <span className="tbx-label">{r.label}</span>
          {r.sub ? <span className="tbx-sub">{r.sub}</span> : null}
        </span>
        {r.state ? <StateChip label={r.state.label} tone={r.state.tone as StateTone} size="sm" title={r.state.title || undefined} className="tbx-state" /> : null}
        {r.hint && !on ? <span className={"tbx-hint" + (isKeyHint(r.hint) ? " is-key" : "")}>{isKeyHint(r.hint) ? platformKey(r.hint, mac) : r.hint}</span> : null}
        {on ? <Kbd>Enter</Kbd> : null}
      </div>
    );
  };

  return (
    <>
      <PastSessionSlot />
      <div id="palette" ref={panelRef} className={"mf-float tbx" + (pickerOpen ? " is-under" : "")} role="dialog" aria-label="The top box">
        <div className="tbx-head">
          <Icon name={guest ? "search" : "send"} size={14} />
          <textarea
            id="palette-input"
            ref={fieldRef}
            className="tbx-field"
            rows={fieldRows(text)}
            role="combobox"
            aria-label={guest ? "Find a session or a command" : "Tell your agents anything, or find a session"}
            aria-expanded="true"
            aria-controls="palette-list"
            aria-autocomplete="list"
            aria-activedescendant={active && active.kind !== "dest" ? optId(active) : active?.kind === "dest" ? "tbx-dests-" + DEST_ORDER[active.dest!] : undefined}
            placeholder={newOn ? "What should the new session do?" : placeholder}
            autoComplete="off"
            spellCheck={false}
            value={text}
            onPaste={files.composer.onPaste}
            onDragOver={files.composer.onDragOver}
            onDragLeave={files.composer.onDragLeave}
            onDrop={files.composer.onDrop}
            onChange={(e) => {
              write(e.target.value);
              files.composer.onInput(e.target);
              if (!e.target.value.trim()) setOnePlace(false);
              setCursor(0);
            }}
            onKeyDown={onKey}
          />
          {files.composer.attach}
          {guest ? null : (
            <button
              type="button"
              className={chipClass({ selected: newOn }) + " tbx-new"}
              aria-pressed={newOn}
              title={platformKey("Alt+N", mac)}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => setNewOn((v) => !v)}
            >
              New session
            </button>
          )}
          <Kbd>Esc</Kbd>
        </div>
        {files.composer.chips}
        {files.composer.popup}
        {/* New's cards carry each one's computer. */}
        {newOn ? null : <PlacePicker text={text} guest={guest} pieces={placed.ready ? placed.pieces : null} failed={placed.failed} />}
        <div className="tbx-body" id="palette-list">
          {newOn && !text.trim().startsWith("@") ? (
            <div className="tbx-newstart">
              {newPages ? (
                <newPages.NewStart
                  text={text}
                  here={here || null}
                  hint="Enter starts · Shift+Enter: one more session"
                  bind={(f) => (startNew.current = f)}
                  onDone={(entry) => {
                    write("");
                    close();
                    if (entry) noticeIfAway(entry);
                  }}
                />
              ) : null}
            </div>
          ) : (
            <>
              {mode === "empty" && !guest && scope !== "sessions" ? (
                <div className="tbx-hintcard">
                  <Icon name="send" size={14} />
                  <span>
                    <b>Write as much as you like.</b> Enter sends it; with {SEVERAL_LINES_TOP}. {platformKey("Shift+Enter", onMac())} adds a line. Type a session's name to open it.{" "}
                    <Button size="sm" variant="secondary" onClick={() => (write(EXAMPLE_TEXT), fieldRef.current?.focus())}>
                      Try an example
                    </Button>
                  </span>
                </div>
              ) : null}
              {sections.map((s) =>
                s.dests ? (
                  <div key={s.id} className="tbx-dests">
                    <WorkBoxView
                      {...wb.viewProps}
                      id="tbx"
                      selected={destSel}
                      foot={false}
                      hide={destHidden || undefined}
                      onSelect={(i) => {
                        wb.viewProps.onSelect(i);
                        setCursor(destAt(i));
                      }}
                      onDo={(i) => {
                        setCursor(destAt(i));
                        wb.viewProps.onDo(i);
                      }}
                      // A session picked under Pick one is where Enter sends
                      // now: its row takes the highlight (the desktop walk:
                      // Enter still did what Send it said, a schedule).
                      onPick={(picked) => {
                        wb.viewProps.onPick(picked);
                        setCursor(destAt(DEST_ORDER.indexOf("send")));
                      }}
                    />
                  </div>
                ) : (
                  <div key={s.id} className="tbx-section" role="listbox" aria-label={s.label}>
                    <div className="tbx-slabel" aria-hidden="true">
                      {s.label}
                    </div>
                    {s.rows.map(drawRow)}
                    {s.id === "dispatch" && !many && onePiece?.to?.kind === "session" ? (
                      <span className="tbx-wrong" onMouseDown={(e) => e.preventDefault()}>
                        <WrongOne
                          others={wb.viewProps.others.filter((o) => o.title !== (onePiece.to as { title?: string }).title)}
                          onPick={(o) => void sendPicked(text, o.title)}
                        />
                      </span>
                    ) : null}
                    {s.id === "dispatch" && many ? (
                      <Previews
                        pieces={placed.pieces}
                        sessions={sessions.map((r) => r.title)}
                        changed={changed}
                        onPick={(key, place) => {
                          pickedFrom.current = new Set(lineKeys(splitThoughts(text)));
                          setChanged(new Set());
                          setPicks((m) => ({ ...m, [key]: place }));
                          // Back to the words, so Enter sends: the menu
                          // returns focus only when it is still inside it,
                          // and the row it came from may have moved.
                          fieldRef.current?.focus({ preventScroll: true });
                        }}
                      />
                    ) : null}
                    {s.id === "dispatch" && many ? (
                      <button type="button" className="tbx-more" onClick={() => (setOnePlace(true), fieldRef.current?.focus())}>
                        Or send all of it to one place
                        <Kbd>Tab</Kbd>
                      </button>
                    ) : null}
                  </div>
                )
              )}
              {!rows.length && mode !== "empty" ? <div className="tbx-empty">Nothing matches</div> : null}
            </>
          )}
        </div>
        <div className="tbx-foot">{newOn ? platformKey("Alt+N", mac) + " back to sending · Esc close" : wb.viewProps.busy ? "Working on it…" : sending ? "Splitting it into thoughts…" : footerWords(footState, mac)}</div>
      </div>
    </>
  );
}

/** "csv-export", "New session · in acme-api": a place, sessions by the name
 * their row shows. */
/** The destination the top box leaves out because the Enter row already
 * names it: "new" while one thought's Send it starts a new session, "send"
 * while it goes to a session ("Goes to api-auth", with Wrong one? on it), so
 * the same place is never listed twice (judge 9, finding 6; the lead's
 * Ctrl+P note). */
export function hiddenDest(mode: string, piece: Pick<Piece, "to" | "enterFirst"> | null | undefined): string {
  if (mode !== "one") return "";
  // Enter starts the new session: it is not listed twice.
  if (piece?.enterFirst) return "new";
  const k = piece?.to?.kind;
  return k === "new" ? "new" : k === "session" ? "send" : "";
}

/** Rows that only open a place, and words long enough to be a message. */
export function keepsWords(rowKey: string, text: string): boolean {
  return /^(?:look:|ask:needs-you|s:)/.test(rowKey) && text.trim().split(/\s+/).length >= 4;
}

/** The words name a time of day or a day near: a command in them is for
 * then, not for now. */
export function saysTime(text: string): boolean {
  return /\b(?:(?:at|by|around)\s+(?:\d{1,2}(?::\d{2})?\b|noon|midnight)|\d{1,2}(?::\d{2})?\s?[ap]\.?m\b|tonight|tomorrow|this (?:morning|afternoon|evening)|in (?:an?|half an|\d+|two|three|five|ten) (?:min(?:ute)?s?|hours?|hrs?))\b/i.test(text);
}

/** The row that opens a session for what was asked about it. */
export function lookWords(tab: Piece["lookTab"], name: string): { label: string; sub: string } {
  if (tab === "diff") return { label: "Open the diff of " + name, sub: "what it changed · nothing is sent" };
  if (tab === "ship") return { label: "Open " + name + " to ship it", sub: "its diff, with its next step on the tile · nothing ships from here" };
  if (tab === "question") return { label: "Open the question of " + name, sub: "it waits on your answer · nothing is answered from here" };
  return { label: "Open " + name, sub: "a question about " + name + ": its state · nothing is sent" };
}

/** The Enter row's words for one thought: a held one is not sent by Enter,
 * it asks where it goes ("Send it · Not sent yet" said two things). */
export function oneSendWords(one: Piece | null): string {
  if (one?.enterFirst) return "Start a new session";
  return one && !one.to && one.choices.length ? "Choose where it goes" : sendAllWords(1);
}

function placeLabel(p: Place): string {
  if (p.kind !== "session") return placeWords(p);
  const how = sessionHow(p);
  // With other computers the server says where (`computer`): every line
  // reads "api-auth on this computer" or "trainer on ML-Rig-2023".
  const names = p.computer ? namesLine([p.title, ...(p.also || [])].map(bareTitle)) + " on " + p.computer : namesLine([p.title, ...(p.also || [])].map(nameWithComputer));
  return names + (how ? " · " + how : "");
}

/** The Enter row's small line: where Enter sends it, the very place the
 * server gave ("Goes to worker-schema · as its answer: Postgres", "Goes to
 * New session · in acme-web"); held, why; not known yet, still looking. Several
 * thoughts: each line below says its own. */
export function enterLine(mode: string, one: Piece | null, ready: boolean): string {
  if (mode === "one" && one) {
    if (one.to) return "Goes to " + placeLabel(one.to);
    // Its reason, also when it holds no place to offer; "Looking…" is only
    // for a thought the server has not answered yet.
    return one.why || "Not sure where this goes";
  }
  return ready ? "each goes where its line says" : LOOKING;
}

function placeIcon(p: Place): IconName {
  return p.kind === "session" ? "terminal" : p.kind === "new" ? "plus" : p.kind === "idea" ? "idea" : p.kind === "remind" ? "check" : "schedule";
}

/** "Send all 6 thoughts"; past 12, Dispatch sends 11 and holds the rest as
 * one piece for you to place (the engine's PIECES_MAX). */
export const PIECES_MAX = 12;

/** "Past session" (a search result, a closed one): drawn by the lazy chunk
 * (lib/pagesChunk), warmed long before the first press. */
function PastSessionSlot() {
  const pages = usePagesChunk(!!usePastSession());
  return pages ? <pages.PastSessionDialog /> : null;
}

export function sendManyWords(n: number): string {
  return n > PIECES_MAX ? "Send " + (PIECES_MAX - 1) + " thoughts; the rest waits for you" : sendAllWords(n);
}

/** A thought's words as Dispatch matches a pick to its piece: case,
 * spacing and the end's punctuation ignored (routes/dispatch _quote_key). */
export function quoteKey(text: string): string {
  return String(text || "")
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .join(" ")
    .replace(/[\s.!?;,]+$/, "");
}

/** Each line's key: its words (quoteKey) and which time those words come,
 * so two lines that read the same keep a place each. */
export function lineKeys(lines: readonly string[]): string[] {
  const seen = new Map<string, number>();
  return lines.map((l) => {
    const k = quoteKey(l);
    const n = seen.get(k) ?? 0;
    seen.set(k, n + 1);
    return k + "#" + n;
  });
}

/** A place as POST /api/dispatch takes it: the server's own when it gave
 * it, else what a pick by hand says (a schedule's time is read again from
 * the line's own words). */
export const wirePlace = wireOf;

/** What Enter does with the box's text. The server's lines known
 * (`preview`): every line, in order, with the place it showed (a held one
 * stays held), which the server takes as it is, so what the line said is
 * what is sent. Not known (null): the text alone (Dispatch splits it). A
 * line placed by hand goes with its pick (`picked`). A pick that fits no
 * line any more (the text was edited after it): nothing is sent; the pick
 * is dropped and `changed` names the lines to check ("*" when the line is
 * gone). */
export function sendPlan(
  text: string,
  picks: Readonly<Record<string, Place>>,
  preview: readonly Piece[] | null,
  pickedFrom: ReadonlySet<string>
): { go: true; pieces: SeenPiece[] | null } | { go: false; picks: Record<string, Place>; changed: string[] } {
  const picked = Object.keys(picks);
  if (!picked.length) return { go: true, pieces: preview && preview.length ? seenPieces(preview) : null };
  const lines = preview && preview.length ? preview.map((p) => p.quote) : splitThoughts(text);
  const keys = lineKeys(lines);
  if (picked.some((k) => !keys.includes(k))) {
    const kept: Record<string, Place> = {};
    for (const k of picked) if (keys.includes(k)) kept[k] = picks[k];
    const changed = keys.filter((k) => !kept[k] && !pickedFrom.has(k));
    return { go: false, picks: kept, changed: changed.length ? changed : ["*"] };
  }
  const seen = preview || [];
  const shown = new Map(lineKeys(seen.map((p) => p.quote)).map((k, i) => [k, seen[i]] as const));
  return {
    go: true,
    pieces: lines.map((quote, i): SeenPiece => {
      const mine = picks[keys[i]];
      if (mine) return { quote, to: wirePlace(mine), picked: true };
      const line = shown.get(keys[i]);
      if (!line) return { quote };
      return line.to ? { quote, to: wirePlace(line.to) } : { quote, held: true };
    }),
  };
}

/** What a line the person must look at again says (an edit left its pick
 * on no line). */
export const LINE_CHANGED = "This line changed: check where it goes";

/** The places a thought can be sent to before Send, in one menu: a new
 * session, an idea, or any running session. */
export function changeEntries(sessions: readonly string[], now: Place | null, pick: (p: Place) => void): MenuEntry[] {
  const on = (p: Place) => !!now && now.kind === p.kind && (p.kind !== "session" || (now.kind === "session" && now.title === p.title));
  const fresh: Place = { kind: "new", why: "You picked it" };
  const idea: Place = { kind: "idea", why: "You picked it" };
  return [
    { id: "new", label: "New session", icon: "plus", checked: on(fresh), onSelect: () => pick(fresh) },
    { id: "idea", label: "Save as an idea", icon: "idea", checked: on(idea), onSelect: () => pick(idea) },
    ...sessions.map((title): MenuEntry => {
      const p: Place = { kind: "session", title, how: "picked", why: "You picked it", confidence: "" };
      return { id: "s:" + title, label: "Send to " + nameWithComputer(title), icon: "terminal", checked: on(p), onSelect: () => pick(p) };
    }),
  ];
}

/** "Change": where one thought goes, before anything is sent. */
function ChangePlace({ piece, pickKey, sessions, onPick }: { piece: Piece; pickKey: string; sessions: readonly string[]; onPick(key: string, p: Place): void }) {
  const m = useMenuTrigger<HTMLButtonElement>();
  return (
    <>
      <button type="button" className="btn btn-ghost btn-sm tbx-change" {...m.triggerProps} aria-label={"Change where “" + piece.quote + "” goes"}>
        Change
      </button>
      {m.open && <Menu {...m.menuProps} label="Where it goes" align="end" width={260} entries={changeEntries(sessions, piece.to, (p) => onPick(pickKey, p))} />}
    </>
  );
}

/** Where each thought will go (several thoughts), one line each, each with
 * Change to send it elsewhere before Send. Past 12 the last line is the rest
 * of the text, held for you to place. */
function Previews({
  pieces,
  sessions,
  changed,
  onPick,
}: {
  pieces: Piece[];
  sessions: readonly string[];
  changed: ReadonlySet<string>;
  onPick(key: string, p: Place): void;
}) {
  const over = pieces.length > PIECES_MAX;
  const shown = over ? pieces.slice(0, PIECES_MAX - 1) : pieces;
  const keys = lineKeys(pieces.map((p) => p.quote));
  return (
    <div className="tbx-previews" aria-label="Where each thought will go">
      {shown.map((p, i) => (
        <div key={i} className={"tbx-prev" + (p.to ? "" : " is-held") + (changed.has(keys[i]) ? " is-changed" : "")}>
          <span className="tbx-q">“{p.quote}”</span>
          <span className="tbx-to">
            {p.to ? (
              <>
                <span className="tbx-arrow" aria-hidden="true">
                  →
                </span>
                <Icon name={placeIcon(p.to)} size={12} />
                <b>{placeLabel(p.to)}</b>
              </>
            ) : p.choices.length ? (
              <>
                <Icon name="st-asks" size={12} className="tbx-mark" />
                <span className="tbx-warn">{p.why || "held until you pick a place"}</span>
              </>
            ) : (
              <span className="tbx-muted">{LOOKING}</span>
            )}
            <ChangePlace piece={p} pickKey={keys[i]} sessions={sessions} onPick={onPick} />
          </span>
          {changed.has(keys[i]) ? (
            <span className="tbx-warn tbx-changed" role="status">
              {LINE_CHANGED}
            </span>
          ) : null}
        </div>
      ))}
      {changed.has("*") ? (
        <div className="tbx-warn tbx-changed" role="status">
          A line you placed changed: check where each goes
        </div>
      ) : null}
      {over ? (
        <div className="tbx-prev is-held">
          <span className="tbx-q">“{pieces.slice(PIECES_MAX - 1).map((p) => p.quote).join(" ")}”</span>
          <span className="tbx-to">
            <Icon name="st-asks" size={12} className="tbx-mark" />
            <span className="tbx-warn">the rest, held until you pick a place</span>
          </span>
        </div>
      ) : null}
    </div>
  );
}
