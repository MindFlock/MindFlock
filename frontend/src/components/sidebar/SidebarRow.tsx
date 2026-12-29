/** One session row (ports app.js section 9's _createSidebarRow /
 * _updateSidebarRow / _instActionsHtml / _rowAction). */

import { railPick } from "../../lib/routesPick";
import { withHubDrop } from "../hub/hubDrop";
import {
  memo,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type MouseEvent,
  type ReactElement,
} from "react";
import { rowDndProps } from "./rowDnd";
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
import { focusTerm, peekTerm, subscribeTermStates } from "../../lib/terminals";
import { noteRowHandoff, replayRenameKeys, takeRenameKeys, useRowHandoffAsk } from "../../lib/rowHandoff";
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
import { cardLineOf, useOneList } from "../../lib/oneList";
import { overlapsOf, overlapWords } from "../decisions/kinds/extra";
import { TaskLine } from "./TaskLine";
import { Since, sinceAria, useRowPlace } from "./Since";
import { isFamilyFolded, needsText, useFamilyOpen, workersText, type FamilyMark } from "../../lib/familyFold";
import { TeamChips } from "./TeamChips";
import { railChipWords } from "../../lib/railChip";
import { stateWord } from "../../words";
import { closingLine, orphanLine, setKeepOpen } from "../../lib/autoClose";
import { arrivingLine, cancelArrival } from "../../lib/placement";
import { MoveRowLine, offersBringBackAgain, useMoveData, useMoveLine } from "../devices/MoveToMenu";
import { ComeBackLink } from "../grid/DeviceChip";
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
import { Tooltip } from "../ui/Tooltip";
import { Confirm } from "../ui/Confirm";
import { ProgressLine } from "../routes/ProgressLine";
import type { FlightRow } from "../../lib/flights";
import { agentName } from "../../lib/agentNames";
import { rowAria, rowStatus } from "./rowStatus";
import { useRowCard } from "./RowCard";
import { rowLinks, type RowLinkId } from "./rowLinks";
import { useRowItem } from "../../lib/experiments";
import { pickLabelOf, pickStateOf, pressPick } from "./rowPick";

/** While Alt is held the rows show their 1–9 index (SPEC §5.2: off the
 * default row; Alt+N still focuses the Nth). One listener for the page,
 * a class on <html> that SidebarRow.css reads. */
export const ALT_HELD_CLASS = "mf-alt-held";
let altWatch = false;
export function watchAltHeld(doc: Document = document): void {
  if (altWatch) return;
  altWatch = true;
  const root = doc.documentElement;
  const set = (on: boolean) => root.classList.toggle(ALT_HELD_CLASS, on);
  doc.addEventListener("keydown", (e) => set(e.key === "Alt" || (e.altKey && !e.ctrlKey && !e.metaKey)), true);
  doc.addEventListener("keyup", (e) => {
    if (e.key === "Alt" || !e.altKey) set(false);
  }, true);
  doc.defaultView?.addEventListener("blur", () => set(false));
}

/** After an inline rename ends, a click this soon is the same gesture (the
 * click that blurred the input) and must not also act on the row. */
const DBLCLICK_MS = 300;

function displayTitle(inst: Instance): string {
  return (inst as unknown as { display_title?: string }).display_title || inst.title || "";
}

/** Family nesting geometry (px, in the row's own box). The status icon of a
 * flat row is centred at x=31 (8px padding + the 14px tick-box gutter, see
 * ./rowPick, + half its 18px); each level
 * moves the row's left edge (SidebarRow.css --nest) and so its icon right by
 * NEST_STEP, and a level's connector runs down the centre of its PARENT's
 * icon. The 1–9 index (Alt) is drawn over the icon: numbering is
 * railOrder's, nesting is paint. */
const NEST_STEP = 14;
const NEST_X0 = 31;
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

