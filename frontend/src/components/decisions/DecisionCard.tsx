/** The decision card (SPEC §6.1, §6.2, §6.7): one component, drawn from a
 * card and its face (lib/cardFace), in two sizes.
 *
 *   full      the stack, a session's page, the Route tab, a tile alone.
 *             Head: agent logo 16 · session · "· 6 min ago" · ⋯ — no product
 *             name, no verb, no kind glyph, no state dot. Then the headline
 *             (once), Look at (+ Open), the folds (all closed, counts on the
 *             fold), and No (left) / Yes (right) each with its effect line.
 *             A failed stop's Run it again, Skip this stop and Edit the
 *             stop… sit as a small row of quiet buttons above that pair
 *             (`face.quiet`, from the contract's `show_on_full`) [OD-51];
 *             the pair itself is the same as on every other card.
 *   compact   tiles, above the route line, Routes › Running, phone lists.
 *             Two lines, 52 px: glyph 16 · headline · ⋯ / Look at … · [No]
 *             [Yes]. The effect line is the Yes button's tooltip, and from
 *             480 px wide (a container query) also a muted line, written as
 *             "Yes word → what it does". The quiet buttons go in ⋯.
 *
 * No coloured edge and no tint: colour only in the status icons inside it.
 * The accent is the one filled Yes — `primary={false}` draws Yes as an
 * outline in the text colour, for every decision on a screen but the first.
 * A review Yes whose own check failed ("Do it anyway: …") is never filled:
 * an amber outline, so the eye goes to No.
 *
 * Keys on the focused card: Y yes · N no · E open or close the folds · O
 * open the session · D the diff · R run a failed stop again · 1–n a choice's
 * answers. Y on a card whose Yes sends work out does nothing but say so on
 * the card (lib/outwardKeys): Shift+Y presses it when the card is clean
 * (the button shows ⇧Y), a careful one has no key ("no key"). The stack's own window-level keys run
 * first and stop the event, so a card in the stack never answers twice.
 *
 * The note form and the "are you sure" step are the parent's when it passes
 * `steering` (the stack does); left out, the card keeps them itself and calls
 * `onPress(button, words)` only once the words are written or the question
 * answered. */

import { useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import type { Instance } from "../../api/types";
import { api } from "../../api/client";
import { setCapped } from "../../lib/capMap";
import { deckKey, diffFiles, diffWords, KIND_WORDS, namesLine, shellTokens, type DecisionCard as Card } from "../../lib/decisions";
import { agoWords, faceFailure, lookLabel, lookLine, outwardKeyLine, ifNoWords, projectWords, type CardFace, type FaceButton, type FaceRow } from "../../lib/cardFace";
import type { ProjectLine, ProjectOffer } from "../../lib/oneList";
import { makeFromOffer, notOne } from "../projects/projectsApi";
import { NO_KEY, SHIFT_Y } from "../../lib/outwardKeys";
import { DO_IT_ANYWAY } from "../../lib/buttonWords";
import { nameWithComputer, windowName } from "../../lib/windowName";
import { parseUnifiedDiff } from "../../lib/diff";
import { isEditingTarget } from "../../lib/keymap";
import { btnClass } from "../ui/Button";
import { AgentLogo } from "../ui/AgentLogo";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { FailureFacts } from "../unattended/FailureFacts";
import { Icon } from "../../icons";
import { DecisionIcon } from "./DecisionIcons";
import { alsoSentOf, NoteForm } from "./NoteForm";
import { yesMenu } from "./kinds/extra";
import { proofWords, type FinishLine } from "./kinds/served";
import { ShipMessage } from "./kinds/ShipMessage";
import { FarChip } from "./FarChip";
import { rowGlyph } from "./GroupedList";
import { checksHead, ReviewBlock } from "./ReviewBlock";
import { LiveTerm, QuestionBlock } from "./QuestionBlock";
import { AnswerBlock } from "./AnswerBlock";
import { headWords, type AnswerModel } from "../../lib/answerBlock";
import { PlanBlock } from "./PlanCard";
import { LiveCheckBlock, ProductionForm } from "./WorkCards";
import { onProductionForm, takeProductionForm, wantProductionForm } from "../../lib/workOpen";
import { planFirstLine } from "../../lib/planPrompt";
import { openStop } from "../../lib/stopOpen";
import { copyText } from "../../lib/clipboard";
import { toast } from "../../lib/toast";
import { markRead, READ_FIRST_LINE, wasRead } from "../../lib/approvalRead";
import "./Decisions.css";
import { inTeamWords } from "../sidebar/TeamChips";
import { useUi } from "../../state/store";
import "./DecisionCard.css";

export type CardSize = "full" | "compact";
/** Which way a decided card leaves the stack. */
export type CardExit = "right" | "left" | "up" | "down";

export interface DecisionCardProps {
  card: Card;
  face: CardFace;
  /** Default "full". */
  size?: CardSize;
  /** The clock "6 min ago" is read against (ms). Default: now. */
  now?: number;
  /** The sessions, for the agent's logo in the head. */
  instances?: readonly Instance[];
  /** Compact only: the full card's head above the two lines (List mode). */
  head?: boolean;
  /** The first decision on screen keeps the filled Yes; pass false for the
   * others, which draw Yes as an outline (SPEC §6.7). Default true. */
  primary?: boolean;
  /** Answer keys while the card has focus. Default true. */
  keys?: boolean;
  exit?: CardExit | null;
  /** Why its last answer was not sent ("" = nothing to say). */
  returned?: string;
  /** Bumped to shake the card once (a key that can't act). */
  shake?: number;
  /** Bumped when D was pressed for this card (the stack's own keys): a card
   * to check opens its first file's diff in the card; the view stays. */
  openFile?: number;
  /** A line the parent says on the card (why a key did nothing). */
  line?: string;
  /** Every fold open (E). Left out: the card keeps it. */
  details?: boolean;
  onDetails?(): void;
  /** The note form is open (the parent keeps it; see the header). */
  steering?: boolean;
  /** The button the note form is for (null: the card's own words). */
  note?: FaceButton | null;
  steerText?: string;
  onSteerText?(t: string): void;
  onSteerClose?(): void;
  onSteerSend?(): void;
  /** A button waiting for its second press ("Merge it now?"). */
  confirming?: FaceButton | null;
  onConfirm?(go: boolean): void;
  /** Press a button or a row of the face. `words`: what the card's own note
   * form collected (only when the card keeps the form itself). */
  onPress(b: FaceButton | FaceRow, words?: string): void;
  onLater?(): void;
  onOpen?(): void;
}

/** One fold of the card: its title, the counts beside it, its body. */
interface Fold {
  id: string;
  title: string;
  counts?: ReactNode;
  body: ReactNode;
}

const DIFF_PRESS: FaceButton = { label: "Open the diff", effect: "", key: "D", run: { do: "diff" } };
/** A failed stop's Open: that stop's dialog with its output (lib/stopOpen). */
const STOP_OUTPUT: FaceButton = { label: "Open the stop", effect: "", key: "", run: { do: "stop", edit: false } };
/** Does the card's Open show a route stop's output: a failed stop on a
 * route of this computer, with its session and its stop known. Pure. */
export function stopOutput(card: Pick<Card, "kind" | "title" | "device" | "flight">): boolean {
  return card.kind === "halted" && !!card.title && !card.device && !!card.flight?.step_id;
}
/** A choice card's "Choose…" (Enter): every answer in the ask pop-up, over
 * the stack; after Send the stack shows the next card (SPEC §6.5). */
export const CHOOSE_PRESS: FaceButton = { label: "Choose…", effect: "Every answer, in its own window", key: "", run: { do: "popup" } };

/** A review Yes whose own check failed: "Do it anyway: …" (SPEC §6.1.1). */
export function isAnyway(b: Pick<FaceButton, "label"> | null | undefined): boolean {
  return !!b && b.label.startsWith(DO_IT_ANYWAY + ":");
}

/** The provider id of the session a card is about ("" = none known). */
export function cardAgent(card: Pick<Card, "title" | "device">, instances: readonly Instance[] | undefined): string {
  if (!card.title || !instances) return "";
  const want = card.device ? card.device + "::" + card.title : card.title;
  const inst = instances.find((i) => i.title === want) || (card.device ? undefined : instances.find((i) => i.title === card.title));
  return inst?.provider || inst?.program || "";
}

/** The lead a worker's card names in its head ("· in orchestrator's team",
 * SPEC §5.2.2): its row's parent, when that parent is open. */
function leadOf(card: Pick<Card, "title" | "device">, instances: readonly Instance[] | undefined): string {
  if (!card.title || !instances) return "";
  const want = card.device ? card.device + "::" + card.title : card.title;
  const parent = instances.find((i) => i.title === want)?.parent || "";
  return parent && instances.some((i) => i.title === parent) ? parent : "";
}

/** Who the card is about, as the head writes it. */
function whoWords(card: Card): string {
  if (card.todo) return "Your list";
  if (card.title) return nameWithComputer(card.title);
  if (card.group) return card.group.titles.length + " agents";
  if (card.kind === "overlap") return card.where?.repo || "This project";
  if (card.kind === "ask") return card.served?.subject || "MindFlock";
  return card.kind === "unattended" ? "No session" : "Team run";
}

/** The head's mark: the agent's logo, or an icon for a card about no one
 * session (a to-do, a scheduled run). Never a kind glyph or a state dot. */
function HeadMark({ card, agent }: { card: Card; agent: string }) {
  if (card.todo) return <Icon name="check" size={16} className="dc-head-mark" />;
  if (agent) return <AgentLogo agent={agent} size={16} className="dc-head-mark" />;
  if (card.kind === "unattended") return <Icon name="schedule" size={16} className="dc-head-mark" />;
  if (card.kind === "overlap") return <Icon name="merge" size={16} className="dc-head-mark" />;
  if (card.kind === "ask") return <Icon name={rowGlyph(card.served?.glyph || "")} size={16} className="dc-head-mark" />;
  return null;
}

/** The ⋯ of a card: everything that is not one of the two answers. With
 * `yes`, the Yes's ▾ instead (a budget's other raises). */
function MoreButton({ items, onPress, who, yes }: { items: FaceButton[]; onPress(b: FaceButton): void; who: string; yes?: boolean }) {
  const m = useMenuTrigger();
  if (!items.length) return null;
  const entries: MenuEntry[] = items.map((b, i) => ({
    id: String(i),
    label: b.label,
    shortcut: b.key || undefined,
    disabled: b.off || undefined,
    onSelect: () => onPress(b),
  }));
  const label = (yes ? "Other answers like Yes for " : "More for ") + who;
  return (
    <>
      <button
        type="button"
        {...m.triggerProps}
        className={yes ? btnClass("secondary") + " dc-yes-more" : btnClass("ghost", "sm") + " dc-more-btn"}
        aria-label={label}
        title={(yes ? "" : "More: ") + items.map((b) => b.label).join(" · ")}
      >
        <Icon name={yes ? "chev-d" : "more"} size={14} />
      </button>
      {m.open && <Menu {...m.menuProps} label={label} entries={entries} />}
    </>
  );
}

/** The card's own note form and confirm step, for a parent that leaves them
 * to it (no `steering` prop). */
function useOwnForms(p: DecisionCardProps, compact = false) {
  const own = p.steering === undefined;
  // "Where does it run?" (wave 1.28): "It runs here..." opens its form in
  // the full card; on a compact card it opens Needs you at the card, form
  // shown (lib/workOpen wantProductionForm).
  const prod = p.card.served?.production || null;
  const [prodForm, setProdForm] = useState(() => !!prod && takeProductionForm(p.card.key));
  const [noteFor, setNoteFor] = useState<FaceButton | null>(null);
  const [text, setText] = useState("");
  const [confirmFor, setConfirmFor] = useState<FaceButton | null>(null);
  const [allOpen, setAllOpen] = useState(false);
  useEffect(() => {
    setNoteFor(null);
    setText("");
    setConfirmFor(null);
    setProdForm(!!p.card.served?.production && takeProductionForm(p.card.key));
  }, [p.card.key]);
  useEffect(
    () =>
      onProductionForm((key) => {
        if (key !== p.card.key || !p.card.served?.production || compact) return;
        takeProductionForm(key);
        setProdForm(true);
      }),
    [p.card.key, compact]
  );
  const closeNote = () => {
    setNoteFor(null);
    setText("");
  };
  const press = (b: FaceButton | FaceRow) => {
    // A failed stop's own dialog: the card opens it (lib/stopOpen).
    if (b.run.do === "stop") return openStop(p.card.title, p.card.flight?.step_id || "", b.run.edit);
    if (prod && b.run.do === "approve") {
      if (!compact) return setProdForm(true);
      wantProductionForm(p.card.key);
      return useUi.getState().openDecisions({ target: p.card.key });
    }
    // Open a page here (the finish line's "Let's change it…"): no answer.
    const go = goOf(b);
    if (go) {
      window.location.hash = go;
      return;
    }
    // Copy the request (a failed queued start): here, and the card stays.
    const copy = copyOf(b);
    if (copy !== null) return void copyText(copy).then((ok) => toast(ok ? "Copied" : "Couldn't copy it", ok ? {} : { error: true }));
    if (own && "note" in b && b.note) return setNoteFor(b);
    if (own && "confirm" in b && b.confirm) return setConfirmFor(b);
    p.onPress(b);
  };
  return {
    press,
    prodForm: !!prod && prodForm,
    closeProdForm: () => setProdForm(false),
    steering: own ? !!noteFor : !!p.steering,
    note: own ? noteFor : p.note || null,
    text: own ? text : p.steerText || "",
    setText: own ? setText : (t: string) => p.onSteerText?.(t),
    closeNote: own ? closeNote : () => p.onSteerClose?.(),
    sendNote: own
      ? () => {
          if (!noteFor || !text.trim()) return;
          const b = noteFor;
          closeNote();
          p.onPress(b, text.trim());
        }
      : () => p.onSteerSend?.(),
    confirming: own ? confirmFor : p.confirming || null,
    confirm: own
      ? (go: boolean) => {
          const b = confirmFor;
          setConfirmFor(null);
          if (go && b) p.onPress(b);
        }
      : (go: boolean) => p.onConfirm?.(go),
    details: p.details === undefined ? allOpen : p.details,
    toggleDetails: p.details === undefined ? () => setAllOpen((v) => !v) : () => p.onDetails?.(),
  };
}

/** What a key does on a focused card: press one of its buttons, say why it
 * won't (Y on an outward Yes), open or close the folds, open the session, or
 * cancel the "are you sure" step. Null: not this card's key. Pure. */
export type CardKeyAct =
  | { act: "press"; button: FaceButton | FaceRow }
  | { act: "say"; line: string }
  | { act: "details" }
  | { act: "open" }
  | { act: "cancel" }
  /** D on a card to check: its first file's diff, in the card. */
  | { act: "file" }
  | { act: "none" };
export function cardKeyAct(
  e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; shiftKey?: boolean; repeat?: boolean },
  card: Pick<Card, "hasDiff"> & { key?: string },
  face: CardFace,
  state: { confirming?: boolean; canOpen?: boolean } = {}
): CardKeyAct | null {
  const c = deckKey(e, false);
  if (!c) return null;
  // A card about code MindFlock held back takes no answer key until it was
  // read (lib/approvalRead): its text opened, or the card clicked.
  if (face.no?.readFirst && !wasRead(card.key || "") && (c.cmd === "approve" || c.cmd === "reject" || c.cmd === "pick"))
    return { act: "say", line: READ_FIRST_LINE };
  switch (c.cmd) {
    case "approve":
      // A key never answers "are you sure"; plain Y never sends work out,
      // Shift+Y does on a clean card, nothing on a careful one.
      if (!face.yes || face.yes.off || state.confirming) return { act: "none" };
      if (face.yes.careful || (face.yes.outward && !c.shift)) return { act: "say", line: outwardKeyLine(face.yes) };
      return { act: "press", button: face.yes };
    case "reject":
      if (state.confirming) return { act: "cancel" };
      return face.no && !face.no.off ? { act: "press", button: face.no } : { act: "none" };
    case "again": {
      // R: a failed stop's Run it again, a quiet button on the full card and
      // in ⋯ on the compact one.
      const r = face.quiet.concat(face.extras).find((b) => b.key === "R" && !b.off);
      return r ? { act: "press", button: r } : null;
    }
    case "details":
      return { act: "details" };
    case "open":
      return state.canOpen ? { act: "open" } : null;
    case "diff": {
      if (face.review?.files?.length) return { act: "file" };
      const diff = face.extras.find((b) => b.run.do === "diff");
      return diff || card.hasDiff ? { act: "press", button: diff || DIFF_PRESS } : null;
    }
    case "pick": {
      const row = face.rows.find((x) => x.key === c.key);
      return row ? { act: "press", button: row } : null;
    }
    case "steer": {
      // S: "Tell it something…", words to the agent without deciding.
      const words = face.extras.find((b) => b.run.do === "say" && !!b.note && !b.off);
      return words ? { act: "press", button: words } : null;
    }
    default:
      return null;
  }
}

