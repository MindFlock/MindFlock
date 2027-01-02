/** Needs you — the stack (SPEC §6.4, T-034): everything across every
 * session that waits on you, one queue, one card, one count.
 * App renders this in the grid's place while `useUi.view === "decisions"`.
 *
 *   head    "Needs you 7" and its parts ("5 waiting · 2 to check"), then
 *           Keys ▾ — the one line of this card's keys
 *   queue   the column on the left (components/decisions/Queue): every card
 *           by group, oldest first, each with how long it has waited
 *   card    the card (components/decisions/DecisionCard), centred near the
 *           top, Not now and Next under it
 *
 * One at a time / All at once is the lower bar's middle (lib/deckMode): All
 * at once gives the queue the width with the same card on its right. Your
 * list (with Couldn't do and Left over as its tabs) and Your answers are the
 * view's other pages, reached from the lower bar's middle (never also from a
 * foot of the queue: nothing on screen twice).
 *
 * The queue takes the session sidebar's place (SPEC §5 "One content column":
 * one 264 px rail per view): App sets body.needs-you-rail while this view
 * shows on a wide window, and the sidebar comes back as it was on leaving.
 *
 *   Yes       Y · Enter (the filled button) · the button; → for one release
 *   No        N · the button (a No that sends work back asks why); ←
 *   Not now   J · ↓ — the next card; nothing is decided
 *   Back      K · ↑
 *   Undo      Z or Ctrl+Z — only what can really be taken back (lib/deckSend
 *             undoKind); with nothing to take back, Z says so and how
 *   E details · O open the session · D the diff · 1–9 a choice's answers
 *
 * A Yes that sends work out of this computer is never under Y or Enter
 * (lib/cardFace `outward`). A decision is SENT AT THE CLICK (lib/deckSend):
 * the card leaves at once and, if the server refuses, comes back with one
 * line saying why. What each card's buttons do is lib/decisions' table;
 * lib/decisionsRun carries it out through the existing helpers. */

import { ReportsLink } from "../reports/HowItsDoing";
import { IdeasSection } from "../work/IdeasTab";
import { YourAnswers } from "./History";
import { useServerAnswers } from "./AfterSteps";
import { NotDoneYet } from "./NotDone";
import { NOT_DONE, opensProductionForm, wantProductionForm } from "../../lib/workOpen";
import { GroupedList } from "./GroupedList";
import { keepsCard, overlapCards } from "./kinds/extra";
import { hasOwnLater, reconcileDeck, stillFresh } from "./kinds/served";
import { CHANGE_THIS, changeAt, changeLine } from "../../lib/changeAt";
import { openSettings } from "../../lib/openSettings";
import { groupNext, groupOfBand, nextAfterAnswer, noteAnswered, noteStepGoesOn, ownCardFor, refsOf, sameGroupQueue, serverCardFor, serverOrder, unnoteAnswered, useAnsweredCards, useOneCount, useOneList, type ServerCard } from "../../lib/oneList";
import { logAnswer, markUndone } from "../../lib/answerLog";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { Dialog } from "../../api/types";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { useFlights, useInstances, useTestPlans } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { useReviewQuery } from "../todo/review/data";
import {
  actionOf,
  cardFor,
  followStartKey,
  decisionCards,
  deckKey,
  deckOrder,
  offDeck,
  FAMILY_OF,
  FAMILY_WORDS,
  cardSubject,
  stackTally,
  type ClosedLite,
  type DecisionFamily,
  pickOption,
  titlesToRead,
  type DecisionCard,
  type DecisionOp,
  type DeckCommand,
} from "../../lib/decisions";
import { revivingLine, runDecision } from "../../lib/decisionsRun";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { openScheduledRun } from "../work/ScheduledTab";
import {
  NOT_SENT,
  NOTHING_TO_UNDO,
  tellItOpts,
  named,
  notSentToast,
  returnedLine,
  REVIVAL_FAILED_MS,
  REVIVAL_SAID_MS,
  revivalState,
  revivalWords,
  UNDO_MS,
  undoKind,
  withReturned,
  withoutReturned,
  type Returned,
  type Revival,
  type RevivalState,
} from "../../lib/deckSend";
import { errMsg } from "../../lib/format";
import { notYet } from "../../lib/askGuard";
import { READ_FIRST_LINE, wasRead } from "../../lib/approvalRead";
import { selectFlows } from "../../lib/askSelect";
import { aimedAt, stepGoesOn, CHANGED_EXACT, CHANGED_HEAD, CHANGED_LINE, changedUnder, decides, ENTER_SETTLE_MS, heldKey, holdTop, keepsNote, newAhead, newAheadWords, NOTE_KEPT, SEE_NEW, seenNow, nextShowing, NOTHING_SHOWN, pressedAt, pressVerdict, signChange, yields, type Held, type Showing } from "../../lib/deckHold";
import { useFromPaint, usePaintedKey } from "../../lib/fromPaint";
import { chainColor } from "../../lib/skyGraph";
import { DecisionIcon } from "./DecisionIcons";
import { AwayList, AwayStrip, setAwayFilter, useAway, useAwayFilter } from "./AwayStrip";
import { CHOOSE_PRESS, DecisionCard as DecisionCardFace, isAnyway } from "./DecisionCard";
import { inlineQuestionKey, inlineQuestionLive } from "./QuestionBlock";
import { digitOf } from "../../lib/answerBlock";
import { fetchDialog } from "../../lib/flockActions";
import { pushedDialog } from "../../lib/askPush";
import { cardFace, DECK_KEYS_HELP, keyHints, outwardKeyLine, shiftYes, type CardFace, type FaceButton, type FaceRow, type FaceRun } from "../../lib/cardFace";
import { serverKeysFor } from "../../lib/outwardKeys";
import { openAskFromStack, stackAsk } from "../../lib/ask";
import { askingOf } from "../../lib/ask";
import { isEditingTarget, overlayOpen } from "../../lib/keymap";
import { answerToastId } from "../../lib/answerToast";
import { openStop } from "../../lib/stopOpen";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { setView } from "../../lib/viewMode";
import { reducedMotion } from "../../lib/viewMode";
import { openSession } from "../outbox/WaitingRow";
import { fleetBucket, fleetCounts } from "../bars/items/fleet/fleetItemModel";
import { DialogTabs } from "../ui/DialogTabs";
import { HelpTip } from "../InfoTip";
import { AddDoor, focusAddBox, ListView, useListTabs, type TodoView } from "../todo/TodoDialog";
import { deckMode, subscribeDeckMode, type DeckMode } from "../../lib/deckMode";
import { inScope, scopeWords, startIndex, useScopedWaiting, useWaiting, type WaitScope } from "../../lib/waiting";
import { needYouWords, pinTodoAsPane, setNeedsYouPage, setStackPill, stackPill, YOUR_LIST } from "../../lib/todoHub";
import { DeviceFilter, deviceCounts, groupCounts, groupOf, partsWords, Queue, stackOrder, type Decided, type Group } from "./Queue";
import { DECISIONS_PICK_HELP, decisionsPick, doorStart, GONE_AFTER_MS, goneLine, setDecisionsPicker, type PickSources } from "../../lib/decisionsPick";
import { selectSession } from "../../lib/sessionActions";
import { useCouldntDo } from "../../lib/couldntDo";
import { useLeftovers } from "../tidy/useLeftovers";
import { extensionEnabled, hostVersion, subscribeHost } from "../../extensions/host";
import { TODO_EXT_ID } from "../../lib/todoExt";
import { viewPopoutSupported } from "../../lib/popout";
import { popOutView } from "../../lib/sessionActions";
import { viewTearProps } from "../grid/viewTear";
import type { ReactNode } from "react";
import { useCardWordSet } from "../../lib/cardWords";
import { btnClass } from "../ui/Button";
import "./Decisions.css";
import { Icon } from "../../icons";

export { UNDO_MS };

/** What → and ← say the first time in a visit: they still answer, for
 * this release only [OD-35]. */
export const ARROW_HINT = "→ and ← answer for this release only. Y is yes and N is no.";

/** The stack's keys that lib/decisions `deckKey` leaves alone: Enter (the
 * filled button), → (yes) and ← (no). Only with no modifier, not held
 * down, and only while the focus is on nothing in particular — the page, or
 * the view itself — never on a button, a tab, a menu or a box, whose own
 * Enter and arrows they are. Pure. */
export function stackKey(
  e: { key: string; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean; shiftKey?: boolean; repeat?: boolean },
  active: Element | null
): "enter" | "right" | "left" | null {
  if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat) return null;
  const k = e.key === "Enter" ? "enter" : e.key === "ArrowRight" ? "right" : e.key === "ArrowLeft" ? "left" : null;
  if (!k || !freeFocus(active)) return null;
  return k;
}

const CONTROL = 'button, a[href], input, textarea, select, summary, [contenteditable="true"], [role="button"], [role="tab"], [role="radio"], [role="menuitem"], [role="option"], [role="slider"], [role="textbox"], [role="combobox"], .xterm';

/** The focus is on the page or on the view, not on a control of its own. */
export function freeFocus(active: Element | null): boolean {
  if (!active || active.tagName === "BODY" || active.tagName === "HTML") return true;
  if (active.closest?.(CONTROL)) return false;
  return !!active.closest?.("#decisions-view");
}

/** How long a decided card stays out of the deck while the server catches
 * up; still there after that, it is still waiting and comes back. */
const DONE_HIDE_MS = 8_000;
/** How often the top card's prompt is read again (it may have changed). */
const DIALOG_REREAD_MS = 5000;
/** The card's flight off-screen (the answer is already on its way). */
const EXIT_MS = 140;

type Dir = "right" | "left" | "up" | "down";

/** A session coming back (the deck's line under the card: "Restarting
 * api…, your note goes in when it's ready"), and how it ended once it did
 * (lib/deckSend revivalState): "api started", or "Didn't start: … · Open".
 * Nothing says it is coming back after it stopped coming back. */
interface Reviving extends Revival {
  end?: RevivalState;
}

/** Cards taken away for good (a gone session's Dismiss), kept across
 * visits on this browser. */
const DISMISSED_KEY = "mf.decisions.dismissed";
function loadDismissed(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(DISMISSED_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(-200) : [];
  } catch {
    return [];
  }
}
function saveDismissed(keys: string[]) {
  try {
    localStorage.setItem(DISMISSED_KEY, JSON.stringify(keys.slice(-200)));
  } catch {
    /* private mode: for this visit only */
  }
}

/** The deck's data: the caches every needs-you surface reads, plus the
 * prompts of the sessions asking (read like the AnswerStrip reads them). */