/** The name's tooltip. F2 renames the row that has the keyboard, or right
 * after a click on it; in a terminal you clicked into, F2 is the agent's
 * (SPEC §15.2; lib/rowHandoff). "Double-click to rename (F2)" sent a
 * person who pressed F2 in the terminal typing the new name into the agent
 * (judge 8 daily, finding 7). */
export const RENAME_HINT = "Double-click to rename, or click the row and press F2";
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

/** "12m": how long a session has been going (its record's created_at),
 * once a minute. Only drawn while Layout's "Show running time" is on. */
function RunTime({ createdAt }: { createdAt?: number | null }) {
  const now = useNow(60_000);
  if (!createdAt || !(createdAt > 0)) return null;
  const span = formatSpan(Math.max(0, now / 1000 - createdAt));
  return (
    <span className="row-time" title={"Running for " + span}>
      {span}
    </span>
  );
}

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
  // Appearance › Layout's optional row items, off by default (SPEC §12.0
  // rule 4, OD-80): the state word beside the name, the running time at the
  // right end. The calm row never prints either.
  const showWord = useRowItem("state-word");
  const showTime = useRowItem("running-time");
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
  // The hover card (SPEC §5.2): after 600 ms over the row, the state with
  // its remedy and the 14 marks (checks, verdicts, presence, shared branch,
  // red zone, long command, background job, guests, ports…), beside the
  // sidebar. Drawn in the row's own DOM (hidden while closed), so its chips
  // keep their refs and the menus they open hang from them.
  const rowRef = useRef<HTMLDivElement | null>(null);
  const card = useRowCard(rowRef);
  useEffect(() => watchAltHeld(), []);
  // A chip's menu opened from the card hangs under the chip; once the card
  // has closed, under the row.
  const anchorOf = (el: HTMLElement | null) => {
    const b = el?.getBoundingClientRect();
    return b && b.width > 0 ? b : rowRef.current?.getBoundingClientRect();
  };
  // The row's ✕ on a session with uncommitted changes asks first, with
  // ui/Confirm (never confirm(): the desktop app has none).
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
  // The edit was started by F2 in this session's terminal, right after a
  // click on this row (lib/rowHandoff): when it ends, the keyboard goes back
  // to the terminal, where it was, not to the row.
  const editFromTerm = useRef(false);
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
  // Its place in the fleet order (./order): line 2's since when, and the aria label's.
  const place = useRowPlace(title);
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
  // Open at four workers or fewer, folded past that, the person's choice
  // kept per team (SPEC §5.2.2).
  const folded = useFamilyOpen((s) => isFamilyFolded(title, s.opened, kids.length, s.folded));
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
          onClick={(e) => act(() => useFamilyOpen.getState().toggle(title, kids.length), e)}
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
  // Line 1's flock count on a lead (SPEC §5.2: a lead's team, its workers by
  // state in the hover card): how many workers, and the fold.
  const flockBtn =
    kids.length && !pending ? (
      <Tooltip label={(folded ? "Show its " : "Fold away its ") + workersText(kids.length) + (foldNeeds.length ? " · " + needsText(foldNeeds.length) : "")}>
        <button
          type="button"
          className="row-flock"
          aria-expanded={!folded}
          aria-label={(folded ? "Show its " : "Fold away its ") + workersText(kids.length)}
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => act(() => useFamilyOpen.getState().toggle(title, kids.length), e)}
          onDoubleClick={(e) => e.stopPropagation()}
        >
          <Icon name="flock" size={12} />
          {kids.length}
          <Icon name={folded ? "chev-r" : "chev-d"} size={12} />
        </button>
      </Tooltip>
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
  // A move of yours (devices/MoveToMenu): "To mac-mini at its next pause ·
  // Cancel", then "Moving to mac-mini…", or why it couldn't. The menu's
  // computers are read while it is open.
  const moveLine = useMoveLine(inst);
  useMoveData(!!menuAt, inst);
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
  // What the old sub-line said beside the state (a lane, a lead's run, a
  // worker's report, why it can't start or waits…): the hover card's lines.
  const cardWords = !!(shipShown || wlineShown || roll || lline || lineageLine || !!noAgent || !!waitShown || !!failText || orphan);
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
  // The status icon and its words (./rowStatus, SPEC §5.2–5.3).
  // What its Needs you card decided its line says (judge 8 daily 5).
  const oneList = useOneList();
  const status = rowStatus(inst, ss, noAgent, cardLineOf(oneList, title));
  const statusTipText = disconnected ? status.tip + " · terminal reconnecting" : status.tip;
  // The agent, named in the row's tooltip and aria label (no logo in the row).
  const agent = agentName(inst.provider || inst.program || "");
  // A session moved here from another computer (`moved`, with this
  // computer's `label`: "on mac-mini · moved for memory").
  const moved = (inst as { moved?: { label?: string } | null }).moved || null;
  // Another live session changed a file this one changed (T-178): the
  // server's overlap card names both; the row carries the mark.
  const overlapWith = useMemo(() => overlapsOf(oneList).get(inst.title) || [], [oneList, inst.title]);
  const overlapTip = overlapWith.length ? overlapWords(overlapWith) + ". Whichever is merged second has to be redone on top of the first" : "";
  // On a route: the dots at line 1's right end, from the row's brief.
  const routeRow = inst.flight && inst.flight.id && Number(inst.flight.total) > 0 ? (inst.flight as unknown as FlightRow) : null;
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
  // The row's tick box (./rowPick): a lead's ticks its workers with it.
  const pickable = !pending && !offlinePeer;
  const family = useMemo(() => [title, ...kids.filter((k) => !k.pending).map((k) => k.title)], [title, kids]);
  const pickState = useUi((s) => pickStateOf(s.bulkSelected, family));
  const pickLabel = pickLabelOf(shown, family.length - 1, pickState);
  const startRename = (fromTerm = false): boolean => {
    if (pending || picking || theirs) return false;
    editFromTerm.current = fromTerm;
    cancelled.current = false;
    setRenameTaken("");
    setEditing(true);
    return true;
  };

  /** Select this session — again, if it already is: its terminal takes the
   * keyboard, and a narrow window's drawer closes the way it does when the
   * pick changes (App closes it on a selection CHANGE only). */
  // F2 / the Menu key in this session's terminal, right after a click on this
  // row: the terminal hands them back (lib/rowHandoff). Each ask is acted on
  // once; one made before this row mounted is not this row's.
  const handoffSeen = useRef(useRowHandoffAsk.getState().n);
  const handoffAsk = useRowHandoffAsk((s) => (s.title === title ? s.n : 0));
  useEffect(() => {
    if (!handoffAsk || handoffAsk === handoffSeen.current) return;
    handoffSeen.current = handoffAsk;
    if (useRowHandoffAsk.getState().what === "menu") openAtKebab(true);
    // A row that can't be renamed lets the kept keys go (lib/rowHandoff).
    else if (!startRename(true)) takeRenameKeys(title);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handoffAsk]);

  // The name box, as it appears after an F2 from the terminal: the keys
  // typed since the F2 are its own (lib/rowHandoff catchRenameKeys), in the
  // order they were pressed, before any other key can arrive; Enter in them
  // saves and Esc cancels, the way the box's own keys do (back to the
  // terminal, whose focus ends the edit).
  const editBox = useRef<HTMLInputElement | null>(null);
  useLayoutEffect(() => {
    if (!editing) return;
    const keys = takeRenameKeys(title);
    const box = editBox.current;
    if (!keys.length || !box) return;
    const r = replayRenameKeys(box.value, keys);
    box.value = r.value;
    if (!r.end) return;
    if (r.end === "cancel") cancelled.current = true;
    editFromTerm.current = false;
    focusTerm(title);
    if (document.activeElement === box) {
      if (r.end === "save") commitRename(r.value);
      else commitRename("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editing]);

  const reselect = () => {
    // On Routes the pick shows the session's run, or its terminal
    // (lib/routesPick); elsewhere it selects it.
    railPick(title);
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
    (picking ? " is-picking" : "") +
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
      aria-label={stateWord("asleep") + " — wake the agent"}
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

  // The card shows the chip only where it carries a remedy (Restart, Wake,
  // Start anyway, Commit…, Sign in, a lead's or a parent's one click): the
  // state word itself is the line beside it, in the 1.0 words.
  const chipRemedy = !!(
    ending ||
    (ss.waiting && !inst.device) ||
    lchip ||
    pchip ||
    noAgent ||
    (ss.startFailed && !pending) ||
    (ss.held && !paused) ||
    (ss.state === "offline" && ss.restartable && !paused) ||
    (inst.sleeping && !inst.device && !paused) ||
    ss.uncommitted
  );

  // Line 2's links (./rowLinks, SPEC §12.2 S36): the chip's action where
  // the eye already is; the hover card keeps the chip.
  const l2Links = rowLinks({
    ending: !!ending,
    waiting: !!ss.waiting,
    lead: !!lchip,
    parentChip: pchip ? { kind: pchip.kind, label: pchip.label } : null,
    agentBlocked: !!noAgent,
    startFailed: !!ss.startFailed,
    held: !!ss.held,
    restartable: ss.state === "offline" && !!ss.restartable,
    restartLabel: ss.restartLabel,
    sleeping: !!inst.sleeping,
    uncommitted: !!ss.uncommitted,
    paused,
    pending,
    missing,
    remote: !!inst.device,
  });
  const runL2 = (id: RowLinkId, e: MouseEvent) =>
    act(() => {
      if (id === "start-anyway") return void startWaiting(title);
      if (id === "stop-waiting") return void cancelWaiting(title, !!wait?.creates);
      if (id === "wrap-up") return void pasteWrapup(title);
      if (id === "start-failed") return openAtKebab(e.detail === 0);
      if (id === "restart") return void (ss.held ? startSession(title) : reviveSession(title));
      if (id === "wake") return void wakeSession(title);
      if (id === "commit") return commitSession(title);
      if (id === "carry-on") return void carryOn(title);
    }, e);
  const l2LinkEls =
    l2Links.length || (noAgent && !ending && !(ss.waiting && !inst.device) && !lchip && !pchip) ? (
      // Always drawn, a waiting row's too: shown only on hover they cut
      // line 2's words under the pointer (SidebarRow.css).
      <span className="row-l2-links">
        {noAgent && !l2Links.length ? (
          <>
            <span aria-hidden="true">{"\u00b7"}</span>
            <AgentBlockedChip block={noAgent} title={title} className="row-l2-link" hint={ss.hint} />
          </>
        ) : (
          l2Links.map((l) => (
            <span key={l.id} className="row-l2-link-wrap">
              <span aria-hidden="true">{"\u00b7"}</span>
              <button
                type="button"
                className="row-l2-link"
                data-link={l.id}
                title={l.title}
                onMouseDown={(e) => e.stopPropagation()}
                onDoubleClick={(e) => e.stopPropagation()}
                onClick={(e) => void runL2(l.id, e)}
              >
                {l.label}
              </button>
            </span>
          ))
        )}
      </span>
    ) : null;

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
        // "api-auth, asks you: wants to run uv add redis, Claude Code" (SPEC
        // §5.2): the state word the row never prints.
        aria-label={rowAria(shown, status, [sinceAria(place, Date.now()), agent].filter(Boolean).join(", "))}
        onFocus={card.onRowFocus}
        onBlur={card.onRowBlur}
        onKeyDown={(e) => {
          if (e.target === e.currentTarget && !editing) {
            const k = railRowKey(e);
            if (k === "select") {
              e.preventDefault();
              noteRowHandoff(title);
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
          ref={rowRef}
          className={"inst-row" + (status.needsYou ? " needs-you" : "")}
          onMouseDown={(e) => {
            // Shift-click picks a range; don't let it select text on the way.
            if (e.shiftKey) e.preventDefault();
          }}
          aria-disabled={offlinePeer || undefined}
          {...card.rowProps}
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
            // Its terminal then gives F2 and the Menu key back to this row.
            noteRowHandoff(title);
            reselect();
          }}
          onDoubleClick={() => {
            if (picking) return;
            if (!missing && !pending && !theirs) ideSession(title, true);
          }}
          onContextMenu={onRowContextMenu}
        >
          {(nested || nest.stem) && <NestLines nest={nest} part="row" />}
          {/* The 1–9 index: shown only while Alt is held (the keys work
              either way). */}
          <span className="idx" aria-hidden="true">
            {num}
          </span>
          {/* The row's tick box (./rowPick), in the gutter left of the
              status icon: drawn on hover, keyboard focus, touch and while
              anything is selected, so nothing moves when it shows. A lead's
              ticks it with its workers. */}
          {pickable && (
            <button
              type="button"
              className={"row-pick" + (pickState !== "off" ? " is-on" : "")}
              role="checkbox"
              aria-checked={pickState === "some" ? "mixed" : pickState === "on"}
              aria-label={pickLabel}
              title={pickLabel + " (Shift+click: the run from the last one)"}
              tabIndex={-1}
              onMouseDown={(e) => e.stopPropagation()}
              onDoubleClick={(e) => e.stopPropagation()}
              onClick={(e) => {
                e.stopPropagation();
                pressPick(title, family, e.shiftKey);
              }}
            >
              <span className="row-pick-box" aria-hidden="true">
                {pickState === "on" ? <Icon name="check" size={12} /> : pickState === "some" ? <span className="row-pick-dash" /> : null}
              </span>
            </button>
          )}
          {/* Line 1 never wraps (SidebarRow.css .row-l1): the name gives way
              first, and the right end keeps the ⋯ and ✕ their own room. */}
          <div className="row-l1">
          {/* Line 1: the status icon, first, in one column for every row.
              Its tooltip says the state word and one detail; on a session
              that needs you it opens Needs you at its card. */}
          <Tooltip label={statusTipText}>
            <button
              type="button"
              className={"row-status" + (disconnected ? " disconnected" : "")}
              aria-label={statusTipText}
              tabIndex={-1}
              onMouseDown={(e) => e.stopPropagation()}
              onDoubleClick={(e) => e.stopPropagation()}
              onClick={(e) => {
                if (!status.needsYou || pending || picking || e.ctrlKey || e.metaKey || e.shiftKey) return;
                e.stopPropagation();
                useUi.getState().openDecisions({ target: title });
              }}
            >
              <Icon name={status.icon} size={18} />
            </button>
          </Tooltip>
          <span className="meta">
            {editing ? (
              <input
                ref={editBox}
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
                  // Started from the terminal: back to it. Its focus blurs
                  // the input, and the blur commits (or drops) the edit, so
                  // the rename keeps the keyboard in the terminal.
                  const backToTerm = () => {
                    if (!editFromTerm.current) return false;
                    editFromTerm.current = false;
                    const input = e.currentTarget;
                    focusTerm(title);
                    return document.activeElement !== input;
                  };
                  if (e.key === "Enter") {
                    e.preventDefault();
                    if (backToTerm()) return;
                    commitRename(e.currentTarget.value);
                    backToRow();
                  } else if (e.key === "Escape") {
                    e.preventDefault();
                    cancelled.current = true;
                    if (backToTerm()) return;
                    editEndedAt.current = Date.now();
                    setRenameTaken("");
                    setEditing(false);
                    backToRow();
                  }
                }}
              />
            ) : (
              <span
                className="title"
                // The name's own double-click renames; the rest of the row's
                // opens the IDE.
                onDoubleClick={(e) => {
                  if (picking || pending) return;
                  e.stopPropagation();
                  startRename();
                }}
                // The row's tooltip: "api-auth · Claude Code" (the agent is
                // not drawn in the row), then why it is where it is.
                title={[
                  shown + (agent ? " · " + agent : ""),
                  moved?.label || "",
                  // A ticket/PR label's slug, until the session is renamed: then
                  // the new name is the only name it goes by.
                  label.kind && !alias ? `session: ${displayTitle(inst)}` : "",
                  inst.branch ? `branch: ${inst.branch}` : "",
                  wline ? wline.title : lineage ? lineage.title : "",
                  // Checks a Verify stop left for the end, while the route flies.
                  owedNoteOf(inst.flight) ? "Route: " + owedNoteOf(inst.flight) + "\n" + owedTip(owedGroups(inst.flight?.owed)) : "",
                  !picking && !pending ? RENAME_HINT : "",
                  picking ? "" : "Ctrl+click or Shift+click to select several",
                ]
                  .filter(Boolean)
                  .join("\n")}
              >
                {/* One line, shortened in the MIDDLE: the end of a long name
                    New made from a task ("…-merged-prs") is often what tells
                    two rows apart (judge 2 D12). A short name is drawn as is. */}
                <MidName text={shown} />
              </span>
            )}
          </span>
          {/* A moved session: a 12 px device glyph after its name; the row's
              tooltip and the hover card say why ("on mac-mini · moved for
              memory"). */}
          {moved && !editing && (
            <span className="moved-mark" title={moved.label || "Moved here from another computer"}>
              <Icon name="device" size={12} label={moved.label || "Moved here from another computer"} />
            </span>
          )}
          {overlapTip && !editing && (
            <span className="overlap-mark" data-overlap title={overlapTip}>
              <Icon name="merge" size={12} label={overlapTip} />
            </span>
          )}
          {/* The state word, when Layout turns it on: the icon's own word. */}
          {showWord && !editing && status.word && <span className="row-word">{status.word}</span>}
          {/* A lead's team chips (./TeamChips, SPEC §5.2.2): its workers by
              state, worst first, each chip opening the first worker in it;
              then the flock count and the fold arrow (lib/familyFold). */}
          {kids.length > 0 && !pending && !editing && (
            <TeamChips workers={kids} nameOf={nameOf} onOpen={(t, e) => act(() => selectSession(t), e)} />
          )}
          {flockBtn}
          <span className="row-end">
            <span className="row-info">
              {/* How long it has been going, when Layout turns it on. */}
              {showTime && !pending && <RunTime createdAt={(inst as { created_at?: number | null }).created_at} />}
              {/* The route dots (routes/ProgressLine, solid 5 px, 3 px apart). */}
              {routeRow && <ProgressLine size="dots" row={routeRow} className="row-dots" />}
            </span>
            {/* The session's actions, in the room the right end keeps for
                them: drawn on hover, keyboard focus and the selected row,
                when the time and dots step aside (SidebarRow.css). A
                right-click anywhere on the row opens the same menu. */}
            {!pending && (
              <span className="row-acts">
                <Tooltip label="Actions for this session">
                  <button
                    ref={kebab}
                    type="button"
                    className={"row-kebab" + (expanded ? " open" : "")}
                    aria-label={"Session menu for " + shown}
                    aria-haspopup="menu"
                    aria-expanded={expanded}
                    aria-controls={expanded ? menuId : undefined}
                    // A keyboard press (Enter / Space) has no click count: focus the
                    // first item then, the way a menu button does.
                    onClick={(e) => act(() => (expanded ? closeMenu() : openAtKebab(e.detail === 0)), e)}
                    onDoubleClick={(e) => e.stopPropagation()}
                  >
                    <Icon name="more" size={14} />
                  </button>
                </Tooltip>
                <Tooltip
                  label={
                    ending
                      ? endingLabel(ending)
                      : missing
                        ? "Delete: its folder is gone"
                        : "Close session — stops the agent and moves it to Recently closed (reopen with Ctrl+Shift+T)"
                  }
                  kbd={missing || ending ? undefined : "Ctrl+W"}
                >
                  <button
                    className={"kill" + (missing ? " cleanup" : "")}
                    aria-label={missing ? "Delete session" : "Close session"}
                    disabled={!!ending}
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
                </Tooltip>
              </span>
            )}
          </span>
          </div>
          {/* Line 2, under the name: what the session needs from you while it
              needs you (the card's short line), else its task; at its right
              end, since when (./Since) — never on a working row. Never the
              state word or a running time. */}
          <div className="row-l2">
            {editing ? (
              renameTaken && (
                <span className="lineage rename-taken" id={"rename-taken-" + idx} role="alert">
                  {renameTakenText(renameTaken)}
                </span>
              )
            ) : moveLine ? (
              <MoveRowLine line={moveLine} />
            ) : closing || arriving ? (
              <>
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
                          </>
            ) : ending ? (
              <span className="lineage task-line" role="status">
                {endingLabel(ending)}
              </span>
            ) : status.line ? (
              <span className="lineage row-ask">{status.line}</span>
            ) : (
              <TaskLine inst={inst} name={shown} />
            )}
            {!editing && !moveLine && !closing && !arriving && l2LinkEls}
            {!editing && offersBringBackAgain(moveLine) && <ComeBackLink inst={inst} />}
            {!editing && !moveLine && <Since place={place} />}
          </div>
          {/* The hover card (600 ms): the state with its remedy, what the
              other lines used to say, and the marks, in the order a person
              must act on them. */}
          <div
            className="row-card"
            hidden={!card.open}
            role="group"
            aria-label={"About " + shown}
            style={card.style}
            {...card.cardProps}
            onClick={(e) => e.stopPropagation()}
            onDoubleClick={(e) => e.stopPropagation()}
            onContextMenu={(e) => e.stopPropagation()}
          >
            <div className="rc-head">
              <Icon name={status.icon} size={16} />
              <span className="rc-name">{shown}</span>
              {agent && <span className="rc-agent">{agent}</span>}
            </div>
            <div className="rc-state">
              <span className="rc-tip">{statusTipText}</span>
              {chipRemedy && chipEl}
            </div>
            {moved?.label && <div className="rc-line">{moved.label}</div>}
            {!editing && cardWords && (
              <div className="rc-lines row-sub-words">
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
                {!editing && lineageLine && lineage && (
                  <span
                    className={"lineage" + (lineage.spawned ? " spawned" : "")}
                    title={lineage.title}
                  >
                    {lineage.text}
                  </span>
                )}
                {roll && rollEl}
              </div>
            )}
            <div className="rc-marks row-marks">
              {inst.favorite && (
                <span className="fav-mark" title="In Favorites" aria-label="Favorite">
                  <Icon name="pin" size={12} /> In Favorites
                </span>
              )}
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
            </div>
            {/* end rc-marks */}
          </div>
        </div>
        {/* Everything that hangs under the row. flow-root so the strip's margins
            stay inside, where the family connector is drawn through them. */}
        <div className="inst-tail">
          {(nested || nest.stem) && <NestLines nest={nest} part="tail" />}
          {closeArmed && !missing && (
            // ui/Confirm (T-025): the question names the session and says what
            // is kept and how to undo — the same words as the pane's ⋯ Close.
            <Confirm
              id="close-confirm"
              title={"Close " + shown + "?"}
              body={
                "Its " +
                uncommitted +
                " uncommitted change" +
                (uncommitted === 1 ? "" : "s") +
                " stay in its folder, with the branch and its commits. Recently closed can reopen it."
              }
              verb="Close session"
              destructive
              onCancel={() => setCloseArmed(false)}
              onConfirm={() => {
                setCloseArmed(false);
                sessionAction("close").run(title);
              }}
            />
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