/** The answer keys of a focused card (see the header). */
function useCardKeys(p: DecisionCardProps, f: ReturnType<typeof useOwnForms>, say: (line: string) => void, file?: () => void) {
  return (e: ReactKeyboardEvent<HTMLElement>) => {
    if (p.keys === false || e.defaultPrevented || isEditingTarget(e.target as Element)) return;
    const a = cardKeyAct(e, p.card, p.face, { confirming: !!f.confirming, canOpen: !!p.onOpen });
    if (!a) return;
    e.preventDefault();
    e.stopPropagation();
    if (a.act === "press") f.press(a.button);
    else if (a.act === "say") say(a.line);
    else if (a.act === "details") f.toggleDetails();
    else if (a.act === "open") p.onOpen?.();
    else if (a.act === "cancel") f.confirm(false);
    else if (a.act === "file") file?.();
  };
}

/** The note form, in place of the buttons (components/decisions/NoteForm). */
function CardNote({ card, f, compact }: { card: Card; f: ReturnType<typeof useOwnForms>; compact: boolean }) {
  const presence = card.presence || "up";
  return (
    <NoteForm
      id={"dc-note-box-" + card.key.replace(/[^A-Za-z0-9_-]/g, "_")}
      ask={f.note?.note?.ask || card.steer.placeholder || ""}
      send={f.note?.note?.send || (card.steer.op?.op === "fresh" ? "Start" : "Send")}
      text={f.text}
      onText={f.setText}
      onSend={f.sendNote}
      onCancel={f.closeNote}
      compact={compact}
      alsoSent={alsoSentOf(card)}
      fills={f.note?.note?.fills}
      hint={!compact && presence !== "up" ? card.steer.why : undefined}
    />
  );
}

/** "Merge it now?": the second press, in place of the buttons. */
function ConfirmStep({ f, compact }: { f: ReturnType<typeof useOwnForms>; compact: boolean }) {
  const b = f.confirming!;
  return (
    <div className={"dc-confirm" + (compact ? " dcc-confirm" : "")} role="alertdialog" aria-label={b.confirm?.ask}>
      <p className="dc-confirm-ask">{b.confirm?.ask}</p>
      <div className="dc-note-row">
        <span className="dc-sp" />
        <button type="button" className={btnClass("secondary", compact ? "sm" : "md")} onClick={() => f.confirm(false)}>
          Keep it <kbd>N</kbd>
        </button>
        <button type="button" className={btnClass("primary", compact ? "sm" : "md") + " dc-confirm-go"} onClick={() => f.confirm(true)}>
          {b.confirm?.go}
        </button>
      </div>
    </div>
  );
}

/** A card to check's Details line: "6 files changed, checks: all 2
 * passed" ("" when it changed nothing and ran nothing). Pure. */
export function reviewLine(review: NonNullable<CardFace["review"]>): string {
  const n = review.diff?.files || review.files?.length || 0;
  const parts: string[] = [];
  if (n) parts.push(n + (n === 1 ? " file" : " files") + " changed");
  const checks = checksHead(review);
  if (checks) parts.push("checks: " + checks);
  return parts.join(", ");
}

/** What the agent only says it did, nobody checked, by name, in one line:
 * "Nobody checked: CHANGELOG.md has a 1.4.0 section; Dates read 29 Dec."
 * ("" none). Said in plain view over a shut Details (w152): it is what a
 * person weighs before Yes. Each claim whole. Pure. */
export function uncheckedLine(review: Pick<NonNullable<CardFace["review"]>, "checks">): string {
  const names = (review.checks || [])
    .filter((c) => c.passed !== true && c.passed !== false && !c.running)
    .map((c) => String(c.name || "").trim().replace(/[.;\s]+$/, ""))
    .filter(Boolean);
  return names.length ? "Nobody checked: " + names.join("; ") + "." : "";
}

/** The decision card, full or compact (see the header). */
export function DecisionCard(p: DecisionCardProps) {
  return p.size === "compact" ? <CompactCard {...p} /> : <FullCard {...p} />;
}