function useDeckSources(gone: ReadonlySet<string>, dismissed: ReadonlySet<string>) {
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights();
  const { data: plans } = useTestPlans();
  const { data: reviews } = useReviewQuery();
  // Recently closed: the same key and fetch the sidebar reads, so a reopen
  // anywhere refreshes both. A card whose session is there comes back.
  const { data: closedRaw } = useQuery({
    queryKey: ["recently-closed"],
    queryFn: () => api<unknown[]>("/api/recently-closed"),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });
  const closed = useMemo(() => (Array.isArray(closedRaw) ? (closedRaw as ClosedLite[]) : null), [closedRaw]);
  const [dialogs, setDialogs] = useState<Record<string, { d: Dialog | null; at: number; sig: string }>>({});
  const base = useMemo(
    () => ({ instances: instances || [], waiting: outbox?.groups?.waiting, flights, testPlans: plans?.plans }),
    [instances, outbox, flights, plans]
  );
  const toRead = useMemo(() => titlesToRead(base), [base]);
  // Each asking session's identity — a new ask reads its prompt again.
  const sigs = useMemo(() => {
    const byTitle = new Map((instances || []).map((i) => [i.title, i]));
    return toRead.map((t) => {
      const a = askingOf(byTitle.get(t) || {});
      return [t, String(a?.ts || "") + ":" + String(a?.dialog_id || "") + ":" + String(a?.seq ?? "")] as const;
    });
  }, [toRead, instances]);
  const read = useCallback((title: string, sig: string) => {
    fetchDialog(title).then(
      (d) => setDialogs((m) => ({ ...m, [title]: { d, at: Date.now(), sig } })),
      () => setDialogs((m) => ({ ...m, [title]: { d: null, at: Date.now(), sig } }))
    );
  }, []);
  useEffect(() => {
    for (const [t, sig] of sigs) if (dialogs[t]?.sig !== sig) read(t, sig);
    // Only a changed ask reads again here; the top card re-reads on a timer.
  }, [sigs]); // eslint-disable-line react-hooks/exhaustive-deps
  // What each card is drawn from: the prompt as read, else the one the row
  // itself carried (the push) — so a new card has its question and its
  // buttons on its first paint, while the read confirms it behind.
  const known = useMemo(() => {
    const byTitle = new Map((instances || []).map((i) => [i.title, i]));
    const out: Record<string, { d: Dialog | null; at: number; sig: string }> = {};
    for (const [t, sig] of sigs) {
      if (dialogs[t]?.sig === sig) out[t] = dialogs[t];
      else {
        const pushed = pushedDialog(askingOf(byTitle.get(t) || {}));
        if (pushed) out[t] = { d: pushed, at: Date.now(), sig };
      }
    }
    return out;
  }, [sigs, dialogs, instances]);
  const shown = useMemo(() => {
    const out: Record<string, Dialog | null | undefined> = {};
    for (const [t] of sigs) out[t] = known[t] ? known[t].d : undefined;
    return out;
  }, [sigs, known]);
  // Two sessions, one file (T-178): the server's card, drawn from its copy.
  // Every other server card the web draws no card of its own for (MindFlock's
  // own questions, a follow-up, a kind added later) is drawn from its copy
  // too (kinds/served): the stack holds the cards the count counts.
  const server = useOneList()?.cards;
  // When the list last came, and when each web card was first seen: a card
  // the list does not hold is drawn only while the list has not caught up
  // with it (kinds/served `stillFresh`).
  const listAt = useMemo(() => (server ? Date.now() : 0), [server]);
  const seen = useRef(new Map<string, number>());
  const cards = useMemo(() => {
    const now = Date.now();
    const web = decisionCards({ ...base, dialogs: shown, reviews, closed, gone, dismissed });
    for (const w of web) if (!seen.current.has(w.key)) seen.current.set(w.key, now);
    const fresh = (w: DecisionCard) => stillFresh(seen.current.get(w.key) ?? now, listAt, now);
    return reconcileDeck(web.concat(overlapCards(server, gone)), server, gone, fresh);
  }, [base, shown, reviews, closed, gone, dismissed, server, listAt]);
  return { cards, instances: instances || [], dialogs: known, read, sigs };
}

/** What the deck holds on top for `card` (lib/deckHold `Held`). */
function heldOf(card: Pick<DecisionCard, "key" | "title" | "kind" | "want" | "loading" | "unread" | "served">): Held {
  return { key: card.key, title: card.title, kind: card.kind, want: card.want, loading: !!card.loading, unread: !!card.unread, exact: !!card.served?.trust };
}

/** The card on top, as drawn (the guard's signs go on it). */
const topCardEl = () => document.querySelector("#decisions-view article.dc-card[data-size=full]");

/** How long after a door opened Decisions its start card may still turn up
 * (the prompt is read, the cards load) and go on top. */
const START_WINDOW_MS = 4000;

/** How long a pick's card has to come on top before the deck's own top is
 * believed again (the card is normally there a render later). */
const PICK_SETTLE_MS = 1500;

/** The view's frame around a body — DecisionsView draws it. */
type Frame = (body: ReactNode) => ReactNode;

/** What the stack's head says: its one count (lib/todoHub `stackPill`, the
 * lower bar's number), the parts, and the keys of the card on top. */
interface StackHeadFacts {
  pill: ReturnType<typeof stackPill>;
  parts: string;
  face: CardFace | null;
}

