/** One session row (ports app.js section 9's _createSidebarRow /
 * _updateSidebarRow / _instActionsHtml / _rowAction). */

import { withHubDrop } from "../hub/hubDrop";
import {
  memo,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type MouseEvent,
  type ReactElement,
  type CSSProperties,
} from "react";
import { rowDndProps } from "./rowDnd";
import { actionsMode, chipsUnder, markIsBad, marksInline, marksToFold, markWords, NAME_FLOOR, ROW_ACTIONS_W } from "../../lib/rowMarks";
import { forgetRowFit, isRailNarrow, noteRowFit, subscribeRailFit } from "./railFit";
import { askedQuestion, type NestInfo } from "./ordering";
import type { BackgroundJob, Instance } from "../../api/types";
import { queryClient, useConfig } from "../../state/queries";
import { useUi } from "../../state/store";
import { chipState, checkChip, effectiveActivity } from "../../lib/stage";
import { chipOf, chipSaidWords, STATE_WORDS, withoutChipWords } from "../../lib/stateWords";
import { StateChip, stateChipClass } from "../ui/StateChip";
import {
  agentBlocked,
  agentBlockedLine,
  agentBlockedState,
  deriveSessionState,
  idleUncommittedText,
  needsYouAction,
  startFailedHint,
  uncommittedWhat,
  type NeedsYouAct,
} from "../../lib/sessionState";
import { carryOn } from "../../lib/sendPrompt";
import { waitLine as waitLineOf } from "../../lib/waitWhy";
import { AgentBlockedChip } from "../setup/AgentBlocked";
import { useSetup } from "../setup/useSetup";
import { reviveSession, startSession } from "../../lib/revive";
import { wakeSession } from "../../lib/wake";
import { cancelWaiting, startWaiting } from "../../lib/launchGate";
import { backgroundChip, backgroundJobs } from "../../lib/backgroundJobs";
import { longChip, longCommandsOf, longLine } from "../../lib/longCommandWords";
import { leaveLongCommand, stopLongCommand } from "../../lib/longCommands";
import { fairShareOf, giveFullSpeed, pinFairShare, SLOWED_LABEL, slowedNote, slowedTitle } from "../../lib/fairShare";
import type { FairShare, LongCommand } from "../../api/types";
import { expectBackgroundJob, stopBackgroundJob } from "../../lib/stopBackgroundJob";
import { EXPECT_PRESETS, expectOf, formatSpan, parseDuration } from "../../lib/jobExpectation";
import { sessionLabel } from "../../lib/sessionLabel";
import { useNow } from "../../lib/useNow";
import {
  MAX_TITLE_LEN,
  cleanupMissing,
  commitSession,
  folderInUseText,
  ideSession,
  popOutSession,
  rerunSetup,
  selectSession,
} from "../../lib/sessionActions";
import { focusPopout, popoutSupported, usePopouts } from "../../lib/popout";
import { tearOffPlacement } from "../grid/tearOff";
import { nameTakenBy } from "../../lib/windowName";
import { renameSession } from "../../lib/renameSession";
import { peekTerm, subscribeTermStates } from "../../lib/terminals";
import { codemapSeenAt, redZoneChip, subscribeCodemapSeen } from "../../lib/codemapSeen";
import { zoneChipFocus } from "../../lib/mapEntry";
import {
  inFamily,
  lineageMark,
  parentChip,
  rollup,
  shipLine,
  workerLine,
  type ShipTask,
} from "../../lib/agentMessages";
import { openTeamRun, pasteWrapup } from "../../lib/flockActions";
import { forkBlockReason } from "../../lib/playbooks";
import { isEditingTarget } from "../../lib/keymap";
import { AnswerStrip, type AnswerStripHandle } from "../AnswerStrip";
import { leadChip, leadLine, railExtraChips } from "../../lib/splitRun";
import { RUN_DONE_STATES, type RunInfo } from "../../lib/runs";
import type { RunDTO } from "../../api/types";
import { SessionMenu, endingLabel } from "./SessionMenu";
import { RowMenu, type RowMenuOpen } from "./RowMenu";
import { MidName } from "./MidName";
import { TaskLine, taskLineOf } from "./TaskLine";
import { needsText, useFamilyOpen, workersText, type FamilyMark } from "../../lib/familyFold";
import { railChipWords } from "../../lib/railChip";
import { closingLine, orphanLine, setKeepOpen } from "../../lib/autoClose";
import { arrivingLine, cancelArrival } from "../../lib/placement";
import { openWalkingSession } from "../../lib/verifyActions";
// lib/sessionMenu's model, with Verify in it.
import { sessionMenu } from "./verifyMenu";
import { PresenceDots } from "../presence/Presence";
import { GuestPills } from "../presence/GuestPill";
import { useMe } from "../../lib/presence";
import { PEER_SCREEN, peerChip } from "../../lib/peer";
import { isOfflinePeerRow, isPeerRow, peerRowChip } from "../../lib/peerSessions";
import { actionCtx, sessionAction } from "../../lib/sessionActionTable";
import { openSettings } from "../../lib/openSettings";
import { VerdictChip } from "../dialogs/VerdictChip";
import { JointVerdictChip } from "../settings/screens/peer/JointCheck";
import { owedGroups, owedNoteOf, owedTip } from "../../lib/stopAsks";
import { PortChips } from "./PortChips";
import { Icon } from "../../icons";

/** After an inline rename ends, a click this soon is the same gesture (the
 * click that blurred the input) and must not also act on the row. */
const DBLCLICK_MS = 300;

function displayTitle(inst: Instance): string {
  return (inst as unknown as { display_title?: string }).display_title || inst.title || "";
}

/** Family nesting geometry (px, in the row's own box). The status dot of a
 * flat row is centred at x≈32 (12px padding + the 11px number + a 5px gap);
 * each level moves the dot onwards right by NEST_STEP, and a level's
 * connector runs down the centre of its PARENT's dot. The number column never
 * moves: numbering is railOrder's, nesting is paint. */
const NEST_STEP = 14;
const NEST_X0 = 32;
const nestX = (depth: number) => NEST_X0 + NEST_STEP * (depth - 1);

/** The connector lines of one nested row. `part` "row" draws inside the
 * `.inst-row` (so the elbow can meet the dot at the row's vertical middle);
 * "tail" draws through whatever hangs under the row — the answer strip, the
 * actions menu — and on across the gap to the next row, so a family's guide
 * never breaks around a blocked worker's buttons. */
function NestLines({ nest, part }: { nest: NestInfo; part: "row" | "tail" }) {
  const lines: ReactElement[] = [];
  for (let k = 1; k < nest.depth; k++)
    if (nest.guides[k])
      lines.push(<span key={"g" + k} className="nl nl-v" style={{ left: nestX(k) }} />);
  if (part === "row") {
    if (nest.depth) {
      lines.push(
        <span key="elbow" className="nl nl-elbow" style={{ left: nestX(nest.depth), width: NEST_STEP - 5 }} />
      );
      if (nest.more) lines.push(<span key="more" className="nl nl-down" style={{ left: nestX(nest.depth) }} />);
    }
    if (nest.stem) lines.push(<span key="stem" className="nl nl-stem" style={{ left: nestX(nest.depth + 1) }} />);
  } else {
    if (nest.depth && nest.more)
      lines.push(<span key="more" className="nl nl-v" style={{ left: nestX(nest.depth) }} />);
    if (nest.stem) lines.push(<span key="stem" className="nl nl-v" style={{ left: nestX(nest.depth + 1) }} />);
  }
  return lines.length ? <>{lines}</> : null;
}

const FLAT: NestInfo = { depth: 0, more: false, guides: [], stem: false };
const NO_KIDS: Instance[] = [];

interface Props {
  inst: Instance;
  idx: number;
  /** Draw the Alt+N number (off in the calm first hour — lib/calm.ts). */
  numbered?: boolean;
  onScreen: boolean;
  dropCue: "above" | "below" | null;
  onDragState(title: string | null): void;
  onDropCue(title: string, cue: "above" | "below" | null): void;
  onDropRow(dragTitle: string, targetTitle: string, before: boolean): void;
  /** Visual family nesting (`railNesting`); absent = flat. */
  nest?: NestInfo;
  /** The live sessions whose `parent` is this one (its workers), rail order. */
  kids?: Instance[];
  /** Its family's mark (lib/familyFold): folded or not, and which of the
   * workers the fold hides need you. Absent for a row with no workers. */
  fold?: FamilyMark;
  /** This row's `parent` is a live session on this rail. */
  parentLive?: boolean;
  /** Its group's view of this session (ship lanes): escalations, approvals. */
  runTask?: ShipTask | null;
  /** The group this session LEADS (a split, or one-for-all), when it does. */
  leadRun?: RunInfo | null;
}

/** A roll-up count's words on its chip. The table's word for a worker that
 * stopped on a failure is Step failed (lib/stateWords); a count reads "2
 * failed" in the red chip, the same word, never "2 step failed". (It read
 * "2 halted" while the word was Halted.) */
export function rollChipWords(text: string): string {
  return text.replace(/\bhalted$/, "failed");
}

/** The row ✕'s double-click guard: after a ✕, the next row slides up under
 * the pointer, so a second ✕ within this window is ignored. */
export const CLOSE_GUARD_MS = 400;
let lastCloseClick = 0;
/** True (ignore it) when a ✕ lands within CLOSE_GUARD_MS of the last one. */
export function closeGuarded(now: number): boolean {
  if (now - lastCloseClick < CLOSE_GUARD_MS) return true;
  lastCloseClick = now;
  return false;
}

/** What committing an inline rename does: keep the name (blank or unchanged),
 * refuse it (another session has it — the edit stays open), or rename. */
export function inlineRenameVerdict(
  raw: string,
  shown: string,
  takenBy: (name: string) => string
): { kind: "keep" } | { kind: "taken"; name: string } | { kind: "rename"; name: string } {
  const name = raw.trim();
  if (!name || name === shown) return { kind: "keep" };
  if (takenBy(name)) return { kind: "taken", name };
  return { kind: "rename", name };
}

/** The reason under a refused inline rename: the Rename dialog's words. */
export function renameTakenText(name: string): string {
  return "Another session is already named “" + name + "”.";
}

/** What a key pressed on a rail row itself (not a control inside it) does:
 * ↑/↓ (and Home/End) move between rows, Enter selects, F2 renames. Null for
 * any other key, or one with a modifier held. */
export function railRowKey(e: {
  key: string;
  ctrlKey?: boolean;
  metaKey?: boolean;
  altKey?: boolean;
  shiftKey?: boolean;
}): "up" | "down" | "first" | "last" | "select" | "rename" | null {
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return null;
  switch (e.key) {
    case "ArrowUp":
      return "up";
    case "ArrowDown":
      return "down";
    case "Home":
      return "first";
    case "End":
      return "last";
    case "Enter":
      return "select";
    case "F2":
      return "rename";
    default:
      return null;
  }
}

/** Move the keyboard to the row above / below (or the first / last) in the
 * rail as drawn — rows of every device group and family alike. */
function moveRowFocus(from: HTMLElement, dir: "up" | "down" | "first" | "last") {
  const list = from.closest("#instance-list") || from.parentElement;
  if (!list) return;
  const rows = Array.from(list.querySelectorAll<HTMLElement>("li.inst[tabindex]"));
  const at = rows.indexOf(from);
  const next =
    dir === "first" ? rows[0] : dir === "last" ? rows[rows.length - 1] : rows[at + (dir === "up" ? -1 : 1)];
  next?.focus();
}

/** A mark folded into the row's "+N": what it says, and whether it does
 * something when chosen (its own button: opens its menu or its place). */
interface FoldedMark {
  words: string;
  acts: boolean;
  /** Says something went wrong (lib/rowMarks markIsBad). */
  bad: boolean;
}

function sameFolded(a: FoldedMark[], b: FoldedMark[]): boolean {
  return a.length === b.length && a.every((m, i) => m.words === b[i].words && m.acts === b[i].acts && m.bad === b[i].bad);
}