/** The full card: the stack's, a session page's, a tile alone. */
function FullCard(p: DecisionCardProps) {
  const { card, face } = p;
  const primary = p.primary !== false;
  const f = useOwnForms(p);
  const [said, setSaid] = useState("");
  // The file whose diff is open in the review block ("" = none).
  const [file, setFile] = useState("");
  const firstFile = face.review?.files?.[0]?.path || "";
  const toggleFirst = () => setFile((v) => (v === firstFile ? "" : firstFile));
  const onKey = useCardKeys(p, f, setSaid, toggleFirst);
  useEffect(() => setFile(""), [card.key]);
  const fileAt = useRef(p.openFile || 0);
  useEffect(() => {
    if ((p.openFile || 0) === fileAt.current) return;
    fileAt.current = p.openFile || 0;
    toggleFirst();
  }, [p.openFile]); // eslint-disable-line react-hooks/exhaustive-deps
  const shakeAt = useRef(p.shake || 0);
  const [shaking, setShaking] = useState(false);
  const [fold, setFold] = useState("");
  useEffect(() => setSaid(""), [card.key]);
  useEffect(() => {
    if ((p.shake || 0) === shakeAt.current) return;
    shakeAt.current = p.shake || 0;
    setShaking(true);
    const t = window.setTimeout(() => setShaking(false), 320);
    return () => clearTimeout(t);
  }, [p.shake]);

  const presence = card.presence || "up";
  const ago = agoWords(card.since, p.now ?? Date.now());
  const agent = cardAgent(card, p.instances);
  const lead = leadOf(card, p.instances);
  // The agent's own question, whole, under the headline — never in a fold.
  // (A permission prompt's bare "Do you want to proceed?" adds nothing.)
  const asked = (card.prep.question || "").trim();
  // With the server's paragraph a permission's own words are in it (its
  // why), so they are not said twice.
  const question =
    card.kind === "question" || (card.kind === "permission" && !face.story && asked && !/^(do you want to|would you like to) proceed\??$/i.test(asked)) ? asked : "";
  // A card to check says what changed and its checks in its review block:
  // not again in a fold. What changed and the checks sit under Details,
  // shut, with one line ("6 files changed, checks: all 2 passed"); the plain
  // Details fold (repo, branch) opens in the same place (w152: files and
  // checks are in a fold, paragraph or not). A failed check stays open: what
  // failed is what a person decides on.
  const tucked = !!face.review && !face.review.checks?.some((c) => c.passed === false);
  const allFolds = face.review ? cardFolds(card, face).filter((x) => x.id !== "did" && x.id !== "files") : cardFolds(card, face);
  // A question answered in its block: Details (kind, session, repo, the
  // question again) helps nobody decide, so it is not offered (w152).
  const asksHere = answerShown(card, face)?.shape === "question";
  // A failed stop whose paragraph says the cause in plain words ("2 of 43
  // tests fail"): the runner's raw line goes in a fold, its Open with it.
  const saidTucked = card.kind === "halted" && !!face.lookAt && /\btests? fails?\b/.test(face.story || "");
  const saidFold: Fold | null = saidTucked
    ? {
        id: "said",
        title: "What it said",
        body: (
          <p className="dc-fold-said">
            {face.lookAt!.text}{" "}
            {stopOutput(card) && (
              <button type="button" className="linklike" title="What this stop did, and its settings" onClick={() => f.press(STOP_OUTPUT)}>
                Open <Icon name="external" size={12} />
              </button>
            )}
          </p>
        ),
      }
    : null;
  const folds = [...(saidFold ? [saidFold] : []), ...(tucked || asksHere ? allFolds.filter((x) => x.id !== "details") : allFolds)];
  const detailsFold = tucked ? allFolds.find((x) => x.id === "details") || null : null;
  const [more, setMore] = useState(false);
  useEffect(() => setMore(false), [card.key]);
  // A question is answered here, whole; a dialog MindFlock could not read
  // shows the session's own terminal here (never "go to the session").
  const [gaveUp, setGaveUp] = useState(false);
  useEffect(() => setGaveUp(false), [card.key]);
  const here = presence === "up" && !!card.title && !card.title.includes("::") && !card.device;
  // The one answer block (w138): every answer the terminal offers, with
  // what each allows, the command or the change, and what it said before.
  const block = !gaveUp && !f.steering && !f.confirming ? answerShown(card, face) : null;
  const inst = p.instances?.find((i) => i.title === card.title);
  const task = String(inst?.task || inst?.task_headline || "").trim();
  const inlineQ = here && card.kind === "choice" && !gaveUp;
  const liveTerm = here && (!!card.unread || (card.kind === "choice" && gaveUp));
  const moreOpen = more || f.details || !!file;
  const isOpen = (id: string) => f.details || fold === id;
  // Its exact text on screen is the reading a key then may answer
  // (lib/approvalRead).
  const textOpen = !!card.served?.trust && folds.some((x) => x.id === "text" && isOpen(x.id));
  useEffect(() => {
    if (textOpen) markRead(card.key);
  }, [textOpen, card.key]);
  // A budget's Yes ▾ (its other raises): beside the Yes, not in ⋯ too.
  const yesMore = yesMenu(card, face);
  const moreItems = face.extras.filter((b) => !yesMore.includes(b));

  const button = (b: FaceButton, yes: boolean) => (
    <button
      type="button"
      className={
        !yes
          ? btnClass("secondary") + " dc-btn dc-no"
          : isAnyway(b) || b.careful
            ? btnClass("secondary") + " dc-btn dc-yes dc-approve dc-yes-anyway"
            : primary
              ? btnClass("primary") + " dc-btn dc-yes dc-approve"
              : btnClass("secondary") + " dc-btn dc-yes dc-approve dc-yes-outline"
      }
      disabled={!!b.off}
      aria-disabled={b.off ? true : undefined}
      title={b.off || b.effect}
      data-key={b.key || undefined}
      onClick={() => f.press(b)}
    >
      <span className="dc-btn-top">
        <Icon name={yes ? (b.outward ? "push" : "check") : b.note ? "send-back" : "x"} size={14} className="dc-btn-icon" />
        <span className="dc-btn-label">{b.label}</span>
        {b.key ? <kbd>{b.key}</kbd> : yes && b.careful ? <span className="dc-btn-click">{NO_KEY}</span> : yes && b.outward ? <kbd>{SHIFT_Y}</kbd> : null}
      </span>
      <span className="dc-btn-effect">{b.off || b.effect}</span>
    </button>
  );

  return (
    <article
      className={"dc-card" + (p.exit ? " dc-exit-" + p.exit : "") + (shaking ? " dc-shake" : "")}
      data-kind={card.kind}
      data-tone={face.tone}
      data-presence={presence}
      data-key={card.key}
      data-size="full"
      data-focus-home=""
      tabIndex={p.keys === false ? undefined : -1}
      onKeyDown={onKey}
      // A click on the card is going to it on purpose (lib/approvalRead).
      onPointerDown={card.served?.trust ? () => markRead(card.key) : undefined}
      aria-label={(card.title ? windowName(card.title) + ": " : "") + face.headline}
    >
      <header className="dc-head-row">
        <HeadMark card={card} agent={agent} />
        <button type="button" className="dc-session" title={card.title ? "Open " + windowName(card.title) + " (O)" : ""} onClick={p.onOpen} disabled={(!card.title && !card.todo) || presence === "gone"}>
          {whoWords(card)}
        </button>
        {ago && (
          <span className="dc-ago" title={card.since ? new Date(card.since * 1000).toLocaleString() : ""}>
            · {ago}
          </span>
        )}
        {lead && <span className="dc-ago">· {inTeamWords(windowName(lead))}</span>}
        <span className="dc-sp" />
        <MoreButton items={moreItems} onPress={f.press} who={whoWords(card)} />
      </header>

      {p.returned && (
        <p className="dc-returned" role="alert">
          <b>Not sent.</b> {p.returned}
        </p>
      )}
      {presence !== "up" && card.kind !== "agent_stopped" && <PresenceBanner card={card} />}

      {face.project && !(card.served?.finishLine && !projectWords(face.project).point) && <ProjectLineBox project={face.project} />}
      {!face.project && face.offer && <OfferLine key={face.offer.offer_id} offer={face.offer} />}
      <h2 className="dc-want">{block ? headWords(face.headline, block) : face.headline}</h2>
      {face.story && (
        <p className="dc-story" data-from={face.storyFrom || undefined}>
          {face.story}
        </p>
      )}
      {!block && question && question !== face.headline && <p className="dc-question">{question}</p>}
      {card.failure ? (
        // A run that started by itself: MindFlock's words, not the agent's —
        // why, the stop, when, the fix and what trying again does.
        <FailureFacts failure={faceFailure(card, face)} />
      ) : (
        !face.story && card.reason && card.reason !== face.headline && card.reason !== face.lookAt?.text && card.kind !== "question" && (
          <p className="dc-reason">{card.group ? namesLine(card.group.titles.map((t) => windowName(t))) : card.reason}</p>
        )
      )}

      {card.kind === "plan_prompt" && !block?.what.plan && <PlanBlock plan={card.prep.agentPlan} onOpen={presence !== "gone" ? p.onOpen : undefined} />}

      {face.lookAt && !block && !saidTucked && (
        <div className={"dc-look" + (face.lookAt.code ? " dc-look-code" : "")}>
          <Icon name="k-review" size={16} className="dc-eye" />
          {lookLabel(face.lookAt) && <span className="dc-look-label">{lookLabel(face.lookAt)}</span>}
          {face.lookAt.code ? <CommandBlock command={face.lookAt.text} /> : <span className="dc-look-text">{face.lookAt.text}</span>}
          {stopOutput(card) ? (
            // A failed stop: Open shows that stop's output, not the
            // session's diff (judge 2, D9).
            <button type="button" className="dc-look-open linklike" title="What this stop did, and its settings" onClick={() => f.press(STOP_OUTPUT)}>
              Open <Icon name="external" size={12} />
            </button>
          ) : (
            card.hasDiff &&
            !face.lookAt.code && (
              <button type="button" className="dc-look-open linklike" onClick={() => f.press(DIFF_PRESS)}>
                Open <Icon name="external" size={12} />
              </button>
            )
          )}
        </div>
      )}

      {face.review && tucked ? (
        <>
          {uncheckedLine(face.review) && <p className="dc-unchecked">{uncheckedLine(face.review)}</p>}
          <button
            type="button"
            className={"dc-fold dc-more-fold" + (moreOpen ? " is-open" : "")}
            aria-expanded={moreOpen}
            onClick={() => {
              if (moreOpen) {
                setMore(false);
                setFile("");
              } else setMore(true);
            }}
          >
            <span className="dc-fold-mark">
              <Icon name="chev-r" size={12} />
            </span>
            Details
            {reviewLine(face.review) && <span className="dc-fold-counts">{reviewLine(face.review)}</span>}
          </button>
          {moreOpen && (
            <div className="dc-more-body">
              <ReviewBlock review={face.review} title={card.title} open={file} onOpen={setFile} />
              {/* How far Yes goes: the Yes says it; changing it is here, with
                  the files (w152). */}
              {face.yes && !f.steering && !f.confirming && <FarChip review={face.review} cardId={face.servedId || ""} onError={setSaid} />}
              {detailsFold?.body && <div className="dc-fold-body" data-fold="details">{detailsFold.body}</div>}
            </div>
          )}
        </>
      ) : (
        face.review && <ReviewBlock review={face.review} title={card.title} open={file} onOpen={setFile} />
      )}
      {card.served?.liveCheck && <LiveCheckBlock facts={card.served.liveCheck} />}
      {card.served?.finishLine && <FinishLineList fl={card.served.finishLine} />}

      <div className="dc-folds" role="group" aria-label="More about it">
        {folds.map((x) => (
          <button key={x.id} type="button" className={"dc-fold" + (isOpen(x.id) ? " is-open" : "")} aria-expanded={isOpen(x.id)} onClick={() => setFold((v) => (v === x.id ? "" : x.id))}>
            <span className="dc-fold-mark">
              <Icon name="chev-r" size={12} />
            </span>
            {x.title}
            {x.counts && <span className="dc-fold-counts">{x.counts}</span>}
          </button>
        ))}
      </div>
      {folds
        .filter((x) => isOpen(x.id))
        .map((x) => (
          <div key={x.id} className="dc-fold-body" data-fold={x.id}>
            {f.details && <div className="dc-label">{x.title}</div>}
            {x.body}
          </div>
        ))}

      {(said || p.line) && (
        <p className="dc-said" role="status">
          {said || p.line}
        </p>
      )}
      {f.prodForm && card.served?.production && face.yes ? (
        <ProductionForm
          slug={card.served.production.slug}
          project={card.served.production.project}
          suggest={card.served.production.suggest}
          onCancel={f.closeProdForm}
          onSave={(a) => {
            const yes = face.yes!;
            f.closeProdForm();
            p.onPress({ ...yes, run: { do: "op", op: { op: "extra", act: "production", id: card.served!.id, slug: a.slug, kind: "runs", answer: a } } });
          }}
        />
      ) : card.served?.production && !f.steering && !f.confirming ? (
        <ProductionChoices card={card} face={face} press={f.press} />
      ) : f.steering ? (
        <CardNote card={card} f={f} compact={false} />
      ) : f.confirming ? (
        <ConfirmStep f={f} compact={false} />
      ) : block ? (
        <AnswerBlock title={card.title} model={block} cardKey={card.key} active={p.keys !== false} task={task} headline={face.headline} said={face.story} />
      ) : liveTerm ? (
        <LiveTerm title={card.title} />
      ) : inlineQ ? (
        <QuestionBlock title={card.title} cardKey={card.key} active={p.keys !== false} onUnread={() => setGaveUp(true)} />
      ) : face.rows.length > 0 ? (
        <div className="dc-rows" role="group" aria-label="Its answers">
          {face.rows.map((r, i) => (
            <button key={r.key} type="button" className={"dc-row" + (i === 0 ? " dc-row-first" : "")} title={r.desc || r.label} data-key={r.key} onClick={() => f.press(r)}>
              <kbd>{r.key}</kbd>
              <span className="dc-row-text">
                <span className="dc-row-label">{r.label}</span>
                {r.desc && <span className="dc-row-desc">{r.desc}</span>}
              </span>
            </button>
          ))}
          {/* "Choose…" (Enter): the pop-up with every answer, over the
              stack; "More…" when some answers are not listed here. */}
          <button type="button" className="dc-row dc-row-more" data-key="Enter" onClick={() => f.press(CHOOSE_PRESS)}>
            <kbd>↵</kbd>
            <span className="dc-row-text">
              <span className="dc-row-label">{face.more ? "More…" : CHOOSE_PRESS.label}</span>
              <span className="dc-row-desc">{CHOOSE_PRESS.effect}</span>
            </span>
          </button>
        </div>
      ) : (
        <>
          {/* A failed stop's Run it again, Skip and Edit: a small row of their
              own above the pair, so No and Yes sit side by side at the same
              size as on every other card (judge 5 daily 6). */}
          {face.quiet.length > 0 && (
            <div className="dc-quiet-row">
              {face.quiet.map((b, i) => (
                <button key={i} type="button" className={btnClass("ghost") + " dc-quiet"} disabled={!!b.off} title={b.effect} data-key={b.key || undefined} onClick={() => f.press(b)}>
                  {b.label}
                  {b.key && <kbd>{b.key}</kbd>}
                </button>
              ))}
            </div>
          )}
          <div className="dc-actions">
            {face.no && button(face.no, false)}
            {face.yes && button(face.yes, true)}
            {face.yes && yesMore.length > 0 && <MoreButton items={yesMore} onPress={f.press} who={whoWords(card)} yes />}
          </div>
        </>
      )}
      {face.review && !tucked && face.yes && !f.steering && !f.confirming && <FarChip review={face.review} cardId={face.servedId || ""} onError={setSaid} />}
      {face.alt && !f.steering && !f.confirming && (
        <p className="dc-alt">
          <button type="button" className="linklike" title={face.alt.effect} onClick={() => f.press(face.alt!)}>
            Or: {face.alt.label}
          </button>
          <span className="dc-alt-effect">{face.alt.effect}</span>
        </p>
      )}
      {face.ifNoAnswer && <IfNoAnswer text={ifNoWords(face.ifNoAnswer, face.project)} />}
    </article>
  );
}