function Deck({
  frame,
  head,
  start,
  nonce,
  scope,
  windowed,
  mode,
  onPage,
  onTodo,
  onDeck,
}: {
  frame: Frame;
  /** The stack's head (the count, its parts, the keys), drawn over the card. */
  head(h: StackHeadFacts): ReactNode;
  start: string;
  nonce: number;
  scope: WaitScope | null;
  windowed: boolean;
  /** List: the queue takes the width, the same card on its right. */
  mode: DeckMode;
  onPage(page: "todo" | "history"): void;
  /** Open Your list on one to-do ("todo:<id>"), no session's tag left on it. */
  onTodo(ref: string): void;
  /** The deck's live cards' sessions and the one on top (the rail follows
   * it; a pick reads what is live). */
  onDeck(titles: readonly string[], top: string, topKey: string): void;
}) {
  const [gone, setGone] = useState<ReadonlySet<string>>(() => new Set());
  const [dismissed, setDismissed] = useState<string[]>(loadDismissed);
  const dismissedSet = useMemo(() => new Set(dismissed), [dismissed]);
  const { cards: allCards, instances, dialogs, read, sigs } = useDeckSources(gone, dismissedSet);
  const dialogsRef = useRef(dialogs);
  dialogsRef.current = dialogs;
  // The view's scope (a rail device header's count): its cards only. In THE
  // order (Queue `stackOrder`): waiting on you, stopped or failing, to
  // check, from your list — the oldest first in each [OD-8].
  // With the server's one list (lib/oneList, T-173) its order and groups
  // rule: each card takes the place and group of the server's card for the
  // same thing, so the list column, the deck and the counts agree.
  const oneList = useOneList();
  const oneCount = useOneCount();
  const cards = useMemo(() => {
    const byTitle = new Map(instances.map((i) => [i.title, i]));
    const scoped = scope ? allCards.filter((c) => inScope(c.title, scope, byTitle)) : allCards;
    return oneList ? serverOrder(scoped, oneList.cards, groupOf).map((x) => x.card) : stackOrder(scoped);
  }, [allCards, scope, instances, oneList]);
  /** A card's group: the server's for the same thing, else its own. */
  const groupFor = useCallback(
    (c: DecisionCard): Group => (oneList ? groupOfBand(serverCardFor(c, oneList.cards)?.band || "") : null) || groupOf(c),
    [oneList]
  );
  const groupForRef = useRef(groupFor);
  groupForRef.current = groupFor;
  // Where a door opened it: that session's (or row's) card on top, the rest
  // in THE order after it. The card may turn up a moment later (its prompt
  // being read): it is looked for while the door is fresh.
  // Found on the first paint when the cards are already there (a deep link,
  // #needs-you/<card id>, shows its card at once, not the oldest first).
  // A session's name, one of our own keys, or the server's id of a card.
  const cardAt = (target: string) => {
    const server = oneList?.cards.find((c) => c.id === target);
    return cardFor(cards, target) || (server ? ownCardFor(server, cards) : null);
  };
  const firstHit = useMemo(() => cardAt(start), []); // eslint-disable-line react-hooks/exhaustive-deps
  const [startKey, setStartKey] = useState(() => firstHit?.key || "");
  // The start card, once found: its title too, so it can be followed when its
  // key changes (a permission card's, once its prompt is read).
  const startCard = useRef<{ key: string; title: string } | null>(firstHit ? { key: firstHit.key, title: firstHit.title } : null);
  const asked = useRef<{ target: string; at: number }>({ target: start, at: Date.now() });
  useEffect(() => {
    asked.current = { target: start, at: Date.now() };
    startCard.current = null;
    setStartKey("");
  }, [start, nonce]);
  useEffect(() => {
    const a = asked.current;
    if (!a.target || Date.now() - a.at > START_WINDOW_MS) return;
    const hit = cardAt(a.target);
    if (hit) {
      // A card put Later comes back to the front when it is asked for.
      setLater((l) => (l.includes(hit.key) ? l.filter((k) => k !== hit.key) : l));
      setStartKey(hit.key);
      startCard.current = { key: hit.key, title: hit.title };
      // A door names the card to show: the hold moves to it.
      hold(hit);
      asked.current = { target: "", at: 0 };
    }
  }, [cards, nonce]);
  // A link or notification that named something no longer waiting says so,
  // once: the card on top is another session's.
  const instancesRef = useRef(instances);
  instancesRef.current = instances;
  useEffect(() => {
    const d = useUi.getState().deckStart;
    if (!start || !d?.named || d.target !== start) return;
    const t = window.setTimeout(() => {
      if (asked.current.target !== start) return;
      const known = instancesRef.current.some((i) => i.title === start);
      toast(goneLine(known ? windowName(start) : ""), {
        id: "needs-gone",
        icon: "st-idle",
        ...(known ? { action: { label: "Open it", ariaLabel: "Open " + windowName(start), onClick: () => selectSession(start) } } : {}),
      });
    }, GONE_AFTER_MS);
    return () => window.clearTimeout(t);
  }, [start, nonce]);
  // What you decided in this visit: struck through in the queue where it
  // was, until you leave the view (SPEC §6.4). Every answer is also written
  // down (lib/answerLog) for Your answers.
  const [decided, setDecided] = useState<Decided[]>([]);
  // "Sent to billing-export." over the next card, for a moment after each
  // answer (never on an undo: only when the list of answers grows).
  const [sent, setSent] = useState("");
  const decidedN = useRef(0);
  useEffect(() => {
    const grew = decided.length > decidedN.current;
    decidedN.current = decided.length;
    const last = decided[decided.length - 1];
    if (!grew || !last) return;
    setSent(sentWords(last.title ? windowName(last.title) : last.name || ""));
    const t = window.setTimeout(() => setSent(""), 6000);
    return () => clearTimeout(t);
  }, [decided]);
  const [reviving, setReviving] = useState<Reviving[]>([]);
  const [now, setNow] = useState(() => Date.now());
  const narrow = useUi((s) => s.narrow);
  const sidebarHidden = useUi((s) => s.sidebarHidden);
  const [later, setLater] = useState<string[]>([]);
  const [done, setDone] = useState<Map<string, number>>(new Map());
  const [exit, setExit] = useState<{ key: string; dir: Dir } | null>(null);
  // The card in flight stays on top until it has gone (u10: its session's
  // list dropped it mid-flight and the deck's own first card, another
  // group's, showed for a moment before the next one came up).
  const [flying, setFlying] = useState<DecisionCard | null>(null);
  // The card being shown is held on top (lib/deckHold): a more urgent card
  // that arrives queues behind it and is announced, it never replaces it.
  const [held, setHeld] = useState<Held | null>(null);
  const seenAtHold = useRef<ReadonlySet<string>>(new Set());
  const cardsRef = useRef<readonly DecisionCard[]>(cards);
  cardsRef.current = cards;
  /** Hold `card` on top by choice (a door, a click in the queue, Back):
   * every card there now is "already there", not new. */
  const hold = (card: Pick<DecisionCard, "key" | "title" | "kind" | "want" | "loading">) => {
    seenAtHold.current = seenNow(cardsRef.current);
    heldAuto.current = 0; // chosen: it stays whatever arrives
    setHeld(heldOf(card));
  };
  // When the deck itself put the held card on top (0: the person chose it),
  // and when the view opened: a card nobody can have read yet still gives
  // way to a more urgent one (lib/deckHold `yields`).
  const heldAuto = useRef(0);
  const openedAt = useRef(Date.now());
  // When the top card last changed, for any reason: a decision made right
  // after is ignored (nobody has read the new card yet).
  const topChange = useRef<Showing>(NOTHING_SHOWN);
  const [steering, setSteering] = useState(false);
  const [steerText, setSteerText] = useState("");
  // The button whose note form is open (null: the card's own words), and
  // the one waiting for its second press.
  const [noteBtn, setNoteBtn] = useState<FaceButton | null>(null);
  const [confirming, setConfirming] = useState<FaceButton | null>(null);
  const [details, setDetails] = useState(false);
  const [shake, setShake] = useState(0);
  // Answers the server refused: their cards are back, each with its line.
  const [returned, setReturned] = useState<Returned[]>([]);
  // → or ← said once per visit that Y and N are the keys now.
  const arrowHinted = useRef(false);
  // The kind of the card last answered here (Z: lib/changeAt).
  const lastAnswered = useRef("");
  // Every press goes on the stack, also an answer that can't be taken back
  // ("said"): Z speaks to the LAST thing done, never an older one first
  // (judge 11, finding 9: J, then N, then Z brought the J's card back).
  const undoStack = useRef<Array<{ kind: "later"; key: string } | { kind: "decided"; key: string; undo: () => Promise<void> } | { kind: "said"; key: string; served: string }>>([]);

  const doneSet = useMemo(() => new Set([...done.keys(), ...dismissed]), [done, dismissed]);
  const doneSetRef = useRef(doneSet);
  doneSetRef.current = doneSet;
  // A server card whose prompt was answered (here or anywhere) is off the
  // deck too: its own card flew off, and the server's card for the same
  // prompt must not come up behind it (lib/decisions offDeck).
  const answeredHere = useAnsweredCards();
  const offDeckSet = useMemo(() => offDeck(doneSet, answeredHere), [doneSet, answeredHere]);
  // The start card stays on top through a key change (lib/decisions
  // followStartKey): before this, a door to a session asking permission
  // showed its card for a moment, then the deck's first card once the
  // prompt had been read.
  useEffect(() => {
    const s = startCard.current;
    if (!s) return;
    const key = followStartKey(cards, s, (k) => doneSet.has(k) || later.includes(k) || decided.some((d) => d.key === k));
    if (key === s.key) return;
    startCard.current = key ? { key, title: s.title } : null;
    if (key) setStartKey(key);
  }, [cards, doneSet, later, decided]);
  const natural = useMemo(() => {
    // Followed here too, not only in the effect, so a read prompt never shows
    // the deck's first card for a frame.
    const s = startCard.current;
    const at = s && s.key === startKey ? followStartKey(cards, s, (k) => offDeckSet.has(k) || later.includes(k)) || startKey : startKey;
    return deckOrder(cards, later, offDeckSet, at);
  }, [cards, later, offDeckSet, startKey]);
  // The hold: the card shown stays on top whatever arrives.
  // A question being answered step by step here: its next step is the same
  // card going on, never "changed", never another card on top (item 6).
  const stepping = (t: string) => selectFlows.active(t);
  const sidOf = (c: DecisionCard) => (c.key.startsWith("card:") ? c.key.slice(5) : (oneList && serverCardFor(c, oneList.cards)?.id) || "");
  // The held card's server card: a question in steps keeps it from step 1
  // to its review (core.decisions), so the hold follows its next step even
  // when the block is not stepping it (the deck's own keys answered it).
  const heldSid = useRef("");
  const heldCard = held ? natural.find((c) => c.key === held.key) : undefined;
  if (heldCard) heldSid.current = sidOf(heldCard);
  else if (!held) heldSid.current = "";
  const heldNow = heldKey(natural, held, stepping, (c) => !!heldSid.current && sidOf(c as DecisionCard) === heldSid.current);
  const holdKey = heldNow && natural[0]?.key !== heldNow && yields(heldAuto.current, openedAt.current) ? "" : heldNow;
  // The card shown never turns into another question under the hand (lib/
  // deckHold `changedUnder`, judge 2 finding D4: a review card became
  // "'Push' failed" as N was pressed, and N opened "Stop the route"). When
  // its session asks something else, the card shown stays, marked "This
  // changed", and takes no answer until the person goes to the new one.
  // Worked out here, in the render, so no frame shows the new question
  // under a key already on its way.
  const shownTop = useRef<{ card: DecisionCard; sid: string } | null>(null);
  const letGo = useRef(new Set<string>());
  const acted = (k: string) => doneSet.has(k) || later.includes(k) || decided.some((d) => d.key === k) || letGo.current.has(k);
  const [stale, setStale] = useState<DecisionCard | null>(null);
  let staleNow = stale && !acted(stale.key) && !natural.some((c) => c.key === stale.key) ? stale : null;
  if (!staleNow && shownTop.current && changedUnder(shownTop.current.card, natural, acted, sidOf, shownTop.current.sid, stepping)) staleNow = shownTop.current.card;
  if (staleNow !== stale) setStale(staleNow);
  // The rest of the top card's group comes next (lib/oneList groupNext): the
  // "Next:" line, Not now and an answer agree on the card after this one.
  const deck = useMemo(() => {
    const d = staleNow ? [staleNow, ...natural] : flying ? [flying, ...natural.filter((c) => c.key !== flying.key)] : holdTop(natural, holdKey);
    const byKey = new Map(cards.map((c) => [c.key, c] as const));
    const g = (k: string) => {
      const c = byKey.get(k);
      return c ? String(groupFor(c) || "") : "";
    };
    return groupNext(d, cards, g, new Set(later));
  }, [natural, holdKey, staleNow, flying, cards, groupFor, later]);
  const deckRef = useRef(deck);
  deckRef.current = deck;
  const laterRef = useRef(later);
  laterRef.current = later;
  const top = deck[0] || null;
  const topKey = top?.key || "";
  if (!staleNow) shownTop.current = top ? { card: top, sid: sidOf(top) } : null;
  /** Leave the changed card for its session's new one. */
  const seeNew = () => {
    if (!staleNow) return;
    letGo.current.add(staleNow.key);
    const next = natural.find((c) => c.title === staleNow!.title && !acted(c.key));
    setStale(null);
    setKeyLine("");
    if (next) hold(next);
  };
  const flagChanged = () => {
    setShake((n) => n + 1);
    setKeyLine(CHANGED_LINE);
  };
  // Read during render, not in an effect: a key press can arrive between
  // the paint of a new top card and the effects that follow it. Watched by
  // what the card shows, not only its key: a card whose prompt was just
  // read (the same key) is a new thing to read too, in the same session.
  // When the card on top became ANOTHER question (lib/deckHold
  // `nextShowing`): a prompt that was only read is the same one.
  topChange.current = nextShowing(topChange.current, top ? heldOf(top) : null, { id: top ? sidOf(top) : undefined, acted });
  useFromPaint(topChange);
  // The card on the screen when a key goes down: a key answers only it.
  const paintedTop = usePaintedKey(top?.key || "");
  useEffect(() => {
    if (staleNow) return;
    if (!top) {
      if (held) setHeld(null);
      return;
    }
    if (held && holdKey === top.key) {
      // The same card under another key (its prompt was read): follow it.
      if (held.key !== top.key || held.want !== top.want || !!held.loading !== !!top.loading) setHeld(heldOf(top));
      return;
    }
    // A new card is on top: it is the one held now, and everything in the
    // deck at this moment is "already there".
    seenAtHold.current = seenNow(natural);
    heldAuto.current = Date.now();
    setHeld(heldOf(top));
  }, [topKey, holdKey, staleNow]); // eslint-disable-line react-hooks/exhaustive-deps
  const ahead = useMemo(() => newAhead(natural, topKey, seenAtHold.current), [natural, topKey]);
  const liveSig = deck.map((c) => c.title).join("\n");
  useEffect(() => {
    onDeck(liveSig ? liveSig.split("\n").filter(Boolean) : [], top?.title || "", top?.key || "");
  }, [liveSig, top?.title, onDeck]);

  // A new top card starts closed — but the SAME card under another key (its
  // prompt was read again) keeps an open note box and every typed word
  // (lib/deckHold keepsNote): a refresh used to close "Why not?" and drop
  // the text, and the letters typed next ran as shortcuts.
  const noteCard = useRef<{ title: string; kind: string } | null>(null);
  // The note last sent, until its answer went through: a refusal puts the
  // words back in the box (`noteBack`), on the card of that session.
  const sentNote = useRef<{ title: string; kind: string; text: string; btn: FaceButton | null } | null>(null);
  const noteBack = useRef<{ title: string; kind: string; text: string; btn: FaceButton | null } | null>(null);
  const [noteBackTick, setNoteBackTick] = useState(0);
  const restoredFor = useRef("");
  useEffect(() => {
    const n = noteBack.current;
    if (!n || !top || top.title !== n.title || top.kind !== n.kind || steerTextRef.current.trim()) return;
    noteBack.current = null;
    restoredFor.current = topKey;
    setNoteBtn(n.btn);
    setSteerText(n.text);
    setSteering(true);
  }, [topKey, noteBackTick]); // eslint-disable-line react-hooks/exhaustive-deps
  const steerTextRef = useRef(steerText);
  steerTextRef.current = steerText;
  useEffect(() => {
    const was = noteCard.current;
    noteCard.current = top ? { title: top.title, kind: top.kind } : null;
    setConfirming(null);
    if (steering && keepsNote(was, top, steerTextRef.current)) {
      toast(NOTE_KEPT);
      return;
    }
    // Its refused words just came back into the box (above).
    if (restoredFor.current === topKey) return;
    setSteering(false);
    setSteerText("");
    setNoteBtn(null);
    setDetails(false);
  }, [topKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // What the top card says (lib/cardFace): its two buttons or its rows.
  const wordSet = useCardWordSet();
  // Whether its Yes sends work out is the server's word (lib/outwardKeys).
  const topKeys = useMemo(() => (top ? serverKeysFor(top, oneList?.cards) : null), [top, oneList]);
  const face = useMemo(() => (top ? cardFace(top, wordSet, topKeys) : null), [top, wordSet, topKeys]);
  // Why the last key did nothing, on the card (SPEC §6.3); a new card clears it.
  const [keyLine, setKeyLine] = useState("");
  useEffect(() => setKeyLine(""), [topKey]);
  // D on a card to check: bumped, the card opens its first file's diff.
  const [openFile, setOpenFile] = useState(0);

  // "waiting 12 min" moves on; a session that came back drops off the
  // reviving line once it picked the words up (working) or after a while.
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  // While one comes back, look every 2 s: its line ends as soon as it did.
  const [revTick, setRevTick] = useState(0);
  useEffect(() => {
    if (!reviving.length) return;
    const t = window.setInterval(() => setRevTick((x) => x + 1), 2000);
    return () => clearInterval(t);
  }, [reviving.length]);
  useEffect(() => {
    if (!reviving.length) return;
    const live = new Map(instances.map((i) => [i.title, i]));
    const at = Date.now();
    let changed = false;
    const next = reviving.flatMap((r) => {
      if (r.end) {
        const ends = r.end.state === "started" ? REVIVAL_SAID_MS : REVIVAL_FAILED_MS;
        if (r.end.state !== "coming" && at - r.end.since > ends) return (changed = true), [];
        return [r];
      }
      const end = revivalState(r, live.get(r.title), at);
      if (end.state === "coming") return [r];
      changed = true;
      return [{ ...r, end }];
    });
    if (changed) setReviving(next);
  }, [instances, now, reviving, revTick]);

  // Decided cards come back if the server still lists them after a while.
  useEffect(() => {
    if (!done.size) return;
    const t = window.setInterval(() => {
      const now = Date.now();
      setDone((m) => {
        let changed = false;
        const next = new Map(m);
        for (const [k, at] of m) if (at && now - at > DONE_HIDE_MS) (next.delete(k), (changed = true));
        return changed ? next : m;
      });
    }, 2000);
    return () => clearInterval(t);
  }, [done.size]);

  // The top card's prompt is read again now and then: it may have changed.
  const topTitle = top && (top.kind === "permission" || top.kind === "choice" || top.kind === "plan_prompt") ? top.title : "";
  useEffect(() => {
    if (!topTitle) return;
    const sig = sigs.find(([t]) => t === topTitle)?.[1];
    if (sig === undefined) return;
    const t = window.setInterval(() => !document.hidden && read(topTitle, sig), DIALOG_REREAD_MS);
    return () => clearInterval(t);
  }, [topTitle, sigs, read]);

  // --- Sending ---------------------------------------------------------------

  /** Send `op` for `card` NOW. The card is hidden while the server catches
   * up; a refusal puts it back with one line saying why. Resolves once the
   * server has answered. */
  const send = useCallback(
    (card: DecisionCard, op: DecisionOp, text: string, revive: boolean, line: string, word: string) => {
      const d = dialogsRef.current[card.title];
      let why = "";
      let follows = false;
      let outcome: { line?: string; undo?: () => Promise<void> } | null = null;
      const state = { failed: false };
      // One toast for this answer: the press, the reply, the outcome.
      const tid = answerToastId(card.title || card.key);
      setReturned((l) => withoutReturned(l, card));
      const sent = runDecision(card, op, {
        text,
        dialog: d?.d,
        loadedAt: d?.at,
        revive,
        onGone: (t) => setGone((g) => new Set(g).add(t)),
        onReviving: (r) => setReviving((l) => [...l.filter((x) => x.title !== r.title), { title: r.title, how: r.how, queued: r.queued, at: Date.now() }]),
        onFail: (w, changed) => ((why = w), (follows = !!changed)),
        onDone: (o) => (outcome = o),
      }).then((ok) => {
        if (ok) {
          // The last answer's kind: Z says where an answer no agent took is changed.
          lastAnswered.current = card.served?.kind || card.kind;
          // Written down: what was asked, what you said, to whom, when.
          // A step with another after it (by its number key) keeps the
          // session listed, so its card stays for the next step.
          logAnswer({ title: card.title || "", subject: card.title ? undefined : cardSubject(card, windowName), want: card.want || "", answer: word, key: card.key, from: "deck", kept: op.op === "extra" && op.act === "card", goesOn: stepGoesOn(d?.d, op) });
          if (sentNote.current?.title === card.title) sentNote.current = null;
          if (op.op === "dismiss")
            setDismissed((l) => {
              const next = [...l.filter((k) => k !== card.key), card.key];
              saveDismissed(next);
              return next;
            });
          const o = outcome as { line?: string; undo?: () => Promise<void> } | null;
          if (o?.undo) {
            const undoIt = o.undo;
            undoStack.current.push({ kind: "decided", key: card.key, undo: undoIt });
            toast(o.line || line, { id: tid, duration: UNDO_MS, action: { label: "Undo", ariaLabel: "Undo " + word, onClick: () => void undo() } });
          } else if (undoKind(card, op, text) === "local") {
            // Only taken off this browser's list: Undo puts it back on.
            undoStack.current.push({
              kind: "decided",
              key: card.key,
              undo: async () =>
                setDismissed((l) => {
                  const next = l.filter((k) => k !== card.key);
                  saveDismissed(next);
                  return next;
                }),
            });
            toast(o?.line || line, { id: tid, duration: UNDO_MS, action: { label: "Undo", ariaLabel: "Undo " + word, onClick: () => void undo() } });
          } else {
            undoStack.current.push({ kind: "said", key: card.key, served: card.served?.kind || card.kind });
            if (o?.line)
              // What really happened ("Committed and pushed. Not done: open the
              // PR …"), with the session it happened to: in the bell its row is
              // headed by that name (judge 8, finding 4).
              toast(o.line, { id: tid, ...tellItOpts(card, op, text), ...named(card.title) });
          }
          return;
        }
        // Refused: back in the deck now, saying why — and with the words
        // that were typed for it, so they are not typed twice.
        state.failed = true;
        unnoteAnswered(refsOf(card), card.key);
        const n = sentNote.current;
        if (n && n.title === card.title && text.trim()) {
          noteBack.current = n;
          setNoteBackTick((x) => x + 1);
        }
        setDecided((l) => l.filter((x) => x.key !== card.key));
        setDone((m) => {
          const next = new Map(m);
          next.delete(card.key);
          return next;
        });
        setReturned((l) => withReturned(l, { key: card.key, title: card.title, why: why || NOT_SENT, at: Date.now(), follows }));
        if (why) toast(notSentToast(cardSubject(card, windowName), why), { id: tid, error: true });
      });
      return { sent, state };
    },
    [] // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Z (or the toast's Undo) takes back the last answer; a struck row's Take
  // it back takes back its own (`key`), while the stack still holds it.
  const undo = useCallback((key?: string) => {
    const stack = undoStack.current;
    const at = key === undefined ? stack.length - 1 : stack.map((e) => e.kind === "decided" && e.key === key).lastIndexOf(true);
    if (at < 0) return false;
    const [last] = stack.splice(at, 1);
    if (last.kind === "later") {
      setLater((l) => l.filter((k) => k !== last.key));
      toast("Back on top");
      return true;
    }
    if (last.kind === "said") {
      // Gone to its agent or its setting: said where to change it.
      const p = changeAt(last.served);
      if (p) toast(changeLine(p), { action: { label: CHANGE_THIS, ariaLabel: CHANGE_THIS + " in " + p.where, onClick: () => openSettings(p.screen) } });
      else toast(NOTHING_TO_UNDO);
      return true;
    }
    // Sent already: the server takes it back (lib/deckSend lists which).
    void last.undo().then(
      () => {
        setDone((m) => {
          const next = new Map(m);
          next.delete(last.key);
          return next;
        });
        setDecided((l) => l.filter((x) => x.key !== last.key));
        markUndone(last.key);
        toast("Undone. It is back on your list.");
      },
      (e) => toast("Couldn't undo it: " + errMsg(e), { error: true })
    );
    return true;
  }, []);

  // A struck row's Take it back (w152): only an answer the deck can still
  // take back (lib/deckSend undoKind, on the stack), by the row's key.
  const takeBack = useMemo(() => ({ can: (key: string) => undoStack.current.some((e) => e.kind === "decided" && e.key === key), go: (key: string) => void undo(key) }), [undo]);
  const serverAnswers = useServerAnswers();

  const flyOff = (card: DecisionCard, dir: Dir, then: () => void) => {
    if (reducedMotion()) return then();
    setExit({ key: card.key, dir });
    setFlying(card);
    window.setTimeout(() => {
      setExit(null);
      setFlying(null);
      then();
    }, EXIT_MS);
  };

  const decide = useCallback(
    (card: DecisionCard, cmd: "approve" | "reject" | "steer", text = "", dir?: Dir, opOverride?: DecisionOp, label?: string, keep = false) => {
      const a = actionOf(card, cmd);
      const op = opOverride || a.op;
      if (!op) {
        setShake((n) => n + 1);
        toast(a.why || "Not something this card can do", { icon: "st-idle" });
        return;
      }
      if (op.op === "make_pr") {
        void runDecision(card, op);
        return;
      }
      if ((cmd === "steer" || op.op === "send" || (op.op === "revive_send" && !op.text)) && !text.trim()) {
        setSteering(true);
        return;
      }
      const revive = !opOverride && !!a.revive;
      const word = label || a.label;
      const name = cardSubject(card, windowName);
      const reviveWord = card.where?.revive || "Restart";
      const line =
        op.op === "revive_send" || revive
          ? revivingLine(name, reviveWord === "Reopen" ? "reopened" : reviveWord === "Resume" ? "resumed" : "restarted", op.op === "revive_send")
          : op.op === "fresh"
            ? "Starting a new session in " + (card.where?.repo || "General") + " with this"
            : word + " — " + name;
      // The request goes out first, in this very tick (a tab closing right
      // after the click still delivers it: the answer routes are keepalive).
      // The card's flight is only what the eye sees.
      // The next card is the next one in the same group (SPEC §6.3): a run
      // of permissions is not broken by a review. Found now, from the deck
      // as the person sees it: by the end of the card's flight its own
      // session's list may already have dropped it, and then nothing says
      // where it was (lib/oneList nextAfterAnswer).
      // Cards put off with Not now are not next; and after the group, the
      // card the "Next:" line named (the deck's second).
      const queue = keep
        ? []
        : [
            ...sameGroupQueue(cardsRef.current, card.key, groupForRef.current, (k) => doneSetRef.current.has(k) || laterRef.current.includes(k)),
            ...(deckRef.current[0]?.key === card.key && deckRef.current[1] ? [deckRef.current[1]] : []),
          ];
      // A step of a question with another step after it: the answer goes,
      // and the card stays on top for its next step — nothing is struck,
      // nothing is next. Only Submit, Cancel or the agent moving on ends it.
      if (stepGoesOn(dialogsRef.current[card.title]?.d, op)) {
        noteStepGoesOn(card.title);
        hold(card);
        send(card, op, text, revive, line, word);
        return;
      }
      // Off every Needs you number now (lib/oneList): noted at the press, while
      // the server still lists this card and not yet the session's next one.
      if (!keep) noteAnswered(refsOf(card), card.key);
      const { state } = send(card, op, text, revive, line, word);
      toast(line, { id: answerToastId(card.title || card.key), press: true, ...tellItOpts(card, op, text) });
      // The next card is chosen now, at the press (the lead's ruling: a
      // person never sees another group's card flash): whatever the lists do
      // during the flight, the deck's first card after this one is it.
      const atPress = keep ? null : nextAfterAnswer(queue, cardsRef.current, (k) => doneSetRef.current.has(k));
      if (atPress) {
        startCard.current = atPress;
        setStartKey(atPress.key);
      }
      flyOff(card, dir || (cmd === "approve" ? "right" : cmd === "reject" ? "left" : "up"), () => {
        if (state.failed) {
          // Refused before the flight ended: it stays, on top.
          if (atPress) {
            startCard.current = { key: card.key, title: card.title };
            setStartKey(card.key);
          }
          return;
        }
        setHeld(null); // decided: the next card comes up
        // Words that do not settle the card (Please fix it on a failed
        // stop: it stays stopped until it runs again): to the back, kept.
        if (keep) return setLater((l) => [...l.filter((k) => k !== card.key), card.key]);
        // Again at the end: the one chosen at the press, unless it went.
        const nxt = nextAfterAnswer(atPress ? [...queue.filter((c) => c.key === atPress.key), ...queue] : queue, cardsRef.current, (k) => doneSetRef.current.has(k));
        if (nxt) {
          startCard.current = nxt;
          setStartKey(nxt.key);
        }
        setDone((m) => new Map(m).set(card.key, Date.now()));
        setDecided((l) => [
          ...l.filter((x) => x.key !== card.key),
          { key: card.key, family: FAMILY_OF[card.kind], title: card.title, name: card.title ? undefined : cardSubject(card, windowName), words: word, want: card.want, group: groupForRef.current(card), since: card.since },
        ]);
      });
    },
    [send]
  );

  // The pop-up the stack opened ("Choose…") was answered: that card is
  // decided here as a press on the card would be, and the next card comes up.
  // Put off (Later, Esc) or taken to the pane: the card stays on top.
  const cardsNow = useRef(cards);
  cardsNow.current = cards;
  useEffect(
    () =>
      stackAsk.onEnd((a, how) => {
        if (how !== "answered") return;
        const card = cardsNow.current.find((c) => c.key === a.card);
        setHeld(null);
        setDone((m) => new Map(m).set(a.card, Date.now()));
        if (!card) return;
        setDecided((l) => [
          ...l.filter((x) => x.key !== card.key),
          { key: card.key, family: FAMILY_OF[card.kind], title: card.title, name: card.title ? undefined : cardSubject(card, windowName), words: "Answered", want: card.want, group: groupForRef.current(card), since: card.since },
        ]);
      }),
    []
  );

  const putLater = useCallback((card: DecisionCard) => {
    flyOff(card, "down", () => {
      setHeld(null); // put off: the hold lets go of it
      setLater((l) => [...l.filter((k) => k !== card.key), card.key]);
      undoStack.current.push({ kind: "later", key: card.key });
      toast("Not now. It is at the back", { duration: UNDO_MS, action: { label: "Undo", onClick: () => void undo() } });
    });
  }, [undo]); // eslint-disable-line react-hooks/exhaustive-deps

  // Open session: its terminal; coming back (Alt+J, the View switch) starts
  // on this session's card again — it is the focused one now.
  const openCard = (card: DecisionCard) => {
    // A to-do of Your list: its answers are on the to-do, in that tab —
    // that to-do picked, no session's tag left over (judge 1.0, first time).
    if (card.todo) return onTodo("todo:" + card.todo.id);
    if (!card.title) return toast("This one is about a whole team run — open it from the bell");
    // A failed stop: its own dialog, and closing it comes back to this card
    // (lib/stopOpen, judge 5 daily 5).
    if (card.kind === "halted" && !card.device && card.flight?.step_id) return openStop(card.title, card.flight.step_id, false);
    openSession(card.title, card.kind === "plan" ? "map" : undefined);
    if (!windowed) setView("grid");
  };

  const openDiff = (card: DecisionCard) => {
    if (!card.title || !card.hasDiff) return toast("There is no diff to open for this one", { icon: "st-idle" });
    openSession(card.title, "diff");
    if (!windowed) setView("grid");
  };

  /** Carry out what a button of the face does. */
  const exec = (card: DecisionCard, r: FaceRun, text: string, word: string) => {
    switch (r.do) {
      case "approve":
        // A plan's Go is on the session's map: open it there.
        if (!card.approve.op && card.approve.opens) return openCard(card);
        // A Verify with no session: its checks are where it is answered.
        if (card.approve.op?.op === "verify" && card.approve.op.act === "open") return openBehaviors({ planId: card.approve.op.plan });
        return decide(card, "approve", text, "right", undefined, word);
      case "reject":
        return decide(card, "reject", text, "left", undefined, word);
      case "say":
        return decide(card, "steer", text || r.text, "up", undefined, word, card.kind === "halted");
      case "pick":
        return run({ cmd: "pick", key: r.key });
      case "open":
        return openCard(card);
      case "diff":
        return openDiff(card);
      case "popup":
        // The pop-up over the stack (SPEC §6.5): after its answer the
        // stack shows the next card (the stackAsk hand-back below).
        return card.title ? openAskFromStack(card.title, card.key) : undefined;
      case "verify_open":
        return card.verifyOpen?.op?.op === "verify" ? openBehaviors({ planId: card.verifyOpen.op.plan }) : undefined;
      case "scheduled":
        return openScheduledRun(r.key);
      case "end_route":
        return decide(card, "reject", text, "left", { op: "flight", verb: "cancel" }, word);
      case "route":
        return decide(card, "approve", text, "right", { op: "flight", verb: r.verb }, word);
      case "op":
        return decide(card, "approve", text, "right", r.op, word, keepsCard(r.op));
      case "canvas":
        // Routes › Canvas, at this session (the canvas's old "What needs
        // you" drawer jumped the other way).
        return card.title ? useUi.getState().showSky(card.title) : undefined;
    }
  };

  /** A button or a row of the face was pressed (or its key). A No with a
   * note opens the note form; a merge asks once more; the rest goes. */
  const press = (b: FaceButton | FaceRow, confirmed = false) => {
    if (!top || exit) return;
    if (staleNow) return flagChanged();
    const btn = b as FaceButton;
    if (btn.off) {
      setShake((n) => n + 1);
      return void toast(btn.off);
    }
    const opens = btn.run.do === "open" || btn.run.do === "diff" || btn.run.do === "popup" || btn.run.do === "canvas" || btn.run.do === "scheduled";
    if (!opens && !btn.note && pressVerdict(topChange.current) !== "take") return void signChange(topCardEl(), topChange.current);
    if (btn.note) {
      setConfirming(null);
      setNoteBtn(btn);
      return setSteering(true);
    }
    if (btn.confirm && !confirmed) return setConfirming(btn);
    setConfirming(null);
    // "It runs here..." (Y on the production card) opens the card's form.
    if (top.served?.production && opensProductionForm(b.run, top)) return wantProductionForm(top.key);
    exec(top, b.run, "", b.label.replace(/…$/, ""));
  };

  const sendNote = () => {
    const t = steerText.trim();
    if (!t || !top) return;
    // The question changed under the words: they stay in the box.
    if (staleNow) return flagChanged();
    const b = noteBtn;
    // The words are on their way: the box closes with them. Should the
    // server refuse them, they come back into the box with the card.
    sentNote.current = { title: top.title, kind: top.kind, text: steerText, btn: b };
    setSteering(false);
    setSteerText("");
    setNoteBtn(null);
    if (!b) return decide(top, "steer", t, "up");
    const text = (b.note?.prefix || "") + t;
    const word = b.label.replace(/…$/, "");
    if (b.note?.then === "end_route") return exec(top, { do: "end_route" }, text, word);
    exec(top, b.run, text, word);
  };

  const run = useCallback(
    (c: DeckCommand) => {
      if (c.cmd === "undo") return void undo();
      if (!top || exit) return;
      // The card shown changed into another question: J (and See the new
      // one) go to it; every other key only says so.
      if (staleNow) return c.cmd === "later" ? seeNew() : flagChanged();
      // The card on top changed a moment ago: this press was aimed at the
      // one before it (or is the second half of a double press). Ignored.
      if (decides(c.cmd) && pressVerdict(topChange.current) !== "take") return void signChange(topCardEl(), topChange.current);
      // A card about code MindFlock held back takes no answer key until it
      // was read: its text opened, or the card clicked (lib/approvalRead).
      if (face?.no?.readFirst && !wasRead(top.key) && (c.cmd === "approve" || c.cmd === "reject" || c.cmd === "pick")) {
        setShake((n) => n + 1);
        return void setKeyLine(READ_FIRST_LINE);
      }
      switch (c.cmd) {
        case "approve":
          // "Are you sure?" is never answered by the key that asked it: a
          // run of Ys would go straight through. It takes a click.
          if (confirming) return void setShake((n) => n + 1);
          // Plain Y never sends work out; Shift+Y does on a clean card, no
          // key on a careful one (lib/outwardKeys). The card says why.
          if (face?.yes && !face.yes.off && (face.yes.careful || (face.yes.outward && !(c.shift && shiftYes(face))))) {
            setShake((n) => n + 1);
            return void setKeyLine(outwardKeyLine(face.yes));
          }
          return face?.yes ? press(face.yes) : undefined;
        case "reject":
          if (confirming) return setConfirming(null);
          return face?.no ? press(face.no) : undefined;
        case "again": {
          const again = face?.quiet.find((b) => b.key === "R");
          return again ? press(again) : undefined;
        }
        case "diff":
          // A card to check opens its first file's diff in the card; the
          // view stays (SPEC §6.1.1).
          if (face?.review?.files?.length) return void setOpenFile((n) => n + 1);
          return openDiff(top);
        case "back": {
          // The card last put off comes back on top. Nothing is decided.
          const last = later[later.length - 1];
          if (!last) return;
          setLater((l) => l.filter((k) => k !== last));
          const card = cards.find((x) => x.key === last);
          if (card) hold(card);
          return;
        }
        case "steer":
          if (!top.steer.op) {
            setShake((n) => n + 1);
            return void toast(top.steer.why || "Nothing to steer here", { icon: "st-idle" });
          }
          return setSteering(true);
        case "later":
          return putLater(top);
        case "details":
          return setDetails((v) => !v);
        case "open":
          return openCard(top);
        case "pick": {
          // A choice card's own answers only (1–n): a digit never answers a
          // permission prompt, whose further answers are in its ⋯ menu.
          const row = face?.rows.find((r) => r.key === c.key);
          if (row && row.run.do !== "pick") return press(row);
          const o = pickOption(top, c.key);
          if (!o) return;
          const word = o.label.replace(/\s*\(esc\)\s*$/i, "");
          // Its prompt left with the agent: the pick goes as words, once it
          // is back (or to a new session in its place).
          if (top.presence === "down" || top.presence === "closed")
            return decide(top, "approve", "", "right", { op: "revive_send", text: "My answer to your question: " + word }, word);
          if (top.presence === "gone") return decide(top, "approve", "My answer to its question: " + word, "right", { op: "fresh" }, word);
          if (top.presence === "away") return run({ cmd: "steer" });
          return decide(top, "approve", "", "right", { op: "answer", key: o.key }, word);
        }
      }
    },
    [top, exit, decide, putLater, undo, face, confirming, later, cards, staleNow] // eslint-disable-line react-hooks/exhaustive-deps
  );

  // The keyboard: the deck's own keys while it shows and nothing is on top.
  // Window capture runs before the app keymap (document capture), so Z /
  // Ctrl+Z undo a decision here — and with nothing to undo, Ctrl+Z is the
  // keymap's again (reopen the last-closed session).
  // One listener for as long as the view shows, handing each key to the
  // newest render: taken off and put back at every change of card, it missed
  // a key that arrived during the swap.
  const onKeyNow = useRef<(e: KeyboardEvent) => void>(() => {});
  useEffect(() => {
    const listen = (e: KeyboardEvent) => onKeyNow.current(e);
    window.addEventListener("keydown", listen, true);
    return () => window.removeEventListener("keydown", listen, true);
  }, []);
  useLayoutEffect(() => {
    onKeyNow.current = (e: KeyboardEvent) => {
      if (e.defaultPrevented || overlayOpen()) return;
      // A key that answers goes to the card that was on the screen when it
      // went down, or nowhere: never on to a card that came in between.
      if (top && !exit && !isEditingTarget(document.activeElement)) {
        const c0 = deckKey(e, false);
        const inline = inlineQuestionLive(top.title) && (/^[1-9]$/.test(digitOf(e)) || e.key === "Enter");
        const answers = inline || !!stackKey(e, document.activeElement) || (!!c0 && decides(c0.cmd));
        if (answers && !aimedAt(paintedTop.current, top.key, pressedAt(e))) {
          e.preventDefault();
          e.stopPropagation();
          // Dim for as long as THIS card takes no answer (its own clock, not
          // that of the card painted before it).
          return void notYet(topCardEl(), () => topChange.current.at);
        }
      }
      // A question answered in its card takes its own keys (1–9, Enter),
      // past the same guard as every answer here.
      if (top && !exit && inlineQuestionLive(top.title) && (/^[1-9]$/.test(digitOf(e)) || e.key === "Enter" || e.key === "Escape") && !isEditingTarget(document.activeElement)) {
        if (pressVerdict(topChange.current) !== "take") {
          e.preventDefault();
          e.stopPropagation();
          return void signChange(topCardEl(), topChange.current);
        }
        if (inlineQuestionKey(top.title, e)) {
          e.preventDefault();
          e.stopPropagation();
          return;
        }
      }
      // Enter presses the filled button; → and ← still answer Yes and No
      // for one release, and say once that Y and N are the keys now [OD-35].
      const more = stackKey(e, document.activeElement);
      if (more && top && !exit) {
        e.preventDefault();
        e.stopPropagation();
        if (more === "enter") {
          if (pressedAt() - topChange.current.at < ENTER_SETTLE_MS) return void notYet(topCardEl(), topChange.current.at);
          // A choice card: Enter is "Choose…", the pop-up with every answer
          // (SPEC §6.5); 1–n still pick on the card. Its prompt gone with
          // the agent there is no pop-up to show: the first answer goes
          // the way the card sends it.
          if (face && !face.yes && face.rows.length) return press(!top.presence || top.presence === "up" ? CHOOSE_PRESS : face.rows[0]);
          // A Yes whose own check failed is not the filled one: Enter goes
          // to No (SPEC §6.1.1).
          return run({ cmd: isAnyway(face?.yes) ? "reject" : "approve" });
        }
        if (!arrowHinted.current) {
          arrowHinted.current = true;
          toast(ARROW_HINT);
        }
        return run({ cmd: more === "right" ? "approve" : "reject" });
      }
      const c = deckKey(e, isEditingTarget(document.activeElement));
      if (!c) return;
      const lastDone = undoStack.current[undoStack.current.length - 1];
      // Ctrl+Z over an answer that can't be taken back stays the keymap's.
      if (c.cmd === "undo" && lastDone?.kind === "said" && (e.ctrlKey || e.metaKey)) return;
      if (c.cmd === "undo" && !undoStack.current.length) {
        // Ctrl+Z with nothing here is the keymap's (reopen the last-closed
        // session); plain Z says what it can take back. After a question no
        // agent asked, there is no agent to tell: it says where to change it.
        if (e.ctrlKey || e.metaKey) return;
        e.preventDefault();
        e.stopPropagation();
        const p = changeAt(lastAnswered.current);
        if (p)
          return void toast(changeLine(p), {
            action: { label: CHANGE_THIS, ariaLabel: CHANGE_THIS + " in " + p.where, onClick: () => openSettings(p.screen) },
          });
        return void toast(NOTHING_TO_UNDO);
      }
      e.preventDefault();
      e.stopPropagation();
      run(c);
    };
  });

  // The stack's ONE count, from the very cards it holds (lib/todoHub
  // `stackPill`: what needs you, else the work to check). The lower bar's
  // Needs you tab shows the same number while the stack is open, so the two
  // cannot disagree and a card decided here leaves both at once.
  const tally = useMemo(() => stackTally(deck), [deck]);
  const pill = stackPill(tally);
  const allLive = useMemo(() => allCards.filter((c) => !doneSet.has(c.key)), [allCards, doneSet]);
  // The server's one count, when it has one (lib/oneList): THE number on
  // the head, the tab, the bell and the phone alike.
  const onePill = oneCount ? (oneCount.count > 0 ? { n: oneCount.count, tone: "need" as const, label: needYouWords(oneCount.count) } : null) : undefined;
  const allPill = onePill !== undefined ? onePill : stackPill(stackTally(allLive));
  useEffect(() => {
    setStackPill(allPill);
  }, [allPill?.n, allPill?.tone]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setStackPill(undefined), []);
  const ownParts = useMemo(() => partsWords(groupCounts(deck)), [deck]);
  const parts = oneCount ? oneCount.parts : ownParts;
  // The page head's number: the server's one count when there is one.
  const headPill = onePill !== undefined ? onePill : pill;
  // The queue: every card that waits, in THE order (not the deck's: Not now
  // moves the highlight, never the rows), the decided ones struck among them.
  const queued = useMemo(() => cards.filter((c) => !doneSet.has(c.key)), [cards, doneSet]);
  // The queue head's device filter: every live card's computer, not only the
  // scope's (S19).
  const devices = useMemo(() => deviceCounts(allCards.filter((c) => !doneSet.has(c.key))), [allCards, doneSet]);
  const strip = useMemo(
    () => [
      ...decided.filter((x) => !deck.some((c) => c.key === x.key)).map((x) => ({ key: x.key, family: x.family, done: true })),
      ...deck.map((c) => ({ key: c.key, family: FAMILY_OF[c.kind], done: false })),
    ],
    [decided, deck]
  );
  const list = mode === "list";
  // A server card the view draws no card for (one with no answer it can
  // give: kinds/served draws every card that has one): its session, else
  // the to-do it is about, else what it says. Never Your list for a card
  // that is not about a to-do.
  const openServerCard = (c: ServerCard) => {
    const t = c.session?.title || "";
    if (t) {
      openSession(t);
      if (!windowed) setView("grid");
    } else if (c.ref.startsWith("todo:")) onTodo(c.ref);
    else toast(c.headline);
  };
  const serverRows = oneList ? oneList.cards.length : 0;
  // The rows whose session is closed say so, as their card does.
  const closedRefs = new Set(queued.filter((c) => c.presence === "closed").flatMap((c) => refsOf(c)));
  // A narrow window has no queue column: the strip is its table of contents.
  // The column is this view's side column, in the sidebar's place: the top
  // bar's sidebar button (and its key) hides and shows it here.
  const queue =
    !narrow &&
    !sidebarHidden &&
    (top || decided.length > 0 || serverRows > 0) &&
    (oneList && oneCount ? (
      <GroupedList
        list={oneList}
        count={oneCount}
        current={top ? refsOf(top) : []}
        decided={decided}
        answered={answeredHere}
        closed={closedRefs}
        answers={serverAnswers}
        takeBack={takeBack}
        now={now}
        full={list}
        onPick={(sc) => {
          const c = ownCardFor(sc, queued);
          if (!c) return openServerCard(sc);
          setLater((l) => l.filter((k) => k !== c.key));
          hold(c);
        }}
        filter={<DeviceFilter devices={devices} device={scope?.device} onDevice={(d) => useUi.getState().setDeckScope(d === undefined ? null : { device: d })} />}
      />
    ) : (
    <Queue
      cards={queued}
      current={top?.key || ""}
      decided={decided}
      now={now}
      full={list}
      onPick={(c) => {
        setLater((l) => l.filter((k) => k !== c.key));
        hold(c);
      }}
      devices={devices}
      device={scope?.device}
      onDevice={(d) => useUi.getState().setDeckScope(d === undefined ? null : { device: d })}
    />
    ));
  return frame(
    <div className={"dc-split" + (list ? " is-list" : "") + (queue ? "" : " no-queue")} data-mode={mode}>
      {queue}
      <div className="dc-main-col">
        {head({ pill: headPill, parts, face: top ? face || cardFace(top, wordSet) : null })}
        {narrow && strip.length > 1 && <ProgressStrip items={strip} current={top?.key || ""} />}
        {top ? (
        <div className="dc-stage">
          {/* The pile: the next cards' edges peek out under the top one —
              one fewer as the deck runs down. The card's drag (--dc-pull)
              and its exit lift them into place. */}
          {staleNow && (
            <div className="dc-changed" id="dc-changed" role="status" aria-live="polite">
              <Icon name="update" size={14} />
              <span className="dc-changed-text">{staleNow.served?.trust ? CHANGED_EXACT : CHANGED_HEAD}</span>
              <button type="button" className={btnClass("primary", "sm")} id="dc-see-new" onClick={seeNew} title="Its new question (J)">
                {SEE_NEW} <kbd>J</kbd>
              </button>
            </div>
          )}
          {sent && !staleNow && (
            <p className="dc-sent" role="status" aria-live="polite">
              <Icon name="check" size={12} /> {sent}
            </p>
          )}
          <div className={"dc-stack" + (exit ? " dc-advancing" : "") + (staleNow ? " is-changed" : "")} data-changed={staleNow ? "1" : undefined}>
            {!list && deck.slice(1, 3).map((_, i) => <div key={i} className={"dc-ghost dc-ghost-" + (i + 1)} aria-hidden="true" />)}
          <DecisionCardFace
            key={top.key}
            card={top}
            face={face || cardFace(top, wordSet, topKeys)}
            instances={instances}
            now={now}
            exit={exit && exit.key === top.key ? exit.dir : null}
            returned={returnedLine(returned, top, now)}
            shake={shake}
            openFile={openFile}
            line={keyLine}
            details={details}
            onDetails={() => setDetails((v) => !v)}
            steering={steering}
            note={noteBtn}
            steerText={steerText}
            onSteerText={setSteerText}
            onSteerClose={() => {
              setSteering(false);
              setNoteBtn(null);
            }}
            onSteerSend={sendNote}
            confirming={confirming}
            onConfirm={(go) => (go && confirming ? press(confirming, true) : setConfirming(null))}
            onPress={(b) => press(b)}
            onLater={() => run({ cmd: "later" })}
            onOpen={() => openCard(top)}
          />
          </div>
          <div className="dc-under">
            {!hasOwnLater(top) && (
              <button type="button" className={btnClass("ghost") + " dc-later"} id="dc-later" title="The next card. Nothing is decided (J)" onClick={() => run({ cmd: "later" })}>
                <span aria-hidden="true">⌄</span> Not now <kbd>J</kbd>
              </button>
            )}
            {deck.length > 1 && ahead.length === 0 && (
              <span className="dc-next" title="The next card">
                <DecisionIcon family={FAMILY_OF[deck[1].kind]} size={13} />
                <span className="dc-next-text">
                  Next: {deck[1].title ? windowName(deck[1].title) + " — " : ""}
                  {deck[1].want}
                </span>
              </span>
            )}
            {deck.length === 1 && <span className="dc-next dc-next-text">Last one</span>}
          </div>
          <RevivingLines items={reviving} onClose={(t) => setReviving((l) => l.filter((x) => x.title !== t))} />
          {ahead.length > 0 && (
            <div className="dc-new-ahead" id="dc-new-ahead" role="status" aria-live="polite">
              <DecisionIcon family={FAMILY_OF[ahead[0].kind]} size={13} />
              <span>
                {newAheadWords(ahead.length)} {ahead[0].title ? windowName(ahead[0].title) + ": " : ""}
                {ahead[0].want}
              </span>
            </div>
          )}
        </div>
        ) : (
          <div className="dc-stage dc-stage-empty">
            {sent && (
              <p className="dc-sent" role="status" aria-live="polite">
                <Icon name="check" size={12} /> {sent}
              </p>
            )}
            <RevivingLines items={reviving} onClose={(t) => setReviving((l) => l.filter((x) => x.title !== t))} />
            {/* The server lists cards this view draws none of its own for:
                each opens from its row on the left. */}
            {oneCount && oneCount.count > 0 ? (
              <p className="dc-pick-line" id="dc-pick-line">
                Pick one on the left to open it.
              </p>
            ) : (
              <EmptyDeck onYourList={() => onPage("todo")} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

const WAITING_TAB = "waiting";
/** Your list's own history (what was checked off or removed, with Restore):
 * a tab of Your list. It used to sit under Your answers, where its "No
 * history yet" box read as the answers' (judge 2, N7). */
const LIST_HISTORY_TAB = "list-history";
/** Not done yet (components/decisions/NotDone): open work, beside Your list
 * and Your answers. */
const NOT_DONE_TAB = "notdone";
type DeckTab = typeof WAITING_TAB | TodoView | typeof LIST_HISTORY_TAB | typeof NOT_DONE_TAB;

/** The head's Keys ▾ is remembered open or closed in this browser. */
const KEYS_OPEN_KEY = "mf_needsyou_keys_open";
function keysOpenAtStart(): boolean {
  try {
    return localStorage.getItem(KEYS_OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

/** The one line of keys under the head: the keys the card on top answers
 * to (lib/cardFace `keyHints`). On a card whose Yes sends work out (SPEC
 * §6.3) the line says why plain Y does nothing and what does instead, in one
 * piece (judge 6 daily 9: "Y yes (off here: click) · ⇧Y yes" read as two
 * answers): "⇧Y yes (plain Y is off: this sends work out)", or on a careful
 * card, which has no key, "Y is off: click Yes, this sends work out". Pure. */
export const SHIFT_Y_WORD = "yes (plain Y is off: this sends work out)";
export const CLICK_YES_WORD = "is off: click Yes, this sends work out";
export function keysLine(face: CardFace): Array<{ key: string; word: string }> {
  const out = keyHints(face);
  if (!face.yes?.outward || out.some((k) => k.key === "Y")) return out;
  const shift = out.find((k) => k.key === "⇧Y");
  if (shift) shift.word = SHIFT_Y_WORD;
  else out.unshift({ key: "Y", word: CLICK_YES_WORD });
  return out;
}

/** The page of Needs you a tab of the view is (lib/todoHub). */
function pageOf(tab: DeckTab): "stack" | "yours" | "answers" | "notdone" {
  return tab === WAITING_TAB ? "stack" : tab === "history" ? "answers" : tab === NOT_DONE_TAB ? "notdone" : "yours";
}

/** Where each old tab went (T-034): Needs you is the stack; Your list,
 * Couldn't do and Left over are one page (Your list, with the other two
 * as its tabs); History is Your answers. Reached from the lower bar's
 * middle, and every door that names a tab. */
export const OLD_TABS: Readonly<Record<string, string>> = {
  "Needs you": "the stack",
  "Your list": "Your list",
  "Couldn't do": "a tab of Your list",
  "Left over": "a tab of Your list",
  History: "Your answers",
};

/** Needs you — THE one place for what waits on you: the stack (one card at
 * a time, or List: the queue the width with the same card on its right,
 * lib/deckMode), and beside it Your list and Your answers. A door (lib/store
 * `openDecisions`) says where to start: a card or a session, a page; a
 * plain door starts at the oldest card of the first group. */
/** Does focus landing on the view's frame after the key `last` get a ring?
 * Only when the keyboard itself moved focus there: Tab, Esc out of
 * something, or a view key (Alt+J opens Needs you: SPEC §15.1, focus always
 * visible). Never after J, an answer key or a click, when the frame only took
 * focus because the card in front went (lib/focusHome). Pure. */
export function viewRing(last: { key: string; altKey?: boolean } | string): boolean {
  const k = typeof last === "string" ? { key: last } : last;
  return k.key === "Tab" || k.key === "Escape" || (!!k.altKey && k.key.length === 1);
}

let ringInstalled = false;
/** Once per page: keep the frame's data-ring (Decisions.css) to `viewRing`. */
function installViewRing(): void {
  if (ringInstalled || typeof window === "undefined") return;
  ringInstalled = true;
  let last: { key: string; altKey?: boolean } = { key: "" };
  const frame = () => document.getElementById("decisions-view");
  window.addEventListener(
    "keydown",
    (e) => {
      last = { key: e.key, altKey: e.altKey };
      const f = frame();
      if (f && document.activeElement === f && !viewRing(last)) f.removeAttribute("data-ring");
    },
    true
  );
  window.addEventListener("pointerdown", () => void (last = { key: "pointer" }), true);
  document.addEventListener(
    "focusin",
    (e) => {
      const f = frame();
      if (!f || e.target !== f) return;
      if (viewRing(last)) f.setAttribute("data-ring", "");
      else f.removeAttribute("data-ring");
    },
    true
  );
}

export function DecisionsView({ windowed = false }: { windowed?: boolean }) {
  useEffect(installViewRing, []);
  const narrow = useUi((s) => s.narrow);
  const [mode, setModeState] = useState<DeckMode>(() => deckMode());
  const deckStart = useUi((s) => s.deckStart);
  const scope = useUi((s) => s.deckScope);

  const list = useScopedWaiting(scope);
  const all = useWaiting();
  // While you were away (AwayStrip, T-183): its filter, and its numbers.
  const awayF = useAwayFilter();
  const away = useAway();
  const headCount = useOneCount();
  const oneList = useOneList();
  const answeredHere = useAnsweredCards();
  const couldnt = useCouldntDo().data;
  const leftovers = useLeftovers().data;
  // Where to start: the door's target (store openDecisions) — or, with none
  // (a reload on #needs-you), the focused session. A plain door whose
  // session has nothing waiting goes back to where Needs you was left
  // (lib/decisionsPick doorStart): its page and the session in front.
  const doorAt = (d: NonNullable<typeof deckStart>) =>
    doorStart({ target: d.target, tab: d.tab, back: d.back, resume: d.resume }, (t) => startIndex(all.items, t) >= 0);
  // The door that opened the view, read from the store as it mounts.
  const [opened] = useState(() => useUi.getState().deckStart);
  const [req, setReq] = useState(() =>
    opened ? { ...doorAt(opened), n: 0 } : { tab: WAITING_TAB as DeckTab, target: useUi.getState().focused || "", n: 0 }
  );
  const [tab, setTabState] = useState<DeckTab>(req.tab);
  const seenDoor = useRef(opened);
  useEffect(() => {
    if (!deckStart || deckStart === seenDoor.current) return;
    seenDoor.current = deckStart;
    const at = doorAt(deckStart);
    setReq((r) => ({ ...at, n: r.n + 1 }));
    setTabState(at.tab);
    // Only when a door asks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deckStart]);
  const start = req.target;
  const nonce = req.n;
  // A door that names something the scope hides: show everything.
  useEffect(() => {
    if (scope && start && startIndex(list.items, start) < 0 && startIndex(all.items, start) >= 0) useUi.getState().setDeckScope(null);
    // Only when a door asks.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce]);
  // The lower bar's One at a time · List is THE switch (LowerBar.tsx); a
  // choice made there while Your list shows comes back to the stack.
  useEffect(
    () =>
      subscribeDeckMode((m) => {
        setModeState(m);
        setTabState(WAITING_TAB);
      }),
    []
  );
  // The lower bar marks the page in front (lib/todoHub).
  useEffect(() => {
    if (!windowed) setNeedsYouPage(pageOf(tab));
  }, [tab, windowed]);
  useEffect(() => () => setNeedsYouPage("stack"), []);

  // What is in front, per tab: on Needs you the stack's top card (it
  // reports it); on Couldn't do and Left over the session a pick showed there.
  const [waitingFront, setWaitingFront] = useState("");
  const [shownOn, setShownOn] = useState<{ tab: DeckTab; title: string } | null>(null);
  const front = tab === WAITING_TAB ? waitingFront : shownOn?.tab === tab ? shownOn.title : "";
  // The deck's live cards (decided and dismissed ones are not), by session.
  const deckLive = useRef<readonly string[] | null>(null);
  // A pick just made: until its card is on top (the deck finds it a render
  // later), the deck's old top is not reported — the rail would jump back,
  // and a double-click's second click would be read as a pick of another
  // card instead of one that stays.
  const picking = useRef<{ title: string; at: number } | null>(null);
  const reportFront = useCallback((top: string) => {
    const p = picking.current;
    if (p && top !== p.title && Date.now() - p.at < PICK_SETTLE_MS) return;
    picking.current = null;
    setWaitingFront(top);
  }, []);
  // The card on top of the stack, by key: the Needs you tab comes back to it.
  const topCard = useRef("");
  const onDeck = useCallback(
    (titles: readonly string[], top: string, topKey: string) => {
      deckLive.current = titles;
      if (topKey) topCard.current = topKey;
      reportFront(top);
    },
    [reportFront]
  );
  const setTab = (t: DeckTab) => {
    setTabState(t);
    setShownOn(null);
  };

  // The rail agrees: the session in front on Needs you is the rail's
  // selected row, scrolled into view (sidebar/railFollow follows the
  // focus). Only the focus moves — not the grid behind — and nothing here
  // asks Needs you again, so there is no loop.
  useEffect(() => {
    if (windowed || tab !== WAITING_TAB || !waitingFront) return;
    const ui = useUi.getState();
    if (ui.focused !== waitingFront) ui.setFocused(waitingFront);
  }, [windowed, tab, waitingFront]);

  // A pick while Needs you shows (lib/sessionActions selectSession, a
  // main-window pick for this window): bring the session's thing forward,
  // or say "open" and let the session come up in the workspace.
  // What the store and the pick know of the tab: Your list's history is a
  // page of Your list there.
  const storeTab = tab === LIST_HISTORY_TAB ? "todo" : tab;
  const sources = useRef<PickSources>({ tab: storeTab, front, waiting: [], elsewhere: [], couldnt: [], leftovers: [] });
  const scopedTitles = deckLive.current || list.items.map((i) => i.title);
  sources.current = {
    tab: storeTab,
    front,
    waiting: scopedTitles,
    elsewhere: scope ? all.items.map((i) => i.title).filter((t) => t && !list.items.some((i) => i.title === t)) : [],
    couldnt: (couldnt?.items || []).filter((i) => i.state === "open" && i.session).map((i) => i.session),
    leftovers: (leftovers?.items || []).map((i) => i.title),
  };
  useEffect(() => {
    setDecisionsPicker((title) => {
      const out = decisionsPick(title, sources.current);
      if (out.kind === "open") return "open";
      // In front already: the card stays where it is (O opens its session).
      if (out.kind === "stay") return "shown";
      if (out.unscope) useUi.getState().setDeckScope(null);
      setTabState(out.tab);
      setShownOn(out.tab === WAITING_TAB ? null : { tab: out.tab, title: out.target });
      // In front at once, so a second pick (a double-click's) stays on it.
      sources.current = { ...sources.current, tab: out.tab, front: out.target };
      if (out.tab === WAITING_TAB) {
        picking.current = { title: out.target, at: Date.now() };
        setWaitingFront(out.target);
      }
      setReq((r) => ({ tab: out.tab, target: out.target, n: r.n + 1 }));
      if (!windowed) useUi.getState().setFocused(title);
      return "shown";
    });
    return () => setDecisionsPicker(null);
  }, [windowed]);

  // Leaving: remember the page, the session in front and the card on top
  // (store deckReturn).
  const here = useRef({ tab: storeTab, front });
  here.current = { tab: storeTab, front };
  useEffect(
    () => () => {
      if (!windowed) useUi.getState().setDeckReturn({ tab: here.current.tab, target: here.current.front, card: topCard.current || undefined });
    },
    [windowed]
  );
  const leave = windowed ? () => {} : () => setView("grid");
  const listTabs = useListTabs();
  const yourListTabs = listTabs.map((t) => (t.key === "history" ? { ...t, key: LIST_HISTORY_TAB, label: "Done or dismissed" } : t));
  useSyncExternalStore(subscribeHost, hostVersion, hostVersion);
  const extOn = extensionEnabled(TODO_EXT_ID);
  const [keysOpen, setKeysOpen] = useState(keysOpenAtStart);
  const toggleKeys = () => {
    setKeysOpen((v) => {
      try {
        localStorage.setItem(KEYS_OPEN_KEY, v ? "0" : "1");
      } catch {
        /* private mode: for this visit only */
      }
      return !v;
    });
  };

  // The head's ⋯ closes on a press anywhere else.
  const menuRef = useRef<HTMLDetailsElement | null>(null);
  useEffect(() => {
    const away = (e: PointerEvent) => {
      const m = menuRef.current;
      if (m?.open && !m.contains(e.target as Node)) m.open = false;
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, []);
  const closeMenu = () => {
    if (menuRef.current) menuRef.current.open = false;
  };
  const addToList = () => {
    setTab("todo");
    focusAddBox("#decisions-view");
  };
  const menu = (
    <details className="todo-menu dc-menu" id="dc-menu" ref={menuRef}>
      <summary className={btnClass("ghost", "md")} title="More" aria-label="More Needs you options">
        <Icon name="more" size={14} />
      </summary>
      <div className="todo-menu-pop" role="group" aria-label="More Needs you options">
        {!windowed && viewPopoutSupported() && (
          <button
            type="button"
            id="dc-popout"
            className={btnClass("secondary", "md")}
            title="Open Needs you in a window of its own, to keep it on another screen (Alt+O — or drag this out of the window)"
            onClick={() => popOutView("todo")}
            {...viewTearProps("todo")}
          >
            <Icon name="popout" size={14} /> New window
          </button>
        )}
        {!windowed && (
          <button
            type="button"
            id="dc-pin"
            className={btnClass("secondary", "md")}
            disabled={!extOn}
            title={
              extOn
                ? "Open your list as a pane in Terminals from now on (the pane’s “Open in Needs you” brings it back here)"
                : "The pane is the To-do extension's — it is turned off"
            }
            onClick={() => {
              closeMenu();
              pinTodoAsPane();
            }}
          >
            Pin your list as a pane
          </button>
        )}
      </div>
    </details>
  );
  const help = (
    <HelpTip id="dc-help">
      {"Everything that waits on you, in one list: agents stopped until you answer, things that stopped or failed, and finished work to check. " +
        "Each card says what each of its answers will do. " +
        "One at a time or All at once is in the bar above. " +
        DECK_KEYS_HELP +
        " Enter presses the filled button. " +
        "Your list (with Couldn’t do and Left over), Not done yet and Your answers are in the bar above. " +
        DECISIONS_PICK_HELP}
    </HelpTip>
  );
  const scopeLine = scope && (
    <div className="dc-scope" id="dc-scope" role="status">
      <span>
        {scopeWords(scope)} — {all.count - list.count > 0 ? all.count - list.count + " more need you elsewhere" : "nothing else needs you"}
      </span>
      <button type="button" className="linklike" id="dc-scope-all" onClick={() => useUi.getState().setDeckScope(null)}>
        Show all
      </button>
    </div>
  );
  const stackHead = (h: StackHeadFacts) => (
    <>
    {/* After an absence: the four numbers, each a filter (§6.4.1). */}
    {!windowed && <AwayStrip />}
    <header className="dc-head" id="dc-head">
      <div className="dc-head-line">
        <h1 className="dc-title" id="dc-title">
          Needs you
          {h.pill && (
            <span className={"dc-pill" + (h.pill.tone === "check" ? " is-check" : "")} id="dc-count" aria-label={h.pill.label}>
              {h.pill.n}
            </span>
          )}
        </h1>
        {h.parts && (
          <span className="dc-parts" id="dc-parts">
            {h.parts}
          </span>
        )}
        <span className="dc-head-acts" id="dc-head-acts">
          {help}
          {menu}
        </span>
      </div>
      {scopeLine}
      {h.face && (
        <div className={"dc-keys-line" + (keysOpen ? " is-open" : "")} id="dc-keys-line">
          <button type="button" className={btnClass("ghost", "sm") + " dc-keys-tog"} id="dc-keys-tog" aria-expanded={keysOpen} title="Keys for this card" onClick={toggleKeys}>
            <Icon name="keyboard" size={14} /> Keys <Icon name={keysOpen ? "chev-u" : "chev-d"} size={12} />
          </button>
          {keysOpen &&
            keysLine(h.face).map((k) => (
              <span key={k.key} className="dc-key-hint">
                <kbd>{k.key}</kbd> {k.word}
              </span>
            ))}
        </div>
      )}
    </header>
    </>
  );
  const pageHead = (
    <header className="dc-head" id="dc-head">
      <div className="dc-head-line">
        <button type="button" className={btnClass("ghost", "sm") + " dc-back"} id="dc-back" title="Back to the cards that wait on you" onClick={() => setTab(WAITING_TAB)}>
          <Icon name="chev-l" size={12} /> Needs you
        </button>
        <h1 className="dc-title" id="dc-title">
          {tab === "history" ? "Your answers" : tab === NOT_DONE_TAB ? NOT_DONE : YOUR_LIST}
        </h1>
        <span className="dc-head-acts" id="dc-head-acts">
          {tab !== "history" && tab !== NOT_DONE_TAB && <AddDoor onAdd={addToList} />}
          {menu}
        </span>
      </div>
      {/* Couldn't do and Left over are tabs of Your list now (T-034). */}
      {tab !== "history" && tab !== NOT_DONE_TAB && (
        <DialogTabs tabs={yourListTabs} value={tab} onChange={(k) => setTab(k as DeckTab)} label="Your list" idPrefix="dc" id="dc-tabs" />
      )}
    </header>
  );
  const frame: Frame = (body) => (
    <main
      id="decisions-view"
      className={"dc-view" + (narrow ? " dc-narrow" : "") + (tab !== WAITING_TAB ? " dc-has-board" : "")}
      aria-label="Needs you"
      data-mode={mode}
      data-tab={tab}
    >
      {tab !== WAITING_TAB && pageHead}
      {tab !== WAITING_TAB && scopeLine}
      {body}
    </main>
  );
  if (tab !== WAITING_TAB)
    return frame(
      <>
        {/* Your answers: the server's record (components/decisions/History). */}
        {tab === "history" && <YourAnswers nameOf={windowName} onOpen={(t) => openSession(t)} />}
        {/* Not done yet: open work, grouped by what it waits for. */}
        {tab === NOT_DONE_TAB && <NotDoneYet />}
        {/* Your answers lists answers only; Your list's history is a tab of Your list. */}
        {tab !== "history" && tab !== NOT_DONE_TAB && <ListView view={tab === LIST_HISTORY_TAB ? "history" : tab} leave={leave} target={shownOn?.tab === tab ? shownOn.title : ""} nonce={nonce} />}
        {/* History's foot: how much you sent back, in Reports (SPEC §5.8). */}
        {tab === "history" && <ReportsLink tab="sent-back" words="How often you sent work back, week by week:" label="Reports › Sent back" />}
        {/* Ideas, a section of Your list (T-054). */}
        {tab === "todo" && <IdeasSection />}
      </>
    );
  // A filter of the strip other than need you: its rows, under the head.
  if (!windowed && away && awayF && awayF !== "need") {
    const n = headCount ? headCount.count : 0;
    // The list column stays, so the strip does not move under the pointer;
    // a row there opens its card, the filter off. No card shows here, so
    // the deck's keys are not listening.
    const column =
      !narrow && oneList && headCount ? (
        <GroupedList
          list={oneList}
          count={headCount}
          current={[]}
          decided={[]}
          answered={answeredHere}
          now={Date.now()}
          onPick={(sc) => {
            setAwayFilter(null);
            useUi.getState().openDecisions({ target: sc.session?.title || "" });
          }}
        />
      ) : null;
    return frame(
      <div className={"dc-split" + (column ? "" : " no-queue")} data-mode={mode}>
        {column}
        <div className="dc-main-col">
          {stackHead({ pill: n > 0 ? { n, tone: "need", label: needYouWords(n) } : null, parts: headCount ? headCount.parts : "", face: null })}
          <AwayList filter={awayF} />
        </div>
      </div>
    );
  }
  return (
    <Deck
      frame={frame}
      head={stackHead}
      start={start}
      nonce={nonce}
      scope={scope}
      windowed={windowed}
      mode={mode}
      onPage={(p) => setTab(p)}
      onTodo={(ref) => {
        // The to-do itself: Your list opened on it, and no session in focus
        // (the list would offer "for <the card before>" on it).
        setTabState("todo");
        setShownOn({ tab: "todo", title: ref });
        setReq((r) => ({ tab: "todo", target: ref, n: r.n + 1 }));
        useUi.getState().setFocused(null);
      }}
      onDeck={onDeck}
    />
  );
}

/** N of M, one segment per card of this visit, each in its type's colour:
 * the ones decided faded, the one on top lit. Over 40 cards it is one bar. */
function ProgressStrip({ items, current }: { items: Array<{ key: string; family: DecisionFamily; done: boolean }>; current: string }) {
  if (items.length > 40) {
    const done = items.filter((x) => x.done).length;
    return (
      <div className="dc-progress dc-progress-bar" role="progressbar" aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={done}>
        <span style={{ width: (100 * done) / items.length + "%" }} />
      </div>
    );
  }
  return (
    <div className="dc-progress" aria-hidden="true">
      {items.map((x) => (
        <span key={x.key} className={"dc-seg" + (x.done ? " dc-seg-done" : "") + (x.key === current ? " dc-seg-now" : "")} data-family={x.family} title={FAMILY_WORDS[x.family]} />
      ))}
    </div>
  );
}

/** "Restarting api…, your note goes in when it's ready" — one line per
 * session coming back; once it did, "api started" for a moment, or "Didn't
 * start: api — <why> · Open" until it is read (✕) or a while passed. */
export function RevivingLines({ items, onClose }: { items: Reviving[]; onClose?(title: string): void }) {
  if (!items.length) return null;
  return (
    <ul className="dc-reviving" aria-live="polite">
      {items.map((r) => {
        const name = windowName(r.title);
        const end = r.end && r.end.state !== "coming" ? r.end : null;
        return (
          <li key={r.title} data-state={end ? end.state : "coming"}>
            {end ? <Icon name={end.state === "started" ? "check" : "st-failed"} size={14} className="dc-rev-mark" /> : <span className="dc-spin" aria-hidden="true" />}
            <span className="dc-dot" style={{ background: chainColor(r.title) }} aria-hidden="true" />
            {end ? revivalWords(name, end) : revivingLine(name, r.how, r.queued)}
            {end?.state === "failed" && (
              <>
                <span aria-hidden="true">·</span>
                <button type="button" className="linklike dc-rev-open" onClick={() => openSession(r.title)}>
                  Open
                </button>
                <button type="button" className={btnClass("quiet", "sm") + " btn-icon dc-rev-close"} aria-label={"Close this line about " + name} onClick={() => onClose?.(r.title)}>
                  <Icon name="x" size={12} />
                </button>
              </>
            )}
          </li>
        );
      })}
    </ul>
  );
}

// --- Empty -----------------------------------------------------------------------

/** The resting flock: three of the app's birds (/bird.png as a mask over
 * the text colour), still, side by side — nothing waits, the flock rests. */
function FlockArt() {
  return (
    <div className="dc-flock dc-flock-rest" aria-hidden="true">
      <span className="dc-bird" />
      <span className="dc-bird" />
      <span className="dc-bird" />
    </div>
  );
}

/** The words when nothing waits (SPEC §6.4), while an agent is at work. */
export const EMPTY_WORDS = "Nothing waits on you. Your agents are working.";
/** The same, when no agent is at work: never "are working" over idle
 * sessions (newcomer judge 4). */
export const EMPTY_IDLE_WORDS = "Nothing waits on you. No agent is working right now.";

/** What is running, by name, under the empty deck's head: "Running now:
 * billing-export, docs-search and 2 more." "" when none. Pure. */
export function runningWords(titles: readonly string[], max = 3): string {
  const names = titles.filter(Boolean);
  if (!names.length) return "";
  const shown = names.slice(0, max);
  const rest = names.length - shown.length;
  const list = rest > 0 ? shown.join(", ") + " and " + rest + " more" : shown.length > 1 ? shown.slice(0, -1).join(", ") + " and " + shown[shown.length - 1] : shown[0];
  return "Running now: " + list + ".";
}

/** The line after an answer, over the next card: "Sent to billing-export." */
export function sentWords(name: string): string {
  return name ? "Sent to " + name + "." : "";
}

/** The empty deck's head: EMPTY_WORDS only while some agent is at work (the
 * bottom bar's own "working" count, `fleetCounts`). */
export function emptyWords(working: number): string {
  return working > 0 ? EMPTY_WORDS : EMPTY_IDLE_WORDS;
}

/** Nothing waits: say so, with the resting flock and the way to Your list. */
function EmptyDeck({ onYourList }: { onYourList(): void }) {
  const rows = useInstances().data;
  const working = fleetCounts(rows).working;
  const running = runningWords((rows || []).filter((r) => fleetBucket(r) === "working").map((r) => windowName(r.title)));
  return (
    <div className="dc-empty" id="dc-empty">
      <FlockArt />
      <h2>{emptyWords(working)}</h2>
      {running && <p className="dc-running">{running}</p>}
      <p className="dc-muted">Questions, stopped agents and work to check land here the moment they come up.</p>
      <button type="button" className={btnClass("secondary", "md")} id="dc-empty-yourlist" onClick={onYourList}>
        Open {YOUR_LIST}
      </button>
    </div>
  );
}