let measureCanvas: HTMLCanvasElement | null = null;

/** The width `text` takes in `el`'s font. */
function textWidth(el: HTMLElement, text: string): number {
  if (!text) return 0;
  measureCanvas ??= document.createElement("canvas");
  const ctx = measureCanvas.getContext("2d");
  if (!ctx) return 0;
  ctx.font = getComputedStyle(el).font;
  return Math.ceil(ctx.measureText(text).width) + 1;
}

/** The width a row's name keeps while marks are present (lib/rowMarks). */
function floorWidth(el: HTMLElement): number {
  const text = el.textContent || "";
  // A short name whole; a long one's first NAME_FLOOR characters and its "…".
  return textWidth(el, text.length > NAME_FLOOR ? text.slice(0, NAME_FLOOR) + "…" : text);
}

/** A mark's drawn box (its children's, for a display:contents wrapper). */
function drawn(el: HTMLElement): number {
  const w = el.getBoundingClientRect().width;
  if (w > 0) return w;
  let sum = 0;
  for (const c of Array.from(el.children)) sum += (c as HTMLElement).getBoundingClientRect().width;
  return sum;
}

/** A mark's classes and tones, its own and its children's (lib/rowMarks
 * markIsBad reads them). */
function classesOf(k: Element): string {
  return [k, ...Array.from(k.querySelectorAll("*"))].map((el) => (el.getAttribute("class") || "") + " " + (el.getAttribute("data-tone") || "")).join(" ");
}

/** Apply lib/rowMarks to a row's drawn marks: data-folded on the ones that
 * fold (SidebarRow.css hides them). The marks sit on the row's sub-line,
 * after its words (`.row-sub`): as many as fit there show, most urgent
 * first; the rest fold into "+N" (marksToFold). The words keep their first
 * NAME_FLOOR characters at least. On the name's line, the name's box (the
 * row's .meta) keeps the name's first NAME_FLOOR characters as its
 * min-width, unless the state chip itself can't sit beside it: then the
 * name gives way (the state chip is never cut). */
function measureMarks(
  box: HTMLElement,
  title: HTMLElement | null,
  words: HTMLElement | null,
): { marks: FoldedMark[]; els: HTMLElement[]; chipUnder: boolean; drops: boolean } {
  const sub = box.parentElement;
  let chipUnder = false;
  // Whether the chip would go under the name with the ⋮ ✕ room kept
  // (lib/rowMarks railNarrow: the rail is narrow while any row's would).
  let drops = false;
  // How much the chip grows when the row is hovered (an offline chip's
  // "↻ Restart" joins it then): the decisions below leave room for it, so
  // hovering never changes the row's lines.
  let chipGrows = 0;
  const row = sub?.parentElement || null;
  const kids = (Array.from(box.children) as HTMLElement[]).filter((k) => !k.classList.contains("row-more"));
  for (const k of kids) k.removeAttribute("data-folded");
  const present = kids.filter((k) => drawn(k) > 0);
  const bad = present.map((k) => markIsBad(classesOf(k)));
  const badEls = new Set(present.filter((_, i) => bad[i]));
  sub?.removeAttribute("data-inline");
  if (title && row) {
    const m = metaOf(title, row);
    const floor = floorWidth(title);
    title.style.minWidth = floor ? floor + "px" : "";
    const lead = title.getBoundingClientRect().left - m.getBoundingClientRect().left;
    m.style.minWidth = floor ? Math.ceil(floor + Math.max(0, lead)) + "px" : "";
    // The name's left edge, for the lines under it (.row-sub, the purpose).
    const cs = getComputedStyle(row);
    const x = title.getBoundingClientRect().left - row.getBoundingClientRect().left - parseFloat(cs.paddingLeft);
    if (x > 0) row.style.setProperty("--name-x", Math.round(x) + "px");
    // The name at its floor and the state chip don't both fit on the
    // name's line (a narrow rail, a long chip): the chip leads the sub-line
    // instead, at the name's edge — the name never goes below its floor,
    // and the ⋮ ✕ keep their room. Sums, not where the chip landed, so the
    // answer is the same wherever the chip is drawn now.
    const chips = Array.from(row.querySelectorAll<HTMLElement>(":scope > .stagechip, :scope > .row-sub > .stagechip:not(.row-more)"));
    const gap = parseFloat(cs.columnGap) || 0;
    const r = row.getBoundingClientRect();
    const chipW = (c: HTMLElement) => Math.max(c.getBoundingClientRect().width, c.scrollWidth);
    const atRest = chips.reduce((w, c) => w + chipW(c), 0);
    // Drawn as on hover for the measuring (synchronous: never painted).
    const remedies = chips.flatMap((c) => Array.from(c.querySelectorAll<HTMLElement>(".chip-act, .chip-sep")));
    for (const el of remedies) el.style.display = "inline";
    const hovered = chips.map(chipW);
    for (const el of remedies) el.style.display = "";
    chipGrows = Math.max(0, hovered.reduce((a, w) => a + w, 0) - atRest);
    const fit = {
      lead: m.getBoundingClientRect().left - r.left - parseFloat(cs.paddingLeft),
      name: floor ? Math.ceil(floor + Math.max(0, lead)) : 0,
      gap,
      chips: hovered,
    };
    const inner = r.width - parseFloat(cs.paddingLeft);
    chipUnder = chipsUnder({ ...fit, line: inner - parseFloat(cs.paddingRight) });
    // The same line with the ⋮ ✕ room kept, whatever this row keeps now
    // (none where nothing hovers: there they are in the line, on touch).
    const keeps = parseFloat(cs.getPropertyValue("--row-act-w")) || 0;
    const hoverable = typeof matchMedia === "function" && matchMedia("(hover: hover)").matches;
    drops = chipsUnder({ ...fit, line: inner - (parseFloat(cs.paddingRight) - keeps) - (hoverable ? ROW_ACTIONS_W : 0) });
  }
  if (sub && present.length) {
    const more = box.querySelector<HTMLElement>(":scope > .row-more");
    const reserve = (more ? more.getBoundingClientRect().width : 0) || 30;
    if (more) more.style.display = "none";
    if (words) words.style.minWidth = "";
    const lines = words ? (Array.from(words.children) as HTMLElement[]) : [];
    const wordsW = lines.reduce((w, el) => Math.max(w, el.scrollWidth), 0);
    const wordsFloor = lines[0] ? Math.min(wordsW, floorWidth(lines[0])) : 0;
    const subGap = parseFloat(getComputedStyle(sub).columnGap) || 0;
    // A chip leading the sub-line comes before the words.
    const head = Array.from(sub.querySelectorAll<HTMLElement>(":scope > .stagechip:not(.row-more)")).reduce(
      (w, c) => w + c.getBoundingClientRect().width + subGap,
      0,
    );
    const folded = marksToFold({
      room: sub.clientWidth,
      words: head + wordsW,
      wordsFloor: head + wordsFloor,
      gap: subGap,
      more: reserve,
      marks: present.map((k, i) => ({ w: drawn(k), bad: bad[i] })),
    });
    for (const i of folded) present[i].setAttribute("data-folded", "");
    // The words never go below their floor: a mark that still can't fit
    // (one that says something went wrong never folds) wraps under them.
    if (words && wordsFloor) words.style.minWidth = wordsFloor + "px";
    if (more) more.style.display = "";
    // No words, and every mark fits whole beside the state chip on the
    // name's line: they go there, and the row is a line shorter.
    if (!words && !folded.length && title && row && !chipUnder) {
      const m = metaOf(title, row);
      const gap = parseFloat(getComputedStyle(row).columnGap) || 0;
      const free = m.getBoundingClientRect().right - title.getBoundingClientRect().left - textWidth(title, title.textContent || "") - chipGrows;
      if (marksInline(box.getBoundingClientRect().width, free, gap)) sub.setAttribute("data-inline", "");
    }
  }
  const els = present.filter((k) => k.hasAttribute("data-folded"));
  const marks = els.map((k) => {
    // A wrapper (ports, guests, who is here) says each of its own marks.
    const inner = k.matches("[title]") ? [k] : Array.from(k.querySelectorAll<HTMLElement>("[title]"));
    const words = (inner.length ? inner : [k])
      .map((el) => markWords({ title: el.getAttribute("title"), label: el.getAttribute("aria-label"), text: el.textContent }))
      .join("; ");
    return { words, acts: !!markAction(k), bad: badEls.has(k) };
  });
  return { marks, els, chipUnder, drops };
}

/** What choosing a folded mark in the "+N" menu does: its own button (its
 * menu, its place), else its link (a port opens). */
function markAction(k: HTMLElement): HTMLElement | null {
  if (k.matches("button, a[href]")) return k;
  return k.querySelector<HTMLElement>("button") || k.querySelector<HTMLElement>("a[href]");
}

/** The row's own child that holds its name (.meta). */
function metaOf(title: HTMLElement, row: HTMLElement): HTMLElement {
  let m: HTMLElement = title;
  while (m.parentElement && m.parentElement !== row) m = m.parentElement;
  return m;
}

/** What a row reads of the focus: whether IT is the focused one. A change of
 * focus then changes this for two rows (the one left, the one entered), so
 * two rows re-render, not the whole rail. Exported for the node tests. */
export const selectRowFocused =
  (title: string) =>
  (s: { focused: string | null }): boolean =>
    s.focused === title;

/** Whether row `idx` is the rail's tab stop because nothing is focused. */
export const selectFirstTabStop =
  (idx: number) =>
  (s: { focused: string | null }): boolean =>
    idx === 0 && !s.focused;