/** The project the card's session serves, first on the card, in one quiet
 * line (w152): its name and which point of the finish line the answer
 * moves. What waits behind it is said in "If you don't answer" (ifNoWords).
 * The line opens the project. */
export function ProjectLineBox({ project }: { project: ProjectLine }) {
  const w = projectWords(project);
  return (
    <a className="dc-project" href={"#projects/" + encodeURIComponent(project.id)} title={"Open " + w.name}>
      <Icon name="route" size={12} className="dc-project-icon" />
      <span className="dc-project-text">
        <b>{w.name}</b>
        {w.point && <> · {w.point}</>}
      </span>
    </a>
  );
}

/** Make the offered group a project (yes), or say it is not one: then it is
 * never offered again (backend core.projects). */
export async function answerOffer(offer: ProjectOffer, yes: boolean): Promise<void> {
  if (yes) await makeFromOffer(offer.offer_id);
  else await notOne(offer.offer_id);
}

/** A session's first card offers its group as a project once, in one quiet
 * line where the project line goes (w152): New project: <name>? · Make it ·
 * No. Either answer takes the line away; the card stays. */
export function OfferLine({ offer }: { offer: ProjectOffer }) {
  const [gone, setGone] = useState(false);
  const [busy, setBusy] = useState(false);
  if (gone) return null;
  const go = async (yes: boolean) => {
    setBusy(true);
    try {
      await answerOffer(offer, yes);
      setGone(true);
      if (yes) toast("Made the project " + offer.name);
    } catch (e) {
      toast("Not sent: " + (e instanceof Error ? e.message : String(e)), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <p className="dc-offer">
      <Icon name="route" size={12} className="dc-project-icon" />
      <span className="dc-offer-text">
        New project: <b>{offer.name}</b>?
      </span>
      <button type="button" className={btnClass("quiet", "sm")} disabled={busy} title={"Keeps these sessions together as the project " + offer.name} onClick={() => void go(true)}>
        Make it
      </button>
      <button type="button" className={btnClass("quiet", "sm")} disabled={busy} title="Not a project: it is not offered again" onClick={() => void go(false)}>
        No
      </button>
    </p>
  );
}

/** What happens if nobody answers, in one quiet line, last on the card. */
export function IfNoAnswer({ text }: { text: string }) {
  return (
    <p className="dc-if-no">
      <Icon name="pause" size={12} className="dc-if-no-icon" />
      <span>
        <b>If you don't answer:</b> {text}
      </span>
    </p>
  );
}

/** "Where does it run?": its three answers side by side, each with what it
 * does under it: It runs here... (Y, opens the form), Nothing to deploy (N)
 * and Not now. */
function ProductionChoices({ card, face, press }: { card: Card; face: CardFace; press(b: FaceButton): void }) {
  const later = face.extras.find((b) => b.label === card.extras?.[0]?.label);
  const one = (b: FaceButton | null | undefined, tier: "primary" | "secondary" | "ghost", icon: "check" | "x" | "schedule") =>
    b && (
      <button type="button" className={btnClass(tier) + " dc-btn"} title={b.effect} data-key={b.key || undefined} onClick={() => press(b)}>
        <span className="dc-btn-top">
          <Icon name={icon} size={14} className="dc-btn-icon" />
          <span className="dc-btn-label">{b.label}</span>
          {b.key && <kbd>{b.key}</kbd>}
        </span>
        <span className="dc-btn-effect">{b.effect}</span>
      </button>
    );
  return (
    <div className="dc-actions wc-choices" role="group" aria-label={"Answers about " + (card.served?.production?.project || "this project")}>
      {one(later, "ghost", "schedule")}
      {one(face.no, "secondary", "x")}
      {one(face.yes, "primary", "check")}
    </div>
  );
}

/** The compact card: two lines for a tile, the route line, Routes › Running
 * and phone lists (SPEC §6.7). */
function CompactCard(p: DecisionCardProps) {
  const { card, face } = p;
  const primary = p.primary !== false;
  const f = useOwnForms(p, true);
  const [said, setSaid] = useState("");
  const onKey = useCardKeys(p, f, setSaid);
  useEffect(() => setSaid(""), [card.key]);
  const presence = card.presence || "up";
  const who = whoWords(card);
  // A plan: its first line, and the plan itself one click away.
  const [planOpen, setPlanOpen] = useState(false);
  useEffect(() => setPlanOpen(false), [card.key]);
  // Code MindFlock held back: its exact text one click away, whole, in a box
  // that scrolls (a tile is narrow). Opening it is reading it
  // (lib/approvalRead).
  const exact = card.served?.trust ? (card.served.folds || []).find((x) => x.exact) || null : null;
  const [textOpen, setTextOpen] = useState(false);
  useEffect(() => setTextOpen(false), [card.key]);
  useEffect(() => {
    if (textOpen) markRead(card.key);
  }, [textOpen, card.key]);
  const planLine = card.kind === "plan_prompt" ? planFirstLine(card.prep.agentPlan) : "";
  // A tile is narrow: the plan's name first, not "Wants to start on this
  // plan: …" cut right before it (newcomer judge 8, finding 10).
  const planName = card.kind === "plan_prompt" ? (card.prep.agentPlan?.title || "").trim() : "";
  const headline = planName ? "Plan: " + planName : face.headline;
  const look = face.lookAt ? lookLine(face.lookAt) : planLine ? "Plan: " + planLine : card.reason && card.reason !== face.headline ? card.reason : "";
  // Everything that is not the two answers: the quiet buttons first (a
  // failed stop's Run it again, Skip this stop), then the extras.
  const more = face.quiet.concat(face.extras);
  const yes = face.yes;
  const no = face.no;
  const ago = p.head ? agoWords(card.since, p.now ?? Date.now()) : "";
  // An ask in a tile: the one answer block's slim line — the numbered
  // answers as buttons, no second copy of what its terminal shows.
  const block = !f.steering && !f.confirming ? answerShown(card, face, true) : null;
  if (block)
    return (
      <div className="dcc-box dcc-box-answer" data-size="compact" data-key={card.key} data-kind={card.kind}>
        <AnswerBlock title={card.title} model={block} cardKey={card.key} size="slim" />
      </div>
    );

  return (
    <div className="dcc-box" data-size="compact">
      <article
        className="dcc"
        data-kind={card.kind}
        data-tone={face.tone}
        data-presence={presence}
        data-key={card.key}
        data-open={f.steering || f.confirming ? "true" : undefined}
        tabIndex={p.keys === false ? undefined : 0}
        onKeyDown={onKey}
        onPointerDown={card.served?.trust ? () => markRead(card.key) : undefined}
        aria-label={(card.title ? windowName(card.title) + ": " : "") + face.headline}
      >
        {p.head && (
          <header className="dc-head-row dcc-head">
            <HeadMark card={card} agent={cardAgent(card, p.instances)} />
            <button type="button" className="dc-session" title={card.title ? "Open " + windowName(card.title) + " (O)" : ""} onClick={p.onOpen} disabled={(!card.title && !card.todo) || presence === "gone"}>
              {who}
            </button>
            {ago && <span className="dc-ago">· {ago}</span>}
            {leadOf(card, p.instances) && <span className="dc-ago">· {inTeamWords(windowName(leadOf(card, p.instances)))}</span>}
          </header>
        )}
        <span className="dcc-glyph" data-tone={face.tone}>
          <DecisionIcon kind={card.kind} todo={!!card.todo} size={16} />
        </span>
        <span className="dcc-hl" title={face.headline}>
          {headline}
        </span>
        <span className="dcc-more">
          <MoreButton items={more} onPress={f.press} who={who} />
        </span>
        {look && !(card.kind === "plan_prompt") && !exact && (
          <span className="dcc-look" title={look}>
            {look}
          </span>
        )}
        {exact && (
          <span className="dcc-look dcc-look-exact">
            {look && (
              <span className="dcc-look-text" title={look}>
                {look}
              </span>
            )}
            <button type="button" className="dcc-plan-toggle linklike" aria-expanded={textOpen} onClick={() => setTextOpen((v) => !v)}>
              <Icon name={textOpen ? "chev-d" : "chev-r"} size={12} /> {exact.title}
            </button>
          </span>
        )}
        {exact && textOpen && (
          <pre className="dc-exact dcc-exact" tabIndex={0} aria-label={exact.title}>
            {exact.body}
          </pre>
        )}
        {card.kind === "plan_prompt" && (
          <button type="button" className="dcc-look dcc-plan-toggle linklike" aria-expanded={planOpen} title={look || "Read the plan"} onClick={() => setPlanOpen((v) => !v)}>
            <Icon name={planOpen ? "chev-d" : "chev-r"} size={12} /> {planOpen ? "Hide the plan" : look && !planName ? "Read the plan · " + planLine : "Read the plan"}
          </button>
        )}
        {yes && !face.rows.length && (
          <span className="dcc-eff" aria-hidden="true">
            {yes.label.replace(/…$/, "")} → {yes.effect}
            {face.review?.far_rule ? " · " + face.review.far_rule : ""}
          </span>
        )}
        {f.steering ? (
          <CardNote card={card} f={f} compact />
        ) : f.confirming ? (
          <ConfirmStep f={f} compact />
        ) : (
          <span className="dcc-acts">
            {face.rows.length > 0 ? (
              <button type="button" className={(primary ? btnClass("primary", "sm") : btnClass("secondary", "sm") + " dc-yes-outline") + " dcc-yes"} title={face.rows.map((r) => r.key + " " + r.label).join(" · ")} onClick={() => f.press(CHOOSE_PRESS)}>
                {CHOOSE_PRESS.label}
              </button>
            ) : (
              <>
                {no && (
                  <button type="button" className={btnClass("secondary", "sm") + " dcc-no"} disabled={!!no.off} title={no.off || no.effect} data-key={no.key || undefined} onClick={() => f.press(no)}>
                    {no.label}
                    {no.note && <Icon name="edit" size={12} />}
                  </button>
                )}
                {yes && (
                  <button
                    type="button"
                    className={
                      isAnyway(yes) || yes.careful
                        ? btnClass("secondary", "sm") + " dcc-yes dc-yes-anyway"
                        : primary
                          ? btnClass("primary", "sm") + " dcc-yes"
                          : btnClass("secondary", "sm") + " dcc-yes dc-yes-outline"
                    }
                    disabled={!!yes.off}
                    title={yes.off || yes.label.replace(/…$/, "") + " → " + yes.effect + (yes.careful ? ". No key: click it" : yes.outward ? ". Plain Y is off: Shift+Y or click it" : "")}
                    data-key={yes.key || undefined}
                    data-outward={yes.outward ? "true" : undefined}
                    onClick={() => f.press(yes)}
                  >
                    {yes.label}
                  </button>
                )}
              </>
            )}
          </span>
        )}
        {planOpen && card.kind === "plan_prompt" && (
          <div className="dcc-plan">
            <PlanBlock plan={card.prep.agentPlan} size="corner" onOpen={presence !== "gone" ? p.onOpen : undefined} />
          </div>
        )}
        {(said || p.returned) && (
          <span className="dcc-said" role={p.returned ? "alert" : "status"}>
            {p.returned ? "Not sent. " + p.returned : said}
          </span>
        )}
      </article>
    </div>
  );
}

/** The page a press opens here (an extra `go`), or "" for any other. */
export function goOf(b: FaceButton | FaceRow): string {
  const op = b.run.do === "op" ? (b.run.op as { op?: string; act?: string; hash?: string }) : null;
  return op && op.op === "extra" && op.act === "go" ? String(op.hash || "") : "";
}

/** A finish_line card's points, numbered, each with what proves it (w152). */
export function FinishLineList({ fl }: { fl: FinishLine }) {
  return (
    <ol className="dc-finish">
      {fl.statements.map((s) => (
        <li key={s.id} value={s.n}>
          {s.text}
          {s.proof.length > 0 && <span className="dc-finish-proof">Proof: {proofWords(s.proof)}</span>}
        </li>
      ))}
    </ol>
  );
}

/** The words a press copies here (an extra `copy`: a failed queued start's
 * request), or null for a press that is an answer. */
export function copyOf(b: FaceButton | FaceRow): string | null {
  const op = b.run.do === "op" ? (b.run.op as { op?: string; act?: string; text?: string }) : null;
  return op && op.op === "extra" && op.act === "copy" ? String(op.text || "") : null;
}

/** The folds of a full card, in the contract's order: What it did (✓/✗
 * counts), Files (n · +/−), How to check, The plan, Details. Empty ones are
 * left out; Details is always there but on a served copy (kind "ask"). */
function cardFolds(card: Card, face: CardFace): Fold[] {
  const checks = card.prep.checks || [];
  const pass = checks.filter((c) => c.result === "pass").length;
  const fail = checks.filter((c) => c.result === "fail").length;
  const d = card.prep.diff;
  const folds: Fold[] = [];
  if (checks.length || (card.prep.claims || []).length)
    folds.push({
      id: "did",
      title: "What it did",
      counts: checks.length ? (
        <>
          {pass > 0 && (
            <span className="dc-fold-ok">
              {pass}
              <Icon name="check" size={12} label="passed" />
            </span>
          )}
          {fail > 0 && (
            <span className="dc-fold-bad">
              {fail}
              <Icon name="st-failed" size={12} label="failed" />
            </span>
          )}
        </>
      ) : undefined,
      body: checks.length ? (
        <ul className="dc-checks" aria-label="What it says it did">
          {checks.map((c, i) => (
            <li key={i} data-result={c.result}>
              <CheckMark result={c.result} />
              <span>{c.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <ul className="dc-claims">
          {(card.prep.claims || []).map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      ),
    });
  if (d)
    folds.push({
      id: "files",
      title: "Files",
      counts: (
        <>
          {d.files} · <span className="dc-add">+{d.add}</span> <span className="dc-del">−{d.del}</span>
        </>
      ),
      body: <DiffSummary card={card} />,
    });
  if (card.prep.steps && card.prep.steps.length > 0)
    folds.push({
      id: "check",
      title: "How to check",
      body: (
        <ol className="dc-steps">
          {card.prep.steps.map((s, i) => (
            <li key={i}>
              {s.text}
              {s.expect && <span className="dc-muted"> — expect: {s.expect}</span>}
            </li>
          ))}
        </ol>
      ),
    });
  // A ship held before its commit: its message, with a pencil [Q11].
  if (card.kind === "ship" && card.prep.editMessage)
    folds.push({ id: "message", title: "The message", body: <ShipMessage card={card} /> });
  if (card.prep.plan && card.prep.plan.length > 0)
    folds.push({
      id: "plan",
      title: "The plan",
      body: (
        <ol className="dc-plan">
          {card.prep.plan.slice(0, 12).map((x, i) => (
            <li key={i}>
              <span className="dc-plan-n">{i + 1}</span>
              <span>
                {x.title}
                {x.paths.length > 0 && <span className="dc-muted"> — {x.paths.slice(0, 3).join(", ")}</span>}
              </span>
            </li>
          ))}
        </ol>
      ),
    });
  // The server's own folds (a card about held-back code: "What would run",
  // the exact text, whole, in a box that scrolls; its Details). Text only:
  // the server escaped its control characters, and nothing here reads it as
  // markup.
  for (const sf of card.served?.folds || [])
    folds.push({
      id: sf.id,
      title: sf.title,
      body: sf.exact ? (
        <pre className="dc-exact" tabIndex={0} aria-label={sf.title}>
          {sf.body}
        </pre>
      ) : (
        <p className="dc-fold-text">{sf.body}</p>
      ),
    });
  // A served card drawn from its copy has no details of its own: the fold
  // would only say its two buttons again.
  if (card.kind !== "ask") folds.push({ id: "details", title: "Details", body: <CardDetails card={card} face={face} /> });
  return folds;
}

const REVIVE_VERB: Record<string, string> = { Restart: "restarts", Resume: "resumes", Start: "starts", Reopen: "reopens", Wake: "wakes" };

/** What a card says when its session isn't up, and the way on. */
function PresenceBanner({ card }: { card: Card }) {
  const name = card.title ? windowName(card.title) : "";
  const presence = card.presence || "up";
  const verb = card.where?.revive || "Restart";
  if (presence === "down" || presence === "closed") {
    return (
      <p className="dc-banner" data-presence={presence}>
        <b>
          {name} {presence === "closed" ? "was closed" : "is " + (card.where?.state || "offline")}.
        </b>{" "}
        A note {REVIVE_VERB[verb] || "restarts"} it and goes in when it's ready.
      </p>
    );
  }
  if (presence === "away") {
    const dev = card.device || "the other computer";
    return (
      <p className="dc-banner" data-presence="away">
        <b>{dev} isn't answering.</b>{" "}
        <a href={devicePageUrl(dev)} target="_blank" rel="noreferrer">
          Open it on {dev}
        </a>{" "}
        to answer it there.
      </p>
    );
  }
  return (
    <p className="dc-banner" data-presence="gone">
      <b>
        {name} is gone{card.where?.state === "deleted" ? " — it was deleted" : card.where?.state === "its folder is gone" ? " — its folder was deleted" : ""}.
      </b>
    </p>
  );
}

/** Another device's MindFlock, at the port every install serves on. */
function devicePageUrl(device: string): string {
  return "http://" + encodeURIComponent(device) + ":8765/#decisions";
}

/** The command it wants to run, its pieces told apart by weight and tone
 * (Decisions.css): the program, flags, strings, operators. The text is the
 * command exactly (copy gets what runs). */
function CommandBlock({ command }: { command: string }) {
  const toks = useMemo(() => shellTokens(command), [command]);
  return (
    <pre className="dc-command" title="The command it wants to run">
      <span className="dc-prompt" aria-hidden="true">
        $
      </span>
      <code>
        {toks.map((t, i) =>
          t.k === "space" || t.k === "text" ? (
            t.t
          ) : (
            <span key={i} className={"sh-" + t.k}>
              {t.t}
            </span>
          )
        )}
      </code>
    </pre>
  );
}

/** A claim's mark: ✓ passed, ✕ failed, a dot when nothing checked it yet. */
function CheckMark({ result }: { result: "pass" | "fail" | "none" }) {
  return (
    <span className="dc-checkmark" data-result={result}>
      <Icon name={result === "pass" ? "check" : result === "fail" ? "x" : "dot"} size={16} label={result === "pass" ? "Checked" : result === "fail" ? "Failed" : "Not checked yet"} />
    </span>
  );
}

/** The changed files of the top card's session, read once per session and
 * diff size (GET /diff, the Details' own read): the most changed first. */
const FILES_CACHE = new Map<string, Array<{ path: string; add: number; del: number }>>();
/** File lists kept for cards on screen and lately seen. */
export const FILES_CACHE_MAX = 64;
function useTopFiles(card: Card) {
  const d = card.prep.diff;
  const key = card.hasDiff && d && card.presence !== "gone" ? card.title + "@" + d.files + ":" + d.add + ":" + d.del : "";
  const [files, setFiles] = useState(() => (key ? FILES_CACHE.get(key) || null : null));
  useEffect(() => {
    if (!key) return;
    if (FILES_CACHE.has(key)) return setFiles(FILES_CACHE.get(key)!);
    let live = true;
    api<{ content?: string }>("/api/instances/" + encodeURIComponent(card.title) + "/diff").then(
      (r) => {
        const f = diffFiles(String(r?.content || ""));
        setCapped(FILES_CACHE, key, f, FILES_CACHE_MAX);
        if (live) setFiles(f);
      },
      () => undefined
    );
    return () => {
      live = false;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return files;
}

/** "3 files +120 −8" with a green/red bar, and the files it touched most. */
function DiffSummary({ card }: { card: Card }) {
  const d = card.prep.diff!;
  const files = useTopFiles(card);
  const total = d.add + d.del;
  const addPct = total ? Math.max(d.add ? 4 : 0, Math.round((100 * d.add) / total)) : 0;
  return (
    <div className="dc-diffsum">
      <div className="dc-diffline">
        <span className="dc-label">Changes</span>
        <span className="dc-diffbar" aria-hidden="true">
          <span className="dc-diffbar-add" style={{ width: addPct + "%" }} />
          <span className="dc-diffbar-del" style={{ width: (total ? 100 - addPct : 0) + "%" }} />
        </span>
        <span className="dc-diffwords" title={diffWords(d)}>
          {d.files} {d.files === 1 ? "file" : "files"} <span className="dc-add">+{d.add}</span> <span className="dc-del">−{d.del}</span>
        </span>
      </div>
      {files && files.length > 0 && (
        <ul className="dc-files">
          {files.slice(0, 3).map((f) => (
            <li key={f.path}>
              <code title={f.path}>{f.path}</code>
              <span className="dc-add">+{f.add}</span>
              <span className="dc-del">−{f.del}</span>
            </li>
          ))}
          {files.length > 3 && <li className="dc-muted">and {files.length - 3} more</li>}
        </ul>
      )}
    </div>
  );
}

/** The buttons a card draws, as Details lists them: each under its own
 * words, with the line that says what it does — the very face the buttons
 * are drawn from (lib/cardFace), never a second reading of the card (judge
 * 3, D1: Details said "Approve: Marks it reviewed — nothing ships" under a
 * Yes that pushed and opened a PR). Rows of a choice, then No, then Yes,
 * then the quiet buttons and the "Or:" line, in the order they are drawn.
 * Pure. */
/** The answer block a card draws (w138), or null: an ask whose session is
 * here and up, with the server's model. A tile draws no question in words
 * (its terminal takes the words). Pure. */
export function answerShown(card: Pick<Card, "presence" | "title" | "device">, face: Pick<CardFace, "answer">, compact = false): AnswerModel | null {
  const here = (card.presence || "up") === "up" && !!card.title && !card.title.includes("::") && !card.device;
  const m = face.answer;
  if (!here || !m || m.shape === "unread" || (compact && m.shape === "text")) return null;
  return m;
}

export function detailButtons(face: CardFace, block: AnswerModel | null = null): Array<{ label: string; effect: string }> {
  const out: Array<{ label: string; effect: string }> = [];
  const add = (label: string, effect: string) => label && out.push({ label, effect });
  if (block) for (const a of block.answers) add(a.n + ". " + a.label, a.says);
  else if (face.rows.length) for (const r of face.rows) add(r.label, r.desc);
  else {
    for (const b of face.quiet) add(b.label, b.effect);
    if (face.no) add(face.no.label, face.no.off || face.no.effect);
    if (face.yes) add(face.yes.label, face.yes.off || face.yes.effect);
  }
  if (face.alt) add("Or: " + face.alt.label, face.alt.effect);
  return out;
}

/** One tap below: the whole question, the steps to try, the diff. */
function CardDetails({ card, face }: { card: Card; face: CardFace }) {
  const [diff, setDiff] = useState<{ text: string; error: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const loadDiff = () => {
    setLoading(true);
    api<{ content?: string; error?: string | null }>("/api/instances/" + encodeURIComponent(card.title) + "/diff")
      .then(
        (r) => setDiff({ text: String(r?.content || ""), error: String(r?.error || "") }),
        (e) => setDiff({ text: "", error: String((e as Error)?.message || e) })
      )
      .finally(() => setLoading(false));
  };
  const lines = diff?.text ? parseUnifiedDiff(diff.text).slice(0, 400) : [];
  return (
    <div className="dc-detail-body">
      {card.prep.question && card.kind !== "question" && <p className="dc-question">{card.prep.question}</p>}
      {card.prep.steps && card.prep.steps.length > 0 && (
        <>
          <div className="dc-label">What to try</div>
          <ol className="dc-steps">
            {card.prep.steps.map((s, i) => (
              <li key={i}>
                {s.text}
                {s.expect && <span className="dc-muted"> — expect: {s.expect}</span>}
              </li>
            ))}
          </ol>
        </>
      )}
      {card.prep.claims && card.prep.claims.length > 3 && (
        <ul className="dc-claims">
          {card.prep.claims.slice(3).map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      )}
      <dl className="dc-facts">
        <dt>Kind</dt>
        <dd>{KIND_WORDS[card.kind]}</dd>
        {card.title && (
          <>
            <dt>Session</dt>
            <dd>
              <code>{card.title}</code>
            </dd>
          </>
        )}
        {detailButtons(face, answerShown(card, face)).map((b, i) => (
          <div key={i} className="dc-fact-btn">
            <dt>{b.label}</dt>
            <dd>{b.effect || "—"}</dd>
          </div>
        ))}
      </dl>
      {card.hasDiff &&
        (diff ? (
          diff.error ? (
            <p className="dc-muted">Couldn't read the diff: {diff.error}</p>
          ) : lines.length ? (
            <pre className="dc-diff" aria-label="The diff">
              {lines.map((l, i) => (
                <div key={i} className={"dc-dl dc-dl-" + l.kind}>
                  {l.text || " "}
                </div>
              ))}
            </pre>
          ) : (
            <p className="dc-muted">No changes yet.</p>
          )
        ) : (
          <button type="button" className={btnClass("secondary", "sm") + " dc-diff-btn"} onClick={loadDiff} disabled={loading}>
            {loading ? "Reading the diff…" : "Show the diff"}
          </button>
        ))}
    </div>
  );
}