export const SidebarRow = memo(function SidebarRow({
  inst,
  idx,
  numbered = true,
  onScreen: onScreenHere,
  dropCue,
  onDragState,
  onDropCue,
  onDropRow,
  nest = FLAT,
  kids = NO_KIDS,
  fold,
  parentLive = false,
  runTask = null,
  leadRun = null,
}: Props) {
  // The session menu, open: where it hangs (under the ⋮, or at the pointer of
  // a right-click) — null while closed.
  const [menuAt, setMenuAt] = useState<RowMenuOpen | null>(null);
  const expanded = !!menuAt;
  const kebab = useRef<HTMLButtonElement | null>(null);
  const menuId = useId();
  // The background-job chip's menu (stop it, say how long it should take):
  // where it hangs, under the chip — null while closed.
  const [jobMenuAt, setJobMenuAt] = useState<RowMenuOpen | null>(null);
  const jobChipRef = useRef<HTMLButtonElement | null>(null);
  const jobMenuId = useId();
  // The long-command chip's menu (Stop it / Leave it), under the chip.
  const [longMenuAt, setLongMenuAt] = useState<RowMenuOpen | null>(null);
  const longChipRef = useRef<HTMLButtonElement | null>(null);
  const longMenuId = useId();
  // The "slowed to make room" marker's menu (Give it full speed / Never slow
  // it down), under the marker. backend core/fair_share.py.
  const [slowMenuAt, setSlowMenuAt] = useState<RowMenuOpen | null>(null);
  const slowChipRef = useRef<HTMLButtonElement | null>(null);
  const slowMenuId = useId();
  // The uncommitted chip's menu (Commit…, Carry on), under the chip.
  const [leftMenuAt, setLeftMenuAt] = useState<RowMenuOpen | null>(null);
  const leftChipRef = useRef<HTMLButtonElement | null>(null);
  const leftMenuId = useId();
  // The row's marks beside its state chip (lib/rowMarks): the one shown, and
  // the rest folded into "+N", whose menu says each in words.
  const marksRef = useRef<HTMLSpanElement | null>(null);
  const titleRef = useRef<HTMLSpanElement | null>(null);
  const subRef = useRef<HTMLDivElement | null>(null);
  const wordsRef = useRef<HTMLSpanElement | null>(null);
  const [foldedMarksShown, setFolded] = useState<FoldedMark[]>([]);
  // The name at its floor and the state chip don't both fit on the name's
  // line: the chip leads the sub-line instead (measureMarks).
  const [chipUnder, setChipUnder] = useState(false);
  // On a narrow rail a row that is not selected keeps no room for its ⋮ ✕:
  // they are drawn over its name's line on hover (lib/rowMarks actionsMode).
  const railNarrow = useSyncExternalStore(subscribeRailFit, isRailNarrow, isRailNarrow);
  useEffect(() => () => forgetRowFit(inst.title), [inst.title]);
  const foldedEls = useRef<HTMLElement[]>([]);
  const [moreMenuAt, setMoreMenuAt] = useState<RowMenuOpen | null>(null);
  const moreChipRef = useRef<HTMLButtonElement | null>(null);
  const moreMenuId = useId();
  // A chip's menu opened from the "+N" menu hangs under the "+N" (the chip
  // itself is folded away, so it has no box of its own).
  const anchorOf = (el: HTMLElement | null) => {
    const b = el?.getBoundingClientRect();
    return b && b.width > 0 ? b : moreChipRef.current?.getBoundingClientRect();
  };
  // Measure after every render and on every resize of the row: unfold all,
  // then fold, least urgent first, what doesn't fit on the sub-line after
  // its words. Synchronous, so no flicker.
  useLayoutEffect(() => {
    const box = marksRef.current;
    const row = box?.parentElement?.parentElement;
    if (!box || !row) return;
    const run = () => {
      const r = measureMarks(box, titleRef.current, wordsRef.current);
      foldedEls.current = r.els;
      setFolded((cur) => (sameFolded(cur, r.marks) ? cur : r.marks));
      setChipUnder(r.chipUnder);
      noteRowFit(inst.title, r.drops);
    };
    run();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(run);
    ro.observe(row);
    return () => ro.disconnect();
  });
  // The row's ✕ on a session with uncommitted changes asks first, on a strip
  // under the row (never confirm(): the desktop app has none).
  const [closeArmed, setCloseArmed] = useState(false);
  // The sessions holding this row's folder when a Delete 409ed ("Duplicate
  // session" runs in place). Drawn as a card under the row, outside the menu,
  // so it survives the menu closing; dismissed by its ✕ or by a later success.
  const [inUse, setInUse] = useState<string[] | null>(null);
  const strip = useRef<AnswerStripHandle | null>(null);
  const [editing, setEditing] = useState(false);
  // Escape must abandon the edit; unmounting the focused input can still run
  // the blur handler, so the cancel is flagged rather than inferred.
  const cancelled = useRef(false);
  // The name an inline rename was refused for (another session has it): the
  // edit stays open with the typed text, and says why under it.
  const [renameTaken, setRenameTaken] = useState("");
  // When a click ends an edit, that same click also reaches the row — without
  // this the dismiss would immediately re-arm the rename.
  const editEndedAt = useRef(0);
  const { data: config } = useConfig();
  // This row's own answer, not the focused title: selecting the title made
  // EVERY row re-render on each focus change (30 rows per click or arrow key).
  const isFocused = useUi(selectRowFocused(inst.title));
  // Only the first row cares whether nothing is focused (it takes the tab stop).
  const firstTabStop = useUi(selectFirstTabStop(idx));
  const hidden = useUi((s) => s.hidden.has(inst.title));
  // In a window of its own (lib/popout): on screen — but THERE, not here.
  const popped = usePopouts((s) => s.titles.has(inst.title));
  // All aliases, not just this row's: the lineage, the worker line, the
  // roll-up and its tooltip name OTHER sessions, and memo would otherwise hold
  // a renamed parent or worker until the next poll.
  const aliases = useUi((s) => s.aliases);
  const alias = aliases[inst.title];
  const picking = useUi((s) => s.bulkMode);
  const picked = useUi((s) => s.bulkSelected.has(inst.title));
  // Its Close / Delete in flight (lib/sessionActions whileEnding).
  const ending = useUi((s) => s.ending[inst.title]);

  const title = inst.title;
  const missing = !!inst.workspace_missing;
  const paused = inst.status === "paused";
  // A force-start the server has accepted but not yet turned into a session:
  // it exists only as this row, so nothing on it is actionable yet.
  const pending = !!inst.pending;
  const caps = config?.caps ?? { git: true, tailscale: true, ticketing: true, github: true };
  const ideName = config?.ide_name || "Cursor";
  // Files with uncommitted changes (what the ✕ asks about before it closes).
  const uncommitted = Number(inst.diff_stat?.uncommitted?.files) || 0;
  // ONE session state for the row (lib/sessionState): the dot and the chip
  // below are painted from this same object, so they can never disagree.
  // …unless its agent isn't installed here or isn't signed in: then nothing
  // about it is Idle or Offline — it can't start, and Install / Sign in is
  // the one thing that helps (components/setup/AgentBlocked).
  const { data: setupStatus } = useSetup();
  const noAgent = agentBlocked(inst, setupStatus?.logins);
  const ss = noAgent ? agentBlockedState(noAgent) : deriveSessionState(inst);
  const me = useMe();
  // A one-for-all / split piece that MindFlock merged back into its lead's
  // branch: that is its stage now, whatever its own branch says ("committed").
  const chip0 = chipState(inst, ss);
  const chipFull =
    runTask?.state === "integrated"
      ? runTask.sameFolder
        ? { ...chip0, label: "Committed", cls: "s-committed", title: "MindFlock committed its paths on its lead's branch" }
        : { ...chip0, label: "Merged", cls: "s-committed", title: "Merged back into its lead's branch" }
      : chip0;
  // The chip says the state's head word ("Needs you", "Paused"); the rest —
  // the stop it waits at, when the limit lifts — goes on the second line or
  // in the tooltip (lib/railChip), so the chip is never cut to "Needs you: Loo…".
  const chipWords = railChipWords(chipFull.label);
  const chip0Words =
    chipWords.chip === chipFull.label
      ? chipFull
      : {
          ...chipFull,
          label: chipWords.chip,
          title: chipFull.title.includes(chipWords.detail) ? chipFull.title : chipWords.detail + "\n" + chipFull.title,
        };
  // The chip is the design system's StateChip (components/ui/StateChip):
  // its shape always, and the shared table's tone when it names the
  // session's state. A ship stage (Committed, Pushed, PR open) has no tone-*
  // class and keeps its own colour: the shape alone.
  const chipTone = /\btone-/.test(chipFull.cls) ? chipOf(ss, inst).tone : null;
  const chipCls = stateChipClass(chipTone, "sm");
  const check = checkChip(inst);
  const num = numbered && idx < 9 ? String(idx + 1) : "";
  // Ticket/PR/issue sessions read as "(tix) add-dark-mode/sc-12345" instead of
  // the bare slug; a hand-made session's title is passed through unchanged.
  const label = sessionLabel(displayTitle(inst), inst.branch || "");
  const shown = alias || label.text;
  // Another session, named the way ITS row reads (alias, else the ticket/PR
  // label) so the two can be matched by eye.
  const nameOf = (t: string) => {
    if (aliases[t]) return aliases[t];
    const p = queryClient.getQueryData<Instance[]>(["instances"])?.find((x) => x.title === t);
    return p ? sessionLabel(displayTitle(p), p.branch || "").text : t;
  };
  // Lineage (MindFlock MCP): a muted "↳ <parent>" sub-line under the name of a
  // session another session's agent spawned or adopted.
  const lineage = lineageMark(inst.parent, inst.spawned, nameOf, inst.origin);
  // A family (an orchestrator and the workers it spawned or adopted) says how
  // the split is going right on the rail, with no fetch: a worker swaps the
  // "↳ parent" line for its status ("✓ reported", "? needs your answer" — still
  // naming the parent when it isn't drawn under it), the orchestrator gets a
  // roll-up of its workers, and while it sits idle over them its chip reads
  // "waiting" or, once all have reported, a clickable "wrap up".
  const activity = effectiveActivity(inst);
  const isWorker = !!inst.parent && parentLive && !pending;
  const nested = nest.depth > 0;
  const wline = isWorker
    ? workerLine(inst, { nested, parentName: nameOf(inst.parent!), act: activity })
    : null;
  // A nested worker waiting on you: its chip says so and its answer strip
  // hangs right under it, so "? needs you · question" as a third line only
  // repeated them (and squeezed the name to "wor…"). Its words stay in the
  // name's tooltip.
  const wlineShown0 = !!wline && !(nested && wline.state === "ask");
  // A group's LEAD (a split, or one for all): MindFlock merges its workers back
  // itself, so the row says how the group is going ("3 of 3 merged back") and
  // its chip asks for the one click that is yours (`→ PR?`, `plan?`) — never
  // the paste-the-wrap-up chip of a hand-run family.
  const isLead = inst.run?.role === "lead" && !pending;
  const lchip = isLead ? leadChip(leadRun) : null;
  const lline = isLead ? leadLine(leadRun as RunDTO | null) : null;
  const roll = kids.length && !pending && !isLead ? rollup(kids, nameOf, effectiveActivity) : null;
  // Its workers fold under it by default (lib/familyFold): a ▸ / ▾ with
  // "3 workers" opens or folds them, and while folded a gold mark counts the
  // workers that need you (the bell's list) — click it to open the first.
  // The roll-up stays beside it, so a folded family still says how it goes.
  const folded = useFamilyOpen((s) => !s.opened.has(title));
  const foldNeeds = folded && fold ? fold.needs : [];
  const foldBtn =
    kids.length && !pending ? (
      <>
        <button
          type="button"
          className="fold-kids"
          aria-expanded={!folded}
          title={
            folded
              ? `Show its ${workersText(kids.length)} in the sidebar`
              : `Fold its ${workersText(kids.length)} away — they keep running`
          }
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => act(() => useFamilyOpen.getState().toggle(title), e)}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          <span className="fold-caret" aria-hidden="true">
            <Icon name={folded ? "chev-r" : "chev-d"} size={12} />
          </span>
          {workersText(kids.length)}
        </button>
        {foldNeeds.length > 0 && (
          <button
            type="button"
            className={"fold-needs " + stateChipClass("attention", "sm")}
            title={foldNeeds.map((t) => nameOf(t)).join("\n") + "\nClick to open " + nameOf(foldNeeds[0])}
            aria-label={needsText(foldNeeds.length) + " — open " + nameOf(foldNeeds[0])}
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => act(() => selectSession(foldNeeds[0]), e)}
            onDoubleClick={(e) => e.stopPropagation()}
          >
            {needsText(foldNeeds.length)}
          </button>
        )}
      </>
    ) : null;
  // The roll-up's words beside the toggle: not its "N workers" (the toggle
  // says it) and, while folded with a mark, not its "N needs you" (the mark
  // says it, from the bell's list).
  const rollParts = roll
    ? roll.parts.filter((p) => p.text !== workersText(kids.length) && !(foldNeeds.length && p.cls === "needs"))
    : [];
  // "wrap up" is a one-click paste into this session: never offered as one
  // when it can't take a paste (no tools this launch) — the fork button's rule.
  const pchip =
    kids.length && !pending && !missing && !isLead && !inst.device
      ? parentChip(inst, kids, nameOf, effectiveActivity, forkBlockReason(inst))
      : null;
  // Ship lanes: how far MindFlock carries this session ("→ PR · working 12m",
  // "⇡ opening PR", "✓ PR #318 · checks ✓"). It takes the status line's slot —
  // the worker line / lineage it replaces rides in its tooltip — so a session
  // in a group reads the same whether or not it is also in a family.
  const ship = pending || (isLead && lline) ? null : shipLine(inst, { act: activity, task: runTask });
  // A session MindFlock is carrying (a group member, or one with a lane) is
  // one you have handed off: its prompt gets the strip like a family's does.
  const shipLane = !!inst.run || !!ship;
  // A line that is waiting on YOU (a stuck group line, an ask-first approval)
  // is a door to where you act on it: the bell's "Needs attention" row. Only
  // where the bell HAS that row: a halted fast-track ("! fast-track stopped")
  // is also "escalated", but the bell holds nothing for it — its reason and
  // retry are on the pane's red ⏩ — so that line stays plain text.
  const runTaskState = String(runTask?.state || "");
  const shipOpensBell =
    !!ship &&
    (ship.state === "approve" ||
      (ship.state === "escalated" && (runTaskState === "needs_you" || runTaskState === "failed")));
  const openBell = () => {
    document.dispatchEvent(new CustomEvent("mf-open-bell", { detail: { title } }));
  };
  // A "needs you" chip's click (lib/sessionState needsYouAction).
  const needsAct = runTask?.state === "integrated" ? null : needsYouAction(ss, inst.pr_url || inst.merge_state?.url);
  const runNeedsAct = (what: NeedsYouAct) => {
    if (what === "bell") return openBell();
    if (what === "setup") return void rerunSetup(title);
    if (what === "pr") {
      const url = inst.pr_url || inst.merge_state?.url;
      if (url) window.open(url, "_blank");
      return;
    }
    // Verify: its pane's verify row has the person's steps and Confirm
    // verified; the Agent tab is where the agent said what it did.
    if (what === "verify") return openWalkingSession(title);
    selectSession(title, { noKeyboard: true });
    useUi.getState().setLastTab(title, "shell");
  };
  // The answer strip: a session stuck on a dialog gets that dialog's own
  // buttons under its row — a family member (the orchestrator's
  // spawn_session permission prompts land here too, from its very first one,
  // via its playbook), one MindFlock is carrying, and any whose pane is not on
  // screen (nothing else there shows the question). Keys 1–9 press them while
  // the ROW has focus. A session in its own window (lib/popout) counts as on
  // screen: that window shows the question.
  const onScreen = onScreenHere || popped;
  const answering =
    (inFamily(inst, isWorker, kids.length) || shipLane || !onScreen) && activity === "clarify" && !missing && !paused;
  // A question asked in plain words (lib/ask.ts), with its pane off screen:
  // the strip shows it with Reply (the ask pop-up) — nothing to press.
  const askedWords = !answering && !onScreen && !missing && !paused ? askedQuestion(inst) : undefined;
  // What the session was asked to do, under its name — its task headline, a
  // short verb phrase of the newest meaningful prompt (TaskLine) — when
  // nothing more pressing (a ship line, a family line) has the slot.
  // "untitled · Idle" said nothing about the work.
  const task = taskLineOf(inst).text;
  // A start waiting in the launch gate says what it is, for how long and
  // where in line ("New worker · waiting 3m · 2nd in line"); one that waited
  // and then failed says what failed. Either takes the task line's slot.
  const wait = ss.waiting && inst.waiting_for_memory ? inst.waiting_for_memory : null;
  const waitText = wait ? waitLineOf(wait, Date.now()) : "";
  const failText = ss.startFailed && inst.start_failed ? startFailedHint(inst.start_failed).split("\n")[0] : "";
  // A worker adrift: its parent closed with its work unmerged (lib/autoClose).
  const orphan = orphanLine(inst);
  // Started by an agent on another device, done and idle: it closes by
  // itself — "closes in 9 min · Keep" (lib/autoClose closingLine).
  const closing = closingLine(inst);
  // Moved here from another device and held for its sender: "arriving from
  // mac-mini · Cancel move" (lib/placement arrivingLine).
  const arriving = arrivingLine(inst);
  // The subtitle is ALWAYS the session's purpose (TaskLine: its `purpose`,
  // else its task line) — the chip carries the state, so no status ever takes
  // the purpose's place (pass-1 M5: the yellow "Needs you: Look…" / "Paused
  // before Push" line under the name only repeated the chip; the chip's
  // tooltip keeps those full words). The other lines (a ship lane, a worker's
  // report, why it can't start…) say something the chip doesn't and ride
  // with it.
  const taskLine = !!task;
  // Every row draws its purpose on a line of its own under the whole row —
  // under the chips too — so it reads whole ("Add password reset flow to the
  // auth API", wrapping to two lines at most) instead of "Add password
  // rese…". A nested worker's line starts under its name, one nest step in
  // per level (the connector lines run the row's full height): kept under
  // the name beside its chip, a worker at the rail's default width read
  // "wor… / Dra… / ? ne…" (workspace sweep, 2026-12-14).
  const wideTask = taskLine && !editing;
  // A top-level parent's "▸ 3 workers · 1 needs you" goes on a line of its
  // own too (under the purpose), so its count is never cut to "1 need".
  const wideRoll = !!roll && !editing && nest.depth === 0;
  // A worker drawn right under its family needs no "↳ parent" line: the
  // connector says it (the name's tooltip still does).
  const lineageLine = !ship && !lline && !wline && !!lineage && !nested;
  // The chip on the name's line is the ONE place the row says its state: a
  // sub-line built elsewhere drops the words that repeat it and keeps what
  // the chip does not say — "working · 32m" under Working reads "32m",
  // "→ PR · working 12m" reads "→ PR · 12m" (lib/stateWords
  // withoutChipWords). A line left with nothing is not drawn; its full words
  // go in the chip's tooltip. Not the agent-blocked line: that chip shows
  // its action ("Sign in"), so "Not signed in" is said nowhere else.
  // The chip drawn is the waiting one, else a lead's or a parent's, else the
  // state's (the order the chips below are picked in).
  const otherChip = !ss.waiting ? lchip || pchip : null;
  const said = otherChip
    ? chipSaidWords(ss, otherChip.label, false)
    : chipSaidWords(ss, chip0Words.label, !!chipTone, inst);
  const saidAway: string[] = [];
  const unsay = (t: string) => {
    const out = withoutChipWords(t, said);
    if (!out && t.trim()) saidAway.push(t.trim());
    return out;
  };
  const wlineText = wline && wlineShown0 ? unsay(wline.text) : "";
  const wlineShown = !!wlineText;
  // A lane's lead ("→ PR") and its rest (" · working 12m") are cut apart
  // on a narrow rail, so each is trimmed on its own.
  const shipLead = ship ? withoutChipWords(ship.lead, said) : "";
  const shipRest0 = ship ? ship.rest.replace(/^ · /, "") : "";
  const shipRestBare = ship && ship.rest.startsWith(" · ") ? withoutChipWords(shipRest0, said) : shipRest0;
  const shipRest = shipRestBare ? (shipLead && ship!.rest.startsWith(" · ") ? " · " + shipRestBare : shipRestBare) : "";
  const shipShown = !!(shipLead || shipRest);
  if (ship && !shipShown) saidAway.push((ship.lead + ship.rest).trim());
  const waitShown = waitText ? unsay(waitText) : "";
  // The chip's tooltip keeps the full state and time a sub-line no longer
  // repeats; a shortened line keeps them in its own tooltip.
  const chip = saidAway.length ? { ...chip0Words, title: chip0Words.title + "\n" + saidAway.join("\n") } : chip0Words;
  // Editing, the only sub-line is a refused rename's reason.
  const subline = editing
    ? !!renameTaken
    : !!(shipShown || wlineShown || (roll && !wideRoll) || lline || lineageLine || closing || arriving || (taskLine && !wideTask) || !!noAgent || !!waitShown || !!failText);
  // "working · 6m" counts up by itself: a busy worker's row data can sit
  // unchanged between polls, and memo would freeze the minutes.
  useNow(wline?.state === "working" || ship?.state === "working" ? 30_000 : false);
  // So does "waiting 3m" on a start the launch gate holds.
  useNow(wait ? 30_000 : false);
  // "waiting on job · 2h 10m of ~6h" counts up by itself too.
  useNow(backgroundJobs(inst).some((j) => expectOf(j)) ? 60_000 : false);
  // Subscribed (not a render-time snapshot): the row must clear its red dot
  // the moment the agent socket connects, not on the next instances poll.
  const agentWs = useSyncExternalStore(
    subscribeTermStates,
    useCallback(() => peekTerm(title, "agent")?.state, [title])
  );
  const disconnected = inst.status === "running" && onScreenHere && agentWs === "disconnected";
  // The status dot draws only where it says something the chip doesn't.
  const dotShown = !!(disconnected || nested || nest.stem || lchip || pchip);
  // The name's left edge before the row is measured (the measured one is
  // --name-x): past the number, and past the status dot when one is drawn.
  const nameIndent = dotShown ? 30 + NEST_STEP * nest.depth : 16;
  // Red-zone chip: breaches / an unseen block (red), a guard that isn't holding
  // (amber), or a shield while it is. "Unseen" is against when this browser last
  // had the Map open for the session — subscribed, so opening the Map clears it
  // at once rather than on the next poll.
  const mapSeen = useSyncExternalStore(
    subscribeCodemapSeen,
    useCallback(() => codemapSeenAt(title), [title])
  );
  // A merged-back piece / a lead asking for its release keeps ONE chip.
  const extra = railExtraChips(check, caps.git ? redZoneChip(inst.redzone, mapSeen) : null, {
    integrated: runTask?.state === "integrated",
    // A finished group's lead says how it ended on its line; its chips go quiet.
    leadAsks: !!lchip || (isLead && !!leadRun && RUN_DONE_STATES.has(leadRun.state)),
  });
  const rz = extra.rz;
  // A shared-folder (peer-link) session: its chip, and the actions the
  // server refuses for it left out of the menu below.
  // A PEER's session (theirs, shared with us over a link): who and how.
  const peer = isPeerRow(inst) ? peerRowChip(inst) : peerChip(inst);
  // A job the agent backgrounded and left behind: waiting (will wake it) or
  // stuck (never will; the chip stops it). lib/backgroundJobs.
  const bg = pending ? null : backgroundChip(inst);
  // A command the agent started that has run long and still burns CPU or
  // disk (lib/longCommandWords; backend core/long_commands.py).
  const long = pending ? null : longChip(inst);
  // Its CPU weight lowered so new and small work gets room (lib/fairShare;
  // backend core/fair_share.py). Nothing stopped, nothing capped.
  const fair = pending ? null : fairShareOf(inst);
  const slowed = fair?.slowed ? fair : null;

  const act = async (fn: () => void | Promise<void>, e?: MouseEvent) => {
    e?.stopPropagation();
    await fn();
  };

  // The ⋯ menu's verbs come from the session action table — the same rows
  // the palette and the Ctrl+K chords read — grouped by lib/sessionMenu.
  const ctx = actionCtx(title, { inst, caps, ideName, hidden, popped });

  /** Hang the menu under the ⋮, right edges aligned (the pane header's ⋯
   * popover does the same). */
  const openAtKebab = (keyboard: boolean) => {
    const b = kebab.current?.getBoundingClientRect();
    if (!b) return;
    setMenuAt({ x: b.right, y: b.bottom + 4, flipY: b.top - 4, align: "end", keyboard });
  };
  const closeMenu = (refocus = false) => {
    setMenuAt(null);
    if (refocus) kebab.current?.focus();
  };
  /** Right-click anywhere on the row: the same menu, at the pointer. The
   * rename input and links keep the browser's own menu (copy / paste). */
  const onRowContextMenu = (e: MouseEvent) => {
    if (pending || editing) return;
    const t = e.target as Element;
    if (isEditingTarget(t) || t.closest?.("a[href]")) return;
    e.preventDefault();
    e.stopPropagation();
    // The Menu key / Shift+F10 also arrive as a contextmenu event, with no
    // pointer behind them: those hang the menu from the ⋮.
    if (e.button !== 2 && e.clientX === 0 && e.clientY === 0) return openAtKebab(true);
    setMenuAt({ x: e.clientX, y: e.clientY, flipY: e.clientY, align: "start", keyboard: false });
  };

  /** Edit the name in place: a double-click on the name, or F2 on the row.
   * (A click on the row that is already selected used to arm this after a
   * pause — a re-select read as "rename", so going back to a session's
   * terminal from its row started an edit instead.) */
  // A peer's session (theirs, shared with us): its name is theirs — no
  // rename, no IDE here. Remembered after their link dropped: greyed and
  // not clickable until they are back (lib/peerSessions).
  const theirs = isPeerRow(inst);
  const offlinePeer = isOfflinePeerRow(inst);
  const startRename = () => {
    if (pending || picking || theirs) return;
    cancelled.current = false;
    setRenameTaken("");
    setEditing(true);
  };

  /** Select this session — again, if it already is: its terminal takes the
   * keyboard, and a narrow window's drawer closes the way it does when the
   * pick changes (App closes it on a selection CHANGE only). */
  const reselect = () => {
    selectSession(title);
    const ui = useUi.getState();
    if (ui.narrow && !ui.sidebarHidden) ui.toggleSidebar();
  };

  const commitRename = (raw: string) => {
    if (cancelled.current) {
      cancelled.current = false;
      setRenameTaken("");
      setEditing(false);
      editEndedAt.current = Date.now();
      return;
    }
    // A rename is the session's name everywhere, so a name another session
    // has is refused, not shared. The edit stays open with what was typed
    // and the reason under it (as the Rename dialog does); Escape leaves.
    const verdict = inlineRenameVerdict(raw, shown, (n) => nameTakenBy(title, n));
    if (verdict.kind === "taken") {
      setRenameTaken(verdict.name);
      return;
    }
    setRenameTaken("");
    setEditing(false);
    editEndedAt.current = Date.now();
    // Blank or unchanged keeps the name.
    if (verdict.kind === "keep") return;
    const next = verdict.name;
    // The session itself is renamed (its title, on the server); typed back
    // to what the row shows by itself, an old rename (alias) is just dropped.
    void renameSession(title, next, { plain: label.text });
  };

  const rowCls =
    "inst" +
    (nested ? " nest-" + nest.depth : "") +
    (nest.stem ? " has-stem" : "") +
    (isFocused ? " active" : "") +
    (hidden ? " is-hidden" : "") +
    (popped ? " is-popped" : "") +
    (missing ? " ws-missing" : "") +
    (pending ? " is-pending" : "") +
    (offlinePeer ? " peer-gone" : "") +
    (picked ? " bulk-picked" : "") +
    (menuAt ? " menu-open" : "") +
    (dropCue ? ` drop-${dropCue}` : "");

  // The roll-up line (see wideRoll).
  const rollEl = roll ? (
      <span className="roll-line">
        {foldBtn}
        {rollParts.length > 0 && (
        <span
          className="lineage workers"
          title={roll.title}
          // Keyboard-reachable like a button (Tab, then Enter/Space):
          // it opens the worker that needs you first (rollup's `first`) —
          // its own row, where you answer or read it.
          role="button"
          tabIndex={0}
          aria-label={(rollParts.filter((p) => !p.open || p.open === roll.first).map((p) => p.text).join(" · ") || "Workers") + " — open " + nameOf(roll.first)}
          onClick={(e) => act(() => selectSession(roll.first), e)}
          onDoubleClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => {
            if (e.key !== "Enter" && e.key !== " ") return;
            e.preventDefault();
            e.stopPropagation();
            selectSession(roll.first);
          }}
        >
          {rollParts.map((p, i) => {
            // A count that needs you, or of workers that halted, is a
            // StateChip in the table's tone (pass-2 M6): the fold says
            // "1 needs you" and "1 halted" the way every chip does.
            const tone = p.cls === "needs" ? "attention" : p.cls === "bad" ? "failed" : null;
            // Each count opens ITS worker: "1 failed" opened the worker
            // that was asking (the line's `first`), not the failed one.
            const own = tone && p.open && p.open !== roll.first ? p.open : "";
            return (
              <span
                key={i}
                {...(own
                  ? {
                      role: "button",
                      tabIndex: 0,
                      title: "Open " + nameOf(own),
                      "aria-label": p.text + " — open " + nameOf(own),
                      onClick: (e: React.MouseEvent) => act(() => selectSession(own), e),
                      onKeyDown(e: React.KeyboardEvent) {
                        if (e.key !== "Enter" && e.key !== " ") return;
                        e.preventDefault();
                        e.stopPropagation();
                        selectSession(own);
                      },
                    }
                  : {})}
              >
                {i > 0 && !tone && " · "}
                {tone ? (
                  <StateChip label={rollChipWords(p.text)} tone={tone} className="roll-chip" />
                ) : (
                  <span className={p.cls || undefined}>{p.text}</span>
                )}
              </span>
            );
          })}
        </span>
        )}
      </span>
  ) : null;

  // The state chip (and its companions: Stop waiting, a lead's or a
  // parent's chip): on the name's line, or leading the sub-line when the
  // name at its floor and it don't both fit there (`chipUnder`).
  const chipEl = ending ? (
    // Close / Delete in flight (Delete can take seconds): say so, and
    // the row's ends stay off until it settles.
    <span className="stagechip chip-ending" role="status">
      {endingLabel(ending)}
    </span>
  ) : ss.waiting && !inst.device ? (
    // Waiting in the launch gate (lib/launchGate): it starts by itself
    // once the gate allows; the chip's remedy is Start anyway, and
    // Stop waiting beside it takes it out of the queue.
    <>
      <button
        type="button"
        className={"stagechip chip-restart chip-waitmem " + chip.cls + " " + chipCls}
        title={chip.title}
        aria-label={chip.label + " — start it anyway"}
        onClick={(e) => act(() => void startWaiting(title), e)}
        onDoubleClick={(e) => e.stopPropagation()}
      >
        {chip.label}
        <span className="chip-act" aria-hidden="true">
          Start anyway
        </span>
      </button>
      <button
        type="button"
        className="stagechip chip-restart chip-waitstop"
        title="Stop waiting — it won't start by itself"
        aria-label={"Stop waiting — " + shown + " won't start by itself"}
        onClick={(e) => act(() => void cancelWaiting(title, !!wait?.creates), e)}
        onDoubleClick={(e) => e.stopPropagation()}
      >
        Stop waiting
      </button>
    </>
  ) : lchip ? (
    <button
      type="button"
      className="stagechip wrapchip leadchip"
      title={lchip.title}
      aria-label={lchip.title}
      onClick={(e) => act(() => openTeamRun(title), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {lchip.label}
    </button>
  ) : pchip?.kind === "wrap" ? (
    <button
      type="button"
      className={"stagechip " + pchip.cls}
      title={pchip.title}
      aria-label={pchip.title}
      onClick={(e) => act(() => void pasteWrapup(title), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {pchip.label}
    </button>
  ) : pchip ? (
    <span className={"stagechip " + pchip.cls} title={pchip.title}>
      {pchip.label}
    </span>
  ) : noAgent ? (
    <AgentBlockedChip block={noAgent} title={title} className={"stagechip chip-restart " + chip.cls + " " + chipCls} hint={ss.hint} />
  ) : ss.startFailed && !pending ? (
    // An automatic start that waited and then failed: red, never a
    // calm "Starting" or a plain "Offline". Its remedies are the
    // row's own menu (Start, Close…), so the chip opens it.
    <button
      type="button"
      className={"stagechip chip-needs chip-startfail " + chip.cls + " " + chipCls}
      title={chip.title}
      aria-label={"Couldn't start — open its actions"}
      onClick={(e) => act(() => openAtKebab(e.detail === 0), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chip.label}
    </button>
  ) : ss.held && !paused ? (
    // Held offline after a crash (lib/heldOffline): nothing starts it
    // by itself, so the chip says its one remedy — "Offline ·
    // Restart", the word every Offline chip uses (common.md); the
    // press is startSession, which releases the hold.
    <button
      type="button"
      className={"stagechip chip-restart chip-held " + chip.cls + " " + chipCls}
      title={chip.title}
      aria-label={STATE_WORDS.offline.label + " since a crash — restart it"}
      onClick={(e) => act(() => void startSession(title), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chip.label}
      <span className="chip-sep" aria-hidden="true">
        ·
      </span>
      <span className="chip-act" aria-hidden="true">
        Restart
      </span>
    </button>
  ) : ss.state === "offline" && ss.restartable && !paused ? (
    // Offline carries its remedy: Restart relaunches the agent (the same
    // lazy revive a terminal attach or a sent prompt does).
    <button
      type="button"
      className={"stagechip chip-restart " + chip.cls + " " + chipCls}
      title={chip.title}
      aria-label={chip.label + " — " + (ss.restartLabel ? ss.restartLabel.toLowerCase() : "restart it")}
      onClick={(e) => act(() => void reviveSession(title), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chip.label}
      <span className="chip-act" aria-hidden="true">
        <Icon name="restart" size={12} /> {ss.restartLabel || "Restart"}
      </span>
    </button>
  ) : inst.sleeping && !inst.device && !paused ? (
    // Asleep (backend core/sleep.py): a calm chip whose remedy shows on
    // hover. Clicking the row wakes it too (opening its terminal does).
    <button
      type="button"
      className={"stagechip chip-restart chip-wake " + chip.cls + " " + chipCls}
      title={chip.title}
      aria-label={"Sleeping — wake the agent"}
      onClick={(e) => act(() => void wakeSession(title), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chip.label}
      <span className="chip-act" aria-hidden="true">
        Wake
      </span>
    </button>
  ) : ss.uncommitted && !inst.device && !pending && !paused && !missing ? (
    // Idle on uncommitted changes (lib/sessionState `uncommitted`): a
    // calm chip that says what it is ("3 files uncommitted") and
    // opens what you can do about it — Commit…, Carry on. Not a
    // needs-you door: nothing is waiting on you.
    <button
      type="button"
      ref={leftChipRef}
      className={"stagechip chip-uncommitted s-idle tone-" + ss.tone + " " + stateChipClass("quiet", "sm")}
      title={ss.hint + "\nClick for Commit… or Carry on"}
      aria-label={idleUncommittedText(ss.uncommitted) + " — Commit or tell the agent to carry on"}
      aria-haspopup="menu"
      aria-expanded={!!leftMenuAt}
      aria-controls={leftMenuAt ? leftMenuId : undefined}
      onClick={(e) =>
        act(() => {
          if (leftMenuAt) return setLeftMenuAt(null);
          const b = leftChipRef.current?.getBoundingClientRect();
          if (b) setLeftMenuAt({ x: b.left, y: b.bottom + 4, flipY: b.top - 4, align: "start", keyboard: e.detail === 0 });
        }, e)
      }
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {uncommittedWhat(ss.uncommitted)}
    </button>
  ) : ss.uncommitted ? (
    // Another device's row: the words, its actions are on that device.
    <span className={"stagechip chip-uncommitted s-idle tone-" + ss.tone + " " + stateChipClass("quiet", "sm")} title={ss.hint}>
      {uncommittedWhat(ss.uncommitted)}
    </span>
  ) : needsAct && !pending && !paused && !missing ? (
    // "Needs you" is a door to where you act (lib/sessionState
    // needsYouAction): the bell's answer row, the Terminal, a setup
    // re-run, the PR.
    <button
      type="button"
      className={"stagechip chip-needs " + chip.cls + " " + chipCls}
      title={chip.title + "\n" + needsAct.aria.replace(/^[^—]*— /, "Click to ")}
      aria-label={needsAct.aria}
      onClick={(e) => act(() => runNeedsAct(needsAct.act), e)}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {chip.label}
    </button>
  ) : (
    <StateChip label={chip.label} tone={chipTone} title={chip.title} className={"stagechip " + chip.cls} />
  );

  return (
    <>
      <li
        className={rowCls}
        data-title={title}
        // Every row is focusable: one Tab stop for the list (the selected row,
        // else the first) plus any row carrying an answer strip, so Tab reaches
        // a blocked worker and 1–9 answer it. ↑/↓ move between rows, Enter
        // selects, F2 renames (railRowKey).
        tabIndex={pending ? undefined : answering || isFocused || firstTabStop ? 0 : -1}
        aria-current={isFocused ? "true" : undefined}
        onKeyDown={(e) => {
          if (e.target === e.currentTarget && !editing) {
            const k = railRowKey(e);
            if (k === "select") {
              e.preventDefault();
              reselect();
              return;
            }
            if (k === "rename") {
              e.preventDefault();
              startRename();
              return;
            }
            if (k) {
              e.preventDefault();
              moveRowFocus(e.currentTarget, k);
              return;
            }
          }
          // Shift+F10 / the Menu key on anything focused in the row (its ⋮, a
          // chip, the answer strip): the row's menu, under the ⋮.
          if (
            !pending &&
            !editing &&
            (e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey)) &&
            !isEditingTarget(e.target as Element)
          ) {
            e.preventDefault();
            e.stopPropagation();
            openAtKebab(true);
            return;
          }
          if (!answering || e.ctrlKey || e.metaKey || e.altKey || !/^[1-9]$/.test(e.key)) return;
          if (isEditingTarget(e.target as Element)) return;
          if (strip.current?.answerKey(e.key)) {
            e.preventDefault();
            e.stopPropagation();
          }
        }}
        {...withHubDrop(
          title,
          rowDndProps(
            title,
            {
              onDragState,
              onDropCue,
              onDropRow,
              // Dragged out of the window: into a window of its own.
              onTearOff:
                !pending && !offlinePeer && !missing && !popped && popoutSupported()
                  ? (pt, grabX) => popOutSession(title, tearOffPlacement(pt, grabX))
                  : undefined,
              tearLabel: shown,
            },
            // Row drag would hijack text selection inside the rename input.
            !editing
          ),
          !pending && !offlinePeer
        )}
      >
        <div
          className={
            "inst-row" +
            (wideTask ? " has-wide-task" : "") +
            (actionsMode(railNarrow, isFocused) === "over" ? " acts-over" : "")
          }
          onMouseDown={(e) => {
            // Shift-click picks a range; don't let it select text on the way.
            if (e.shiftKey) e.preventDefault();
          }}
          aria-disabled={offlinePeer || undefined}
          onClick={(e) => {
            if (offlinePeer) return;
            if (editing || Date.now() - editEndedAt.current < DBLCLICK_MS + 100) return;
            // Picking rows for the bulk bar: Ctrl/⌘ toggles one, Shift takes the
            // range from the last pick, and in select mode a plain click toggles.
            if (!pending && (e.ctrlKey || e.metaKey || e.shiftKey || picking)) {
              useUi.getState().pickRow(title, e.shiftKey);
              return;
            }
            // The selected row too: a click on it is "back to this session"
            // (its terminal, a narrow window's drawer closed), never a rename.
            reselect();
          }}
          onDoubleClick={() => {
            if (picking) return;
            if (!missing && !pending && !theirs) ideSession(title, true);
          }}
          onContextMenu={onRowContextMenu}
        >
          {(nested || nest.stem) && <NestLines nest={nest} part="row" />}
          <span className="grip" title="Drag to reorder">
            <Icon name="grip" size={14} />
          </span>
          <span className="idx" title={num ? `Ctrl+${num} / Alt+${num} to focus` : ""}>
            {picking ? picked ? <Icon name="check" size={12} /> : "" : num}
          </span>
          {/* The chip already says the state: the dot draws only where it says
              something the chip doesn't — a dropped terminal socket, or a node
              of a family tree (whose connector lines meet it). */}
          <span
            className={
              "dot tone-" +
              ss.tone +
              " st-" +
              ss.state +
              (ss.end ? " end-" + ss.end : "") +
              (disconnected ? " disconnected" : "") +
              (dotShown ? "" : " dot-quiet")
            }
            title={disconnected ? "Terminal socket lost — reconnecting" : ss.label}
          />
          <span className={"meta" + (editing && renameTaken ? " has-lineage" : "")}>
            {editing ? (
              <input
                className="title title-edit"
                type="text"
                maxLength={MAX_TITLE_LEN}
                defaultValue={shown}
                autoFocus
                autoComplete="off"
                spellCheck={false}
                onFocus={(e) => e.currentTarget.select()}
                onMouseDown={(e) => e.stopPropagation()}
                onClick={(e) => e.stopPropagation()}
                onDoubleClick={(e) => e.stopPropagation()}
                aria-invalid={!!renameTaken}
                aria-describedby={renameTaken ? "rename-taken-" + idx : undefined}
                onChange={() => renameTaken && setRenameTaken("")}
                onBlur={(e) => commitRename(e.currentTarget.value)}
                onKeyDown={(e) => {
                  // Ended from the keyboard, the keyboard goes back to the
                  // row (F2 started on it) once the input is gone, not to the
                  // page; a rename moves it on to the renamed row
                  // (lib/renameFocus). A click away (blur) keeps its target.
                  const row = e.currentTarget.closest("li");
                  const backToRow = () =>
                    requestAnimationFrame(() => {
                      if (row?.isConnected && (!document.activeElement || document.activeElement === document.body))
                        row.focus({ preventScroll: true });
                    });
                  if (e.key === "Enter") {
                    e.preventDefault();
                    commitRename(e.currentTarget.value);
                    backToRow();
                  } else if (e.key === "Escape") {
                    e.preventDefault();
                    cancelled.current = true;
                    editEndedAt.current = Date.now();
                    setRenameTaken("");
                    setEditing(false);
                    backToRow();
                  }
                }}
              />
            ) : (
              <span
                ref={titleRef}
                className="title"
                // The name's own double-click renames; the rest of the row's
                // opens the IDE.
                onDoubleClick={(e) => {
                  if (picking || pending) return;
                  e.stopPropagation();
                  startRename();
                }}
                title={[
                  shown,
                  // A ticket/PR label's slug, until the session is renamed: then
                  // the new name is the only name it goes by.
                  label.kind && !alias ? `session: ${displayTitle(inst)}` : "",
                  inst.branch ? `branch: ${inst.branch}` : "",
                  wline ? wline.title : lineage ? lineage.title : "",
                  // Checks a Verify stop left for the end, while the route flies.
                  owedNoteOf(inst.flight) ? "Route: " + owedNoteOf(inst.flight) + "\n" + owedTip(owedGroups(inst.flight?.owed)) : "",
                  !picking && !pending ? "Double-click to rename (F2)" : "",
                  picking ? "" : "Ctrl+click or Shift+click to select several",
                ]
                  .filter(Boolean)
                  .join("\n")}
              >
                {/* Truncated at the END (round 5, m13: chips squeezed
                    "fix-typo-readme" to "fi…eadme"); middle-truncated only
                    when a "-2" / "(3)" suffix is what tells two rows apart. */}
                {/* Starred (lib/favorites): listed under Favorites. */}
                {inst.favorite && (
                  <span className="fav-mark" title="In Favorites" aria-label="Favorite">
                    <Icon name="pin" size={12} />{" "}
                  </span>
                )}
                {/(-\d+|\(\d+\))$/.test(shown) ? <MidName text={shown} /> : shown}
              </span>
            )}
            {editing && renameTaken && (
              <span className="lineage rename-taken" id={"rename-taken-" + idx} role="alert">
                {renameTakenText(renameTaken)}
              </span>
            )}
            {!editing && taskLine && !wideTask && <TaskLine inst={inst} />}
          </span>
          {!chipUnder && chipEl}
          {!pending && (
            // The session's actions: a ⋮ at the row's right end, beside the ✕,
            // drawn on hover / keyboard focus / the selected row (SidebarRow.css)
            // and always holding its slot, so nothing reflows when it appears.
            // A right-click anywhere on the row opens the same menu.
            <button
              ref={kebab}
              type="button"
              className={"row-kebab" + (expanded ? " open" : "")}
              title="Actions for this session (or right-click the row)"
              aria-label={"Session menu for " + shown}
              aria-haspopup="menu"
              aria-expanded={expanded}
              aria-controls={expanded ? menuId : undefined}
              // A keyboard press (Enter / Space) has no click count: focus the
              // first item then, the way a menu button does.
              onClick={(e) => act(() => (expanded ? closeMenu() : openAtKebab(e.detail === 0)), e)}
              onDoubleClick={(e) => e.stopPropagation()}
            >
              <KebabIcon />
            </button>
          )}
          {!pending && (
            <button
              className={"kill" + (missing ? " cleanup" : "")}
              aria-label={missing ? "Delete session" : "Close session"}
              disabled={!!ending}
              title={
                ending
                  ? endingLabel(ending)
                  : missing
                  ? "Delete — its workspace is gone; this removes the session"
                  : "Close session — stops the agent and moves it to Recently closed (Ctrl+W / Del; reopen with Ctrl+Shift+T)"
              }
              onClick={(e) =>
                act(() => {
                  // A close slides the next row up under the pointer: a
                  // second ✕ inside the guard is the same double-click, not a
                  // second close.
                  if (closeGuarded(Date.now())) return;
                  if (ending) return;
                  if (missing) return cleanupMissing(title);
                  // Uncommitted work: say so before the agent stops.
                  if (uncommitted > 0 && !closeArmed) return setCloseArmed(true);
                  setCloseArmed(false);
                  sessionAction("close").run(title);
                }, e)
              }
            >
              {missing ? "Delete" : <Icon name="x" size={14} />}
            </button>
          )}
          {/* The sub-line (rail-row layout, 2026-12-15): ONE line under the
              name, at the name's left edge — what the chip doesn't say (a
              lane, a worker's report, the age, why it waits), then the
              row's marks. On the name's line the marks crowded the chip and
              the ⋮ ✕ and wrapped to a line of their own at the row's left
              edge. Not drawn when it holds nothing (SidebarRow.css). */}
          <div className="row-sub" ref={subRef} style={{ "--name-indent": nameIndent + "px" } as CSSProperties}>
            {chipUnder && chipEl}
            {!editing && subline && (
              <span className="row-sub-words" ref={wordsRef}>
                {!editing && ship && shipShown && (
                  <span
                    className={"lineage ship-line " + ship.cls + (shipOpensBell ? " opens-bell" : "")}
                    title={[
                      shipLead + shipRest !== ship.lead + ship.rest ? (ship.lead + ship.rest).trim() : "",
                      ship.title,
                      wline ? wline.title : lineage ? lineage.title : "",
                      shipOpensBell ? "Click to open it in the bell" : "",
                    ]
                      .filter(Boolean)
                      .join("\n")}
                    {...(shipOpensBell
                      ? {
                          role: "button",
                          tabIndex: 0,
                          // Like the lead line: the click is the line's, never the
                          // row's select / rename, and a double-click never opens
                          // the IDE. mousedown stays put so it can't start a drag.
                          onMouseDown: (e: MouseEvent) => e.stopPropagation(),
                          onClick: (e: MouseEvent) => act(openBell, e),
                          onDoubleClick: (e: MouseEvent) => e.stopPropagation(),
                          onKeyDown: (e: React.KeyboardEvent) => {
                            if (e.key !== "Enter" && e.key !== " ") return;
                            e.preventDefault();
                            e.stopPropagation();
                            openBell();
                          },
                        }
                      : {})}
                  >
                    {shipLead && <span className="sl-lead">{shipLead}</span>}
                    {shipRest && (
                      <span className={"sl-rest" + (ship.restCls ? " " + ship.restCls : "")}>{shipRest}</span>
                    )}
                  </span>
                )}
                {!editing && !ship && lline && (
                  <span className="roll-line">
                    {foldBtn}
                    <span
                      className={"lineage workers lead-line"}
                      title={"Its team run: " + (leadRun?.name || "") + "\nClick to open its Team run tab"}
                      role="button"
                      tabIndex={0}
                      onClick={(e) => act(() => openTeamRun(title), e)}
                      onDoubleClick={(e) => e.stopPropagation()}
                      onKeyDown={(e) => {
                        if (e.key !== "Enter" && e.key !== " ") return;
                        e.preventDefault();
                        e.stopPropagation();
                        openTeamRun(title);
                      }}
                    >
                      <span className={lline.cls || undefined}>{lline.text}</span>
                      {lline.url && (
                        <a
                          className="lead-link"
                          href={lline.url}
                          target="_blank"
                          rel="noreferrer"
                          title={lline.url}
                          onClick={(e) => e.stopPropagation()}
                        >
                          {" "}
                          <Icon name="external" size={12} />
                        </a>
                      )}
                    </span>
                  </span>
                )}
                {!editing && !ship && !lline && wline && wlineShown && (
                  <span
                    className={"lineage " + wline.cls}
                    title={(wlineText !== wline.text ? wline.text + "\n" : "") + wline.title}
                  >
                    {wlineText}
                  </span>
                )}
                {!editing && noAgent && (
                  <span className="lineage noagent-line" title={ss.hint}>
                    {agentBlockedLine(noAgent)}
                  </span>
                )}
                {!editing && waitShown && (
                  <span className="lineage waitmem-line" title={ss.hint}>
                    {waitShown}
                  </span>
                )}
                {!editing && failText && (
                  <span className="lineage startfail-line" title={ss.hint}>
                    {failText}
                  </span>
                )}
                {!editing && orphan && (
                  // A worker whose parent was closed while its work is unmerged
                  // (lib/autoClose): kept, and said so, rather than closed.
                  <span className="lineage orphan-line" title={orphan.title}>
                    {orphan.text}
                  </span>
                )}
                {!editing && closing && (
                  <span className="lineage closing-line" title={closing.title}>
                    {closing.text}
                    {" · "}
                    <button
                      type="button"
                      className="closing-keep"
                      title="Keep it open: it won't close by itself"
                      onMouseDown={(e) => e.stopPropagation()}
                      onDoubleClick={(e) => e.stopPropagation()}
                      onClick={(e) => {
                        e.stopPropagation();
                        void setKeepOpen(title, true);
                      }}
                    >
                      Keep
                    </button>
                  </span>
                )}
                {!editing && arriving && (
                  <span className="lineage closing-line arriving-line" title={arriving.title}>
                    {arriving.text}
                    {" · "}
                    {arriving.closing ? (
                      <span className="arriving-closing">closing…</span>
                    ) : (
                    <button
                      type="button"
                      className="closing-keep"
                      title="Cancel this move: keep its brief here, parked, and type into it now"
                      onMouseDown={(e) => e.stopPropagation()}
                      onDoubleClick={(e) => e.stopPropagation()}
                      onClick={(e) => {
                        e.stopPropagation();
                        void cancelArrival(title);
                      }}
                    >
                      Cancel move
                    </button>
                    )}
                  </span>
                )}
                {!editing && lineageLine && lineage && (
                  <span
                    className={"lineage" + (lineage.spawned ? " spawned" : "")}
                    title={lineage.title}
                  >
                    {lineage.text}
                  </span>
                )}
                {!editing && roll && !wideRoll && rollEl}
              </span>
            )}
            {/* The row's other marks, in the order a person must act on them
                (a stuck job, failing checks, Verify, a red zone, a long
                command, slowed, a peer, ports, its own window, who else is
                here, a shared branch, guests): as many as fit follow the
                words, the rest fold into "+N", whose menu says each in words
                (lib/rowMarks marksToFold, measureMarks). */}
            <span className="row-marks" ref={marksRef}>
              {bg &&
                (bg.job ? (
                  // Opens the job's menu (JobMenu below): Stop for a stuck job,
                  // and "Expected to take…" for any job it is about.
                  <button
                    type="button"
                    ref={jobChipRef}
                    className={"stagechip " + bg.cls}
                    title={bg.title}
                    aria-label={bg.title}
                    aria-haspopup="menu"
                    aria-expanded={!!jobMenuAt}
                    aria-controls={jobMenuAt ? jobMenuId : undefined}
                    onClick={(e) =>
                      act(() => {
                        if (jobMenuAt) return setJobMenuAt(null);
                        const b = anchorOf(jobChipRef.current);
                        if (b) setJobMenuAt({ x: b.left, y: b.bottom + 4, flipY: b.top - 4, align: "start", keyboard: e.detail === 0 });
                      }, e)
                    }
                    onDoubleClick={(e) => e.stopPropagation()}
                  >
                    {bg.label}
                  </button>
                ) : (
                  <span className={"stagechip " + bg.cls} title={bg.title}>
                    {bg.label}
                  </span>
                ))}
              {extra.check && (
                <span className={"stagechip checkchip " + extra.check.cls} title={extra.check.title}>
                  {extra.check.label}
                </span>
              )}
              {/* Verify's verdict for this branch; opens its checklist. */}
              {!pending && (
                <span className="vchip-hook" data-tour="verify-chip">
                  <VerdictChip inst={inst} where="row" />
                </span>
              )}
              {rz && !pending && (
                <button
                  type="button"
                  className={"stagechip rzchip " + rz.cls}
                  title={rz.title}
                  aria-label={rz.title}
                  onClick={(e) => act(() => useUi.getState().openMap(title, zoneChipFocus(inst.redzone, rz)), e)}
                >
                  {rz.label}
                </button>
              )}
              {long && (
                <button
                  type="button"
                  ref={longChipRef}
                  className="stagechip bgchip bg-long"
                  title={long.title + (slowed ? ". " + slowedNote(inst) : "")}
                  aria-label={long.title + (slowed ? ". " + slowedNote(inst) : "")}
                  aria-haspopup="menu"
                  aria-expanded={!!longMenuAt}
                  aria-controls={longMenuAt ? longMenuId : undefined}
                  onClick={(e) =>
                    act(() => {
                      if (longMenuAt) return setLongMenuAt(null);
                      const b = anchorOf(longChipRef.current);
                      if (b) setLongMenuAt({ x: b.left, y: b.bottom + 4, flipY: b.top - 4, align: "start", keyboard: e.detail === 0 });
                    }, e)
                  }
                  onDoubleClick={(e) => e.stopPropagation()}
                >
                  {long.label}
                </button>
              )}
              {slowed && (
                <button
                  type="button"
                  ref={slowChipRef}
                  className="stagechip bgchip bg-slowed"
                  data-testid="slowed-chip"
                  title={slowedTitle(slowed)}
                  aria-label={slowedTitle(slowed)}
                  aria-haspopup="menu"
                  aria-expanded={!!slowMenuAt}
                  aria-controls={slowMenuAt ? slowMenuId : undefined}
                  onClick={(e) =>
                    act(() => {
                      if (slowMenuAt) return setSlowMenuAt(null);
                      const b = anchorOf(slowChipRef.current);
                      if (b) setSlowMenuAt({ x: b.left, y: b.bottom + 4, flipY: b.top - 4, align: "start", keyboard: e.detail === 0 });
                    }, e)
                  }
                  onDoubleClick={(e) => e.stopPropagation()}
                >
                  {SLOWED_LABEL}
                </button>
              )}
              {peer && (
                // Rank 2 of the peer-link UX scan: a shared-folder session says so
                // HERE, on the rail row (a pane-head chip renders 0x0 — see
                // grid/DiffTab.css). Click: People, where its link is.
                <button
                  type="button"
                  className={"stagechip peerchip" + (peer.connected === false ? " peer-offline" : "")}
                  title={peer.title}
                  aria-label={peer.title}
                  onClick={(e) => act(() => openSettings(PEER_SCREEN), e)}
                  onDoubleClick={(e) => e.stopPropagation()}
                >
                  {peer.connected !== null && <span className="peerchip-dot" aria-hidden="true" />}
                  {peer.label}
                </button>
              )}
              {/* The joint check's verdict, when this shared session's link has one. */}
              {peer && !isPeerRow(inst) && <JointVerdictChip linkId={inst.peer_with?.link_id} peerName={inst.peer_with?.name} where="row" />}
              {/* Ports a process in this session listens on (lib/sessionPorts). */}
              {!pending && <PortChips inst={inst} />}
              {popped && (
                // In a window of its own (lib/popout): say so, and go there.
                <button
                  type="button"
                  className="stagechip popchip"
                  title="In its own window — click to show it"
                  aria-label={"In its own window — show " + shown}
                  onClick={(e) => act(() => void focusPopout(title), e)}
                  onDoubleClick={(e) => e.stopPropagation()}
                >
                  <Icon name="popout" size={14} />
                </button>
              )}
              {/* Who else is on this session (lib/presence): drawn only once
                  someone besides you watches or drives it. */}
              {!pending && <PresenceDots inst={inst} me={me} />}
              {inst.shared_branch && (
                <span className="shared-branch-mark" title={"Shared branch " + (inst.branch || "") + " — others push to it too"} aria-label="shared branch">
                  <Icon name="branch" size={12} />
                </span>
              )}
              {/* A guest link's visitor looking at this session (lib/guestFocus):
                  their name, click to follow them around. */}
              {!pending && <GuestPills title={inst.title} />}
              {/* The "+N" ends the marks, so it wraps with them. */}
              {foldedMarksShown.length > 0 && (
                <button
                  type="button"
                  ref={moreChipRef}
                  className={"stagechip row-more" + (foldedMarksShown.some((f) => f.bad) ? " row-more-bad" : "")}
                  title={foldedMarksShown.map((f) => f.words).join("\n")}
                  aria-label={foldedMarksShown.length + " more: " + foldedMarksShown.map((f) => f.words).join("; ")}
                  aria-haspopup="menu"
                  aria-expanded={!!moreMenuAt}
                  aria-controls={moreMenuAt ? moreMenuId : undefined}
                  onClick={(e) =>
                    act(() => {
                      if (moreMenuAt) return setMoreMenuAt(null);
                      const b = moreChipRef.current?.getBoundingClientRect();
                      if (b) setMoreMenuAt({ x: b.right, y: b.bottom + 4, flipY: b.top - 4, align: "end", keyboard: e.detail === 0 });
                    }, e)
                  }
                  onDoubleClick={(e) => e.stopPropagation()}
                >
                  +{foldedMarksShown.length}
                </button>
              )}
            </span>
          </div>
          {wideRoll && rollEl}
          {wideTask && (
            // Lined up under the name: past the number, and past the status
            // dot when the row draws one.
            <TaskLine inst={inst} wide indent={nameIndent} />
          )}
        </div>
        {/* Everything that hangs under the row. flow-root so the strip's margins
            stay inside, where the family connector is drawn through them. */}
        <div className="inst-tail">
          {(nested || nest.stem) && <NestLines nest={nest} part="tail" />}
          {closeArmed && !missing && (
            <div className="close-confirm" role="group" aria-label={`Close ${shown}?`}>
              <span className="del-q">
                Close session? Its {uncommitted} uncommitted change{uncommitted === 1 ? "" : "s"} stay in its
                folder — reopen it from Recently closed.
              </span>
              <span className="del-acts">
                <button
                  type="button"
                  className="danger"
                  onClick={(e) =>
                    act(() => {
                      setCloseArmed(false);
                      sessionAction("close").run(title);
                    }, e)
                  }
                >
                  Close session
                </button>
                <button type="button" autoFocus onClick={(e) => act(() => setCloseArmed(false), e)}>
                  Cancel
                </button>
              </span>
            </div>
          )}
          {askedWords !== undefined && (
            <AnswerStrip title={title} activity={activity} question={askedWords} variant="rail" onOpen={() => selectSession(title)} />
          )}
          {answering && (
            <AnswerStrip
              ref={strip}
              title={title}
              activity={activity}
              variant="rail"
              onOpen={() => selectSession(title)}
              // "No…": the agent now wants to hear what to do instead — say it
              // to its own agent: its row, keyboard in the terminal.
              onRedirect={() => selectSession(title)}
            />
          )}
          {inUse && (
            <div className="folder-in-use" role="status">
              <span className="fiu-text">{folderInUseText(inUse)}</span>
              <button
                type="button"
                className="fiu-x"
                aria-label="Dismiss"
                title="Dismiss"
                onClick={(e) => act(() => setInUse(null), e)}
              >
                <Icon name="x" size={14} />
              </button>
            </div>
          )}
        </div>
      </li>
      {menuAt && !pending && (
        // THE per-session menu (lib/sessionMenu) — the pane header's ⋯ draws
        // the same model. A popover over the whole window (RowMenu), outside the
        // <li> even in React's tree so its keys and clicks never reach the row.
        <RowMenu
          id={menuId}
          at={menuAt}
          label={"Actions for " + shown}
          opener={kebab.current}
          onClose={closeMenu}
        >
          <SessionMenu
            model={sessionMenu(inst, ctx, {
              onSelect: () => {
                useUi.getState().pickRow(title, false);
                closeMenu();
              },
              picked,
            })}
            ending={ending}
            onInUse={setInUse}
            onDone={() => closeMenu()}
          />
        </RowMenu>
      )}
      {jobMenuAt && bg?.job && (
        <RowMenu
          id={jobMenuId}
          at={jobMenuAt}
          label={"Background job in " + shown}
          opener={jobChipRef.current}
          onClose={(refocus) => {
            setJobMenuAt(null);
            if (refocus) jobChipRef.current?.focus();
          }}
        >
          <JobMenu title={title} job={bg.job} stopPid={bg.stopPid} onDone={() => setJobMenuAt(null)} />
        </RowMenu>
      )}
      {longMenuAt && long && (
        <RowMenu
          id={longMenuId}
          at={longMenuAt}
          label={"Long commands in " + shown}
          opener={longChipRef.current}
          onClose={(refocus) => {
            setLongMenuAt(null);
            if (refocus) longChipRef.current?.focus();
          }}
        >
          <LongCommandMenu title={title} cmds={longCommandsOf(inst)} fair={slowed} onDone={() => setLongMenuAt(null)} />
        </RowMenu>
      )}
      {slowMenuAt && slowed && (
        <RowMenu
          id={slowMenuId}
          at={slowMenuAt}
          label={"Slowed to make room: " + shown}
          opener={slowChipRef.current}
          onClose={(refocus) => {
            setSlowMenuAt(null);
            if (refocus) slowChipRef.current?.focus();
          }}
        >
          <SlowedMenu title={title} fair={slowed} onDone={() => setSlowMenuAt(null)} />
        </RowMenu>
      )}
      {moreMenuAt && foldedMarksShown.length > 0 && (
        <RowMenu
          id={moreMenuId}
          at={moreMenuAt}
          label={"More about " + shown}
          opener={moreChipRef.current}
          onClose={(refocus) => {
            setMoreMenuAt(null);
            if (refocus) moreChipRef.current?.focus();
          }}
        >
          <MoreMarksMenu
            marks={foldedMarksShown}
            onPick={(i) => {
              setMoreMenuAt(null);
              const el = foldedEls.current[i];
              const btn = el && markAction(el);
              // After this menu closes, so the mark's own menu (if it has one)
              // hangs under the "+N" (anchorOf).
              if (btn) requestAnimationFrame(() => btn.click());
            }}
          />
        </RowMenu>
      )}
      {leftMenuAt && ss.uncommitted && (
        <RowMenu
          id={leftMenuId}
          at={leftMenuAt}
          label={"Uncommitted changes in " + shown}
          opener={leftChipRef.current}
          onClose={(refocus) => {
            setLeftMenuAt(null);
            if (refocus) leftChipRef.current?.focus();
          }}
        >
          <UncommittedMenu title={title} text={idleUncommittedText(ss.uncommitted)} onDone={() => setLeftMenuAt(null)} />
        </RowMenu>
      )}
    </>
  );
});

/** The "+N" chip's menu: each folded mark in words, in the row's order
 * (what you must act on first, first). One that does something (its chip was
 * a button) is a menu item that does it; the rest are plain lines. */
export function MoreMarksMenu({ marks, onPick }: { marks: FoldedMark[]; onPick(i: number): void }) {
  return (
    <div className="session-menu more-marks-menu">
      <div className="sm-head">Also on this session</div>
      {marks.map((m, i) =>
        m.acts ? (
          <button key={i} type="button" role="menuitem" data-menu={"mark-" + i} className={m.bad ? "more-marks-bad" : undefined} onClick={() => onPick(i)}>
            <span className="sm-verb">
              <span className="sm-label">{m.words}</span>
            </span>
          </button>
        ) : (
          <div key={i} className={"more-marks-line" + (m.bad ? " more-marks-bad" : "")}>
            {m.words}
          </div>
        ),
      )}
    </div>
  );
}

/** The uncommitted chip's menu: what is left ("3 files uncommitted · idle
 * 25m"), then Commit… (the Commit dialog) and Carry on (tells the agent to
 * finish, or say what blocks it). Drawn with SessionMenu's look. */
export function UncommittedMenu({ title, text, onDone }: { title: string; text: string; onDone(): void }) {
  return (
    <div className="session-menu uncommitted-menu">
      <div className="sm-head">{text}</div>
      <button
        type="button"
        role="menuitem"
        data-menu="commit"
        onClick={() => {
          onDone();
          commitSession(title);
        }}
      >
        <span className="sm-verb">
          <span className="sm-label">Commit…</span>
        </span>
        <span className="end-sub">Keep the changes in a commit</span>
      </button>
      <button
        type="button"
        role="menuitem"
        data-menu="carry-on"
        onClick={() => {
          onDone();
          void carryOn(title);
        }}
      >
        <span className="sm-verb">
          <span className="sm-label">Carry on</span>
        </span>
        <span className="end-sub">Tell the agent to finish, or say what blocks it</span>
      </button>
    </div>
  );
}

/** The background-job chip's menu: Stop (a stuck job), then "Expected to
 * take…" — 30 min / 1 h / 6 h / 24 h, or Custom… as one inline field (never
 * prompt(): the desktop app has none) — and Clear expectation once one is set.
 * Drawn with SessionMenu's look (.session-menu). */
export function JobMenu({
  title,
  job,
  stopPid,
  onDone,
}: {
  title: string;
  job: BackgroundJob;
  stopPid?: number;
  onDone(): void;
}) {
  const expect = expectOf(job);
  // The presets fold open under "Expected to take…"; Custom… swaps them for the field.
  const [open, setOpen] = useState(false);
  const [custom, setCustom] = useState(false);
  const [text, setText] = useState("");
  const [bad, setBad] = useState(false);
  const field = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    if (custom) field.current?.focus();
  }, [custom]);
  const set = (secs: number | null) => {
    onDone();
    void expectBackgroundJob(title, job.id, secs);
  };
  const submit = () => {
    const secs = parseDuration(text);
    if (secs == null) return setBad(true);
    set(secs);
  };
  const cmd = job.command.replace(/\s+/g, " ").trim();
  return (
    <div className="session-menu job-menu">
      <div className="sm-head">Background job</div>
      <div className="job-menu-cmd" title={cmd}>
        {cmd}
      </div>
      {stopPid != null && (
        <button
          type="button"
          role="menuitem"
          className="danger"
          data-menu="stop-job"
          onClick={() => {
            onDone();
            void stopBackgroundJob(title, stopPid);
          }}
        >
          <span className="sm-verb">
            <span className="sm-label">Stop the job</span>
          </span>
        </button>
      )}
      <button
        type="button"
        role="menuitem"
        data-menu="expect-job"
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
          setCustom(false);
        }}
      >
        <span className="sm-verb">
          <span className="sm-label">Expected to take…</span>
          <span className="sm-caret" aria-hidden="true">
            <Icon name={open ? "chev-d" : "chev-r"} size={12} />
          </span>
        </span>
        {expect != null && (
          <span className="end-sub">
            Now ~{formatSpan(expect)}
            {job.expected_by === "you" ? ", set by you" : job.expected_by === "agent" ? ", set by the agent" : job.expected_by === "command" ? ", set by its command" : ""}
          </span>
        )}
      </button>
      {open && (
        <div className="sm-more-items job-expect">
          {EXPECT_PRESETS.map((p) => (
            <button key={p.secs} type="button" role="menuitem" data-expect={p.secs} onClick={() => set(p.secs)}>
              <span className="sm-verb">
                <span className="sm-label">{p.label}</span>
              </span>
            </button>
          ))}
          {!custom ? (
            <button type="button" role="menuitem" data-expect="custom" onClick={() => setCustom(true)}>
              <span className="sm-verb">
                <span className="sm-label">Custom…</span>
              </span>
            </button>
          ) : (
            <form
              className="job-expect-custom"
              onSubmit={(e) => {
                e.preventDefault();
                submit();
              }}
            >
              <input
                ref={field}
                type="text"
                aria-label="Expected to take"
                placeholder="6h, 90m or 1h30m"
                value={text}
                aria-invalid={bad}
                onChange={(e) => {
                  setText(e.target.value);
                  setBad(false);
                }}
                onKeyDown={(e) => e.stopPropagation()}
              />
              <button type="submit" className="job-expect-set">
                Set
              </button>
              {bad && <div className="job-expect-bad">Try 6h, 90m or 1h30m (1 minute to 14 days)</div>}
            </form>
          )}
        </div>
      )}
      {expect != null && (
        <button type="button" role="menuitem" data-menu="clear-expect" onClick={() => set(null)}>
          <span className="sm-verb">
            <span className="sm-label">Clear expectation</span>
          </span>
        </button>
      )}
    </div>
  );
}

/** The long-command chip's menu: each command with Stop it / Leave it.
 * Drawn with SessionMenu's look (.session-menu). */
export function LongCommandMenu({ title, cmds, fair, onDone }: { title: string; cmds: LongCommand[]; fair?: FairShare | null; onDone(): void }) {
  return (
    <div className="session-menu job-menu">
      <div className="sm-head">{cmds.length > 1 ? "Long commands" : "Long command"}</div>
      {fair?.slowed && <FullSpeedItem title={title} onDone={onDone} />}
      {cmds.map((c) => (
        <div key={c.key}>
          <div className="job-menu-cmd" title={c.command}>
            {longLine(c, 60)}
          </div>
          <button
            type="button"
            role="menuitem"
            className="danger"
            data-menu="stop-long"
            onClick={() => {
              onDone();
              void stopLongCommand(title, c.pid);
            }}
          >
            <span className="sm-verb">
              <span className="sm-label">Stop it</span>
            </span>
            <span className="end-sub">It and what it started; the agent is told why</span>
          </button>
          <button
            type="button"
            role="menuitem"
            data-menu="leave-long"
            onClick={() => {
              onDone();
              void leaveLongCommand(title, c.pid);
            }}
          >
            <span className="sm-verb">
              <span className="sm-label">Leave it</span>
            </span>
            <span className="end-sub">Let it run; don't mention it again</span>
          </button>
        </div>
      ))}
    </div>
  );
}

/** "Give it full speed": the session's agent back to the default CPU weight
 * until it restarts (backend core/fair_share.py). */
function FullSpeedItem({ title, onDone }: { title: string; onDone(): void }) {
  return (
    <button
      type="button"
      role="menuitem"
      data-menu="full-speed"
      onClick={() => {
        onDone();
        void giveFullSpeed(title);
      }}
    >
      <span className="sm-verb">
        <span className="sm-label">Give it full speed</span>
      </span>
      <span className="end-sub">Stop slowing it to make room, for this run</span>
    </button>
  );
}

/** The "slowed" marker's menu: why, then Give it full speed and Never slow
 * this session down. Drawn with SessionMenu's look. */
export function SlowedMenu({ title, fair, onDone }: { title: string; fair: FairShare; onDone(): void }) {
  return (
    <div className="session-menu job-menu slowed-menu">
      <div className="sm-head">Slowed to make room</div>
      <div className="job-menu-cmd slowed-why">{fair.why}</div>
      <FullSpeedItem title={title} onDone={onDone} />
      <button
        type="button"
        role="menuitem"
        data-menu="never-slow"
        onClick={() => {
          onDone();
          void pinFairShare(title, true);
        }}
      >
        <span className="sm-verb">
          <span className="sm-label">Never slow this session down</span>
        </span>
        <span className="end-sub">Kept until you allow it in Settings</span>
      </button>
    </div>
  );
}

/** ⋮ — three dots on the 24-unit grid the app's other line icons use, filled
 * at the weight of their 2-unit strokes. */
function KebabIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <circle cx="12" cy="5" r="2" />
      <circle cx="12" cy="12" r="2" />
      <circle cx="12" cy="19" r="2" />
    </svg>
  );
}
